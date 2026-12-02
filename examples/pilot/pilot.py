"""Play and record the 30-second Terran opening through a signed Voxl tab."""

import argparse
from contextlib import closing, contextmanager
import json
import math
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageChops, ImageStat

from desk import Desktop
from record_browser import Browser


HUD_BOX = (792, 90, 811, 110)  # Mineral icon in the published recording.
MOVIE = Path(__file__).resolve().parents[2] / 'media' / 'starcraft-opening.mp4'


def hud_reference():
    left, top, right, bottom = HUD_BOX
    width, height = right - left, bottom - top
    pixels = subprocess.check_output([
        'ffmpeg', '-v', 'error', '-ss', '2', '-i', str(MOVIE), '-frames:v', '1',
        '-vf', f'format=rgb24,crop={width}:{height}:{left}:{top}',
        '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1',
    ])
    return Image.frombytes('RGB', (width, height), pixels)


def locate_game(browser, desk):
    browser.send('Page.bringToFront')
    ready = browser.evaluate('''(() => {
        const surface = document.getElementById('surface');
        if (!surface?.style.cursor.includes('data:image/png') || !document.getElementById('screen')
            || devicePixelRatio !== 1) return false;
        window.pilotBounds = new Promise(resolve => {
            const listener = event => {
                const r = surface.getBoundingClientRect();
                resolve([event.screenX - event.clientX + r.x, event.screenY - event.clientY + r.y,
                         r.width, r.height]);
            };
            window.addEventListener('pointermove', listener, {capture: true, once: true});
            setTimeout(() => { window.removeEventListener('pointermove', listener, true); resolve(null); }, 3000);
        });
        return true;
    })()''')
    if not ready:
        raise RuntimeError('Open the live Voxl viewer with its game cursor at 100% zoom and display scale')
    width, height = desk.size
    desk.move_screen(width // 2, height // 2)
    desk.move_screen(width // 2 + 1, height // 2)
    bounds = browser.evaluate('window.pilotBounds')
    if not bounds:
        raise RuntimeError('Chrome did not receive the pointer on this X11 display')
    left, top, w, h = bounds
    visible = left >= -1 and top >= -1 and left + w <= width + 1 and top + h <= height + 1
    if h <= 0 or abs(w / h - 4 / 3) > .01 or not visible:
        raise RuntimeError('The whole 4:3 game surface must be visible on the recording display')
    desk.surface = bounds


@contextmanager
def recording_tab(browser):
    # Voxl has already connected. Keep the signed capability out of Chrome's
    # address bar in the recording, and restore the original URL afterwards.
    browser.evaluate('''(() => {
        const url = location.href, state = history.state;
        const note = document.createElement('aside');
        note.id = 'starcraft-pilot-note';
        const margin = document.getElementById('surface').getBoundingClientRect().left;
        note.style.cssText = `position:fixed;left:14px;top:88px;width:${Math.min(195, margin-24)}px;
            padding:12px;box-sizing:border-box;color:#f0f6ff;background:#111820;border-left:3px solid #8be0a1;
            font:14px/1.5 system-ui,sans-serif;white-space:pre-line;pointer-events:none;z-index:2147483647`;
        note.hidden = margin < 145;
        history.replaceState(state, '', location.origin + '/');
        document.body.appendChild(note);
        window.restorePilotTab = () => {
            clearInterval(window.pilotSampler);
            note.remove(); history.replaceState(state, '', url);
            delete window.pilotSampler; delete window.pilotSamples; delete window.pilotBounds;
            delete window.restorePilotTab;
        };
    })()''')
    try:
        yield
    finally:
        browser.evaluate('window.restorePilotTab()')


def caption(browser, text):
    browser.evaluate(f"document.getElementById('starcraft-pilot-note').textContent = {json.dumps(text)}")


@contextmanager
def capture(desk, output):
    width, height = desk.size
    with (output / 'ffmpeg.log').open('x') as log:
        recorder = subprocess.Popen([
            'ffmpeg', '-hide_banner', '-loglevel', 'info', '-n', '-f', 'x11grab',
            '-framerate', '60', '-thread_queue_size', '256', '-draw_mouse', '1',
            '-video_size', f'{width}x{height}', '-i', desk.display_name, '-an',
            '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-preset', 'ultrafast',
            '-crf', '17', '-threads', '5', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
            '-enc_time_base', '1:1000', '-movflags', '+faststart', '-t', '60', str(output / 'opening.mp4'),
        ], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, start_new_session=True)
        try:
            time.sleep(.8)
            if recorder.poll() is not None:
                raise RuntimeError(f'Screen capture failed to start. See {log.name}')
            yield
        finally:
            try:
                recorder.communicate(b'q\n', timeout=10)
            except subprocess.TimeoutExpired:
                recorder.kill()
                recorder.wait()
                raise
            if recorder.returncode:
                raise RuntimeError(f'FFmpeg exited with {recorder.returncode}. See {log.name}')


def play(browser, desk, output, reference):
    caption(browser, 'TERRAN PRACTICE\n250 starting minerals\n\nAgent controlling Chrome')
    desk.click(929, 600)  # Start on the mission briefing screen.
    box = (*desk.point(*HUD_BOX[:2]), *desk.point(*HUD_BOX[2:]))
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        sample = desk.snap(box).convert('RGB').resize(reference.size)
        if sum(ImageStat.Stat(ImageChops.difference(sample, reference)).mean) / 3 < 20:
            break
        time.sleep(.026)
    else:
        raise RuntimeError('Timed out waiting for the first playable frame')

    start = time.monotonic()
    events = []

    def at(seconds):
        time.sleep(max(0, start + seconds - time.monotonic()))

    def mark(action):
        elapsed = round(time.monotonic() - start, 3)
        events.append({'seconds': elapsed, 'action': action})
        print(f'{elapsed:6.2f}s  {action}', flush=True)

    mark('game HUD visible')
    desk.snap().save(output / 'first-frame.png')
    browser.evaluate('''window.pilotSamples = []; window.pilotSampler = setInterval(() => {
        if (window.voxlStats) window.pilotSamples.push({...window.voxlStats, at: Date.now()});
    }, 1000); true''')
    at(.20)
    desk.drag(525, 438, 679, 489)
    desk.click(365, 382, button=3)
    mark('assigned initial SCVs to minerals')
    caption(browser, 'TERRAN PRACTICE\n250 starting minerals\n\n1  Send SCVs to minerals')

    at(2.0)
    desk.click(640, 344)  # Command Center.
    at(2.65)
    desk.click(905, 580)  # Train SCV.
    at(3.32)
    desk.click(905, 580)
    mark('queued two SCVs')
    caption(browser, 'TERRAN PRACTICE\n250 starting minerals\n\n2  Train more SCVs')
    at(4.15)
    desk.snap().save(output / 'scvs-queued.png')

    at(5.0)
    desk.click(711, 461)  # Select a worker, open Build, then select Barracks.
    at(5.62)
    desk.key('b')
    at(6.23)
    desk.key('b')
    at(7.0)
    desk.glide(829, 353)
    at(7.48)
    desk.click(829, 353)
    mark('sent Barracks placement')
    caption(browser, 'TERRAN PRACTICE\n250 starting minerals\n\n3  Build a Barracks')
    at(10.5)
    desk.snap().save(output / 'barracks.png')
    at(11.8)
    desk.glide(705, 300)
    desk.key('Right', duration=.235)
    time.sleep(.7)
    desk.click(298, 619)  # Recenter via the minimap.
    time.sleep(.6)
    desk.glide(705, 304)
    at(18)
    desk.snap().save(output / 'progress.png')
    at(29.92)
    desk.snap().save(output / 'end.png')
    at(30)
    samples = browser.evaluate('clearInterval(window.pilotSampler); window.pilotSamples')

    with browser.paused_video():
        mark('video worker paused')
        caption(browser, 'VIDEO WORKER PAUSED\n\nThe game image is frozen.\nThe local cursor keeps moving.')
        motion_start = time.monotonic()
        for i in range(145):
            t = i * .018
            desk.move(830 + 49 * math.sin(15 * t), 304 + 32 * math.sin(28 * t))
            time.sleep(max(0, motion_start + t + .018 - time.monotonic()))
        time.sleep(.32)
    mark('video worker resumed')
    (output / 'trace.json').write_text(json.dumps({'events': events, 'voxl': samples}, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='new directory for the video, screenshots, and trace')
    parser.add_argument('--cdp-port', type=int, default=9222, help='local Chrome debugging port (default: 9222)')
    args = parser.parse_args()
    reference = hud_reference()
    with closing(Browser(args.cdp_port)) as browser, closing(Desktop()) as desk:
        locate_game(browser, desk)
        args.output.mkdir(parents=True, exist_ok=False)
        with recording_tab(browser), capture(desk, args.output):
            play(browser, desk, args.output, reference)


if __name__ == '__main__':
    main()
