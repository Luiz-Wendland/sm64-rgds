#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only ARM64 ELF dependency/version audit; never execute an ELF.

Without a rootfs, emit requirements only. With a rootfs, check the
AArch64 interpreter, uniquely resolved DSOs, their transitive DT_NEEDED
closure and per-provider version definitions. This is a static audit,
not a prediction of SDL/DRM operation or dynamic dlopen success.
"""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

def require(ok,message):
    if not ok:raise ValueError(message)

def readelf(path,*flags):
    result=subprocess.run(["readelf",*flags,str(path)],text=True,
                          capture_output=True,env={**os.environ,"LC_ALL":"C"})
    require(result.returncode==0,"readelf failed: "+str(path))
    return result.stdout

def identity(path):
    with path.open("rb") as f:header=f.read(64)
    return (len(header)>=64 and header[:6]==b"\x7fELF\x02\x01"
            and header[18:20]==b"\xb7\x00")

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda:f.read(1024*1024),b""):h.update(data)
    return h.hexdigest()

def parse_versions(text):
    required=collections.defaultdict(set);defined=set()
    state=None;provider=None
    for line in text.splitlines():
        if line.startswith("Version needs section"):
            state="needs";provider=None
        elif line.startswith("Version definition section"):state="defs"
        elif line.startswith("Version symbols section"):state=None
        if state=="needs":
            m=re.search(r"\bFile:\s+(\S+)",line)
            if m:provider=m[1]
            m=re.search(r"\bName:\s+(\S+)",line)
            if m:
                require(provider is not None,"version need lacks provider")
                required[provider].add(m[1])
        elif state=="defs":
            m=re.search(r"\bName:\s+(\S+)",line)
            if m:defined.add(m[1])
    return {k:sorted(v) for k,v in sorted(required.items())},sorted(defined)

def inspect(path,include_hash=False):
    require(identity(path),"not a little-endian AArch64 ELF: "+str(path))
    dynamic=readelf(path,"-dW")
    needed=re.findall(r"\(NEEDED\).*?\[([^\]]+)\]",dynamic)
    soname=re.findall(r"\(SONAME\).*?\[([^\]]+)\]",dynamic)
    paths=re.findall(r"\((?:RPATH|RUNPATH)\).*?\[([^\]]*)\]",dynamic)
    interp=re.findall(r"Requesting program interpreter:\s*([^\]]+)",readelf(path,"-lW"))
    require(len(interp)<=1 and len(soname)<=1,"ambiguous ELF dynamic metadata")
    required,provided=parse_versions(readelf(path,"-VW"))
    require(set(required)<=set(needed),"version references a non-NEEDED library")
    require(all(n and "/" not in n for n in needed),"nonportable absolute/relative DT_NEEDED")
    result=dict(interpreter=interp[0] if interp else None,needed=sorted(set(needed)),
                soname=soname[0] if soname else None,runpaths=paths,
                requires=required,provides=provided)
    if include_hash:result["sha256"]=digest(path)
    return result

def resolve_inside(root,path):
    """Resolve absolute links relative to firmware root, never host /."""
    todo=collections.deque(path.relative_to(root).parts)
    parts=[];links=0
    while todo:
        item=todo.popleft()
        if item in ("","."):continue
        if item=="..":
            require(parts,"symlink escapes firmware root")
            parts.pop();continue
        candidate=root.joinpath(*parts,item)
        if candidate.is_symlink():
            links+=1;require(links<=40,"firmware symlink loop")
            dest=Path(os.readlink(candidate))
            if dest.is_absolute():parts=[];dest=dest.relative_to("/")
            todo.extendleft(reversed(dest.parts))
        else:parts.append(item)
    return root.joinpath(*parts)

def inventory(root):
    entries=collections.defaultdict(set);visited=set()
    # Include common multiarch and lib64 directories through real subtrees.
    for base in ("lib","lib64","usr/lib","usr/lib64"):
        directory=resolve_inside(root,root/base)
        if directory in visited or not directory.is_dir():continue
        visited.add(directory)
        for where,dirs,files in os.walk(directory,followlinks=False):
            for name in files:
                if ".so" not in name:continue
                try:
                    p=resolve_inside(root,Path(where)/name)
                    if p.is_file() and identity(p):entries[name].add(p)
                except (ValueError,OSError):continue
    return entries

def compare(root,binaries):
    entries=inventory(root);errors=[];resolved={};cache={}
    queue=collections.deque((name,meta) for name,meta in binaries.items())
    checked=set()
    def issue(owner,reason,**extra):errors.append(dict(owner=owner,reason=reason,**extra))
    while queue:
        owner,meta=queue.popleft()
        if owner in checked:continue
        checked.add(owner)
        if meta["runpaths"]:issue(owner,"RPATH/RUNPATH requires separate loader review",paths=meta["runpaths"])
        if meta["interpreter"]:
            interp=Path(meta["interpreter"])
            if not interp.is_absolute():
                issue(owner,"non-absolute interpreter",interpreter=str(interp))
            else:
                try:
                    p=resolve_inside(root,root/interp.relative_to("/"))
                    if not identity(p):issue(owner,"interpreter is not AArch64",interpreter=str(interp))
                except (OSError,ValueError):issue(owner,"missing/unsafe interpreter",interpreter=str(interp))
        for name in meta["needed"]:
            candidates=entries.get(name,set())
            if len(candidates)!=1:
                issue(owner,"missing library" if not candidates else "ambiguous library",library=name,
                      candidates=sorted(str(p.relative_to(root)) for p in candidates))
                continue
            p=next(iter(candidates));resolved[name]=str(p.relative_to(root))
            if p not in cache:cache[p]=inspect(p)
            lib=cache[p]
            if lib["soname"] not in (None,name):
                issue(owner,"SONAME differs",library=name,actual=lib["soname"])
            absent=sorted(set(meta["requires"].get(name,()))-set(lib["provides"]))
            if absent:issue(owner,"missing symbol versions",library=name,versions=absent)
            queue.append(("firmware:"+str(p.relative_to(root)),lib))
    return dict(static_compatible=not errors,resolved=resolved,issues=errors,
                scope="ELF architecture, interpreter, DT_NEEDED and version nodes only; no symbol-by-symbol or runtime proof")

def audit(paths,root=None):
    require(len({p.name for p in paths})==len(paths),"duplicate binary basenames")
    binaries={p.name:inspect(p,True) for p in paths}
    result=dict(format=1,binaries=binaries,firmware=None,
                status="requirements-only",runtime_validated=False)
    if root is not None:
        root=root.resolve()
        require(root.is_dir(),"missing firmware root")
        firmware={}
        for label in ("version","board"):
            path=resolve_inside(root,root/"etc/banana"/label)
            firmware[label]=path.read_text().strip() if path.is_file() else None
        result["firmware"]=firmware
        result["comparison"]=compare(root,binaries)
        result["status"]="static-pass" if result["comparison"]["static_compatible"] else "static-fail"
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("binaries",nargs="+",type=Path)
    p.add_argument("--rootfs",type=Path)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    try:
        report=audit(a.binaries,a.rootfs)
        payload=json.dumps(report,sort_keys=True,indent=2)+"\n"
        if a.out:
            with a.out.open("x",encoding="utf-8") as f:f.write(payload)
        print(payload,end="")
        return 1 if report["status"]=="static-fail" else 0
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        p.exit(1,"ABI audit rejected: "+str(exc)+"\n")

if __name__=="__main__":raise SystemExit(main())
