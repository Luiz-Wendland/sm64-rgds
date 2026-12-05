#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local first-boot reconstruction for explicitly profiled private candidates.

The profile binds the ELF, recipes and external-data mode. A stamp is only
a cache validation aid, not distribution approval. Nothing is downloaded.
Unreconstructible PNG extras must be supplied locally from an authorized source.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import re
import shutil
import errno
import fcntl
import time
from contextlib import contextmanager

from elfmini import Elf,SHT_NOBITS,SHF_ALLOC,SHF_WRITE,SHF_EXEC
import basepack_rom as base
import source_png_rom as extra
import special_texture_rom as sky
import vertex_rom as v
from prepare_rom import write_if_changed,generate as generate_geometry
import deferred_lookup as late

PROFILE="install-profile.json"
STAMP=".rom-cache.json"
STAGE_PREFIX=".rom-preparing-"
STAGE_MARKER=".sm64-preparation-owned"
STAGE_MAGIC=b"sm64-rgds-firstboot-v1\n"
CORE=("hud.pack","mario-anims.arm64","demos.arm64","collision.arm64")
GROUPS={"vertices":".banana_vertices","arrays":".banana_arrays","gfx":".banana_gfx","scripts":".banana_scripts"}
REQUIRED={"prepare_rom.py","hud-us.json","collision_recipe.py","collision-us.inc","vertex_rom.py","elfmini.py","array_rom.py","gfx_rom.py","script_rom.py","texture_rom.py","textures-us.json","special_texture_rom.py","sequence_rom.py","sequences-us.json","sound_bank_rom.py","basepack_rom.py","basepack-source-us.json","prepare_install.py","source_png_rom.py","deferred_lookup.py","deferred_commands.py","anchor_scan.py"}

def need(ok,msg):
    if not ok:raise ValueError(msg)

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def encoded(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode()

def inspect(game,external,asset_recipes=None):
    root=game/"tools"
    e=Elf(game/"game.elf")
    need(e.bits==64 and e.e=="<" and e.data[18:20]==b"\xb7\0","expected native AArch64 game.elf")
    sections={s.name:s for s in e.sections}
    selected=[]
    for group,section in GROUPS.items():
        contract=root/(group+"-us.json")
        active=section in sections
        need(active==contract.is_file(),"ELF/recipe mismatch: "+group)
        if active:
            s=sections[section]
            need(s.type==SHT_NOBITS and s.size>0 and s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)==SHF_ALLOC|SHF_WRITE,"invalid reservation: "+section)
            selected.append(group)
    direct=any(n in sections for n in (".banana_direct_ro",".banana_direct_rw"))
    need(direct==(root/"direct-us.json").is_file(),"ELF/direct recipe mismatch")
    if direct:
        import direct_rom
        direct_rom.validate(json.loads((root/"direct-us.json").read_text()))
        for name in direct_rom.SECTIONS:
            if name in sections:need(sections[name].type==SHT_NOBITS,"invalid direct reservation")
        selected.append("direct")
    need(not external or (root/"special-us.json").is_file(),"missing special texture topology")
    required=REQUIRED|{g+"-us.json" for g in selected}
    if direct:required.update(("direct_rom.py","goddard_rom.py"))
    runtime_sky=False
    if external:
        required.add("special-us.json")
        topology=json.loads((root/"special-us.json").read_text())
        sky.validate(topology)
        runtime_sky=topology["format"]==2
        has_runtime=any(n=="banana_skybox_runtime_init" and kind==2 and idx>0
                        for n,addr,size,kind,bind,idx in e.symbols())
        need(has_runtime==runtime_sky,"ELF/skybox topology mode mismatch")
        source_rows=base.read_sources(root/"basepack-source-us.json")
        recipe=extra.load(root/extra.NAME,source_rows)
        if recipe is not None:
            extra.verify_linked_exclusions(recipe,source_rows,e)
            required.add(extra.NAME)
    scanner=root/"anchor-scan.so"
    if scanner.exists() or scanner.is_symlink():
        need(scanner.is_file() and not scanner.is_symlink(),"unsafe native anchor scanner")
        required.add("anchor-scan.so")
    # Explicit whitelist, not an arbitrary directory scan.
    files={}
    contracts={g+"-us.json" for g in selected}
    for n in sorted(required):
        if asset_recipes is not None and n in contracts:
            raw=(root/n).read_bytes()
            files[n]=hashlib.sha256(raw).hexdigest()
            asset_recipes[n]=contract_digest(raw)
        else:
            files[n]=digest(root/n)
            if asset_recipes is not None:asset_recipes[n]=files[n]
    result=dict(format=1,mode="private-candidate-not-cleared",elf=hashlib.sha256(e.data).hexdigest(),external_data=external,groups=selected,recipes=files)
    if runtime_sky:result["runtime_skybox"]=True
    return result

def profile(game,external):
    value=inspect(game,external)
    write_if_changed(game/"tools"/PROFILE,encoded(value))
    return value

def read_profile(game,asset_recipes=None):
    value=json.loads((game/"tools"/PROFILE).read_text())
    need(isinstance(value,dict) and type(value.get("external_data")) is bool,"invalid install profile")
    need(value==inspect(game,value["external_data"],asset_recipes),"profile does not match executable and recipes")
    return value

def contract_digest(raw):
    """Hash all contract data except the source-reference ELF provenance.
    Row order, sizes, canonical hashes and fixups remain bound. The full
    contract digest is separately checked by read_profile.
    """
    contract=json.loads(raw)
    need(isinstance(contract,dict) and isinstance(contract.get("reference_sha256"),str)
         and late.HEX.fullmatch(contract["reference_sha256"]),"invalid reference provenance")
    del contract["reference_sha256"]
    return hashlib.sha256(encoded(contract)).hexdigest()

def asset_key(value,asset_recipes,rom_digest):
    need(set(asset_recipes)==set(value["recipes"]),"incomplete asset identity")
    identity=dict(format=2,mode=value["mode"],external_data=value["external_data"],
                  groups=value["groups"],runtime_skybox=value.get("runtime_skybox",False),
                  recipes=asset_recipes)
    return hashlib.sha256(encoded(identity)+rom_digest).hexdigest()

def names(value):
    out=list(CORE)+[g+".arm64" for g in value["groups"]]
    if value["external_data"]:out.append("res/base.zip")
    if value.get("runtime_skybox"):out.append(sky.RUNTIME_MAP)
    return out

def file_state(path,durable=False):
    need(path.is_file() and not path.is_symlink(),"missing generated file: "+str(path))
    h=hashlib.sha256()
    with path.open("rb") as f:
        before=os.fstat(f.fileno())
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
        if durable:os.fsync(f.fileno())
        after=os.fstat(f.fileno())
    need((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns),
         "generated file changed during verification: "+str(path))
    return {"bytes":after.st_size,"sha256":h.hexdigest()}

def sync_directory(path):
    # Some FAT/exFAT drivers cannot fsync directories. File fsync and
    # full digest validation on next boot remain mandatory in that case.
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:
        try:os.fsync(fd)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL,errno.ENOTSUP):raise
    finally:os.close(fd)

@contextmanager
def preparation_lock(game):
    # The installation root must exist, but no cache/output directory is
    # required on first launch. Never create an empty installation here.
    need(game.is_dir(),"missing game installation directory")
    # Keep the lock inode to prevent concurrent independent locks.
    fd=os.open(game/".rom-preparation.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise ValueError("another ROM preparation is running") from exc
        yield
    finally:os.close(fd)

def recover_staging(game):
    """Under the preparation lock, remove only our marked abandoned stages.
    Never delete unmarked directories, symlinks, saves, ROMs or old caches.
    """
    for path in game.glob(STAGE_PREFIX+"*"):
        if (not re.fullmatch(re.escape(STAGE_PREFIX)+r"[a-z0-9_]{8}",path.name)
            or path.is_symlink() or not path.is_dir()):
            continue
        marker=path/STAGE_MARKER
        try:
            if (marker.is_symlink() or not marker.is_file() or
                marker.stat().st_size!=len(STAGE_MAGIC) or marker.read_bytes()!=STAGE_MAGIC):
                continue
            shutil.rmtree(path)
            print("BANANA-ROM: recovered interrupted staging",path.name,flush=True)
        except OSError as exc:
            print("BANANA-ROM: could not clean interrupted staging:",str(exc)[:180],flush=True)

def output_path(game,name,create_parent=False):
    parts=Path(name).parts
    need(parts and not Path(name).is_absolute() and all(p not in (".","..") for p in parts),
         "invalid output path")
    parent=game
    for part in parts[:-1]:
        parent=parent/part
        if create_parent:parent.mkdir(exist_ok=True)
        need(not parent.is_symlink() and parent.is_dir(),"unsafe or missing output directory: "+str(parent))
    result=parent/parts[-1]
    need(not result.is_symlink(),"unsafe generated output: "+str(result))
    return result

def valid_cache(game,key,outputs):
    try:
        stamp=json.loads((game/STAMP).read_text())
        if (not isinstance(stamp,dict) or set(stamp)!={"format","key","outputs"} or
            stamp["format"]!=1 or stamp["key"]!=key or
            not isinstance(stamp["outputs"],dict) or set(stamp["outputs"])!=set(outputs)):
            return False
        # Keep full hashes even for same-size and same-mtime corruption.
        return all(stamp["outputs"][n]==file_state(output_path(game,n)) for n in outputs)
    except (OSError,ValueError,KeyError,TypeError):
        return False

def publish(game,key,outputs,generate,progress=False):
    # Rebuild all members into a private directory before replacing anything.
    with tempfile.TemporaryDirectory(dir=game,prefix=STAGE_PREFIX) as temp:
        temp=Path(temp)
        # Persist ownership before producing anything expensive so a later
        # locked run can reclaim this directory after SIGKILL/power loss.
        write_if_changed(temp/STAGE_MARKER,STAGE_MAGIC)
        sync_directory(temp);sync_directory(game)
        generate(temp)
        total=2*len(outputs)+1
        if progress:late.begin_phase(9,total);late.detail("verify",0,total)
        states={}
        for j,n in enumerate(outputs,1):
            states[n]=file_state(output_path(temp,n),durable=True)
            if progress:late.detail("verify",j,total)
        # Validate/create every destination directory before replacing
        # even the first file; a clean install has no res directory yet.
        targets={n:output_path(game,n,create_parent=True) for n in outputs}
        for j,n in enumerate(outputs,1):
            os.replace(output_path(temp,n),targets[n])
            if progress:late.detail("verify",len(outputs)+j,total)
        # Persist renamed assets before publishing the last commit marker.
        for directory in sorted({(game/n).parent for n in outputs}|{game},key=lambda p:len(p.parts),reverse=True):
            sync_directory(directory)
        # Written last: interrupted replacement is detected by file digests.
        write_if_changed(game/STAMP,encoded({"format":1,"key":key,"outputs":states}))
        sync_directory(game)
        if progress:late.detail("verify",total,total)

def source_status(game,local_override=None):
    tools=game/"tools"
    rows=base.read_sources(tools/"basepack-source-us.json")
    recipe=extra.load(tools/extra.NAME,rows)
    local=extra.local_rows(rows,recipe) if local_override is None else local_override
    missing=[];invalid=[]
    for name,sha,size in local:
        path=game/"source-resources"/name
        if not path.exists() and not path.is_symlink():
            missing.append(name)
            continue
        try:base.source_blob(path,sha,size)
        except (OSError,ValueError):invalid.append(name)
    result=dict(total=len(rows),reconstructed=len(rows)-len(local),
                local_required=len(local),verified=len(local)-len(missing)-len(invalid),
                missing=missing,invalid=invalid)
    if recipe and recipe["format"] in (3,4,5):
        result["generated"]=len(extra.generated_paths(recipe))
        result["reconstructed"]-=result["generated"]
        if recipe["format"] in (4,5):
            result["excluded_unlinked"]=len(extra.excluded_paths(recipe))
            result["reconstructed"]-=result["excluded_unlinked"]
        if recipe["format"]==5:
            # This preflight cannot infer which of the fallback paths
            # matched the ROM merely from the list of remaining files.
            result["port_art_covered"]=len(extra.fallback_paths(recipe))
            result["reconstructed"]-=result["port_art_covered"]
    return result

def rom_source_requirements(game,rom_path):
    """Exact complementary-image requirements from a local checked ROM."""
    tools=game/"tools"
    rows=base.read_sources(tools/"basepack-source-us.json")
    recipe=extra.load(tools/extra.NAME,rows)
    return extra.resolve_images(recipe,rows,v.checked_rom(rom_path))[1]


def check_sources(game,local_override=None):
    status=source_status(game,local_override)
    print("BANANA-ROM: imagens extras: %d da ROM, %d de diagnostico geradas, %d/%d locais verificadas"%
          (status["reconstructed"],status.get("generated",0),status["verified"],status["local_required"]))
    if status.get("excluded_unlinked"):
        print("BANANA-ROM: %d imagens opcionais nao vinculadas foram dispensadas"%status["excluded_unlinked"])
    if status.get("port_art_covered"):
        print("BANANA-ROM: %d imagens extras do port: correspondencia exata ou arte independente; detalhes no log"%status["port_art_covered"])
    for name in status["missing"]:print("FALTANDO:",name)
    for name in status["invalid"]:print("INVALIDO:",name)
    need(not status["missing"] and not status["invalid"],
         ("Recursos locais incompletos: %d faltando, %d invalidos. "
          "Use import-sources com o donor autorizado fixado em %s; "
          "corrija arquivos invalidos sem sobrescrever seus dados.")
         %(len(status["missing"]),len(status["invalid"]),v.DONOR))
    return status

def prepare(game,rom_path):
    with preparation_lock(game):
        recover_staging(game)
        return prepare_locked(game,rom_path)

def prepare_locked(game,rom_path):
    start=time.monotonic()
    asset_recipes={}
    value=read_profile(game,asset_recipes)
    rom=v.checked_rom(rom_path)
    key=asset_key(value,asset_recipes,hashlib.sha256(rom).digest())
    outputs=names(value)
    if valid_cache(game,key,outputs):
        print("BANANA-ROM: cache completo e verificado; reutilizando arquivos (%.3f s)"%(time.monotonic()-start),flush=True)
        return False
    print("BANANA-PROGRESS: 1",flush=True)
    tools=game/"tools"
    need(Path(__file__).resolve().parent==tools.resolve(),
         "run the candidate's own tools/prepare_install.py to prepare its exact recipes")
    index=game/late.INDEX_NAME
    with late.session(rom,index,capture=True,progress=True,checkpoint=True) as lookup:
        source_result=None;source_recipes=None
        if value["external_data"]:
            rows=base.read_sources(tools/"basepack-source-us.json")
            source_recipes=extra.load(tools/extra.NAME,rows)
            count=len(extra.active_rows(rows,source_recipes))
            late.begin_phase(1,count);late.detail("objects",0,count)
            source_result=extra.resolve_images(source_recipes,rows,rom)
            check_sources(game,source_result[1]);late.detail("objects",count,count)
        def generate(temp):
            generate_geometry(rom,temp,tools)
            if value["external_data"]:
                late.begin_phase(8)
                topology=json.loads((tools/"special-us.json").read_text())
                if value.get("runtime_skybox"):
                    topology=sky.topology(rom)
                    (temp/sky.RUNTIME_MAP).write_bytes(sky.runtime_map(topology))
                base.build(rom,topology,temp/"res/base.zip",game/"source-resources",source_recipes,source_result=source_result)
        publish(game,key,outputs,generate,progress=True)
        try:
            if lookup.refresh_index(index):
                print("BANANA-ROM: refreshed authenticated offset index",flush=True)
        except (OSError,ValueError) as exc:
            print("BANANA-ROM: optional offset index not saved:",str(exc)[:180],flush=True)
        print("BANANA-ROM: offset lookup",json.dumps(lookup.stats(),sort_keys=True),flush=True)
    print("BANANA-ROM: reconstruidos",len(outputs),"arquivos locais em %.3f s"%(time.monotonic()-start),flush=True)
    return True

def import_sources(game,donor):
    # Never fetch or redistribute these resources. Read an authorized local
    # donor checkout and authenticate the entire pinned PNG inventory.
    rows=base.read_sources(game/"tools"/"basepack-source-us.json")
    rows=extra.local_rows(rows,extra.load(game/"tools"/extra.NAME,rows))
    if not rows:
        print("PASS: all additional images are reconstructed from the local ROM")
        return
    dest=game/"source-resources"
    need(not dest.exists() or (dest.is_dir() and not dest.is_symlink()),"unsafe source-resource directory")
    if dest.exists():
        # Do not overwrite any local user files.
        for name,sha,n in rows:base.source_blob(dest/name,sha,n)
        print("PASS: local source resources already verified",len(rows))
        return
    with tempfile.TemporaryDirectory(dir=game,prefix=".source-import-") as td:
        stage=Path(td)/"source-resources";stage.mkdir()
        for name,sha,n in rows:
            value=base.source_blob(donor/name,sha,n)
            target=stage/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(value)
        os.replace(stage,dest)
    print("PASS: verified authorized local source resources",len(rows))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    x=sub.add_parser("profile");x.add_argument("--game",type=Path,required=True);x.add_argument("--external-data",action="store_true")
    x=sub.add_parser("prepare");x.add_argument("--game",type=Path,required=True);x.add_argument("--rom",type=Path,required=True)
    x=sub.add_parser("import-sources");x.add_argument("--game",type=Path,required=True);x.add_argument("--donor",type=Path,required=True)
    x=sub.add_parser("check-sources");x.add_argument("--game",type=Path,required=True);x.add_argument("--rom",type=Path)
    a=p.parse_args()
    try:
        game=a.game.resolve()
        if a.mode=="profile":profile(game,a.external_data);print("PASS: private candidate install profile")
        elif a.mode=="prepare":prepare(game,a.rom.resolve())
        elif a.mode=="check-sources":
            check_sources(game,rom_source_requirements(game,a.rom.resolve()) if a.rom else None)
        else:import_sources(game,a.donor.resolve())
    except (OSError,ValueError,TypeError,KeyError,subprocess.CalledProcessError) as exc:
        if a.mode=="prepare":
            import errno
            message=str(exc).lower()
            code=("storage" if isinstance(exc,OSError) and exc.errno in (errno.ENOSPC,errno.EROFS,errno.EDQUOT,errno.EACCES,errno.EPERM) else
                  "rom" if "expected exact us" in message or "rom incorrect" in message or
                      (isinstance(exc,FileNotFoundError) and Path(exc.filename or "").name=="baserom.us.z64") else "prepare")
            print("BANANA-ERROR:",code,flush=True)
        p.exit(1,"Falha na preparacao local: "+str(exc)+"\n")
if __name__=="__main__":main()
