#!/usr/bin/env bash
set -euo pipefail

viewer_host=$1
state=/var/lib/starcraft
apt-get install -y -qq --no-install-recommends iproute2 openssl curl
install -d -m 700 -o starcraft -g starcraft "$state/player2"
install -d -m 755 "$state/disc2"
install -d -m 700 /run/starcraft-multiplayer

# Each game gets its own LAN address and can bind the same UDP port.
ip netns add starcraft-1
ip netns add starcraft-2
ip link add sc-lan-1 netns starcraft-1 type veth peer name sc-lan-2 netns starcraft-2
for player in 1 2; do
  namespace=starcraft-$player
  ip -n "$namespace" link set lo up
  ip -n "$namespace" addr add "10.89.0.$player/24" broadcast + dev "sc-lan-$player"
  ip -n "$namespace" link set "sc-lan-$player" up
  # The game discovers lobbies with limited broadcasts. Route them on this link
  # so neither prefix needs a default route or sandbox-network access.
  ip -n "$namespace" route add broadcast 255.255.255.255/32 dev "sc-lan-$player" scope link
done

# Voxl stays in the sandbox's main network namespace. X11 uses local sockets.
systemd-run --unit=starcraft-player-2-xvfb --collect --property=User=starcraft \
  /usr/bin/Xvfb :1 -screen 0 640x480x24 -ac -nolisten tcp -shmem
for ((attempt=0; attempt<50; attempt++)); do
  if [[ -S /tmp/.X11-unix/X1 ]]; then break; fi
  sleep .1
done
test -S /tmp/.X11-unix/X1

(
  umask 077
  password=$(openssl rand -hex 24)
  printf 'VOXL_PASSWORD=%s\n' "$password" > /run/starcraft-multiplayer/viewer.env
)
# Run Cloud rewrites Host at the tunnel gateway. Pin the browser origin and
# require the player password for the stream and desktop controls.
systemd-run --unit=starcraft-player-2-voxl --collect --property=User=starcraft \
  --property=EnvironmentFile=/run/starcraft-multiplayer/viewer.env --setenv=DISPLAY=:1 \
  /usr/local/bin/voxl --addr=0.0.0.0 --port=6902 --allowed-hosts='*' \
  --allowed-origins="https://$viewer_host" \
  --enable-basic-auth=true --enable-clipboard=false --file-transfers=none \
  --audio-enabled=false --title="StarCraft - Player 2"
for ((attempt=0; attempt<50; attempt++)); do
  if curl -fsS --max-time 1 http://127.0.0.1:6902/healthz >/dev/null 2>&1; then exit 0; fi
  sleep .1
done
echo 'The second Voxl viewer did not start.' >&2
exit 1
