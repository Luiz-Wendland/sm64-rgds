#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a deterministic private installation candidate, NOT a public release.

Only an explicitly supplied source-only ELF, validated structural contracts,
the launcher and the exact runtime tool whitelist may enter the archive.
No ROM, generated resources, loose PNGs, saves, or arbitrary directories.
The exact versioned original BMMP artwork and its attribution are included.
The candidate still requires its own authorized local inputs and audit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import zipfile

import prepare_install as install
import deferred_lookup as late
import source_png_rom as extra
import basepack_rom as base
import stage_geometry as geometry
import special_texture_rom as sky
import vertex_rom as v
from collision_recipe import load as collision_rows
from link_collision import verify as verify_collision

ROOT=Path(__file__).resolve().parents[1]
GAME="sm64ex-alo-exp"
LAUNCHER="Super Mario 64 Two Screens.sh"
ARTWORK="minimap.pack"
ARTWORK_NOTICE="MINIMAP-ARTWORK.md"
ARTWORK_SHA256="1878f3fdbf7e165e1c2f3a67ea601ce2aac24b8e72c09f6b0d4192ba559ca2bd"
ARTWORK_SIZE=12770674
MANIFEST=GAME+"/BUILD-MANIFEST.json"
DOC="""SM64 RG DS Plus - PRIVATE CANDIDATE, DO NOT DISTRIBUTE

1. Close the game. Extract the ZIP into the Ports folder, preserving the layout.
   When updating, replace the package files without deleting the
   sm64ex-alo-exp folder, baserom.us.z64, conf/, res/, caches, or
   rom-offsets-us.json. BUILD-MANIFEST.json records the files from this build.
   You do not need to delete the cache: the installer checks whether it can be
   reused.
2. Place your validated US 1.0 ROM at sm64ex-alo-exp/baserom.us.z64.
3. Open the launcher in BananaOS. The current format 5 candidate does not
   require importing PNGs from the donor. For other profiles, follow the local
   asset instructions only if the log reports missing files.
   The optional rom-offsets-us.json table can speed up first launch, but is not
   required and contains no asset data. It is updated locally after a validated
   rebuild.
   Game assets are rebuilt locally. The preparation screen, when included,
   tracks the real steps and closes before the game starts. A valid cache skips
   that screen.
   No compiler or download is invoked on the device.
   The original minimap.pack is already included alongside game.elf.\n   The game uses the original maps and banners directly, without altering the\n   ROM HUD. If a map is missing, it falls back to generated terrain; without a\n   banner, no generic text is shown. Credits: MINIMAP-ARTWORK.md.
   Your saves are stored in conf/ inside the candidate folder.

This ZIP does not include a ROM, base.zip, caches, saves, or loose PNGs.
It includes only the original versioned minimap.pack as complementary artwork.
ROM-independent compilation does not prove the entire ELF is free of original
data. This package is not cleared for redistribution.
"""

def need(ok,msg):
    if not ok:raise ValueError(msg)

def file_bytes(path):
    need(path.is_file() and not path.is_symlink(),"missing or unsafe input: "+str(path))
    return path.read_bytes()

def verify_artwork(data):
    need(len(data)==ARTWORK_SIZE and data[:4]==b"BMMP" and
         hashlib.sha256(data).hexdigest()==ARTWORK_SHA256,
         "original minimap.pack differs from pinned artwork")

def artwork_members():
    data=file_bytes(ROOT/ARTWORK)
    verify_artwork(data)
    notice=file_bytes(ROOT/"docs"/ARTWORK_NOTICE)
    need(ARTWORK_SHA256.encode() in notice,"missing exact artwork provenance")
    return {GAME+"/"+ARTWORK:(data,False),GAME+"/"+ARTWORK_NOTICE:(notice,False)}

def write_archive(output,files):
    """files maps exact archive names to (bytes, executable)."""
    need(output.suffix==".zip" and "private" in output.name.lower(),"use an explicitly private ZIP filename")
    need(not output.exists() and not output.is_symlink(),"refusing to replace an existing package")
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent,prefix=".private-candidate-",delete=False) as f:tmp=Path(f.name)
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9,allowZip64=False) as z:
            for name,(value,executable) in sorted(files.items()):
                parts=name.split("/")
                need(all(p not in ("",".","..") for p in parts) and "\\" not in name and not name.startswith("/"),"unsafe ZIP entry")
                need(isinstance(value,bytes) and value,"empty package member: "+name)
                info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
                info.create_system=3
                info.external_attr=(0o100755 if executable else 0o100644)<<16
                z.writestr(info,value,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        verify_archive(tmp,files)
        with tmp.open("rb") as f:os.fsync(f.fileno())
        os.replace(tmp,output)
        return hashlib.sha256(output.read_bytes()).hexdigest()
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def verify_archive(path,files):
    with zipfile.ZipFile(path) as z:
        entries=z.infolist()
        need(len(entries)==len(files) and {i.filename for i in entries}==set(files),"unexpected package member inventory")
        for i in entries:
            expected,executable=files[i.filename]
            mode=i.external_attr>>16
            need(mode==(stat.S_IFREG|(0o755 if executable else 0o644)),"package mode mismatch")
            need(i.file_size==len(expected) and z.read(i)==expected,"package member mismatch: "+i.filename)
        need(z.testzip() is None,"package CRC mismatch")

def manifest_payload(files,source_commit):
    need(isinstance(source_commit,str) and len(source_commit)==40 and
         all(c in "0123456789abcdef" for c in source_commit),"invalid source commit")
    return install.encoded(dict(format=1,mode="private-candidate-not-cleared",
        source_commit=source_commit,donor_commit=v.DONOR,
        members={name:dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),
                           mode="0755" if executable else "0644")
                 for name,(data,executable) in sorted(files.items()) if name!=MANIFEST}))

def manifest_verify(files,required=False):
    if MANIFEST not in files:
        need(not required,"missing build manifest")
        return None
    value=json.loads(files[MANIFEST][0])
    need(isinstance(value,dict),"invalid build manifest")
    need(files[MANIFEST][0]==manifest_payload(files,value.get("source_commit")),
         "build manifest does not match exact archive members")
    return value

def read_candidate(candidate):
    """Bounded archive whitelist and content verification, without extraction."""

    need(candidate.suffix==".zip" and "private" in candidate.name.lower() and
         candidate.is_file() and not candidate.is_symlink(),"expected a private candidate ZIP")
    root=GAME+"/"
    prefix=root+"tools/"
    fixed={LAUNCHER,root+"game.elf",root+"LICENSE-port.txt",
           root+"MENU-NOTICES.txt",root+"LEIA-ME-CANDIDATO-PRIVADO.txt"}
    art_members={root+ARTWORK,root+ARTWORK_NOTICE}
    optional={root+"prepare-loading",root+late.INDEX_NAME,MANIFEST}|art_members
    executables={LAUNCHER,root+"game.elf",root+"prepare-loading"}
    allowed=install.REQUIRED|{g+"-us.json" for g in install.GROUPS}|{
        "direct-us.json","direct_rom.py","goddard_rom.py","special-us.json",extra.NAME,"anchor-scan.so"}
    with zipfile.ZipFile(candidate) as z:
        entries=z.infolist();names={i.filename for i in entries}
        need(len(entries)==len(names)<=256 and
             sum(i.file_size for i in entries)<=128*1024*1024,"invalid candidate inventory/size")
        profile_name=prefix+install.PROFILE
        need(profile_name in names and z.getinfo(profile_name).file_size<=256*1024,
             "missing or oversized install profile")
        profile=json.loads(z.read(profile_name))
        need(isinstance(profile,dict) and profile.get("format")==1 and
             profile.get("mode")=="private-candidate-not-cleared" and
             isinstance(profile.get("recipes"),dict),"invalid private candidate profile")
        recipes=profile["recipes"]
        need(install.REQUIRED<=set(recipes)<=allowed,"unexpected recipe inventory")
        required=fixed|{profile_name}|{prefix+n for n in recipes}
        need(required<=names<=required|optional,"unexpected candidate ZIP members")
        need(not (names&art_members) or art_members<=names,"incomplete original artwork/credits")
        files={}
        for info in entries:
            name=info.filename;mode=info.external_attr>>16;executable=name in executables
            need(mode==(stat.S_IFREG|(0o755 if executable else 0o644))
                 and 0<info.file_size<=64*1024*1024,"unsafe candidate member: "+name)
            files[name]=(z.read(info),executable)
    if root+ARTWORK in files:
        verify_artwork(files[root+ARTWORK][0])
        need(ARTWORK_SHA256.encode() in files[root+ARTWORK_NOTICE][0],"missing exact artwork provenance")
    need(hashlib.sha256(files[root+"game.elf"][0]).hexdigest()==profile.get("elf"),
         "candidate ELF digest mismatch")
    for name,digest in recipes.items():
        need(hashlib.sha256(files[prefix+name][0]).hexdigest()==digest,"candidate recipe digest mismatch: "+name)
    manifest_verify(files)
    return files,profile

def verify_candidate(candidate):
    """Check a complete current package and the actual native install profile.
    No game code, ROM, or packaged Python is executed."""
    files,profile=read_candidate(candidate)
    value=manifest_verify(files,required=True)
    root=GAME+"/";prefix=root+"tools/"
    need(profile.get("external_data") is True and
         set(profile.get("groups",()))==set(install.GROUPS)|{"direct"} and
         profile.get("runtime_skybox") is True,"incomplete current installation profile")
    required={root+"prepare-loading",prefix+"anchor-scan.so",root+ARTWORK,root+ARTWORK_NOTICE}
    need(required<=set(files),"incomplete current installation package")
    with tempfile.TemporaryDirectory(prefix="sm64-verify-package-") as temp:
        directory=Path(temp)
        # All paths, exact modes, and sizes already passed read_candidate.
        for name,(data,_) in files.items():
            path=directory/name;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        game=directory/GAME
        need(install.read_profile(game)==profile,"candidate profile mismatch")
        recipe=extra.load(game/"tools"/extra.NAME,base.read_sources(game/"tools/basepack-source-us.json"))
        need(recipe is not None and recipe["format"]==5 and
             not extra.local_rows(base.read_sources(game/"tools/basepack-source-us.json"),recipe),
             "unexpected external resource requirement")
        # Use the same native architecture/version audit as the build.
        import audit_target_abi
        abi=audit_target_abi.audit([game/"game.elf",game/"prepare-loading",game/"tools/anchor-scan.so"])
    print("PASS: verified current private candidate",len(files),"members",value["source_commit"])
    return dict(manifest=value,abi=abi,archive_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest())

def attach_index(candidate,index,output):
    """Add matching location metadata to an existing private candidate.
    No executable is run, rebuilt or changed, and no ROM is read."""
    files,profile=read_candidate(candidate)
    root=GAME+"/";prefix=root+"tools/";recipes=profile["recipes"]
    rom_sha=json.loads(files[prefix+"hud-us.json"][0])["rom_sha256"]
    need(isinstance(rom_sha,str) and late.HEX.fullmatch(rom_sha),"invalid candidate ROM identity")
    locators=late.read_index(index,rom_sha)
    # Only exact recipe identities enter this ZIP. Stale and audit-only
    # rows are ignored, even if the ROM hash happens to match.
    wanted=set()
    for name in {g+"-us.json" for g in install.GROUPS}|{"direct-us.json",extra.NAME}:
        if name not in recipes:continue
        rows=json.loads(files[prefix+name][0])["rows"]
        need(isinstance(rows,list),"invalid candidate contract rows")
        for row in rows:
            if row["block"]==late.DEFERRED:wanted.add(late.row_key(row))
    filtered={k:v for k,v in locators.items() if k in wanted}
    need(filtered,"offset index contains no matching recipe identities")
    payload=install.encoded(dict(format=1,rom_sha256=rom_sha,rows=filtered))
    need(len(payload)<=late.MAX_INDEX_BYTES,"filtered offset index too large")
    late.validate_index(json.loads(payload),rom_sha)
    manifest=manifest_verify(files)
    files[root+late.INDEX_NAME]=(payload,False)
    if manifest is not None:
        files[MANIFEST]=(manifest_payload(files,manifest["source_commit"]),False)
    sha=write_archive(output,files)
    print("PASS: location hints attached",len(filtered),"/",len(wanted),
          "recipe identities; still verified against the local ROM at runtime",flush=True)
    print("PRIVATE candidate ZIP SHA-256:",sha,flush=True)
    return sha

def build(elf,metadata,output,loading=None,scanner=None):
    contracts=geometry.load_contracts(metadata)
    need(set(contracts)==set(install.GROUPS),"all geometry recipe groups are required")
    need(len({d["reference_sha256"] for d in contracts.values()})==1,"inconsistent reference provenance")
    for name,mod,_ in geometry.groups(contracts):
        mod.verify(elf,contracts[name])
    verify_collision(elf,collision_rows(ROOT/"tools/collision-us.inc"),"readelf")
    sky.validate(v.load(metadata/"special-us.json"))
    direct=(metadata/"direct-us.json").is_file()
    if direct:
        import direct_rom
        direct_rom.verify(elf,v.load(metadata/"direct-us.json"))
    with tempfile.TemporaryDirectory(prefix="sm64-private-package-") as td:
        game=Path(td)/GAME
        tools=game/"tools";tools.mkdir(parents=True)
        (game/"game.elf").write_bytes(file_bytes(elf))
        for name in sorted(install.REQUIRED|({"direct_rom.py","goddard_rom.py"} if direct else set())):
            (tools/name).write_bytes(file_bytes(ROOT/"tools"/name))
        for name in sorted(set(contracts)|{"special"}|({"direct"} if direct else set())):
            dest=name+"-us.json"
            (tools/dest).write_bytes(file_bytes(metadata/dest))
        recipe=extra.load(metadata/extra.NAME,base.read_sources())
        if recipe is not None:(tools/extra.NAME).write_bytes(file_bytes(metadata/extra.NAME))
        if scanner is not None:
            binary=v.Elf(scanner)
            need(binary.bits==64 and binary.e=="<" and binary.data[18:20]==b"\xb7\0" and binary.data[16:18]==b"\x03\0","native scanner is not an AArch64 shared object")
            (tools/"anchor-scan.so").write_bytes(file_bytes(scanner))
        install.profile(game,True)
        value=install.read_profile(game)
        need(set(value["groups"])==set(contracts)|({"direct"} if direct else set()),"profile omitted a required geometry group")
        files={LAUNCHER:(file_bytes(ROOT/LAUNCHER),True),
               GAME+"/game.elf":(file_bytes(game/"game.elf"),True),
               GAME+"/LICENSE-port.txt":(file_bytes(ROOT/"LICENSE"),False),
               GAME+"/MENU-NOTICES.txt":(file_bytes(ROOT/"docs/MENU-NOTICES.md"),False),
               GAME+"/LEIA-ME-CANDIDATO-PRIVADO.txt":(DOC.encode("utf-8"),False)}
        # Versioned original artwork is always shipped next to game.elf.
        # It is not part of the ROM recipe or cache key.
        files.update(artwork_members())
        if loading is not None:
            binary=v.Elf(loading)
            need(binary.bits==64 and binary.e=="<" and binary.data[18:20]==b"\xb7\0","loading helper is not AArch64")
            files[GAME+"/prepare-loading"]=(file_bytes(loading),True)
        # Optional preverified locator metadata, not part of the game/cache
        # identity. Every read still passes canonical ROM/recipe checks.
        index=metadata/late.INDEX_NAME
        if index.exists() or index.is_symlink():
            late.read_index(index,v.load(ROOT/"tools/hud-us.json")["rom_sha256"])
            files[GAME+"/"+late.INDEX_NAME]=(file_bytes(index),False)
        for name in sorted(set(value["recipes"])|{install.PROFILE}):
            files[GAME+"/tools/"+name]=(file_bytes(tools/name),False)
        commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        files[MANIFEST]=(manifest_payload(files,commit),False)
        sha=write_archive(output,files)
    print("PASS: private installation candidate archive",len(files),"members",sha)
    print("NOT public release clearance; ELF provenance and third-party artwork permissions remain under review")
    return sha

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--elf",type=Path)
    p.add_argument("--contracts",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--verify",type=Path,help="verify a complete current private ZIP without ROM or game execution")
    p.add_argument("--loading",type=Path)
    p.add_argument("--scanner",type=Path)
    p.add_argument("--candidate",type=Path,help="existing private ZIP; add location metadata without rebuilding")
    p.add_argument("--offset-index",type=Path)
    a=p.parse_args()
    try:
        if a.verify is not None:
            need(not any((a.elf,a.contracts,a.loading,a.scanner,a.candidate,a.offset_index,a.out)),
                 "--verify excludes all build and repackaging inputs")
            report=verify_candidate(a.verify)
            print(json.dumps(report,sort_keys=True,separators=(",",":")))
            return
        need(a.out is not None,"--out is required for build or index attachment")
        if a.candidate is not None:
            need(a.offset_index is not None and not any((a.elf,a.contracts,a.loading,a.scanner)),
                 "--candidate requires --offset-index and excludes build inputs")
            attach_index(a.candidate,a.offset_index,a.out)
        else:
            need(a.elf is not None and a.contracts is not None and a.offset_index is None,
                 "build requires --elf and --contracts; --offset-index requires --candidate")
            build(a.elf,a.contracts,a.out,a.loading,a.scanner)
    except (OSError,ValueError,TypeError,KeyError,subprocess.CalledProcessError,zipfile.BadZipFile) as exc:
        p.exit(1,"Private package rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
