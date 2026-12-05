#!/usr/bin/env python3
"""Native/Python differential scan tests; no ROM or donor input."""
import argparse,hashlib,random,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import anchor_scan as scan

def expected(data,width,stride,wanted,residue=0):
    return [(i,h) for i in range(residue,len(data)-width+1,stride)
            if (h:=hashlib.sha256(data[i:i+width]).digest()) in wanted]

def verify(lib):
    rng=random.Random(20261205)
    data=rng.randbytes(17003)+b"\0"*12001+rng.randbytes(991)
    for width in (1,2,4,8,16,32):
        for stride in (1,2,4):
            offsets=[0,stride,120,256,len(data)-width]
            wanted={hashlib.sha256(data[i:i+width]).digest() for i in offsets}
            wanted.add(hashlib.sha256(bytes([0])*width).digest())
            wanted.add(hashlib.sha256(b"not present").digest())
            reference=expected(data,width,stride,wanted)
            for portable in (False,True):
                with scan.Search(wanted,width,native=lib,force_portable=portable) as s:
                    assert s.backend in ("sha2","portable")
                    if portable:assert s.backend=="portable"
                    assert list(s.scan(data,stride))==reference,(width,stride,s.backend)
                    assert s.scanned==max(0,(len(data)-width)//stride+1)
            with scan.Search(wanted,width,native=False) as s:
                assert list(s.scan(data,stride))==reference
    # Exercise non-zero residues on the original immutable buffer.
    # Each position must be visited exactly once across all residues.
    for width in (4,8,16,32):
        data2=rng.randbytes(2049)+b"z"*1400
        wanted={hashlib.sha256(data2[i:i+width]).digest()
                for i in (0,1,2,3,31,63,len(data2)-width)}
        for native in (False,lib):
            with scan.Search(wanted,width,native=native) as s:
                hits=[]
                for residue in range(4):
                    got=list(s.scan(data2,4,residue=residue))
                    assert got==expected(data2,width,4,wanted,residue)
                    hits.extend(got)
                assert sorted(hits)==expected(data2,width,1,wanted)
                assert s.scanned==len(data2)-width+1
                try:list(s.scan(data2,4,residue=4))
                except ValueError:pass
                else:raise AssertionError("invalid residue accepted")
    # Empty and too-short images, end boundary, a hit on every position,
    # and many more hits than the native output capacity.
    wanted={hashlib.sha256(b"z").digest()}
    with scan.Search(wanted,1,native=lib) as s:
        assert list(s.scan(b"",1))==[]
        hits=list(s.scan(b"z"*7001,1));assert len(hits)==7001
        assert hits[-1][0]==7000 and s.scanned==7001
    wanted={hashlib.sha256(b"z"*32).digest()}
    with scan.Search(wanted,32,native=lib) as s:
        assert not list(s.scan(b"z"*31,4))
    # A larger full-scan timing with verified identical hits, not a device benchmark.
    data=rng.randbytes(2*1024*1024)
    wanted={hashlib.sha256(data[i:i+16]).digest() for i in range(0,len(data)-16,8191)}
    outputs={}
    for native in (False,lib):
        start=time.monotonic()
        with scan.Search(wanted,16,native=native) as s:
            outputs[s.backend]=list(s.scan(data,1));backend=s.backend
        print("ANCHOR_SCAN_FIXTURE",backend,"seconds",round(time.monotonic()-start,3),flush=True)
    assert len(outputs)==2 and outputs["python"]==outputs[backend]
    print("PASS: exact anchor scan parity, bounded cursor, repeated matches, alignment, short windows and backend selection",flush=True)

p=argparse.ArgumentParser();p.add_argument("--library",type=Path);args=p.parse_args()
if args.library:verify(scan.load_native(args.library))
else:
    with tempfile.TemporaryDirectory() as td:
        lib=Path(td)/"anchor-scan.so"
        subprocess.run(["cc","-std=c11","-O3","-Wall","-Wextra","-Werror","-fPIC","-shared",
            str(ROOT/"tools/anchor_scan.c"),"-o",str(lib)],check=True)
        verify(scan.load_native(lib))
