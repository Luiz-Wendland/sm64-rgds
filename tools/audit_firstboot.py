#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline SM64 USA first-boot audit. No compilation, upload or game launch.

Run from a public metadata kit with the user's locally owned ROM. Only the
JSON report is retained; rebuilt data stays in memory or a temporary folder.
A successful reconstruction is not a redistribution/licensing verdict.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import time

import vertex_rom as v
import array_rom as arrays
import gfx_rom as gfx
import script_rom as scripts
import direct_rom as direct
import source_png_rom as extra
import basepack_rom as base
import special_texture_rom as sky
import deferred_lookup as late
import prepare_rom as prepare

ROOT=Path(__file__).resolve().parent
GROUPS={"vertices":v,"arrays":arrays,"gfx":gfx,"scripts":scripts,"direct":direct}


def summary(data):
    return dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())


def stage(report,name,action):
    print("AUDIT START",name,flush=True)
    start=time.monotonic()
    try:
        result=dict(status="pass",**action())
    except late.MissingROMAssets as exc:
        result=dict(status="fail",error=str(exc),missing_count=len(exc.names),
                    missing_names=list(exc.names))
        if exc.identities is not None:result["missing_rows"]=exc.identities
    except (ValueError,OSError,TypeError,KeyError,IndexError,struct.error,OverflowError) as exc:
        result=dict(status="fail",error=str(exc)[:2000])
    result["seconds"]=round(time.monotonic()-start,3)
    report[name]=result
    print("AUDIT",name,result["status"],result["seconds"],"seconds",flush=True)
    return result


def group_check(name,data,rom):
    module=GROUPS[name]
    rows=module.validate(data)
    if data["unresolved"]:raise ValueError("structural contract has unresolved entries")
    output=module.bundle(data,rom,diagnostic=True) if name=="direct" else module.bundle(data,rom)
    return dict(objects=len(rows),**summary(output))


def residual_check(data,rom):
    if (set(data)!={"format","status","elf_sha256","excluded","rows"} or
        data["format"]!=1 or data["status"]!="hash-only-residual-signatures-not-release-clearance" or
        not late.HEX.fullmatch(data["elf_sha256"]) or len(data["rows"])>10000):
        raise ValueError("invalid residual signature envelope")
    aliases=set()
    for r in data["rows"]:
        if (set(r)!={"name","section","size","sha256","alias","block","offset","lookup"} or
            type(r["size"]) is not int or not 16<=r["size"]<=v.MAX_BLOCK or
            not isinstance(r["name"],str) or not isinstance(r["section"],str) or
            not late.HEX.fullmatch(r["sha256"]) or r["block"]!=late.DEFERRED or
            r["offset"]!=0 or not isinstance(r["lookup"],list) or not 1<=len(r["lookup"])<=3):
            raise ValueError("invalid residual signature row")
        identity={k:r[k] for k in ("name","section","size","sha256")}
        expected="residual:"+v.sha(json.dumps(identity,sort_keys=True).encode())
        if r["alias"]!=expected or expected in aliases:
            raise ValueError("duplicate or invalid residual identity")
        aliases.add(expected)
        modes=set()
        for plan in r["lookup"]:
            late.validate(dict(r,lookup=[plan]),r["size"],{"raw","swap16","swap32"})
            mode=plan["kind"]
            if mode in modes or (mode=="swap16" and r["size"]%2) or (mode=="swap32" and r["size"]%4):
                raise ValueError("invalid residual transform")
            modes.add(mode)
    def decode(row,raw,kind):
        if kind=="raw":return raw
        width=2 if kind=="swap16" else 4
        return b"".join(raw[i:i+width][::-1] for i in range(0,len(raw),width))
    matched=late.resolve(data["rows"],rom,lambda r:r["size"],decode,allow_missing=True)
    hits=[{k:r[k] for k in ("name","section","size","sha256")}
          for r in data["rows"] if r["alias"] in matched]
    return dict(scanned=len(data["rows"]),excluded=data["excluded"],exact_hits=hits,
                exact_hit_count=len(hits),scope="informative whole-symbol raw/endian signatures only")


def audit(rom_path,offset_index=None,previous_index=None):
    rom=v.checked_rom(rom_path)
    with late.session(rom,previous_index,capture=offset_index is not None) as lookup:
        result=audit_rom(rom)
        if offset_index is not None and result["ready_for_device_validation"]:
            lookup.write_index(offset_index)
            result["offset_index_rows"]=len(lookup.found)
        return result

def audit_rom(rom):
    contracts={g:v.load(ROOT/(g+"-us.json")) for g in GROUPS}
    refs={d["reference_sha256"] for d in contracts.values()}
    if len(refs)!=1:raise ValueError("contracts do not share one native reference")
    result=dict(format=1,donor=v.DONOR,reference_sha256=next(iter(refs)),
                scope="offline reconstruction and signature review, not release clearance",
                stages={})
    stages=result["stages"]
    def core():
        spec=v.load(ROOT/"hud-us.json")
        return {"outputs":{name:summary(data) for name,data in
                           prepare.core_outputs(rom,spec,ROOT/"collision-us.inc")}}
    stage(stages,"core",core)
    for name,data in contracts.items():
        stage(stages,name,lambda name=name,data=data:group_check(name,data,rom))
    rows=base.read_sources(ROOT/"basepack-source-us.json")
    recipe=extra.load(ROOT/extra.NAME,rows)
    if recipe is None:raise ValueError("missing complementary image contract")
    resolved={}
    def pngs():
        images,missing=extra.resolve_images(recipe,rows,rom)
        resolved.update(images=images,missing=missing)
        if missing:raise late.MissingROMAssets("extra local images required",[r[0] for r in missing])
        generated=[]
        for path in sorted(extra.fallback_paths(recipe)):
            w,h,rgba=extra.port_art(path)
            if images[path]==extra.tex.png(w,h,rgba):generated.append(path)
        return dict(active=len(images),excluded=len(extra.excluded_paths(recipe)),
                    generated_diagnostics=len(extra.generated_paths(recipe)),
                    independent_port_art=generated,local_required=0)
    stage(stages,"complementary_pngs",pngs)
    def basepack():
        if stages["complementary_pngs"]["status"]!="pass":
            raise ValueError("complementary image reconstruction incomplete")
        topology=v.load(ROOT/"special-us.json")
        if topology["format"]==2:topology=sky.topology(rom)
        with tempfile.TemporaryDirectory(prefix="sm64-local-audit-") as td:
            root=Path(td)
            output=root/"base.zip"
            members=base.build(rom,topology,output,root/"source-resources",recipe,
                               source_result=(resolved["images"],resolved["missing"]))
            return dict(members=members,**summary(output.read_bytes()))
    stage(stages,"basepack",basepack)
    stage(stages,"residual_signatures",lambda:residual_check(v.load(ROOT/"public-residual-signatures.json"),rom))
    result["reconstruction_pass"]=all(stages[n]["status"]=="pass" for n in
        ("core",*GROUPS,"complementary_pngs","basepack"))
    result["residual_review_pass"]=(stages["residual_signatures"]["status"]=="pass" and
                                  stages["residual_signatures"]["exact_hit_count"]==0)
    result["ready_for_device_validation"]=result["reconstruction_pass"] and result["residual_review_pass"]
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rom",required=True,type=Path)
    p.add_argument("--report",required=True,type=Path)
    p.add_argument("--offset-index",type=Path,help="new verified location-only metadata file")
    p.add_argument("--use-offset-index",type=Path,help="reuse an existing local index as untrusted hints")
    a=p.parse_args()
    try:
        if a.report.exists():raise ValueError("report already exists; choose a new filename")
        if a.offset_index is not None and (a.offset_index.exists() or a.offset_index.is_symlink() or a.offset_index.resolve()==a.report.resolve()):
            raise ValueError("offset index must have a distinct new filename")
        report=audit(a.rom,a.offset_index,a.use_offset_index)
        with a.report.open("x",encoding="utf-8") as f:
            json.dump(report,f,indent=2,sort_keys=True);f.write("\n")
        print("ROM_AUDIT",json.dumps({k:report[k] for k in
              ("reconstruction_pass","residual_review_pass","ready_for_device_validation")},sort_keys=True))
        if not report["ready_for_device_validation"]:raise SystemExit(2)
    except (OSError,ValueError,TypeError,KeyError,struct.error) as exc:
        p.exit(1,"Audit rejected: "+str(exc)+"\n")

if __name__=="__main__":main()
