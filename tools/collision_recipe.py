#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared US terrain-collision recipe; the recipe contains no geometry bytes."""

from pathlib import Path
import re
import zlib

ENTRY = re.compile(r"COLLISION\((\w+), (\w+), ([0-9]+), ([0-9]+), ([0-9]+), (0x[0-9a-f]+)\)")


def load(path):
    rows = []
    for line in Path(path).read_text(encoding="ascii").splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        row = ENTRY.fullmatch(line)
        if not row:
            raise ValueError(f"Bad collision recipe line: {line}")
        level, name, block, offset, size, crc = row.groups()
        rows.append((level, name, int(block), int(offset), int(size), int(crc, 16)))
    if not rows or len({row[1] for row in rows}) != len(rows):
        raise ValueError("Empty or duplicated collision recipe")
    return rows


def swap16(data):
    if len(data) % 2:
        raise ValueError("Odd collision extent")
    result = bytearray(len(data))
    result[::2], result[1::2] = data[1::2], data[::2]
    return result


def prepare(rom, decode, path):
    rows = load(path)
    extents = {}
    for _, _, block, offset, size, _ in rows:
        extents[block] = max(extents.get(block, 0), offset + size)
    blocks = {block: decode(rom, block, length) for block, length in extents.items()}
    payload = bytearray(b"SM64COL1")
    for _, name, block, offset, size, crc in rows:
        chunk = swap16(blocks[block][offset:offset + size])
        if len(chunk) != size or zlib.crc32(chunk) != crc:
            raise ValueError(f"Mismatched collision data in ROM: {name}")
        payload.extend(chunk)
    return payload
