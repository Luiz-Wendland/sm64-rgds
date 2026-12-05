#!/usr/bin/env python3
from pathlib import Path
import sys
import tempfile
import zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from basepack_rom import *

def rejected(f):
    try:f()
    except ValueError:return
    raise AssertionError("invalid archive accepted")

# Synthetic topology only; this is not a retail texture contract.
topology={"format":1,"donor":DONOR,"skyboxes":{n:[i%2 for i in range(64)] for n in sky.SKIES}}
names=expected_members(tex.read_contract(),topology,read_sources())
assert len(names)==1267+11+20+48+4+len(read_sources())
assert AUDIO<=names
with tempfile.TemporaryDirectory() as td:
    path=Path(td)/"base.zip"
    required={"gfx/a.png","sound/a.bin"}
    def good(z):
        z.writestr("gfx/a.png",b"image")
        z.writestr("sound/a.bin",b"sound")
    assert atomic_archive(path,required,good)==2
    before=path.read_bytes()
    assert check_archive(path,required)==2
    def duplicate(z):
        z.writestr("gfx/a.png",b"image")
        z.writestr("gfx/a.png",b"image")
    rejected(lambda: atomic_archive(path,required,duplicate))
    rejected(lambda: atomic_archive(path,required,lambda z:z.writestr("gfx/a.png",b"image")))
    rejected(lambda: atomic_archive(path,required,lambda z:z.writestr("../escape",b"bad")))
    assert path.read_bytes()==before and not list(Path(td).glob(".basepack-*"))
    assert atomic_archive(path,required,good)==2 and path.read_bytes()==before
    rejected(lambda: build(b"",topology,path,None))
print("PASS: exact member census, deterministic atomic ZIP, missing/duplicate/unknown members fail closed")
