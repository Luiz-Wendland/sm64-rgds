#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact ARM64 Vtx provenance and source-only reservations, adapted from OoT.

Only the one-time private exporter reads a reference ELF and ROM.
The normal materializer receives pinned source and structural metadata.
No vertices, C initializers, ROM, or reference ELF are exported.
Unmatched/ambiguous source arrays are reported, never fabricated.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess

import deferred_lookup as deferred
from elfmini import Elf, SHT_NOBITS, SHT_PROGBITS, SHF_ALLOC, SHF_WRITE, SHF_EXEC

DONOR = "7ac5fa9c0e4b8dd4c42b06a08d32549da887e722"
ROM_SIZE = 8 * 1024 * 1024
ROM_SHA1 = "9bef1128717f958171a4afac3ed78ee2bb4e86ce"
SECTION = ".banana_vertices"
RAW, NATIVE = struct.Struct(">3hH2h4s"), struct.Struct("<3fHhh4s2x")
IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
DECL = re.compile(rf"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+Vtx[ \t]+(?P<name>{IDENT})[ \t]*\[(?P<count>[0-9]*)\][ \t]*=[ \t\r\n]*\{{")
HEX = re.compile(r"[0-9a-f]{64}")
MAX_BLOCK = 16 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAGIC = b"SM64VTX1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked_rom(path):
    # Reject the wrong extent before allocating a potentially huge input.
    # Also cap the read if the file changes between stat and read.
    if not path.is_file() or path.stat().st_size != ROM_SIZE:
        if not path.exists():raise FileNotFoundError(2,"ROM not found",str(path))
        raise ValueError("expected exact US z64 ROM")
    with path.open("rb") as f:
        data = f.read(ROM_SIZE+1)
    if len(data) != ROM_SIZE or hashlib.sha1(data).hexdigest() != ROM_SHA1:
        raise ValueError("expected exact US z64 ROM")
    return data


def mio0(data, base, needed=None):
    """Strict bounded MIO0 decoder; no reading through invalid backrefs."""
    if not 0 <= base <= len(data)-16:
        raise ValueError("MIO0 header outside ROM")
    magic, size, pairs, plain = struct.unpack_from(">4sIII", data, base)
    limit = size if needed is None else needed
    if magic != b"MIO0" or not 0 < limit <= size <= MAX_BLOCK or not 16 <= pairs <= plain <= len(data)-base:
        raise ValueError("invalid MIO0 header")
    cached=deferred.cached_image(data,base)
    if cached is not None:return cached if limit==size else cached[:limit]
    flag, pair, literal = base+16, base+pairs, base+plain
    out = bytearray()
    while len(out) < limit:
        if flag >= base+pairs:
            raise ValueError("truncated MIO0 flags")
        bits = data[flag]
        flag += 1
        # Entire literal runs can be copied at once. The prefix decoder
        # still stops at exactly the requested extent.
        if bits==255:
            take=min(8,limit-len(out))
            if literal+take>len(data):raise ValueError("truncated MIO0 literal")
            out.extend(data[literal:literal+take])
            literal+=take
            if len(out)==limit:return bytes(out)
            continue
        for bit in range(7, -1, -1):
            if bits & (1 << bit):
                if literal >= len(data): raise ValueError("truncated MIO0 literal")
                out.append(data[literal])
                literal += 1
            else:
                if pair+2 > base+plain: raise ValueError("truncated MIO0 backref")
                high, low = data[pair:pair+2]
                pair += 2
                distance = ((high & 15) << 8 | low)+1
                if distance > len(out) or len(out)+(high>>4)+3 > size:
                    raise ValueError("invalid MIO0 backref")
                count=min((high>>4)+3,limit-len(out))
                start=len(out)-distance
                if count<=distance:
                    out.extend(out[start:start+count])
                else:
                    # Overlapping LZ copies repeat the prior distance
                    # bytes. Maximum encoded copy length is 18.
                    seed=out[start:]
                    out.extend((seed*((count+distance-1)//distance))[:count])
            if len(out) == limit:
                return bytes(out)
    raise AssertionError("unreachable")


def widen(data):
    if not data or len(data) % RAW.size:
        raise ValueError("invalid N64 vertex extent")
    return b"".join(NATIVE.pack(*v) for v in RAW.iter_unpack(data))


def narrow(data):
    if not data or len(data) % NATIVE.size:
        raise ValueError("invalid native vertex extent")
    try:
        raw = b"".join(RAW.pack(*(int(x) for x in v[:3]), *v[3:]) for v in NATIVE.iter_unpack(data))
    except (ValueError, OverflowError, struct.error) as exc:
        raise ValueError("non-retail vertex representation") from exc
    if widen(raw) != data:
        raise ValueError("native vertex values/padding do not round-trip")
    return raw


# Only the explicitly reviewed native-vs-N64 donor changes are eligible.
# These are transformations, not replacement game vertex records.
VERTEX_EDITS={
    "flame_seg6_vertex_0601C000":"joined-texture-uv",
    "impact_smoke_seg6_vertex_06062A28":"joined-texture-uv",
    "mr_i_eyeball_seg6_vertex_06000000":"center-eyeball-y",
    "intro_seg7_vertex_tm":"trademark-uv",
    "vertex_ia8_char":"font-uv",
}
def generated_shadow():
    # Independent unit quad, with the half-texel offset for a 32px texture.
    # This is a generated donor primitive, not a ROM address.
    return b"".join(RAW.pack(x,0,z,0,x*512-16,z*512-16,b"\xff"*4)
                    for z in (-1,1) for x in (-1,1))

def edit_vertices(raw,kind,reverse=False):
    records=[list(x) for x in RAW.iter_unpack(raw)]
    if kind=="joined-texture-uv":
        expected=8;edits=[(i,5,992 if i<6 else 0,2016 if i<6 else 992) for i in range(4,8)]
    elif kind=="center-eyeball-y":
        expected=8;edits=[(i,1,0 if i%4<2 else 200,-100 if i%4<2 else 100) for i in range(8)]
    elif kind=="trademark-uv":
        expected=4;edits=[(i,4,544,512) for i in (1,2)]
    elif kind=="font-uv":
        expected=4;edits=[(i,4,480,512) for i in (2,3)]
    else:raise ValueError("unsupported vertex transform")
    if len(records)!=expected:raise ValueError("vertex transform extent mismatch")
    for i,field,old,new in edits:
        if reverse:old,new=new,old
        if records[i][field]!=old:raise ValueError("vertex transform field mismatch")
        records[i][field]=new
    return b"".join(RAW.pack(*r) for r in records)


def clean_source(text):
    return re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)


def conditional_variants(text,limit=64):
    """Enumerate bounded possible initializer branches; never evaluate C."""
    lines=text.splitlines(keepends=True)
    def combine(a,b):
        if len(a)*len(b)>limit:raise ValueError("too many conditional initializer variants")
        return list(dict.fromkeys(x+y for x in a for y in b))
    def directive(line):
        m=re.match(r"\s*#\s*([A-Za-z_]\w*)\b",line)
        return m[1] if m else None
    def parse(at):
        result=[""]
        while at<len(lines):
            kind=directive(lines[at])
            if kind in ("elif","else","endif"):return result,at,kind
            if kind in ("if","ifdef","ifndef"):
                options=[];has_else=False
                while True:
                    branch,at,stop=parse(at+1)
                    options.extend(branch)
                    if len(options)>limit:raise ValueError("too many conditional branches")
                    if stop=="endif":
                        if not has_else:options.append("")
                        break
                    if stop=="else" and not has_else:has_else=True
                    elif stop!="elif" or has_else:raise ValueError("invalid initializer conditional")
                result=combine(result,list(dict.fromkeys(options)))
            elif kind is not None:raise ValueError("unsupported initializer directive: "+kind)
            else:result=[x+lines[at] for x in result]
            at+=1
        return result,at,None
    out,at,stop=parse(0)
    if stop is not None or at!=len(lines):raise ValueError("unbalanced initializer conditional")
    return out


def declarations(text):
    clean = clean_source(text)
    for m in DECL.finditer(clean):
        end = re.search(r"\}\s*;", clean[m.end():])
        if end is None:
            raise ValueError("unterminated Vtx initializer: "+m["name"])
        stop = m.end()+end.end()
        body = clean[m.end():m.end()+end.start()]
        if body.count("{") != body.count("}"):
            raise ValueError("unbalanced Vtx initializer: "+m["name"])
        yield dict(start=m.start(),stop=stop,name=m["name"],local=bool(m["local"]),
                   bound=int(m["count"]) if m["count"] else None,body=body)


def numeric_initializer(decl):
    """Strict literal-only Vtx initializer, used for duplicate source variants.

    No macro or C expression is evaluated. The chosen declaration must
    reproduce the complete native reference bytes exactly.
    """
    body=decl["body"]
    token=re.compile(r"[+-]?(?:0[xX][0-9a-fA-F]+|[0-9]+)")
    rest=token.sub("",body)
    if re.search(r"[^{}\s,]",rest):return None
    try:
        nums=[int(x,16 if "x" in x.lower() else 10) for x in token.findall(body)]
        if not nums or len(nums)%10:return None
        out=bytearray()
        for i in range(0,len(nums),10):
            x,y,z,flag,s,t,r,g,b,a=nums[i:i+10]
            if not all(-32768<=p<=32767 for p in (x,y,z,s,t)) or not 0<=flag<=65535 or not all(-128<=n<=255 for n in (r,g,b,a)):return None
            out.extend(NATIVE.pack(x,y,z,flag,s,t,bytes(n&255 for n in (r,g,b,a))))
        return bytes(out)
    except (ValueError,struct.error,OverflowError):return None


def select_declaration(decls,native):
    if len(decls)==1:return decls[0]
    matching=[d for d in decls if numeric_initializer(d[2])==native]
    return matching[0] if len(matching)==1 else None


def safe_path(path):
    p = PurePosixPath(path)
    if (p.is_absolute() or str(p)!=path or ".." in p.parts or
            not p.parts or p.parts[0] not in ("levels","actors","bin") or
            not path.endswith(".c") or not re.fullmatch(r"[A-Za-z0-9_./+-]+",path)):
        raise ValueError("invalid donor source path")
    return p


def alias(path,name):
    return "__banana_vtx_"+sha((path+":"+name).encode())[:24]


def discover(donor):
    out = defaultdict(list)
    for folder in ("levels","actors","bin"):
        for p in sorted((donor/folder).rglob("*.c")):
            name=p.relative_to(donor).as_posix()
            safe_path(name)
            raw=p.read_bytes()
            text=raw.decode("utf-8")
            for row in declarations(text):
                out[row["name"]].append((name,sha(raw),row))
    return out


def validate(data, fixture=False):
    if (not isinstance(data,dict) or set(data)!={"format","donor","reference_sha256","rows","unresolved","inventory"}
            or data["format"]!=1 or data["donor"]!=DONOR or
            not isinstance(data["reference_sha256"],str) or not HEX.fullmatch(data["reference_sha256"])):
        raise ValueError("invalid vertex contract envelope")
    rows=data["rows"]
    if not isinstance(rows,list) or not 1<=len(rows)<=30000:
        raise ValueError("invalid vertex inventory")
    keys=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)-{"transform","raw_sha256","generated","lookup"}!={"path","name","local","source_sha256","alias","block","offset","count","sha256"}:
            raise ValueError("invalid vertex metadata fields")
        safe_path(r["path"])
        k=(r["path"],r["name"])
        if (k in keys or not re.fullmatch(IDENT,r["name"]) or r["alias"]!=alias(*k)
                or type(r["local"]) is not bool or
                any(not isinstance(r[h],str) or not HEX.fullmatch(r[h]) for h in ("source_sha256","sha256"))
                or any(type(r[n]) is not int for n in ("block","offset","count"))
                or not 1<=r["count"]<=65536 or not deferred.DEFERRED<=r["block"]<=ROM_SIZE-16
                or not 0<=r["offset"]<=MAX_BLOCK-r["count"]*RAW.size
                or (r["block"]==-1 and r["offset"]+r["count"]*RAW.size>ROM_SIZE)):
            raise ValueError("invalid vertex shape or provenance")
        if ("transform" in r)!=("raw_sha256" in r) or ("transform" in r and (VERTEX_EDITS.get(r["name"])!=r["transform"] or not HEX.fullmatch(r["raw_sha256"]))):
            raise ValueError("invalid reviewed vertex transform")
        if "generated" in r:
            if (r["generated"]!="shadow-quad-v1" or r["path"]!="bin/segment2.c" or r["name"]!="vertex_shadow" or not r["local"] or
                    (r["block"],r["offset"],r["count"])!=(-1,0,4) or "transform" in r or sha(widen(generated_shadow()))!=r["sha256"]):
                raise ValueError("invalid generated shadow recipe")
        deferred.validate(r,r["count"]*RAW.size,{None,VERTEX_EDITS.get(r["name"])})
        keys.add(k)
    if rows!=sorted(rows,key=lambda r:(r["path"],r["name"])) or sum(r["count"]*NATIVE.size for r in rows)>MAX_TOTAL:
        raise ValueError("unordered or oversized vertex contract")
    if not isinstance(data["unresolved"],list) or not isinstance(data["inventory"],dict):
        raise ValueError("invalid coverage metadata")
    for r in data["unresolved"]:
        if (not isinstance(r,list) or len(r)!=2 or not re.fullmatch(IDENT,r[0]) or
                r[1] not in ("ambiguous-source","ambiguous-elf","invalid-layout","unmatched-rom")):
            raise ValueError("invalid unresolved vertex identity")
    inv=data["inventory"]
    generated=sum("generated" in r for r in rows)
    if inv.get("generated",0)!=generated:raise ValueError("inconsistent generated vertex census")
    if inv.get("deferred",0)!=sum(r["block"]==deferred.DEFERRED for r in rows):
        raise ValueError("inconsistent deferred vertex census")
    if (set(inv)-{"generated","deferred"}!={"source_names","linked_names","matched","unresolved","not_linked"} or
            any(type(v) is not int or v<0 for v in inv.values()) or
            inv["matched"]!=len(rows) or inv["unresolved"]!=len(data["unresolved"]) or
            inv["linked_names"]!=inv["matched"]+inv["unresolved"] or
            inv["source_names"]!=inv["linked_names"]+inv["not_linked"]):
        raise ValueError("inconsistent vertex coverage")
    return rows


def load(path):
    return json.loads(path.read_text())


def decoded_sources(rom, donor):
    # Start with the donor's public MIO0 inventory, also discover valid
    # additional compressed blocks, e.g. untextured actor segments.
    assets=json.loads((donor/"assets.json").read_text())
    blocks=set()
    for name,value in assets.items():
        if not isinstance(value,list) or not value or not isinstance(value[-1],dict):
            if name.startswith("@"):
                continue
            raise ValueError("invalid donor asset map entry: "+name)
        pos=value[-1].get("us")
        if isinstance(pos,list) and len(pos)==2 and type(pos[0]) is int:
            blocks.add(pos[0])
    for pos in range(0,len(rom)-16,16):
        if rom[pos:pos+4]==b"MIO0":
            blocks.add(pos)
    images={}
    for b in sorted(blocks):
        try:images[b]=mio0(rom,b)
        except ValueError:
            # A scan may encounter a false magic inside a compressed block.
            # No row can refer to a block whose decoding did not succeed.
            continue
    images[-1]=rom
    return images


def export(donor, reference, rom=None, allow_host=False):
    """With no ROM, emit deferred raw recipes from a public native link."""
    source=discover(donor)
    e=Elf(reference)
    if e.bits!=64 or e.e!="<" or (not allow_host and e.data[18:20]!=b"\xb7\0"):
        raise ValueError("expected actual AArch64 reference ELF")
    symbols=defaultdict(list)
    for name,addr,size,kind,bind,idx in e.symbols():
        if name not in source or kind!=1 or not size or not 0<idx<len(e.sections):
            continue
        s=e.sections[idx]
        if s.type==SHT_PROGBITS and s.flags&SHF_ALLOC and not s.flags&SHF_EXEC and s.addr<=addr<=s.addr+s.size-size:
            symbols[name].append((bind,e.data[s.off+addr-s.addr:s.off+addr-s.addr+size]))
    images=decoded_sources(rom,donor) if rom is not None else {}
    # The exact owner's collision MIO0 block is a useful first candidate
    # for level vertices; other blocks are searched byte-for-byte too.
    from collision_recipe import load as load_collision
    owners={r[0]:r[2] for r in load_collision(Path(__file__).with_name("collision-us.inc"))}
    rows,unresolved=[],[]
    for name in sorted(symbols):
        declarations_=source[name]
        matches=symbols[name]
        if len(matches)!=1:
            unresolved.append([name,"ambiguous-elf"]);continue
        native=matches[0][1]
        selected=select_declaration(declarations_,native)
        if selected is None:
            unresolved.append([name,"ambiguous-source"]);continue
        path,source_hash,decl=selected
        if matches[0][0]!=(0 if decl["local"] else 1):
            unresolved.append([name,"ambiguous-elf"]);continue
        try:raw=narrow(native)
        except ValueError:
            unresolved.append([name,"invalid-layout"]);continue
        count=len(native)//NATIVE.size
        if decl["bound"] is not None and decl["bound"]!=count:
            unresolved.append([name,"invalid-layout"]);continue
        if rom is None:
            row=dict(path=path,name=name,local=decl["local"],source_sha256=source_hash,
                     alias=alias(path,name),block=deferred.DEFERRED,offset=0,count=count,sha256=sha(native))
            if name=="vertex_shadow" and path=="bin/segment2.c" and decl["local"] and raw==generated_shadow():
                row.update(block=-1,generated="shadow-quad-v1")
            else:
                row["lookup"]=[deferred.recipe(raw)]
                if name in VERTEX_EDITS:
                    kind=VERTEX_EDITS[name]
                    try:
                        original=edit_vertices(raw,kind,reverse=True)
                        if widen(edit_vertices(original,kind))==native:
                            row["lookup"].append(deferred.recipe(original,kind))
                    except (ValueError,struct.error):pass
            rows.append(row);continue
        prefer=owners.get(PurePosixPath(path).parts[1]) if path.startswith("levels/") else None
        order=([prefer] if prefer in images else [])+[b for b in images if b!=prefer]
        found=None
        for block in order:
            offset=images[block].find(raw)
            if offset>=0:
                found=(block,offset);break
        transform=None
        if found is None and name in VERTEX_EDITS:
            kind=VERTEX_EDITS[name]
            try:
                original=edit_vertices(raw,kind,reverse=True)
                if widen(edit_vertices(original,kind))!=native:raise ValueError("vertex edit did not round-trip")
                for block in order:
                    offset=images[block].find(original)
                    if offset>=0:
                        found=(block,offset);transform=kind;break
            except (ValueError,struct.error):pass
        generated=False
        if found is None and name=="vertex_shadow" and path=="bin/segment2.c" and decl["local"] and raw==generated_shadow():
            found=(-1,0);generated=True
        if found is None:
            unresolved.append([name,"unmatched-rom"]);continue
        row=dict(path=path,name=name,local=decl["local"],source_sha256=source_hash,
                 alias=alias(path,name),block=found[0],offset=found[1],
                 count=count,sha256=sha(native))
        if transform:row.update(transform=transform,raw_sha256=sha(original))
        if generated:row["generated"]="shadow-quad-v1"
        rows.append(row)
    rows.sort(key=lambda r:(r["path"],r["name"]))
    data=dict(format=1,donor=DONOR,reference_sha256=sha(e.data),rows=rows,unresolved=unresolved,
              inventory=dict(source_names=len(source),linked_names=len(symbols),matched=len(rows),
                             unresolved=len(unresolved),not_linked=len(source)-len(symbols)))
    generated=sum("generated" in r for r in rows)
    if generated:data["inventory"]["generated"]=generated
    count_deferred=sum(r["block"]==deferred.DEFERRED for r in rows)
    if count_deferred:data["inventory"]["deferred"]=count_deferred
    validate(data)
    return data


def materialize_rows(data,rom):
    rows=validate(data)
    ends={}
    for r in rows:
        if r["block"]>=0:
            ends[r["block"]]=max(ends.get(r["block"],0),r["offset"]+r["count"]*RAW.size)
    images={b:mio0(rom,b,n) for b,n in ends.items()}
    images[-1]=rom
    def decode(r,raw,kind):
        return widen(edit_vertices(raw,kind) if kind is not None else raw)
    late=deferred.resolve(rows,rom,lambda r:r["count"]*RAW.size,decode)
    for r in rows:
        if r["block"]==deferred.DEFERRED:
            yield r,late[r["alias"]];continue
        raw=generated_shadow() if "generated" in r else images[r["block"]][r["offset"]:r["offset"]+r["count"]*RAW.size]
        if "transform" in r:
            if sha(raw)!=r["raw_sha256"]:raise ValueError("vertex transform original digest mismatch: "+r["name"])
            raw=edit_vertices(raw,r["transform"])
        native=widen(raw)
        if len(native)!=r["count"]*NATIVE.size or sha(native)!=r["sha256"]:
            raise ValueError("vertex reconstruction parity failed: "+r["name"])
        yield r,native


def bundle(data,rom):
    return MAGIC+b"".join(native for _,native in materialize_rows(data,rom))


def c_reservation(r):
    name, tag, count=r["name"],r["alias"],r["count"]
    size=count*NATIVE.size
    lines=[f'.pushsection {SECTION},"aw",%nobits',".balign 8",
           f'.{"local" if r["local"] else "global"} {name}',f".type {name},%object",
           f".global {tag}",f".hidden {tag}",f".type {tag},%object",
           name+":",tag+":",f".zero {size}",f".size {name},{size}",f".size {tag},{size}",".popsection"]
    return (f"extern const Vtx {name}[{count}];\n"
            f"_Static_assert(sizeof(Vtx)==24 && __alignof__(Vtx)==8, \"Vtx ABI changed\");\n"
            f"__asm__({json.dumps(chr(10).join(lines)+chr(10))});\n")


def rewrite(text,path,rows):
    wanted={r["name"]:r for r in rows}
    by_name=defaultdict(list)
    for d in declarations(text):
        if d["name"] in wanted:by_name[d["name"]].append(d)
    replacements=[]
    for name,r in wanted.items():
        ds=by_name[name]
        if len(ds)>1:
            ds=[d for d in ds if (value:=numeric_initializer(d)) is not None and sha(value)==r["sha256"]]
        if len(ds)!=1:raise ValueError("missing/ambiguous source vertex declaration: "+path+":"+name)
        d=ds[0]
        if d["local"]!=r["local"] or (d["bound"] is not None and d["bound"]!=r["count"]):
            raise ValueError("source vertex declaration changed: "+name)
        replacements.append((d["start"],d["stop"],c_reservation(r)))
    for start,stop,value in sorted(replacements,reverse=True):
        text=text[:start]+value+text[stop:]
    return text


def emit_header(rows):
    return "".join(f'VERTEX({r["alias"]}, {r["count"]*NATIVE.size}, "{r["sha256"]}")\n' for r in rows)


def stage(donor,data):
    rows=validate(data)
    by_path=defaultdict(list)
    for r in rows:by_path[r["path"]].append(r)
    changes={}
    for path,items in by_path.items():
        p=donor/path
        raw=p.read_bytes()
        if any(sha(raw)!=r["source_sha256"] for r in items):
            raise ValueError("pinned donor changed: "+path)
        changes[p]=rewrite(raw.decode("utf-8"),path,items)
    # Explicit opt-in; the existing tested private build is unaffected.
    make=donor/"Makefile"
    text=make.read_text()
    anchor="BACKEND_LDFLAGS :=\n"
    if text.count(anchor)!=1:raise ValueError("donor Makefile changed")
    changes[make]=text.replace(anchor,anchor+
        "\nifeq ($(BANANA_ROM_VERTICES),1)\n"
        "  BACKEND_CFLAGS += -DBANANA_ROM_VERTICES=1\n"
        "  BACKEND_LDFLAGS += -Wl,-T,src/extras/banana_vertices.ld\n"
        "endif\n",1)
    root=Path(__file__).resolve().parent
    extras=donor/"src/extras"
    changes[extras/"banana-vertices.inc"]=emit_header(rows)
    changes[extras/"banana_vertices.ld"]=(root/"banana_vertices.ld").read_text()
    changes[extras/"banana_vertices.c"]=(root.parent/"src/banana_vertices.c").read_text()
    changes[extras/"banana_sha256.h"]=(root.parent/"src/banana_sha256.h").read_text()
    for path,content in changes.items():path.write_text(content)
    print("Materialized",len(rows),"verified vertex reservations; no ROM input")


def verify(elf,data, allow_host=False):
    rows=validate(data)
    e=Elf(elf)
    if e.bits!=64 or e.e!="<" or (not allow_host and e.data[18:20]!=b"\xb7\0"):
        raise ValueError("wrong target ELF")
    sections=[s for s in e.sections if s.name==SECTION]
    if len(sections)!=1:raise ValueError("missing vertex NOBITS section")
    s=sections[0]
    if (s.type!=SHT_NOBITS or s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)!=SHF_ALLOC|SHF_WRITE
            or s.addr%4096 or s.size%4096):
        raise ValueError("vertex region not isolated writable NOBITS")
    phoff,=struct.unpack_from("<Q",e.data,32)
    entsize,n=struct.unpack_from("<HH",e.data,54)
    segments=[struct.unpack_from("<II6Q",e.data,phoff+i*entsize) for i in range(n)]
    end=s.addr+s.size
    if any(s.addr<p[3]+p[5] and p[3]<end for p in segments if p[0]==1 and p[5]):
        raise ValueError("vertex region overlaps file bytes")
    if not any(p[0]==1 and p[1]==6 and p[3]<=s.addr<end<=p[3]+p[6] for p in segments):
        raise ValueError("vertex region not in non-executable RW LOAD")
    if any(p[0]==0x6474e552 and s.addr<p[3]+p[6] and p[3]<end for p in segments):
        raise ValueError("vertex region overlaps GNU RELRO")
    syms=defaultdict(list)
    for name,addr,size,kind,bind,idx in e.symbols():
        if idx==s.idx and kind==1:syms[name].append((addr,size,bind))
    spans=[]
    for r in rows:
        size=r["count"]*NATIVE.size
        matches=syms.get(r["alias"],[])
        if len(matches)!=1:raise ValueError("missing/ambiguous reservation: "+r["name"])
        addr,extent,bind=matches[0]
        if extent!=size or bind not in (0,1) or addr%8 or not s.addr<=addr<addr+size<=end:
            raise ValueError("reservation ABI mismatch: %s (extent %d/%d, binding %d, alignment %d, section bounds %s)"%(r["name"],extent,size,bind,addr%8,s.addr<=addr<addr+size<=end))
        if (addr,size,0 if r["local"] else 1) not in syms.get(r["name"],[]):
            raise ValueError("original symbol not preserved: "+r["name"])
        spans.append((addr,addr+size))
    spans.sort()
    if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):
        raise ValueError("overlapping vertex spans")
    for sec in e.sections:
        if sec.type not in (4,9):continue
        width=24 if sec.type==4 else 16
        for off in range(sec.off,sec.off+sec.size,sec.entsize or width):
            address,=struct.unpack_from("<Q",e.data,off)
            if s.addr<=address<end:raise ValueError("relocation writes into restored vertices")
    print("Verified",len(rows),"vertex symbols,",sum(r["count"]*NATIVE.size for r in rows),"bytes; NOBITS and original bindings preserved")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    e=sub.add_parser("export");e.add_argument("--donor",type=Path,required=True);e.add_argument("--elf",type=Path,required=True)
    e.add_argument("--rom",type=Path,required=True);e.add_argument("--out",type=Path,required=True)
    e=sub.add_parser("export-deferred");e.add_argument("--donor",type=Path,required=True);e.add_argument("--elf",type=Path,required=True);e.add_argument("--out",type=Path,required=True)
    s=sub.add_parser("stage");s.add_argument("--donor",type=Path,required=True);s.add_argument("--contract",type=Path,required=True)
    v=sub.add_parser("verify");v.add_argument("--elf",type=Path,required=True);v.add_argument("--contract",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode in ("export","export-deferred"):
            rom=checked_rom(a.rom) if a.mode=="export" else None
            data=export(a.donor,a.elf,rom)
            if rom is not None:
                for _ in materialize_rows(data,rom):pass
            else:print("DEFERRED: native vertex hashes only; ROM matching at first boot")
            with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("Vertex provenance:",json.dumps(data["inventory"],sort_keys=True))
        elif a.mode=="stage":stage(a.donor,load(a.contract))
        else:verify(a.elf,load(a.contract))
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        p.exit(1,"Vertex contract rejected: "+str(exc)+"\n")


if __name__=="__main__":main()
