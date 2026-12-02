# StarCraft with a browser-local cursor

Play your own StarCraft v1.10 in a Run Cloud sandbox. The game streams through the built-in signed desktop viewer, with an animated cursor that moves locally in Chrome.

[![Chrome showing the frozen StarCraft frame and its local cursor](media/poster.jpg)](media/starcraft-opening.mp4)

## Play on Run Cloud

Source your own legally obtained copy of StarCraft. Supply the installed game directory and an ISO of your disc. The cursor patch requires the exact 32-bit v1.10 executable pinned in [patch_game.py](patch_game.py). Keep your game files outside this checkout.

Use Bash, `tar`, `jq` and the Run Cloud CLI. Sign in with `runcloud login` or set `RUN_CLOUD_API_KEY`.

```bash
git clone https://github.com/v4dkou/starcraft-cloud-cursor.git
cd starcraft-cloud-cursor
./play.sh /path/to/installed/Starcraft /path/to/disc.iso
```

Allow a few minutes for the private upload and Wine installation. The launcher imports the game's `.reg` files and prints a signed link to open in Chrome. Leave the launcher running while you play. It destroys the sandbox when you press Ctrl-C or reach the one-hour limit.

Run Cloud also sets a one-hour timeout. If the launcher is killed before it can clean up, the timeout pauses the sandbox. Run `runcloud sandbox rm <sandbox-id>` to remove it.

Append `--gpu` to select `runcloud/desktop-gpu` when the GPU desktop image is available on your account. Both profiles stream the game's 640×480 screen through Run Cloud's built-in Voxl viewer.

## How it works

1. `patch_game.py` checks the exact game build. It replaces the software cursor blitter in a new executable while the game continues updating cursor type, animation and visibility.
2. `cursor_bridge.py` reads the game’s current cursor sprite and Storm palette. It decodes the indexed image and publishes an X11 cursor with the game’s original hotspot.
3. Stock Voxl reads XFixes cursor changes and sends shape updates to the browser. It streams clean video frames separately. Chrome renders the cursor at the local pointer position.
4. Commands still travel back to the game. Game feedback and cursor shape changes arrive over the stream.

## Recording

An agent played the opening in Chrome, sent SCVs to mine, trained two more, and started a Barracks. FFmpeg captured the full browser window at 60 fps. While DevTools paused the video worker, the game frame froze and the cursor kept moving.

On the recording's authenticated dev route, the median click-to-visible response was 391 ms over seven clicks. The playfield showed a median of 16.5 distinct visual updates per second and a 133 ms 95th-percentile gap. [Recording](media/starcraft-opening.mp4) · [Raw measurements](media/measurements.json)

### Run the gameplay pilot

The [pilot](examples/pilot/pilot.py) replays the recorded opening on the Terran practice map. It clicks **Start**, watches for the mineral icon in a screenshot, and times its moves from the first playable frame. It drags over the starting SCVs, right-clicks the minerals, queues two workers at the Command Center, and sends `B`, `B` to place a Barracks. At 30 seconds it pauses Voxl’s video worker through Chrome DevTools and moves the real X11 pointer in a figure eight. [X11 input](examples/pilot/desk.py) · [Chrome controls](examples/pilot/record_browser.py)

On Linux, install FFmpeg with `x11grab` and `libx264`, `smpq`, and Chrome or Chromium. From the repo root, create the practice map **before** starting the launcher so it goes into the private upload. The [map generator](examples/pilot/make_practice_map.py) reads the game settings from your own classic map and creates a new map with the recorded layout and 250 starting minerals.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install Pillow python-xlib 'websockets>=14'
game_dir=/path/to/installed/Starcraft
.venv/bin/python examples/pilot/make_practice_map.py \
  "$game_dir/maps/BroodWar/WebMaps/(8)Big Game Hunters.scm" "$game_dir/maps/Cursor Practice.scm"
./play.sh "$game_dir" /path/to/disc.iso
```

On the recording machine, use a dedicated X11 display. FFmpeg captures that whole display, including the browser frame. The published take used 1280×720. Open a single Chrome window on that display at 100% zoom, then paste the signed viewer link from `play.sh` into its tab.

```bash
google-chrome --ozone-platform=x11 --force-device-scale-factor=1 --start-maximized \
  --no-first-run --no-default-browser-check --remote-debugging-port=9222 \
  --user-data-dir="$(mktemp -d)" about:blank
```

In StarCraft, choose **Single Player → Play Custom**, select **Cursor Practice.scm** with **Use Map Settings**, and leave the mission briefing open with **Start** visible. Use **Fastest** game speed to match the video. In another terminal with Chrome’s `DISPLAY` and `XAUTHORITY`, run the pilot with a new output directory.

```bash
.venv/bin/python examples/pilot/pilot.py ~/starcraft-take-01
```

The output contains `opening.mp4`, screenshots of the opening, and `trace.json` with action times and Voxl statistics. During capture the address bar shows the viewer’s origin. The pilot restores the signed URL when capture finishes.
