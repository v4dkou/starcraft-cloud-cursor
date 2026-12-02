# StarCraft with a browser-local cursor

Run your own StarCraft v1.10 in Wine and stream it to a browser. A small, version-specific patch hands the game’s animated cursor to X11. Voxl sends the cursor separately from H.264, so Chrome can move it at the speed of your local mouse.

[![Chrome showing the frozen StarCraft frame and its local cursor](media/poster.jpg)](media/starcraft-opening.mp4)

[Download the recording](media/starcraft-opening.mp4) · [Measurement samples](media/measurements.json)

## The recording

An agent read screenshots, controlled Google Chrome with mouse and keyboard events, and captured the whole window with FFmpeg. In the first 30 seconds of a single-player practice scenario with 250 starting minerals and the fastest in-game speed, it assigned SCVs to minerals, trained two more, and started a Barracks. The clip ends with a three-second DevTools pause of the video worker, while the native cursor keeps moving. The video uses the captured Chrome frames throughout.

| Measurement | Result |
| --- | --- |
| Guest stream | 640×480 in one Chrome tab over a password-authenticated run.cloud dev hostname |
| Browser decoded screen updates | Median 54/s, mean 51/s across 30 one-second observations |
| WebSocket application RTT | Recent-window minimum 253–255 ms in eight observations on the same connection around rehearsal |
| Mouse-down to visible in-game Menu | Median 391 ms, range 362–458 ms across seven clicks on the same route before the take |
| Whole-window capture | 1280×720 H.264 at 60 fps, independently of stream frame rate |

The click measurement starts at the local X11 mouse-down and ends when Chrome shows the game’s Menu title. During the cursor jiggle, two frames 250 ms apart had 428 changed pixels in the pointer area above the pixel-difference threshold and zero elsewhere in the game viewport. The cursor test measures pointer independence from video. The click test measures the time it takes the game to respond. In seconds 10–30, a fixed playfield crop showed a median of 16.5 visible changes per second, up from 8 in the original recording. The 95th-percentile gap fell from 250 ms to 133 ms. The retake still had occasional longer gaps.

## Bring your own game

Source your own legally obtained copy of StarCraft. You need an installed game directory and an ISO made from your own disc. This prototype expects the exact 32-bit v1.10 executable with the SHA-256 pinned in [patch_game.py](patch_game.py). The launch script checks it before starting the patched copy. Keep your game media and installed files outside the checkout.

Some old backups contain the disc’s `INSTALL.EXE` MPQ separately from the installed files. If you have that disc data from your own copy, you can make a private ISO with `genisoimage -J -R -V STARCRAFT -o "$HOME/starcraft-disc.iso" /path/to/own-disc/INSTALL.EXE`. Prefer a full image of your disc when you have it.

## Run it

The proof of concept uses x86-64 Ubuntu 24.04, Wine 9.0 with i386 support, Xvfb, and [Voxl 0.4.0](https://docs.rs/crate/voxl-server/0.4.0). Run the commands on a Linux machine or in a Linux sandbox you control.

```bash
sudo dpkg --add-architecture i386
sudo apt-get update
sudo apt-get install wine wine32:i386 wine64 libgl1:i386 libglx-mesa0:i386 \
  libgl1-mesa-dri:i386 xvfb xauth xdotool libxcursor1 libxfixes3 python3 curl
```

Install Voxl following its documentation. If its executable lives outside sudo’s path, set `VOXL_BIN` to the absolute path.

```bash
git clone https://github.com/v4dkou/starcraft-cloud-cursor.git
cd starcraft-cloud-cursor
sudo VOXL_BIN=/path/to/voxl ./starcraft-cursor.sh /path/to/installed/Starcraft /path/to/disc.iso
```

The launcher mounts the disc read-only and creates a separate Wine prefix under the game user’s `~/.local/state/starcraft-cloud-cursor`. Wine runs under the account that called sudo. When entering a sandbox as root, set `STARCRAFT_USER` to an existing non-root account with access to the game directory. The Linux helper needs elevated access to read the patched game process. Press Ctrl-C to stop the session. The copied game and Wine prefix remain available for save recovery.

Open `http://127.0.0.1:6082`. On a remote machine, use your existing authenticated SSH access to forward the loopback listener.

```bash
ssh -N -L 127.0.0.1:6082:127.0.0.1:6082 user@your-sandbox
```

The launcher binds to loopback and disables Voxl clipboard and file transfer. Keep the viewer behind authenticated access. For a run.cloud sandbox, use its supported SSH or an owner-authenticated forwarding path. The prototype uses a Linux guest and works with a software display. The GPU sandbox in the demo was an existing shared-dev preview.

## How it works

1. `patch_game.py` checks the exact game build. It replaces the software cursor blitter in a new executable while the game continues updating cursor type, animation and visibility.
2. `cursor_bridge.py` reads the game’s current cursor sprite and Storm palette. It decodes the indexed image and publishes an X11 cursor with the game’s original hotspot.
3. Stock Voxl reads XFixes cursor changes and sends shape updates to the browser. It streams clean video frames separately. Chrome renders the cursor at the local pointer position.
4. Commands still travel back to the game. Game feedback and cursor shape changes arrive over the stream.

The original proof compared identical cursor footprint regions with X11 cursor capture disabled and enabled. The 151 changed pixels matched the 151 opaque pixels in the game sprite. The hook uses addresses from this specific executable and Storm build. Other StarCraft versions need their own validation.
