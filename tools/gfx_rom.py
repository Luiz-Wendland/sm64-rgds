#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative Fast3D -> native F3DEX2 display-list provenance.

Only whole, exactly matching lists are eligible. Native pointers stay linked
from the original C symbol expressions, in a separate fixup table. The cache
contains zeroed pointer slots, never native addresses. Ambiguous or unsupported
lists are reported and remain in the private executable.
"""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import struct

import vertex_rom as v
from elfmini import Elf,SHT_NOBITS,SHT_PROGBITS,SHF_ALLOC,SHF_WRITE,SHF_EXEC

SECTION=".banana_gfx"
MAGIC=b"SM64GFX1"
PAIR=struct.Struct("<QQ")
RAW=struct.Struct(">II")
DECL=re.compile(r"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+Gfx[ \t]+(?P<name>"+v.IDENT+r")[ \t]*\[(?P<count>[0-9]*)\][ \t]*=[ \t\r\n]*\{")
POINTER_MACROS={"gsSPVertex":(0,1),"gsSPDisplayList":(0,0xde),"gsSPBranchList":(0,0xde),"gsDPSetTextureImage":(3,0xfd),"gsSPLight":(0,0xdc),"gsSPMatrix":(0,0xda)}
SINGLE=set("""gsSPMatrix gsSPPerspNormalize gsSPGeometryMode gsSPGeometryModeSetFirst gsSPLight gsSPNumLights gsSPFogPosition gsSPFogFactor gsSPVertex gsSPDisplayList gsSPBranchList gsDPSetTextureImage gsSP1Triangle gsSP2Triangles gsSPTexture gsSPEndDisplayList gsSPSetGeometryMode gsSPClearGeometryMode gsDPPipeSync gsDPLoadSync gsDPTileSync gsDPFullSync gsDPSetCombineMode gsDPSetCombineLERP gsDPSetTile gsDPSetTileSize gsDPLoadBlock gsDPLoadTile gsDPLoadTLUTCmd gsDPSetEnvColor gsDPSetPrimColor gsDPSetBlendColor gsDPSetFogColor gsDPSetFillColor gsDPFillRectangle gsDPSetScissor gsDPSetPrimDepth gsDPSetCycleType gsDPSetRenderMode gsDPSetTextureFilter gsDPSetTexturePersp gsDPSetTextureDetail gsDPSetTextureLOD gsDPSetTextureLUT gsDPSetAlphaCompare gsDPSetColorDither gsDPSetAlphaDither gsDPPipelineMode gsDPSetDepthSource gsSPSetOtherMode""".split())
RDP=set(range(0xe6,0xf1))|set(range(0xf2,0xfd))
PTR_OP={1,0xde,0xfd,0xdc,0xda}
TARGET=re.compile(r"(?P<name>"+v.IDENT+r")|&(?P<indexed>"+v.IDENT+r")(?:\s*\[\s*[0-9]+\s*\]|\.a|\.l(?:\s*\[\s*[0-6]\s*\])?)?")
MAX_COMMANDS=65536

def need(ok,message):
    if not ok:raise ValueError(message)

def alias(path,name):
    return "__banana_gfx_"+v.sha((path+":"+name).encode())[:24]

def split_args(body):
    depth=0;start=0;result=[]
    for i,c in enumerate(body):
        if c in "([":depth+=1
        elif c in ")]":depth-=1
        elif c=="," and depth==0:
            if body[start:i].strip():result.append(body[start:i].strip())
            start=i+1
        need(depth>=0,"unbalanced macro arguments")
    need(depth==0,"unbalanced macro arguments")
    if body[start:].strip():result.append(body[start:].strip())
    return result

BYTE_OFFSET=re.compile(r"\(\s*(?:u8|s8|unsigned\s+char|char)\s*\*\s*\)\s*("+v.IDENT+r")\s*\+\s*(0[xX][0-9a-fA-F]+|[0-9]+)")
def pointer_role(name,expr):
    t=TARGET.fullmatch(expr)
    if t is not None:return name,expr,t["name"] or t["indexed"]
    t=BYTE_OFFSET.fullmatch(expr)
    need(t is not None and int(t[2],16 if "x" in t[2].lower() else 10)<=v.MAX_BLOCK,"unsupported native pointer expression")
    return name,expr,t[1]

def expand_macro(name,args):
    lights=re.fullmatch(r"gsSPSetLights([0-7])",name)
    if lights:
        need(len(args)==1 and re.fullmatch(v.IDENT,args[0]),"unsupported light structure")
        n=max(1,int(lights[1]));target=args[0]
        return [("gsSPNumLights",None,None)]+[pointer_role("gsSPLight","&"+target+".l[%d]"%i) for i in range(n)]+[pointer_role("gsSPLight","&"+target+".a")]
    if name in ("gsDPLoadTextureBlock","gsDPLoadTextureBlockS","gsDPLoadTextureBlock_4b","gsDPLoadTextureBlock_4bS","gsDPLoadMultiBlock","gsDPLoadMultiBlockS","gsDPLoadMultiBlock_4b","gsDPLoadMultiBlock_4bS"):
        n=12+2*("Multi" in name)-("_4b" in name)
        need(len(args)==n,"unsupported texture block arguments")
        return [pointer_role("gsDPSetTextureImage",args[0])]+[(x,None,None) for x in ("gsDPSetTile","gsDPLoadSync","gsDPLoadBlock","gsDPPipeSync","gsDPSetTile","gsDPSetTileSize")]
    if name in ("gsSPTextureRectangle","gsSPTextureRectangleFlip"):
        need(len(args)==9,"unsupported rectangle arguments")
        return [(name,None,None),("rectangle-half-1",None,None),("rectangle-half-2",None,None)]
    if name=="gsSPLightColor":
        need(len(args)==2,"unsupported light color arguments")
        return [(name,None,None)]*2
    need(name in SINGLE,"unsupported display-list macro: "+name)
    if name in POINTER_MACROS:
        ix,_=POINTER_MACROS[name]
        need(ix<len(args),"missing pointer macro argument")
        return [pointer_role(name,args[ix])]
    return [(name,None,None)]

WOOD_PATH="levels/menu/leveldata.c"
WOOD_NAME="dl_menu_rgba16_wood_course"
WOOD_SPLIT=re.compile(
    r"(?ms)^(?P<head>const Gfx dl_menu_rgba16_wood_course\[\] = \{\n)"
    r"(?P<prefix>[^#]*?)^#ifdef VERSION_EU\n"
    r"(?P<eu>[ \t]*gsSPEndDisplayList\(\),\n\};\n"
    r"const Gfx dl_menu_rgba16_wood_course_end\[\] = \{\n)"
    r"^#else\n(?P<us>[ \t]*gsDPSetTextureImage\([^\n]*texture_menu_course_upper\),\n)"
    r"^#endif\n(?P<suffix>[^#]*?^\};[ \t]*\n)"
)

def normalize_wood_course(text):
    # The pinned source opens one declaration before a region #ifdef,
    # but closes it and opens a second declaration only in the EU branch.
    # Normalize that exact split into complete, mutually exclusive C
    # declarations, retaining both preprocessed token streams.
    matches=list(WOOD_SPLIT.finditer(text))
    need(len(matches)==1,"reviewed wood-course declaration split changed")
    m=matches[0]
    eu=m["head"]+m["prefix"]+m["eu"]+m["suffix"]
    us=m["head"]+m["prefix"]+m["us"]+m["suffix"]
    replacement="#ifdef VERSION_EU\n"+eu+"#else\n"+us+"#endif\n"
    return text[:m.start()]+replacement+text[m.end():]

def declarations(text):
    clean=v.clean_source(text)
    for m in DECL.finditer(clean):
        end=re.search(r"\}\s*;",clean[m.end():])
        need(end is not None,"unterminated Gfx declaration")
        body=clean[m.end():m.end()+end.start()]
        variants=[];errors=[];variant_count=0
        try:
            for body_variant in v.conditional_variants(body):
                variant_count+=1
                try:
                    macros=[]
                    for call in split_args(body_variant):
                        f=re.fullmatch(r"("+v.IDENT+r")\s*\((.*)\)",call,re.S)
                        need(f is not None,"unsupported display-list macro")
                        macros.extend(expand_macro(f[1],split_args(f[2])))
                    need(0<len(macros)<=MAX_COMMANDS,"invalid macro count")
                    if macros not in variants:variants.append(macros)
                except ValueError as exc:errors.append(str(exc))
        except ValueError as exc:errors.append(str(exc))
        stop=m.end()+end.end()
        yield dict(start=m.start(),stop=stop,name=m["name"],local=bool(m["local"]),bound=int(m["count"]) if m["count"] else None,macros=variants[0] if len(variants)==1 else None,variants=variants,decl_sha256=v.sha(text[m.start():stop].encode()),parse_errors=errors,variant_count=variant_count)

def geom(word):
    allowed=0x1f0000|0x3000|0x200|7
    need(not word&~allowed,"unsupported Fast3D geometry flags")
    return (word&0x1f0005)|((word&0x200)<<12)|((word&0x3000)>>3)

def tri(w):
    flag=w>>24;vs=[(w>>s)&255 for s in (16,8,0)]
    need(flag<=2 and all(x%10==0 and x//10<16 for x in vs),"invalid Fast3D triangle")
    vs=vs[flag:]+vs[:flag]
    return sum((x//10*2)<<s for x,s in zip(vs,(16,8,0)))

def command(a,b,second=None):
    op=a>>24;lo=a&0xffffff
    if second is not None:
        if op==0xb6 and lo==0 and second[0]==0xb7000000:
            return 0xd9000000|((~geom(b))&0xffffff),geom(second[1])
        if op==0xb7 and lo==0 and second[0]==0xb6000000:
            # The donor's SetFirst variant emits SET then CLEAR in Fast3D.
            # The native combined command is equivalent only for disjoint bits.
            need(not b&second[1],"overlapping set-first geometry flags")
            return 0xd9000000|((~geom(second[1]))&0xffffff),geom(b)
        need(op==0xbf and lo==0 and second[0]==0xbf000000,"invalid paired Fast3D triangles")
        return 0x06000000|tri(b),tri(second[1])
    if op in RDP:return a,b
    if op==0xfd:
        need(0<b<0x20000000 and b>>24,"invalid segmented texture pointer")
        return a,0
    if op==1:
        p=lo>>16
        need(p<=7 and lo&65535==64 and 0<b<0x20000000 and b>>24,"invalid Fast3D matrix")
        flags=((p&1)<<2)|(p&2)|((p&4)>>2)
        return 0xda380000|(flags^1),0
    if op==4:
        n=((lo>>20)&15)+1;start=(lo>>16)&15
        need((lo&65535)==16*n and start+n<=16 and 0<b<0x20000000 and b>>24,"invalid Fast3D vertex")
        return 0x01000000|(n<<12)|((start+n)<<1),0
    if op==6:
        need(lo in (0,0x10000) and 0<b<0x20000000 and b>>24,"invalid Fast3D branch")
        return 0xde000000|lo,0
    if op==3:
        index=lo>>16
        need(0x86<=index<=0x94 and index%2==0 and lo&65535==16 and 0<b<0x20000000 and b>>24,"unsupported Fast3D move-memory")
        light=(index-0x86)//2+1
        return 0xdc08000a|(((light+1)*3)<<8),0
    if op==0xbc:
        index=lo&255;off=lo>>8
        if index==2:
            need(off==0 and b>=0x80000040 and b<=0x80000100 and (b-0x80000000)%32==0,"invalid Fast3D light count")
            return 0xdb020000,((b-0x80000000)//32-1)*24
        if index==8:
            need(off==0,"unsupported fog offset")
            return 0xdb080000,b
        if index==14:
            need(off==0 and b<=65535,"invalid perspective normalization")
            return 0xdb0e0000,b
        if index==10:
            light,field=divmod(off,32)
            need(light<8 and field in (0,4),"unsupported light-color offset")
            return 0xdb0a0000|(light*24+field),b
        raise ValueError("unsupported Fast3D move-word")
    if op==0xb4:
        need(lo==0 and b<=65535,"unsupported original half command")
        return 0xdb0e0000,b
    if op==0xbf:
        need(lo==0,"invalid triangle header")
        return 0x05000000|tri(b),0
    if op==0xb8:
        need(lo==b==0,"invalid list terminator")
        return 0xdf000000,0
    if op in (0xb6,0xb7):
        need(lo==0,"invalid geometry header")
        g=geom(b)
        return (0xd9000000|((~g)&0xffffff),0) if op==0xb6 else (0xd9ffffff,g)
    if op==0xbb:
        need((lo&255)<=1,"unsupported texture enable field")
        return 0xd7000000|(lo&0xffff00)|((lo&255)<<1),b
    if op in (0xb9,0xba):
        shift=(lo>>8)&255;n=lo&255
        need(lo>>16==0 and 0<n<=32 and shift+n<=32,"invalid othermode")
        return ((0xe2 if op==0xb9 else 0xe3)<<24)|((32-shift-n)<<8)|(n-1),b
    raise ValueError("unsupported Fast3D opcode")

def convert(raw,count,pairs):
    need(len(raw)==8*(count+len(pairs)),"invalid Fast3D extent")
    words=list(RAW.iter_unpack(raw));p=0;out=bytearray();pairs=set(pairs)
    rectangle=0;half_ops=None;xl=yl=0
    for i in range(count):
        a,b=words[p];p+=1
        second=words[p] if i in pairs else None
        if second is not None:p+=1
        if rectangle:
            need(second is None and (a&0xffffff)==0,"invalid rectangle continuation")
            if rectangle==2:
                need(a>>24 in (0xb4,0xb3),"invalid rectangle first half")
                half_ops=(a>>24,(a>>24)-1)
                out.extend(PAIR.pack(0xe1000000|xl,b))
            else:
                need(a>>24==half_ops[1],"invalid rectangle second half")
                out.extend(PAIR.pack(0xf1000000|yl,b))
            rectangle-=1
        elif a>>24 in (0xe4,0xe5):
            # F3DEX_GBI_2E widens the packed 12-bit rectangle coordinates.
            need(second is None and not b&0xf8000000,"invalid rectangle header")
            xl,yl=(b>>12)&0xfff,b&0xfff
            xh,yh=(a>>12)&0xfff,a&0xfff
            out.extend(PAIR.pack((a&0xff000000)|xh,(b&0x07000000)|yh))
            rectangle=2
        else:
            out.extend(PAIR.pack(*command(a,b,second)))
    need(not rectangle,"truncated texture rectangle")
    return bytes(out)

def combine_same(rgb,alpha):
    # Construct the two identical combiner cycles from mux roles (GBI).
    a,b,c,d=rgb;aa,ab,ac,ad=alpha
    w0=(0xfc000000|((a&15)<<20)|((c&31)<<15)|((aa&7)<<12)|
        ((ac&7)<<9)|((a&15)<<5)|(c&31))
    w1=(((b&15)<<28)|((b&15)<<24)|((aa&7)<<21)|((ac&7)<<18)|
        ((d&7)<<15)|((ab&7)<<12)|((ad&7)<<9)|((d&7)<<6)|
        ((ab&7)<<3)|(ad&7))
    return w0,w1

TREE_SUB_ADDRESSES={
    "tree_seg3_sub_dl_bubbly":0x0302fee8,
    "tree_seg3_sub_dl_spiky":0x03030fa0,
    "tree_seg3_sub_dl_snowy_pine":0x03032088,
    "tree_seg3_sub_dl_palm":0x03033258,
}
HUD_TRANSFORMS={
    "dl_hud_img_begin":(8,"hud-begin"),
    "dl_hud_img_end":(7,"hud-end"),
    "dl_hud_img_load_tex_block":(6,"hud-clamp"),
    "dl_rgba16_load_tex_block":(6,"hud-clamp"),
    "dl_ia_text_begin":(8,"ia-text-scale"),
}
# These lists are new donor control flow/state, not retail asset bytes.
# Keep the recipes named and symbolic, and authenticate every linked target.
MENU_DYNAMIC_TEXTURES={
    "erase":"erase","copy":"copy","file":"file","score":"score",
    "sound":"sound","generic":"stone",
}
GENERATED_CONTROL_NAMES={
    "actors/king_bobomb/model.inc.c":{
        "king_bobomb_dl_eyes_start_block","king_bobomb_dl_eyes_end_block",
        "king_bobomb_dl_eyes","king_bobomb_dl_eyes_blink"},
    "levels/menu/leveldata.c":{
        "dl_menu_main_button_dynamic",
        *("dl_menu_"+stem+"_button_dynamic" for stem in MENU_DYNAMIC_TEXTURES)},
    "bin/title_screen_bg.c":{"title_screen_bg_dl_0A0065E8","title_screen_bg_dl_0A006618"},
    "bin/segment2.c":{"dl_shadow_begin_decal","dl_shadow_begin_non_decal",
                      "dl_shadow_spike","dl_shade_screen_begin","dl_shade_screen_end"},
}
def generated_control_recipe(name,path):
    if name not in GENERATED_CONTROL_NAMES.get(path,()):return None
    words=[];pairs=[];fixups=[]
    def emit(a,b=0,target=None,delta=0,second=None):
        i=len(words)
        if target is not None:
            need(b==0 and second is None,"invalid symbolic Gfx pointer")
            fixups.append([i,target,delta]);b=0x05001000
        if second is not None:pairs.append(i)
        words.append(command(a,b,second))
    def combine(rgb,alpha):words.append(combine_same(rgb,alpha))
    def shade():combine((31,31,31,4),(7,7,7,4))
    def decal():combine((31,31,31,1),(7,7,7,1))
    def fade():combine((1,31,4,31),(1,7,5,7))
    def tex(on):emit(0xbb000001 if on else 0xbb000000,0xffffffff)
    def call(target):emit(0x06000000,target=target)
    def load32(target):
        # RGBA16, width=1 in SetTextureImage, 32x32 load,
        # DXT = ceil(2048 / (32*2/8)) = 256.
        emit(0xfd100000,target=target);emit(0xe6000000)
        emit(0xf3000000,(7<<24)|(1023<<12)|256)
    def triangle(a,b,c):return (a*10<<16)|(b*10<<8)|(c*10)
    def two_triangles(a,b,c,d,e,f):
        emit(0xbf000000,triangle(a,b,c),second=(0xbf000000,triangle(d,e,f)))
    if path=="actors/king_bobomb/model.inc.c":
        if name=="king_bobomb_dl_eyes_start_block":
            emit(0xe7000000);decal();emit(0xb6000000,0x20000)
            emit(0xf5100000,7<<24);tex(True);emit(0xe8000000)
            emit(0xf5101000,(5<<14)|(5<<4))
            emit(0xf2000000,(124<<12)|124)
        elif name=="king_bobomb_dl_eyes_end_block":
            lamp="king_bobomb_seg5_lights_0500B200"
            emit(0x03860010,target=lamp,delta=8)
            emit(0x03880010,target=lamp)
            emit(0x04500060,target="king_bobomb_seg5_vertex_0500B218")
            two_triangles(0,1,2,3,2,4);two_triangles(2,3,0,4,5,3)
            tex(False);emit(0xe7000000);shade();emit(0xb7000000,0x20000)
        else:
            call("king_bobomb_dl_eyes_start_block")
            load32("king_bobomb_seg5_texture_"+("05005078" if name.endswith("_blink") else "05004878"))
            call("king_bobomb_dl_eyes_end_block")
    elif path=="levels/menu/leveldata.c":
        if name=="dl_menu_main_button_dynamic":
            call("dl_vertex_menu_main_button_dynamic");tex(False)
            emit(0xe7000000);shade();emit(0xb7000000,0x200)
        else:
            stem=name.removeprefix("dl_menu_").removesuffix("_button_dynamic")
            call("dl_tex_block_menu_main_button")
            load32("texture_menu_"+MENU_DYNAMIC_TEXTURES[stem])
            call("dl_menu_main_button_dynamic")
    elif path=="bin/title_screen_bg.c":
        # SH/CN QOL state lists enabled by the PC donor in US. These
        # contain only GBI render-state macros and no retail asset data.
        begin=name=="title_screen_bg_dl_0A0065E8"
        emit(0xe7000000)
        emit(0xba001402,0x00200000 if begin else 0) # COPY / 1CYCLE
        emit(0xba001301,0 if begin else 0x00080000) # NONE / PERSP
        emit(0xba000c02,0 if begin else 0x00002000) # POINT / BILERP
        emit(0xb900031d,0 if begin else 0x00552078) # NOOP / AA_ZB_OPA_SURF
    elif name=="dl_shadow_spike":
        # The new tree-shadow shape uses the same IA8 texture-load
        # semantics as the other optimized shadows. No pixels are
        # generated here; the texture is an independently linked asset.
        emit(0xfd700000,target="texture_shadow_spike")
        mirror4=(1<<18)|(4<<14)|(1<<8)|(4<<4)
        emit(0xf5700000,(7<<24)|mirror4)
        emit(0xe6000000)
        emit(0xf3000000,(7<<24)|(127<<12)|1024)
        emit(0xe7000000)
        emit(0xf5680400,mirror4)
        emit(0xf2000000,(60<<12)|60)
    elif name=="dl_shade_screen_begin":
        emit(0xe7000000)
        emit(0xb900031d,0x00504340) # G_RM_CLD_SURF, both cycles
        emit(0xba001402,0)
        emit(0xfa000000,127)
        combine((31,31,31,3),(7,7,7,3))
    elif name=="dl_shade_screen_end":
        emit(0xe7000000)
        emit(0xb900031d,0x00552078) # G_RM_AA_ZB_OPA_SURF, both cycles
        emit(0xfa000000,0xffffffff);shade()
    else:
        emit(0xe7000000)
        emit(0xb6000000,0x22000 if name.endswith("_non_decal") else 0x20000)
        fade();tex(True)
    emit(0xb8000000)
    return b"".join(PAIR.pack(*w) for w in words),pairs,fixups

def reviewed_variants(name,path,count,pairs):
    if (path,name,count,pairs)==("bin/segment2.c","dl_shadow_end",7,[1]):
        return ("shadow-runtime-quad",)
    generated=generated_control_recipe(name,path)
    if generated is not None and len(generated[0])==16*count and generated[1]==pairs:
        return ("generated-donor-control",)
    if path=="actors/tree/model.inc.c" and name in TREE_SUB_ADDRESSES:
        if name=="tree_seg3_sub_dl_bubbly" and count==13 and not pairs:
            return ("tree-shared-decal",)
        if name!="tree_seg3_sub_dl_bubbly" and count==18 and pairs==[12]:
            return ("tree-shared-modulate",)
    if path=="bin/segment2.c" and name in HUD_TRANSFORMS and not pairs:
        expected,kind=HUD_TRANSFORMS[name]
        if count==expected:return (kind,)
    if path=="actors/tree/model.inc.c" and count==3 and not pairs and re.fullmatch(r"tree_seg3_dl_(bubbly|palm|snowy_pine|spiky)(_transparent)?",name):
        return ("generated-tree-wrapper",)
    if path=="actors/burn_smoke/model.inc.c" and not pairs:
        if name=="burn_smoke_seg4_dl_04022000" and count==5:
            return ("burn-smoke-cull","burn-smoke-fade")
        if name=="burn_smoke_seg4_dl_04022070" and count==11:
            return ("burn-smoke-ia",)
    if not pairs and count==13 and ((path=="actors/bowser_flame/model.inc.c" and re.fullmatch(r"flame_seg6_dl_0601C[0-9A-F]{3}",name)) or
            (path=="actors/impact_smoke/model.inc.c" and re.fullmatch(r"impact_smoke_seg6_dl_06062[0-9A-F]{3}",name))):
        return ("joined-texture-2047","joined-texture-4095")
    if path=="actors/star/model.inc.c" and name=="star_seg3_dl_0302B870" and count==19 and not pairs:
        return ("star-real-texture-height",)
    if path=="actors/chuckya/model.inc.c":
        if name=="chuckya_seg8_dl_0800A700":return ("chuckya-load-height",)
        if name=="chuckya_seg8_dl_0800A758":return ("chuckya-tile-height",)
    return ()

def raw_extent(row):
    if row.get("transform") in ("generated-tree-wrapper","generated-donor-control"):return 0
    kind=row.get("transform","")
    if kind=="shadow-runtime-quad":return 40
    extra=7 if kind.startswith("joined-texture-") else 2 if kind.startswith("tree-shared-") else -1 if kind=="hud-begin" else 0
    return 8*(row["count"]+len(row["pairs"])+extra)

def transform_raw(raw,kind):
    words=list(RAW.iter_unpack(raw))
    def field(i,mask,old,new):
        a,b=words[i]
        need(b&mask==old,"unexpected original reviewed Gfx field")
        words[i]=(a,(b&~mask)|new)
    if kind.startswith("tree-shared-"):
        need(kind in ("tree-shared-decal","tree-shared-modulate"),"unknown tree variant")
        decal=kind=="tree-shared-decal"
        combine=combine_same((31,31,31,1),(7,7,7,1)) if decal else combine_same((1,31,4,31),(1,7,4,7))
        need(len(words)==(15 if decal else 21) and words[:2]==[(0xe7000000,0),combine],"unexpected original tree combiner")
        need(words[2]==(0xb6000000,0x20000 if decal else 0x200) and words[-1]==(0xb8000000,0),"unexpected original tree boundaries")
        del words[:2]
    elif kind=="hud-begin":
        need(len(words)==7 and [a>>24 for a,b in words]==[0xe7,0xba,0xba,0xb9,0xf9,0xb9,0xb8],"unexpected original HUD begin layout")
        need(words[5]==(0xb900031d,0x005041c8),"unexpected original HUD blend mode")
        words[5]=(0xb900031d,0)
        words.insert(6,(0xba000c02,0))
    elif kind=="hud-end":
        need(len(words)==7 and [a>>24 for a,b in words]==[0xe7,0xba,0xb9,0xb9,0xba,0xbb,0xb8],"unexpected original HUD end layout")
        need(words[4:6]==[(0xba001402,0),(0xbb000000,0xffffffff)],"unexpected original HUD end commands")
        words[4:6]=[(0xba000c02,0x2000),(0xba001402,0)]
    elif kind=="hud-clamp":
        need(len(words)==6 and [a>>24 for a,b in words]==[0xf5,0xe6,0xf3,0xf5,0xf2,0xb8],"unexpected HUD texture-load layout")
        need(words[3]==(0xf5100800,0x00010040),"unexpected original HUD render tile")
        words[3]=(0xf5100800,0x00090240)
    elif kind=="ia-text-scale":
        need(len(words)==8 and [a>>24 for a,b in words]==[0xe7,0xb6,0xfc,0xfb,0xb9,0xba,0xbb,0xb8],"unexpected IA text layout")
        need(words[6]==(0xbb000001,0x80008000),"unexpected original IA text scale")
        words[6]=(0xbb000001,0xffffffff)
    elif kind.startswith("joined-texture-"):
        need(kind in ("joined-texture-2047","joined-texture-4095") and len(words)==20,"wrong joined texture extent")
        ops=[a>>24 for a,b in words]
        need(ops==[6,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,4,6,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,6,6,0xb8],"wrong joined texture sequence")
        need(words[10][0]==words[1][0] and words[10][1]==words[1][1]+0x1000,"original split texture pointers disagree")
        # Some original impact-smoke frames already use mask T=6
        # for the first 64x32 tile, while the second tile still uses 5.
        # The only permitted difference is that mask field, and both
        # original texture sequences must otherwise agree completely.
        first=list(words[2:8]);second=list(words[11:17])
        for j in (0,4):
            a,b=first[j];c,d=second[j]
            need(a==c and ((b>>14)&15) in (5,6) and ((d>>14)&15)==5 and
                 (b&~(15<<14))==(d&~(15<<14)),"original split texture mask mismatch")
            first[j]=(a,b&~(15<<14));second[j]=(c,d&~(15<<14))
        need(first==second,"original split texture commands disagree")
        for i in (2,6):
            field(i,15<<14,words[i][1]&(15<<14),6<<14)
        field(4,4095<<12,2047<<12,int(kind.rsplit("-",1)[1])<<12)
        field(7,4095,31<<2,63<<2)
        del words[10:17]
    elif kind in ("burn-smoke-cull","burn-smoke-fade"):
        need(len(words)==5 and [a>>24 for a,b in words]==[0xe7,0xfc,0xb6,0xbb,0xb8],"unexpected burn smoke layout")
        need(words[1]==combine_same((1,31,4,31),(1,7,4,7)) and words[2]==(0xb6000000,0x22000),"unexpected original smoke combiner/cull")
        words[2]=(0xb6000000,0x20000)
        if kind=="burn-smoke-fade":
            words[1]=combine_same((1,31,4,31),(1,7,5,7))
    elif kind=="burn-smoke-ia":
        need(len(words)==11 and [a>>24 for a,b in words]==[6,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,6,6,0xb8],"unexpected burn smoke texture layout")
        for i in (1,2,6):
            a,b=words[i]
            need((a>>21)&7==0,"unexpected original smoke texture format")
            words[i]=(a|(3<<21),b)
    elif kind=="star-real-texture-height":
        # The pinned donor loads the star's real 32x32 RGBA16 dimensions
        # instead of the original oversized 32x64 environment-map load.
        need(len(words)==19,"unexpected star Gfx extent")
        ops=[a>>24 for a,b in words]
        need(ops==[0xe7,0xb7,0xfb,0xfc,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,0xbb,6,0xe7,0xbb,0xb6,0xfb,0xfc,0xb8],"unexpected star Gfx layout")
        field(7,4095<<12,2047<<12,1023<<12)
        field(10,(4095<<12)|4095,(124<<12)|252,(124<<12)|124)
    elif kind=="chuckya-load-height":
        candidates=[i for i,(a,b) in enumerate(words) if a>>24==0xf3]
        need(len(candidates)==1,"ambiguous Chuckya load command")
        field(candidates[0],4095<<12,1023<<12,2047<<12)
    elif kind=="chuckya-tile-height":
        candidates=[i for i,(a,b) in enumerate(words) if a>>24==0xf2]
        need(len(candidates)==1,"ambiguous Chuckya tile size command")
        field(candidates[0],4095,31<<2,63<<2)
    else:raise ValueError("unknown reviewed Gfx transformation")
    return b"".join(RAW.pack(*w) for w in words)

def shadow_cleanup_raw():
    return b"".join(RAW.pack(*w) for w in [
        (0xe7000000,0),(0xbb000000,0xffffffff),(0xb7000000,0x22000),
        combine_same((31,31,31,4),(7,7,7,4)),(0xb8000000,0)])

def decode_row(row,raw):
    if row.get("transform")=="shadow-runtime-quad":
        need(reviewed_variants(row["name"],row["path"],row["count"],row["pairs"])==("shadow-runtime-quad",)
             and row["fixups"]==[[0,"vertex_shadow",0]],"unexpected optimized shadow target")
        need(raw==shadow_cleanup_raw(),"original shadow cleanup changed")
        # The runtime quad is donor-authored geometry; only its reference
        # to the separately reconstructed four vertices is retained.
        prefix=[command(0x04300040,0x02000008),
                command(0xbf000000,0x0000140a,(0xbf000000,0x000a141e))]
        return b"".join(PAIR.pack(*w) for w in prefix)+convert(raw,5,[])
    if row.get("transform")=="generated-donor-control":
        recipe=generated_control_recipe(row["name"],row["path"])
        need(raw==b"" and recipe is not None,"invalid generated donor Gfx")
        native,pairs,fixups=recipe
        need(len(native)==16*row["count"] and pairs==row["pairs"] and fixups==row["fixups"],
             "generated donor Gfx shape or target changed")
        return native
    if row.get("transform")=="generated-tree-wrapper":
        need(raw==b"" and reviewed_variants(row["name"],row["path"],row["count"],row["pairs"])==("generated-tree-wrapper",),"invalid generated tree wrapper")
        # These three-command wrappers were introduced by the donor to
        # share tree geometry between opaque and distance-faded passes.
        stem=row["name"].removesuffix("_transparent").removeprefix("tree_seg3_dl_")
        need(row["fixups"]==[[2,"tree_seg3_sub_dl_"+stem,0]],"unexpected generated tree branch target")
        alpha=(1,7,5,7) if row["name"].endswith("_transparent") else (7,7,7,1)
        words=[(0xe7000000,0),combine_same((31,31,31,1),alpha),(0xde010000,0)]
        return b"".join(PAIR.pack(*w) for w in words)
    if "transform" in row:raw=transform_raw(raw,row["transform"])
    return convert(raw,row["count"],row["pairs"])

def reviewed_match(row,canon,images,witnesses,known=None):
    variants=reviewed_variants(row["name"],row["path"],row["count"],row["pairs"])
    if variants in (("generated-tree-wrapper",),("generated-donor-control",)):
        candidate=dict(row,transform=variants[0],block=-1,offset=0,raw_sha256=v.sha(b""))
        try:
            return candidate if decode_row(candidate,b"")==canon else None
        except ValueError:return None
    if not variants:return None
    if variants==("shadow-runtime-quad",):
        raw=shadow_cleanup_raw();candidate=dict(row,transform=variants[0])
        try:
            if decode_row(candidate,raw)!=canon:return None
        except ValueError:return None
        # All candidates contain exactly the same complete original bytes.
        # Use a witnessed segment2 block first if available. Never treat
        # this transformed row as an original-address pointer witness.
        order=sorted(witnesses.get((owner(row["path"]),2),()))
        order.extend(b for b in sorted(images) if b not in order)
        for block in order:
            image=images.get(block,b"");off=image.find(raw)
            while off>=0:
                if off%8==0:return dict(candidate,block=block,offset=off,raw_sha256=v.sha(raw))
                off=image.find(raw,off+1)
        return None
    if variants[0] in {kind for _,kind in HUD_TRANSFORMS.values()}:
        # Regional segment2 offsets differ. Anchor on the original
        # changed command, then require complete native parity.
        kind=variants[0]
        need(not row["fixups"],"unexpected HUD pointer fixups")
        ix,anchor={
            "hud-begin":(5,RAW.pack(0xb900031d,0x005041c8)),
            "hud-end":(4,RAW.pack(0xba001402,0)+RAW.pack(0xbb000000,0xffffffff)+RAW.pack(0xb8000000,0)),
            "hud-clamp":(3,RAW.pack(0xf5100800,0x00010040)),
            "ia-text-scale":(6,RAW.pack(0xbb000001,0x80008000)+RAW.pack(0xb8000000,0)),
        }[kind]
        candidate=dict(row,transform=kind);n=raw_extent(candidate)
        matches={};hits=0
        for block,image in sorted(images.items()):
            pos=image.find(anchor)
            while pos>=0:
                if pos%8==0:
                    hits+=1
                    if hits>20000:return None
                    off=pos-8*ix
                    if off>=0 and off+n<=len(image):
                        raw=image[off:off+n]
                        try:
                            if decode_row(candidate,raw)==canon:
                                matches.setdefault(v.sha(raw),(block,off))
                        except ValueError:pass
                    if len(matches)>1:return None
                pos=image.find(anchor,pos+1)
        if len(matches)!=1:return None
        sha,(block,off)=next(iter(matches.items()))
        return dict(candidate,block=block,offset=off,raw_sha256=sha)
    address=TREE_SUB_ADDRESSES.get(row["name"]) if row["path"]=="actors/tree/model.inc.c" else None
    loc=(address>>24,address&0xffffff) if address is not None else source_address(row["name"])
    if loc is None:return None
    segment,off=loc
    if off%8:return None
    blocks=witnesses.get((owner(row["path"]),segment),())
    # Prefer independently witnessed owner/segment blocks. A source name
    # is not sufficient provenance: full transformed native parity is
    # still required. No transformed row is used as a pointer witness.
    order=sorted(blocks)+[b for b in sorted(images) if b>=0 and b not in blocks]
    found=[]
    for kind in variants:
        candidate=dict(row,transform=kind)
        n=raw_extent(candidate)
        for block in order:
            raw=images[block][off:off+n]
            if len(raw)!=n:continue
            try:result=decode_row(candidate,raw)
            except ValueError:continue
            if result==canon:
                if address is not None and not pointer_agrees(transform_raw(raw,kind),row["pairs"],row["fixups"],known or {}):continue
                found.append(dict(candidate,block=block,offset=off,raw_sha256=v.sha(raw)))
    if not found:return None
    if address is not None:
        witnessed=[r for r in found if r["block"] in blocks]
        selected=witnessed or found
        if len({r["raw_sha256"] for r in selected})!=1:return None
        return selected[0]
    return found[0]

def symbols(e):
    result=defaultdict(list)
    for name,addr,size,kind,bind,idx in e.symbols():
        if kind!=1 or not size or not 0<idx<len(e.sections):continue
        sec=e.sections[idx]
        if sec.flags&SHF_ALLOC and not sec.flags&SHF_EXEC and sec.addr<=addr<=sec.addr+sec.size-size:
            result[name].append((addr,size,bind,sec))
    return result

def contents(e,s):
    a,n,_,sec=s
    need(sec.type==SHT_PROGBITS,"expected file-backed reference")
    off=sec.off+a-sec.addr
    return e.data[off:off+n]

def canonical(native,macros,syms):
    need(len(native)==len(macros)*16,"native macro expansion differs")
    out=bytearray(native);pairs=[];fixups=[]
    for i,((a,b),(name,expr,target)) in enumerate(zip(PAIR.iter_unpack(native),macros)):
        need(a<=0xffffffff,"noncanonical native command word")
        op=a>>24
        if name=="gsSP2Triangles":
            need(op==6 and b<=0xffffffff,"native paired triangle mismatch");pairs.append(i)
        elif name in ("gsSPGeometryMode","gsSPGeometryModeSetFirst"):
            need(op==0xd9 and b<=0xffffffff,"native combined geometry mismatch");pairs.append(i)
        if name in ("gsSPTextureRectangle","gsSPTextureRectangleFlip"):
            need(op==(0xe4 if name=="gsSPTextureRectangle" else 0xe5),"native rectangle header mismatch")
        elif name in ("rectangle-half-1","rectangle-half-2"):
            need(op==(0xe1 if name=="rectangle-half-1" else 0xf1) and (a&0xffffff)<=0xfff,"native rectangle half mismatch")
        if expr is not None:
            need(op==POINTER_MACROS[name][1],"native pointer opcode mismatch")
            matches=[b-addr for addr,n,_,_ in syms.get(target,[]) if addr<=b<addr+n]
            offset=BYTE_OFFSET.fullmatch(expr)
            need(len(matches)==1 and (expr.startswith("&") or (matches[0]==int(offset[2],16 if "x" in offset[2].lower() else 10) if offset else matches[0]==0)),"ambiguous native pointer target")
            fixups.append([i,target,matches[0]])
            struct.pack_into("<Q",out,i*16+8,0)
        else:
            need(op not in PTR_OP and b<=0xffffffff,"unclassified native pointer")
    return bytes(out),pairs,fixups

def macro_variants(d):
    return d.get("variants") or ([d["macros"]] if d["macros"] is not None else [])

def shape_digest(macros):
    return v.sha(json.dumps(macros,separators=(",",":")).encode())

def select_native_macros(d,native,syms):
    matches={}
    for macros in macro_variants(d):
        if d["bound"] is not None and d["bound"]!=len(macros):continue
        try:canon,pairs,fixups=canonical(native,macros,syms)
        except ValueError:continue
        expressions=tuple((i,expr,target) for i,(_,expr,target) in enumerate(macros) if expr is not None)
        # Identical restoration layouts can differ in scalar macro spelling;
        # the native bytes and final ROM digest still prove the actual data.
        key=(canon,tuple(pairs),tuple(map(tuple,fixups)),expressions)
        matches.setdefault(key,(macros,canon,pairs,fixups))
    need(len(matches)==1,"unsupported macro or pointer expression" if not matches else "ambiguous conditional Gfx shape")
    return next(iter(matches.values()))

# The three branches of these pinned declarations are EU, US/CN, JP.
# Only the middle declaration is active in the verified VERSION=us build.
REVIEWED_US_BRANCHES={
    ("bin/segment2.c","dl_ia_text_begin"):(3,1),
    ("bin/segment2.c","dl_ia_text_tex_settings"):(3,1),
    (WOOD_PATH,WOOD_NAME):(2,1),
    ("levels/ending/leveldata.c","dl_cake_end_screen"):(2,1),
}

def bind_gfx(e,defs,linked,syms):
    need(len(linked)==1,"ambiguous source or ELF symbol")
    candidates=[]
    for i,(path,digest,d) in enumerate(defs):
        if linked[0][2]!=(0 if d["local"] else 1):continue
        try:
            shape=select_native_macros(d,contents(e,linked[0]),syms)
        except ValueError:continue
        candidates.append((i,path,digest,d,shape))
    if len(defs)>1 and len({x[0] for x in defs})==1:
        reviewed=REVIEWED_US_BRANCHES.get((defs[0][0],defs[0][2]["name"]))
        if reviewed is not None:
            count,index=reviewed
            need(len(defs)==count,"reviewed regional declaration count changed")
            candidates=[c for c in candidates if c[0]==index]
    need(len(candidates)==1,"unsupported macro or pointer expression" if not candidates else "ambiguous source or ELF symbol")
    _,path,digest,d,shape=candidates[0]
    return path,digest,d,shape

def old_geometry(word):
    original=(word&0x1f0005)|((word&0x200000)>>12)|((word&0x600)<<3)
    need(geom(original)==word,"not an exact legacy geometry word")
    return original

def fallback_anchors(canon,pairs):
    """Invert known headers; exact whole-list conversion remains mandatory."""
    anchors=[];extra=0
    for i,(a,b) in enumerate(PAIR.iter_unpack(canon)):
        op=a>>24;old=None
        try:
            if op==1:
                n=(a>>12)&255;start=((a&255)>>1)-n
                need(1<=n<=16 and 0<=start<=16-n,"not a legacy vertex range")
                old=struct.pack(">I",0x04000000|((n-1)<<20)|(start<<16)|16*n)
            elif op==0xde and a&0xffffff in (0,0x10000):
                old=struct.pack(">I",0x06000000|(a&0xffffff))
            elif op==0xfd:old=struct.pack(">I",a)
            elif op==0xda and a&0xffffff<=0x380007 and a&0xffff00==0x380000:
                f=(a&7)^1
                p=((f&4)>>2)|(f&2)|((f&1)<<2)
                old=struct.pack(">I",0x01000040|(p<<16))
            elif op in (0xe2,0xe3) and not a&0xff0000:
                n=(a&255)+1;shift=32-((a>>8)&255)-n
                need(0<=shift<=31 and shift+n<=32,"invalid native othermode")
                old=RAW.pack(((0xb9 if op==0xe2 else 0xba)<<24)|(shift<<8)|n,b)
            elif op==0xd7 and (a&255) in (0,2):
                old=RAW.pack(0xbb000000|(a&0xffff00)|((a&255)>>1),b)
            elif op==0xd9:
                if i in pairs or b==0:
                    old=RAW.pack(0xb6000000,old_geometry((~a)&0xffffff))
                    if i in pairs:
                        setword=RAW.pack(0xb7000000,old_geometry(b))
                        # Either order is possible. Do not anchor on one
                        # ordering and accidentally exclude the other.
                        if not (old_geometry((~a)&0xffffff)&old_geometry(b)):
                            old=None
                        else:old+=setword
                elif a==0xd9ffffff:old=RAW.pack(0xb7000000,old_geometry(b))
        except (ValueError,struct.error):old=None
        if old is not None:anchors.append((i+extra,old))
        if i in pairs:extra+=1
    return anchors

def source_address(name):
    match=re.search(r"(?:^|_)([0-9A-Fa-f]{8})$",name)
    if not match:return None
    a=int(match[1],16)
    if not 0<a>>24<0x20:return None
    return a>>24,a&0xffffff

def owner(path):
    parts=path.split("/")
    return tuple(parts[:2])

def address_witnesses(vertices):
    """Infer segment ownership only from independently matched vertex rows."""
    out=defaultdict(set)
    if vertices is not None:
        for row in v.validate(vertices):
            loc=source_address(row["name"])
            if loc is None or row["block"]<0 or loc[1]!=row["offset"]:continue
            out[(owner(row["path"]),loc[0])].add(row["block"])
    return out

def pointer_words(raw,pairs,fixups):
    return [((target,delta),struct.unpack_from(">I",raw,8*(i+sum(p<i for p in pairs))+4)[0])
            for i,target,delta in fixups]

def pointer_agrees(raw,pairs,fixups,known):
    return not known or all(key not in known or known[key]==word for key,word in pointer_words(raw,pairs,fixups))

def linked_pointer_witnesses(rows,images):
    evidence=defaultdict(lambda:defaultdict(set))
    for r in rows:
        if r.get("match_kind")=="canonical-equivalent" or "transform" in r:continue
        start=r["offset"];n=8*(r["count"]+len(r["pairs"]))
        raw=images[r["block"]][start:start+n]
        for key,word in pointer_words(raw,r["pairs"],r["fixups"]):
            evidence[key][word].add((r["block"],start))
    # Require two distinct independently matched raw display lists and no
    # conflicting address observations. Never propagate inferred rows.
    return {k:next(iter(values)) for k,values in evidence.items()
            if len(values)==1 and len(next(iter(values.values())))>=2}

# The US ending list retains its original layout. The public donor
# annotates the address; it is not inferred from the symbol spelling.
# This locator still requires an independently witnessed owner/segment
# and complete native parity, including existing pointer witnesses.
REVIEWED_US_LOCATORS={
    ("levels/ending/leveldata.c","dl_cake_end_screen"):(7,0x026400),
}

def named_matches(name,path,canon,pairs,count,images,witnesses,fixups=(),known=None):
    loc=REVIEWED_US_LOCATORS.get((path,name),source_address(name))
    if loc is None:return {}
    segment,off=loc;n=8*(count+len(pairs));matches={}
    if off%8:return {}
    for block in sorted(witnesses.get((owner(path),segment),())):
        image=images.get(block,b"")
        if off+n>len(image):continue
        raw=image[off:off+n]
        try:result=convert(raw,count,pairs)
        except ValueError:continue
        if result==canon and pointer_agrees(raw,pairs,fixups,known or {}):matches.setdefault(v.sha(raw),(block,off))
    return matches

def select_equivalent(row,matches,images,canonical,decoder,extent):
    """Select a recipe for the exact native payload, NOT a source address.

    Original pointer words are discarded by the decoder. Native pointers
    have already been checked against the original native ELF and will be
    restored by separately verified linker fixups. This match must never
    be used to infer any original segmented address.
    """
    need(bool(matches),"no canonical-equivalent ROM bytes")
    digest,(block,off)=min(matches.items(),key=lambda item:(item[1][0],item[1][1],item[0]))
    raw=images[block][off:off+extent]
    need(len(raw)==extent and v.sha(raw)==digest and decoder(raw)==canonical,
         "canonical-equivalence proof failed")
    return dict(row,block=block,offset=off,raw_sha256=digest,match_kind="canonical-equivalent")

def deferred_gfx_extent(row,kind):
    return raw_extent(dict(row,transform=kind) if kind is not None else row)


def deferred_gfx_decode(row,raw,kind):
    return decode_row(dict(row,transform=kind) if kind is not None else row,raw)


def joined_texture_anchors(canon):
    """Invert only the source-reviewed 64x64 join, to find relocated split tiles.

    The raw source address is only a hint. Retail region layouts can move the
    list; complete conversion and the native digest still decide acceptance.
    """
    words=list(PAIR.iter_unpack(canon))
    if len(words)!=13 or [a>>24 for a,b in words]!=[0xde,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,1,0xde,0xde,0xde,0xdf]:return []
    if ((words[2][1]>>14)&15)!=6 or ((words[6][1]>>14)&15)!=6 or words[7][1]&4095!=252:return []
    # LoadSync, old 64x32 load count, PipeSync are unchanged in both halves.
    a,b=words[4];old_load=(a,(b&~(4095<<12))|(2047<<12))
    common=RAW.pack(*words[3])+RAW.pack(*old_load)+RAW.pack(*words[5])
    # The second half uses mask T=5; first half may use 5 or 6.
    a,b=words[6];tile=(a,(b&~(15<<14))|(5<<14))
    a,b=words[7];size=(a,(b&~4095)|124)
    second=common+RAW.pack(*tile)+RAW.pack(*size)
    return [(3*8,common),(13*8,second),(19*8,RAW.pack(0xb8000000,0))]


def deferred_gfx_row(row,canon):
    from deferred_commands import make_plan
    variants=reviewed_variants(row["name"],row["path"],row["count"],row["pairs"])
    for kind in variants:
        if kind not in ("generated-tree-wrapper","generated-donor-control"):continue
        candidate=dict(row,transform=kind,block=-1,offset=0,raw_sha256=v.sha(b""))
        try:
            if decode_row(candidate,b"")==canon:return candidate
        except ValueError:pass
    address=TREE_SUB_ADDRESSES.get(row["name"]) if row["path"]=="actors/tree/model.inc.c" else None
    loc=REVIEWED_US_LOCATORS.get((row["path"],row["name"]),source_address(row["name"]))
    hint=address&0xffffff if address is not None else loc[1] if loc else None
    anchors=[];extra=0;known={}
    for i,(a,b) in enumerate(PAIR.iter_unpack(canon)):
        at=8*(i+extra)
        if a>>24 in RDP:known[at]=RAW.pack(a,b)
        if a==0xdf000000 and b==0:known[at]=RAW.pack(0xb8000000,0)
        if i in row["pairs"]:extra+=1
    for ix,word in fallback_anchors(canon,row["pairs"]):
        if len(word)==8:known.setdefault(8*ix,word)
    for at,word in sorted(known.items()):
        run=word;p=at+len(word)
        while p in known and len(run)<32:
            run+=known[p];p+=8
        anchors.append((at,run))
    anchors.extend((8*i,word) for i,word in fallback_anchors(canon,row["pairs"]))
    plans=[]
    def add(kind,anchors=(),raw=None,hint=hint):
        p=make_plan(kind,deferred_gfx_extent(row,kind),anchors,hint,raw,align=8)
        if p is not None:plans.append(p)
    add(None,anchors)
    for kind in variants:
        if kind in ("generated-tree-wrapper","generated-donor-control"):continue
        if kind=="shadow-runtime-quad":
            raw=shadow_cleanup_raw()
            if deferred_gfx_decode(row,raw,kind)==canon:add(kind,raw=raw,hint=None)
        elif kind in {k for _,k in HUD_TRANSFORMS.values()}:
            ix,anchor={
                "hud-begin":(5,RAW.pack(0xb900031d,0x005041c8)),
                "hud-end":(4,RAW.pack(0xba001402,0)+RAW.pack(0xbb000000,0xffffffff)+RAW.pack(0xb8000000,0)),
                "hud-clamp":(3,RAW.pack(0xf5100800,0x00010040)),
                "ia-text-scale":(6,RAW.pack(0xbb000001,0x80008000)+RAW.pack(0xb8000000,0)),
            }[kind]
            add(kind,[(8*ix,anchor)],hint=None)
        elif kind.startswith("joined-texture-"):
            add(kind,joined_texture_anchors(canon))
        else:
            # These reviewed edits have source-named segment offsets.
            # The complete native digest decides whether any edit applies.
            add(kind)
    need(plans,"no deferred Gfx anchor or reviewed locator")
    return dict(row,block=v.deferred.DEFERRED,offset=0,plans=plans)


def gfx_census(rows,unresolved):
    inv=dict(matched=len(rows),unresolved=len(unresolved),reasons=dict(Counter(x[1] for x in unresolved)))
    count=sum(r.get("match_kind")=="canonical-equivalent" for r in rows)
    if count:inv["canonical_equivalent"]=count
    transformed=sum("transform" in r for r in rows)
    if transformed:inv["reviewed_transforms"]=transformed
    generated=sum(r.get("transform") in ("generated-tree-wrapper","generated-donor-control") for r in rows)
    if generated:inv["generated"]=generated
    count_deferred=sum(r["block"]==v.deferred.DEFERRED for r in rows)
    if count_deferred:inv["deferred"]=count_deferred
    return inv

def export(donor,elf,rom=None,vertices=None,allow_host=False):
    source=defaultdict(list)
    for root in ("actors","levels","bin"):
        for p in sorted((donor/root).rglob("*.c")):
            path=p.relative_to(donor).as_posix();raw=p.read_bytes()
            text=raw.decode("utf-8")
            if path==WOOD_PATH:text=normalize_wood_course(text)
            for d in declarations(text):source[d["name"]].append((path,v.sha(raw),d))
    e=Elf(elf);need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"expected AArch64 reference")
    syms=symbols(e);images=v.decoded_sources(rom,donor) if rom is not None else {}
    witnesses=address_witnesses(vertices) if rom is not None else defaultdict(set)
    @lru_cache(maxsize=512)
    def hits(anchor):
        found=[]
        for block,image in images.items():
            pos=image.find(anchor)
            while pos>=0:
                if pos%8==0:found.append((block,pos))
                pos=image.find(anchor,pos+1)
        return tuple(found)
    def search(row,canon,known):
        count,pairs,fixups=row["count"],row["pairs"],row["fixups"]
        anchors=[];extra=0
        for i,(a,b) in enumerate(PAIR.iter_unpack(canon)):
            if a>>24 in RDP:anchors.append((i+extra,RAW.pack(a,b)))
            if a==0xdf000000 and b==0:anchors.append((i+extra,RAW.pack(0xb8000000,0)))
            if i in pairs:extra+=1
        if not anchors:anchors=fallback_anchors(canon,pairs)
        if not anchors:return {},"no exact Fast3D anchor"
        at,anchor=min(anchors[:12],key=lambda item:len(hits(item[1])))
        n=8*(count+len(pairs));matches={}
        for block,pos in hits(anchor):
            off=pos-at*8;image=images[block]
            if off<0 or off+n>len(image):continue
            raw=image[off:off+n]
            if not pointer_agrees(raw,pairs,fixups,known):continue
            try:converted=convert(raw,count,pairs)
            except ValueError:continue
            if converted!=canon:continue
            matches.setdefault(v.sha(raw),(block,off))
            if len(matches)>1:break
        return matches,"no exact ROM list" if not matches else "ambiguous raw ROM list"

    def complete(row,matches):
        raw_sha,(block,offset)=next(iter(matches.items()))
        return dict(row,block=block,offset=offset,raw_sha256=raw_sha)

    rows=[];reasons=Counter();unresolved=[];pending=[]
    for name,defs in sorted(source.items()):
        linked=[s for s in syms.get(name,[]) if s[3].type==SHT_PROGBITS]
        if not linked:continue
        try:
            path,source_sha,d,shape=bind_gfx(e,defs,linked,syms)
            macros,canon,pairs,fixups=shape
            count=len(macros)
            row=dict(path=path,name=name,local=d["local"],source_sha256=source_sha,alias=alias(path,name),count=count,pairs=pairs,fixups=fixups,sha256=v.sha(canon))
            if len(defs)>1:row["decl_sha256"]=d["decl_sha256"]
            if len(macro_variants(d))>1:row["variant_sha256"]=shape_digest(macros)
            if rom is None:
                rows.append(deferred_gfx_row(row,canon));continue
            # New donor-only lists have no original ROM payload.
            variants=reviewed_variants(name,path,count,pairs)
            if variants==("generated-donor-control",):
                generated=reviewed_match(row,canon,images,witnesses)
                if generated is not None:rows.append(generated);continue
            matches=named_matches(name,path,canon,pairs,count,images,witnesses)
            if len(matches)>1:
                pending.append((row,canon,"ambiguous independently witnessed segmented address",matches));continue
            if not matches:matches,reason=search(row,canon,{})
            else:reason=""
            if len(matches)==1:rows.append(complete(row,matches))
            else:pending.append((row,canon,reason,matches))
        except ValueError as exc:
            reason=str(exc);reasons[reason]+=1;unresolved.append([name,reason])
    # Independently proven Gfx lists can establish additional owner/segment
    # bases, especially actors with renamed vertices.
    for row in rows:
        loc=source_address(row["name"])
        if loc and row["block"]>=0 and loc[1]==row["offset"]:
            witnesses[(owner(row["path"]),loc[0])].add(row["block"])
    known=linked_pointer_witnesses(rows,images) if rom is not None else {}
    for row,canon,reason,original in pending:
        matches=named_matches(row["name"],row["path"],canon,row["pairs"],row["count"],images,witnesses,row["fixups"],known)
        if not matches and any((target,delta) in known for _,target,delta in row["fixups"]):
            matches,reason=search(row,canon,known)
        if len(matches)==1:
            rows.append(complete(row,matches))
        elif matches or original:
            n=8*(row["count"]+len(row["pairs"]))
            rows.append(select_equivalent(row,matches or original,images,canon,
                        lambda raw:convert(raw,row["count"],row["pairs"]),n))
        else:
            transformed=reviewed_match(row,canon,images,witnesses,known)
            if transformed is not None:rows.append(transformed)
            else:
                reasons[reason]+=1;unresolved.append([row["name"],reason])
    unresolved.sort()
    rows.sort(key=lambda r:(r["path"],r["name"]))
    result=dict(format=1,donor=v.DONOR,reference_sha256=v.sha(e.data),rows=rows,unresolved=unresolved,inventory=gfx_census(rows,unresolved))
    validate(result)
    return result

def validate(data):
    need(isinstance(data,dict) and set(data)=={"format","donor","reference_sha256","rows","unresolved","inventory"} and data["format"]==1 and data["donor"]==v.DONOR and v.HEX.fullmatch(data["reference_sha256"]),"invalid Gfx contract")
    rows=data["rows"];need(isinstance(rows,list) and 0<len(rows)<=30000,"empty or oversized Gfx contract")
    need(rows==sorted(rows,key=lambda r:(r["path"],r["name"])),"unordered Gfx contract")
    seen=set();total=0
    for r in rows:
        late=r.get("block")==v.deferred.DEFERRED
        required={"path","name","local","source_sha256","alias","block","offset","count","pairs","fixups","sha256"}|({"plans"} if late else {"raw_sha256"})
        need(set(r)-{"match_kind","variant_sha256","transform","decl_sha256"}==required and r.get("match_kind","address-matched") in ("address-matched","canonical-equivalent"),"invalid Gfx row")
        path,name=r["path"],r["name"];v.safe_path(path)
        need(re.fullmatch(v.IDENT,name) and (path,name) not in seen and r["alias"]==alias(path,name) and type(r["local"]) is bool,"invalid Gfx identity")
        seen.add((path,name))
        need(all(isinstance(r[k],str) and v.HEX.fullmatch(r[k]) for k in (("source_sha256","sha256") if late else ("source_sha256","raw_sha256","sha256"))),"invalid Gfx digest")
        need(all(k not in r or (isinstance(r[k],str) and v.HEX.fullmatch(r[k])) for k in ("variant_sha256","decl_sha256")),"invalid Gfx declaration or variant digest")
        n=r["count"];ps=r["pairs"];fs=r["fixups"]
        need("transform" not in r or r["transform"] in reviewed_variants(name,path,n,ps),"invalid reviewed Gfx transform")
        if r.get("transform") in ("generated-tree-wrapper","generated-donor-control"):
            need(r["block"]==-1 and r["offset"]==0 and r["raw_sha256"]==v.sha(b""),"invalid generated Gfx input")
            need(v.sha(decode_row(r,b""))==r["sha256"],"generated Gfx digest mismatch")
        need(type(n) is int and 0<n<=MAX_COMMANDS and isinstance(ps,list) and all(type(i) is int and 0<=i<n for i in ps) and ps==sorted(set(ps)),"invalid Gfx count or paired indices")
        need(isinstance(fs,list) and all(isinstance(f,list) and len(f)==3 and type(f[0]) is int and 0<=f[0]<n and re.fullmatch(v.IDENT,f[1]) and type(f[2]) is int and 0<=f[2]<=v.MAX_BLOCK for f in fs),"invalid Gfx fixup")
        ix=[f[0] for f in fs];need(ix==sorted(set(ix)) and not set(ix)&set(ps),"overlapping Gfx command roles")
        if late:
            from deferred_commands import validate as validate_plans
            kinds={None}|(set(reviewed_variants(name,path,n,ps))-{"generated-tree-wrapper","generated-donor-control"})
            validate_plans(r,kinds,deferred_gfx_extent,8)
        need(type(r["block"]) is int and v.deferred.DEFERRED<=r["block"]<=v.ROM_SIZE-16 and type(r["offset"]) is int and 0<=r["offset"]<=v.MAX_BLOCK-raw_extent(r) and r["offset"]%8==0 and (r["block"]!=-1 or r["offset"]+raw_extent(r)<=v.ROM_SIZE),"invalid Gfx ROM extent")
        total+=16*n
    need(total<=v.MAX_TOTAL,"oversized Gfx cache")
    inv=data["inventory"];u=data["unresolved"]
    need(isinstance(u,list) and all(isinstance(x,list) and len(x)==2 and re.fullmatch(v.IDENT,x[0]) and isinstance(x[1],str) for x in u) and inv==gfx_census(rows,u),"invalid Gfx census")
    return rows

def materialize(data,rom):
    rows=validate(data);ends={}
    for r in rows:
        if r["block"]>=0:ends[r["block"]]=max(ends.get(r["block"],0),r["offset"]+raw_extent(r))
    images={b:v.mio0(rom,b,n) for b,n in ends.items()};images[-1]=rom
    from deferred_commands import resolve
    late=resolve(rows,rom,deferred_gfx_decode,8)
    for r in rows:
        if r["block"]==v.deferred.DEFERRED:native=late[r["alias"]]
        else:
            raw=images[r["block"]][r["offset"]:r["offset"]+raw_extent(r)]
            need(v.sha(raw)==r["raw_sha256"],"raw Gfx digest mismatch")
            native=decode_row(r,raw)
        need(v.sha(native)==r["sha256"],"native Gfx digest mismatch")
        need([i for i,(a,b) in enumerate(PAIR.iter_unpack(native)) if a>>24 in PTR_OP]==[f[0] for f in r["fixups"]],"Gfx pointer-slot census mismatch")
        yield native

def bundle(data,rom):
    return MAGIC+b"".join(materialize(data,rom))

def reservation(r,d):
    tag=r["alias"];name=r["name"];size=16*r["count"]
    pointers=[(i,expr,target) for i,(_,expr,target) in enumerate(d["macros"]) if expr is not None]
    need([(i,target) for i,_,target in pointers]==[(i,target) for i,target,_ in r["fixups"]],"changed native fixup expressions")
    lines=[f'.pushsection {SECTION},"aw",%nobits',".balign 8",f'.{"local" if r["local"] else "global"} {name}',f".type {name},%object",f".global {tag}",f".hidden {tag}",f".type {tag},%object",name+":",tag+":",f".zero {size}",f".size {name},{size}",f".size {tag},{size}",".popsection"]
    slots=", ".join(f"{i}, (uintptr_t)({expr})" for i,expr,_ in pointers) or "0"
    return (f"extern const Gfx {name}[{r['count']}];\n"
            "_Static_assert(sizeof(Gfx)==16 && sizeof(uintptr_t)==8, \"Gfx ABI changed\");\n"
            f"__asm__({json.dumps(chr(10).join(lines)+chr(10))});\n"
            f'__attribute__((used,visibility("hidden"))) const uintptr_t {tag}_fixups[] = {{{slots}}};\n')

def rewrite(text,path,rows):
    wanted={r["name"]:r for r in rows};seen=set()
    if path==WOOD_PATH and WOOD_NAME in wanted:text=normalize_wood_course(text)
    for d in reversed(list(declarations(text))):
        if d["name"] not in wanted:continue
        r=wanted[d["name"]]
        if "decl_sha256" in r and r["decl_sha256"]!=d["decl_sha256"]:continue
        variants=[m for m in macro_variants(d) if len(m)==r["count"] and ("variant_sha256" not in r or shape_digest(m)==r["variant_sha256"])]
        need(d["name"] not in seen and len(variants)==1 and d["local"]==r["local"],"changed Gfx declaration")
        seen.add(d["name"])
        text=text[:d["start"]]+reservation(r,dict(d,macros=variants[0]))+text[d["stop"]:]
    need(seen==set(wanted),"missing Gfx declaration: "+path)
    return text

def header(rows):
    return "".join('GFX(%s, %d, %d, "%s")\n'%(r["alias"],r["count"],len(r["fixups"]),r["sha256"]) for r in rows)

def stage(donor,data):
    rows=validate(data);groups=defaultdict(list);changes={}
    for r in rows:groups[r["path"]].append(r)
    for path,rs in groups.items():
        p=donor/path;raw=p.read_bytes()
        need(all(v.sha(raw)==r["source_sha256"] for r in rs),"pinned Gfx source changed")
        changes[p]=rewrite(raw.decode("utf-8"),path,rs)
    make=donor/"Makefile";text=make.read_text();anchor="BACKEND_LDFLAGS :=\n"
    need(text.count(anchor)==1,"donor Makefile changed")
    changes[make]=text.replace(anchor,anchor+"\nifeq ($(BANANA_ROM_GFX),1)\n  BACKEND_CFLAGS += -DBANANA_ROM_GFX=1\n  BACKEND_LDFLAGS += -Wl,-T,src/extras/banana_gfx.ld\nendif\n",1)
    root=Path(__file__).resolve().parent;extras=donor/"src/extras"
    changes[extras/"banana-gfx.inc"]=header(rows)
    changes[extras/"banana_gfx.ld"]=(root/"banana_gfx.ld").read_text()
    changes[extras/"banana_gfx.c"]=(root.parent/"src/banana_gfx.c").read_text()
    changes[extras/"banana_sha256.h"]=(root.parent/"src/banana_sha256.h").read_text()
    for path,text in changes.items():path.write_text(text)
    print("Staged",len(rows),"Gfx reservations and native linker fixup tables")

def verify(elf,data,allow_host=False):
    rows=validate(data);e=Elf(elf);need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"wrong Gfx ELF")
    secs=[s for s in e.sections if s.name==SECTION];need(len(secs)==1,"missing Gfx section")
    s=secs[0];end=s.addr+s.size
    need(s.type==SHT_NOBITS and s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)==SHF_ALLOC|SHF_WRITE and s.addr%4096==s.size%4096==0,"Gfx section not isolated NOBITS")
    phoff,=struct.unpack_from("<Q",e.data,32);size,n=struct.unpack_from("<HH",e.data,54)
    segs=[struct.unpack_from("<II6Q",e.data,phoff+i*size) for i in range(n)]
    need(not any(s.addr<p[3]+p[5] and p[3]<end for p in segs if p[0]==1 and p[5]) and any(p[0]==1 and p[1]==6 and p[3]<=s.addr<end<=p[3]+p[6] for p in segs) and not any(p[0]==0x6474e552 and s.addr<p[3]+p[6] and p[3]<end for p in segs),"Gfx section not isolated RW memory")
    syms=symbols(e);spans=[]
    for r in rows:
        tags=syms.get(r["alias"],[]);need(len(tags)==1,"missing Gfx alias")
        addr,n,bind,sec=tags[0]
        need(sec.idx==s.idx and n==16*r["count"] and bind in (0,1) and addr%8==0 and s.addr<=addr<addr+n<=end,"invalid Gfx reservation: %s (size %d/%d, binding %d, alignment %d, section %s)"%(r["name"],n,16*r["count"],bind,addr%8,sec.name))
        need(any(a==addr and size==n and b==(0 if r["local"] else 1) and c.idx==s.idx for a,size,b,c in syms.get(r["name"],[])),"missing original Gfx binding")
        spans.append((addr,addr+n))
        fs=syms.get(r["alias"]+"_fixups",[]);need(len(fs)==1,"missing linked fixup table")
        raw=contents(e,fs[0]);need(len(raw)==max(8,16*len(r["fixups"])),"wrong fixup extent")
        for (slot,ptr),(i,target,delta) in zip(PAIR.iter_unpack(raw) if r["fixups"] else (),r["fixups"]):
            need(slot==i and any(ptr==a+delta and delta<n for a,n,_,_ in syms.get(target,[])),"native fixup target mismatch: "+target)
    spans.sort();need(not any(a[1]>b[0] for a,b in zip(spans,spans[1:])),"overlapping Gfx reservations")
    for sec in e.sections:
        if sec.type not in (4,9):continue
        width=24 if sec.type==4 else 16
        for off in range(sec.off,sec.off+sec.size,sec.entsize or width):
            addr,=struct.unpack_from("<Q",e.data,off);need(not s.addr<=addr<end,"relocation into Gfx NOBITS")
    print("Verified",len(rows),"Gfx reservations and",sum(len(r["fixups"]) for r in rows),"native pointer fixups")

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="mode",required=True)
    e=sub.add_parser("export");e.add_argument("--donor",type=Path,required=True);e.add_argument("--elf",type=Path,required=True);e.add_argument("--rom",type=Path,required=True);e.add_argument("--out",type=Path,required=True);e.add_argument("--vertices",type=Path)
    d=sub.add_parser("export-deferred");d.add_argument("--donor",type=Path,required=True);d.add_argument("--elf",type=Path,required=True);d.add_argument("--out",type=Path,required=True)
    s=sub.add_parser("stage");s.add_argument("--donor",type=Path,required=True);s.add_argument("--contract",type=Path,required=True)
    c=sub.add_parser("verify");c.add_argument("--elf",type=Path,required=True);c.add_argument("--contract",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode in ("export","export-deferred"):
            rom=v.checked_rom(a.rom) if a.mode=="export" else None
            data=export(a.donor,a.elf,rom,v.load(a.vertices) if a.mode=="export" and a.vertices else None)
            if rom is not None:
                for _ in materialize(data,rom):pass
            else:print("DEFERRED: Gfx native hashes and linker fixups only; ROM matching at first boot")
            with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("GFX_CENSUS",json.dumps(data["inventory"],sort_keys=True))
        elif a.mode=="stage":stage(a.donor,v.load(a.contract))
        else:verify(a.elf,v.load(a.contract))
    except (ValueError,OSError,KeyError,TypeError,struct.error) as exc:p.exit(1,"Gfx contract rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
