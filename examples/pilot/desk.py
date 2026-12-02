"""X11 input and screenshots for the Chrome window used by the pilot."""

import math
import time

from PIL import ImageGrab
from Xlib import X, XK, display
from Xlib.ext import xtest


# In the published 1280×720 recording the game occupies this part of Chrome.
# Keep the rehearsed points in recording pixels and map them to the live viewer.
GAME_X, GAME_Y, GAME_WIDTH, GAME_HEIGHT = 218, 87, 843, 632


class Desktop:
    def __init__(self):
        self.x = display.Display()
        self.root = self.x.screen().root
        self.display_name = self.x.get_display_name()
        geometry = self.root.get_geometry()
        self.size = (geometry.width, geometry.height)

    def close(self):
        self.x.close()

    def point(self, x, y):
        left, top, width, height = self.surface
        return (round(left + (x - GAME_X) * width / GAME_WIDTH),
                round(top + (y - GAME_Y) * height / GAME_HEIGHT))

    def move_screen(self, x, y):
        xtest.fake_input(self.x, X.MotionNotify, root=self.root, x=round(x), y=round(y))
        self.x.sync()

    def move(self, x, y):
        self.move_screen(*self.point(x, y))

    def glide(self, x, y):
        end_x, end_y = self.point(x, y)
        pointer = self.root.query_pointer()
        dx, dy = end_x - pointer.root_x, end_y - pointer.root_y
        distance = math.hypot(dx, dy)
        duration = min(.22, .08 + distance / 2000) if distance >= 5 else 0
        steps = max(1, math.ceil(duration * 90))
        start = time.monotonic()
        for step in range(1, steps + 1):
            t = step / steps
            eased = t * t * (3 - 2 * t)
            time.sleep(max(0, start + duration * t - time.monotonic()))
            self.move_screen(pointer.root_x + dx * eased, pointer.root_y + dy * eased)

    def button(self, button, down):
        xtest.fake_input(self.x, X.ButtonPress if down else X.ButtonRelease, button)
        self.x.sync()

    def click(self, x, y, button=1):
        self.glide(x, y)
        time.sleep(.045)
        self.button(button, True)
        try:
            time.sleep(.032)
        finally:
            self.button(button, False)

    def drag(self, x1, y1, x2, y2):
        self.glide(x1, y1)
        time.sleep(.04)
        self.button(1, True)
        try:
            self.glide(x2, y2)
        finally:
            self.button(1, False)

    def key(self, name, duration=.028):
        keycode = self.x.keysym_to_keycode(XK.string_to_keysym(name))
        if not keycode:
            raise ValueError(f"Unknown X11 key: {name}")
        xtest.fake_input(self.x, X.KeyPress, keycode)
        self.x.sync()
        try:
            time.sleep(duration)
        finally:
            xtest.fake_input(self.x, X.KeyRelease, keycode)
            self.x.sync()

    def snap(self, box=None):
        return ImageGrab.grab(bbox=box, xdisplay=self.display_name)
