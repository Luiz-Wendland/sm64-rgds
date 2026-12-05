#!/usr/bin/env python3
"""Verify deterministic ZIP assembly and the local-source input boundary."""
from pathlib import Path
import hashlib,json,sys,tempfile,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import package_candidate as pack
import prepare_install as install
import vertex_rom as v

with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    files={"Launcher.sh":(b"#!/bin/sh\n",True),"game/tools/recipe.json":(b"{}",False)}
    a=p/"private-a.zip";b=p/"private-b.zip"
    assert pack.write_archive(a,files)==pack.write_archive(b,files)
    pack.verify_archive(a,files)
    dangling=p/"private-dangling.zip";dangling.symlink_to(p/"not-present.zip")
    try:pack.write_archive(dangling,files)
    except ValueError:pass
    else:raise AssertionError("dangling destination replaced")
    assert dangling.is_symlink()
    special=p/"private-special-mode.zip"
    with zipfile.ZipFile(a) as src,zipfile.ZipFile(special,"w") as dst:
        for info in src.infolist():
            data=src.read(info)
            if info.filename=="Launcher.sh":info.external_attr|=0o4000<<16
            dst.writestr(info,data)
    try:pack.verify_archive(special,files)
    except ValueError:pass
    else:raise AssertionError("special permission bits accepted")
    try:pack.write_archive(p/"release.zip",files)
    except ValueError:pass
    else:raise AssertionError("public filename accepted")
    try:pack.write_archive(p/"private-invalid.zip",{"../escape":(b"x",False)})
    except ValueError:pass
    else:raise AssertionError("unsafe archive path accepted")
    with zipfile.ZipFile(a,"a") as z:z.writestr("game/baserom.us.z64",b"not a real ROM")
    try:pack.verify_archive(a,files)
    except ValueError:pass
    else:raise AssertionError("unexpected extra file accepted")

    # Match the Zelda clean-install ROM rejection gate, using no retail bytes.
    missing_rom=p/"baserom.us.z64"
    try:v.checked_rom(missing_rom)
    except FileNotFoundError:pass
    else:raise AssertionError("missing ROM accepted")
    for size in (0,64,v.ROM_SIZE+1,v.ROM_SIZE):
        with missing_rom.open("wb") as f:f.truncate(size)
        try:v.checked_rom(missing_rom)
        except ValueError as exc:assert "expected exact US" in str(exc)
        else:raise AssertionError("invalid ROM size/digest accepted")
    missing_rom.unlink()
    # Repackage only existing whitelisted private members and compatible
    # location hints, without any ROM or execution of the candidate ELF.
    import deferred_lookup as late
    root=pack.GAME+"/";prefix=root+"tools/"
    raw=b"synthetic bytes"
    row=dict(block=late.DEFERRED,alias="test",lookup=[late.recipe(raw)])
    locator=late.row_key(row);rom_sha="a"*64
    candidate_files={pack.LAUNCHER:(b"#!/bin/sh\n",True),root+"game.elf":(b"fixture ELF",True)}
    for name in ("LICENSE-port.txt","MENU-NOTICES.txt","LEIA-ME-CANDIDATO-PRIVADO.txt"):
        candidate_files[root+name]=(b"fixture",False)
    for name in install.REQUIRED|{"vertices-us.json"}:
        candidate_files[prefix+name]=(b"fixture",False)
    candidate_files[prefix+"hud-us.json"]=(install.encoded({"rom_sha256":rom_sha}),False)
    candidate_files[prefix+"vertices-us.json"]=(install.encoded({"rows":[row]}),False)
    profile=dict(format=1,mode="private-candidate-not-cleared",
                 elf=hashlib.sha256(b"fixture ELF").hexdigest(),
                 recipes={name[len(prefix):]:hashlib.sha256(data).hexdigest()
                          for name,(data,_) in candidate_files.items() if name.startswith(prefix)})
    candidate_files[prefix+install.PROFILE]=(install.encoded(profile),False)
    art=pack.artwork_members()
    assert set(art)=={root+pack.ARTWORK,root+pack.ARTWORK_NOTICE}
    assert all(not executable for _,executable in art.values())
    original=art[root+pack.ARTWORK][0]
    assert original==(ROOT/"minimap.pack").read_bytes()
    assert hashlib.sha256(original).hexdigest()==pack.ARTWORK_SHA256
    try:pack.verify_artwork(original[:-1]+bytes([original[-1]^1]))
    except ValueError:pass
    else:raise AssertionError("corrupt artwork accepted")
    candidate_files.update(art)
    candidate_files[pack.MANIFEST]=(pack.manifest_payload(candidate_files,"a"*40),False)
    candidate=p/"private-original.zip";pack.write_archive(candidate,candidate_files)
    read,profile_check=pack.read_candidate(candidate)
    assert read==candidate_files and pack.manifest_verify(read,required=True)["source_commit"]=="a"*40
    for name in (pack.LAUNCHER,root+"MENU-NOTICES.txt",root+pack.ARTWORK_NOTICE,pack.MANIFEST):
        altered=dict(candidate_files)
        data,executable=altered[name]
        altered[name]=(data+b"x",executable)
        bad=p/("private-tampered-"+str(len(list(p.glob("private-tampered-*"))))+".zip")
        pack.write_archive(bad,altered)
        try:pack.read_candidate(bad)
        except (ValueError,json.JSONDecodeError):pass
        else:raise AssertionError("tampered candidate accepted: "+name)
    index=p/late.INDEX_NAME
    index.write_bytes(install.encoded(dict(format=1,rom_sha256=rom_sha,
                     rows={locator:[-1,42,None],"b"*64:[-1,12,None]})))
    accelerated=p/"private-fast.zip";pack.attach_index(candidate,index,accelerated)
    with zipfile.ZipFile(accelerated) as z:
        assert set(z.namelist())==set(candidate_files)|{root+late.INDEX_NAME}
        for name,(data,_) in candidate_files.items():
            if name!=pack.MANIFEST:assert z.read(name)==data
        refreshed,_=pack.read_candidate(accelerated)
        assert pack.manifest_verify(refreshed,required=True)["source_commit"]=="a"*40
        assert json.loads(z.read(root+late.INDEX_NAME))["rows"]=={locator:[-1,42,None]}
    for broken in ("missing-notice","corrupt-art"):
        malformed=dict(candidate_files)
        if broken=="missing-notice":del malformed[root+pack.ARTWORK_NOTICE]
        else:malformed[root+pack.ARTWORK]=(original[:-1]+bytes([original[-1]^1]),False)
        bad=p/("private-"+broken+".zip")
        pack.write_archive(bad,malformed)
        try:pack.attach_index(bad,index,p/("private-"+broken+"-out.zip"))
        except ValueError:pass
        else:raise AssertionError("invalid artwork accepted: "+broken)
    # Old candidates remain valid for the offset-only operation.
    legacy={k:v for k,v in candidate_files.items() if k not in art and k!=pack.MANIFEST}
    legacy_path=p/"private-legacy.zip"
    pack.write_archive(legacy_path,legacy)
    pack.attach_index(legacy_path,index,p/"private-legacy-fast.zip")
    index.write_bytes(install.encoded(dict(format=1,rom_sha256="c"*64,rows={locator:[-1,42,None]})))
    try:pack.attach_index(candidate,index,p/"private-wrong-rom.zip")
    except ValueError:pass
    else:raise AssertionError("wrong ROM index accepted")
    assert not (p/"private-wrong-rom.zip").exists()

    game=p/"game";(game/"tools").mkdir(parents=True);donor=p/"donor"
    name="textures/fixture/custom.png"
    value=b"\x89PNG\r\n\x1a\nfixture"
    blob=hashlib.sha1(b"blob "+str(len(value)).encode()+b"\0"+value).hexdigest()
    data=dict(format=1,donor=v.DONOR,rows=[[name,blob,len(value)]])
    (game/"tools/basepack-source-us.json").write_text(json.dumps(data))
    before=install.source_status(game)
    assert before==dict(total=1,reconstructed=0,local_required=1,verified=0,missing=[name],invalid=[])
    try:install.check_sources(game)
    except ValueError as exc:assert "1 faltando, 0 invalidos" in str(exc)
    else:raise AssertionError("missing source accepted by preflight")
    assert not (game/"source-resources").exists()
    # A locally authenticated ROM match removes the exact corresponding
    # image from the required source rows, not an arbitrary missing file.
    old_checked,old_resolve=v.checked_rom,install.extra.resolve_images
    try:
        v.checked_rom=lambda path:b"synthetic checked ROM"
        install.extra.resolve_images=lambda recipe,rows,rom:({name:b"reconstructed"},[])
        assert install.rom_source_requirements(game,p/"synthetic.z64")==[]
        assert install.check_sources(game,[])["reconstructed"]==1
        assert not (game/"source-resources").exists()
    finally:
        v.checked_rom,install.extra.resolve_images=old_checked,old_resolve
    source=donor/name;source.parent.mkdir(parents=True);source.write_bytes(b"invalid")
    try:install.import_sources(game,donor)
    except ValueError:pass
    else:raise AssertionError("bad local source PNG accepted")
    assert not (game/"source-resources").exists()
    source.write_bytes(value)
    install.import_sources(game,donor)
    local=game/"source-resources"/name
    assert local.read_bytes()==value
    assert install.check_sources(game)["verified"]==1
    local.write_bytes(b"bad")
    status=install.source_status(game)
    assert status["missing"]==[] and status["invalid"]==[name] and status["verified"]==0
    try:install.check_sources(game)
    except ValueError as exc:assert "0 faltando, 1 invalidos" in str(exc)
    else:raise AssertionError("corrupt local source accepted by preflight")
    assert local.read_bytes()==b"bad"
    local.write_bytes(value)
    install.import_sources(game,donor)
    assert not list(game.glob(".source-import-*"))
print("PASS: deterministic private ZIP, member whitelist, and transactional authorized source import")
