#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare the HUD and DMA tables from the player's own SM64 US ROM."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile

from collision_recipe import prepare as prepare_collision


def decompress_mio0(rom, base, needed):
    magic, size, pairs, plain = struct.unpack_from(">4sIII", rom, base)
    if magic != b"MIO0" or not 0 < needed <= size:
        raise ValueError("Receita MIO0 inválida")
    from deferred_lookup import current,block_image
    if current(rom) is not None:
        decoded=block_image(rom,base)
        if decoded is None:raise ValueError("invalid MIO0 block")
        return decoded[:needed]
    pairs += base
    plain += base
    flags = base + 16
    out = bytearray()
    while len(out) < needed:
        bits = rom[flags]
        flags += 1
        for bit in range(7, -1, -1):
            if bits & (1 << bit):
                out.append(rom[plain])
                plain += 1
            else:
                high, low = rom[pairs:pairs + 2]
                pairs += 2
                distance = ((high & 15) << 8 | low) + 1
                for _ in range((high >> 4) + 3):
                    out.append(out[-distance])
            if len(out) >= needed:
                return out
    return out


def rgba(raw, encoding):
    if encoding == "red_ia16":
        return bytes(value for i, a in struct.iter_unpack("BB", raw)
                     for value in (i, i // 5, i // 5, a))
    if encoding != "rgba16":
        raise ValueError(f"Formato de sprite desconhecido: {encoding}")
    pixels = bytearray()
    for (pixel,) in struct.iter_unpack(">H", raw):
        for shift in (11, 6, 1):
            channel = (pixel >> shift) & 31
            pixels.append((channel << 3) | (channel >> 2))
        pixels.append(255 if pixel & 1 else 0)
    return pixels


def dma_table(rom, offset, expected_count, destination_limit, convert):
    count, _ = struct.unpack_from(">II", rom, offset)
    if count != expected_count:
        raise ValueError("Tabela DMA inesperada na ROM")
    # AArch64: count, padding, null pointer, then pairs of u32 offset/size.
    image = bytearray(struct.pack("<I4xQ", count, 0) + bytes(count * 8))
    for i in range(count):
        start, size = struct.unpack_from(">II", rom, offset + 8 + 8 * i)
        data = bytes(rom[offset + start:offset + start + size])
        if len(data) != size:
            raise ValueError("Entrada DMA truncada")
        data = convert(i, data)
        if len(data) > destination_limit:
            raise ValueError("Entrada DMA maior que o buffer do jogo")
        image.extend(bytes(-len(image) % 16))
        struct.pack_into("<II", image, 16 + i * 8, len(image), len(data))
        image.extend(data)
    image.extend(bytes(-len(image) % 16))
    return image


def animation(_index, record):
    flags, divisor, start, loop, end, joints, values, indices, size = struct.unpack_from(">6hIII", record)
    if len(record) != size or not 24 <= indices <= values <= size or size % 2:
        raise ValueError("Animação US inválida")
    words = record[indices:]
    body = bytearray(len(words))
    body[::2], body[1::2] = words[1::2], words[::2]
    # Preserve both array offsets relative to the new 40-byte native header.
    # The US ROM has shared records with a second header before the indices.
    # Each native DMA entry is independent and keeps its own original header values.
    header = struct.pack("<6h4xQQI4x", flags, divisor, start, loop, end, joints,
                         40 + values - indices, 40, 40 + len(body))
    return header + body


def demo(index, record):
    # The US Whomp's Fortress DMA entry includes an unrelated 368-byte tail.
    # Retain the 672-byte excerpt selected by assets.json in the donor.
    return record[:672] if index == 1 else record


def write_if_changed(path, content):
    if path.is_file() and path.stat().st_size == len(content) and path.read_bytes() == content:
        return False
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as f:
        temp = Path(f.name)
    try:
        with temp.open("wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return True


def core_outputs(rom, spec, collision_path, progress=None):
    # Shared by the real first-boot preparer and the offline ROM audit.
    if len(rom) != 8 * 1024 * 1024 or hashlib.sha256(rom).hexdigest() != spec["rom_sha256"]:
        raise ValueError("ROM incorrect: expected exact US ROM SHA-256")
    spans = {}
    for name, base, offset, w, h, encoding in spec["sprites"]:
        spans[base] = max(spans.get(base, 0), offset + w * h * 2)
    blocks = {base: decompress_mio0(rom, base, size) for base, size in spans.items()}
    pack = bytearray(struct.pack("<4sII", b"BMMP", 0, len(spec["sprites"])))
    for name, base, offset, w, h, encoding in spec["sprites"]:
        sprite = rgba(blocks[base][offset:offset + w * h * 2], encoding)
        pack.extend(struct.pack("<32sHH", name.encode("ascii"), w, h))
        pack.extend(sprite)
    if progress:progress(1,4)
    animations = dma_table(rom, 0x4EC000, 209, 0x4000, animation)
    if progress:progress(2,4)
    demos = dma_table(rom, 0x579C20, 7, 0x800, demo)
    if progress:progress(3,4)
    collision = prepare_collision(rom, decompress_mio0, collision_path)
    if progress:progress(4,4)
    outputs = [("hud.pack", pack), ("mario-anims.arm64", animations),
               ("demos.arm64", demos), ("collision.arm64", collision)]
    return outputs


def generate(rom,destination,tools=None):
    """Write each verified group to the caller's private staging directory.
    The installer keeps one ROM and one decompression session in memory.
    """
    tools=Path(__file__).resolve().parent if tools is None else tools
    spec=json.loads((tools/"hud-us.json").read_text(encoding="utf-8"))
    destination.mkdir(parents=True,exist_ok=True)
    def emit(name,data):
        changed=write_if_changed(destination/name,data)
        print(f"{'Gerado da ROM local' if changed else 'Ja preparado'}: {name}",flush=True)
    from deferred_lookup import begin_phase,detail
    begin_phase(2,4);detail("objects",0,4)
    outputs=core_outputs(rom,spec,tools/"collision-us.inc",lambda d,t:detail("objects",d,t))
    for name,data in outputs:emit(name,data)
    del outputs,data
    import importlib
    groups=("vertex_rom","array_rom","gfx_rom","script_rom","direct_rom")
    names=("vertices","arrays","gfx","scripts","direct")
    for phase,(name,module) in enumerate(zip(names,groups),3):
        contract=tools/(name+"-us.json")
        if contract.is_file():
            recipe=json.loads(contract.read_text());count=len(recipe["rows"])
            begin_phase(phase,count);detail("objects",0,count)
            mod=importlib.import_module(module)
            emit(name+".arm64",mod.bundle(recipe,rom))
            detail("objects",count,count)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom",type=Path)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    try:
        from deferred_lookup import session,INDEX_NAME
        rom=args.rom.read_bytes()
        with session(rom,args.destination/INDEX_NAME,progress=True):
            generate(rom,args.destination)
    except FileNotFoundError as exc:
        if exc.filename==str(args.rom):
            parser.exit(1,f"ROM ausente: coloque baserom.us.z64 em {args.rom.parent}.\n")
        parser.exit(1,f"Nao foi possivel preparar o jogo: {exc}\n")
    except (OSError,ValueError) as exc:
        parser.exit(1,f"{exc}\n")


if __name__=="__main__":
    main()
