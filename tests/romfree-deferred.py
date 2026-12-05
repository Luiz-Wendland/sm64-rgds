#!/usr/bin/env python3
"""Compile native reference with no ROM, then reconstruct synthetic local data."""
import copy
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import vertex_rom as v
import array_rom as a
import deferred_lookup as late

def rejected(f):
    try:f()
    except ValueError:return
    raise AssertionError("invalid deferred recipe accepted")

source=r'''
#include <stdint.h>
typedef union { struct {float x[3]; unsigned short flag; short tc[2]; unsigned char cn[4];} v; long long alignment;} Vtx;
typedef int16_t Collision;
const Vtx synthetic_vertex_03000020[] = {
    {{{-8,9,20},0,{32,-64},{0x11,0x22,0x33,0x44}}},
    {{{9,10,11},0,{7,8},{0x45,0x67,0x89,0xab}}},
};
const Collision synthetic_collision[] = {100,-38,556,200};
int main(void){return synthetic_vertex_03000020[0].v.x[0]+synthetic_collision[0];}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);f=p/"levels/fixture/model.inc.c";f.parent.mkdir(parents=True);f.write_text(source)
    cc=os.environ.get("TEST_CC","gcc");ref=p/"reference.elf"
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(f),"-o",str(ref)],check=True)
    # No ROM or ROM-derived metadata exists at the time of either export.
    vertices=v.export(p,ref,allow_host=cc=="gcc");arrays=a.export(p,ref,allow_host=cc=="gcc")
    assert vertices["inventory"]["deferred"]==arrays["inventory"]["deferred"]==1
    vr=vertices["rows"][0];ar=arrays["rows"][0]
    assert vr["block"]==ar["block"]==late.DEFERRED
    assert set(vr["lookup"][0])=={"anchor_offset","anchor_size","anchor_sha256","raw_sha256","kind"}
    assert "lookup" in ar and vr["offset"]==ar["offset"]==0
    native=v.numeric_initializer(next(v.declarations(source)))
    raw=v.narrow(native);collision=struct.pack(">4h",100,-38,556,200)
    # Only now create synthetic raw data. Named vertex at the real
    # decoded offset; collision is deliberately unaligned and unnamed.
    decoded=bytes(32)+raw+b"\x99"+collision+bytes(7)
    flags=b"\xff"*((len(decoded)+7)//8)
    rom=struct.pack(">4sIII",b"MIO0",len(decoded),16+len(flags),16+len(flags))+flags+decoded
    assert v.bundle(vertices,rom)==v.MAGIC+native
    assert a.bundle(arrays,rom)==a.MAGIC+struct.pack("<4h",100,-38,556,200)
    assert raw.hex() not in json.dumps(vertices)
    assert collision.hex() not in json.dumps(arrays)
    assert vr["alias"] in v.rewrite(source,vr["path"],[vr])
    assert ar["alias"] in a.rewrite(source,ar["path"],[ar])
    bad=copy.deepcopy(vertices);bad["rows"][0]["lookup"][0]["anchor_offset"]=999
    rejected(lambda:v.validate(bad))
    bad=copy.deepcopy(arrays);bad["rows"][0]["lookup"][0]["kind"]="unknown"
    rejected(lambda:a.validate(bad))
    rejected(lambda:v.bundle(vertices,b"not the synthetic ROM"))
    rejected(lambda:a.bundle(arrays,rom.replace(collision,b"\xff"*len(collision))))
print("PASS: ROM-free reference export of vertex and array metadata; exact first-boot matching without donor or original offsets")
