#!/usr/bin/env python3
"""Synthetic offline audit report tests (no retail ROM)."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import audit_firstboot as audit
import deferred_lookup as late
import vertex_rom as v
import json

report={}
audit.stage(report,"good",lambda:{"objects":1,**audit.summary(b"synthetic fixture")})
names=["obj_%03d"%i for i in range(40)]
def fail():raise late.MissingROMAssets("deferred ROM match missing",names)
audit.stage(report,"bad",fail)
assert report["good"]["status"]=="pass" and report["good"]["bytes"]==17
assert report["bad"]["missing_names"]==names and report["bad"]["missing_count"]==40
assert "obj_039" not in report["bad"]["error"]
raw=bytes(range(64))
identity=dict(name="fixture",section=".rodata",size=len(raw),sha256=v.sha(raw))
alias="residual:"+v.sha(json.dumps(identity,sort_keys=True).encode())
row=dict(identity,alias=alias,block=late.DEFERRED,offset=0,lookup=[late.recipe(raw,"raw")])
data=dict(format=1,status="hash-only-residual-signatures-not-release-clearance",elf_sha256="0"*64,
          excluded={},rows=[row])
assert audit.residual_check(data,b"prefix"+raw)["exact_hits"]==[identity]
assert audit.residual_check(data,b"unrelated")["exact_hit_count"]==0
assert "raw_sha256" not in json.dumps(audit.residual_check(data,b"prefix"+raw))
print("PASS: complete missing-name reports, independent stage status and hash-only local residual matching")

# Local script symbols are not globally unique. Preserve source identities
# in a report instead of forcing a developer to guess the missing level.
identities=[dict(path="levels/a/script.c",name="script_func_local_2",alias="a"),dict(path="levels/b/script.c",name="script_func_local_2",alias="b")]
def duplicate_names():raise late.MissingROMAssets("deferred command match missing",["script_func_local_2"]*2,identities=identities)
audit.stage(report,"duplicate",duplicate_names)
assert report["duplicate"]["missing_count"]==2 and report["duplicate"]["missing_rows"]==identities
print("PASS: duplicate local symbols report distinct source paths")
