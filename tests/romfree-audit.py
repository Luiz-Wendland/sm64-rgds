#!/usr/bin/env python3
"""Synthetic checks for linked-object audit, with no ROM-derived bytes."""
from pathlib import Path
import subprocess,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from audit_remaining import *
raw=bytes(range(64))
assert locate(raw,{-1:b"abc"+raw})==dict(transform="raw",block=-1,offset=3,bytes=64)
native=b"".join(raw[i:i+2][::-1] for i in range(0,64,2))
assert locate(native,{32:raw})==dict(transform="swap16",block=32,offset=0,bytes=64)
assert locate(bytes(64),{-1:bytes(64)}) is None
assert locate(raw[:-1]+b"x",{-1:raw}) is None
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    (p/"fixture.c").write_text("const unsigned char asset[]={"+",".join(map(str,raw))+"};\nint main(void){return asset[0];}\n")
    subprocess.run(["gcc","-O0","-no-pie",str(p/"fixture.c"),"-o",str(p/"fixture")],check=True)
    # No geometry contracts needed to verify the generic linked-data census.
    report=inventory(Elf(p/"fixture"),{}, {-1:raw})
    assert report["status"]=="review-required-not-release-clearance"
    assert any(x["name"]=="asset" and x["match"]["bytes"]==64 for x in report["direct_rom_matches"])
    assert all("sha256" in x for x in report["objects"])
    assert report["counts"]["objects"]>=1
print("PASS: linked data census, exact direct/swapped signatures, and no clearance from a negative scan")

# Small known text arrays need not meet the generic binary signature floor.
small=bytes(range(18))
assert locate(small,{-1:small}) is None
assert locate(small,{-1:small},minimum=16,distinct=6,raw_only=True)["bytes"]==18
assert locate(small,{-1:bytes(reversed(small))},minimum=16,distinct=6,raw_only=True) is None
print("PASS: exact short dialogue signature coverage")
