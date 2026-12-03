#!/usr/bin/env bash
# Runs inside the Run Cloud desktop sandbox created by play.sh.
set -euo pipefail
cd -- "$(dirname -- "$0")"
source_dir=$PWD
state=/var/lib/starcraft

if [[ ${1:-} != play ]]; then
  test -x /usr/local/bin/voxl || { echo "This demo needs a Run Cloud desktop image with Voxl." >&2; exit 1; }
  export DEBIAN_FRONTEND=noninteractive
  dpkg --add-architecture i386
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends wine wine32:i386 wine64 \
    libgl1:i386 libglx-mesa0:i386 libgl1-mesa-dri:i386 libxcursor1 libxfixes3 python3 fuseiso
  useradd --system --create-home --home-dir "$state/player" starcraft
  chmod 755 "$state"
  install -d -m 700 -o starcraft -g starcraft "$state/player/game"
  install -d -m 755 "$state/disc"
  tar -xzf game.tar.gz -C "$state/player/game" --no-same-owner
  chown -hR starcraft:starcraft "$state/player/game"
  rm -f game.tar.gz

  # Stream only the game's native 640×480 surface, using the built-in viewer.
  install -d /etc/systemd/system/xvfb.service.d
  cat >/etc/systemd/system/xvfb.service.d/starcraft.conf <<'UNIT'
[Service]
ExecStart=
ExecStart=/usr/bin/Xvfb :0 -screen 0 640x480x24 -ac -nolisten tcp -shmem
UNIT
  systemctl daemon-reload
  systemctl stop desktop-panel.service desktop-terminal.service
  systemctl restart xvfb.service desktop-wm.service voxl.service voxl-view-only.service
  start_player() {
    local unit=$1
    shift
    if ! systemd-run --unit="$unit" --collect --property=Type=notify \
      --property=NotifyAccess=all --property=TimeoutStartSec=180s \
      /bin/bash "$source_dir/starcraft-cursor.sh" play "$@"; then
      journalctl -u "$unit" --no-pager -n 45 >&2
      return 1
    fi
  }
  if [[ ${1:-} == multiplayer ]]; then
    bash "$source_dir/multiplayer-guest.sh" "$2"
    start_player starcraft 1 lan
    start_player starcraft-player-2 2 lan
  else
    start_player starcraft
  fi
  exit
fi

player_number=${2:-1}
home="$state/player"
disc="$state/disc"
if [[ $player_number == 2 ]]; then
  home="$state/player2"
  disc="$state/disc2"
fi
export DISPLAY=:$((player_number - 1))
prefix="$home/wine"
game="$prefix/drive_c/Starcraft"
player=()
if [[ ${3:-} == lan ]]; then player=(ip netns exec "starcraft-$player_number"); fi
player+=(runuser -u starcraft -- env "HOME=$home" "WINEPREFIX=$prefix" WINEARCH=win32 WINEDEBUG=-all)
bridge=
loop=
disc_mounted=

cleanup() {
  if [[ -n $bridge ]]; then kill "$bridge" 2>/dev/null || true; fi
  "${player[@]}" wineserver -k 2>/dev/null || true
  wait 2>/dev/null || true
  if [[ -n $disc_mounted ]]; then fusermount -u "$disc"; fi
  if [[ -n $loop ]]; then
    chgrp "$loop_gid" "$loop"
    chmod "$loop_mode" "$loop"
    losetup -d "$loop"
  fi
}
trap cleanup EXIT
trap 'exit 143' TERM

# Wine needs both the mounted files (d:) and the original block device (d::).
# FUSE mounts the ISO on both desktop profiles.
fuseiso -n "$source_dir/disc.iso" "$disc" -o allow_other,ro
disc_mounted=1
loop=$(losetup --find --show --read-only disc.iso)
loop_gid=$(stat -c %g "$loop")
loop_mode=$(stat -c %a "$loop")
chgrp starcraft "$loop"
chmod g+r "$loop"

"${player[@]}" wineboot -i
"${player[@]}" cp -a -- "$state/player/game" "$game"
original=$(find "$game" -maxdepth 1 -type f -iname 'starcraft.exe' -print -quit)
if [[ -z $original ]]; then echo "StarCraft.exe is missing from the game directory." >&2; exit 1; fi
patched="$game/starcraft-local-cursor.exe"
python3 patch_game.py "$original" "$patched"
"${player[@]}" ln -sT "$disc" "$prefix/dosdevices/d:"
"${player[@]}" ln -sT "$loop" "$prefix/dosdevices/d::"
for reg in "$game"/*.[rR][eE][gG]; do
  if [[ -f $reg ]]; then "${player[@]}" wine regedit /S "$reg"; fi
done
"${player[@]}" wine reg add 'HKLM\Software\Wine\Drives' /v 'd:' /t REG_SZ /d cdrom /f
key='HKLM\Software\Blizzard Entertainment\Starcraft'
"${player[@]}" wine reg add "$key" /v InstallPath /t REG_SZ /d 'C:\Starcraft' /f
"${player[@]}" wine reg add "$key" /v GamePath /t REG_SZ /d 'C:\Starcraft\starcraft-local-cursor.exe' /f
"${player[@]}" wine reg add "$key" /v StarCD /t REG_SZ /d 'D:\' /f
"${player[@]}" wineserver -w

(
  cd "$game"
  exec "${player[@]}" wine explorer /desktop=StarCraft,640x480 'C:\Starcraft\starcraft-local-cursor.exe'
) &
wine_pid=$!
window=$(timeout 60 xdotool search --sync --onlyvisible --limit 1 --class '^starcraft-local-cursor\.exe$')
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
python3 cursor_bridge.py "$pid" "$window" &
bridge=$!
sleep 0.2
kill -0 "$bridge"
systemd-notify --ready
wait -n "$wine_pid" "$bridge"
