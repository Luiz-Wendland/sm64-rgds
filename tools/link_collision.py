#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Replace selected constant-object spans with writable NOBITS reservations before linking."""

import argparse
from collections import defaultdict
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from collision_recipe import load


def verify(elf, rows, readelf):
    sections = subprocess.check_output([readelf, "-WS", elf], text=True)
    section = re.search(
        r"\[\s*(\d+)\]\s+\.banana_collision\s+NOBITS\s+([0-9a-f]+)\s+\S+\s+([0-9a-f]+)\s+\S+\s+WA\s",
        sections,
    )
    if not section:
        raise ValueError("Missing writable NOBITS collision reservation")
    index, addr, size = section.groups()
    start, size = int(addr, 16), int(size, 16)
    if start % 4096 or size % 4096:
        raise ValueError("Collision reservation is not page isolated on RG DS Plus")
    data = Path(elf).read_bytes()
    if data[:6] != b"\x7fELF\x02\x01" or data[18:20] != b"\xb7\x00":
        raise ValueError("Expected AArch64 ELF")
    phoff, = struct.unpack_from("<Q", data, 32)
    phentsize, phnum = struct.unpack_from("<HH", data, 54)
    segments = [struct.unpack_from("<II6Q", data, phoff + i * phentsize) for i in range(phnum)]
    load_segments = [p for p in segments if p[0] == 1]
    if any(start < p[3] + p[5] and p[3] < start + size for p in load_segments):
        raise ValueError("Collision reservation overlaps file-backed bytes")
    if not any(p[1] == 6 and p[3] <= start and start + size <= p[3] + p[6] for p in load_segments):
        raise ValueError("Collision reservation is not wholly inside a non-executable RW segment")
    if any(p[0] == 0x6474E552 and start < p[3] + p[6] and p[3] < start + size for p in segments):
        raise ValueError("Collision reservation overlaps GNU RELRO")
    symbols = subprocess.check_output([readelf, "-Ws", elf], text=True)
    seen = {}
    for line in symbols.splitlines():
        fields = line.split()
        if len(fields) == 8 and fields[6] == index and fields[3] == "OBJECT":
            seen[fields[7]] = (int(fields[1], 16), int(fields[2], 0))
    endpoints = []
    for _, name, _, _, length, _ in rows:
        address, linked_size = seen.get(name, (0, 0))
        if length != linked_size or not start <= address <= start + size - length:
            raise ValueError(f"Wrong collision reservation for {name}")
        endpoints.append((address, address + length))
    endpoints.sort()
    if any(a[1] > b[0] for a, b in zip(endpoints, endpoints[1:])):
        raise ValueError("Overlapping collision symbols")
    print(f"Verified writable NOBITS: {len(rows)} collision spans, {sum(r[4] for r in rows)} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--objcopy", required=True)
    parser.add_argument("--readelf", default="readelf")
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    rows = load(root / "collision-us.inc")
    levels = defaultdict(list)
    for level, name, *_ in rows:
        levels[level].append(name)
    if len(args.command) < 2 or args.command[0] != "--":
        parser.error("expected -- followed by the native link command")
    command = args.command[1:]
    with tempfile.TemporaryDirectory(prefix="collision-link-", dir=args.build) as directory:
        for level, names in levels.items():
            object_file = args.build / "levels" / level / "leveldata.o"
            target = Path(directory) / (level + ".o")
            switches = [f"--rename-section=.rodata.{name}=.banana_collision.{name},alloc,data"
                        for name in names]
            subprocess.run([args.objcopy, *switches, object_file, target], check=True)
            index = command.index(str(object_file))
            command[index] = str(target)
        candidate = Path(directory) / "game.elf"
        command.extend([f"-Wl,-T,{root / 'collision.ld'}", "-o", str(candidate)])
        subprocess.run(command, check=True)
        verify(candidate, rows, args.readelf)
        os.replace(candidate, args.output)


if __name__ == "__main__":
    main()
