#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deferred Goddard DynList ABI conversion, preserving mutable storage.

The pinned source identifies pointer arguments. Native reference bytes
authenticate every linked target and scalar field. At first boot only
the user's ROM supplies the command, joint and skin-weight data.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
from collections import defaultdict

from elfmini import Elf,SHT_PROGBITS,SHF_ALLOC
import deferred_commands as dc
from deferred_lookup import DEFERRED

PREFIX="src/goddard/dynlists/"
FILES={
    "dynlist_mario_master":"dynlist_mario_master.c",
    "dynlist_mario_face_shape":"dynlist_mario_face.c",
    "dynlist_mario_eye_left_shape":"dynlists_mario_eyes.c",
    "dynlist_mario_eye_right_shape":"dynlists_mario_eyes.c",
    "dynlist_mario_eyebrow_left_shape":"dynlists_mario_eyebrows_mustache.c",
    "dynlist_mario_eyebrow_right_shape":"dynlists_mario_eyebrows_mustache.c",
    "dynlist_mario_mustache_shape":"dynlists_mario_eyebrows_mustache.c",
    "dynlist_test_cube":"dynlist_test_cube.c",
    "dynlist_spot_shape":"dynlist_unused.c",
}
DECL=re.compile(r"(?m)^[ \t]*struct[ \t]+DynList[ \t]+(\w+)[ \t]*\[([0-9]*)\]\s*=\s*\{")
IDENT=r"[A-Za-z_][A-Za-z0-9_]*"
TARGET=re.compile(r"(?:&?"+IDENT+r'|"[A-Za-z0-9_]+"'+r")\Z")
POINTERS={"CallList":0,"LinkWithPtr":0,"SetShapePtrPtr":0,"MakeNetFromShapePtrPtr":0}
NAME_ARGS={k:0 for k in ("StartGroup","EndGroup","UseObj","MapVertices","SetNodeGroup","SetPlaneGroup",
                        "SetMaterialGroup","SetSkinShape","SetShapePtr","LinkWith","AddToGroup",
                        "MakeNetWithSubGroup","MakeAttachedJoint","EndNetWithSubGroup")}
NAME_ARGS["MakeDynObj"]=1;NAME_ARGS["AttachTo"]=1
COMMANDS=set(POINTERS)|set(NAME_ARGS)|{
    "BeginList","EndList","UseIntegerNames","SetInitialPosition","SetRelativePosition",
    "SetWorldPosition","SetNormal","SetScale","SetRotation","SetDrawFlag","SetFlag","ClearFlag",
    "SetFriction","SetSpring","SetColourNum","SetType","SetShapeOffset","SetCenterOfGravity",
    "SetControlType","SetSkinWeight","SetAmbient","SetDiffuse","SetId","SetMaterial","Attach",
    "SetAttachOffset","SetParamF","SetParamPtr","MakeVertex","SetTextureST",
}
KIND="goddard-dynlist"
NATIVE=struct.Struct("<I4xQQIII4x")
RAW=struct.Struct(">6I")

def need(ok,msg):
    if not ok:raise ValueError(msg)

def sha(data):return hashlib.sha256(data).hexdigest()
def alias(name):return "__banana_direct_"+sha(name.encode())[:24]

def split(text):
    parts=[];at=0;depth=0;quoted=False
    for i,c in enumerate(text):
        if c=='"':quoted=not quoted
        if quoted:continue
        if c=="(":depth+=1
        elif c==")":depth-=1
        elif c=="," and depth==0:
            if text[at:i].strip():parts.append(text[at:i].strip())
            at=i+1
        need(depth>=0,"unbalanced Goddard macro")
    need(not quoted and depth==0,"unbalanced Goddard initializer")
    if text[at:].strip():parts.append(text[at:].strip())
    return parts

def declarations(text):
    clean=re.sub(r"/\*.*?\*/|//[^\n]*",lambda m:re.sub(r"[^\n]"," ",m[0]),text,flags=re.S)
    for m in DECL.finditer(clean):
        name=m[1]
        if name not in FILES:continue
        end=re.search(r"\}\s*;",clean[m.end():]);need(end is not None,"unterminated DynList")
        stop=m.end()+end.start();calls=[];fixups=[]
        for i,call in enumerate(split(clean[m.end():stop])):
            match=re.fullmatch(r"("+IDENT+r")\s*\((.*)\)",call,re.S)
            need(match is not None and match[1] in COMMANDS,"unreviewed DynList macro: "+call[:60])
            cmd=match[1];args=split(match[2]);pointer=None
            if cmd in POINTERS:
                pointer=POINTERS[cmd];need(pointer<len(args) and TARGET.fullmatch(args[pointer]),"invalid Goddard linked target")
            elif cmd in NAME_ARGS and NAME_ARGS[cmd]<len(args) and args[NAME_ARGS[cmd]].startswith('"'):
                pointer=NAME_ARGS[cmd];need(TARGET.fullmatch(args[pointer]),"invalid Goddard name literal")
            elif cmd=="SetParamPtr":
                need(len(args)==2 and args[0]=="PARM_PTR_OBJ_VTX","unreviewed pointer parameter")
            for j,arg in enumerate(args):
                if j!=pointer:need('"' not in arg and '&' not in arg,"unreviewed Goddard pointer expression")
            if pointer is not None:fixups.append([i,args[pointer]])
            calls.append((cmd,args,pointer))
        need(calls and calls[0][0]=="BeginList" and calls[-1][0]=="EndList","invalid DynList boundaries")
        need(not m[2] or int(m[2])==len(calls),"fixed DynList extent changed")
        yield dict(name=name,start=m.end(),stop=stop,calls=calls,fixups=fixups,count=len(calls))

def sym_bytes(e,name,mutable=None):
    found=[]
    for n,a,size,k,bind,idx in e.symbols():
        if n!=name or k!=1 or not size or not 0<idx<len(e.sections):continue
        sec=e.sections[idx]
        if sec.type!=SHT_PROGBITS or not sec.flags&SHF_ALLOC:continue
        if mutable is not None and bool(sec.flags&1)!=mutable:continue
        need(sec.addr<=a<=sec.addr+sec.size-size,"invalid Goddard symbol extent")
        found.append(e.data[sec.off+a-sec.addr:sec.off+a-sec.addr+size])
    need(len(found)==1,"ambiguous or missing Goddard symbol: "+name)
    return found[0]

def pointer_matches(e,expr,value):
    if not value:return False
    if expr.startswith('"'):
        data=expr[1:-1].encode("ascii")+b"\0"
        return any(sec.type==SHT_PROGBITS and sec.flags&SHF_ALLOC and
                   sec.addr<=value<=sec.addr+sec.size-len(data) and
                   e.data[sec.off+value-sec.addr:sec.off+value-sec.addr+len(data)]==data
                   for sec in e.sections)
    name=expr.removeprefix("&")
    return sum(1 for n,a,size,k,bind,idx in e.symbols()
               if n==name and a==value and idx>0)==1

def expand(word,slot,zero_extended):
    return word|0xffffffff00000000 if word&0x80000000 and slot not in zero_extended else word

def canonical(e,d,native):
    need(len(native)==NATIVE.size*d["count"],"native Goddard ABI changed")
    ptrs=dict(d["fixups"]);out=bytearray();words=[];zero=[]
    for i,(cmd,w1,w2,x,y,z) in enumerate(NATIVE.iter_unpack(native)):
        at=i*NATIVE.size
        need(native[at+4:at+8]==native[at+36:at+40]==bytes(4),"Goddard ABI padding changed")
        vals=[w1,w2]
        for j,w in enumerate(vals):
            if j==0 and i in ptrs:
                need(pointer_matches(e,ptrs[i],w),"wrong native Goddard fixup: "+ptrs[i])
                vals[j]=0;continue
            low=w&0xffffffff
            need(w==low or w==expand(low,-1,()),"unreviewed widened Goddard scalar")
            if w==low and low&0x80000000:zero.append(2*i+j)
        out.extend(NATIVE.pack(cmd,*vals,x,y,z))
        words.extend((struct.pack(">I",cmd),None if i in ptrs else struct.pack(">I",w1&0xffffffff),
                      struct.pack(">4I",w2&0xffffffff,x,y,z)))
    # Coalesce all known original scalar words; pointers are never
    # part of the lookup anchor. Full canonical native hash is required.
    runs=[];offset=0;start=0;run=bytearray()
    for word in words:
        if word is None:
            if run:runs.append((start,bytes(run)));run.clear()
            offset+=4;continue
        if not run:start=offset
        run.extend(word);offset+=len(word)
    if run:runs.append((start,bytes(run)))
    need(offset==RAW.size*d["count"],"Goddard original extent changed")
    return bytes(out),zero,runs

def extent(row,kind):
    need(kind==KIND,"invalid Goddard transform")
    return RAW.size*row["count"]

def decode(row,raw,kind):
    need(len(raw)==extent(row,kind),"wrong Goddard ROM extent")
    ptrs=dict(row["fixups"]);zero=set(row["zero_extended"]);out=bytearray()
    for i,(cmd,w1,w2,x,y,z) in enumerate(RAW.iter_unpack(raw)):
        if i in ptrs:need(w1!=0,"null original Goddard pointer")
        out.extend(NATIVE.pack(cmd,0 if i in ptrs else expand(w1,2*i,zero),
                               expand(w2,2*i+1,zero),x,y,z))
    return bytes(out)

def validate_row(row):
    fields={"name","alias","size","mutable","block","offset","sha256","plans","path","source_sha256","count","fixups","zero_extended"}
    need(set(row)==fields and row["name"] in FILES and row["path"]==PREFIX+FILES[row["name"]]
         and row["alias"]==alias(row["name"]) and row["mutable"] is True and row["block"]==DEFERRED
         and isinstance(row["source_sha256"],str) and dc.HEX.fullmatch(row["source_sha256"])
         and isinstance(row["sha256"],str) and dc.HEX.fullmatch(row["sha256"]),"invalid Goddard identity")
    n=row["count"];need(type(n) is int and 0<n<=4096 and row["size"]==NATIVE.size*n,"invalid Goddard extent")
    fix=row["fixups"];zero=row["zero_extended"]
    need(isinstance(fix,list) and all(isinstance(x,list) and len(x)==2 and type(x[0]) is int and 0<=x[0]<n and isinstance(x[1],str) and TARGET.fullmatch(x[1]) for x in fix),"invalid Goddard fixups")
    need([x[0] for x in fix]==sorted(set(x[0] for x in fix)),"duplicate Goddard fixup")
    need(isinstance(zero,list) and all(type(x) is int and 0<=x<2*n and x not in {2*i for i,_ in fix} for x in zero) and zero==sorted(set(zero)),"invalid Goddard scalar extension")
    dc.validate(row,{KIND},extent,4)
    return row

def export(donor,e,required=True):
    rows=[]
    for filename in sorted(set(FILES.values())):
        path=donor/PREFIX/filename
        if not path.is_file():
            need(not required,"missing pinned Goddard source")
            continue
        raw=path.read_bytes()
        for d in declarations(raw.decode()):
            name=d["name"];need(FILES[name]==filename,"Goddard source ownership changed")
            native=sym_bytes(e,name,True)
            canon,zero,anchors=canonical(e,d,native)
            row=dict(name=name,alias=alias(name),size=len(canon),mutable=True,block=DEFERRED,offset=0,
                     sha256=sha(canon),path=PREFIX+filename,source_sha256=sha(raw),count=d["count"],
                     fixups=d["fixups"],zero_extended=zero)
            plan=dc.make_plan(KIND,extent(row,KIND),anchors,align=4)
            need(plan is not None,"missing Goddard scalar anchors")
            row["plans"]=[plan];validate_row(row);rows.append(row)
    names={r["name"] for r in rows}
    need(len(names)==len(rows) and (not required or names==set(FILES)),"incomplete Goddard command inventory")
    return rows

def stage(donor,rows):
    changes={};byfile=defaultdict(list)
    for row in rows:byfile[row["path"]].append(validate_row(row))
    for path,items in byfile.items():
        src=donor/path;raw=src.read_bytes()
        need(all(sha(raw)==r["source_sha256"] for r in items),"Goddard source changed")
        text=raw.decode();wanted={r["name"]:r for r in items};seen=set();tables=[]
        for d in sorted(declarations(text),key=lambda x:x["start"],reverse=True):
            if d["name"] not in wanted:continue
            row=wanted[d["name"]];seen.add(d["name"])
            need(d["count"]==row["count"] and d["fixups"]==row["fixups"],"Goddard source shape changed")
            calls=[]
            for cmd,args,pointer in d["calls"]:
                args=args[:]
                if pointer is not None:args[pointer]="0"
                calls.append("    "+cmd+"("+", ".join(args)+"),")
            text=text[:d["start"]]+"\n"+"\n".join(calls)+"\n"+text[d["stop"]:]
            if row["fixups"]:
                slots=", ".join(f"{i*NATIVE.size+8}, (uintptr_t)({expr})" for i,expr in row["fixups"])
                tables.append(f'__attribute__((used,visibility("hidden"))) const uintptr_t {row["alias"]}_fixups[] = {{{slots}}};')
        need(seen==set(wanted),"missing staged Goddard declaration")
        changes[src]="#include <stdint.h>\n"+text+"\n"+"\n".join(tables)+"\n"
    if rows:
        declarations_text=[];checks=[];restores=[]
        for r in rows:
            if not r["fixups"]:continue
            name,tag=r["name"],r["alias"]+"_fixups"
            declarations_text.extend((f"extern unsigned char {name}[];",f"extern const uintptr_t {tag}[];"))
            for j,(i,_) in enumerate(r["fixups"]):
                off=i*NATIVE.size+8
                checks.append(f'    if ({tag}[{2*j}] != {off} || !{tag}[{2*j+1}]) {{ sys_fatal("Invalid Goddard fixup"); return; }}')
                restores.append(f"    memcpy({name}+{off}, &{tag}[{2*j+1}], sizeof(uintptr_t));")
        changes[donor/"src/extras/banana_goddard_fixups.c"]=(
            "#include <stdint.h>\n#include <string.h>\n#include \"pc/platform.h\"\n"+
            "\n".join(declarations_text)+"\nvoid banana_rom_goddard_fixups(void) {\n"+
            "\n".join(checks+restores)+"\n}\n")
    for path,text in changes.items():
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)

def verify_fixups(e,rows):
    for r in rows:
        validate_row(r)
        if not r["fixups"]:continue
        raw=sym_bytes(e,r["alias"]+"_fixups")
        need(len(raw)==16*len(r["fixups"]),"wrong Goddard fixup table extent")
        for (off,ptr),(i,target) in zip(struct.iter_unpack("<QQ",raw),r["fixups"]):
            need(off==i*NATIVE.size+8 and pointer_matches(e,target,ptr),"wrong linked Goddard fixup: "+target)
