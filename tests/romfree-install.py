#!/usr/bin/env python3
"""A complete staging and cache fixture, without any retail bytes."""
from pathlib import Path
import sys
import tempfile
import struct
import hashlib
import os
import io
import contextlib
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import prepare_install as install
import stage_geometry as joint
import vertex_rom as v
import array_rom as a
import gfx_rom as g

with tempfile.TemporaryDirectory() as td:
    game=Path(td)
    key="fixture"
    outputs=["hud.pack","res/base.zip"]
    def make(p):
        (p/"res").mkdir()
        (p/"hud.pack").write_bytes(b"HUD")
        (p/"res/base.zip").write_bytes(b"resources")
    assert not (game/"res").exists()
    with install.preparation_lock(game):
        assert not (game/"res").exists()
        install.publish(game,key,outputs,make)
    assert install.valid_cache(game,key,outputs)
    assert (game/"res").is_dir()
    with patch.object(install,"file_state",side_effect=AssertionError("wrong key read cache")):
        assert not install.valid_cache(game,"changed",outputs)
    original=(game/"res/base.zip").stat()
    (game/"res/base.zip").write_bytes(b"corrupted") # same size as resources
    os.utime(game/"res/base.zip",ns=(original.st_atime_ns,original.st_mtime_ns))
    assert not install.valid_cache(game,key,outputs)
    def fail(p):
        (p/"hud.pack").write_bytes(b"partial")
        raise ValueError("synthetic failure")
    try:install.publish(game,key,outputs,fail)
    except ValueError:pass
    else:raise AssertionError("failed staging accepted")
    assert (game/"hud.pack").read_bytes()==b"HUD"
    install.publish(game,key,outputs,make)
    assert install.valid_cache(game,key,outputs)
    assert not list(game.glob(".rom-preparing-*"))
    with install.preparation_lock(game):
        try:
            with install.preparation_lock(game):pass
        except ValueError:pass
        else:raise AssertionError("concurrent preparation allowed")
    with install.preparation_lock(game):pass
    (game/"hud.pack").write_bytes(b"NEW")
    assert not install.valid_cache(game,key,outputs)
    install.publish(game,key,outputs,make)
    assert install.valid_cache(game,key,outputs)

# Full clean -> warm -> interrupted/recovered preparation entry point.
# Mock only external game-data inputs; exercise the real locking, cache,
# staging, offset session and publish code without using retail bytes.
with tempfile.TemporaryDirectory() as td:
    game=Path(td)/"new-install";game.mkdir()
    tools=game/"tools";tools.mkdir()
    rom=game/"baserom.us.z64"
    profile=dict(format=1,mode="private-candidate-not-cleared",
                 external_data=False,groups=[],recipes={},elf="fixture")
    def generate(rom,destination,tools):
        for name in install.CORE:(destination/name).write_bytes(name.encode())
    with patch.object(install,"__file__",str(tools/"prepare_install.py")), \
         patch.object(install,"read_profile",return_value=profile), \
         patch.object(v,"checked_rom",return_value=b"fixture"), \
         patch.object(install,"generate_geometry",side_effect=generate) as gen:
        assert not (game/install.STAMP).exists()
        assert not (game/".rom-preparation.lock").exists()
        assert install.prepare(game,rom) is True
        assert gen.call_count==1
        log=io.StringIO()
        with contextlib.redirect_stdout(log):
            assert install.prepare(game,rom) is False
        assert "BANANA-PROGRESS:" not in log.getvalue()
        assert gen.call_count==1
        # A marked stage simulates SIGKILL after starting a fresh rebuild.
        abandoned=game/(install.STAGE_PREFIX+"abcdefgh");abandoned.mkdir()
        (abandoned/install.STAGE_MARKER).write_bytes(install.STAGE_MAGIC)
        (abandoned/"partial").write_bytes(b"not cache")
        unrelated=game/(install.STAGE_PREFIX+"12345678");unrelated.mkdir()
        (unrelated/"keep").write_bytes(b"user file")
        alias=game/(install.STAGE_PREFIX+"zzzzzzzz");alias.symlink_to(unrelated)
        saves=game/"conf";saves.mkdir();(saves/"save").write_bytes(b"save")
        assert install.prepare(game,rom) is False
        assert not abandoned.exists() and (unrelated/"keep").read_bytes()==b"user file"
        assert alias.is_symlink() and (saves/"save").read_bytes()==b"save"
        (game/"hud.pack").write_bytes(b"corrupt")
        assert install.prepare(game,rom) is True and gen.call_count==2
        assert (saves/"save").read_bytes()==b"save"
    # A missing game directory is not silently created by the lock.
    missing=game/"not-installed"
    try:
        with install.preparation_lock(missing):pass
    except ValueError:pass
    else:raise AssertionError("missing installation accepted")
    assert not missing.exists()

with tempfile.TemporaryDirectory() as td:
    game=Path(td)/"game";game.mkdir()
    outside=Path(td)/"outside";outside.mkdir()
    (outside/"base.zip").write_bytes(b"preserve")
    (game/"res").symlink_to(outside)
    (game/"hud.pack").write_bytes(b"preserve")
    def stage(p):
        (p/"res").mkdir();(p/"res/base.zip").write_bytes(b"new")
        (p/"hud.pack").write_bytes(b"new")
    try:install.publish(game,"fixture",["hud.pack","res/base.zip"],stage)
    except (ValueError,OSError):pass
    else:raise AssertionError("unsafe output directory accepted")
    assert (game/"hud.pack").read_bytes()==(outside/"base.zip").read_bytes()==b"preserve"

# Menu/executable-only recompiles do not change the asset identity.
row={"alias":"fixture","sha256":"c"*64,"fixups":[[0,"target",0]]}
contract={"reference_sha256":"a"*64,"rows":[row],"format":1}
a_digest=install.contract_digest(install.encoded(contract))
contract["reference_sha256"]="b"*64
assert install.contract_digest(install.encoded(contract))==a_digest
profile=dict(format=1,mode="private-candidate-not-cleared",external_data=True,
             groups=["gfx"],recipes={"gfx-us.json":"old"},elf="old")
recipes={"gfx-us.json":a_digest}
rom_digest=b"fixture"
identity=install.asset_key(profile,recipes,rom_digest)
profile.update(elf="new",recipes={"gfx-us.json":"new"})
assert install.asset_key(profile,recipes,rom_digest)==identity
for changed in (dict(row,sha256="d"*64),dict(row,fixups=[[0,"other",0]])):
    modified=dict(contract,rows=[changed])
    assert install.asset_key(profile,{"gfx-us.json":install.contract_digest(install.encoded(modified))},rom_digest)!=identity
assert install.asset_key(profile,recipes,b"other ROM")!=identity

with tempfile.TemporaryDirectory() as td:
    donor=Path(td)
    path="actors/fixture/model.inc.c"
    p=donor/path;p.parent.mkdir(parents=True)
    source="""static const Vtx points[] = {{{{1,2,3},0,{0,0},{0,0,0,0}}}};
static const Collision col[] = {1,2,3,4};
static const Gfx dl[] = {
 gsSPVertex(points,1,0),
 gsSPEndDisplayList(),
};
"""
    p.write_text(source)
    (donor/"Makefile").write_text("BACKEND_LDFLAGS :=\n")
    common=dict(path=path,local=True,source_sha256=v.sha(source.encode()),block=-1,offset=0)
    outer=dict(format=1,donor=v.DONOR,reference_sha256="a"*64,unresolved=[])
    inv=dict(source_names=1,linked_names=1,matched=1,unresolved=0,not_linked=0)
    vertex=dict(common,name="points",alias=v.alias(path,"points"),count=1,sha256="b"*64)
    array=dict(common,name="col",ctype="Collision",alias=a.identity(path,"col"),count=4,sha256="c"*64)
    gfx=dict(common,name="dl",alias=g.alias(path,"dl"),count=2,pairs=[],fixups=[[0,"points",0]],raw_sha256="d"*64,sha256="e"*64)
    contracts={"vertices":dict(outer,rows=[vertex],inventory=inv),"arrays":dict(outer,rows=[array],inventory=dict(inv,by_category={"collision":1}),pointer_inventory={}),"gfx":dict(outer,rows=[gfx],inventory={"matched":1,"unresolved":0,"reasons":{}})}
    joint.stage(donor,contracts)
    result=p.read_text()
    assert all(r["alias"] in result for r in (vertex,array,gfx))
    assert "gsSPVertex(points,1,0)" not in result and "(uintptr_t)(points)" in result
    assert all("BANANA_ROM_"+n.upper() in (donor/"Makefile").read_text() for n in contracts)
    assert len(list((donor/"src/extras").glob("banana-*.inc")))==3
print("PASS: unified source-only geometry stage and transactional first-boot cache")
