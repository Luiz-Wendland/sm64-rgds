#!/usr/bin/env python3
"""Synthetic single instrument + percussion bank and donor comparison."""
from pathlib import Path
import struct
import sys
import tempfile
import copy
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from sound_bank_rom import *

def rejected(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("invalid bank accepted")

# One N64 bank: null slot, shared sample used twice, one looping sample.
payload=bytes(range(9))+b"\0"
payload2=b"\x03"*18
raw=payload+b"\0"*6+payload2+b"\0"*14
body=bytearray(320)
struct.pack_into(">III",body,0,304,224,0)
struct.pack_into(">5I",body,16,0,0,112,32,10)
# 32-byte sample record would overlap book; use a nonoverlapping layout.
body=bytearray(512)
struct.pack_into(">III",body,0,496,384,0)
struct.pack_into(">5I",body,16,0,0,112,48,10)
struct.pack_into(">ii32h",body,48,2,2,*range(32))
struct.pack_into(">IIiI",body,128,0,17,0,0)
struct.pack_into(">I",body,24,128)
struct.pack_into(">5I",body,144,0,16,256,176,18)
struct.pack_into(">ii32h",body,176,2,2,*range(32))
struct.pack_into(">IIiI16h",body,256,0,32,-1,0,*range(16))
struct.pack_into(">HHHH",body,304,1,32700,65535,0)
struct.pack_into(">4BI",body,384,0,0,127,208,304)
struct.pack_into(">II",body,400,16,0x3f800000)
struct.pack_into(">4BIII",body,448,120,64,0,0,144,0x3f000000,304)
struct.pack_into(">I",body,496,448)
entry=struct.pack(">4I",2,1,0,0x19960319)+body

def retail(kind,data):
    return struct.pack(">HHII",kind,1,16,len(data))+b"\0"*4+data
ctl,tbl=retail(1,entry),retail(2,raw)
banks,samples=parse_banks(ctl,tbl,1)
assert len(banks)==1 and len(samples[16])==2
out=rebuild(ctl,tbl,1,2)
assert struct.unpack_from("<HH",out["sound/sound_data.ctl"])==(1,1)
assert struct.unpack_from("<HH",out["sound/sound_data.tbl"])==(2,1)
bad=bytearray(ctl)
struct.pack_into(">I",bad,32+24,0xffffffff)
rejected(lambda: rebuild(bad,tbl,1,2))
rejected(lambda: rebuild(ctl,tbl,1,3))
writer=CyclicWriter()
writer.add(b"a"*65537);writer.reset();writer.add(b"b")
writer.garbage(16)
assert writer.data[-14:]==b"a"*14
if len(sys.argv)>1:
    # Independent donor serializer, using only synthetic ADPCM and bank JSON.
    sys.path.insert(0,str(Path(sys.argv[1])/"tools"))
    import assemble_sound as donor
    donor.ENDIAN_MARKER="<";donor.WORD_BYTES=8
    a=donor.Aifc("a","fixture",payload,32000,donor.Book(2,2,list(range(32))),None)
    b=donor.Aifc("b","fixture",payload2,16000,donor.Book(2,2,list(range(32))),donor.Loop(0,32,-1,list(range(16))))
    sb=donor.SampleBank("fixture",[a,b]);sb.index=0
    j={"date":"1996-03-19","sample_bank":"fixture","envelopes":{"e":[[1,32700],"hang"]},"instruments":{"i":{"release_rate":208,"envelope":"e","sound":{"sample":"a","tuning":1.0}},"percussion":[{"release_rate":120,"pan":64,"envelope":"e","sound":{"sample":"b","tuning":0.5}}]},"instrument_list":["i",None]}
    bk=donor.Bank("fixture",sb,copy.deepcopy(j))
    donor.mark_sample_bank_uses(bk)
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        donor.serialize_seqfile(str(d/"sound_data.tbl"),None,[sb],donor.serialize_tbl,[0],2,False)
        donor.serialize_seqfile(str(d/"sound_data.ctl"),None,[bk],donor.serialize_ctl,[0],1,False)
        for path,value in out.items():
            assert value==(d/Path(path).name).read_bytes(),path
print("PASS: synthetic ADPCM, instrument, percussion, native CTL/TBL and donor parity")
