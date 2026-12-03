#!/usr/bin/env bash
set -euo pipefail

usage() {
  printf 'Usage: %s GAME_DIRECTORY DISC_ISO [--gpu] [--multiplayer]\n' "$0"
}

if [[ ${1:-} == --help ]]; then usage; exit 0; fi
if (( $# < 2 )); then
  usage >&2
  exit 2
fi
game=$1
disc=$2
shift 2
image=runcloud/desktop
multiplayer=false
for option in "$@"; do
  case "$option" in
    --gpu) image=runcloud/desktop-gpu ;;
    --multiplayer) multiplayer=true ;;
    *) usage >&2; exit 2 ;;
  esac
done
if [[ ! -d $game || ! -f $disc ]]; then
  echo 'Supply an installed game directory and a disc ISO.' >&2
  exit 2
fi
for dependency in runcloud jq tar; do
  command -v "$dependency" >/dev/null || { echo "Install $dependency first." >&2; exit 1; }
done

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cpu=2
memory=4096
guest_files=(starcraft-cursor.sh patch_game.py cursor_bridge.py)
if "$multiplayer"; then
  if ! command -v node >/dev/null || [[ ! -d $here/examples/multiplayer/node_modules/@run-cloud/sdk ]]; then
    echo 'Multiplayer needs Node.js 22 and npm ci --prefix examples/multiplayer.' >&2
    exit 1
  fi
  if [[ -z ${RUN_CLOUD_API_KEY:-${RUN_CLOUD_API_TOKEN:-}} ]]; then
    echo 'Set RUN_CLOUD_API_KEY to open the second player’s private tunnel.' >&2
    exit 1
  fi
  cpu=4
  memory=8192
  guest_files+=(-C examples/multiplayer multiplayer-guest.sh)
fi
scratch=$(mktemp -d "${TMPDIR:-/tmp}/starcraft.XXXXXXXX")
sandbox_json="$scratch/sandbox.json"
creator=
timer=

sandbox_id() {
  jq -er '.id | strings | select(test("^sbx_[a-zA-Z0-9_-]+$"))' "$sandbox_json"
}

cleanup() {
  local status=$? id
  trap '' INT TERM HUP
  if [[ -n $creator ]]; then wait "$creator" || true; fi
  if [[ -n $timer ]]; then kill "$timer" 2>/dev/null || true; fi
  if [[ -s $sandbox_json ]] && id=$(sandbox_id); then
    if ! runcloud sandbox rm "$id"; then
      printf 'Cleanup failed. Run: runcloud sandbox rm %s\n' "$id" >&2
      if (( status == 0 )); then status=1; fi
    fi
  fi
  rm -rf -- "$scratch"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

# Keep the game tree in its own archive so tar only follows the staged ISO link.
if [[ $disc != /* ]]; then disc="$PWD/$disc"; fi
tar -czf "$scratch/game.tar.gz" -C "$game" .
ln -s -- "$disc" "$scratch/disc.iso"
tar -chf "$scratch/payload.tar" \
  -C "$here" "${guest_files[@]}" \
  -C "$scratch" game.tar.gz disc.iso
rm -f -- "$scratch/game.tar.gz" "$scratch/disc.iso"

lifetime=3600
create=(runcloud sandbox create --image "$image" --cpu "$cpu" --memory "$memory"
  --idle-pause 0 --timeout "$lifetime" --no-secrets --json)
if [[ -n ${RUN_CLOUD_ORG_ID:-} ]]; then create+=(--org "$RUN_CLOUD_ORG_ID"); fi
if [[ -n ${RUN_CLOUD_REGION:-} ]]; then create+=(--region "$RUN_CLOUD_REGION"); fi
deadline=$((SECONDS + lifetime))
# Isolate create from terminal interrupts so cleanup can wait for the sandbox ID.
set -m
"${create[@]}" </dev/null >"$sandbox_json" &
creator=$!
set +m
wait "$creator"
creator=
id=$(sandbox_id)

launch_args=
if "$multiplayer"; then
  node "$here/examples/multiplayer/tunnel.mjs" "$id" "$lifetime" >"$scratch/tunnel.json"
  tunnel_host=$(jq -er '.hostname | select(test("^[a-zA-Z0-9.-]+$"))' "$scratch/tunnel.json")
  launch_args="multiplayer '$tunnel_host'"
fi
printf 'Sandbox %s. Uploading your private game files…\n' "$id"
runcloud sandbox cp "$id" "$scratch/payload.tar" :/root/starcraft-input.tar
rm -f -- "$scratch/payload.tar"
printf 'Installing Wine and starting StarCraft…\n'
runcloud sandbox exec --timeout 600 "$id" '
  set -e
  install -d -m 700 /root/starcraft
  tar -xf /root/starcraft-input.tar -C /root/starcraft --no-same-owner
  rm -f /root/starcraft-input.tar
  exec bash /root/starcraft/starcraft-cursor.sh '"$launch_args"
viewer=$(runcloud sandbox desktop "$id" --url)
if "$multiplayer"; then
  password=$(runcloud sandbox exec "$id" 'cut -d = -f 2 /run/starcraft-multiplayer/viewer.env')
  [[ $password =~ ^[a-f0-9]{48}$ ]] || { echo 'Could not read the second viewer password.' >&2; exit 1; }
  second_viewer=$(jq -er '.url' "$scratch/tunnel.json")
  printf 'Player 1 private viewer: %s\n' "$viewer"
  printf 'Player 2 private viewer: %s/?token=%s\n' "${second_viewer%/}" "$password"
else
  printf 'Open this private viewer in Chrome: %s\n' "$viewer"
fi
printf 'Leave this terminal running while you play. Press Ctrl-C to destroy the sandbox.\n'

remaining=$((deadline - SECONDS))
if (( remaining > 0 )); then
  sleep "$remaining" &
  timer=$!
  wait "$timer"
fi
