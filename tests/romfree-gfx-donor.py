#!/usr/bin/env python3
"""Compare real donor GBI expansions in Fast3D and F3DEX2, without ROM."""
import subprocess
import tempfile
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from gfx_rom import *

donor=Path(sys.argv[1]).resolve()
source=r'''
#define _LANGUAGE_C
#include <PR/mbi.h>
static const Lights1 lamp = gdSPDefLights1(1,2,3,4,5,6,7,8,9);
static const unsigned char tex[32]={0};
static const Mtx matrix={0};
const Gfx fixture[]={
    gsSPSetLights1(lamp),
    gsSPFogFactor(100,20),
    gsSPGeometryMode(G_LIGHTING,G_SHADING_SMOOTH),
    gsSPGeometryModeSetFirst(G_FOG,G_LIGHTING|G_CULL_BACK),
    gsSPTextureRectangle(116<<2,166<<2,180<<2,198<<2,0,16,32,1024,1024),
    gsSPMatrix(&matrix,G_MTX_PROJECTION|G_MTX_LOAD|G_MTX_NOPUSH),
    gsSPPerspNormalize(0xffff),
    gsSPLightColor(LIGHT_2,0x12345678),
    gsDPLoadTextureBlock(tex,G_IM_FMT_RGBA,G_IM_SIZ_16b,4,4,0,G_TX_WRAP,G_TX_WRAP,0,0,0,0),
    gsSPEndDisplayList(),
};
int main(void){return fixture[0].words.w0==0;}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"test.c").write_text(source)
    for mode,flags in [("old",[]),("new",["-DF3DEX_GBI_2E"])]:
        subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-I"+str(donor/"include"),*flags,str(p/"test.c"),"-o",str(p/mode)],check=True)
    old,new=Elf(p/"old"),Elf(p/"new")
    olds,news=symbols(old),symbols(new)
    macros=list(declarations(source))[0]["macros"]
    canonical_new,pairs,fixups=canonical(contents(new,news["fixture"][0]),macros,news)
    old_words=list(PAIR.iter_unpack(contents(old,olds["fixture"][0])))
    raw=bytearray();j=0
    for i,macro in enumerate(macros):
        a,b=old_words[j];j+=1
        raw.extend(RAW.pack(a,0x07000008+i*16 if macro[1] is not None else b))
        if i in pairs:
            raw.extend(RAW.pack(*old_words[j]));j+=1
    assert j==len(old_words) and len(macros)==len(canonical_new)//16
    assert len(fixups)==4 and len(pairs)==2
    assert convert(raw,len(macros),pairs)==canonical_new
print("PASS: actual donor Fast3D/F3DEX2 lighting, fog, geometry, matrices, perspective and texture macro parity")

# Compare the new wrapper and smoke combiner formulas against the actual
# donor GBI macros, rather than trusting hand-packed synthetic constants.
combiner_source=r'''
#define _LANGUAGE_C
#include <PR/mbi.h>
const Gfx combiner_fixture[]={
 gsDPSetCombineMode(G_CC_MODULATERGBA,G_CC_MODULATERGBA),
 gsDPSetCombineMode(G_CC_MODULATEIFADEA,G_CC_MODULATEIFADEA),
 gsDPSetCombineMode(G_CC_DECALRGBA,G_CC_DECALRGBA),
 gsDPSetCombineMode(G_CC_DECALFADEA,G_CC_DECALFADEA),
};
int main(void){return 0;}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"test.c").write_text(combiner_source)
    subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-DF3DEX_GBI_2E","-I"+str(donor/"include"),str(p/"test.c"),"-o",str(p/"game")],check=True)
    e=Elf(p/"game")
    assert list(PAIR.iter_unpack(contents(e,symbols(e)["combiner_fixture"][0])))==[
        combine_same((1,31,4,31),(1,7,4,7)),
        combine_same((1,31,4,31),(1,7,5,7)),
        combine_same((31,31,31,1),(7,7,7,1)),
        combine_same((31,31,31,1),(1,7,5,7)),
    ]
print("PASS: donor macro-derived smoke and tree combiner words")

# Use the real donor source and C preprocessor to prove that both
# regional streams survive normalization, not only the synthetic case.
wood=(donor/WOOD_PATH).read_text()
match=WOOD_SPLIT.search(wood)
assert match is not None
original=match.group(0)
normalized=normalize_wood_course(original)
for flags in (["-DVERSION_US"],["-DVERSION_EU"]):
    def preprocess(source):
        return subprocess.check_output(["gcc","-E","-P","-x","c",*flags,"-"],input=source,text=True)
    assert preprocess(original).split()==preprocess(normalized).split()
ds=[d for d in declarations(normalized) if d["name"]==WOOD_NAME]
assert len(ds)==2 and len(ds[0]["macros"])==5
assert len(ds[1]["macros"])==24
assert [target for _,_,target in ds[1]["macros"] if target is not None]==[
    "texture_menu_course_upper","vertex_menu_course_upper","texture_menu_course_lower","vertex_menu_course_lower"]
print("PASS: real donor wood-course US and EU preprocessor parity")

# Differential tests use the actual pinned donor declarations. Compile
# the original tree prefix branch / original HUD state in legacy GBI,
# and the current source branch in F3DEX2E. Dummy symbols are addresses,
# not extracted textures, vertices, or other game assets.
from collections import defaultdict
tree_path="actors/tree/model.inc.c"
hud_path="bin/segment2.c"
tree_text=(donor/tree_path).read_text()
hud_text=(donor/hud_path).read_text()
cases=[]
for d in declarations(tree_text):
    if d["name"] in TREE_SUB_ADDRESSES:
        body=tree_text[d["start"]:d["stop"]]
        cases.append((tree_path,d["name"],body,body))
for name in HUD_TRANSFORMS:
    ds=[d for d in declarations(hud_text) if d["name"]==name]
    d=ds[1] if name=="dl_ia_text_begin" else ds[0]
    body=hud_text[d["start"]:d["stop"]]
    old=body
    if name=="dl_hud_img_begin":
        old=old.replace("G_RM_NOOP, G_RM_NOOP2","G_RM_AA_XLU_SURF, G_RM_AA_XLU_SURF2")
        old=old.replace("gsDPSetTextureFilter(G_TF_POINT),","")
    elif name=="dl_hud_img_end":
        old=old.replace("gsDPSetTextureFilter(G_TF_BILERP),","")
        old=old.replace("gsDPSetCycleType(G_CYC_1CYCLE),","gsDPSetCycleType(G_CYC_1CYCLE), gsSPTexture(0xFFFF, 0xFFFF, 0, G_TX_RENDERTILE, G_OFF),")
    elif HUD_TRANSFORMS[name][1]=="hud-clamp":
        old=old.replace("G_TX_CLAMP, 4","G_TX_WRAP | G_TX_NOMIRROR, 4")
    else:
        old=old.replace("gsSPTexture(0xFFFF, 0xFFFF,","gsSPTexture(0x8000, 0x8000,")
    assert old!=body,name
    cases.append((hud_path,name,old,body))
prefix=r'''
#define _LANGUAGE_C
#include <PR/mbi.h>
const Lights1 tree_seg3_lights=gdSPDefLights1(1,2,3,4,5,6,7,8,9);
const Vtx tree_seg3_vertex_spiky[4]={0},tree_seg3_vertex_snowy_pine[4]={0},tree_seg3_vertex_palm[4]={0};
const unsigned char tree_seg3_texture_pine[32]={0},tree_seg3_texture_snowy_pine[32]={0},tree_seg3_texture_palm[32]={0};
const Gfx tree_seg3_sub_dl_bubbly_left_side[]={gsSPEndDisplayList()},tree_seg3_sub_dl_bubbly_right_side[]={gsSPEndDisplayList()};
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    for mode,flags,j in [("old",["-DOBJ_OPACITY_BY_CAM_DIST=0"],2),("new",["-DF3DEX_GBI_2E","-DOBJ_OPACITY_BY_CAM_DIST=1"],3)]:
        (p/"test.c").write_text(prefix+"\n"+"\n".join(case[j] for case in cases)+"\nint main(void){return 0;}\n")
        subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-I"+str(donor/"include"),*flags,str(p/"test.c"),"-o",str(p/mode)],check=True)
    old,new=Elf(p/"old"),Elf(p/"new")
    olds,news=symbols(old),symbols(new)
    for path,name,original,body in cases:
        d=list(declarations(body))[0]
        macros,canon,pairs,fixups=select_native_macros(d,contents(new,news[name][0]),news)
        row=dict(path=path,name=name,count=len(macros),pairs=pairs,fixups=fixups)
        kinds=reviewed_variants(name,path,row["count"],pairs)
        assert len(kinds)==1,(name,row,kinds)
        row["transform"]=kinds[0]
        words=list(PAIR.iter_unpack(contents(old,olds[name][0])))
        raw=b"".join(RAW.pack(a,0x03001000+i*16 if a>>24 in (1,3,4,6,0xfd) else b) for i,(a,b) in enumerate(words))
        assert decode_row(row,raw)==canon,(name,list(PAIR.iter_unpack(canon)))
        address=TREE_SUB_ADDRESSES.get(name)
        off=(address&0xffffff) if address is not None else 16
        known=dict(pointer_words(transform_raw(raw,kinds[0]),pairs,fixups))
        image=bytes(off)+raw
        match=reviewed_match(row,canon,{64:image},{(owner(path),3):{64}},known)
        assert match is not None and match["offset"]==off,name
        if known:
            wrong=dict(known);k=next(iter(wrong));wrong[k]+=8
            assert reviewed_match(row,canon,{64:image},{(owner(path),3):{64}},wrong) is None
print("PASS: actual donor tree sharing and five HUD/text recipes match legacy and native macro expansions")

# Compile the donor-authored control lists from their real source
# declarations; only synthetic stand-ins for referenced assets are used.
cases=[]
for path,names in GENERATED_CONTROL_NAMES.items():
    text=(donor/path).read_text()
    found=[(path,d,text[d["start"]:d["stop"]]) for d in declarations(text) if d["name"] in names]
    assert {d["name"] for _,d,_ in found}==names
    cases.extend(found)
prefix=r'''
#define _LANGUAGE_C
#include <PR/mbi.h>
const Lights1 king_bobomb_seg5_lights_0500B200=gdSPDefLights1(1,2,3,4,5,6,7,8,9);
const Vtx king_bobomb_seg5_vertex_0500B218[6]={0};
const unsigned char texture_shadow_spike[256]={0};
const unsigned char king_bobomb_seg5_texture_05004878[32]={0};
const unsigned char king_bobomb_seg5_texture_05005078[32]={0};
const Gfx dl_vertex_menu_main_button_dynamic[]={gsSPEndDisplayList()};
const Gfx dl_tex_block_menu_main_button[]={gsSPEndDisplayList()};
'''
prefix+="\n".join("const unsigned char texture_menu_"+stem+"[32]={0};" for stem in sorted(set(MENU_DYNAMIC_TEXTURES.values())))+"\n"
prefix+="\n".join("extern const Gfx "+d["name"]+"[];" for _,d,_ in cases)+"\n"
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    (p/"test.c").write_text(prefix+"\n".join(text for _,_,text in cases)+"\nint main(void){return 0;}\n")
    subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-DF3DEX_GBI_2E","-DOPTIMIZED_SHADOWS=1",
                    "-I"+str(donor/"include"),str(p/"test.c"),"-o",str(p/"game")],check=True)
    elf=Elf(p/"game");syms=symbols(elf)
    for path,d,text in cases:
        name=d["name"]
        macros,native,pairs,fixups=select_native_macros(d,contents(elf,syms[name][0]),syms)
        assert generated_control_recipe(name,path)==(native,pairs,fixups),name
        row=dict(path=path,name=name,count=len(macros),pairs=pairs,fixups=fixups)
        match=reviewed_match(row,native,{}, {})
        assert match is not None and raw_extent(match)==0,name
print("PASS: actual donor GBI parity for 18 eye, widescreen menu, shade, shadow and regional title control lists")

# Exercise the two actual shadow-end declarations independently; the
# older one supplies the unchanged Fast3D cleanup, the optimized one
# links the donor's runtime quad. No proprietary vertices are needed.
path="bin/segment2.c";text=(donor/path).read_text()
defs=[d for d in declarations(text) if d["name"]=="dl_shadow_end"]
assert len(defs)==2
prefix=r'''
#define _LANGUAGE_C
#include <PR/mbi.h>
const Vtx vertex_shadow[4]={0};
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    for name,d,flags in [("old",defs[1],[]),("new",defs[0],["-DF3DEX_GBI_2E"])]:
        (p/"test.c").write_text(prefix+text[d["start"]:d["stop"]]+"\nint main(void){return 0;}\n")
        subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-I"+str(donor/"include"),*flags,str(p/"test.c"),"-o",str(p/name)],check=True)
    old,new=Elf(p/"old"),Elf(p/"new");osym,nsym=symbols(old),symbols(new)
    raw=b"".join(RAW.pack(*w) for w in PAIR.iter_unpack(contents(old,osym["dl_shadow_end"][0])))
    assert raw==shadow_cleanup_raw()
    name="dl_shadow_end"
    macros,canon,pairs,fixups=select_native_macros(defs[0],contents(new,nsym[name][0]),nsym)
    row=dict(path=path,name=name,count=len(macros),pairs=pairs,fixups=fixups)
    match=reviewed_match(row,canon,{64:bytes(16)+raw},{(owner(path),2):{64}})
    assert match is not None and decode_row(match,raw)==canon
print("PASS: actual donor optimized shadow geometry and legacy cleanup parity")

# US cake screen is not a generated EU recipe. Compile its complete 48
# textured-quad declaration in both GBI modes using dummy targets.
path="levels/ending/leveldata.c";name="dl_cake_end_screen"
text=(donor/path).read_text();defs=[d for d in declarations(text) if d["name"]==name]
assert len(defs)==2
d=defs[1];macros=d["macros"];targets={target for _,_,target in macros if target}
assert len(targets)==96 and sum(t.startswith("cake_end_texture_") for t in targets)==48
assert not any("_eu_" in t for t in targets)
prefix="#define _LANGUAGE_C\n#include <PR/mbi.h>\n"
for target in sorted(targets):
    prefix+=("const Vtx "+target+"[4]={0};\n" if target.startswith("cake_end_vertex_") else
             "const unsigned char "+target+"[32]={0};\n")
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"test.c").write_text(prefix+text[d["start"]:d["stop"]]+"\nint main(void){return 0;}\n")
    for mode,flags in [("old",[]),("new",["-DF3DEX_GBI_2E"])]:
        subprocess.run(["gcc","-std=gnu11","-O0","-no-pie","-I"+str(donor/"include"),*flags,str(p/"test.c"),"-o",str(p/mode)],check=True)
    old,new=Elf(p/"old"),Elf(p/"new");osym,nsym=symbols(old),symbols(new)
    _,_,selected,shape=bind_gfx(new,[(path,v.sha(text.encode()),item) for item in defs],nsym[name],nsym)
    assert selected["decl_sha256"]==d["decl_sha256"]
    macros,canon,pairs,fixups=shape
    oldwords=list(PAIR.iter_unpack(contents(old,osym[name][0])))
    raw=b"".join(RAW.pack(a,0x07001000+i*16 if a>>24 in (1,3,4,6,0xfd) else b) for i,(a,b) in enumerate(oldwords))
    assert len(fixups)==96 and len(pairs)==48 and convert(raw,len(macros),pairs)==canon
    off=REVIEWED_US_LOCATORS[path,name][1];known=dict(pointer_words(raw,pairs,fixups))
    assert named_matches(name,path,canon,pairs,len(macros),{64:bytes(off)+raw},{(owner(path),7):{64}},fixups,known)=={v.sha(raw):(64,off)}
    wrong=dict(known);key=next(iter(wrong));wrong[key]+=8
    assert not named_matches(name,path,canon,pairs,len(macros),{64:bytes(off)+raw},{(owner(path),7):{64}},fixups,wrong)
print("PASS: complete US ending display list, 48 textured quads and 96 native pointer fixups")
