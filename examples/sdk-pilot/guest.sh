# Loaded by pilot.ts and run in the sandbox's game session.
set -euo pipefail
export DISPLAY=:0
dir=$1
hud=$2
hud_size=$3
hud_offset=$4

for program in ffmpeg xdotool flock python3; do
  command -v "$program" >/dev/null || { printf 'Install %s in the sandbox.\n' "$program" >&2; exit 1; }
done
exec 9>/tmp/starcraft-sdk-pilot.lock
flock -n 9 || { echo 'A gameplay pilot is already running in this sandbox.' >&2; exit 1; }

mkfifo "$dir/recorder"
exec 3<>"$dir/recorder"
ffmpeg -hide_banner -loglevel warning -n -f x11grab -framerate 60 -video_size 640x480 \
  -draw_mouse 1 -i "$DISPLAY" -t 60 -an -c:v libx264 -preset ultrafast -threads 2 \
  -pix_fmt yuv420p -movflags +faststart "$dir/opening.mp4" \
  <&3 3<&- 9>&- 2>"$dir/ffmpeg.log" &
recorder=$!
stop_recording() {
  printf 'q\n' >&3
  wait "$recorder"
}
trap 'xdotool mouseup 1 mouseup 3 keyup b keyup Right || true; stop_recording || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
sleep .5
kill -0 "$recorder" || { cat "$dir/ffmpeg.log" >&2; exit 1; }

wait_for_hud() {
  if ! timeout 22 python3 - "$hud" "$hud_size" "$DISPLAY+$hud_offset" <<'PYTHON'
import base64
import subprocess
import sys

target = base64.b64decode(sys.argv[1])
grab = subprocess.Popen([
    'ffmpeg', '-v', 'error', '-probesize', '32', '-f', 'x11grab', '-draw_mouse', '0',
    '-framerate', '20', '-video_size', sys.argv[2], '-i', sys.argv[3], '-frames:v', '400',
    '-pix_fmt', 'rgb24', '-threads', '1', '-f', 'rawvideo', 'pipe:1',
], stdout=subprocess.PIPE)
try:
    while frame := grab.stdout.read(len(target)):
        # The reference comes from a scaled, H.264-encoded browser frame.
        # Native X11 pixels still matched at 22 on the live desktop; the briefing was above 45.
        if len(frame) == len(target) and sum(abs(a - b) for a, b in zip(frame, target)) / len(target) < 30:
            sys.exit(0)
    sys.exit(1)
finally:
    grab.stdout.close()
    grab.terminate()
    grab.wait()
PYTHON
  then
    echo 'Timed out waiting for the mineral HUD. Open the practice map briefing and try again.' >&2
    return 1
  fi
}

at() {
  local delay=$((started + $1 - ${EPOCHREALTIME/./}))
  if (( delay > 0 )); then
    local seconds
    printf -v seconds '%d.%06d' "$((delay / 1000000))" "$((delay % 1000000))"
    sleep "$seconds"
  fi
}

mark() {
  local elapsed=$((${EPOCHREALTIME/./} - started))
  printf '%d.%03d\t%s\n' "$((elapsed / 1000000))" "$((elapsed / 1000 % 1000))" "$1" \
    | tee -a "$dir/trace.tsv"
}

snap() {
  ffmpeg -v error -n -probesize 32 -f x11grab -draw_mouse 0 -framerate 60 -video_size 640x480 \
    -i "$DISPLAY" -frames:v 1 -threads 1 "$dir/$1"
}
