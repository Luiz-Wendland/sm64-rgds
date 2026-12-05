#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact RGBA reconstruction for extra donor images when possible.

Only the developer export uses Pillow and the pinned donor PNGs. A recipe
contains format, dimensions, ROM address and two digests, never image pixels.
Unknown/custom pixels must be supplied by an authorized local source.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import re

import texture_rom as tex
import vertex_rom as v
import deferred_lookup as late
from elfmini import Elf, SHF_ALLOC, SHT_NOBITS

NAME="source-png-us.json"
LEVEL5={i*255//31:i for i in range(32)}

# Public-domain font8x8_basic: Daniel Hepper, based on public-domain
# VGA glyphs credited to Marcel Sondaar and IBM.
# https://github.com/dhepper/font8x8/blob/master/font8x8_basic.h
# Source Git blob: 125cf165c93f0bcf954d570aa6e3c84d9b6bacf4.
# ASCII 33..126; slot 95 (DEL) is the readable '?' fallback.
# This is a deliberate DEBUG FONT substitution, never gameplay artwork.
CRASH_GLYPHS=bytes.fromhex(
    "183c3c1818001800 3636000000000000 36367f367f363600 0c3e031e301f0c00"
    "006333180c666300 1c361c6e3b336e00 0606030000000000 180c0606060c1800"
    "060c1818180c0600 00663cff3c660000 000c0c3f0c0c0000 00000000000c0c06"
    "0000003f00000000 00000000000c0c00 6030180c06030100 3e63737b6f673e00"
    "0c0e0c0c0c0c3f00 1e33301c06333f00 1e33301c30331e00 383c36337f307800"
    "3f031f3030331e00 1c06031f33331e00 3f3330180c0c0c00 1e33331e33331e00"
    "1e33333e30180e00 000c0c00000c0c00 000c0c00000c0c06 180c0603060c1800"
    "00003f00003f0000 060c1830180c0600 1e3330180c000c00 3e637b7b7b031e00"
    "0c1e33333f333300 3f66663e66663f00 3c66030303663c00 1f36666666361f00"
    "7f46161e16467f00 7f46161e16060f00 3c66030373667c00 3333333f33333300"
    "1e0c0c0c0c0c1e00 7830303033331e00 6766361e36666700 0f06060646667f00"
    "63777f7f6b636300 63676f7b73636300 1c36636363361c00 3f66663e06060f00"
    "1e3333333b1e3800 3f66663e36666700 1e33070e38331e00 3f2d0c0c0c0c1e00"
    "3333333333333f00 33333333331e0c00 6363636b7f776300 6363361c1c366300"
    "3333331e0c0c1e00 7f6331184c667f00 1e06060606061e00 03060c1830604000"
    "1e18181818181e00 081c366300000000 00000000000000ff 0c0c180000000000"
    "00001e303e336e00 0706063e66663b00 00001e3303331e00 3830303e33336e00"
    "00001e333f031e00 1c36060f06060f00 00006e33333e301f 0706366e66666700"
    "0c000e0c0c0c1e00 300030303033331e 070666361e366700 0e0c0c0c0c0c1e00"
    "0000337f7f6b6300 00001f3333333300 00001e3333331e00 00003b66663e060f"
    "00006e33333e3078 00003b6e66060f00 00003e031e301f00 080c3e0c0c2c1800"
    "0000333333336e00 00003333331e0c00 0000636b7f7f3600 000063361c366300"
    "00003333333e301f 00003f190c263f00 380c0c070c0c3800 1818180018181800"
    "070c0c380c0c0700 6e3b000000000000"
)
CRASH_NAME=re.compile(r"textures/crash_screen_pc/crash_font_char_pc_custom_([0-9]{2})\.ia8\.png\Z")

def crash_slot(path):
    m=CRASH_NAME.fullmatch(path)
    if m is None:return None
    i=int(m[1])
    return i if 1<=i<=95 else None

def crash_rgba(path):
    i=crash_slot(path)
    if i is None:raise ValueError("not a PC crash glyph")
    if i==95:i=ord("?")-32
    glyph=CRASH_GLYPHS[(i-1)*8:i*8]
    if len(glyph)!=8:raise ValueError("invalid public-domain glyph")
    return bytes(c for row in glyph for x in range(8)
                 for c in ((255,255,255,255) if row&(1<<x) else (0,0,0,0)))

# The following are explicit port-only art additions, NOT replacement
# recipes for the ordinary 1,267 retail texture paths. The donor added
# missing HUD letters (e375d9167ae1229b5a59d65d80234449d84349ca),
# English rumble notice (888d6be9045639e44592947c081c415f5792c456)
# and the custom tree shadow (81160ddf7ebdf300463b075b0a58237d030f42e6).
# New independently generated designs retain their native texture extents.
HUD_ADDITIONS={
    "02600":"J","03400":"Q","03E00":"V","04200":"X","04600":"Z",
    "04C00":"!","04E00":"!!","05200":"&","05400":"%",
}
HUD_PATHS={"textures/segment2/custom/segment2."+n+".rgba16.png":c
           for n,c in HUD_ADDITIONS.items()}
RUMBLE_PATH="textures/title_screen_bg/title_screen_bg.06648_en_custom.rgba16.png"
SPIKE_PATH="textures/segment2/custom/shadow_spike_custom.ia8.png"
PORT_ART_PATHS=set(HUD_PATHS)|{RUMBLE_PATH,SPIKE_PATH}

def art_kind(path):
    if path in HUD_PATHS:return "rgds-hud-extra-v1"
    if path==RUMBLE_PATH:return "rgds-rumble-notice-v1"
    if path==SPIKE_PATH:return "rgds-spike-shadow-v1"
    raise ValueError("not an approved port-only art path")

def art_glyph(c):
    i=ord(c)-33
    need(0<=i<94,"unsupported port art glyph")
    bits=CRASH_GLYPHS[i*8:i*8+8]
    return {(x,y) for y,row in enumerate(bits) for x in range(8) if row&(1<<x)}

def art_text(canvas,w,h,word,x,y,scale,color):
    for c in word:
        if c!=" ":
            for gx,gy in art_glyph(c):
                for dy in range(scale):
                    for dx in range(scale):
                        px,py=x+gx*scale+dx,y+gy*scale+dy
                        if 0<=px<w and 0<=py<h:
                            i=(py*w+px)*4
                            canvas[i:i+4]=bytes(color)
        x+=8*scale

def hud_art(path):
    # Outline and shaded color are new art. Fit the public-domain glyph
    # mask within 12x12, with room for a one-pixel dark outline.
    text=HUD_PATHS[path]
    glyphs=set()
    for j,c in enumerate(text):
        glyphs.update((x+j*5,y) for x,y in art_glyph(c))
    if len(text)==2:
        # The two exclamation marks must be separate and compact.
        single=art_glyph("!")
        min_x=min(x for x,y in single)
        glyphs={(x-min_x+j*5,y) for j in range(2) for x,y in single}
    left=min(x for x,y in glyphs);top=min(y for x,y in glyphs)
    gw=max(x for x,y in glyphs)-left+1;gh=max(y for x,y in glyphs)-top+1
    dw=min(12,max(1,(gw*12+gh//2)//gh));dh=min(12,max(1,(gh*12+gw//2)//gw))
    mask={(2+(12-dw)//2+x,2+(12-dh)//2+y)
          for y in range(dh) for x in range(dw)
          if (left+x*gw//dw,top+y*gh//dh) in glyphs}
    outline={(x+dx,y+dy) for x,y in mask for dx in (-1,0,1) for dy in (-1,0,1)
             if 0<=x+dx<16 and 0<=y+dy<16}
    colors={"J":(48,210,72),"Q":(248,174,48),"V":(85,175,248),
            "X":(235,81,80),"Z":(184,110,238),"!":(255,117,40),
            "!!":(255,117,40),"&":(92,205,220),"%":(249,220,82)}
    base=colors[text]
    out=bytearray(16*16*4)
    for x,y in outline:
        i=4*(y*16+x)
        rgb=(18,18,24)
        if (x,y) in mask:
            # Smooth integer gradient, quantized to the native RGBA16 range.
            rgb=tuple(min(255,max(0,(c*(22-y)//16))) for c in base)
            rgb=tuple((c*31//255)*255//31 for c in rgb)
        out[i:i+4]=bytes((*rgb,255))
    return 16,16,bytes(out)

def rumble_art():
    # Independently designed 80x24 indicator. No copied rumble card.
    # Keep the actual donor draw command and vibration support unchanged.
    w,h=80,24
    out=bytearray(w*h*4)
    for y in range(h):
        for x in range(w):
            edge=x in (0,w-1) or y in (0,h-1)
            rgb=(226,230,238) if edge else (27,32,43)
            out[4*(y*w+x):4*(y*w+x)+4]=bytes((*rgb,255))
    art_text(out,w,h,"RUMBLE",16,3,1,(255,255,255,255))
    art_text(out,w,h,"PAK",28,13,1,(255,208,75,255))
    return w,h,bytes(out)

def spike_art():
    # Independent eight-point geometric shadow, stored as one quadrant.
    # The existing native mirrored sampler builds the full silhouette.
    # Integer 4x4 supersampling gives a smooth, bounded alpha edge.
    polygon=((0,0),(61,0),(38,17),(45,45),(17,38),(0,61))
    def inside(x,y):
        hit=False
        for (ax,ay),(bx,by) in zip(polygon,polygon[1:]+polygon[:1]):
            ax*=2;ay*=2;bx*=2;by*=2
            if (ay>y)==(by>y):continue
            lhs=(x-ax)*(by-ay);rhs=(bx-ax)*(y-ay)
            if (lhs<rhs if by>ay else lhs>rhs):hit=not hit
        return hit
    out=bytearray()
    for y in range(16):
        for x in range(16):
            covered=sum(inside(8*x+2*dx+1,8*y+2*dy+1)
                        for dx in range(4) for dy in range(4))
            alpha=((covered*15+8)//16)*17
            out.extend((0,0,0,alpha))
    return 16,16,bytes(out)

def port_art(path):
    if path in HUD_PATHS:return hud_art(path)
    if path==RUMBLE_PATH:return rumble_art()
    if path==SPIKE_PATH:return spike_art()
    raise ValueError("unexpected port-only art path")

def port_art_row(path):
    w,h,rgba=port_art(path)
    return dict(path=path,kind=art_kind(path),w=w,h=h,rgba_sha256=v.sha(rgba))

def fallback_paths(data):
    return {r["path"] for r in data.get("port_art",[])} if data else set()

# Only these exact, pinned, fixed-name optional resources may be omitted.
# Gameplay HUD glyphs and active shadows are never covered by this policy.
OPTIONAL_FIXED={
    "levels/intro/jp_game_text_custom.rgba16.png",
    "textures/crash_screen/crash_screen_font_custom.ia1.png",
    "textures/segment2/custom/segment2.05000.rgba16.png",
    "textures/segment2/custom/tex_mouse_small.rgba16.png",
    "textures/segment2/custom/tex_puppycam_icon.rgba16.png",
    "textures/title_screen_bg/title_screen_bg.06648_custom.rgba16.png",
    "textures/title_screen_bg/title_screen_bg.06648_en_custom.rgba16.png",
    "textures/touchcontrols/touch_button.rgba16.png",
    "textures/touchcontrols/touch_button_dark.rgba16.png",
}

def generated_paths(data):
    return {r["path"] for r in data.get("generated",[])} if data else set()

def excluded_paths(data):
    return set(data.get("excluded_unlinked",[])) if data else set()

def active_rows(source_rows,data):
    return [r for r in source_rows if r[0] not in excluded_paths(data)]

def optional_exclusions(source_rows,sections):
    # EXTERNAL_DATA stores the real path with .png removed. Search both
    # forms in all file-backed allocated sections, not just named symbols.
    # A substring hit conservatively retains the resource.
    return sorted(path for path,_,_ in source_rows if path in OPTIONAL_FIXED
        and not any(path.removesuffix(".png").encode("ascii") in sec for sec in sections))

def linked_exclusions(elf,source_rows):
    e=elf if isinstance(elf,Elf) else Elf(elf)
    need(e.bits==64 and e.e=="<" and e.data[18:20]==struct.pack("<H",183),"expected AArch64 external-data link")
    sections=[e.data[s.off:s.off+s.size] for s in e.sections
              if s.flags&SHF_ALLOC and s.type!=SHT_NOBITS and s.size]
    need(sections and any(b"textures/segment2/segment2." in sec for sec in sections),
         "missing known external-data path witness")
    return optional_exclusions(source_rows,sections)

def verify_linked_exclusions(data,source_rows,elf):
    validate(data,source_rows)
    if data["format"] not in (4,5):return
    need(linked_exclusions(elf,source_rows)==data["excluded_unlinked"],
         "optional source paths differ between reference and candidate ELF")


def need(ok,message):
    if not ok:raise ValueError(message)

def inverse(w,h,fmt,rgba):
    need(len(rgba)==w*h*4 and fmt in tex.DEPTH,"bad image extent")
    out=bytearray((w*h*tex.DEPTH[fmt]+7)//8)
    for i,(r,g,b,a) in enumerate(struct.iter_unpack("4B",rgba)):
        if fmt=="rgba16":
            if not (r in LEVEL5 and g in LEVEL5 and b in LEVEL5 and a in (0,255)):return None
            struct.pack_into(">H",out,2*i,(LEVEL5[r]<<11)|(LEVEL5[g]<<6)|(LEVEL5[b]<<1)|(a//255))
        elif fmt=="ia16":
            if r!=g or g!=b:return None
            out[2*i:2*i+2]=bytes([r,a])
        elif fmt=="ia8":
            if r!=g or g!=b or r%17 or a%17:return None
            out[i]=((r//17)<<4)|(a//17)
        elif fmt=="ia4":
            if r!=g or g!=b or r%36 or r>252 or a not in (0,255):return None
            out[i//2]|=((r//36)*2+a//255)<<(4 if i%2==0 else 0)
        else:
            if not r==g==b==a or a not in (0,255):return None
            out[i//8]|=(a//255)<<(7-i%8)
    raw=bytes(out)
    need(tex.pixels(raw,w,h,fmt)==rgba,"inverse image parity failed")
    return raw

def match(path,w,h,rgba,images):
    fmt=path.split(".")[-2]
    if fmt not in tex.DEPTH:return None
    raw=inverse(w,h,fmt,rgba)
    if raw is None:return None
    # Exact pixel-equivalent payload; not a claim of original image identity.
    for block,image in sorted(images.items()):
        off=image.find(raw)
        if off>=0:
            return dict(path=path,w=w,h=h,fmt=fmt,block=block,offset=off,size=len(raw),raw_sha256=v.sha(raw),rgba_sha256=v.sha(rgba))
    return None

def validate(data,source_rows):
    need(isinstance(data,dict) and data.get("format") in (1,2,3,4,5),"invalid source PNG reconstruction format")
    fields={"format","donor","rows","unresolved"}|({"generated"} if data["format"] in (3,4,5) else set())
    if data["format"] in (4,5):fields.add("excluded_unlinked")
    if data["format"]==5:fields.add("port_art")
    need(set(data)==fields and data["donor"]==v.DONOR,"invalid source PNG reconstruction contract")
    expected={r[0] for r in source_rows}
    if data["format"] in (4,5):
        excluded=data["excluded_unlinked"]
        need(isinstance(excluded,list) and all(isinstance(p,str) for p in excluded)
             and excluded==sorted(set(excluded)) and set(excluded)<=expected&OPTIONAL_FIXED,
             "invalid unlinked optional PNG inventory")
        expected-=set(excluded)
    rows=data["rows"];unresolved=data["unresolved"];seen=set()
    if data["format"]==5:
        art=data["port_art"]
        need(isinstance(art,list) and art==[port_art_row(p) for p in sorted(expected&PORT_ART_PATHS)],
             "incomplete or invalid port-only art inventory")
    if data["format"] in (3,4,5):
        generated=data["generated"]
        need(isinstance(generated,list),"invalid debug glyph inventory")
        for r in generated:
            need(isinstance(r,dict) and set(r)=={"path","kind","rgba_sha256"},"invalid debug glyph row")
            path=r["path"]
            need(isinstance(path,str) and path in expected and path not in seen and crash_slot(path) is not None
                 and r["kind"]=="public-domain-vga8-v1" and r["rgba_sha256"]==v.sha(crash_rgba(path)),
                 "invalid generated debug glyph identity")
            seen.add(path)
        need(generated==sorted(generated,key=lambda r:r["path"]) and seen=={p for p in expected if crash_slot(p) is not None},
             "incomplete generated debug glyph census")
    need(isinstance(rows,list) and len(rows)<=len(expected),"invalid source PNG row count")
    for r in rows:
        deferred=data["format"] in (2,3,4,5)
        fields={"path","w","h","fmt","block","offset","size"}|({"name","alias","sha256","lookup"} if deferred else {"raw_sha256","rgba_sha256"})
        need(isinstance(r,dict) and set(r)==fields,"invalid source PNG recipe")
        path,w,h,fmt,block,off,n=(r[k] for k in ("path","w","h","fmt","block","offset","size"))
        need(path in expected and path not in seen and fmt in tex.DEPTH and
             (path.endswith("."+fmt+".png") or (data["format"]==5 and path==SPIKE_PATH and fmt=="ia16")),
             "invalid source PNG identity")
        need(all(type(k) is int for k in (w,h,block,off,n)) and 1<=w<=1024 and 1<=h<=1024 and n==(w*h*tex.DEPTH[fmt]+7)//8 and late.DEFERRED<=block<=v.ROM_SIZE-16 and 0<=off<=v.MAX_BLOCK-n and (block!=-1 or off+n<=v.ROM_SIZE),"invalid source PNG extent")
        if deferred:
            need(block==late.DEFERRED and r["name"]==path and r["alias"]=="png:"+path and isinstance(r["sha256"],str) and v.HEX.fullmatch(r["sha256"]),"invalid deferred PNG identity")
            late.validate(r,n,{"pixels"})
        else:
            need(block>=-1 and all(isinstance(r[k],str) and v.HEX.fullmatch(r[k]) for k in ("raw_sha256","rgba_sha256")),"invalid source PNG digest")
        seen.add(path)
    need(rows==sorted(rows,key=lambda r:r["path"]) and isinstance(unresolved,list) and unresolved==sorted(expected-seen),"incomplete source PNG census")
    return rows

def deferred_row(path,w,h,rgba,alternate=False):
    fmt=path.split(".")[-2]
    if fmt not in tex.DEPTH:return None
    raw=inverse(w,h,fmt,rgba)
    if raw is None and alternate and path==SPIKE_PATH:
        # Some custom shadow pixels are not IA8-reversible. IA16 may
        # still encode the exact original RGBA, never a quantized guess.
        fmt="ia16"
        raw=inverse(w,h,fmt,rgba)
    if raw is None:return None
    return dict(path=path,name=path,alias="png:"+path,w=w,h=h,fmt=fmt,
                block=late.DEFERRED,offset=0,size=len(raw),sha256=v.sha(rgba),
                lookup=[late.recipe(raw,"pixels")])

def export_deferred(donor,source_rows,read_blob,elf=None,generated_port_art=False):
    from PIL import Image
    need(not generated_port_art or elf is not None,"port art requires verified linked-resource inventory")
    excluded=linked_exclusions(elf,source_rows) if elf is not None else []
    rows=[];unresolved=[];generated=[];art=[]
    for path,digest,size in source_rows:
        if path in excluded:continue
        with Image.open(io.BytesIO(read_blob(donor/path,digest,size))) as image:
            w,h=image.size
            need(1<=w<=1024 and 1<=h<=1024,"source PNG extent rejected")
            if crash_slot(path) is not None:
                need((w,h)==(8,8),"unexpected donor PC crash glyph size")
                generated.append(dict(path=path,kind="public-domain-vga8-v1",rgba_sha256=v.sha(crash_rgba(path))))
                continue
            if generated_port_art and path in PORT_ART_PATHS:
                entry=port_art_row(path)
                need((w,h)==(entry["w"],entry["h"]),"unexpected port art texture extent")
                art.append(entry)
            row=deferred_row(path,w,h,image.convert("RGBA").tobytes(),alternate=generated_port_art)
        if row is None:unresolved.append(path)
        else:rows.append(row)
    result=dict(format=3,donor=v.DONOR,rows=rows,unresolved=unresolved,generated=generated)
    if elf is not None:result.update(format=4,excluded_unlinked=excluded)
    if generated_port_art:result.update(format=5,port_art=art)
    validate(result,source_rows)
    return result

def resolve_images(data,source_rows,rom):
    """Return authenticated ROM pixels, explicit generated debug glyphs, and remaining local rows."""
    if data is None:return {},source_rows
    rows=validate(data,source_rows)
    if data["format"]==1:
        result=dict(materialize(data,source_rows,rom))
    else:
        native=late.resolve(rows,rom,lambda r:r["size"],
            lambda r,raw,kind:tex.pixels(raw,r["w"],r["h"],r["fmt"]),
            allow_missing=True)
        result={r["path"]:tex.png(r["w"],r["h"],native[r["alias"]])
                for r in rows if r["alias"] in native}
    for r in data.get("generated",[]):
        result[r["path"]]=tex.png(8,8,crash_rgba(r["path"]))
    for r in data.get("port_art",[]):
        path=r["path"]
        if path in result:continue
        w,h,rgba=port_art(path)
        need(v.sha(rgba)==r["rgba_sha256"],"port-only artwork digest mismatch")
        result[path]=tex.png(w,h,rgba)
        print("BANANA-ROM: generated independent port-only art:",path,flush=True)
    return result,[r for r in active_rows(source_rows,data) if r[0] not in result]

def materialize(data,source_rows,rom):
    rows=validate(data,source_rows);extents={}
    if data["format"] in (2,3,4,5):
        result,missing=resolve_images(data,source_rows,rom)
        wanted={r["path"] for r in rows}|generated_paths(data)|fallback_paths(data)
        need(wanted==set(result),"deferred PNG not found in ROM: "+", ".join(sorted(wanted-set(result))[:12]))
        yield from sorted(result.items())
        return
    for r in rows:
        if r["block"]>=0:extents[r["block"]]=max(extents.get(r["block"],0),r["offset"]+r["size"])
    images={b:v.mio0(rom,b,n) for b,n in extents.items()};images[-1]=rom
    for r in rows:
        raw=images[r["block"]][r["offset"]:r["offset"]+r["size"]]
        need(v.sha(raw)==r["raw_sha256"],"source PNG raw digest mismatch: "+r["path"])
        rgba=tex.pixels(raw,r["w"],r["h"],r["fmt"])
        need(v.sha(rgba)==r["rgba_sha256"],"source PNG RGBA digest mismatch: "+r["path"])
        yield r["path"],tex.png(r["w"],r["h"],rgba)

def load(path,source_rows):
    if not path.is_file():return None
    data=json.loads(path.read_text())
    validate(data,source_rows)
    return data

def local_rows(source_rows,data):
    if data is None:return source_rows
    resolved={r["path"] for r in validate(data,source_rows)}
    # Format 2 candidates are only prospective; the actual local
    # requirements are determined after matching the authenticated ROM.
    if data["format"] in (2,3,4,5):
        covered=generated_paths(data)|fallback_paths(data)
        return [r for r in active_rows(source_rows,data) if r[0] not in covered]
    return [r for r in source_rows if r[0] not in resolved]

def export(donor,rom,source_rows,read_blob):
    from PIL import Image
    images=v.decoded_sources(rom,donor);rows=[];unresolved=[]
    for path,digest,size in source_rows:
        raw=read_blob(donor/path,digest,size)
        with Image.open(io.BytesIO(raw)) as image:
            w,h=image.size
            need(1<=w<=1024 and 1<=h<=1024,"source PNG extent rejected")
            row=match(path,w,h,image.convert("RGBA").tobytes(),images)
        if row is None:unresolved.append(path)
        else:rows.append(row)
    result=dict(format=1,donor=v.DONOR,rows=rows,unresolved=unresolved)
    validate(result,source_rows)
    # Independently regenerate and verify every matched reference image.
    originals={r[0]:r for r in source_rows}
    for path,png in materialize(result,source_rows,rom):
        _,digest,size=originals[path]
        with Image.open(io.BytesIO(read_blob(donor/path,digest,size))) as expected, Image.open(io.BytesIO(png)) as actual:
            need(actual.size==expected.size and actual.convert("RGBA").tobytes()==expected.convert("RGBA").tobytes(),"source PNG differential parity failed")
    return result

def main():
    from basepack_rom import read_sources,source_blob
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rom",type=Path);p.add_argument("--elf",type=Path);p.add_argument("--deferred",action="store_true");p.add_argument("--generated-port-art",action="store_true");p.add_argument("--donor",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        rows=read_sources()
        need(a.deferred!=(a.rom is not None),"choose --deferred or --rom")
        need(a.elf is None or a.deferred,"--elf requires --deferred")
        need(not a.generated_port_art or a.deferred,"generated port art requires deferred mode")
        data=export_deferred(a.donor,rows,source_blob,a.elf,a.generated_port_art) if a.deferred else export(a.donor,v.checked_rom(a.rom),rows,source_blob)
        with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
        if a.deferred:
            print("SOURCE_PNG_DEFERRED_CENSUS",json.dumps({"searchable":len(data["rows"]),"noninvertible":len(data["unresolved"]),"generated_debug":len(data.get("generated",[])),"excluded_unlinked":len(excluded_paths(data)),"port_art_fallbacks":len(fallback_paths(data)),"remaining_local_without_rom":len(local_rows(rows,data)),"total":len(rows)},sort_keys=True))
            for name in sorted(excluded_paths(data)):print("SOURCE PNG EXCLUDED UNLINKED",name)
            for row in data["rows"]:print("SOURCE PNG DEFERRED LOOKUP",row["path"])
            for name in data["unresolved"]:print("SOURCE PNG NOT INVERTIBLE",name)
            for name in sorted(fallback_paths(data)):print("SOURCE PNG PORT-ONLY ART FALLBACK",name)
            print("Searchable does not mean matched; exact local ROM match is required.")
        else:
            print("SOURCE_PNG_CENSUS",json.dumps({"reconstructed":len(data["rows"]),"local_required":len(data["unresolved"]),"total":len(rows)},sort_keys=True))
            for r in data["rows"]:print("SOURCE PNG EXACT PIXEL MATCH",r["path"])
        print("Images not reconstructed exactly require authorized local input; no redistribution clearance.")
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:p.exit(1,"Source PNG audit rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
