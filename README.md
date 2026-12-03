# StarCraft with a browser-local cursor

Play your own StarCraft v1.10 in a Run Cloud sandbox. The game streams through the built-in signed desktop viewer, with an animated cursor that moves locally in Chrome.

[![Chrome showing the frozen StarCraft frame and its local cursor](media/poster.jpg)](media/starcraft-browser-opening.mp4)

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

### Two players in one sandbox

For multiplayer, install Node.js 22 or newer and set `RUN_CLOUD_API_KEY`. Use the same game directory and ISO as above.

```bash
npm ci --prefix examples/multiplayer
./play.sh /path/to/installed/Starcraft /path/to/disc.iso --multiplayer
```

The launcher prints a private browser link for each player. Player 1 uses the built-in desktop viewer. Player 2 has a separate Voxl stream and input over a temporary HTTPS tunnel with its own password. Player 2’s audio is disabled. Keep both links private and leave the launcher running while you play.

In both windows, choose **Multiplayer**, choose the same edition of StarCraft, then select **Local Area Network (UDP)**. Create a lobby in Player 1 and join it from Player 2. Each game gets its own Wine prefix, X11 display, and IP address. A private virtual Ethernet link carries LAN discovery and game traffic between them inside the sandbox.

## How it works

1. `patch_game.py` checks the exact game build. It replaces the software cursor blitter in a new executable while the game continues updating cursor type, animation and visibility.
2. `cursor_bridge.py` reads the game’s current cursor sprite and Storm palette. It decodes the indexed image and publishes an X11 cursor with the game’s original hotspot.
3. Stock Voxl reads XFixes cursor changes and sends shape updates to the browser. It streams clean video frames separately. Chrome renders the cursor at the local pointer position.
4. Commands still travel back to the game. Game feedback and cursor shape changes arrive over the stream.

## Recordings

The browser pilot sends SCVs to mine, trains two more, and starts a Barracks. The full 1280×720 Chrome capture runs at 60 fps, with a longest frame interval of 22 ms. In the same playfield crop, the 95th-percentile gap between visible updates fell from 133 ms in the earlier take to 67 ms in the new one. At the end, DevTools pauses the video worker while the browser-local cursor keeps moving. [Chrome recording](media/starcraft-browser-opening.mp4) · [Frame pacing measurements](media/pilot-recording-measurements.json)

The SDK pilot records the same opening directly from the sandbox’s 640×480 X11 display at 60 fps. [SDK recording](media/starcraft-sdk-opening.mp4)

The earlier Chrome take measured a median click-to-visible response of 391 ms over seven clicks on its authenticated development route. [Earlier recording](media/starcraft-opening.mp4) · [Earlier measurements](media/measurements.json)

### Run the gameplay pilot

Both examples replay the same opening. The pilot clicks **Start**, watches for the mineral HUD, and runs a shared sequence timed from the first playable frame. It sends the starting SCVs to mine, queues two more workers at the Command Center, and places a Barracks. At 30 seconds it moves the pointer in a figure eight. [Shared sequence](examples/opening.json)

Install Python 3, `smpq`, and FFmpeg on the machine running the pilot. Create the practice map **before** starting the launcher so it goes into the private upload. The generator reads the settings from your own classic map and creates a new map with the recorded layout and 250 starting minerals. [Map generator](examples/make_practice_map.py)

```bash
game_dir=/path/to/installed/Starcraft
python3 examples/make_practice_map.py \
  "$game_dir/maps/BroodWar/WebMaps/(8)Big Game Hunters.scm" "$game_dir/maps/Cursor Practice.scm"
./play.sh "$game_dir" /path/to/disc.iso
```

In StarCraft, choose **Single Player → Play Custom** and select **Cursor Practice.scm** with **Use Map Settings**. For a fresh player profile, start the map once, clear **Show Tips at Startup**, and set game speed to **Fastest** under **Options → Speed**. Quit the mission, reopen the map, and leave it at the briefing with **Start** visible.

#### Browser pilot

Use this example to record the whole browser and show the local cursor while Voxl’s video worker is paused. On Linux, use a dedicated X11 display with FFmpeg’s `x11grab` and `libx264`. The published take used 1280×720. Open a single Chrome or Chromium window on that display at 100% zoom, then paste the signed viewer link from `play.sh` into its tab. [Browser pilot](examples/browser-pilot/pilot.py)

```bash
python3 -m venv .venv
.venv/bin/python -m pip install Pillow python-xlib 'websockets>=14'
google-chrome --ozone-platform=x11 --force-device-scale-factor=1 --start-maximized \
  --no-first-run --no-default-browser-check --remote-debugging-port=9222 \
  --user-data-dir="$(mktemp -d)" about:blank
```

In another terminal with Chrome’s `DISPLAY` and `XAUTHORITY`, run the pilot with a new output directory.

```bash
.venv/bin/python examples/browser-pilot/pilot.py ~/starcraft-browser-take-01
```

The output contains `opening.mp4`, screenshots of the opening, and `trace.json` with action times and Voxl statistics. During capture the address bar shows the viewer’s origin. The pilot restores the signed URL when capture finishes.

#### SDK pilot

Use Node.js 22 or later and set `RUN_CLOUD_API_KEY` for the account that owns the sandbox. Set `sandbox_id` to the ID printed by `play.sh`. To reach the briefing without a browser, inspect the desktop with `runcloud sandbox screenshot "$sandbox_id" --output screen.png` and navigate with `runcloud sandbox click "$sandbox_id" X Y` and `runcloud sandbox key "$sandbox_id" Return`. [SDK pilot](examples/sdk-pilot/pilot.ts)

```bash
sandbox_id=sbx_your_sandbox_id
runcloud sandbox exec "$sandbox_id" 'apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg'
npm ci --prefix examples/sdk-pilot
node --experimental-strip-types examples/sdk-pilot/pilot.ts "$sandbox_id" ~/starcraft-sdk-take-01
```

The SDK takes a briefing screenshot, then runs the timed actions on the sandbox’s X11 display in a single command. FFmpeg records the 640×480 guest screen with its cursor, and the SDK downloads `opening.mp4`, screenshots, and `trace.json`. Use the browser pilot to demonstrate the browser-local cursor over paused video or to collect Voxl statistics.
