#!/usr/bin/env python3
"""ROM-independent fastboot fixture; verify identical bytes and safe fallback."""
import json,struct,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import deferred_lookup as late
import deferred_commands as dc
import vertex_rom as v

raw=bytes(range(1,25));command=bytes(range(81,113))
# Literal-only synthetic MIO0; data deliberately appears both in compressed
# and decoded address spaces. The accepted location is still verified.
body=b"x"*37+raw+b"y"*3+command+b"z"*9
flags=b"\xff"*((len(body)+7)//8)
rom=struct.pack(">4sIII",b"MIO0",len(body),16+len(flags),16+len(flags))+flags+body
r=dict(name="fixture_raw",alias="raw",block=late.DEFERRED,offset=0,
       sha256=late.sha(raw),lookup=[late.recipe(raw,"raw")])
q=dict(name="fixture_cmd",alias="cmd",block=late.DEFERRED,offset=0,
       sha256=late.sha(command),plans=[dc.make_plan("cmd",len(command),raw=command,align=1)])
decode=lambda row,chunk,kind:chunk
guard=lambda row,plan,chunk,block,image,off:block==0 and off==64
# Body command begins after 37+24+3 bytes.
def resolve():
    return late.resolve([r],rom,lambda row:len(raw),decode),dc.resolve([q],rom,decode,1,guard)
with tempfile.TemporaryDirectory() as td:
    index=Path(td)/late.INDEX_NAME
    with late.session(rom,capture=True) as first:
        expected=resolve()
        assert expected==({"raw":raw},{"cmd":command})
        assert first.scan_windows>0 and first.index_hits==0
        assert late.cached_image(rom,0)==body
        assert v.mio0(rom,0,12)==body[:12]
        first.write_index(index)
    assert len(json.loads(index.read_text())["rows"])==2
    with late.session(rom,index,capture=True) as fast:
        assert resolve()==expected
        assert fast.index_hits==2 and fast.scan_windows==0
        assert not fast.complete # indexed reconstruction need not discover every MIO0 block
    bad=json.loads(index.read_text())
    bad["rows"][late.row_key(r)][1]=0
    bad["rows"][late.row_key(q)]=[-1,16+len(flags)+64,"cmd"]
    index.write_text(json.dumps(bad))
    with late.session(rom,index) as fallback:
        assert resolve()==expected
        assert fallback.index_hits==0 and fallback.scan_windows>0
    bad["rom_sha256"]="0"*64
    index.write_text(json.dumps(bad))
    with late.session(rom,index) as fallback:
        assert not fallback.hints and resolve()==expected
    index.write_text("not valid JSON")
    with late.session(rom,index,capture=True) as fallback:
        assert not fallback.hints and resolve()==expected
        assert fallback.refresh_index(index)
    with late.session(rom,index,capture=True) as repaired:
        assert resolve()==expected
        assert repaired.index_hits==2 and repaired.scan_windows==0
        assert not repaired.refresh_index(index)
    # A stale but parseable table must also be repaired after success.
    index.write_text(json.dumps(bad))
    with late.session(rom,index,capture=True) as stale:
        assert not stale.hints and resolve()==expected and stale.refresh_index(index)
    # Refuse to follow or replace a symlink; leave its target untouched.
    other=Path(td)/"untouched";other.write_text("sentinel")
    index.unlink();index.symlink_to(other)
    with late.session(rom,index,capture=True) as unsafe:
        assert resolve()==expected
        try:unsafe.refresh_index(index)
        except ValueError:pass
        else:raise AssertionError("unsafe offset destination accepted")
    assert index.is_symlink() and other.read_text()=="sentinel"
    index.unlink()
    # A cancelled preparation keeps its verified locations but never assets.
    try:
        with late.session(rom,index,capture=True,checkpoint=True) as interrupted:
            assert late.resolve([r],rom,lambda row:len(raw),decode)=={"raw":raw}
            raise ValueError("interrupted fixture")
    except ValueError as exc:assert str(exc)=="interrupted fixture"
    assert set(late.read_index(index,late.sha(rom)))=={late.row_key(r)}
    with late.session(rom,index,capture=True,checkpoint=True) as resumed:
        assert late.resolve([r],rom,lambda row:len(raw),decode)=={"raw":raw}
        assert resumed.index_hits==1 and resumed.scan_windows==0
        assert dc.resolve([q],rom,decode,1,guard)=={"cmd":command}
        resumed.refresh_index(index)
    assert len(late.read_index(index,late.sha(rom)))==2
    # A checkpoint must not drop a valid hint for a later phase.
    with late.session(rom,index,capture=True,checkpoint=True) as partial:
        assert late.resolve([r],rom,lambda row:len(raw),decode)=={"raw":raw}
        partial.checkpoint(force=True)
        assert late.row_key(q) in late.read_index(index,late.sha(rom))
    index.unlink()
    # An index entry from a different recipe cannot accelerate it.
    changed=dict(r,sha256=late.sha(b"other"))
    with late.session(rom,index):
        assert not late.resolve([changed],rom,lambda row:len(raw),decode,allow_missing=True)
# Literal, non-overlap and overlapping MIO0 runs, including every prefix.
# Flags: literal A, backreference distance 1 length 18, literal B,
# backreference distance 2 length 6, then four literal bytes.
expected_mio=b"A"*19+b"B"+b"AB"*3+b"CDEF"
flags2=bytes([0xaf])
pairs2=bytes([0xf0,0x00,0x30,0x01])
plain2=b"ABCDEF"
rom2=struct.pack(">4sIII",b"MIO0",len(expected_mio),17,21)+flags2+pairs2+plain2
for n in range(1,len(expected_mio)+1):
    assert v.mio0(rom2,0,n)==expected_mio[:n],n
assert v.mio0(rom2,0)==expected_mio
# Full literal flags exercise the bulk-copy path, including partial final flag.
literal=b"0123456789"
rom3=struct.pack(">4sIII",b"MIO0",len(literal),18,18)+b"\xff\xff"+literal
for n in range(1,len(literal)+1):
    assert v.mio0(rom3,0,n)==literal[:n]
for invalid in (rom2[:-1],rom3[:-1]):
    try:v.mio0(invalid,0)
    except ValueError:pass
    else:raise AssertionError("truncated MIO0 accepted")
with late.session(rom3) as checked:
    assert late.block_image(rom3,2) is None
    assert late.block_image(rom3,2) is None
    assert checked.bad_blocks=={2}
# Four residue classes cover every byte window exactly once, including
# unaligned raw assets and the last valid anchor window.
import random
rng=random.Random(20261205)
for offset in (64,65,66,67,4096-24):
    data=bytearray(rng.randbytes(4096));data[offset:offset+len(raw)]=raw;data=bytes(data)
    with late.session(data) as aligned:
        assert late.resolve([r],data,lambda row:len(raw),decode)=={"raw":raw}
        full=len(data)-r["lookup"][0]["anchor_size"]+1
        assert 0<aligned.scan_windows<=full
        if offset%4==0:
            assert aligned.scan_windows<=(full+3)//4
# Exhaustive miss visits all byte windows once, not four extra scans.
with late.session(bytes(4096)) as miss:
    assert late.resolve([r],miss.rom,lambda row:len(raw),decode,allow_missing=True)=={}
    assert miss.scan_windows==4096-r["lookup"][0]["anchor_size"]+1
print("PASS: direct authenticated offsets, repaired index, safe fallback, shared MIO0, aligned fast path and complete residue coverage")
