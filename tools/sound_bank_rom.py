#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Restore US SM64 native 64-bit CTL/TBL directly from the original ADPCM.

Runtime is Python stdlib only. No AIFF intermediate, encoder, game samples,
or instrument data in the distribution. The pinned donor's assembler is an
independent development reference, never a dependency on the handheld.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import zipfile

from vertex_rom import checked_rom, ROM_SIZE

CTL=(5748512,97856)
TBL=(5846368,2216704)
BANK_COUNT=38
SAMPLE_COUNT=219
MAX_ENV=256

def align(n,a):
    return (n+a-1)&-a

def require(ok,message):
    if not ok:
        raise ValueError(message)

def read(fmt,data,offset):
    require(type(offset) is int and 0<=offset<=len(data)-struct.calcsize(fmt),"sound structure out of bounds")
    return struct.unpack_from(fmt,data,offset)

def span(data,offset,size):
    require(0<=offset<=len(data) and 0<=size<=len(data)-offset,"sound span out of bounds")
    return data[offset:offset+size]

def pad(data,a):
    data.extend(b"\0"*(align(len(data),a)-len(data)))

def retail_table(data,kind,count=BANK_COUNT):
    require(read(">HH",data,0)==(kind,count),"unexpected retail bank table")
    end=align(4+8*count,16)
    seen={}
    rows=[]
    for i in range(count):
        off,n=read(">II",data,4+8*i)
        require(off%16==0 and n>0 and n%16==0 and off+n<=len(data),"invalid retail bank extent")
        if off in seen:
            require(kind==2 and seen[off]==n,"invalid shared bank extent")
        else:
            require(off==end,"noncontiguous retail bank")
            end=off+n
            seen[off]=n
        rows.append((off,n))
    require(not any(data[end:]),"nonzero bank table trailer")
    return rows

@dataclass(frozen=True)
class Sample:
    offset:int
    data:bytes
    book:tuple
    loop:tuple
    state:tuple

@dataclass(frozen=True)
class Instrument:
    pos:int
    fields:tuple
    env:int
    sounds:tuple

@dataclass(frozen=True)
class Drum:
    pos:int
    fields:tuple
    env:int
    sound:tuple

@dataclass
class Bank:
    fields:tuple
    tbl:int
    slots:list
    instruments:list
    drums:list
    samples:dict
    envelopes:dict

def sound(data,p):
    addr,tuning=read(">II",data,p)
    require(addr!=0 or tuning==0,"nonzero null tuning")
    return addr,tuning # preserve the original binary32 bits exactly

def sample(data,p,raw):
    zero,offset,loop,book,n=read(">5I",data,p)
    require(zero==0 and offset%16==0 and 0<n<=len(raw) and n%2==0 and n%9 in (0,1),"invalid ADPCM sample")
    require(loop!=0 and book!=0,"missing ADPCM metadata")
    payload=span(raw,offset,n)
    require(n%9==0 or payload[-1]==0,"invalid ADPCM pad byte")
    order,predictors=read(">ii",data,book)
    require((order,predictors)==(2,2),"unexpected ADPCM book format")
    coeff=read(">32h",data,book+8)
    start,end,count,padding=read(">IIiI",data,loop)
    require(padding==0 and start<=end and count in (0,-1,1),"invalid ADPCM loop")
    state=read(">16h",data,loop+16) if count else ()
    return Sample(offset,payload,(order,predictors,*coeff),(start,end,count,0),state)

def envelope(data,pos):
    require(pos>0 and pos%4==0,"invalid envelope address")
    start=pos
    for _ in range(MAX_ENV):
        delay,arg=read(">HH",data,pos)
        pos+=4
        if delay>=65533:
            return span(data,start,pos-start)
    raise ValueError("unterminated ADSR envelope")

def parse_bank(entry,tblid,raw):
    ni,nd,shared,date=read(">4I",entry,0)
    require(ni<=128 and nd<=128 and shared in (0,1),"invalid bank header")
    data=entry[16:]
    drumtable,=read(">I",data,0)
    require(bool(nd)==bool(drumtable),"invalid drum table")
    slots=[read(">I",data,4+4*i)[0] for i in range(ni)]
    ip=sorted(p for p in slots if p)
    dp=[read(">I",data,drumtable+4*i)[0] for i in range(nd)]
    require(len(set(ip))==len(ip) and len(set(dp))==len(dp) and dp==sorted(dp) and all(dp),"invalid instrument/drum slots")
    inst=[]
    drums=[]
    for p in ip:
        loaded,lo,hi,release,env=read(">4BI",data,p)
        sounds=tuple(sound(data,p+8+8*i) for i in range(3))
        require(loaded==0 and lo<=hi<=127 and sounds[1][0]!=0 and (sounds[0][0]!=0 or lo==0) and (sounds[2][0]!=0 or hi==127),"invalid instrument")
        inst.append(Instrument(p,(0,lo,hi,release),env,sounds))
    for p in dp:
        release,pan,loaded,padding=read(">4B",data,p)
        snd=sound(data,p+4)
        env,=read(">I",data,p+12)
        require(loaded==padding==0 and pan<=128 and snd[0]!=0,"invalid drum")
        drums.append(Drum(p,(release,pan,0,0),env,snd))
    sample_addrs={s[0] for i in inst for s in i.sounds if s[0]}
    sample_addrs.update(d.sound[0] for d in drums)
    samples={p:sample(data,p,raw) for p in sorted(sample_addrs)}
    envs={p:envelope(data,p) for p in sorted({x.env for x in inst+drums})}
    # Same unused-envelope discovery as the donor: only zero-marked stubs
    # inside the known envelope region, aligned to 16 bytes.
    if envs:
        used={a for p,v in envs.items() for a in range(p,p+align(len(v),16),4)}
        for p in range(min(used)+4,max(used),4):
            if p not in used:
                require(read(">I",data,p)==(0,),"unrecognized unused envelope")
                envs[p]=envelope(data,p)
                used.update(range(p,p+align(len(envs[p]),16),4))
    return Bank((ni,nd,shared,date),tblid,slots,inst,drums,samples,dict(sorted(envs.items())))

def parse_banks(ctl,tbl,count=BANK_COUNT):
    ct=retail_table(ctl,1,count)
    tt=retail_table(tbl,2,count)
    banks=[]
    samples={}
    for (co,cn),(to,tn) in zip(ct,tt):
        b=parse_bank(span(ctl,co,cn),to,span(tbl,to,tn))
        store=samples.setdefault(to,{})
        for s in b.samples.values():
            require(s.offset not in store or store[s.offset]==s,"conflicting shared ADPCM sample")
            store[s.offset]=s
        banks.append(b)
    require(all(samples.values()),"empty sample bank")
    uses=Counter(b.tbl for b in banks)
    for b in banks:
        require(b.fields[2]==(uses[b.tbl]>1),"shared-bank flag mismatch")
    return banks,samples

class CyclicWriter:
    """Donor's garbage padding without materializing historical writes."""
    def __init__(self):
        self.data=bytearray()
        self.scratch=bytearray(65536)
        self.pos=0
    def reset(self):
        self.pos=0
    def add(self,b):
        self.data.extend(b)
        # retain last write to each position of the 64 KiB scratch buffer
        if len(b)>65536:
            self.pos+=len(b)-65536
            b=b[-65536:]
        i=0
        while i<len(b):
            at=self.pos%65536
            n=min(len(b)-i,65536-at)
            self.scratch[at:at+n]=b[i:i+n]
            self.pos+=n
            i+=n
    def align(self,n):
        self.add(b"\0"*(align(len(self.data),n)-len(self.data)))
    def garbage(self,n):
        while len(self.data)%n:
            self.add(bytes([self.scratch[self.pos%65536]]))

def native_table(kind,entries,indices):
    count=len(indices)
    data=bytearray(align(8+16*count,16))
    struct.pack_into("<HH",data,0,kind,count)
    locations=[]
    for entry in entries:
        locations.append((len(data),len(entry)))
        data.extend(entry)
    for i,k in enumerate(indices):
        struct.pack_into("<QI",data,8+16*i,*locations[k])
    data.append(0)
    pad(data,64)
    return bytes(data)

def build_tbl(banks,sample_banks):
    writer=CyclicWriter()
    entries=[]
    ids={}
    offsets={}
    for key,samples in sample_banks.items():
        ids[key]=len(entries)
        writer.reset()
        base=len(writer.data)
        for off,s in sorted(samples.items()):
            writer.align(16)
            offsets[(key,off)]=len(writer.data)-base
            writer.add(s.data)
        writer.align(2)
        writer.garbage(16)
        entries.append(bytes(writer.data[base:]))
    return native_table(2,entries,[ids[b.tbl] for b in banks]),offsets

def used_sample_order(bank):
    # Match the donor's ordering of instrument groups, with percussion
    # inserted at the first instrument following its first sample address.
    result=[]
    pending=bool(bank.drums)
    for inst in bank.instruments:
        if pending and any(p>bank.drums[0].sound[0] for p,_ in inst.sounds if p):
            result.extend(d.sound[0] for d in bank.drums)
            pending=False
        result.extend(p for p,_ in inst.sounds if p)
    if pending:
        result.extend(d.sound[0] for d in bank.drums)
    return list(dict.fromkeys(result))

def build_bank(bank,offsets):
    ni,nd,shared,date=bank.fields
    out=bytearray(align(8*(1+ni),16))
    samples={}
    for p in used_sample_order(bank):
        s=bank.samples[p]
        start=len(out)
        samples[p]=start
        # AudioBankSample: 32-bit flags + pad, 3 pointers, 32-bit size.
        out.extend(struct.pack("<I4xQQQI",0,offsets[(bank.tbl,s.offset)],0,0,len(s.data)))
        pad(out,16)
        struct.pack_into("<Q",out,start+24,len(out))
        out.extend(struct.pack("<ii32h",*s.book))
        pad(out,16)
        struct.pack_into("<Q",out,start+16,len(out))
        if s.loop[2]:
            out.extend(struct.pack("<IIiI16h",*s.loop,*s.state))
        else:
            n=len(s.data)
            end=n//9*16+n%2+n%9
            out.extend(struct.pack("<IIiI",0,end,0,0))
        pad(out,16)
    envs={}
    for p,v in bank.envelopes.items():
        envs[p]=len(out)
        out.extend(v) # ADSR remains big-endian on ARM64
        pad(out,16)
    instpos={}
    def put_sound(s):
        p,bits=s
        out.extend(struct.pack("<QI4x",samples[p] if p else 0,bits))
    for inst in bank.instruments:
        instpos[inst.pos]=len(out)
        out.extend(struct.pack("<4B4xQ",*inst.fields,envs[inst.env]))
        for s in inst.sounds:
            put_sound(s)
    pad(out,16)
    for i,p in enumerate(bank.slots):
        struct.pack_into("<Q",out,8+8*i,instpos[p] if p else 0)
    if bank.drums:
        dp=[]
        for drum in bank.drums:
            dp.append(len(out))
            out.extend(struct.pack("<4B4x",*drum.fields))
            put_sound(drum.sound)
            out.extend(struct.pack("<Q",envs[drum.env]))
        pad(out,16)
        struct.pack_into("<Q",out,0,len(out))
        for p in dp:
            out.extend(struct.pack("<Q",p))
        pad(out,16)
    return struct.pack("<4I",ni,nd,shared,date)+out

def rebuild(ctl,tbl,count=BANK_COUNT,expected_samples=SAMPLE_COUNT):
    banks,sample_banks=parse_banks(ctl,tbl,count)
    total=sum(map(len,sample_banks.values()))
    require(total==expected_samples,"ADPCM sample census mismatch: %d"%total)
    native_tbl,offsets=build_tbl(banks,sample_banks)
    native_ctl=native_table(1,[build_bank(b,offsets) for b in banks],list(range(count)))
    return {"sound/sound_data.ctl":native_ctl,"sound/sound_data.tbl":native_tbl}

def members(rom):
    require(len(rom)==ROM_SIZE,"wrong ROM size")
    return rebuild(span(rom,*CTL),span(rom,*TBL))

def write_bank_members(archive,rom):
    for path,value in members(rom).items():
        archive.writestr(path,value,compress_type=zipfile.ZIP_STORED)

def verify_public_map(donor):
    assets=json.loads((donor/"assets.json").read_text())
    for name,(off,size) in [("ctl",CTL),("tbl",TBL)]:
        require(assets["@sound "+name+" us"]==[size,{"us":[off]}] or (assets["@sound "+name+" us"][0]==size and assets["@sound "+name+" us"][1]["us"]==[off]),"retail sound extent changed")
    indices=sorted(v[-1]["us"][1] for p,v in assets.items() if p.endswith(".aiff") and "us" in v[-1])
    require(indices==list(range(SAMPLE_COUNT)),"public ADPCM census changed")
    require(len(list((donor/"sound/sound_banks").glob("*.json")))==BANK_COUNT,"public bank census changed")

def compare(rom,reference):
    for path,value in members(rom).items():
        other=(reference/Path(path).name).read_bytes()
        if value!=other:
            first=next((i for i,(a,b) in enumerate(zip(value,other)) if a!=b),min(len(value),len(other)))
            raise ValueError("%s native parity failed at offset %d (sizes %d/%d; digests %s/%s)"%(path,first,len(value),len(other),hashlib.sha256(value).hexdigest(),hashlib.sha256(other).hexdigest()))
        print("PASS: exact native bank parity:",path,len(value),"bytes")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    v=sub.add_parser("verify-public-map");v.add_argument("--donor",required=True,type=Path)
    c=sub.add_parser("compare-private");c.add_argument("--rom",required=True,type=Path);c.add_argument("--reference",required=True,type=Path)
    a=p.parse_args()
    try:
        if a.mode=="verify-public-map":
            verify_public_map(a.donor)
            print("PASS: pinned 38-bank, 219-sample US sound inventory")
        else:
            compare(checked_rom(a.rom),a.reference)
    except (ValueError,OSError,KeyError,TypeError,struct.error) as e:
        p.exit(1,"Sound bank contract rejected: "+str(e)+"\n")
if __name__=="__main__":main()
