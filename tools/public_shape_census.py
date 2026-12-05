#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Public source-only shape inventory; not an ELF/ROM provenance census.

No compilation, ROM, extracted assets, private repositories or binary
payloads are read. All branches are enumerated conservatively, including
inactive regional/configuration branches available in the pinned tree.
External RM2C custom levels are outside the standard RG DS configuration.
Only names, counts and parser diagnostics appear in the report.
A parsed shape is not a verified match.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

import gfx_rom as g
import script_rom as s

def scan(donor):
    rows=[];files=0
    for root in ("actors","levels","bin"):
        for p in sorted((donor/root).rglob("*.c")):
            path=p.relative_to(donor).as_posix()
            text=p.read_text(encoding="utf-8");files+=1
            # Normalize the exact pinned regional split as export does.
            gfx_text=g.normalize_wood_course(text) if path==g.WOOD_PATH else text
            script_text=s.normalize_level_dispatch(text,(donor/"levels/level_defines.h").read_text()) if path==s.LEVEL_DISPATCH_PATH else text
            for kind,defs,shape in (("Gfx",g.declarations(gfx_text),g.macro_variants),
                                    ("script",s.declarations(script_text),s.source_shapes)):
                for d in defs:
                    errors=d.get("parse_errors",[])
                    variants=shape(d)
                    if kind=="Gfx":
                        sizes=[len(x) for x in variants]
                    else:
                        sizes=[len(x[0]) for x in variants]
                    if d["bound"] is not None:
                        sizes=[n for n in sizes if n==d["bound"]]
                        if not sizes:errors=errors+["no parsed shape matches declared extent"]
                    state="unparsed" if not sizes else "partial" if errors else "parsed"
                    rows.append(dict(path=path,name=d["name"],kind=d.get("ctype",kind),
                                     local=d["local"],state=state,
                                     variants=d["variant_count"],parsed_shapes=len(sizes),
                                     errors=dict(sorted(Counter(errors).items()))))
    rows.sort(key=lambda r:(r["kind"],r["path"],r["name"],r["state"]))
    totals={}
    for kind in ("Gfx","GeoLayout","LevelScript"):
        items=[r for r in rows if r["kind"]==kind]
        totals[kind]=dict(total=len(items),**{state:sum(r["state"]==state for r in items)
                                             for state in ("parsed","partial","unparsed")})
    return dict(format=1,scope="public-source-shapes-only-not-linked-ROM-coverage",
                source_files=files,totals=totals,
                excluded_configurations=["external RM2C custom level definitions"],
                exceptions=[r for r in rows if r["state"]!="parsed"])

def selftest():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);p=root/"actors/fixture";p.mkdir(parents=True)
        (p/"model.inc.c").write_text("""
const Gfx good[] = {gsSPEndDisplayList(),};
const Gfx missing[] = {gsUnknownSyntheticMacro(),};
const Gfx conditional[] = {
#if FEATURE
    gsUnknownSyntheticMacro(),
#else
    gsSPEndDisplayList(),
#endif
};
const GeoLayout scene[] = {GEO_END(),};
const GeoLayout unsupported[] = {GEO_UNKNOWN_SYNTHETIC(),};
const LevelScript entry[] = {EXIT(),};
const LevelScript wrong[2] = {EXIT(),};
""")
        result=scan(root)
        assert result["totals"]=={
            "Gfx":dict(total=3,parsed=1,partial=1,unparsed=1),
            "GeoLayout":dict(total=2,parsed=1,partial=0,unparsed=1),
            "LevelScript":dict(total=2,parsed=1,partial=0,unparsed=1)}
        ex={r["name"]:r for r in result["exceptions"]}
        assert ex["missing"]["errors"]=={"unsupported display-list macro: gsUnknownSyntheticMacro":1}
        assert ex["conditional"]["state"]=="partial"
        assert ex["wrong"]["state"]=="unparsed"
    print("PASS: public source census distinguishes parsed, partial, unsupported and extent-mismatch declarations")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--donor",type=Path,required=True)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--require-complete",action="store_true")
    a=ap.parse_args()
    selftest()
    if not all((a.donor/root).is_dir() for root in ("actors","levels","bin")):
        raise ValueError("expected complete public donor source tree")
    report=scan(a.donor)
    for kind,counts in report["totals"].items():
        if not counts["total"]:raise ValueError("empty donor source inventory: "+kind)
    data=json.dumps(report,indent=2,sort_keys=True)+"\n"
    if a.output:a.output.write_text(data,encoding="utf-8")
    print("PUBLIC_SOURCE_CENSUS",json.dumps(report["totals"],sort_keys=True))
    for row in report["exceptions"]:
        print("PUBLIC_SOURCE_EXCEPTION",row["kind"],row["path"],row["name"],row["state"],json.dumps(row["errors"],sort_keys=True))
    print("Public source-shape inventory only; external RM2C custom levels excluded; no claim about active linked ROM/ELF coverage.")
    if a.require_complete and report["exceptions"]:
        raise ValueError("public source parser has unresolved or partial declarations")

if __name__=="__main__":main()
