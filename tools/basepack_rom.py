#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Atomically reconstruct the native external resource pack.

All retail members come from a locally validated ROM. The additional tracked
donor PNGs have a separate exact source inventory; they are NOT implicitly
approved for redistribution. Without those files this tool emits only a
clearly named diagnostic retail archive, never res/base.zip.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

import texture_rom as tex
import special_texture_rom as sky
import sequence_rom as seq
import sound_bank_rom as snd
import source_png_rom as extra
from vertex_rom import checked_rom,DONOR
from deferred_lookup import detail

DEFAULT=Path(__file__).with_name("basepack-source-us.json")
AUDIO={"sound/sound_data.ctl","sound/sound_data.tbl","sound/sequences.bin","sound/bank_sets"}
PNG=re.compile(r"(actors|levels|textures)/[A-Za-z0-9_./+#-]+\.png\Z")
MAX_MEMBER=16*1024*1024
MAX_TOTAL=96*1024*1024

def require(ok,msg):
    if not ok:raise ValueError(msg)

def validate_sources(data):
    require(isinstance(data,dict) and set(data)=={"format","donor","rows"} and data["format"]==1 and data["donor"]==DONOR,"invalid source resource contract")
    rows=data["rows"]
    require(isinstance(rows,list) and 0<len(rows)<=512,"invalid source resource census")
    previous=""
    for row in rows:
        require(isinstance(row,list) and len(row)==3,"invalid source row")
        name,blob,n=row
        require(isinstance(name,str) and PNG.fullmatch(name) and ".." not in Path(name).parts and name==Path(name).as_posix() and name>previous,"invalid source PNG path/order")
        require(isinstance(blob,str) and re.fullmatch("[0-9a-f]{40}",blob) and type(n) is int and 0<n<=MAX_MEMBER,"invalid source blob identity")
        previous=name
    return rows

def read_sources(path=DEFAULT):
    return validate_sources(json.loads(path.read_text()))

def source_blob(path,sha,size):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size==size,"missing or incorrect pinned source file: "+str(path))
    value=path.read_bytes()
    got=hashlib.sha1(b"blob "+str(len(value)).encode()+b"\0"+value).hexdigest()
    require(got==sha and value.startswith(b"\x89PNG\r\n\x1a\n"),"source resource digest or format mismatch: "+str(path))
    return value

def verify_public(donor,rows):
    require(subprocess.check_output(["git","-C",str(donor),"rev-parse","HEAD"],text=True).strip()==DONOR,"wrong donor revision")
    actual=[]
    raw=subprocess.check_output(["git","-C",str(donor),"ls-tree","-r","-l","-z","HEAD"])
    for entry in raw.split(b"\0"):
        if not entry:continue
        meta,name=entry.split(b"\t",1)
        mode,kind,blob,size=meta.decode().split()
        path=name.decode()
        if kind=="blob" and PNG.fullmatch(path):
            actual.append([path,blob,int(size)])
    require(sorted(actual)==rows,"pinned source PNG inventory differs")
    for path,sha,n in rows:source_blob(donor/path,sha,n)

def expected_members(textures,topology,source_rows=()):
    skies=sky.validate(topology)
    require(topology["format"]==1,"basepack requires locally resolved skybox topology")
    names=["gfx/"+r[0] for r in tex.validate(textures)]
    names.extend("gfx/"+sky.combined_path(name) for name in sorted(skies))
    names.append("gfx/"+sky.combined_path("cake"))
    for name,idx in sorted(skies.items()):
        names.extend("gfx/textures/skybox_tiles/%s.%d.rgba16.png"%(name,i) for i in range(max(idx)+1))
    names.extend("gfx/textures/skybox_tiles/cake.%d.rgba16.png"%i for i in range(48))
    names.extend(sorted(AUDIO))
    names.extend("gfx/"+r[0] for r in source_rows)
    require(len(names)==len(set(names)),"duplicate resource inventory")
    return set(names)

class CheckedArchive:
    def __init__(self,zipf,names):
        self.zipf=zipf
        self.names=set(names)
        self.seen=set()
        self.size=0
    def writestr(self,name,data,compress_type=zipfile.ZIP_STORED):
        require(name in self.names and name not in self.seen,"unexpected/duplicate resource member: "+str(name))
        require(isinstance(data,bytes) and 0<len(data)<=MAX_MEMBER and self.size+len(data)<=MAX_TOTAL,"resource extent rejected: "+name)
        require(compress_type==zipfile.ZIP_STORED,"unexpected ZIP compression")
        info=zipfile.ZipInfo(name,(1980,1,1,0,0,0))
        info.create_system=3
        info.external_attr=0o100600<<16
        self.zipf.writestr(info,data,compress_type=zipfile.ZIP_STORED)
        self.seen.add(name)
        self.size+=len(data)
        if len(self.seen)%16==0 or len(self.seen)==len(self.names):detail("objects",len(self.seen),len(self.names))
    def finish(self):
        require(self.names==self.seen,"missing required resource members: %d"%len(self.names-self.seen))

def check_archive(path,names):
    with zipfile.ZipFile(path) as z:
        info=z.infolist()
        require(len(info)==len(names) and {i.filename for i in info}==names,"ZIP member inventory differs")
        require(all(i.compress_type==zipfile.ZIP_STORED and 0<i.file_size<=MAX_MEMBER for i in info) and sum(i.file_size for i in info)<=MAX_TOTAL,"ZIP extent/compression rejected")
        detail("verify",0,len(info))
        # Reading each member to EOF performs ZipFile's CRC verification.
        # Bounded chunks avoid allocating another entire audio member.
        try:
            for j,member in enumerate(info,1):
                with z.open(member) as f:
                    while f.read(1024*1024):pass
                if j%16==0 or j==len(info):detail("verify",j,len(info))
        except zipfile.BadZipFile as exc:
            raise ValueError("ZIP member CRC verification failed") from exc
    return len(names)

def atomic_archive(path,names,emit):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix=".basepack-",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name)
        with zipfile.ZipFile(tmp,"w",allowZip64=False) as z:
            checked=CheckedArchive(z,names)
            detail("objects",0,len(names))
            emit(checked)
            checked.finish()
        check_archive(tmp,names)
        with tmp.open("rb") as f:os.fsync(f.fileno())
        os.replace(tmp,path)
        return len(names)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def build(rom,topology,out,source_root=None,source_recipes=None,source_result=None):
    textures=tex.read_contract()
    rows=read_sources() if source_root is not None else []
    if source_root is None:
        require(out.name=="retail-only.zip","retail-only diagnostic must be named retail-only.zip")
    if source_recipes is not None:extra.validate(source_recipes,rows)
    active=extra.active_rows(rows,source_recipes)
    expected=expected_members(textures,topology,active)
    images,local=(extra.resolve_images(source_recipes,rows,rom) if source_result is None else source_result)
    require(set(images).isdisjoint(r[0] for r in local) and set(images)|{r[0] for r in local}=={r[0] for r in active},"incomplete source image reconstruction inventory")
    def emit(z):
        tex.write_texture_members(z,textures,rom)
        sky.write_special_members(z,topology,rom)
        seq.write_sequence_members(z,seq.read_contract(),rom)
        snd.write_bank_members(z,rom)
        for name,png in sorted(images.items()):z.writestr("gfx/"+name,png)
        for name,sha,size in local:
            z.writestr("gfx/"+name,source_blob(source_root/name,sha,size))
    return atomic_archive(out,expected,emit)

def compare(out,reference,topology,source_recipes=None):
    # Development only: PNG encoders differ, compare decoded RGBA; sound
    # and exact pinned source files must match byte-for-byte.
    import io
    from PIL import Image
    rows=read_sources()
    if source_recipes is not None:extra.validate(source_recipes,rows)
    names=expected_members(tex.read_contract(),topology,extra.active_rows(rows,source_recipes))
    reference_names=expected_members(tex.read_contract(),topology,rows)
    generated={"gfx/"+p for p in extra.generated_paths(source_recipes)}
    fallback={"gfx/"+p for p in extra.fallback_paths(source_recipes)}
    local=extra.local_rows(rows,source_recipes)
    if source_recipes and source_recipes["format"] in (3,4,5):
        # Prospective ROM matches may be re-encoded; unresolved local PNGs
        # are still checked byte-for-byte and generated glyphs separately.
        local=[r for r in local if r[0] in source_recipes["unresolved"]]
    exact=AUDIO|{"gfx/"+r[0] for r in local}
    check_archive(out,names)
    check_archive(reference,reference_names)
    pixels=0
    with zipfile.ZipFile(out) as a,zipfile.ZipFile(reference) as b:
        for name in sorted(names):
            left,right=a.read(name),b.read(name)
            if name in generated:
                with Image.open(io.BytesIO(left)) as x:
                    require(x.size==(8,8) and x.convert("RGBA").tobytes()==extra.crash_rgba(name[4:]),
                            "generated debug glyph parity failed: "+name)
            elif name in fallback:
                with Image.open(io.BytesIO(left)) as x,Image.open(io.BytesIO(right)) as y:
                    w,h,rgba=extra.port_art(name[4:])
                    actual=x.convert("RGBA").tobytes()
                    require(x.size==(w,h) and
                            (actual==rgba or (x.size==y.size and actual==y.convert("RGBA").tobytes())),
                            "port-only art is neither exact donor match nor approved generator: "+name)
            elif name in exact:
                require(left==right,"resource byte parity failed: "+name)
            else:
                with Image.open(io.BytesIO(left)) as x,Image.open(io.BytesIO(right)) as y:
                    require(x.size==y.size and x.convert("RGBA").tobytes()==y.convert("RGBA").tobytes(),"resource pixel parity failed: "+name)
                pixels+=1
    print("PASS: exact ZIP member census",len(names),"RGBA members",pixels,"byte-exact members",len(exact),"generated debug glyphs",len(generated),"port-only art fallback paths",len(fallback))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    v=sub.add_parser("verify-public");v.add_argument("--donor",type=Path,required=True)
    b=sub.add_parser("build");b.add_argument("--rom",type=Path,required=True);b.add_argument("--topology",type=Path,required=True);b.add_argument("--out",type=Path,required=True)
    mode=b.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source-root",type=Path);mode.add_argument("--retail-only",action="store_true")
    c=sub.add_parser("compare-private");c.add_argument("--out",type=Path,required=True);c.add_argument("--reference",type=Path,required=True);c.add_argument("--topology",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode=="verify-public":
            rows=read_sources();verify_public(a.donor,rows)
            print("PASS: pinned tracked PNG inventory",len(rows),"(no redistribution approval)")
        else:
            topology=json.loads(a.topology.read_text())
            if a.mode=="build":
                n=build(checked_rom(a.rom),topology,a.out,a.source_root)
                print("PASS: locally reconstructed",n,"resource members")
            else:compare(a.out,a.reference,topology)
    except (ValueError,OSError,KeyError,TypeError,zipfile.BadZipFile,RuntimeError) as e:
        p.exit(1,"Base resource pack rejected: "+str(e)+"\n")
if __name__=="__main__":main()
