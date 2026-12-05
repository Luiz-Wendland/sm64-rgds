#!/usr/bin/env python3
"""Exercise all pinned playable terrain maps with public source, no ROM."""
import ctypes as C
import re, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
donor=Path(sys.argv[1])
sys.path.insert(0,str(ROOT/"tools"))
from collision_recipe import load
recipe=load(ROOT/"tools/collision-us.inc")
surface={k:int(v,16) for k,v in re.findall(r"^#define (SURFACE_\w+)\s+(0x[0-9A-Fa-f]+)\b",(donor/"include/surface_terrains.h").read_text(),re.M)}
def integer(s):
    s=s.strip()
    v=surface[s] if s in surface else int(s,0)
    return (v+32768)%65536-32768
def terrain(owner,name):
    pattern=re.compile(r"\b"+re.escape(name)+r"\s*\[\s*\]\s*=\s*\{(.*?)COL_TRI_STOP\(\)",re.S)
    matches=[]
    for path in (donor/"levels"/owner).rglob("*.c"):
        m=pattern.search(path.read_text(errors="replace"))
        if m:matches.append(m[1])
    assert len(matches)==1,(owner,name,len(matches))
    words=[]
    for cmd,args in re.findall(r"\b(COL_\w+)\(([^()]*)\)",matches[0]):
        values=[integer(x) for x in args.split(",")] if args.strip() else []
        if cmd=="COL_INIT":words.append(0x40)
        elif cmd in ("COL_VERTEX_INIT","COL_VERTEX","COL_TRI_INIT","COL_TRI","COL_TRI_SPECIAL"):words.extend(values)
        else:raise AssertionError((name,cmd))
    words.append(0x41)
    return words
with tempfile.TemporaryDirectory() as td:
    p=Path(td)/"map.so"
    subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-shared","-fPIC",str(ROOT/"src/banana_map.c"),"-lm","-o",str(p)],check=True)
    lib=C.CDLL(str(p))
    build=lib.banana_map_build
    cached=lib.banana_map_cached
    cached.argtypes=[C.POINTER(C.c_int16),C.c_size_t,C.c_int,C.c_int,C.POINTER(C.c_float)]
    cached.restype=C.POINTER(C.c_uint32)
    build.argtypes=[C.POINTER(C.c_int16),C.c_size_t,C.c_int,C.POINTER(C.c_uint32),C.POINTER(C.c_float)]
    build.restype=C.c_int
    pixels=(C.c_uint32*(256*256))()
    projection=(C.c_float*3)()
    count=0
    held=[]
    for owner,name,_,_,_,_ in recipe:
        if "_ddd_warp" in name:continue
        data=terrain(owner,name);raw=(C.c_int16*len(data))(*data)
        assert build(raw,len(raw),13,pixels,projection),(owner,name)
        assert projection[2]>0 and any(pixels),(owner,name)
        if count<6:
            held.append(raw)
            projected=(C.c_float*3)()
            ptr=cached(raw,len(raw),13,count,projected)
            assert ptr
            assert C.string_at(ptr,C.sizeof(pixels))==bytes(pixels)
            assert bytes(projected)==bytes(projection)
            again=cached(raw,len(raw),13,count,projected)
            assert C.addressof(ptr.contents)==C.addressof(again.contents)
            if count==0:first_addr=C.addressof(ptr.contents)
            if count==2:
                restored=cached(held[0],len(held[0]),13,0,projected)
                assert C.addressof(restored.contents)==first_addr
        assert not build(raw,len(raw)-1,13,pixels,projection),(owner,name,"truncated accepted")
        count+=1
    assert count==45
    invalid=(C.c_int16*16)(0x40,3,0,0,0,0,0,10,10,0,0,0,1,0,1,3)
    assert not build(invalid,len(invalid),13,pixels,projection)
    assert not cached(invalid,len(invalid),13,99,projection)
print("PASS: 45 pinned playable terrain maps, bounded triangle parser and truncated-input rejection (no ROM)")
