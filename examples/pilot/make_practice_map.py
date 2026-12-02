"""Build the recording's Terran practice map using settings from your own classic SCM."""

import argparse
from pathlib import Path
import random
import struct
import subprocess
from tempfile import TemporaryDirectory


def scenario(reference):
    settings = {}
    offset = 0
    while offset < len(reference):
        tag, length = struct.unpack_from('<4sI', reference, offset)
        offset += 8
        if offset + length > len(reference):
            raise ValueError('Truncated section in reference map')
        settings[tag] = reference[offset:offset + length]
        offset += length

    result = bytearray()

    def section(tag, data):
        result.extend(tag + struct.pack('<I', len(data)) + data)

    # Original 64×64 jungle practice field. Only validation and game-setting
    # tables come from the reference map. Positions are in StarCraft map pixels.
    rng = random.Random(1202)
    terrain = b''.join(struct.pack('<H', rng.choice((128, 129, 130, 131, 133))) for _ in range(64 * 64))
    owners = bytes([6, 5] + [0] * 10)
    section(b'VER ', struct.pack('<H', 59))
    section(b'IVER', struct.pack('<H', 10))
    section(b'VCOD', settings[b'VCOD'])
    section(b'IOWN', owners)
    section(b'OWNR', owners)
    section(b'ERA ', struct.pack('<H', 4))
    section(b'DIM ', struct.pack('<HH', 64, 64))
    section(b'SIDE', bytes([1, 1] + [0] * 10))
    section(b'MTXM', terrain)
    for tag in (b'PUNI', b'UPGR', b'PTEC'):
        section(tag, settings[tag])

    units = []

    def place(kind, owner, x, y, minerals=0):
        entry = bytearray(36)
        struct.pack_into('<IHHHHHHBBBBI', entry, 0, len(units) + 1, x, y, kind, 0,
                         16 if minerals else 0, 18 if minerals else 0,
                         owner, 100 if minerals else 0, 0, 0, minerals)
        units.append(entry)

    start, command_center, scv, mineral_field = 214, 106, 7, 176
    place(start, 0, 896, 896)
    place(command_center, 0, 896, 896)
    for x in (830, 870, 910, 950):
        place(scv, 0, x, 983)
    for x, y in ((688, 798), (688, 830), (688, 862), (688, 894), (688, 926), (688, 958), (704, 990)):
        place(mineral_field, 11, x, y, 5000)
    place(start, 1, 1600, 1536)
    place(command_center, 1, 1600, 1536)
    place(scv, 1, 1600, 1623)
    section(b'UNIT', b''.join(units))
    section(b'TILE', terrain)
    section(b'DD2 ', b'')
    section(b'THG2', b'')
    section(b'MASK', b'\xff' * (64 * 64))
    title = b'Terran Cursor Practice\0'
    section(b'STR ', struct.pack('<HHH', 2, 6, 6 + len(title)) + title + b'Practice opening with 250 starting minerals\0')
    section(b'UPRP', bytes(1280))
    section(b'UPUS', bytes(64))
    locations = bytearray(1280)
    struct.pack_into('<IIIIHH', locations, 0, 844, 844, 948, 948, 0, 0)
    struct.pack_into('<IIIIHH', locations, 63 * 20, 0, 0, 64 * 32, 64 * 32, 0, 0)
    section(b'MRGN', locations)

    trigger = bytearray(2400)
    trigger[15] = 22  # Always.
    struct.pack_into('<I', trigger, 320 + 20, 250)
    trigger[320 + 26] = 26  # Set Resources (minerals).
    trigger[320 + 27] = 7   # Set To.
    struct.pack_into('<I', trigger, 352, 1)
    trigger[352 + 26] = 10  # Center View on the Command Center (location 1).
    trigger[2372] = 1       # Player 1.
    section(b'TRIG', trigger)
    section(b'MBRF', b'')
    section(b'SPRP', struct.pack('<HH', 1, 2))
    section(b'FORC', bytes([0, 1] + [0] * 18))
    for tag in (b'UNIS', b'UPGS', b'TECS'):
        section(tag, settings[tag])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path, help='classic .scm from your game installation')
    parser.add_argument('output', type=Path, help='new .scm in your game’s maps directory')
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        work = Path(temp)
        member = 'staredit/scenario.chk'
        subprocess.run(['smpq', '-x', str(args.reference.resolve()), member], cwd=work, check=True)
        chk = work / member
        try:
            data = scenario(chk.read_bytes())
        except (KeyError, ValueError, struct.error) as error:
            parser.error(f'Expected a classic .scm with standard unit and upgrade settings: {error}')
        chk.write_bytes(data)
        archive = work / 'practice.scm'
        subprocess.run(['smpq', '-c', '-M', '1', '-C', 'none', str(archive), member], cwd=work, check=True)
        packed_map = archive.read_bytes()
        with args.output.open('xb') as output:
            output.write(packed_map)


if __name__ == '__main__':
    main()
