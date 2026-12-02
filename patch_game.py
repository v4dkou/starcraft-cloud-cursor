#!/usr/bin/env python3
"""Make a StarCraft v1.10 test copy that leaves cursor composition to X11."""
from hashlib import sha256
from pathlib import Path
import sys

ORIGINAL_SHA256 = "ab8e6e80e3aa91d2a86f960e107dba6b921417f6dfeccf8209ceaf7e58c4672f"
CURSOR_BLIT_OFFSET = 0x3EC50
ORIGINAL_PROLOGUE = bytes.fromhex("83ec10")
RETURN_WITH_STACK_CLEANUP = bytes.fromhex("c20800")

def main():
    original, experiment = map(Path, sys.argv[1:])
    image = original.read_bytes()
    if sha256(image).hexdigest() != ORIGINAL_SHA256:
        raise SystemExit("The source must match the StarCraft v1.10 test build")
    start = CURSOR_BLIT_OFFSET
    end = start + len(ORIGINAL_PROLOGUE)
    if image[start:end] != ORIGINAL_PROLOGUE:
        raise SystemExit("The cursor blitter prologue did not match")
    with experiment.open("xb") as output:
        output.write(image[:start])
        output.write(RETURN_WITH_STACK_CLEANUP)
        output.write(image[end:])

if __name__ == "__main__":
    main()
