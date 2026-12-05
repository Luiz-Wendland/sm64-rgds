#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact ROM provenance for pointer-free geometry and animation arrays.

The private exporter matches complete native ELF symbols against original ROM
or MIO0 bytes after explicit endian conversion. Source-only reservations retain
the original C types, symbol bindings and alignment. Pointer-bearing display
lists and scripts are inventoried but never treated as raw arrays.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct

import vertex_rom as vtx
from elfmini import Elf,SHT_NOBITS,SHT_PROGBITS,SHF_ALLOC,SHF_WRITE,SHF_EXEC
from collision_recipe import load as collision_rows

WIDTHS={"Collision":2,"TerrainData":2,"MacroObject":2,"Trajectory":2,
        "Movtex":2,"PaintingData":2,"RoomData":1,"s16":2,"u16":2,
        "s8":1,"u8":1,"s32":4,"u32":4,"f32":4}
LIGHT_SIZES={f"Lights{i}":8+16*max(1,i) for i in range(8)}
POINTER_TYPES=("Gfx","GeoLayout","LevelScript","BehaviorScript","Animation")
SECTION=".banana_arrays"
MAGIC=b"SM64ARR1"
DECL=re.compile(r"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+(?P<ctype>"+
                "|".join(sorted(WIDTHS,key=len,reverse=True))+r")[ \t]+(?P<name>"+vtx.IDENT+r")[ \t]*\[(?P<count>[0-9]*)\][ \t]*=[ \t\r\n]*\{")
LIGHT_DECL=re.compile(r"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+(?P<ctype>Lights[0-7])[ \t]+(?P<name>"+vtx.IDENT+r")[ \t]*=[ \t\r\n]*gdSPDef(?P=ctype)\s*\([^;]*\)\s*;")
WIDTHS.update({name:1 for name in LIGHT_SIZES})
POINTER_DECL=re.compile(r"(?m)^[ \t]*(?:static[ \t]+)?(?:ALIGNED8[ \t]+)?(?:const[ \t]+)?(?:struct[ \t]+)?(?P<ctype>"+
                        "|".join(POINTER_TYPES)+r")[ \t]+(?P<name>"+vtx.IDENT+r")[ \t]*(?:\[[^\]\n]*\])?[ \t]*=")
DEFAULT_COLLISION=Path(__file__).with_name("collision-us.inc")

def require(ok,msg):
    if not ok:raise ValueError(msg)

def swap(data,width):
    require(width in (1,2,4) and len(data)>0 and len(data)%width==0,"invalid pointer-free extent")
    if width==1:return data
    return b"".join(data[i:i+width][::-1] for i in range(0,len(data),width))

# Pinned donor fixes: record number, coordinate field, original and corrected
# value. Only these reviewed changes are applied to a ROM-derived array.
MACRO_EDITS={
    "bits_seg7_macro_objs":[(28,1,-5239,-5476),(28,3,-999,-930)],
    "ccm_seg7_area_2_macro_objs":[(39,2,1452,900),(39,3,552,1760),(40,1,-6369,-6460),(40,3,3726,3727)],
    "sl_seg7_area_1_macro_objs":[(3,2,2188,3072)],
    "thi_seg7_area_2_macro_objs":[(38,2,-70,26),(39,2,-107,-16),(40,2,-151,-149)],
}
def edit_macro_array(raw,name,reverse=False):
    require(name in MACRO_EDITS and len(raw)%2==0,"unsupported macro-object transformation")
    words=list(struct.unpack(">%dH"%(len(raw)//2),raw))
    for record,field,old,new in MACRO_EDITS[name]:
        at=5*record+field
        require(at<len(words),"macro edit exceeds extent")
        if reverse:old,new=new,old
        require(words[at]==old&65535,"macro edit coordinate mismatch")
        words[at]=new&65535
    if name=="bits_seg7_macro_objs":
        # Donor MACRO_OBJECT encodes yaw as (yaw * 0x10 / 45) << 9.
        at=5*28
        old,new=(0x2000,0) if reverse else (0,0x2000)
        require(words[at]&0xfe00==old,"macro edit yaw mismatch")
        words[at]=(words[at]&0x1ff)|new
    return struct.pack(">%dH"%len(words),*words)


ROOM_FIX="inside_castle_seg7_area_1_rooms"
def edit_room_array(raw,reverse=False):
    # Two donor room-visibility corrections; all other bytes are original.
    require(len(raw)>19,"room array extent mismatch")
    out=bytearray(raw)
    old,new=(17,9) if reverse else (9,17)
    require(out[18:20]==bytes([old,old]),"room array original values mismatch")
    out[18:20]=bytes([new,new])
    return bytes(out)

def apply_reviewed_edit(raw,name,kind,reverse=False):
    if kind=="reviewed-room-fix":
        require(name==ROOM_FIX,"wrong room fix symbol")
        return edit_room_array(raw,reverse)
    require(kind=="reviewed-macro-fix","unsupported array edit")
    return edit_macro_array(raw,name,reverse)

def declarations(text):
    clean=vtx.clean_source(text)
    for m in DECL.finditer(clean):
        end=re.search(r"\}\s*;",clean[m.end():])
        require(end is not None,"unterminated data initializer: "+m["name"])
        body=clean[m.end():m.end()+end.start()]
        require(body.count("{")==body.count("}"),"unbalanced data initializer: "+m["name"])
        yield dict(start=m.start(),stop=m.end()+end.end(),name=m["name"],ctype=m["ctype"],local=bool(m["local"]),bound=int(m["count"]) if m["count"] else None)

    for m in LIGHT_DECL.finditer(clean):
        yield dict(start=m.start(),stop=m.end(),name=m["name"],ctype=m["ctype"],local=bool(m["local"]),bound=LIGHT_SIZES[m["ctype"]])

def category(path,ctype):
    if ctype in LIGHT_SIZES:return "lighting"
    if ctype in ("Collision","TerrainData"):return "collision"
    if ctype=="MacroObject":return "macro_objects"
    if ctype=="Trajectory":return "trajectory"
    if ctype in ("Movtex","PaintingData"):return "moving_surface"
    if ctype=="RoomData":return "room"
    if "/anims/" in path:return "actor_animation"
    return "scalar_data"

def identity(path,name):
    return "__banana_arr_"+vtx.sha((path+":"+name).encode())[:24]

def discover(donor):
    arrays=defaultdict(list)
    pointers=defaultdict(set)
    excluded={r[1] for r in collision_rows(DEFAULT_COLLISION)}
    for folder in ("actors","levels","bin"):
        for p in sorted((donor/folder).rglob("*.c")):
            path=p.relative_to(donor).as_posix()
            vtx.safe_path(path)
            raw=p.read_bytes()
            text=raw.decode("utf-8")
            for d in declarations(text):
                if d["name"] not in excluded:
                    arrays[d["name"]].append((path,vtx.sha(raw),d))
            for m in POINTER_DECL.finditer(vtx.clean_source(text)):
                pointers[m["name"]].add(m["ctype"])
    return arrays,pointers

def validate(data):
    require(isinstance(data,dict) and set(data)=={"format","donor","reference_sha256","rows","unresolved","inventory","pointer_inventory"}
            and data["format"]==1 and data["donor"]==vtx.DONOR and isinstance(data["reference_sha256"],str) and vtx.HEX.fullmatch(data["reference_sha256"]),"invalid array contract")
    rows=data["rows"]
    require(isinstance(rows,list) and 1<=len(rows)<=30000,"invalid array count")
    keys=set()
    total=0
    excluded={r[1] for r in collision_rows(DEFAULT_COLLISION)}
    for row in rows:
        require(isinstance(row,dict) and set(row)-{"transform","raw_sha256","lookup"}=={"path","name","ctype","local","source_sha256","alias","block","offset","count","sha256"},"invalid array row")
        p,name,ctype=row["path"],row["name"],row["ctype"]
        vtx.safe_path(p)
        require(isinstance(name,str) and re.fullmatch(vtx.IDENT,name) and name not in excluded and ctype in WIDTHS and row["alias"]==identity(p,name) and type(row["local"]) is bool,"invalid array identity")
        require((p,name) not in keys and all(isinstance(row[k],str) and vtx.HEX.fullmatch(row[k]) for k in ("sha256","source_sha256")),"duplicate or invalid hash")
        require(all(type(row[k]) is int for k in ("block","offset","count")),"invalid extent fields")
        n=row["count"]*WIDTHS[ctype]
        require(ctype not in LIGHT_SIZES or n==LIGHT_SIZES[ctype],"invalid light ABI extent")
        require(1<=n<=vtx.MAX_BLOCK and vtx.deferred.DEFERRED<=row["block"]<=vtx.ROM_SIZE-16 and 0<=row["offset"]<=vtx.MAX_BLOCK-n and (row["block"]!=-1 or row["offset"]+n<=vtx.ROM_SIZE),"invalid array extent")
        require(("transform" in row)==("raw_sha256" in row) and ("transform" not in row or (((ctype=="MacroObject" and name in MACRO_EDITS and row["transform"]=="reviewed-macro-fix") or (ctype=="RoomData" and name==ROOM_FIX and row["transform"]=="reviewed-room-fix")) and vtx.HEX.fullmatch(row["raw_sha256"]))),"invalid macro transformation")
        kinds={None}
        if ctype=="MacroObject" and name in MACRO_EDITS:kinds.add("reviewed-macro-fix")
        if ctype=="RoomData" and name==ROOM_FIX:kinds.add("reviewed-room-fix")
        vtx.deferred.validate(row,n,kinds)
        total+=n
        keys.add((p,name))
    require(rows==sorted(rows,key=lambda r:(r["path"],r["name"])) and total<=vtx.MAX_TOTAL,"unordered or oversized array contract")
    inv=data["inventory"]
    unresolved=data["unresolved"]
    require(isinstance(unresolved,list) and isinstance(inv,dict) and set(inv)-{"deferred"}=={"source_names","linked_names","matched","unresolved","not_linked","by_category"},"invalid coverage inventory")
    for item in unresolved:
        require(isinstance(item,list) and len(item)==2 and re.fullmatch(vtx.IDENT,item[0]) and item[1] in ("ambiguous-source","ambiguous-elf","invalid-layout","unmatched-rom"),"invalid unresolved record")
    require(all(type(inv[k]) is int and inv[k]>=0 for k in ("source_names","linked_names","matched","unresolved","not_linked")) and inv["matched"]==len(rows) and inv["unresolved"]==len(unresolved) and inv["linked_names"]==len(rows)+len(unresolved) and inv["source_names"]==inv["linked_names"]+inv["not_linked"],"inconsistent coverage")
    require(inv.get("deferred",0)==sum(r["block"]==vtx.deferred.DEFERRED for r in rows),"inconsistent deferred array census")
    require(inv["by_category"]==dict(Counter(category(r["path"],r["ctype"]) for r in rows)),"inconsistent category counts")
    pi=data["pointer_inventory"]
    require(isinstance(pi,dict) and set(pi)<=set(POINTER_TYPES) and all(isinstance(n,dict) and set(n)=={"symbols","bytes"} and all(type(k) is int and k>=0 for k in n.values()) for n in pi.values()),"invalid pointer inventory")
    return rows

def export(donor,elf,rom=None,allow_host=False):
    src,pointers=discover(donor)
    e=Elf(elf)
    require(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"expected native AArch64 reference")
    symbols=defaultdict(list)
    pointer_info=defaultdict(lambda:{"symbols":0,"bytes":0})
    for name,addr,size,kind,bind,idx in e.symbols():
        if kind!=1 or not size or not 0<idx<len(e.sections):continue
        sec=e.sections[idx]
        if not (sec.type==SHT_PROGBITS and sec.flags&SHF_ALLOC and not sec.flags&SHF_EXEC and sec.addr<=addr<=sec.addr+sec.size-size):continue
        if name in pointers:
            for ctype in pointers[name]:
                pointer_info[ctype]["symbols"]+=1
                pointer_info[ctype]["bytes"]+=size
        if name in src:
            symbols[name].append((bind,e.data[sec.off+addr-sec.addr:sec.off+addr-sec.addr+size]))
    images=vtx.decoded_sources(rom,donor) if rom is not None else {}
    owners={r[0]:r[2] for r in collision_rows(DEFAULT_COLLISION)}
    rows=[]
    unresolved=[]
    for name,matches in sorted(symbols.items()):
        if len(src[name])!=1:
            unresolved.append([name,"ambiguous-source"]);continue
        path,digest,d=src[name][0]
        if len(matches)!=1 or matches[0][0]!=(0 if d["local"] else 1):
            unresolved.append([name,"ambiguous-elf"]);continue
        native=matches[0][1]
        width=WIDTHS[d["ctype"]]
        if not len(native)%width==0 or (d["bound"] is not None and d["bound"]*width!=len(native)):
            unresolved.append([name,"invalid-layout"]);continue
        raw=swap(native,width)
        if rom is None:
            row=dict(path=path,name=name,ctype=d["ctype"],local=d["local"],source_sha256=digest,
                     alias=identity(path,name),block=vtx.deferred.DEFERRED,offset=0,
                     count=len(native)//width,sha256=vtx.sha(native),lookup=[vtx.deferred.recipe(raw)])
            kind=("reviewed-macro-fix" if d["ctype"]=="MacroObject" and name in MACRO_EDITS else
                  "reviewed-room-fix" if d["ctype"]=="RoomData" and name==ROOM_FIX else None)
            if kind:
                try:
                    original=apply_reviewed_edit(raw,name,kind,reverse=True)
                    if swap(apply_reviewed_edit(original,name,kind),width)==native:
                        row["lookup"].append(vtx.deferred.recipe(original,kind))
                except (ValueError,struct.error):pass
            rows.append(row);continue
        prefer=owners.get(PurePosixPath(path).parts[1]) if path.startswith("levels/") else None
        order=([prefer] if prefer in images else [])+[b for b in images if b!=prefer]
        found=None
        for block in order:
            off=images[block].find(raw)
            if off>=0:
                found=(block,off);break
        transform=None
        kind=("reviewed-macro-fix" if d["ctype"]=="MacroObject" and name in MACRO_EDITS else
              "reviewed-room-fix" if d["ctype"]=="RoomData" and name==ROOM_FIX else None)
        if found is None and kind:
            try:
                original=apply_reviewed_edit(raw,name,kind,reverse=True)
                require(swap(apply_reviewed_edit(original,name,kind),width)==native,"array transform did not round-trip")
                for block in order:
                    off=images[block].find(original)
                    if off>=0:
                        found=(block,off);transform=kind;break
            except (ValueError,struct.error):pass
        if found is None:
            unresolved.append([name,"unmatched-rom"]);continue
        row=dict(path=path,name=name,ctype=d["ctype"],local=d["local"],source_sha256=digest,alias=identity(path,name),block=found[0],offset=found[1],count=len(native)//width,sha256=vtx.sha(native))
        if transform:row.update(transform=transform,raw_sha256=vtx.sha(original))
        rows.append(row)
    rows.sort(key=lambda r:(r["path"],r["name"]))
    data=dict(format=1,donor=vtx.DONOR,reference_sha256=vtx.sha(e.data),rows=rows,unresolved=unresolved,inventory=dict(source_names=len(src),linked_names=len(symbols),matched=len(rows),unresolved=len(unresolved),not_linked=len(src)-len(symbols),by_category=dict(Counter(category(r["path"],r["ctype"]) for r in rows))),pointer_inventory=dict(pointer_info))
    count_deferred=sum(r["block"]==vtx.deferred.DEFERRED for r in rows)
    if count_deferred:data["inventory"]["deferred"]=count_deferred
    validate(data)
    return data

def materialize(data,rom):
    rows=validate(data)
    extents={}
    for r in rows:
        if r["block"]>=0:
            extents[r["block"]]=max(extents.get(r["block"],0),r["offset"]+r["count"]*WIDTHS[r["ctype"]])
    images={b:vtx.mio0(rom,b,n) for b,n in extents.items()}
    images[-1]=rom
    def extent(r):return r["count"]*WIDTHS[r["ctype"]]
    def decode(r,raw,kind):
        return swap(apply_reviewed_edit(raw,r["name"],kind) if kind is not None else raw,WIDTHS[r["ctype"]])
    late=vtx.deferred.resolve(rows,rom,extent,decode)
    for r in rows:
        if r["block"]==vtx.deferred.DEFERRED:
            yield late[r["alias"]];continue
        n=extent(r)
        raw=images[r["block"]][r["offset"]:r["offset"]+n]
        if "transform" in r:
            require(vtx.sha(raw)==r["raw_sha256"],"macro transform original digest mismatch")
            raw=apply_reviewed_edit(raw,r["name"],r["transform"])
        native=swap(raw,WIDTHS[r["ctype"]])
        require(len(native)==n and vtx.sha(native)==r["sha256"],"array reconstruction digest mismatch: "+r["name"])
        yield native

def bundle(data,rom):
    return MAGIC+b"".join(materialize(data,rom))

def reservation(r):
    name,tag,ctype,count=r["name"],r["alias"],r["ctype"],r["count"]
    width=WIDTHS[ctype];size=width*count
    lines=[f'.pushsection {SECTION},"aw",%nobits',".balign 8",
           f'.{"local" if r["local"] else "global"} {name}',f".type {name},%object",
           f".global {tag}",f".hidden {tag}",f".type {tag},%object",name+":",tag+":",
           f".zero {size}",f".size {name},{size}",f".size {tag},{size}",".popsection"]
    decl=f"extern const {ctype} {name};" if ctype in LIGHT_SIZES else f"extern const {ctype} {name}[{count}];"
    abi=LIGHT_SIZES.get(ctype,width)
    return (decl+"\n"
            f"_Static_assert(sizeof({ctype})=={abi}, \"asset ABI changed\");\n"
            f"__asm__({json.dumps(chr(10).join(lines)+chr(10))});\n")

def rewrite(text,path,rows):
    wanted={r["name"]:r for r in rows}
    found=set()
    for d in sorted(declarations(text),key=lambda d:d['start'],reverse=True):
        if d["name"] not in wanted:continue
        r=wanted[d["name"]]
        require(d["name"] not in found and d["local"]==r["local"] and d["ctype"]==r["ctype"] and (d["bound"] is None or d["bound"]==r["count"]),"changed array declaration: "+d["name"])
        found.add(d["name"])
        text=text[:d["start"]]+reservation(r)+text[d["stop"]:]
    require(found==set(wanted),"missing array declaration: "+path)
    return text

def header(rows):
    return "".join('VERTEX(%s, %d, "%s")\n'%(r["alias"],r["count"]*WIDTHS[r["ctype"]],r["sha256"]) for r in rows)

def stage(donor,data,vertices=None):
    rows=validate(data)
    groups=defaultdict(list)
    vertex_groups=defaultdict(list)
    if vertices is not None:
        for r in vtx.validate(vertices):vertex_groups[r["path"]].append(r)
    for r in rows:groups[r["path"]].append(r)
    changes={}
    for path,items in groups.items():
        p=donor/path
        raw=p.read_bytes()
        original=vtx.sha(raw)
        require(all(r["source_sha256"]==original for r in items),"pinned donor changed: "+path)
        # Compose both transformations from the same unmodified source.
        text=raw.decode("utf-8")
        if path in vertex_groups:
            require(all(r["source_sha256"]==original for r in vertex_groups[path]),"vertex source mismatch: "+path)
            text=vtx.rewrite(text,path,vertex_groups[path])
        changes[p]=rewrite(text,path,items)
    if vertices is not None:
        # The vertex materializer validates and stages its complete original
        # source set first. Shared files are then replaced by the composed text.
        vtx.stage(donor,vertices)
    make=donor/"Makefile"
    text=make.read_text()
    anchor="BACKEND_LDFLAGS :=\n"
    require(text.count(anchor)==1,"donor Makefile changed")
    changes[make]=text.replace(anchor,anchor+"\nifeq ($(BANANA_ROM_ARRAYS),1)\n"
                    "  BACKEND_CFLAGS += -DBANANA_ROM_ARRAYS=1\n"
                    "  BACKEND_LDFLAGS += -Wl,-T,src/extras/banana_arrays.ld\nendif\n",1)
    root=Path(__file__).resolve().parent
    extras=donor/"src/extras"
    changes[extras/"banana-arrays.inc"]=header(rows)
    changes[extras/"banana_arrays.ld"]=(root/"banana_arrays.ld").read_text()
    changes[extras/"banana_arrays.c"]=(root.parent/"src/banana_arrays.c").read_text()
    changes[extras/"banana_sha256.h"]=(root.parent/"src/banana_sha256.h").read_text()
    for path,value in changes.items():path.write_text(value)
    print("Materialized",len(rows),"verified pointer-free array reservations")

def verify(elf,data,allow_host=False):
    rows=validate(data)
    e=Elf(elf)
    require(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"wrong target ELF")
    secs=[s for s in e.sections if s.name==SECTION]
    require(len(secs)==1,"missing array section")
    s=secs[0];end=s.addr+s.size
    require(s.type==SHT_NOBITS and s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)==SHF_ALLOC|SHF_WRITE and s.addr%4096==s.size%4096==0,"array section not isolated writable NOBITS")
    phoff,=struct.unpack_from("<Q",e.data,32)
    width,n=struct.unpack_from("<HH",e.data,54)
    segs=[struct.unpack_from("<II6Q",e.data,phoff+i*width) for i in range(n)]
    require(not any(s.addr<p[3]+p[5] and p[3]<end for p in segs if p[0]==1 and p[5]),"array section overlaps file bytes")
    require(any(p[0]==1 and p[1]==6 and p[3]<=s.addr<end<=p[3]+p[6] for p in segs),"array section outside RW LOAD")
    require(not any(p[0]==0x6474e552 and s.addr<p[3]+p[6] and p[3]<end for p in segs),"array section overlaps RELRO")
    syms=defaultdict(list)
    for name,addr,size,kind,bind,idx in e.symbols():
        if idx==s.idx and kind==1:syms[name].append((addr,size,bind))
    spans=[]
    for r in rows:
        size=r["count"]*WIDTHS[r["ctype"]]
        match=syms.get(r["alias"],[])
        require(len(match)==1,"missing array alias: "+r["name"])
        addr,n,bind=match[0]
        require(n==size and bind in (0,1) and addr%8==0 and s.addr<=addr<addr+n<=end and (addr,size,0 if r["local"] else 1) in syms.get(r["name"],[]),"array reservation mismatch: "+r["name"])
        spans.append((addr,addr+n))
    spans.sort()
    require(not any(a[1]>b[0] for a,b in zip(spans,spans[1:])),"overlapping array spans")
    for sec in e.sections:
        if sec.type not in (4,9):continue
        width=24 if sec.type==4 else 16
        for off in range(sec.off,sec.off+sec.size,sec.entsize or width):
            addr,=struct.unpack_from("<Q",e.data,off)
            require(not s.addr<=addr<end,"relocation into restored array")
    print("Verified",len(rows),"array symbols,",sum(b-a for a,b in spans),"bytes, isolated NOBITS")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    a=sub.add_parser("export");a.add_argument("--donor",type=Path,required=True);a.add_argument("--elf",type=Path,required=True);a.add_argument("--rom",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    a=sub.add_parser("export-deferred");a.add_argument("--donor",type=Path,required=True);a.add_argument("--elf",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    a=sub.add_parser("stage");a.add_argument("--donor",type=Path,required=True);a.add_argument("--contract",type=Path,required=True);a.add_argument("--vertices",type=Path)
    a=sub.add_parser("verify");a.add_argument("--elf",type=Path,required=True);a.add_argument("--contract",type=Path,required=True)
    args=p.parse_args()
    try:
        if args.mode in ("export","export-deferred"):
            rom=vtx.checked_rom(args.rom) if args.mode=="export" else None
            data=export(args.donor,args.elf,rom)
            if rom is not None:
                for _ in materialize(data,rom):pass
            else:print("DEFERRED: native array hashes only; ROM matching at first boot")
            with args.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("ARRAY_CENSUS",json.dumps(data["inventory"],sort_keys=True))
            print("POINTER_CENSUS",json.dumps(data["pointer_inventory"],sort_keys=True))
        elif args.mode=="stage":stage(args.donor,vtx.load(args.contract),vtx.load(args.vertices) if args.vertices else None)
        else:verify(args.elf,vtx.load(args.contract))
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:p.exit(1,"Array contract rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
