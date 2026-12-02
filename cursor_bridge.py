#!/usr/bin/env python3
"""Export the visible StarCraft v1.10 sprite as an X11 cursor for stock Voxl."""

import argparse
import ctypes as c
import os
from pathlib import Path
import struct
import time

ACTIVE_GRP = 0x63D8EC
ANIMATION_COUNTER = 0x63D8F8
CURSOR_VISIBLE = 0x6B5578
STORM_PALETTE_OFFSET = 0x3EA50
ORIGIN = 63
MAX_SIZE = 128

Window = c.c_ulong
Cursor = c.c_ulong
Display = c.c_void_p

class CursorBitmap(c.Structure):
    _fields_ = [
        ("version", c.c_uint),
        ("size", c.c_uint),
        ("width", c.c_uint),
        ("height", c.c_uint),
        ("xhot", c.c_uint),
        ("yhot", c.c_uint),
        ("delay", c.c_uint),
        ("pixels", c.POINTER(c.c_uint32)),
    ]

class VisibleCursor(c.Structure):
    _fields_ = [
        ("x", c.c_short),
        ("y", c.c_short),
        ("width", c.c_ushort),
        ("height", c.c_ushort),
        ("xhot", c.c_ushort),
        ("yhot", c.c_ushort),
        ("serial", c.c_ulong),
        ("pixels", c.POINTER(c.c_ulong)),
    ]

x11 = c.CDLL("libX11.so.6")
xcursor = c.CDLL("libXcursor.so.1")
fixes = c.CDLL("libXfixes.so.3")
x11.XOpenDisplay.argtypes = [c.c_char_p]
x11.XOpenDisplay.restype = Display
x11.XQueryTree.argtypes = [
    Display, Window, c.POINTER(Window), c.POINTER(Window),
    c.POINTER(c.POINTER(Window)), c.POINTER(c.c_uint),
]
x11.XFree.argtypes = [c.c_void_p]
x11.XDefineCursor.argtypes = [Display, Window, Cursor]
x11.XFreeCursor.argtypes = [Display, Cursor]
x11.XSync.argtypes = [Display, c.c_int]
xcursor.XcursorImageCreate.argtypes = [c.c_int, c.c_int]
xcursor.XcursorImageCreate.restype = c.POINTER(CursorBitmap)
xcursor.XcursorImageLoadCursor.argtypes = [Display, c.POINTER(CursorBitmap)]
xcursor.XcursorImageLoadCursor.restype = Cursor
xcursor.XcursorImageDestroy.argtypes = [c.POINTER(CursorBitmap)]
fixes.XFixesGetCursorImage.argtypes = [Display]
fixes.XFixesGetCursorImage.restype = c.POINTER(VisibleCursor)

def decode_row(row, width):
    pixels = []
    index = 0
    while len(pixels) < width:
        token = row[index]
        index += 1
        if token & 0x80:
            length = token & 0x7F
            pixels.extend([None] * length)
        elif token & 0x40:
            length = token & 0x3F
            pixels.extend([row[index]] * length)
            index += 1
        else:
            length = token
            pixels.extend(row[index:index + length])
            index += length
        if length == 0 or len(pixels) > width:
            raise ValueError("Invalid cursor run")
    return pixels

class StarCraft:
    def __init__(self, pid):
        directory = Path(f"/proc/{pid}")
        mappings = (directory / "maps").read_text().splitlines()
        if not any(line.endswith("/starcraft-local-cursor.exe") for line in mappings):
            raise ValueError("The selected process is not the experimental game")
        storm = next((line.split(None, 5) for line in mappings
                      if line.lower().endswith("/storm.dll")
                      and line.split()[2] == "00000000"), None)
        if storm is None:
            raise ValueError("The selected process has not loaded Storm.dll")
        self.palette_address = int(storm[0].split("-")[0], 16) + STORM_PALETTE_OFFSET
        self.fd = os.open(directory / "mem", os.O_RDONLY)
        if self.read(0x43EC50, 3) != b"\xc2\x08\x00":
            raise ValueError("The game's original cursor drawing is still active")

    def read(self, address, length):
        data = os.pread(self.fd, length, address)
        if len(data) != length:
            raise ValueError("Incomplete game cursor read")
        return data

    def snapshot(self):
        address = struct.unpack("<I", self.read(ACTIVE_GRP, 4))[0]
        tick = struct.unpack("<I", self.read(ANIMATION_COUNTER, 4))[0]
        if not address or not self.read(CURSOR_VISIBLE, 1)[0]:
            return (1, 1, 0, 0, (0,))
        count, _, _ = struct.unpack("<HHH", self.read(address, 6))
        if not 1 <= count <= 256:
            raise ValueError("Invalid cursor frame count")
        entry = address + 6 + (tick % count) * 8
        x, y, width, height, rows = struct.unpack("<BBBBI", self.read(entry, 8))
        if not 1 <= width <= MAX_SIZE or not 1 <= height <= MAX_SIZE:
            raise ValueError("Invalid cursor frame size")
        line_offsets = struct.unpack(f"<{height}H", self.read(rows, height * 2))
        if min(line_offsets) < height * 2 or max(line_offsets) > 32768:
            raise ValueError("Invalid cursor line table")
        palette = self.read(self.palette_address, 256 * 4)
        colors = [
            0xFF000000 | (palette[i] << 16) | (palette[i + 1] << 8) | palette[i + 2]
            for i in range(0, len(palette), 4)
        ]
        left, top = min(x, ORIGIN), min(y, ORIGIN)
        right, bottom = max(x + width, ORIGIN + 1), max(y + height, ORIGIN + 1)
        canvas_width, canvas_height = right - left, bottom - top
        if canvas_width > MAX_SIZE or canvas_height > MAX_SIZE:
            raise ValueError("Invalid cursor hotspot")
        bitmap = [0] * (canvas_width * canvas_height)
        for row, offset in enumerate(line_offsets):
            line = decode_row(self.read(rows + offset, width * 2), width)
            start = (row + y - top) * canvas_width + x - left
            bitmap[start:start + width] = [0 if i is None else colors[i] for i in line]
        return (canvas_width, canvas_height, ORIGIN - left, ORIGIN - top, tuple(bitmap))

def descendants(display, window):
    root, parent, count = Window(), Window(), c.c_uint()
    children = c.POINTER(Window)()
    found = [window]
    if x11.XQueryTree(display, window, c.byref(root), c.byref(parent),
                       c.byref(children), c.byref(count)):
        ids = [children[i] for i in range(count.value)]
        if children:
            x11.XFree(children)
        for child in ids:
            found.extend(descendants(display, child))
    return found

def visible_shape(display):
    image = fixes.XFixesGetCursorImage(display)
    if not image:
        return None
    try:
        info = image.contents
        pixels = tuple(info.pixels[i] & 0xFFFFFFFF for i in range(info.width * info.height))
        return (info.width, info.height, info.xhot, info.yhot, pixels)
    finally:
        x11.XFree(image)

def publish(display, window, sprite):
    width, height, xhot, yhot, pixels = sprite
    image = xcursor.XcursorImageCreate(width, height)
    if not image:
        raise RuntimeError("Xcursor image allocation failed")
    try:
        image.contents.xhot, image.contents.yhot = xhot, yhot
        values = (c.c_uint32 * len(pixels))(*pixels)
        c.memmove(image.contents.pixels, values, c.sizeof(values))
        cursor = xcursor.XcursorImageLoadCursor(display, image)
    finally:
        xcursor.XcursorImageDestroy(image)
    if not cursor:
        raise RuntimeError("Xcursor upload failed")
    for child in descendants(display, window):
        x11.XDefineCursor(display, child, cursor)
    x11.XSync(display, 0)
    x11.XFreeCursor(display, cursor)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int, help="Linux PID of the patched game")
    parser.add_argument("window", type=lambda value: int(value, 0), help="X11 game window ID")
    parser.add_argument("--once", action="store_true", help="Read and report one sprite without publishing it")
    args = parser.parse_args()
    game = StarCraft(args.pid)
    if args.once:
        width, height, xhot, yhot, bitmap = game.snapshot()
        opaque = sum(pixel >> 24 != 0 for pixel in bitmap)
        print(f"{width}x{height}, hotspot {xhot},{yhot}, {opaque} opaque pixels")
        return
    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("Experimental X11 display is unavailable")
    window = args.window
    previous = None
    changes, resets, invalid = 0, 0, 0
    last_log = time.monotonic()
    while True:
        try:
            sprite = game.snapshot()
        except (ValueError, IndexError, OSError) as error:
            invalid += 1
            if invalid == 120:
                raise RuntimeError("Game cursor remained unavailable") from error
            time.sleep(1 / 30)
            continue
        invalid = 0
        if sprite != previous:
            publish(display, window, sprite)
            previous = sprite
            changes += 1
        elif sprite != visible_shape(display):
            publish(display, window, sprite)
            resets += 1
        if time.monotonic() - last_log > 5:
            active = sum(pixel >> 24 != 0 for pixel in sprite[4])
            print(f"cursor {sprite[0]}x{sprite[1]}, hotspot {sprite[2]},{sprite[3]}, "
                  f"{active} opaque pixels, {changes} shape changes, {resets} reapplications",
                  flush=True)
            last_log = time.monotonic()
        time.sleep(1 / 30)

if __name__ == "__main__":
    main()
