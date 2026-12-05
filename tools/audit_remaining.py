#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Private linked-data census and direct ROM signature audit.

Inspect every allocated file-backed STT_OBJECT and inventory unlabelled
data gaps. Exact nontrivial raw/16-bit/32-bit signatures are evidence for
review, not a licensing verdict. No original bytes are written to the report.
Missing matches cannot establish that source-derived data is absent.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import re
from pathlib import Path
import struct
import tempfile

from elfmini import Elf,SHT_PROGBITS,SHF_ALLOC,SHF_EXEC
import vertex_rom as v
import stage_geometry as geometry
from collision_recipe import load as collision_rows

MIN_SIGNATURE=64
MIN_DISTINCT=12

def digest(data):
    return hashlib.sha256(data).hexdigest()

def informative(data,minimum=MIN_SIGNATURE,distinct=MIN_DISTINCT):
    return len(data)>=minimum and len(set(data))>=distinct

def variants(data,minimum=MIN_SIGNATURE,distinct=MIN_DISTINCT,raw_only=False):
    if informative(data,minimum,distinct):
        yield "raw",data
        for w in (() if raw_only else (2,4)):
            if len(data)%w==0:
                yield "swap%d"%(8*w),b"".join(data[i:i+w][::-1] for i in range(0,len(data),w))

def locate(data,images,minimum=MIN_SIGNATURE,distinct=MIN_DISTINCT,raw_only=False):
    # Whole-symbol matching only. For long symbols, use a distinctive
    # bounded anchor before comparing every byte of the candidate.
    if not informative(data,minimum,distinct):return None
    for kind,raw in variants(data,minimum,distinct,raw_only):
        # A 64-byte window with the greatest byte diversity is a useful
        # deterministic anchor even when the object contains zero padding.
        anchor_at=max(range(0,len(raw)-minimum+1,minimum),
                      key=lambda at:len(set(raw[at:at+minimum])))
        anchor=raw[anchor_at:anchor_at+minimum]
        if not informative(anchor,minimum,distinct):continue
        for block,image in images.items():
            pos=image.find(anchor)
            while pos>=0:
                off=pos-anchor_at
                if off>=0 and off+len(raw)<=len(image) and image[off:off+len(raw)]==raw:
                    return dict(transform=kind,block=block,offset=off,bytes=len(raw))
                pos=image.find(anchor,pos+1)
    return None

def public_metadata_review(objects,contracts,collision_count):
    """Separate contract-bound metadata shapes from the unresolved inventory.

    Existing reservation verifiers check the actual fixup contents. A name and
    extent alone is not proof that an arbitrary object is safe to redistribute.
    Keep every original census entry and do not issue release clearance.
    """
    expected={}
    spans=Counter()
    widths={"vertices":24,"arrays":24,"gfx":40,"scripts":40,"direct":32}
    for group,contract in contracts.items():
        if group not in widths:continue
        rows=contract["rows"]
        if rows:spans[widths[group]*len(rows)]+=1
        for row in rows:
            if group in ("gfx","scripts"):
                expected[row["alias"]+"_fixups"]=max(8,16*len(row["fixups"]))
            elif group=="direct" and row.get("fixups"):
                expected[row["alias"]+"_fixups"]=16*len(row["fixups"])
    if collision_count:spans[24*collision_count]+=1
    counts=Counter()
    remaining=[]
    seen_fixups=set()
    for row in objects:
        name,n,section=row["name"],row["size"],row["section"]
        if name in expected and expected[name]==n and name not in seen_fixups:
            category="contract_fixup_shape"
            seen_fixups.add(name)
        elif name=="spans" and section==".data.rel.ro" and spans[n]>0:
            category="loader_span_shape"
            spans[n]-=1
        else:
            category="unclassified"
            remaining.append(row)
        counts[category+"_objects"]+=1
        counts[category+"_bytes"]+=n
    return dict(counts=dict(counts),
        missing_fixup_shapes=sorted(set(expected)-seen_fixups),
        missing_span_shapes={str(n):k for n,k in sorted(spans.items()) if k},
        behavior_name_candidates=sum(r["name"].startswith("bhv") for r in remaining),
        largest_unclassified=sorted(remaining,key=lambda r:(-r["size"],r["name"]))[:60],
        status="metadata-shapes-only-not-release-clearance")


def known_digest_literals(data,known):
    """Count only complete NUL-terminated digest literals in a contract set."""
    return sum(1 for m in re.finditer(rb"(?<![0-9a-f])[0-9a-f]{64}\x00",data)
               if m.group()[:-1] in known)


def inventory(e,contracts,images):
    unresolved=defaultdict(set)
    reserved=defaultdict(set)
    for group,mod,_ in geometry.groups(contracts):
        if group not in contracts:continue
        rows=mod.validate(contracts[group])
        for r in rows:
            reserved[r["name"]].add(group)
        for name,reason in contracts[group]["unresolved"]:
            unresolved[name].add(group+":"+reason)
    if "direct" in contracts:
        import direct_rom
        for row in direct_rom.validate(contracts["direct"]):
            reserved[row["name"]].add("direct")
        for name,reason in contracts["direct"]["unresolved"]:
            unresolved[name].add("direct:"+reason)
    collisions=list(collision_rows(Path(__file__).with_name("collision-us.inc")))
    for _,name,*_ in collisions:
        reserved[name].add("collision")
    known_digests={r["sha256"].encode("ascii") for d in contracts.values()
                   for r in d["rows"] if isinstance(r.get("sha256"),str)}
    sections={s.idx:s for s in e.sections if s.type==SHT_PROGBITS and s.flags&SHF_ALLOC and not s.flags&SHF_EXEC and s.size}
    objects=[];coverage=defaultdict(list);counts=Counter()
    matches=[];named_unresolved=[];reserved_in_file=[]
    seen=set()
    for name,addr,n,kind,bind,idx in e.symbols():
        if kind!=1 or not n or idx not in sections:continue
        sec=sections[idx]
        if not sec.addr<=addr<=sec.addr+sec.size-n:
            raise ValueError("object outside its data section: "+name)
        key=(name,addr,n,idx)
        if key in seen:continue
        seen.add(key)
        coverage[idx].append((addr-sec.addr,addr-sec.addr+n))
        data=e.data[sec.off+addr-sec.addr:sec.off+addr-sec.addr+n]
        row=dict(name=name,section=sec.name,size=n,sha256=digest(data))
        counts["objects"]+=1
        counts["object_bytes_including_aliases"]+=n
        if name in reserved and name not in unresolved:
            reserved_in_file.append(dict(row,groups=sorted(reserved[name])))
        elif name in reserved:
            counts["partially_resolved_duplicate_names_in_file"]+=1
        if name in unresolved:
            named_unresolved.append(dict(row,reasons=sorted(unresolved[name])))
        # Metadata hashes and fixup tables are compiler/runtime objects too;
        # they remain in the inventory even if no direct signature matches.
        # Encoded US dialogue arrays have an independently known family.
        # Search their complete short byte strings without endian guessing.
        if images is None:hit=None
        elif name.startswith("dialog_text_DIALOG_"):
            hit=locate(data,images,minimum=16,distinct=6,raw_only=True)
        else:hit=locate(data,images)
        if hit is not None:matches.append(dict(row,match=hit))
        if name not in reserved and name not in unresolved:
            counts["outside_known_asset_census"]+=1
            counts["outside_known_asset_census_bytes"]+=n
        objects.append(row)
    gaps=[]
    for idx,sec in sections.items():
        end=0;gap_bytes=0;gap_count=0;nonzero=0;digest_literals=0
        for start,stop in sorted(coverage[idx]+[(sec.size,sec.size)]):
            if start>end:
                gap=e.data[sec.off+end:sec.off+start]
                gap_bytes+=len(gap);gap_count+=1
                nonzero+=sum(b!=0 for b in gap)
                if images is None and sec.name==".rodata":
                    digest_literals+=known_digest_literals(gap,known_digests)
            end=max(end,stop)
        if gap_bytes:
            row=dict(section=sec.name,bytes=gap_bytes,nonzero_bytes=nonzero,gaps=gap_count)
            if images is None:
                row.update(contract_digest_literals=digest_literals,
                           contract_digest_bytes=65*digest_literals,
                           remaining_nonzero_bytes=nonzero-64*digest_literals)
            gaps.append(row)
    report=dict(format=1,status=("source-only-review-no-rom-comparison" if images is None else "review-required-not-release-clearance"),
                elf_sha256=digest(e.data),counts=dict(counts),
                contract_unresolved={k:len(d["unresolved"]) for k,d in contracts.items()},
                reserved_names_in_file=sorted(reserved_in_file,key=lambda r:(r["name"],r["section"])),
                unresolved_linked_objects=sorted(named_unresolved,key=lambda r:(-r["size"],r["name"])),
                direct_rom_matches=None if images is None else sorted(matches,key=lambda r:(-r["size"],r["name"])),
                uncovered_data_gaps=sorted(gaps,key=lambda r:r["section"]),
                objects=sorted(objects,key=lambda r:(-r["size"],r["name"],r["section"])))
    if images is None:
        report["public_metadata_review"]=public_metadata_review(objects,contracts,len(collisions))
    return report

def residual_signatures(e,contracts):
    """Export hash-only, informative named data signatures for local audit.

    Exclude the already independently verified contract fixup symbols and
    loader spans. The report is a match detector, not proof of absence of
    relocated, transformed, short, low-entropy or unlabelled original data.
    """
    fixups={}
    for group in ("gfx","scripts","direct"):
        for r in contracts.get(group,{}).get("rows",[]):
            if group=="direct" and not r.get("fixups"):continue
            if group!="direct" or r.get("fixups"):
                fixups[r["alias"]+"_fixups"]=max(8,16*len(r["fixups"]))
    span_sizes={24*len(contracts.get(g,{}).get("rows",[])) for g in ("vertices","arrays")}
    span_sizes.update(40*len(contracts.get(g,{}).get("rows",[])) for g in ("gfx","scripts"))
    span_sizes.add(32*len(contracts.get("direct",{}).get("rows",[])))
    span_sizes.add(24*len(list(collision_rows(Path(__file__).with_name("collision-us.inc")))))
    rows={};excluded=Counter()
    for name,addr,size,kind,bind,idx in e.symbols():
        if kind!=1 or not size or not 0<idx<len(e.sections):continue
        sec=e.sections[idx]
        if sec.type!=SHT_PROGBITS or not sec.flags&SHF_ALLOC or sec.flags&SHF_EXEC:continue
        if not sec.addr<=addr<=sec.addr+sec.size-size:raise ValueError("residual object outside section")
        if fixups.get(name)==size or (name=="spans" and sec.name==".data.rel.ro" and size in span_sizes):
            excluded["verified_metadata_shape"]+=1;continue
        native=e.data[sec.off+addr-sec.addr:sec.off+addr-sec.addr+size]
        minimum,distinct,raw_only=(16,6,True) if name.startswith("dialog_text_DIALOG_") else (64,12,False)
        plans=[v.deferred.recipe(raw,mode) for mode,raw in variants(native,minimum,distinct,raw_only)]
        if not plans:
            excluded["short_or_low_entropy"]+=1;continue
        identity=dict(name=name,section=sec.name,size=size,sha256=digest(native))
        alias="residual:"+digest(json.dumps(identity,sort_keys=True).encode())
        rows[alias]=dict(identity,alias=alias,block=v.deferred.DEFERRED,offset=0,lookup=plans)
    return dict(format=1,status="hash-only-residual-signatures-not-release-clearance",
                elf_sha256=digest(e.data),excluded=dict(excluded),
                rows=sorted(rows.values(),key=lambda r:r["alias"]))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--elf",type=Path,required=True)
    p.add_argument("--rom",type=Path,required=True)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--contracts",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        e=Elf(a.elf)
        if e.bits!=64 or e.e!="<" or e.data[18:20]!=b"\xb7\0":raise ValueError("expected AArch64 ELF")
        contracts=geometry.load_contracts(a.contracts)
        report=inventory(e,contracts,v.decoded_sources(v.checked_rom(a.rom),a.donor))
        with a.out.open("x") as f:json.dump(report,f,sort_keys=True,separators=(",",":"));f.write("\n")
        print("LINKED_DATA_CENSUS",json.dumps(dict(report["counts"],direct_rom_matches=len(report["direct_rom_matches"]),reserved_names_in_file=len(report["reserved_names_in_file"]),unresolved_linked_objects=len(report["unresolved_linked_objects"])),sort_keys=True))
        for row in report["direct_rom_matches"][:20]:
            print("REVIEW ROM MATCH",row["name"],row["size"],row["match"]["transform"])
        print("INCONCLUSIVE: complete linked-object inventory is evidence for review, not release clearance")
    except (ValueError,OSError,TypeError,KeyError,struct.error) as exc:
        p.exit(1,"Linked-data census rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
