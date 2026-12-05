#!/usr/bin/env python3
import io
from pathlib import Path
import sys
import tempfile
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from texture_rom import *
assert pixels(b"\x08\x43",1,1,"rgba16")==bytes((8,8,8,255))
assert pixels(b"\xab\xcd",1,1,"ia16")==bytes((0xab,)*3+(0xcd,))
assert pixels(b"\x3f",1,1,"ia8")==bytes((51,51,51,255))
assert pixels(b"\xf2",2,1,"ia4")==bytes((252,252,252,255,36,36,36,0))
assert pixels(b"\x80",2,1,"ia1")==b"\xff"*4+b"\0"*4
rgba=pixels(b"\x08\x43\xff\xff",2,1,"rgba16")
with Image.open(io.BytesIO(png(2,1,rgba))) as image:assert image.convert("RGBA").tobytes()==rgba
data=read_contract()
assert len(data["rows"])==1267
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    stage(data,p)
    for row in data["rows"]:
        path=row[0]
        value=(p/(path.removesuffix(".png")+".inc.c")).read_text()
        assert bytes(int(x,16) for x in value.strip().split(",") if x)==path.removesuffix(".png").encode()+b"\0"
    assert not list(p.rglob("*.png"))
print("PASS: all 1267 public texture reference inputs and five donor-exact pixel formats")
