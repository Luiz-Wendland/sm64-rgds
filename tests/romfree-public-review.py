#!/usr/bin/env python3
"""Public metadata census must not silently clear unknown native data."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import audit_remaining as audit

contracts={"vertices":{"rows":[{"sha256":"a"*64}]},
           "gfx":{"rows":[{"alias":"__banana_gfx_fixture","fixups":[[0,"x",0]]}]},
           "direct":{"rows":[{"alias":"__banana_direct_fixture","fixups":[]}]} }
def row(name,size,section=".data.rel.ro"):
    return dict(name=name,size=size,section=section,sha256="b"*64)
objects=[row("spans",24),row("spans",40),row("spans",32),
         row("__banana_gfx_fixture_fixups",16),
         row("__banana_gfx_unknown_fixups",16),
         row("bhvFixture",80),row("spans",24),row("spans",24)]
report=audit.public_metadata_review(objects,contracts,1)
assert report["counts"]=={"loader_span_shape_objects":4,"loader_span_shape_bytes":120,
    "contract_fixup_shape_objects":1,"contract_fixup_shape_bytes":16,
    "unclassified_objects":3,"unclassified_bytes":120}
assert report["missing_fixup_shapes"]==[] and report["missing_span_shapes"]=={}
assert report["behavior_name_candidates"]==1
assert report["largest_unclassified"][0]["name"]=="bhvFixture"
assert audit.public_metadata_review([],contracts,1)["missing_fixup_shapes"]==["__banana_gfx_fixture_fixups"]
known={b"a"*64}
assert audit.known_digest_literals(b"\0"+b"a"*64+b"\0"+b"b"*64+b"\0",known)==1
assert audit.known_digest_literals(b"a"*65+b"\0",known)==0
assert audit.known_digest_literals(b"a"*64,known)==0
print("PASS: contract-bound metadata shapes, unknown-object retention, exact digest literal census")
