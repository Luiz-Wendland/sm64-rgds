#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reject known ROM-derived data in the AArch64 ELF. A negative scan is not clearance."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from prepare_rom import decompress_mio0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("rom", type=Path)
    args = parser.parse_args()
    elf = args.elf.read_bytes()
    rom = args.rom.read_bytes()
    spec = json.loads(Path(__file__).with_name("hud-us.json").read_text(encoding="utf-8"))
    if elf[:6] != b"\x7fELF\x02\x01" or elf[18:20] != b"\xb7\x00":
        parser.exit(1, "Expected a little-endian AArch64 ELF.\n")
    if hashlib.sha256(rom).hexdigest() != spec["rom_sha256"]:
        parser.exit(1, "Use the validated SM64 US ROM for the comparison.\n")
    print(f"ELF SHA-256: {hashlib.sha256(elf).hexdigest()}")
    matched = 0
    for name, base, offset, w, h, encoding in spec["sprites"]:
        size = w * h * 2
        original = decompress_mio0(rom, base, offset + size)[offset:offset + size]
        location = elf.find(original)
        if location >= 0:
            matched += 1
            print(f"Exact ROM match in ELF: {name} ({size} bytes at {location:#x})")
    geometry_size = 9972
    bob = decompress_mio0(rom, 0x3FC2B0, 0xE958 + geometry_size)[0xE958:0xE958 + geometry_size]
    samples = [
        ("BBH demo", rom[5741664:5741664 + 988], False),
        ("Mario animation 00 values", rom[0x4EC7A4:0x4EC7A4 + 2604], True),
        ("Bob-omb Battlefield collision", bob, True),
    ]
    for name, data, swap16 in samples:
        signature = b"".join(data[i:i + 2][::-1] for i in range(0, len(data), 2)) if swap16 else data
        location = elf.find(signature)
        if location >= 0:
            matched += 1
            print(f"Exact ROM-derived match in ELF: {name} ({len(signature)} bytes at {location:#x})")
    # In the PC donor GBI_FLOATS widens each N64 s16 position to a native float.
    # This sample detects world geometry even when textures and terrain are external.
    vertices = decompress_mio0(rom, 0x3FC2B0, 0xE528 + 256)[0xE528:0xE528 + 256]
    native_vertices = b"".join(struct.pack("<3fHhh4s2x", *vertex)
                               for vertex in struct.iter_unpack(">3hH2h4s", vertices))
    location = elf.find(native_vertices)
    if location >= 0:
        matched += 1
        print(f"Exact ROM-derived match in ELF: Bob-omb Battlefield render vertices "
              f"({len(native_vertices)} bytes at {location:#x})")
    symbols = subprocess.run(["readelf", "-sW", args.elf], check=True, text=True, capture_output=True).stdout
    groups = ("gMarioAnims", "gDemoInputs", "gSoundDataADSR", "gSoundDataRaw", "bob_seg7_collision_level")
    for name in groups:
        match = re.search(rf"^\s*\d+:\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s+\S+\s+(\S+)\s+{name}$",
                          symbols, re.MULTILINE)
        if match:
            print(f"Inspect remaining asset group: {name}, address={match[1]}, size={match[2]}, section={match[3]}")
    if matched:
        sys.exit("REJECTED: ROM-derived bytes present. Do not distribute this ELF.")
    print("INCONCLUSIVE: no selected samples matched; review all linked sections, recipes and ZIP entries.")
    sys.exit(2)


if __name__ == "__main__":
    main()
