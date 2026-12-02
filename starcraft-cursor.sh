#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'USAGE'
Run a private StarCraft v1.10 desktop with a browser-local cursor.

Usage: sudo ./starcraft-cursor.sh GAME_DIRECTORY ORIGINAL_DISC_ISO
       ./starcraft-cursor.sh --help

STARCRAFT_USER selects the non-root Linux account for Wine. With sudo it
defaults to the calling account. PORT defaults to 6082 and DISPLAY_NUMBER to 42.
VOXL_BIN can name a locally installed Voxl executable. The viewer binds to
127.0.0.1. Forward it through SSH when the game runs on a remote machine.
USAGE
}

if [[ ${1:-} == --help ]]; then usage; exit 0; fi
if (( $# != 2 )); then usage >&2; exit 2; fi
if (( EUID != 0 )); then
  echo 'Run this command with sudo to mount the disc and read the game cursor.' >&2
  exit 1
fi
script_dir=$(dirname "$(realpath -- "$0")")
game=$(realpath -e -- "$1")
disc=$(realpath -e -- "$2")
player=${STARCRAFT_USER:-${SUDO_USER:-}}
if [[ -z $player ]] || ! player_uid=$(id -u "$player" 2>/dev/null) || (( player_uid == 0 )); then
  echo 'Set STARCRAFT_USER to an existing non-root account.' >&2
  exit 1
fi
player_home=$(getent passwd "$player" | cut -d: -f6)
player_gid=$(id -g "$player")
port=${PORT:-6082}
display_number=${DISPLAY_NUMBER:-42}
if [[ ! $display_number =~ ^[0-9]{1,3}$ || ! $port =~ ^[0-9]{1,5}$ ]] || (( 10#$port < 1024 || 10#$port > 65535 )); then
  echo 'Choose a numeric DISPLAY_NUMBER and a PORT from 1024 through 65535.' >&2
  exit 2
fi
display=:$((10#$display_number))
if [[ -e /tmp/.X11-unix/X${display#:} || -e /tmp/.X${display#:}-lock ]]; then
  echo "Display $display is already in use. Choose another DISPLAY_NUMBER." >&2
  exit 1
fi
if [[ ! -d $game || ! -f $disc ]]; then
  echo 'Supply an installed game directory and an ISO file.' >&2
  exit 2
fi
for cmd in Xvfb xauth mcookie xdotool wine wineboot wineserver python3 runuser losetup mount umount curl; do
  command -v "$cmd" >/dev/null || { echo "Missing dependency $cmd" >&2; exit 1; }
done
voxl=$(command -v "${VOXL_BIN:-voxl}") || { echo 'Install Voxl or set VOXL_BIN.' >&2; exit 1; }
if curl -sS --max-time 1 -o /dev/null "http://127.0.0.1:$port/"; then
  echo "Port $port is already in use. Choose another PORT." >&2
  exit 1
fi

state="$player_home/.local/state/starcraft-cloud-cursor"
runuser -u "$player" -- mkdir -p -m 700 -- "$state"
run=$(runuser -u "$player" -- mktemp -d "$state/run.XXXXXXXX")
prefix="$run/prefix"
media="$run/disc"
authority="$run/Xauthority"
mount_device=
mount_active=0
saved_gid= saved_mode=
display_pid= game_pid= bridge_pid= viewer_pid=
as_player=(runuser -u "$player" -- env "HOME=$player_home" "DISPLAY=$display"
  "XAUTHORITY=$authority" "WINEPREFIX=$prefix" WINEARCH=win32)

cleanup() {
  local status=$?
  trap - EXIT
  for pid in "$viewer_pid" "$bridge_pid" "$game_pid"; do
    if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  if [[ -d $prefix ]]; then "${as_player[@]}" wineserver -k >/dev/null 2>&1 || true; fi
  if [[ -n $display_pid ]]; then kill "$display_pid" 2>/dev/null || true; fi
  wait 2>/dev/null || true
  if (( mount_active )); then umount -- "$media" || status=1; fi
  if [[ -n $mount_device ]]; then
    if [[ -n $saved_gid && -n $saved_mode ]]; then
      chgrp "$saved_gid" -- "$mount_device" || status=1
      chmod "$saved_mode" -- "$mount_device" || status=1
    fi
    losetup -d -- "$mount_device" || status=1
  fi
  printf 'Game files and Wine prefix are in %s\n' "$run"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

runuser -u "$player" -- mkdir -m 700 -- "$media"
runuser -u "$player" -- install -m 600 /dev/null "$authority"
printf 'add %s . %s\n' "$display" "$(mcookie)" | runuser -u "$player" -- xauth -q -f "$authority"
"${as_player[@]}" Xvfb "$display" -auth "$authority" -screen 0 640x480x24 -nolisten tcp -shmem >"$run/xvfb.log" 2>&1 &
display_pid=$!
for (( attempt=0; attempt<100; attempt++ )); do
  if "${as_player[@]}" xdotool getdisplaygeometry >/dev/null 2>&1; then break; fi
  if ! kill -0 "$display_pid" 2>/dev/null; then break; fi
  sleep .05
done
"${as_player[@]}" xdotool getdisplaygeometry >/dev/null || { echo 'Xvfb failed to start.' >&2; exit 1; }

"${as_player[@]}" wineboot -i >"$run/wineboot.log" 2>&1
install_dir="$prefix/drive_c/Starcraft"
runuser -u "$player" -- cp -a -- "$game" "$install_dir"
original=$(find "$install_dir" -maxdepth 1 -type f -iname 'starcraft.exe' -print -quit)
if [[ -z $original ]]; then echo 'The installed game directory has no StarCraft executable.' >&2; exit 1; fi
patched="$install_dir/starcraft-local-cursor.exe"
runuser -u "$player" -- python3 "$script_dir/patch_game.py" "$original" "$patched"

mount_device=$(losetup --find --show --read-only -- "$disc")
saved_gid=$(stat -c %g -- "$mount_device")
saved_mode=$(stat -c %a -- "$mount_device")
chgrp "$player_gid" -- "$mount_device"
chmod g+r -- "$mount_device"
mount -t iso9660 -o ro,nosuid,nodev,noexec -- "$mount_device" "$media"
mount_active=1
runuser -u "$player" -- ln -sT -- "$media" "$prefix/dosdevices/d:"
runuser -u "$player" -- ln -sT -- "$mount_device" "$prefix/dosdevices/d::"
"${as_player[@]}" wine reg add 'HKLM\Software\Wine\Drives' /v 'd:' /t REG_SZ /d cdrom /f
key='HKLM\Software\Blizzard Entertainment\Starcraft'
"${as_player[@]}" wine reg add "$key" /v InstallPath /t REG_SZ /d 'C:\Starcraft' /f
"${as_player[@]}" wine reg add "$key" /v GamePath /t REG_SZ /d 'C:\Starcraft\starcraft-local-cursor.exe' /f
"${as_player[@]}" wine reg add "$key" /v StarCD /t REG_SZ /d 'D:\' /f
"${as_player[@]}" wineserver -w

(
  cd "$install_dir"
  exec "${as_player[@]}" wine explorer /desktop=StarCraft,640x480 'C:\Starcraft\starcraft-local-cursor.exe'
) >"$run/wine.log" 2>&1 &
game_pid=$!

window=$("${as_player[@]}" timeout 60 xdotool search --sync --onlyvisible --limit 1 --class '^starcraft-local-cursor\.exe$')
pid=$(python3 - "$patched" <<'PY'
from pathlib import Path
import sys
for maps in Path("/proc").glob("[0-9]*/maps"):
    try:
        if any(line.endswith(" " + sys.argv[1]) for line in maps.read_text().splitlines()):
            print(maps.parent.name)
            break
    except OSError:
        continue
else:
    raise SystemExit("The patched game process was not found")
PY
)
env "DISPLAY=$display" "XAUTHORITY=$authority" python3 "$script_dir/cursor_bridge.py" "$pid" "$window" >"$run/cursor.log" 2>&1 &
bridge_pid=$!
"${as_player[@]}" "$voxl" --addr=127.0.0.1 --port="$port" --title='StarCraft - Local Cursor' \
  --enable-basic-auth=false --allowed-hosts=localhost,127.0.0.1 --audio-enabled=false \
  --file-transfers=none --enable-clipboard=false >"$run/voxl.log" 2>&1 &
viewer_pid=$!
for (( attempt=0; attempt<75; attempt++ )); do
  if curl -fsS --max-time 1 "http://127.0.0.1:$port/healthz" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$viewer_pid" 2>/dev/null; then break; fi
  sleep .1
done
curl -fsS --max-time 1 "http://127.0.0.1:$port/healthz" >/dev/null || { echo 'Voxl failed to start.' >&2; exit 1; }
printf 'Open http://127.0.0.1:%s/ in the browser. Press Ctrl-C to stop.\n' "$port"
wait -n "$game_pid" "$viewer_pid" "$bridge_pid"
