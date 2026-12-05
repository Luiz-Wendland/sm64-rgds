#!/usr/bin/env python3
"""Synthetic sky/cake tests and differential check against pinned skyconv."""
import struct
from pathlib import Path
import sys
import subprocess
import tempfile
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from special_texture_rom import *

def rejected(fn):
    try: fn()
    except ValueError: return
    raise AssertionError("invalid input accepted")

# Two different tiles; the first table entry is the base.
raw=b"\xf8\x01"*1024+b"\x07\xc1"*1024
table=[0x0a000000+(i%2)*2048 for i in range(80)]
sky=raw+struct.pack(">80I",*table)
combined=combined_sky(sky)
assert len(combined)==248*248*4
assert combined[:4]==b"\xff\0\0\xff"
assert combined[31*4:32*4]==b"\0\xff\0\xff"
tiles=expand(combined,8,8,32,32,True)
assert tiles[0][31*4:32*4]==tiles[1][:4]
assert tiles[7][31*4:32*4]==tiles[0][:4]
assert tiles[0][-128:]==tiles[8][:128]
assert tiles[63][-128:]==tiles[63][-256:-128]
idx,unique=dedup(tiles)
assert len(unique)==2 and idx==[i%2 for i in range(64)]
rejected(lambda: combined_sky(raw+struct.pack(">80I",*table[:-1],0x0a000001)))
cake=combined_cake(b"\xff\xff"*76800)
assert len(cake)==316*228*4
ct=expand(cake,4,12,80,20,False)
assert len(ct)==48 and all(t==b"\xff"*6400 for t in ct)
rejected(lambda: combined_cake(b"\0"))
assert SKIES["bitfs"][1]-SKY_DECODED_EXTENTS["bitfs"]==2048
# Reject unexpected ROM header sizes rather than reading past a short block.
bad_header=bytearray(SKIES["bitfs"][0]+16)
struct.pack_into(">4sIII",bad_header,SKIES["bitfs"][0],b"MIO0",SKIES["bitfs"][1],16,16)
rejected(lambda: decode_sky(bad_header,"bitfs"))
data=dict(format=1,donor=DONOR,skyboxes={n:idx for n in SKIES})
bad=dict(data,skyboxes={**data["skyboxes"],"bbh":[1]*64})
rejected(lambda: validate(bad))
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)
    stage(data,p/"build")
    assert len(list((p/"build/bin").glob("*.c")))==10
    assert (p/"build/bin/bbh_skybox.c").read_text()==sky_source("bbh",idx)
    assert (p/"build/levels/ending/cake.inc.c").read_text()==cake_source()
    assert not list(p.rglob("*.png"))
    if len(sys.argv)>1:
        skyconv=Path(sys.argv[1]).resolve()
        for name,kind,raw,combined,w,h,tw,th,indices,expected_tiles in [
            ("bbh","sky",sky,combined,248,248,32,32,idx,unique),
            ("cake","cake",b"\xff\xff"*76800,cake,316,228,80,20,list(range(48)),ct)]:
            d=p/name;d.mkdir()
            source=d/"raw.bin";source.write_bytes(raw)
            image=d/(name+".png")
            subprocess.run([str(skyconv),"--type",kind,"--combine",str(source),str(image)],check=True)
            with Image.open(image) as im:
                assert im.size==(w,h) and im.convert("RGBA").tobytes()==combined
            subprocess.run([str(skyconv),"--type",kind,"--split",str(image),str(d),"--store-names","--write-tiles",str(d)],check=True)
            c=d/("cake.inc.c" if name=="cake" else name+"_skybox.c")
            assert c.read_text()==(cake_source() if name=="cake" else sky_source(name,indices))
            for i,t in enumerate(expected_tiles):
                with Image.open(d/f"{name}.{i}.rgba16.png") as im:
                    assert im.size==(tw,th) and im.convert("RGBA").tobytes()==t
print("PASS: special images, borders, deduplication, source-only stage and donor parity")
