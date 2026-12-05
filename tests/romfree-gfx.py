#!/usr/bin/env python3
"""Native Gfx reconstruction and link-address restoration; synthetic only."""
import os
from pathlib import Path
import subprocess
import tempfile
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from gfx_rom import *

def rejected(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("unsupported command accepted")

# Old Fast3D vertex, paired triangles, unchanged RDP pipe sync, end.
raw=b"".join(RAW.pack(*x) for x in [(0x04200030,0x07000040),(0xbf000000,0x00000a14),(0xbf000000,0x00140a00),(0xe7000000,0),(0xb8000000,0)])
native=convert(raw,4,[1])
assert list(PAIR.iter_unpack(native))==[(0x01003006,0),(0x06000204,0x00040200),(0xe7000000,0),(0xdf000000,0)]
assert command(0xb6000000,0x2000)==(0xd9fffbff,0)
assert command(0xb7000000,0x200)==(0xd9ffffff,0x200000)
assert command(0xba001402,0)==(0xe3000a01,0)
assert command(0xbb000001,0xffffffff)==(0xd7000002,0xffffffff)
rejected(lambda:command(0x04200031,0x07000040))
rejected(lambda:command(0x04000010,0))
rejected(lambda:command(0xbc000000,0))
assert command(0x03860010,0x07001200)==(0xdc08060a,0)
assert command(0x03880010,0x070011f8)==(0xdc08090a,0)
assert command(0xbc000002,0x80000040)==(0xdb020000,24)
assert command(0xbc000008,0x12345678)==(0xdb080000,0x12345678)
assert command(0xbc00240a,0x12345678)==(0xdb0a001c,0x12345678)
assert expand_macro("gsSPSetLights1",["lamp"])==[("gsSPNumLights",None,None),("gsSPLight","&lamp.l[0]","lamp"),("gsSPLight","&lamp.a","lamp")]
assert len(expand_macro("gsDPLoadTextureBlock",["tex"]+["0"]*11))==7
assert len(expand_macro("gsDPLoadTextureBlock_4b",["tex"]+["0"]*10))==7
rejected(lambda:command(0x03870010,0x07001200))
source="""#include <stdint.h>
typedef struct { uintptr_t w0,w1; } Gfx;
const int points[3]={4,5,6};
#define gsSPVertex(a,b,c) {0x01003006,(uintptr_t)(a)}
#define gsSP2Triangles(a,b,c,d,e,f,g,h) {0x06000204,0x00040200}
#define gsDPPipeSync() {0xe7000000,0}
#define gsSPEndDisplayList() {0xdf000000,0}
static const Gfx fixture[]={
 gsSPVertex(points,3,0),
 gsSP2Triangles(0,1,2,0,2,1,0,0),
 gsDPPipeSync(), gsSPEndDisplayList(),
};
uintptr_t word(int i,int j){return j?fixture[i].w1:fixture[i].w0;}
"""
path="actors/fixture/model.inc.c"
row=dict(path=path,name="fixture",local=True,source_sha256=v.sha(source.encode()),alias=alias(path,"fixture"),block=-1,offset=0,count=4,pairs=[1],fixups=[[0,"points",0]],raw_sha256=v.sha(raw),sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory={"matched":1,"unresolved":0,"reasons":{}})
assert bundle(data,raw)==MAGIC+native
assert len(list(declarations(source))[0]["macros"])==4
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-gfx.inc").write_text(header([row]))
    (p/"source.c").write_text(rewrite(source,path,[row]))
    (p/"main.c").write_text(r'''
#include <stdint.h>
#include <assert.h>
#include <stdlib.h>
#include <string.h>
extern const int points[];
uintptr_t word(int,int);
void banana_rom_gfx_init(void);
static int reject;
void sys_fatal(const char *s,...){(void)s;assert(reject && !word(0,0) && !word(0,1));exit(0);}
int main(int argc,char **argv){
    assert(argc==2);reject=!strcmp(argv[1],"reject");
    assert(!word(0,0)&&!word(0,1));
    banana_rom_gfx_init();
    assert(!reject && word(0,0)==0x01003006 && word(0,1)==(uintptr_t)points && word(1,1)==0x00040200 && word(3,0)==0xdf000000);
    return 0;
}
''')
    cc=os.environ.get("TEST_CC","gcc");elf=p/"game"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_GFX=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_gfx.c"),"-Wl,-T,"+str(ROOT/"tools/banana_gfx.ld"),"-o",str(elf)],check=True)
    verify(elf,data,allow_host=cc=="gcc")
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    cache=p/"gfx.arm64";cache.write_bytes(bundle(data,raw));subprocess.run(cmd+["accept"],cwd=p,check=True)
    for bad in [MAGIC+native[:-1],MAGIC+native[:-1]+b"x",MAGIC+native+b"x"]:
        cache.write_bytes(bad);subprocess.run(cmd+["reject"],cwd=p,check=True)
    cache.unlink();subprocess.run(cmd+["reject"],cwd=p,check=True)
print("PASS: Fast3D conversion, NOBITS display lists, native linker fixups and authenticated restoration")

# Many decompiled Lights1 references use &name.l, not &name.l[0].
assert expand_macro("gsSPLight",["&lamp.l","1"])==[("gsSPLight","&lamp.l","lamp")]
assert expand_macro("gsSPLight",["&lamp.a","2"])==[("gsSPLight","&lamp.a","lamp")]
assert source_address("bob_seg7_dl_070041E0")== (7,0x41e0)
assert source_address("not_a_segment_90000000") is None
# Same normalized list but distinct original vertex pointers. The suffix
# selects a unique independently witnessed original block and address.
raw_a=RAW.pack(0x04000010,0x07002000)+RAW.pack(0xb8000000,0)
raw_b=RAW.pack(0x04000010,0x07003000)+RAW.pack(0xb8000000,0)
canonical_a=convert(raw_a,2,[])
assert canonical_a==convert(raw_b,2,[])
images={32:bytes(32)+raw_a,64:bytes(32)+raw_b}
w={(("levels","bob"),7):{32}}
assert named_matches("bob_seg7_dl_07000020","levels/bob/model.inc.c",canonical_a,[],2,images,w)=={v.sha(raw_a):(32,32)}
assert not named_matches("bob_seg7_dl_07000028","levels/bob/model.inc.c",canonical_a,[],2,images,w)
assert len(named_matches("bob_seg7_dl_07000020","levels/bob/model.inc.c",canonical_a,[],2,images,{(("levels","bob"),7):{32,64}}))==2
print("PASS: direct light references and independently witnessed segmented Gfx provenance")

# Independently observed native symbol+delta associations distinguish raw
# lists whose masked pointer slots otherwise look identical.
r1={"block":32,"offset":0,"count":2,"pairs":[],"fixups":[[0,"mesh",0]]}
r2={"block":32,"offset":16,"count":2,"pairs":[],"fixups":[[0,"mesh",0]]}
raw1=RAW.pack(0x04000010,0x07002000)+RAW.pack(0xb8000000,0)
raw2=RAW.pack(0x04000010,0x07003000)+RAW.pack(0xb8000000,0)
assert linked_pointer_witnesses([r1,r2],{32:raw1+raw1})=={("mesh",0):0x07002000}
assert linked_pointer_witnesses([r1,r2],{32:raw1+raw2})=={}
assert linked_pointer_witnesses([r1],{32:raw1})=={}
known={("mesh",0):0x07002000}
assert pointer_agrees(raw1,[],r1["fixups"],known)
assert not pointer_agrees(raw2,[],r1["fixups"],known)
print("PASS: independent raw display-list pointer witnesses reject ambiguous variants")

duplicate={"block":32,"offset":0,"count":4,"pairs":[],"fixups":[[0,"mesh",0],[2,"mesh",0]]}
assert len(pointer_words(raw1+raw2,[],duplicate["fixups"]))==2
assert not pointer_agrees(raw1+raw2,[],duplicate["fixups"],known)
assert linked_pointer_witnesses([duplicate,r2],{32:raw1+raw2})=={}
print("PASS: conflicting repeated pointer slots cannot be collapsed")

# Equivalent original pointers do not establish a ROM address, but the
# exact complete canonical native bytes are identical after pointer removal.
choices={v.sha(raw2):(32,16),v.sha(raw1):(32,0)}
canon=convert(raw1,2,[])
assert canon==convert(raw2,2,[])
chosen=select_equivalent(r1,choices,{32:raw1+raw2},canon,lambda x:convert(x,2,[]),16)
assert chosen["offset"]==0 and chosen["match_kind"]=="canonical-equivalent"
assert linked_pointer_witnesses([chosen,r2],{32:raw1+raw1})=={}
assert gfx_census([chosen],[])["canonical_equivalent"]==1
try:select_equivalent(r1,choices,{32:raw2+raw1},canon,lambda x:convert(x,2,[]),16)
except ValueError:pass
else:raise AssertionError("corrupted equivalent recipe accepted")
print("PASS: deterministic canonical-equivalence fallback with distinct provenance and no witness contamination")

# The original clears and sets geometry in two commands; F3DEX2 combines
# them. The extra-word census is identical to paired triangles.
assert command(0xb6000000,0x00020000,(0xb7000000,0x200))==(0xd9fdffff,0x200000)
assert command(0x01030040,0x02001000)==(0xda380007,0)
assert command(0x01040040,0x02001000)==(0xda380000,0)
assert command(0xbc00000e,0xffff)==(0xdb0e0000,0xffff)
assert command(0xb4000000,0xffff)==(0xdb0e0000,0xffff)
assert expand_macro("gsSPMatrix",["&matrix","G_MTX_LOAD"])==[("gsSPMatrix","&matrix","matrix")]
assert expand_macro("gsSPGeometryMode",["G_LIGHTING","G_SHADING_SMOOTH"])==[("gsSPGeometryMode",None,None)]
print("PASS: combined Fast3D geometry, matrix flags and perspective normalization")

# Bounded conditional expansion and byte pointer arithmetic retain exact
# native target/delta checks. The wrong branch cannot be selected by count.
source=r'''
const Gfx conditional[]={
#if X
 gsSPDisplayList(mesh_a),
#else
 gsSPDisplayList(mesh_b),
#endif
 gsSPEndDisplayList(),
};
'''
d=list(declarations(source))[0]
assert len(macro_variants(d))==2
mac,canon,pairs,fixups=select_native_macros(d,PAIR.pack(0xde000000,0x1000)+PAIR.pack(0xdf000000,0),{"mesh_a":[(0x1000,64,1,None)],"mesh_b":[(0x2000,64,1,None)]})
assert fixups==[[0,"mesh_a",0]]
assert pointer_role("gsSPLight","(u8*)lamp + 0x8")==("gsSPLight","(u8*)lamp + 0x8","lamp")
m=[pointer_role("gsSPLight","(u8*)lamp + 0x8")]
assert canonical(PAIR.pack(0xdc08060a,0x1008),m,{"lamp":[(0x1000,24,1,None)]})[2]==[[0,"lamp",8]]
try:canonical(PAIR.pack(0xdc08060a,0x1004),m,{"lamp":[(0x1000,24,1,None)]})
except ValueError:pass
else:raise AssertionError("incorrect pointer arithmetic accepted")
assert (0,struct.pack(">I",0x06000000)) in fallback_anchors(PAIR.pack(0xde000000,0),[])
assert (0,RAW.pack(0xb6000000,0x20000)) in fallback_anchors(PAIR.pack(0xd9fdffff,0),[])
print("PASS: conditional Gfx layouts, checked pointer arithmetic, and reversible legacy anchors")

# The native renderer joins two identical-format 64x32 tile loads into
# one 64x64 texture, keeping the display-list and vertex references.
tile=(0xf5100000,(5<<14)|(6<<4))
load=(0xf3000000,(7<<24)|(2047<<12)|128)
block=[(0xfd100000,0x06000000),tile,(0xe6000000,0),load,(0xe7000000,0),tile,(0xf2000000,(252<<12)|124)]
second=block[:];second[0]=(block[0][0],block[0][1]+0x1000)
words=[(0x06000000,0x06001000)]+block+[(0x04700080,0x06002000),(0x06000000,0x06003000)]+second+[(0x06000000,0x06004000),(0x06000000,0x06005000),(0xb8000000,0)]
raw=b"".join(RAW.pack(*w) for w in words)
transformed=transform_raw(raw,"joined-texture-2047")
assert len(transformed)==13*8
result=list(RAW.iter_unpack(transformed))
assert result[2][1]&(15<<14)==6<<14
assert result[6][1]&(15<<14)==6<<14
assert result[7][1]&4095==252
assert result[10:]==words[17:]
assert len(convert(transformed,13,[]))==13*16
assert transform_raw(RAW.pack(0xf3000000,(1023<<12)|64),"chuckya-load-height")==RAW.pack(0xf3000000,(2047<<12)|64)
assert transform_raw(RAW.pack(0xf2000000,(124<<12)|124),"chuckya-tile-height")==RAW.pack(0xf2000000,(124<<12)|252)
bad=words[:];bad[10]=(bad[10][0],bad[10][1]+8)
try:transform_raw(b"".join(RAW.pack(*w) for w in bad),"joined-texture-2047")
except ValueError:pass
else:raise AssertionError("mismatched original texture pair accepted")
print("PASS: exact joined texture load transformation and native Chuckya height corrections")

# The retail environment-map list requests 32x64, but the pinned native
# star model loads its actual 32x32 texture. Other words are untouched.
star_ops=[0xe7,0xb7,0xfb,0xfc,0xfd,0xf5,0xe6,0xf3,0xe7,0xf5,0xf2,0xbb,6,0xe7,0xbb,0xb6,0xfb,0xfc,0xb8]
star_words=[(op<<24,0) for op in star_ops]
star_words[7]=(0xf3000000,(7<<24)|(2047<<12)|256)
star_words[10]=(0xf2000000,(124<<12)|252)
star_raw=b"".join(RAW.pack(*w) for w in star_words)
expected=star_words[:]
expected[7]=(0xf3000000,(7<<24)|(1023<<12)|256)
expected[10]=(0xf2000000,(124<<12)|124)
assert list(RAW.iter_unpack(transform_raw(star_raw,"star-real-texture-height")))==expected
assert reviewed_variants("star_seg3_dl_0302B870","actors/star/model.inc.c",19,[])==("star-real-texture-height",)
assert not reviewed_variants("other","actors/star/model.inc.c",19,[])
try:transform_raw(star_raw[:80]+RAW.pack(0xf2000000,0)+star_raw[88:],"star-real-texture-height")
except ValueError:pass
else:raise AssertionError("unexpected star source dimensions accepted")
print("PASS: exact star environment-map dimensions preserve all other graphics commands")

# The set-first macro appears in the water, sand and painting endings.
assert expand_macro("gsSPGeometryModeSetFirst",["G_FOG","G_LIGHTING|G_CULL_BACK"])==[("gsSPGeometryModeSetFirst",None,None)]
assert command(0xb7000000,0x22000,(0xb6000000,0x10000))==(0xd9feffff,0x20400)
try:command(0xb7000000,0x20000,(0xb6000000,0x20000))
except ValueError:pass
else:raise AssertionError("overlapping set-first flags accepted")
# A rectangle consumes exactly three commands; B4 remains perspective
# normalization outside rectangle context, not an arbitrary half word.
for ops in [(0xb4,0xb3),(0xb3,0xb2)]:
    words=[(0xe4010020,0x00008010),(ops[0]<<24,0x00100020),(ops[1]<<24,0x04000400),(0xb8000000,0)]
    raw=b"".join(RAW.pack(*w) for w in words)
    expected=[(0xe4000010,0x20),(0xe1000008,0x00100020),(0xf1000010,0x04000400),(0xdf000000,0)]
    assert list(PAIR.iter_unpack(convert(raw,4,[])))==expected
    mac=expand_macro("gsSPTextureRectangle",["0"]*9)+[("gsSPEndDisplayList",None,None)]
    assert canonical(b"".join(PAIR.pack(*w) for w in expected),mac,{})[1:]==([],[])
    for bad in (raw[:16],raw[:16]+RAW.pack(0xb6000000,0)+raw[24:]):
        try:convert(bad,len(bad)//8,[])
        except ValueError:pass
        else:raise AssertionError("invalid rectangle sequence accepted")
print("PASS: exact set-first geometry and contextual texture rectangle conversion")

# Exact donor smoke geometry and alpha-combiner correction.
smoke=[(0xe7000000,0),combine_same((1,31,4,31),(1,7,4,7)),(0xb6000000,0x22000),(0xbb000001,0xffffffff),(0xb8000000,0)]
raw=b"".join(RAW.pack(*w) for w in smoke)
fixed=list(RAW.iter_unpack(transform_raw(raw,"burn-smoke-fade")))
assert fixed[1]==combine_same((1,31,4,31),(1,7,5,7)) and fixed[2]==(0xb6000000,0x20000)
assert fixed[:1]+fixed[3:]==smoke[:1]+smoke[3:]
# New donor tree wrappers use the exact shared native branch target.
for stem in ("bubbly","spiky","snowy_pine","palm"):
    for suffix in ("","_transparent"):
        row=dict(path="actors/tree/model.inc.c",name="tree_seg3_dl_"+stem+suffix,count=3,pairs=[],fixups=[[2,"tree_seg3_sub_dl_"+stem,0]],transform="generated-tree-wrapper")
        native=decode_row(row,b"")
        assert len(native)==48 and list(PAIR.iter_unpack(native))[-1]==(0xde010000,0)
        assert reviewed_match(row,native,{},{}).get("raw_sha256")==v.sha(b"")
        try:decode_row(dict(row,fixups=[[2,"wrong",0]]),b"")
        except ValueError:pass
        else:raise AssertionError("wrong tree target accepted")
# Mixed original split masks are permitted only in the known joined-texture recipe.
mixed=words[:]
# Recreate a complete original split sequence independently from the
# earlier fixture (its final test reuses the name words).
mixed=[(0x06000000,0x06001000)]+block+[(0x04700080,0x06002000),(0x06000000,0x06003000)]+second+[(0x06000000,0x06004000),(0x06000000,0x06005000),(0xb8000000,0)]
for i in (2,6):mixed[i]=(mixed[i][0],(mixed[i][1]&~(15<<14))|(6<<14))
assert transform_raw(b"".join(RAW.pack(*w) for w in mixed),"joined-texture-2047")==transformed
print("PASS: donor smoke format/combiner, exact generated tree wrappers and mixed split masks")

# Regional declarations can share a linked name. Select by the complete
# native shape, and preserve the inactive source branch byte for byte.
source=r'''
#include <stdint.h>
typedef struct {uintptr_t a,b;} Gfx;
#define gsSPEndDisplayList() {0xdf000000,0}
#define gsDPPipeSync() {0xe7000000,0}
#if CHOICE
const Gfx regional[]={gsSPEndDisplayList(),};
#else
const Gfx regional[]={gsDPPipeSync(),gsSPEndDisplayList(),};
#endif
int main(void){return regional[0].a==0;}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"test.c").write_text(source)
    cc=os.environ.get("TEST_CC","gcc")
    subprocess.run([cc,"-std=gnu11","-O0","-no-pie",str(p/"test.c"),"-o",str(p/"game")],check=True)
    e=Elf(p/"game");syms=symbols(e)
    ds=list(declarations(source))
    defs=[("levels/fixture/geo.c",v.sha(source.encode()),d) for d in ds]
    path,digest,d,shape=bind_gfx(e,defs,syms["regional"],syms)
    macros,canon,pairs,fixups=shape
    assert d["decl_sha256"]==ds[1]["decl_sha256"]
    row=dict(path=path,name="regional",local=False,source_sha256=digest,alias=alias(path,"regional"),count=len(macros),pairs=pairs,fixups=fixups,decl_sha256=d["decl_sha256"])
    rewritten=rewrite(source,path,[row])
    assert source[ds[0]["start"]:ds[0]["stop"]] in rewritten
    assert source[ds[1]["start"]:ds[1]["stop"]] not in rewritten
    assert rewritten.count(row["alias"]+"_fixups")==1
print("PASS: regional Gfx definitions use exact active declaration digest without changing alternate versions")

# A region condition crosses two declarations in the pinned wood menu.
# Normalization changes only the arrangement of conditional boundaries.
wood=r'''
const Gfx dl_menu_rgba16_wood_course[] = {
    gsDPPipeSync(),
#ifdef VERSION_EU
    gsSPEndDisplayList(),
};
const Gfx dl_menu_rgba16_wood_course_end[] = {
#else
    gsDPSetTextureImage(0,0,1,texture_menu_course_upper),
#endif
    gsSPEndDisplayList(),
};
'''
normal=normalize_wood_course(wood)
defs=[d for d in declarations(normal) if d["name"]==WOOD_NAME]
assert len(defs)==2 and [len(d["macros"]) for d in defs]==[2,3]
row=dict(path=WOOD_PATH,name=WOOD_NAME,local=False,count=3,
         pairs=[],fixups=[[1,"texture_menu_course_upper",0]],
         alias=alias(WOOD_PATH,WOOD_NAME),decl_sha256=defs[1]["decl_sha256"])
rewritten=rewrite(wood,WOOD_PATH,[row])
assert normal[defs[0]["start"]:defs[0]["stop"]] in rewritten
assert rewritten.count(row["alias"]+"_fixups")==1
try:normalize_wood_course(wood.replace("#ifdef VERSION_EU","#ifdef OTHER"))
except ValueError:pass
else:raise AssertionError("unreviewed cross-declaration condition accepted")
print("PASS: wood-course US declaration and EU split remain separate")

# Shared tree geometry moves exactly two state commands into the wrapper.
# HUD/text changes use original-command anchors, not a guessed US offset.
def pack_words(words):
    return b"".join(RAW.pack(*word) for word in words)
for kind,words in [
    ("hud-begin",[(0xe7000000,0),(0xba001402,0x200000),(0xba001301,0),(0xb9000002,1),(0xf9000000,0xffffffff),(0xb900031d,0x005041c8),(0xb8000000,0)]),
    ("hud-end",[(0xe7000000,0),(0xba001301,0x80000),(0xb900031d,0x1234),(0xb9000002,0),(0xba001402,0),(0xbb000000,0xffffffff),(0xb8000000,0)]),
    ("hud-clamp",[(0xf5100000,0x07010040),(0xe6000000,0),(0xf3000000,0x070ff200),(0xf5100800,0x00010040),(0xf2000000,0x0003c03c),(0xb8000000,0)]),
    ("ia-text-scale",[(0xe7000000,0),(0xb6000000,0x20000),(0xfc000000,0),(0xfb000000,0xffffffff),(0xb900031d,0),(0xba000c02,0),(0xbb000001,0x80008000),(0xb8000000,0)]),
]:
    name=next(n for n,(_,k) in HUD_TRANSFORMS.items() if k==kind)
    count=HUD_TRANSFORMS[name][0]
    row=dict(path="bin/segment2.c",name=name,count=count,pairs=[],fixups=[],transform=kind)
    raw=pack_words(words);native=decode_row(row,raw)
    assert raw_extent(row)==len(raw)
    match=reviewed_match(row,native,{-1:bytes(16)+raw},{})
    assert match is not None and match["offset"]==16 and match["raw_sha256"]==v.sha(raw)
    assert reviewed_match(row,native[:-1]+bytes([1]),{-1:raw},{}) is None
    bad=bytearray(raw);bad[-1]=1
    rejected(lambda:decode_row(row,bytes(bad)))
print("PASS: reviewed HUD filtering, clamping and IA scale preserve all other commands")

# New control-only lists must have a zero-byte original extent, an exact
# reviewed pointer inventory, and a verified native digest.
for path,names in GENERATED_CONTROL_NAMES.items():
    for name in sorted(names):
        native,pairs,fixups=generated_control_recipe(name,path)
        row=dict(path=path,name=name,count=len(native)//16,pairs=pairs,fixups=fixups)
        match=reviewed_match(row,native,{}, {})
        assert match is not None and match["transform"]=="generated-donor-control"
        assert raw_extent(match)==0 and decode_row(match,b"")==native
        rejected(lambda:decode_row(match,b"\x00"))
        assert reviewed_match(row,native[:-1]+bytes([1]),{}, {}) is None
        if fixups:
            wrong=dict(match,fixups=[[fixups[0][0],"wrong_target",0]]+fixups[1:])
            rejected(lambda:decode_row(wrong,b""))
        match.update(local=False,alias=alias(path,name),source_sha256="a"*64,sha256=v.sha(native))
        data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[match],unresolved=[],inventory=gfx_census([match],[]))
        assert data["inventory"]["generated"]==1 and bundle(data,b"")==MAGIC+native
        rejected(lambda:validate(dict(data,rows=[dict(match,raw_sha256="c"*64)])))
assert sum(len(names) for names in GENERATED_CONTROL_NAMES.values())==18
print("PASS: 18 generated donor control display lists require exact linked targets and zero original bytes")

# The optimized shadow-end path adds an exact symbolic quad to the
# original five cleanup commands, preserving their bytes and order.
row=dict(path="bin/segment2.c",name="dl_shadow_end",count=7,pairs=[1],
         fixups=[[0,"vertex_shadow",0]],transform="shadow-runtime-quad")
raw=shadow_cleanup_raw();native=decode_row(row,raw)
assert len(raw)==40 and raw_extent(row)==40 and len(native)==7*16
assert native[32:]==convert(raw,5,[])
match=reviewed_match(row,native,{-1:bytes(16)+raw},{})
assert match is not None and match["offset"]==16
rejected(lambda:decode_row(dict(row,fixups=[[0,"another_quad",0]]),raw))
rejected(lambda:decode_row(row,raw[:-1]+b"\x01"))
assert reviewed_match(row,native[:-1]+b"\x01",{-1:raw},{}) is None
match.update(local=False,alias=alias(row["path"],row["name"]),source_sha256="a"*64,sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[match],unresolved=[],inventory=gfx_census([match],[]))
assert bundle(data,bytes(16)+raw)==MAGIC+native
print("PASS: optimized shadow quad retains original cleanup bytes and exact runtime vertex fixup")

# US ending locator is constrained by path, owner and a real witness.
path="levels/ending/leveldata.c";name="dl_cake_end_screen"
raw=RAW.pack(0xe7000000,0)+RAW.pack(0xb8000000,0);native=convert(raw,2,[])
off=REVIEWED_US_LOCATORS[path,name][1];images={64:bytes(off)+raw}
assert not named_matches(name,path,native,[],2,images,{})
assert not named_matches(name,"levels/intro/leveldata.c",native,[],2,images,{(owner(path),7):{64}})
assert named_matches(name,path,native,[],2,images,{(owner(path),7):{64}})=={v.sha(raw):(64,off)}
print("PASS: US ending named locator requires an independently witnessed segment")


# Region-independent Gfx lookup: original Fast3D othermode headers and
# split tile anchors must work even when the source suffix is not a valid
# offset in the local ROM. Synthetic commands, no real ROM bytes.
from deferred_commands import resolve as resolve_commands
legacy=[(0xe7000000,0),(0xba001402,0x00200000),(0xba001301,0),(0xba000c02,0),(0xb900031d,0),(0xb8000000,0)]
raw=b"".join(RAW.pack(*w) for w in legacy)
native=convert(raw,6,[])
row=dict(path="fixtures/title.c",name="fixture_dl_0A0065E8",count=6,pairs=[],fixups=[],sha256=v.sha(native))
row["alias"]=alias(row["path"],row["name"])
row=deferred_gfx_row(row,native)
assert resolve_commands([row],bytes(40)+raw,deferred_gfx_decode,8)[row["alias"]]==native
# Split fixture with deliberately relocated display list. The transformed
# plan must carry actual old-source anchors, not just a guessed address.
tile=(0xf5700000,(5<<14)|(6<<4))
load=(0xf3000000,(7<<24)|(2047<<12)|128)
block=[(0xfd700000,0x06000000),tile,(0xe6000000,0),load,(0xe7000000,0),tile,(0xf2000000,(252<<12)|124)]
second=block[:];second[0]=(block[0][0],block[0][1]+0x1000)
words=[(0x06000000,0x06001000)]+block+[(0x04700080,0x06002000),(0x06000000,0x06003000)]+second+[(0x06000000,0x06004000),(0x06000000,0x06005000),(0xb8000000,0)]
raw=b"".join(RAW.pack(*w) for w in words)
native=convert(transform_raw(raw,"joined-texture-2047"),13,[])
row=dict(path="actors/impact_smoke/model.inc.c",name="impact_smoke_seg6_dl_06062B38",count=13,pairs=[],fixups=[],sha256=v.sha(native))
row["alias"]=alias(row["path"],row["name"])
row=deferred_gfx_row(row,native)
assert any(p["kind"]=="joined-texture-2047" and p["anchors"] for p in row["plans"])
assert resolve_commands([row],bytes(48)+raw,deferred_gfx_decode,8)[row["alias"]]==native
bad=bytearray(raw);bad[8*10+7]^=8
rejected(lambda:resolve_commands([row],bytes(48)+bad,deferred_gfx_decode,8))
print("PASS: relocated title othermode and split impact texture lookup retains whole-list authentication")


# The US ROM lacks SH/CN title background render-state lists. Generate
# them from state macros, not from nonexistent original assets.
for name,values in (
    ("title_screen_bg_dl_0A0065E8",(0x00200000,0,0,0)),
    ("title_screen_bg_dl_0A006618",(0,0x00080000,0x00002000,0x00552078)),
):
    path="bin/title_screen_bg.c";words=[(0xe7000000,0)]+list(zip((0xba001402,0xba001301,0xba000c02,0xb900031d),values))+[(0xb8000000,0)]
    native=convert(b"".join(RAW.pack(*w) for w in words),6,[])
    row=dict(path=path,name=name,count=6,pairs=[],fixups=[],sha256=v.sha(native),alias=alias(path,name))
    row=deferred_gfx_row(row,native)
    assert row["transform"]=="generated-donor-control" and row["block"]==-1
    assert decode_row(row,b"")==native
    assert generated_control_recipe(name,"unreviewed/path.c") is None
print("PASS: US title control lists generated without nonexistent regional ROM bytes")
