#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compose every verified geometry rewrite from one original donor tree.

No ROM is read. A private reference must first generate the structural
contracts. Unresolved lists are intentionally retained and reported.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import sys

import vertex_rom as v
import array_rom as a
import gfx_rom as g
import script_rom as s

GROUPS=(("vertices",v,v.emit_header),("arrays",a,a.header),("gfx",g,g.header))
OPTIONAL=(("scripts",s,s.header),)

def groups(contracts):
    return GROUPS+tuple(x for x in OPTIONAL if x[0] in contracts)

def load_contracts(root):
    return {name:v.load(root/(name+"-us.json")) for name,_,_ in GROUPS+OPTIONAL if name in {x[0] for x in GROUPS} or (root/(name+"-us.json")).is_file()}

def stage(donor,contracts):
    root=Path(__file__).resolve().parent
    changes={}
    sources=defaultdict(list)
    sections=[]
    refs=set()
    for name,mod,header in groups(contracts):
        data=contracts[name]
        rows=mod.validate(data)
        refs.add(data["reference_sha256"])
        for r in rows:sources[r["path"]].append((mod,r))
        extras=donor/"src/extras"
        changes[extras/("banana-"+name+".inc")]=header(rows)
        changes[extras/("banana_"+name+".ld")]=(root/("banana_"+name+".ld")).read_text()
        changes[extras/("banana_"+name+".c")]=(root.parent/"src"/("banana_"+name+".c")).read_text()
        flag="BANANA_ROM_"+name.upper()
        sections.append("\nifeq ($("+flag+"),1)\n  BACKEND_CFLAGS += -D"+flag+"=1\n  BACKEND_LDFLAGS += -Wl,-T,src/extras/banana_"+name+".ld\nendif\n")
    if len(refs)!=1:raise ValueError("geometry contracts do not share a reference ELF")
    for path,items in sources.items():
        p=donor/path
        raw=p.read_bytes()
        digest=v.sha(raw)
        if any(r["source_sha256"]!=digest for _,r in items):
            raise ValueError("pinned source differs: "+path)
        identities=[r["name"] for _,r in items]
        if len(set(identities))!=len(identities):raise ValueError("overlapping asset declarations: "+path)
        text=raw.decode("utf-8")
        for _,mod,_ in groups(contracts):
            rows=[r for m,r in items if m is mod]
            if rows:
                try:
                    if mod is s and path==s.LEVEL_DISPATCH_PATH and any(s.dispatch_name(r["name"]) for r in rows):
                        text=mod.rewrite(text,path,rows,level_defs=(donor/"levels/level_defines.h").read_text())
                    else:text=mod.rewrite(text,path,rows)
                except ValueError as exc:
                    raise ValueError("%s: %s (%d %s recipes)"%(path,exc,len(rows),mod.__name__)) from exc
        changes[p]=text
    make=donor/"Makefile";text=make.read_text();anchor="BACKEND_LDFLAGS :=\n"
    if text.count(anchor)!=1 or any("ifeq ($(BANANA_ROM_"+name.upper()+"),1)" in text for name,_,_ in groups(contracts)):
        raise ValueError("expected freshly patched donor Makefile")
    changes[make]=text.replace(anchor,anchor+"".join(sections),1)
    changes[donor/"src/extras/banana_sha256.h"]=(root.parent/"src/banana_sha256.h").read_text()
    # Every source check and rewrite has passed before touching the worktree.
    for p,text in changes.items():
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text)
    print("PASS: composed geometry stage",sum(len(contracts[n]["rows"]) for n,_,_ in groups(contracts)),"reservations in",len(sources),"source files")
    for name,_,_ in groups(contracts):
        print("UNRESOLVED",name,len(contracts[name]["unresolved"]))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--contracts",type=Path,required=True)
    x=p.parse_args()
    try:
        stage(x.donor,load_contracts(x.contracts))
    except (ValueError,OSError,KeyError,TypeError) as exc:
        p.exit(1,"Joint asset stage rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
