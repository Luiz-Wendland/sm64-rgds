#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""US music/SFX sequence extraction and ARM64 external resource serialization.

Only offsets, sizes, bank IDs and pinned donor metadata are distributed.
No sample waveforms or sequence bytes. CTL/TBL are separate gates.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zipfile

from vertex_rom import DONOR, ROM_SIZE, checked_rom

DEFAULT=Path(__file__).with_name("sequences-us.json")
COUNT=35
BANK_COUNT=38
SEQ_BASE=0x7B0860
TYPE_SEQ=3

def align(n,a):
    return (n+a-1)&-a

def validate(data):
    if not isinstance(data,dict) or set(data)!={"format","donor","seq_base","rows","banksets"} or data["format"]!=1 or data["donor"]!=DONOR or data["seq_base"]!=SEQ_BASE:
        raise ValueError("invalid sequence contract")
    rows=data["rows"]
    if not isinstance(rows,list) or len(rows)!=COUNT-1:
        raise ValueError("sequence inventory mismatch")
    end=SEQ_BASE+align(4+COUNT*8,16)
    for i,r in enumerate(rows,1):
        if not isinstance(r,list) or len(r)!=3:
            raise ValueError("invalid sequence row")
        path,offset,size=r
        if not isinstance(path,str) or not path.startswith("sound/sequences/us/%02X_"%i) or not path.endswith(".m64") or "/" in path[len("sound/sequences/us/"):]:
            raise ValueError("invalid sequence name")
        if type(offset) is not int or type(size) is not int or not 0<size<=65536 or offset%16 or not end<=offset<=ROM_SIZE-align(size,16):
            raise ValueError("invalid sequence extent")
        end=offset+align(size,16)
    sets=data["banksets"]
    if not isinstance(sets,list) or len(sets)!=COUNT:
        raise ValueError("invalid bank-set inventory")
    for s in sets:
        if not isinstance(s,list) or not 1<=len(s)<=BANK_COUNT or len(set(s))!=len(s) or any(type(b) is not int or not 0<=b<BANK_COUNT for b in s):
            raise ValueError("invalid bank ID")
    return data

def read_contract(path=DEFAULT):
    return validate(json.loads(path.read_text()))

def project(donor):
    assets=json.loads((donor/"assets.json").read_text())
    sequences=json.loads((donor/"sound/sequences.json").read_text())
    bank_names=sorted(p.stem for p in (donor/"sound/sound_banks").glob("*.json"))
    if len(bank_names)!=BANK_COUNT:
        raise ValueError("pinned bank inventory changed")
    rows=sorted([[path,v[-1]["us"][0],v[0]] for path,v in assets.items() if path.endswith(".m64") and "us" in v[-1]],key=lambda r:r[1])
    sets={}
    for name,entry in sequences.items():
        if name=="comment":continue
        if isinstance(entry,dict):
            entry=entry["banks"] if "VERSION_US" in entry["ifdef"] else None
        if entry is not None:
            i=int(name.split("_")[0],16)
            if i in sets:raise ValueError("duplicate sequence ID")
            sets[i]=[bank_names.index(b) for b in entry]
    if set(sets)!=set(range(COUNT)):raise ValueError("sequence IDs changed")
    tbl=assets["@sound tbl us"]
    return validate(dict(format=1,donor=DONOR,seq_base=tbl[1]["us"][0]+tbl[0],rows=rows,banksets=[sets[i] for i in range(COUNT)]))

def rom_sequences(data,rom):
    """Validate the retail ALSeqFile header against every independent map entry."""
    validate(data)
    if len(rom)!=ROM_SIZE:raise ValueError("wrong ROM size")
    base=data["seq_base"]
    magic,count=struct.unpack_from(">HH",rom,base)
    if (magic,count)!=(TYPE_SEQ,COUNT):
        raise ValueError("unexpected retail sequence header")
    records=[struct.unpack_from(">II",rom,base+4+i*8) for i in range(count)]
    previous=align(4+count*8,16)
    result=[]
    for i,(offset,length) in enumerate(records):
        if offset<previous or offset%16 or not 0<length<=65536 or base+offset+length>len(rom):
            raise ValueError("invalid retail sequence entry %d"%i)
        if i:
            _,mapped,raw_len=data["rows"][i-1]
            if base+offset!=mapped or length not in (raw_len,align(raw_len,16)):
                raise ValueError("retail sequence does not match public map: %d"%i)
            length=raw_len
        # Sequence 0 is assembled from donor source, so its ROM length is
        # taken from the real header, not inferred from a fabricated asset.
        result.append(rom[base+offset:base+offset+length])
        previous=offset+align(length,16)
    return result

def pack_sequences(entries):
    if len(entries)!=COUNT or any(not isinstance(x,bytes) or not 0<len(x)<=65536 for x in entries):
        raise ValueError("invalid sequence payload inventory")
    start=align(8+COUNT*16,16)
    output=bytearray(start)
    struct.pack_into("<HH",output,0,TYPE_SEQ,COUNT)
    # The donor GarbageSerializer resets a 64KiB scratch write position
    # between sequences and reuses prior bytes only for alignment padding.
    scratch=bytearray(65536)
    for i,payload in enumerate(entries):
        offset=len(output)
        output.extend(payload)
        scratch[:len(payload)]=payload
        n=align(len(payload),16)
        output.extend(scratch[len(payload):n])
        struct.pack_into("<QI",output,8+i*16,offset,n)
    output.extend(b"\0"*(align(len(output),64)-len(output)))
    return bytes(output)

def pack_banksets(sets):
    if len(sets)!=COUNT:raise ValueError("wrong bank set count")
    out=bytearray(COUNT*2)
    for i,banks in enumerate(sets):
        if not 1<=len(banks)<=BANK_COUNT or any(type(x) is not int or not 0<=x<BANK_COUNT for x in banks):
            raise ValueError("invalid bank set")
        struct.pack_into("<H",out,i*2,len(out))
        out.extend(bytes([len(banks),*reversed(banks)]))
    out.extend(b"\0"*(align(len(out),16)-len(out)))
    return bytes(out)

def members(data,rom):
    entries=rom_sequences(data,rom)
    return {"sound/sequences.bin":pack_sequences(entries),"sound/bank_sets":pack_banksets(data["banksets"])}

def write_sequence_members(archive,data,rom):
    for path,value in members(data,rom).items():
        archive.writestr(path,value,compress_type=zipfile.ZIP_STORED)

def compare(data,rom,reference):
    result=members(data,rom)
    for path,value in result.items():
        expected=(reference/Path(path).name).read_bytes()
        if value!=expected:
            raise ValueError("native sequence parity failed: %s (generated %d bytes, donor %d bytes; SHA-256 %s / %s)"%(path,len(value),len(expected),hashlib.sha256(value).hexdigest(),hashlib.sha256(expected).hexdigest()))
    return len(result)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    subs=p.add_subparsers(dest="mode",required=True)
    v=subs.add_parser("verify-public-map");v.add_argument("--donor",type=Path,required=True)
    c=subs.add_parser("compare-private");c.add_argument("--rom",type=Path,required=True);c.add_argument("--reference",type=Path,required=True)
    a=p.parse_args()
    try:
        data=read_contract()
        if a.mode=="verify-public-map":
            if project(a.donor)!=data:raise ValueError("public sequence map differs from donor")
            print("PASS: 34 mapped music sequences, retail sequence 0, 35 bank sets")
        else:
            print("PASS: exact ARM64 sequence resource parity:",compare(data,checked_rom(a.rom),a.reference),"members")
    except (ValueError,TypeError,KeyError,OSError,struct.error) as e:
        p.exit(1,"Sequence contract rejected: "+str(e)+"\n")
if __name__=="__main__":main()
