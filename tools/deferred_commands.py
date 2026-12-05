#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""First-boot lookup of pointer-bearing command streams.

Only hashed anchors, reviewed transform identities, exact extents and
the canonical native digest are stored at build time. Linked pointer
identities are separately bound by the native source/ELF exporters.
A deferred match is not evidence of an original segmented address.
"""
from collections import defaultdict
import hashlib
import struct
from anchor_scan import Search
from deferred_lookup import DEFERRED,HEX,images,sha,MissingROMAssets,current,Progress,scan_total,block_image

SIZES=(2,4,8,16,32)
MAX_EXTENT=16*1024*1024

def make_plan(kind,extent,anchors=(),hint=None,raw=None,align=4):
    if not 0<extent<=MAX_EXTENT:raise ValueError("invalid deferred command extent")
    if raw is not None:
        if len(raw)!=extent:raise ValueError("wrong exact command extent")
        anchors=list(anchors)+[(0,raw)]
    scored=[]
    for off,value in anchors:
        if len(value)<2:continue
        n=max(x for x in SIZES if x<=len(value))
        # Search anchors are hashes of a bounded, distinctive window.
        j=max(range(0,len(value)-n+1,align),key=lambda i:len(set(value[i:i+n])))
        at=-1 if off==-1 else off+j
        if at!=-1 and not 0<=at<=extent-n:continue
        window=value[j:j+n]
        scored.append((n,len(set(window)),at,sha(window)))
    selected=[]
    for n,_,off,digest in sorted(scored,reverse=True):
        if all(x[2]!=digest for x in selected):selected.append([off,n,digest])
        if len(selected)==3:break
    if hint is not None and (hint<0 or hint%align or hint+extent>MAX_EXTENT):hint=None
    if not selected and hint is None:return None
    return dict(kind=kind,extent=extent,hint=hint,anchors=selected,
                raw_sha256=sha(raw) if raw is not None else None)

def validate(row,kinds,extent,align,any_offset=()):
    if row["block"]!=DEFERRED:
        if "plans" in row:raise ValueError("deferred plans on resolved command")
        return False
    plans=row.get("plans")
    if row["offset"]!=0 or "raw_sha256" in row or "transform" in row or "match_kind" in row or not isinstance(plans,list) or not 1<=len(plans)<=12:
        raise ValueError("invalid deferred command row")
    seen=set()
    for p in plans:
        if not isinstance(p,dict) or set(p)!={"kind","extent","hint","anchors","raw_sha256"}:
            raise ValueError("invalid command lookup plan")
        kind=p["kind"];n=p["extent"];hint=p["hint"]
        if kind not in kinds or kind in seen or type(n) is not int or not 0<n<=MAX_EXTENT or n!=extent(row,kind):
            raise ValueError("invalid deferred command transform/extent")
        seen.add(kind)
        if hint is not None and (type(hint) is not int or hint<0 or hint%align or hint+n>MAX_EXTENT):
            raise ValueError("invalid deferred command hint")
        digest=p["raw_sha256"]
        if digest is not None and (not isinstance(digest,str) or not HEX.fullmatch(digest)):
            raise ValueError("invalid exact raw command digest")
        anchors=p["anchors"]
        if not isinstance(anchors,list) or len(anchors)>3 or (not anchors and hint is None):
            raise ValueError("missing/oversized deferred anchor set")
        for a in anchors:
            if not isinstance(a,list) or len(a)!=3:raise ValueError("invalid deferred anchor")
            off,size,h=a
            if (type(off) is not int or type(size) is not int or size not in SIZES or size>n or
                (off==-1 and kind not in any_offset) or
                (off!=-1 and (off<0 or off%align or off+size>n)) or
                not isinstance(h,str) or not HEX.fullmatch(h)):
                raise ValueError("invalid deferred anchor extent/hash")
    return True

def resolve(rows,rom,decode,align,guard=None,allow_missing=False):
    pending={r["alias"]:r for r in rows if r["block"]==DEFERRED}
    if not pending:return {}
    done={};attempts=defaultdict(int);s=current(rom);progress=Progress(rom,len(pending))
    def accept(key,p,block,image,off):
        if key not in pending or off<0 or off%align or off+p["extent"]>len(image):return False
        attempts[key]+=1
        if attempts[key]>1000000:raise ValueError("deferred command search limit: "+pending[key]["name"])
        row=pending[key];raw=image[off:off+p["extent"]]
        if p["raw_sha256"] is not None and sha(raw)!=p["raw_sha256"]:return False
        try:
            if guard is not None and not guard(row,p,raw,block,image,off):return False
            native=decode(row,raw,p["kind"])
        except (ValueError,TypeError,KeyError,IndexError,OverflowError,struct.error):return False
        if sha(native)!=row["sha256"]:return False
        done[key]=native;del pending[key]
        if s is not None:s.record(row,block,off,p["kind"])
        progress.update(len(done))
        return True
    if s is not None and s.hints:
        for key,row in list(pending.items()):
            entry=s.candidate(row)
            if entry is None:continue
            block,off,kind=entry;image=block_image(rom,block)
            if image is None:continue
            for p in row["plans"]:
                if p["kind"]==kind and accept(key,p,block,image,off):
                    s.index_hits+=1;break
    if not pending:
        progress.finish(len(done));return done
    blocks=images(rom)
    # Original source suffixes are only speculative offsets; canonical
    # native digest and separately bound fixups remain mandatory.
    for key,row in list(pending.items()):
        for p in row["plans"]:
            if key not in pending:break
            if p["hint"] is None:continue
            if any(accept(key,p,b,image,p["hint"]) for b,image in blocks.items() if b>=0):break
    # Process strongest alternative anchors first. Group by size and
    # hash so every pass scans the ROM only once, not once per symbol.
    for rank in range(3):
        groups=defaultdict(lambda:defaultdict(list))
        for key,row in pending.items():
            for p in row["plans"]:
                if rank>=len(p["anchors"]):continue
                off,size,digest=p["anchors"][rank]
                groups[size][bytes.fromhex(digest)].append((key,p,off))
        for size,wanted in sorted(groups.items(),reverse=True):
            active={key for items in wanted.values() for key,_,_ in items if key in pending}
            if not active:continue
            print("BANANA-ROM: deferred command anchors",size,"bytes;",len(active),"objects",flush=True)
            windows=scan_total(blocks,size,align)
            progress.update(len(done),0,windows,force=True)
            with Search(wanted,size) as search:
                print("BANANA-ROM: command anchor backend",search.backend,flush=True)
                for block,image in blocks.items():
                    if not active:break
                    for pos,digest in search.scan(image,align,lambda n:progress.update(len(done),n,windows)):
                        for key,p,off in wanted[digest]:
                            if key not in active:continue
                            offsets=range(0,p["extent"]-size+1,align) if off==-1 else (off,)
                            if any(accept(key,p,block,image,pos-delta) for delta in offsets):
                                active.discard(key)
                        if not active:break
                scanned=search.scanned
            if s is not None:s.scan_windows+=scanned
            progress.update(len(done),scanned,windows,force=True)
        if not pending:break
    progress.finish(len(done))
    if pending and not allow_missing:
        names=sorted(r["name"] for r in pending.values())
        identities=sorted((dict(path=r.get("path",""),name=r["name"],alias=r["alias"]) for r in pending.values()),
                          key=lambda r:(r["path"],r["name"],r["alias"]))
        raise MissingROMAssets("deferred command match missing",names,20,identities=identities)
    return done
