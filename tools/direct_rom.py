#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Externalize independently audited, exact pointer-free native objects.

Match complete compiled input sections by name, size and native SHA-256;
reject shared sections and relocations. Keep original ELF symbols and all
incoming references. Read-only and mutable storage remain separate.
The recipe records locations and digests only, not game bytes.
"""
import argparse
from collections import defaultdict,Counter
import hashlib,json
from pathlib import Path
import re,struct,subprocess,tempfile

from elfmini import Elf,SHT_PROGBITS,SHT_NOBITS,SHT_REL,SHT_RELA,SHF_ALLOC,SHF_WRITE,SHF_EXEC
import deferred_lookup as late
import goddard_rom as gd
DONOR="7ac5fa9c0e4b8dd4c42b06a08d32549da887e722"
MAGIC=b"SM64DIR1"
HEX=re.compile("[0-9a-f]{64}")
IDENT=re.compile("[A-Za-z_][A-Za-z0-9_]*")
MAX=32*1024*1024
SECTIONS=(".banana_direct_ro",".banana_direct_rw")
TEXT_NAME=re.compile(r"(?:dialog_text_DIALOG_[0-9]{3}|seg2_course_name_table_[A-Za-z0-9_]+|act_name_[A-Za-z0-9_]+|extra_text_[A-Za-z0-9_]+)")
DIALOG_FIX="dialog_text_DIALOG_161"
# Reviewed pointer-free tables. For Goddard, additionally require a
# matching scalar declaration in the pinned public source directory.
NUMERIC_TABLES={
    "gSineTable":4,"gCosineTable":4,"gArctanTable":2,
    "gAudioCosineTable":2,"gPitchBendFrequencyScale":4,"gNoteFrequencies":4,
    "gDefaultShortNoteVelocityTable":1,"gDefaultShortNoteDurationTable":1,
    "gVibratoCurve":1,"gHeadsetPanQuantization":2,
    "gHeadsetPanVolume":4,"gStereoPanVolume":4,"gDefaultPanVolume":4,
    **{f"gVolRamping{side}{n}":4 for side in ("Lhs","Rhs") for n in (128,136,144)},
    **{f"s{kind}Wave{suffix}":2 for kind in ("Sine","Square","Triangle","Sawtooth") for suffix in ("","s")},
}
# Whole-symbol hits from the offline USA audit, reviewed against the pinned
# donor declarations. Movtex, Trajectory, Vec3s and all three fields of
# BowserTiltPlatformInfo are s16; the dance table is u8 and menu sounds u32.
# Store names, element widths and native extents only, never retail values.
REVIEWED_RESIDUAL_TABLES={
    "ttc_movtex_tris_big_surface_treadmill":(2,196),
    "ttc_movtex_tris_small_surface_treadmill":(2,196),
    "ttm_movtex_tris_puddle_waterfall":(2,84),
    "ttm_movtex_tris_end_waterfall":(2,64),
    "ttm_movtex_tris_begin_waterfall":(2,64),
    "ssl_movtex_tris_sides_quicksand":(2,246),
    "ssl_movtex_tris_pyramid_corners_quicksand":(2,262),
    "ssl_movtex_tris_pyramid_quicksand":(2,198),
    "ssl_movtex_tris_pyramid_sand_pathway_floor":(2,84),
    "ssl_movtex_tris_pyramid_sand_pathway_side":(2,66),
    "ssl_movtex_tris_pyramid_sand_pathway_front":(2,86),
    "castle_grounds_movtex_tris_waterfall":(2,152),
    "cotmc_movtex_tris_water":(2,144),
    "lll_movtex_tris_lavafall_volcano":(2,166),
    "sDonutPlatformPositions":(2,186),
    "sMantaRayTraj":(2,66),
    "sCageUkikiPath":(2,90),
    "sBowsertiltPlatformData":(2,72),
    "sDanceCutsceneIndexTable":(1,108),
    "sMenuSoundsExtra":(4,144),
}
# The remaining 15 whole-symbol matches: declarations checked against the
# pinned donor, including RenderModeContainer (u32), MusicDynamic (six
# 16-bit fields), and the nine ending spline points with zero byte fields.
REVIEWED_RESIDUAL_TABLES.update({
    "resample_table":(2,512),
    "sLevelAcousticReaches":(2,78),
    "renderModeTable_2Cycle":(4,64),
    "renderModeTable_1Cycle":(4,64),
    "gEndWavingPos":(2,72),
    "sBooHitRotations":(2,64),
    "ssl_movtex_tris_quicksand_pit":(2,132),
    "ssl_movtex_tris_pyramid_quicksand_pit":(2,132),
    "sTHITinyMetalBallTraj":(2,74),
    "sTHIHugeMetalBallTraj":(2,82),
    "Debug0":(1,88),
    "D_801A81D4":(4,100),
    "sMusicDynamics":(2,96),
    "sJumboStarKeyframes":(2,216),
    "gLevelSelectStageNames":(1,608),
})
NUMERIC_TABLES.update({name:width for name,(width,_) in REVIEWED_RESIDUAL_TABLES.items()})
GODDARD_SCALAR=re.compile(r"(?:animdata_[A-Za-z0-9_]+|anim_mario_[A-Za-z0-9_]+_[0-9]+|verts_mario_[A-Za-z0-9_]+|facedata_mario_[A-Za-z0-9_]+|mario_Face_(?:VtxData|FaceData))\Z")
def numeric_width(name):
    return NUMERIC_TABLES.get(name,2 if GODDARD_SCALAR.fullmatch(name) else None)

def numeric_sources(donor):
    widths=dict(NUMERIC_TABLES)
    for path in sorted((donor/"src/goddard/dynlists").glob("*.c")):
        for match in re.finditer(r"(?m)^\s*(?:static\s+)?(?:const\s+)?(?:s16|u16)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[[^\]]*\](?:\s*\[[^\]]*\])*\s*=",path.read_text()):
            name=match[1]
            if GODDARD_SCALAR.fullmatch(name):
                need(name not in widths,"duplicate reviewed numeric source: "+name)
                widths[name]=2
    return widths

def numeric_mode(width):
    return {1:"raw",2:"swap16",4:"swap32"}[width]

def need(ok,message):
    if not ok:raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def alias(name):
    return "__banana_direct_"+sha(name.encode())[:24]

def transform(data,mode):
    width={"raw":1,"swap16":2,"swap32":4}[mode]
    need(len(data)%width==0,"wrong scalar extent")
    return data if width==1 else b"".join(data[i:i+width][::-1] for i in range(0,len(data),width))

def validate(data):
    need(isinstance(data,dict) and set(data)=={"format","donor","reference_sha256","rows","unresolved","inventory"} and data["format"]==1 and data["donor"]==DONOR and HEX.fullmatch(data["reference_sha256"]),"bad direct contract")
    rows=data["rows"];names=set();total=0
    need(isinstance(rows,list) and 0<len(rows)<=5000,"bad direct row count")
    for r in rows:
        if r.get("name") in gd.FILES:
            gd.validate_row(r)
            need(r["name"] not in names,"duplicate Goddard identity")
            names.add(r["name"]);total+=r["size"];continue
        deferred=r.get("block")==late.DEFERRED
        fields={"name","alias","size","mutable","block","offset","sha256"}
        if deferred:
            fields.add("lookup")
            if r.get("name")==DIALOG_FIX:fields.add("edit")
        else:fields.update(("transform","raw_sha256"))
        need(set(r)==fields,"bad direct row fields")
        name=r["name"];n=r["size"]
        need(IDENT.fullmatch(name) and name not in names and r["alias"]==alias(name) and type(r["mutable"]) is bool,"bad direct identity")
        if name in REVIEWED_RESIDUAL_TABLES:
            need(n==REVIEWED_RESIDUAL_TABLES[name][1],"reviewed residual table extent changed: "+name)
        if deferred:
            width=numeric_width(name)
            text=TEXT_NAME.fullmatch(name)
            need((text is not None or width is not None) and (not text or not r["mutable"]) and type(n) is int and 1<=n<=MAX and (width is None or n%width==0) and type(r["block"]) is int and type(r["offset"]) is int and HEX.fullmatch(r["sha256"]),"bad deferred scalar object")
            kinds={numeric_mode(width)} if width is not None else {"raw"}
            if name==DIALOG_FIX:
                edit=r["edit"]
                need(isinstance(edit,list) and len(edit)==3 and type(edit[0]) is int and 0<=edit[0]<n and edit[1:]==[0x37,0x36],"invalid reviewed dialog correction")
                kinds.add("dialog161-letter")
            late.validate(r,n,kinds)
        else:
            need(type(n) is int and (16 if name.startswith("dialog_text_DIALOG_") and r["transform"]=="raw" else 64)<=n<=MAX and type(r["block"]) is int and -1<=r["block"]<=8388592 and type(r["offset"]) is int and 0<=r["offset"]<=MAX-n and (r["block"]!=-1 or r["offset"]+n<=8388608),"bad direct extent")
            need(r["transform"] in ("raw","swap16","swap32") and all(HEX.fullmatch(r[k]) for k in ("sha256","raw_sha256")),"bad direct hash/transform")
        names.add(name);total+=n
    need(total<=MAX and rows==sorted(rows,key=lambda x:x["name"]),"unordered or oversized direct data")
    need(isinstance(data["unresolved"],list) and all(isinstance(x,list) and len(x)==2 and IDENT.fullmatch(x[0]) and isinstance(x[1],str) for x in data["unresolved"]),"bad unresolved direct rows")
    need(data["inventory"]==census(rows,data["unresolved"]),"bad direct inventory")
    return rows

def census(rows,unresolved):
    out=dict(matched=len(rows),bytes=sum(r["size"] for r in rows),mutable=sum(r["mutable"] for r in rows),unresolved=len(unresolved))
    deferred=sum(r["block"]==late.DEFERRED for r in rows)
    if deferred:out["deferred"]=deferred
    goddard=sum(r["name"] in gd.FILES for r in rows)
    if goddard:out["goddard_commands"]=goddard
    return out

def dialog161_original(donor,native):
    # Reviewed public source delta: the third physical line changes a
    # single letter. The US charmap's preceding 10 glyphs have no
    # multichar entries. Authenticate that exact compiled prefix and
    # retain all remaining native bytes, rather than rerun textconv
    # outside its build preprocessing context.
    text=(donor/"text/us/dialogs.h").read_text()
    match=re.search(r"(?ms)^DEFINE_DIALOG\(DIALOG_161,.*?(?=^DEFINE_DIALOG\(|\Z)",text)
    need(match is not None,"missing reviewed dialogue declaration")
    literal=re.search(r'(?s)_\(".*?"\)',match[0])
    need(literal is not None and len(literal[0].splitlines())>3 and literal[0].splitlines()[2].startswith("Is "),"reviewed dialogue source changed")
    prefix=bytes.fromhex("16 24 35 2c 32 f2 f2 f2 fe 12 36")
    need(native.startswith(prefix),"reviewed dialogue native prefix mismatch")
    off=len(prefix)-1
    return native[:off]+b"\x37"+native[off+1:],[off,0x37,0x36]

def check_scalar_layout(name,data):
    # CutsceneSplinePoint is {s8 index,u8 speed,s16 point[3]}. Only this
    # exact reviewed path has zero index and speed on all nine points;
    # swapping those two zero bytes is therefore equivalent to preserving
    # them. Reject any future changed header, rather than guessing the ABI.
    if name=="gEndWavingPos":
        need(len(data)==72 and all(data[i:i+2]==bytes(2) for i in range(0,72,8)),
             "unexpected ending spline byte fields")


def deferred_decode(row,raw,kind):
    if kind in ("raw","swap16","swap32"):
        width=numeric_width(row["name"])
        need(kind==(numeric_mode(width) if width is not None else "raw"),"unexpected scalar transform")
        native=transform(raw,kind)
        check_scalar_layout(row["name"],native)
        return native
    need(kind=="dialog161-letter" and row["name"]==DIALOG_FIX,"unknown deferred text transformation")
    off,old,new=row["edit"]
    need(raw[off]==old,"reviewed original dialog letter mismatch")
    return raw[:off]+bytes([new])+raw[off+1:]

def export_deferred(donor,elf,allow_host=False):
    # Only explicitly reviewed US encoded-text families. Public native
    # source data is a build-only intermediate, never packaged.
    e=Elf(elf)
    need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"expected native AArch64 reference")
    symbols=defaultdict(list)
    widths=numeric_sources(donor)
    for name,addr,n,kind,bind,idx in e.symbols():
        if kind!=1 or not n or (not TEXT_NAME.fullmatch(name) and name not in widths) or not 0<idx<len(e.sections):continue
        sec=e.sections[idx]
        flags=sec.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)
        if sec.type==SHT_PROGBITS and flags in (SHF_ALLOC,SHF_ALLOC|SHF_WRITE):
            need(sec.addr<=addr<=sec.addr+sec.size-n,"scalar object outside reference section")
            need(not TEXT_NAME.fullmatch(name) or flags==SHF_ALLOC,"unexpected mutable text array")
            symbols[name].append((e.data[sec.off+addr-sec.addr:sec.off+addr-sec.addr+n],bool(flags&SHF_WRITE)))
    rows=[];unresolved=[]
    for name,values in sorted(symbols.items()):
        if len(values)!=1:
            unresolved.append([name,"ambiguous linked text object"]);continue
        native,mutable=values[0]
        check_scalar_layout(name,native)
        mode=numeric_mode(widths[name]) if name in widths else "raw"
        row=dict(name=name,alias=alias(name),size=len(native),mutable=mutable,
                 block=late.DEFERRED,offset=0,sha256=sha(native),lookup=[late.recipe(transform(native,mode),mode)])
        if name==DIALOG_FIX:
            original,edit=dialog161_original(donor,native)
            row["edit"]=edit;row["lookup"].append(late.recipe(original,"dialog161-letter"))
        rows.append(row)
    if not allow_host:
        expected={"dialog_text_DIALOG_%03d"%i for i in range(170)}
        need(expected<=set(symbols),"incomplete pinned US dialogue inventory")
        need({"gSineTable","gArctanTable"}<=set(symbols),"incomplete math table inventory")
        need(set(REVIEWED_RESIDUAL_TABLES)<=set(symbols),"missing reviewed residual scalar table")
        need(all(name in symbols for name in widths if GODDARD_SCALAR.fullmatch(name)),"reviewed Goddard scalar not linked")
    rows.extend(gd.export(donor,e,required=not allow_host))
    rows.sort(key=lambda r:r["name"])
    out=dict(format=1,donor=DONOR,reference_sha256=sha(e.data),rows=rows,unresolved=unresolved,inventory=census(rows,unresolved))
    validate(out);return out

def export(report,rom,donor):
    import vertex_rom as v
    need(report["status"]=="review-required-not-release-clearance" and report["format"]==1,"expected linked audit report")
    images=v.decoded_sources(rom,donor)
    names=Counter(x["name"] for x in report["objects"])
    rows=[];unresolved=[]
    for hit in report["direct_rom_matches"]:
        name=hit["name"];m=hit["match"];size=hit["size"]
        if not IDENT.fullmatch(name):continue
        if names[name]!=1 or hit["section"] not in (".rodata",".data"):
            unresolved.append([name,"not a unique ordinary data object"]);continue
        raw=images[m["block"]][m["offset"]:m["offset"]+size]
        need(len(raw)==size and sha(transform(raw,m["transform"]))==hit["sha256"],"audit-to-recipe digest mismatch: "+name)
        rows.append(dict(name=name,alias=alias(name),size=size,mutable=hit["section"]==".data",block=m["block"],offset=m["offset"],transform=m["transform"],sha256=hit["sha256"],raw_sha256=sha(raw)))
    rows.sort(key=lambda r:r["name"]);unresolved.sort()
    out=dict(format=1,donor=DONOR,reference_sha256=report["elf_sha256"],rows=rows,unresolved=unresolved,inventory=census(rows,unresolved))
    validate(out);return out

def bundle(data,rom,*,diagnostic=False):
    import vertex_rom as v
    rows=validate(data);ends={}
    for r in rows:
        if r["block"]>=0:ends[r["block"]]=max(ends.get(r["block"],0),r["offset"]+r["size"])
    images={b:v.mio0(rom,b,n) for b,n in ends.items()};images[-1]=rom
    out=bytearray(MAGIC)
    goddard=[r for r in rows if r["name"] in gd.FILES]
    deferred=late.resolve([r for r in rows if r["name"] not in gd.FILES],rom,lambda r:r["size"],deferred_decode,
                          allow_missing=diagnostic)
    if goddard:
        deferred.update(gd.dc.resolve(goddard,rom,gd.decode,4,allow_missing=diagnostic))
    if diagnostic:
        missing=[r["name"] for r in rows if r["block"]==late.DEFERRED and r["alias"] not in deferred]
        if missing:raise late.MissingROMAssets("deferred direct ROM match missing",missing)
    for r in rows:
        if r["block"]==late.DEFERRED:
            out.extend(deferred[r["alias"]]);continue
        raw=images[r["block"]][r["offset"]:r["offset"]+r["size"]]
        need(len(raw)==r["size"] and sha(raw)==r["raw_sha256"],"direct raw digest mismatch: "+r["name"])
        native=transform(raw,r["transform"])
        need(sha(native)==r["sha256"],"direct native digest mismatch: "+r["name"])
        out.extend(native)
    return bytes(out)

def candidates(objects,rows):
    wanted={r["name"]:r for r in rows};found=defaultdict(list)
    for obj in objects:
        e=Elf(obj)
        if struct.unpack_from(e.e+"H",e.data,16)[0]!=1:continue
        syms=e.symbols()
        for name,addr,size,kind,bind,idx in syms:
            if kind!=1 or name not in wanted or not 0<idx<len(e.sections):continue
            r=wanted[name];s=e.sections[idx]
            if size!=r["size"] or addr!=0 or s.size!=size or s.type!=SHT_PROGBITS:continue
            flags=s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)
            if flags!=(SHF_ALLOC|(SHF_WRITE if r["mutable"] else 0)):continue
            if s.name!=((".data." if r["mutable"] else ".rodata.")+name):continue
            if sum(1 for sym in syms if sym[3]==1 and sym[5]==idx and sym[2])!=1:continue
            if any(t.type in (SHT_REL,SHT_RELA) and t.info==idx and t.size for t in e.sections):continue
            if sha(e.section_bytes(s))!=r["sha256"]:continue
            align=s.alignment or 1
            need(align<=4096 and align&(align-1)==0,"unsupported direct input alignment")
            found[name].append((obj,s.name,align,bind))
    return found

def script(rows,selected):
    out=["SECTIONS {"]
    for mutable,section in zip((False,True),SECTIONS):
        out.extend([f"  {section} (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE)) {{",f"    {section.replace('.','__',1)}_start = .;"])
        for r in rows:
            if r["mutable"]!=mutable:continue
            tag=r["alias"];_,_,alignment,_=selected[r["name"]]
            out.extend([f"    . = ALIGN({alignment});",f"    HIDDEN({tag} = .);",f"    KEEP(*({section}.{tag}))"])
        out.extend(["    . = ALIGN(CONSTANT(MAXPAGESIZE));",f"    {section.replace('.','__',1)}_end = .;","  }"])
    out.extend(["}","INSERT AFTER .bss;"])
    return "\n".join(out)+"\n"

def verify(elf,data,allow_host=False):
    rows=validate(data);e=Elf(elf)
    need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"wrong direct ELF")
    phoff,=struct.unpack_from("<Q",e.data,32);size,n=struct.unpack_from("<HH",e.data,54)
    segs=[struct.unpack_from("<II6Q",e.data,phoff+i*size) for i in range(n)]
    symbols=defaultdict(list)
    for name,addr,n,kind,bind,idx in e.symbols():symbols[name].append((addr,n,kind,bind,idx))
    for mutable,section in zip((False,True),SECTIONS):
        rs=[r for r in rows if r["mutable"]==mutable]
        if not rs:continue
        secs=[s for s in e.sections if s.name==section]
        need(len(secs)==1,"missing direct reservation section: "+section)
        s=secs[0];end=s.addr+s.size
        need(s.type==SHT_NOBITS and s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)==SHF_ALLOC|SHF_WRITE and s.addr%4096==s.size%4096==0,"direct section not page-isolated NOBITS")
        need(not any(s.addr<p[3]+p[5] and p[3]<end for p in segs if p[0]==1 and p[5]) and any(p[0]==1 and p[1]==6 and p[3]<=s.addr<end<=p[3]+p[6] for p in segs) and not any(p[0]==0x6474e552 and s.addr<p[3]+p[6] and p[3]<end for p in segs),"direct section not isolated RW memory")
        spans=[]
        for r in rs:
            tags=symbols[r["alias"]];original=symbols[r["name"]]
            need(len(tags)==len(original)==1,"ambiguous final direct symbol: "+r["name"])
            addr,n,kind,bind,idx=original[0]
            need(kind==1 and n==r["size"] and idx==s.idx and s.addr<=addr<addr+n<=end and tags[0][0]==addr,"direct final binding mismatch: "+r["name"])
            spans.append((addr,addr+n))
        spans.sort();need(not any(a[1]>b[0] for a,b in zip(spans,spans[1:])),"overlapping direct reservations")
        for sec in e.sections:
            if sec.type not in (SHT_REL,SHT_RELA):continue
            width=24 if sec.type==SHT_RELA else 16
            for off in range(sec.off,sec.off+sec.size,sec.entsize or width):
                addr,=struct.unpack_from("<Q",e.data,off)
                need(not s.addr<=addr<end,"dynamic relocation into direct reservation")
    gd.verify_fixups(e,[r for r in rows if r["name"] in gd.FILES])
    print("Verified",len(rows),"direct ROM data reservations,",sum(r["size"] for r in rows),"bytes; original symbols and mutability retained")

def link(command,objcopy,data,allow_host=False):
    rows=validate(data)
    need(command and command.count("-o")==1,"expected explicit linker output")
    output=Path(command[command.index("-o")+1])
    objects=[Path(x) for x in command if x.endswith(".o") and Path(x).is_file()]
    found=candidates(objects,rows)
    missing=[r["name"] for r in rows if len(found[r["name"]])!=1]
    need(not missing,"direct input sections missing or ambiguous (%d): %s"%(len(missing),", ".join(missing[:40])))
    selected={name:values[0] for name,values in found.items()}
    byobj=defaultdict(list)
    for r in rows:byobj[selected[r["name"]][0]].append(r)
    with tempfile.TemporaryDirectory(dir=output.parent,prefix="direct-link-") as td:
        root=Path(td);rewritten=command[:]
        for i,(obj,rs) in enumerate(sorted(byobj.items(),key=lambda x:str(x[0]))):
            dst=root/("%04d.o"%i);switches=[]
            for r in rs:
                old=selected[r["name"]][1]
                new=SECTIONS[r["mutable"]]+"."+r["alias"]
                switches.append("--rename-section="+old+"="+new+",alloc,data")
            subprocess.run([objcopy,*switches,str(obj),str(dst)],check=True)
            # Do not trust objcopy to preserve unrelated symbols implicitly.
            original=Elf(obj);changed=Elf(dst)
            before={(n,a,z,k,b) for n,a,z,k,b,_ in original.symbols() if k in (1,2)}
            after={(n,a,z,k,b) for n,a,z,k,b,_ in changed.symbols() if k in (1,2)}
            need(before==after,"objcopy changed original object/function symbols")
            rewritten[rewritten.index(str(obj))]=str(dst)
        ld=root/"direct.ld";ld.write_text(script(rows,selected))
        subprocess.run(rewritten+["-Wl,-T,"+str(ld)],check=True)
        verify(output,data,allow_host=allow_host)

def stage(donor,data):
    rows=validate(data);root=Path(__file__).resolve().parent;extras=donor/"src/extras"
    make=donor/"Makefile";m=make.read_text()
    anchor='src/extras/link_collision.py --objcopy "$(OBJCOPY)" --build "$(BUILD_DIR)" --output "$@" --'
    need(m.count(anchor)==1,"pinned collision link command changed")
    # The existing collision wrapper invokes this second wrapper with its
    # temporary object replacements and final output argument.
    m=m.replace(anchor,anchor+' $(PYTHON) -B src/extras/direct_rom.py link --objcopy "$(OBJCOPY)" --contract src/extras/direct-us.json --')
    m+='\n# Direct ROM data: exact section identity is required at the final link.\nCFLAGS += -fdata-sections -DBANANA_ROM_DIRECT=1\n$(EXE): src/extras/direct_rom.py src/extras/direct-us.json src/extras/elfmini.py\n'
    # Audio and math tables can be used before setup_game_memory.
    pc=donor/"src/pc/pc_main.c";p=pc.read_text()
    anchor_pc="void main_func(void) {"
    need(p.count(anchor_pc)==1,"pinned PC main changed")
    p=p.replace(anchor_pc,anchor_pc+'\n#ifdef BANANA_ROM_DIRECT\n    extern void banana_rom_direct_init(void);\n    banana_rom_direct_init();\n#endif')
    # CLI help accesses the stage-name table before main_func. Restore the
    # authenticated data at Linux entry, while the existing main_func call
    # remains a safe idempotent fallback for other platform entry points.
    if any(r["name"]=="gLevelSelectStageNames" for r in rows):
        anchor_main="int main(int argc, char *argv[]) {"
        need(p.count(anchor_main)==1,"pinned command-line entry changed")
        p=p.replace(anchor_main,anchor_main+'\n#ifdef BANANA_ROM_DIRECT\n    extern void banana_rom_direct_init(void);\n    banana_rom_direct_init();\n#endif',1)
    goddard=[r for r in rows if r["name"] in gd.FILES]
    if goddard:
        p=p.replace("    banana_rom_direct_init();","    banana_rom_direct_init();\n    extern void banana_rom_goddard_fixups(void);\n    banana_rom_goddard_fixups();",1)
        gd.stage(donor,goddard)
    files={make:m,pc:p,extras/"direct_rom.py":Path(__file__).read_text(),extras/"elfmini.py":(root/"elfmini.py").read_text(),extras/"anchor_scan.py":(root/"anchor_scan.py").read_text(),extras/"deferred_lookup.py":(root/"deferred_lookup.py").read_text(),extras/"deferred_commands.py":(root/"deferred_commands.py").read_text(),extras/"goddard_rom.py":(root/"goddard_rom.py").read_text(),extras/"direct-us.json":json.dumps(data,sort_keys=True,separators=(",",":"))+"\n",extras/"banana_direct.c":(root.parent/"src/banana_direct.c").read_text(),extras/"banana-direct.inc":"".join('DIRECT(%s, %d, %d, "%s")\n'%(r["alias"],r["size"],r["mutable"],r["sha256"]) for r in rows)}
    for path,text in files.items():path.write_text(text)
    print("PASS: staged direct data recipes",len(rows))

def load(path):
    return json.loads(path.read_text())

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="mode",required=True)
    e=sub.add_parser("export");e.add_argument("--audit",type=Path,required=True);e.add_argument("--rom",type=Path,required=True);e.add_argument("--donor",type=Path,required=True);e.add_argument("--out",type=Path,required=True)
    d=sub.add_parser("export-deferred");d.add_argument("--donor",type=Path,required=True);d.add_argument("--elf",type=Path,required=True);d.add_argument("--out",type=Path,required=True)
    s=sub.add_parser("stage");s.add_argument("--donor",type=Path,required=True);s.add_argument("--contract",type=Path,required=True)
    l=sub.add_parser("link");l.add_argument("--objcopy",required=True);l.add_argument("--contract",type=Path,required=True);l.add_argument("command",nargs=argparse.REMAINDER)
    c=sub.add_parser("verify");c.add_argument("--elf",type=Path,required=True);c.add_argument("--contract",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode=="export":
            import vertex_rom as v
            rom=v.checked_rom(a.rom);data=export(load(a.audit),rom,a.donor);bundle(data,rom)
            with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("DIRECT_CENSUS",json.dumps(data["inventory"],sort_keys=True))
        elif a.mode=="export-deferred":
            data=export_deferred(a.donor,a.elf)
            with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("DIRECT_DEFERRED_TEXT_CENSUS",json.dumps(data["inventory"],sort_keys=True))
        elif a.mode=="stage":stage(a.donor,load(a.contract))
        elif a.mode=="link":
            need(a.command and a.command[0]=="--","expected link command separator")
            link(a.command[1:],a.objcopy,load(a.contract))
        else:verify(a.elf,load(a.contract))
    except (ValueError,OSError,KeyError,TypeError,struct.error,subprocess.CalledProcessError) as exc:p.exit(1,"Direct ROM stage rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
