#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconstruct the US skyboxes and cake with the pinned donor's tile semantics.

The ROM is used only on the user's machine or in the private comparison.
The optional source-stage topology contains indices only, never pixels.
"""
import argparse
import json
from pathlib import Path
import struct
import zipfile

from texture_rom import pixels, png, read_contract
from vertex_rom import DONOR, checked_rom, mio0

# Projection of the pinned public assets.json (US compressed block, size).
SKIES = {
    "bbh": (3125680, 84288), "bidw": (3153104, 131392),
    "bitfs": (2949184, 102720), "bits": (3198656, 131392),
    "ccm": (2854672, 131392), "cloud_floor": (3045504, 131392),
    "clouds": (2913232, 84288), "ssl": (3085536, 131392),
    "water": (2803376, 131392), "wdw": (2974960, 131392),
}
CAKE = (4843280, 153600)
# The donor asset map's bitfs size includes one extra 2048-byte tile.
# Its extract_assets.py slices the decoded block, which ends at 100672.
# Pin this observed structural exception instead of relaxing MIO0 bounds.
SKY_DECODED_EXTENTS = {"bitfs": 100672}
NAMES = tuple(sorted(SKIES))
RUNTIME_MAP = "skybox-map.arm64"
RUNTIME_MAGIC = b"SM64SKY1"


def verify_public_map(assets):
    expected = {"textures/skyboxes/"+n+".png": v for n,v in SKIES.items()}
    expected["levels/ending/cake.png"] = CAKE
    if sorted(expected) != read_contract()["special"]:
        raise ValueError("special inventory changed")
    for path,(block,size) in expected.items():
        value = assets[path]
        if len(value) != 2 or value[0] != size or value[1]["us"] != [block,0]:
            raise ValueError("special ROM extent differs from donor: "+path)


def combined_sky(raw):
    extent = len(raw)-320
    if extent <= 0 or extent%2048 or extent//2048 > 64:
        raise ValueError("invalid skybox extent")
    table = struct.unpack_from(">80I", raw, extent)
    offsets = [p-table[0] for p in table]
    if any(p<0 or p%2048 or p>=extent for p in offsets):
        raise ValueError("invalid skybox tile pointer")
    tiles = [pixels(raw[i:i+2048],32,32,"rgba16") for i in range(0,extent,2048)]
    image = bytearray()
    for y in range(248):
        row,ty = divmod(y,31)
        for col in range(8):
            tile = tiles[offsets[row*10+col]//2048]
            image.extend(tile[ty*128:ty*128+124])
    return bytes(image)


def combined_cake(raw):
    if len(raw) != CAKE[1]:
        raise ValueError("invalid cake extent")
    tiles = [pixels(raw[i:i+3200],80,20,"rgba16") for i in range(0,len(raw),3200)]
    image = bytearray()
    for y in range(228):
        row,ty = divmod(y,19)
        for col in range(4):
            tile=tiles[row*4+col]
            image.extend(tile[ty*320:ty*320+316])
    return bytes(image)


def expand(image, cols, rows, tw, th, wrap):
    """Reproduce skyconv's duplicated right/bottom borders in RGBA."""
    width,height = cols*(tw-1),rows*(th-1)
    if len(image)!=width*height*4:
        raise ValueError("invalid combined image")
    result=[]
    for row in range(rows):
        for col in range(cols):
            tile=bytearray()
            for y in range(th):
                sy=min(row*(th-1)+y,height-1)
                for x in range(tw):
                    sx=col*(tw-1)+x
                    sx=sx%width if wrap else min(sx,width-1)
                    offset=(sy*width+sx)*4
                    tile.extend(image[offset:offset+4])
            result.append(bytes(tile))
    return result


def dedup(tiles):
    unique=[]
    ids={}
    indices=[]
    for tile in tiles:
        if tile not in ids:
            ids[tile]=len(unique)
            unique.append(tile)
        indices.append(ids[tile])
    return indices,unique


def decode_sky(rom,name):
    block,nominal=SKIES[name]
    extent=SKY_DECODED_EXTENTS.get(name,nominal)
    if struct.unpack_from(">I",rom,block+4)[0]!=extent:
        raise ValueError("unexpected decoded skybox extent: "+name)
    return mio0(rom,block,extent)


def _special_images(rom):
    for name,(block,size) in sorted(SKIES.items()):
        combined=combined_sky(decode_sky(rom,name))
        indices,tiles=dedup(expand(combined,8,8,32,32,True))
        yield name,248,248,combined,32,32,indices,tiles
    combined=combined_cake(mio0(rom,*CAKE))
    yield "cake",316,228,combined,80,20,list(range(48)),expand(combined,4,12,80,20,False)


def special_images(rom):
    from deferred_lookup import current
    session=current(rom)
    if session is None:
        yield from _special_images(rom);return
    # Topology and final archive consume identical RGBA/tile objects.
    if "special_images" not in session.extras:
        session.extras["special_images"]=tuple(_special_images(rom))
    yield from session.extras["special_images"]

def topology(rom):
    return dict(format=1,donor=DONOR,skyboxes={n:idx for n,_,_,_,_,_,idx,_ in special_images(rom) if n!="cake"})


def runtime_contract():
    """Allocate stable filename slots without any ROM-derived topology."""
    return dict(format=2,donor=DONOR,skyboxes={name:list(range(64)) for name in NAMES})


def runtime_map(data):
    skies=validate(data)
    if data["format"]!=1:raise ValueError("skybox map must be resolved from the local ROM")
    return RUNTIME_MAGIC+bytes(i for name in NAMES for i in skies[name])


def validate(data):
    if not isinstance(data,dict) or set(data)!={"format","donor","skyboxes"} or data["format"] not in (1,2) or data["donor"]!=DONOR:
        raise ValueError("invalid special texture topology")
    skies=data["skyboxes"]
    if not isinstance(skies,dict) or set(skies)!=set(SKIES):
        raise ValueError("invalid skybox inventory")
    for name,idx in skies.items():
        if not isinstance(idx,list) or len(idx)!=64:
            raise ValueError("invalid tile count: "+name)
        count=0
        for i in idx:
            if type(i) is not int or not 0<=i<=count:
                raise ValueError("invalid first-occurrence tile index: "+name)
            if i==count:
                count+=1
    if data["format"]==2 and data!=runtime_contract():
        raise ValueError("invalid deferred skybox slot layout")
    return skies


def sky_source(name,idx):
    lines=['#include "types.h"\n\n#include "make_const_nonconst.h"\n\n']
    for i in range(max(idx)+1):
        lines.append(f'ALIGNED8 static const Texture {name}_skybox_texture_{i:05X}[] = "textures/skybox_tiles/{name}.{i}.rgba16";\n\n')
    lines.append(f"const Texture *const {name}_skybox_ptrlist[] = {{\n")
    for row in range(8):
        for col in range(10):
            lines.append(f"{name}_skybox_texture_{idx[row*8+col%8]:05X},\n")
    lines.append("};\n\n")
    return "".join(lines)


def runtime_sky_source(name):
    # Reserve names for all possible deduplicated tiles. Only the slots
    # actually referenced by the first-boot map acquire textures.
    lines=['#include "types.h"\n\n']
    for i in range(64):
        lines.append(f'ALIGNED8 static const Texture {name}_skybox_texture_{i:05X}[] = "textures/skybox_tiles/{name}.{i}.rgba16";\n')
    lines.append(f"\nconst Texture *const banana_{name}_skybox_slots[64] = {{\n")
    lines.extend(f"{name}_skybox_texture_{i:05X},\n" for i in range(64))
    lines.append(f"}};\nconst Texture *{name}_skybox_ptrlist[80];\n")
    return "".join(lines)


def runtime_loader_source():
    head=r'''// SPDX-License-Identifier: GPL-3.0-or-later
// Generated structural skybox loader; no image payload.
#include <stdio.h>
#include <string.h>
#include "types.h"
#include "pc/platform.h"

'''
    externs="".join(f"extern const Texture *const banana_{n}_skybox_slots[64];\n"
                    f"extern const Texture *{n}_skybox_ptrlist[80];\n" for n in NAMES)
    slots="static const Texture *const *const slots[] = {\n"+"".join(
        f"    banana_{n}_skybox_slots,\n" for n in NAMES)+"};\n"
    ptrs="static const Texture **const ptrs[] = {\n"+"".join(
        f"    {n}_skybox_ptrlist,\n" for n in NAMES)+"};\n"
    body=r'''
void banana_skybox_runtime_init(void)
{
    unsigned char magic[8], map[sizeof slots / sizeof slots[0]][64];
    FILE *f = fopen("skybox-map.arm64", "rb");
    if (!f || fread(magic, 1, sizeof magic, f) != sizeof magic ||
        memcmp(magic, "SM64SKY1", sizeof magic) != 0 ||
        fread(map, 1, sizeof map, f) != sizeof map ||
        fgetc(f) != EOF || ferror(f)) {
        if (f) fclose(f);
        sys_fatal("Invalid or missing skybox-map.arm64");
        return;
    }
    fclose(f);
    // Validate every sky before writing even one pointer.
    for (unsigned n = 0; n < sizeof slots / sizeof slots[0]; ++n) {
        unsigned count = 0;
        for (unsigned i = 0; i < 64; ++i) {
            unsigned value = map[n][i];
            if (value > count || value >= 64) {
                sys_fatal("Invalid skybox tile mapping");
                return;
            }
            if (value == count) ++count;
        }
    }
    for (unsigned n = 0; n < sizeof slots / sizeof slots[0]; ++n) {
        for (unsigned row = 0; row < 8; ++row)
            for (unsigned col = 0; col < 10; ++col)
                ptrs[n][row * 10 + col] = slots[n][map[n][row * 8 + col % 8]];
    }
    fprintf(stderr, "BANANA-ROM: restored deduplicated skybox pointers\n");
}
'''
    return head+externs+slots+ptrs+body


def runtime_stage(donor):
    # PC-only runtime tables must have matching writable pointer types
    # in both the generated definitions and the actual rendering code.
    path=donor/"src/game/skybox.c"
    text=path.read_text()
    old="typedef const u8 *const SkyboxTexture[SKYBOX_ROWS * SKYBOX_COLS];"
    new="typedef const u8 *SkyboxTexture[SKYBOX_ROWS * SKYBOX_COLS];"
    if text.count(old)!=1:raise ValueError("pinned skybox type changed")
    dest=donor/"src/extras/banana_skybox_runtime.c"
    if dest.exists():raise ValueError("runtime skybox already staged")
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(runtime_loader_source())
    path.write_text(text.replace(old,new,1))


def cake_source():
    return "".join(f'ALIGNED8 static const Texture cake_end_texture_{i}[] = "textures/skybox_tiles/cake.{i}.rgba16";\n\n' for i in range(48))


def stage(data,build):
    skies=validate(data)
    files={build/"bin"/(name+"_skybox.c"):(runtime_sky_source(name) if data["format"]==2 else sky_source(name,idx)) for name,idx in skies.items()}
    files[build/"levels/ending/cake.inc.c"]=cake_source()
    for path,value in files.items():
        if path.exists() and path.read_text()!=value:
            raise ValueError("refusing to overwrite different generated input: "+str(path))
    for path,value in files.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(value)


def combined_path(name):
    return "levels/ending/cake.png" if name=="cake" else "textures/skyboxes/"+name+".png"


def write_special_members(archive,data,rom):
    skies=validate(data)
    if data["format"]!=1:raise ValueError("resolve skybox topology on the device before building the resource archive")
    # Check all topology before touching the archive.
    images=list(special_images(rom))
    if {n:idx for n,_,_,_,_,_,idx,_ in images if n!="cake"}!=skies:
        raise ValueError("special texture topology does not match ROM")
    for n,w,h,combined,tw,th,idx,tiles in images:
        archive.writestr("gfx/"+combined_path(n),png(w,h,combined),compress_type=zipfile.ZIP_STORED)
        for i,tile in enumerate(tiles):
            archive.writestr(f"gfx/textures/skybox_tiles/{n}.{i}.rgba16.png",png(tw,th,tile),compress_type=zipfile.ZIP_STORED)


def compare(data,rom,donor):
    """Developer only: compare the full images, generated C and every tile."""
    from PIL import Image
    import subprocess
    import tempfile
    skies=validate(data)
    total=0
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)
        for n,w,h,combined,tw,th,idx,tiles in special_images(rom):
            path=donor/combined_path(n)
            if n!="cake" and skies[n]!=idx:
                raise ValueError("skybox topology mismatch: "+n)
            with Image.open(path) as im:
                if im.size!=(w,h) or im.convert("RGBA").tobytes()!=combined:
                    raise ValueError("combined pixel parity failed: "+n)
            dest=out/n
            dest.mkdir()
            subprocess.run([str((donor/"tools/skyconv").resolve()),"--type","cake" if n=="cake" else "sky",
                            "--split",str(path.resolve()),str(dest),"--store-names","--write-tiles",str(dest)],check=True)
            c=dest/("cake.inc.c" if n=="cake" else n+"_skybox.c")
            expected=cake_source() if n=="cake" else sky_source(n,idx)
            if c.read_text()!=expected:
                raise ValueError("generated C parity failed: "+n)
            if len(list(dest.glob("*.png")))!=len(tiles):
                raise ValueError("tile inventory parity failed: "+n)
            for i,tile in enumerate(tiles):
                with Image.open(dest/f"{n}.{i}.rgba16.png") as im:
                    if im.size!=(tw,th) or im.convert("RGBA").tobytes()!=tile:
                        raise ValueError("tile pixel parity failed: "+n)
                total+=1
    return total


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    v=sub.add_parser("verify-public-map");v.add_argument("--donor",required=True,type=Path)
    e=sub.add_parser("export");e.add_argument("--rom",required=True,type=Path);e.add_argument("--out",required=True,type=Path)
    d=sub.add_parser("export-deferred");d.add_argument("--out",required=True,type=Path)
    s=sub.add_parser("stage");s.add_argument("--contract",required=True,type=Path);s.add_argument("--build",required=True,type=Path)
    c=sub.add_parser("compare-private");c.add_argument("--rom",required=True,type=Path);c.add_argument("--donor",required=True,type=Path);c.add_argument("--contract",required=True,type=Path)
    a=p.parse_args()
    try:
        if a.mode=="verify-public-map":
            verify_public_map(json.loads((a.donor/"assets.json").read_text()))
            print("PASS: pinned US special image inventory")
        elif a.mode=="export":
            data=topology(checked_rom(a.rom))
            validate(data)
            with a.out.open("x") as f:
                json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
        elif a.mode=="export-deferred":
            with a.out.open("x") as f:
                json.dump(runtime_contract(),f,sort_keys=True,separators=(",",":"));f.write("\n")
        elif a.mode=="stage":
            stage(json.loads(a.contract.read_text()),a.build)
        else:
            print("PASS: special image C and RGBA parity:",compare(json.loads(a.contract.read_text()),checked_rom(a.rom),a.donor),"tiles")
    except (ValueError,OSError,KeyError,TypeError,struct.error) as exc:
        p.exit(1,"Special texture contract rejected: "+str(exc)+"\n")


if __name__=="__main__":
    main()
