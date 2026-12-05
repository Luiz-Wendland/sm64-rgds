#!/usr/bin/env python3
"""Real native scene-word and function/data fixup fixture (synthetic)."""
import os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from script_rom import *

source=r'''
#include <stdint.h>
#include <stddef.h>
typedef uintptr_t GeoLayout;
typedef uintptr_t LevelScript;
static const int mesh[]={1,2,3};
static int callback(void){return 42;}
#define GEO_SHADOW(a,b,c) 0x00000016,0x006400c8
#define GEO_OPEN_NODE() 4
#define GEO_DISPLAY_LIST(a,b) 0x00000115,(uintptr_t)(b)
#define GEO_ASM(a,b) 0x07180018,(uintptr_t)(b)
#define GEO_ANIMATED_PART(a,b,c,d,e) 0x00000113,0,(uintptr_t)(e)
#define GEO_CLOSE_NODE() 5
#define GEO_END() 1
static const GeoLayout scene[] = {
 GEO_SHADOW(0,200,100),
 GEO_OPEN_NODE(),
 GEO_DISPLAY_LIST(1,mesh),
 GEO_ASM(0x718,callback),
 GEO_ANIMATED_PART(1,0,0,0,NULL),
 GEO_CLOSE_NODE(),
 GEO_END(),
};
uintptr_t word(int i){return scene[i];}
uintptr_t expected_mesh(void){return (uintptr_t)mesh;}
uintptr_t expected_callback(void){return (uintptr_t)callback;}
'''
path="actors/fixture/geo.inc.c"
d=list(declarations(source))[0];roles,ptrs=d["shape"]
assert roles=="HSHHPHPHSZHH" and ptrs==[(4,"mesh"),(6,"callback")]
raw=bytes.fromhex("16000000 00c80064 04000000 15010000 07000010 18000718 80201000 13010000 00000000 00000000 05000000 01000000")
native=convert(raw,roles)
assert struct.unpack("<12Q",native)==(0x16,0x6400c8,4,0x115,0,0x07180018,0,0x113,0,0,5,1)
# Independent command layout: bytes 18 00 07 18 => BBH 0x07180018.
# The fixture checks both data and function references, plus null pointers.
row=dict(path=path,name="scene",ctype="GeoLayout",local=True,source_sha256=v.sha(source.encode()),alias=alias(path,"scene"),block=-1,offset=0,roles=roles,fixups=[list(x) for x in ptrs],raw_sha256=v.sha(raw),sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=census([row],[]))
assert bundle(data,raw)==MAGIC+native
assert roles_for("LevelScript","AREA(1,scene),TERRAIN(col),END_AREA(),RETURN(),")[0]=="BPHPHH"
assert roles_for("LevelScript","OBJECT(1,0,0,0,0,0,0,0,bhv),")[0]=="OSSSWPM"
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-scripts.inc").write_text(header([row]))
    (p/"source.c").write_text(rewrite(source,path,[row]))
    (p/"main.c").write_text(r'''
#include <stdint.h>
#include <stdlib.h>
#include <assert.h>
#include <string.h>
uintptr_t word(int);
uintptr_t expected_mesh(void);
uintptr_t expected_callback(void);
void banana_rom_scripts_init(void);
static int reject;
void sys_fatal(const char *s,...){(void)s;assert(reject && !word(0) && !word(4));exit(0);}
int main(int argc,char **argv){
    assert(argc==2);reject=!strcmp(argv[1],"reject");
    assert(!word(0)&&!word(4));
    banana_rom_scripts_init();
    assert(!reject && word(0)==0x16 && word(4)==expected_mesh() && word(5)==0x07180018 && word(6)==expected_callback() && !word(9) && word(11)==1);
    return 0;
}
''')
    cc=os.environ.get("TEST_CC","gcc");elf=p/"game"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_SCRIPTS=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_scripts.c"),"-Wl,-T,"+str(ROOT/"tools/banana_scripts.ld"),"-o",str(elf)],check=True)
    # Compile the original fixture independently and compare the exact
    # canonical native command words, including the two pointer roles.
    (p/"original.c").write_text(source+"\nint main(void){return word(0)==0;}\n")
    orig=p/"original"
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(p/"original.c"),"-o",str(orig)],check=True)
    e=Elf(orig);syms=symbols(e)
    reference,fixups=canonical(contents(e,syms["scene"][0][:4]),roles,ptrs,syms)
    assert reference==native and fixups==row["fixups"]
    verify(elf,data,allow_host=cc=="gcc")
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    cache=p/"scripts.arm64";cache.write_bytes(bundle(data,raw));subprocess.run(cmd+["accept"],cwd=p,check=True)
    for bad in [MAGIC+native[:-1],MAGIC+native[:-1]+b"x",MAGIC+native+b"x"]:
        cache.write_bytes(bad);subprocess.run(cmd+["reject"],cwd=p,check=True)
    cache.unlink();subprocess.run(cmd+["reject"],cwd=p,check=True)
print("PASS: scene script field conversion, pointer fixups and authenticated native restoration")

# Actor animation descriptors share the same authenticated 64-bit fixup
# loader. Prove the mixed-width ABI and exact restoration separately.
animsource=r'''
#include <stdint.h>
struct Animation { int16_t flags,divisor,start,loop,end,joints; const int16_t *values; const uint16_t *index; uint32_t length; };
static const int16_t values[]={-1,2,3};
static const uint16_t indices[]={1,2,3};
static const struct Animation animation={1,2,0,0,30,4,values,indices,0};
uintptr_t animptr(int i){return i?(uintptr_t)animation.index:(uintptr_t)animation.values;}
uintptr_t target(int i){return i?(uintptr_t)indices:(uintptr_t)values;}
int animend(void){return animation.end;}
'''
d=list(animation_declarations(animsource))[0]
roles,ptrs=d["shape"]
assert roles==ANIM_ROLES and ptrs==[(2,"values"),(3,"indices")]
raw=struct.pack(">6hIII",1,2,0,0,30,4,0x06000200,0x06000300,0)
native=convert(raw,roles)
assert len(native)==40 and struct.unpack("<6h4xQQI4x",native)==(1,2,0,0,30,4,0,0,0)
path="actors/fixture/anims/data.inc.c"
row=dict(path=path,name="animation",ctype="struct Animation",local=True,source_sha256=v.sha(animsource.encode()),alias=alias(path,"animation"),block=-1,offset=0,roles=roles,fixups=[list(x) for x in ptrs],raw_sha256=v.sha(raw),sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=census([row],[]))
assert bundle(data,raw)==MAGIC+native
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-scripts.inc").write_text(header([row]))
    (p/"source.c").write_text(rewrite(animsource,path,[row]))
    (p/"main.c").write_text(r'''
#include <stdint.h>
#include <stdlib.h>
#include <assert.h>
uintptr_t animptr(int),target(int);
int animend(void);
void banana_rom_scripts_init(void);
void sys_fatal(const char *s,...){(void)s;abort();}
int main(void){assert(!animend()&&!animptr(0));banana_rom_scripts_init();assert(animend()==30&&animptr(0)==target(0)&&animptr(1)==target(1));return 0;}
''')
    cc=os.environ.get("TEST_CC","gcc");elf=p/"game"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_SCRIPTS=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_scripts.c"),"-Wl,-T,"+str(ROOT/"tools/banana_scripts.ld"),"-o",str(elf)],check=True)
    verify(elf,data,allow_host=cc=="gcc")
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    (p/"scripts.arm64").write_bytes(bundle(data,raw));subprocess.run(cmd,cwd=p,check=True)
print("PASS: exact mixed-width animation descriptors and independently linked array pointers")

# Two scene lists have identical scalar commands but different linked
# display lists. An independently matched scene proves the segment base.
raw1=bytes.fromhex("15010000 07001000 01000000")
raw2=bytes.fromhex("15010000 07002000 01000000")
assert convert(raw1,"HPH")==convert(raw2,"HPH")
row={"ctype":"GeoLayout","name":"bob_geo_000020","path":"levels/bob/geo.c","roles":"HPH","fixups":[[1,"mesh"]]}
bases=scene_witnesses([{"ctype":"GeoLayout","name":"bob_geo_000040","path":"levels/bob/geo.c","block":-1,"offset":0x140}])
images={-1:bytes(0x120)+raw1+raw2}
match=named_scene_match(row,convert(raw1,"HPH"),images,bases,{"mesh":0x07001000})
assert match["block"]==-1 and match["offset"]==0x120 and match["raw_sha256"]==v.sha(raw1)
assert named_scene_match(row,convert(raw1,"HPH"),images,bases,{"mesh":0x07002000}) is None
assert named_scene_match(row,convert(raw1,"HPH"),images,{(("levels","bob")):{(-1,0x100),(-1,0x10c)}},{}) is None
print("PASS: exact scene address witnesses and original display-list pointer cross-check")

# Original N64 object and model commands have fewer words than the donor.
role,fix=roles_for("LevelScript","OBJECT(0x45,1,2,3,4,5,6,7,bhv),LOAD_MODEL_FROM_DL(0x123,mesh,3),RETURN(),")
assert role=="OSSSWPMC PTH".replace(" ","") and fix==[(5,"bhv"),(8,"mesh")]
raw=bytes.fromhex("24181f45 00010002 00030004 00050006 00000007 13000020 21083123 07004000 07040000")
native=convert(raw,role)
assert struct.unpack("<11Q",native)==(0x001f1c24,0x00020001,0x00040003,0x00060005,7,0,0x45,0x00000c21,0,0x01230003,0x407)
words=reverse_words(native,role)
assert b"".join(x if x is not None else bytes(4) for x in words)==raw[:20]+bytes(4)+raw[24:28]+bytes(4)+raw[32:]
assert check_pointer_witnesses(raw,[list(x) for x in fix],{"bhv":0x13000020,"mesh":0x07004000},role)
assert not check_pointer_witnesses(raw,[list(x) for x in fix],{"mesh":0x07004100},role)
role,fix=roles_for("LevelScript","EXECUTE(7,start,end,entry),LOAD_MIO0(7,start,end),RETURN(),")
assert role=="LDDPLDDH" and fix==[(3,"entry")]
raw=bytes.fromhex("00100007 00100000 00120000 0e000100 180c0007 00120000 00130000 07040000")
native=convert(raw,role)
assert struct.unpack("<8Q",native)==(0x1000,0,0,0,0xc18,0,0,0x407)
assert raw_extent(role)==len(raw)
print("PASS: original level object/model expansion and native segmented-memory load normalization")

scene_raw_a=bytes.fromhex("15010000 07001000 01000000")
scene_raw_b=bytes.fromhex("15010000 07002000 01000000")
scene_native=convert(scene_raw_a,"HPH")
assert scene_native==convert(scene_raw_b,"HPH")
choices={v.sha(scene_raw_a):(-1,0),v.sha(scene_raw_b):(-1,12)}
row={"ctype":"GeoLayout","name":"bob_geo_000000","path":"levels/bob/geo.c","roles":"HPH","fixups":[[1,"mesh"]]}
chosen=select_equivalent(row,choices,{-1:scene_raw_a+scene_raw_b},scene_native,lambda x:convert(x,"HPH"),12)
assert chosen["match_kind"]=="canonical-equivalent" and chosen["offset"]==0
assert not scene_witnesses([chosen]) and census([chosen],[])["canonical_equivalent"]==1
print("PASS: exact canonical scene reconstruction does not assert original pointer provenance")

# Enumerating initializer conditionals is bounded, and native reference
# pointers distinguish active shapes without guessing build flags.
assert len(v.conditional_variants("a\n#if X\nb\n#elif Y\nc\n#else\nd\n#endif\ne\n"))==3
assert set(v.conditional_variants("#if X\na\n#endif\n"))=={"","a\n"}
try:v.conditional_variants("#if X\na\n")
except ValueError:pass
else:raise AssertionError("unbalanced condition accepted")
decl_source=r'''
#include <stdint.h>
typedef uintptr_t LevelScript;
extern const int target_a[],target_b[];
#define JUMP(x) 0x805,(uintptr_t)(x)
#define RETURN() 0x407
static const LevelScript script_func_local_1[]={
#ifdef CHOICE
 JUMP(target_a),
#else
 JUMP(target_b),
#endif
 RETURN(),
};
uintptr_t exposed(void){return script_func_local_1[1];}
'''
d=list(declarations(decl_source))[0]
assert len(source_shapes(d))==2
assert convert(bytes.fromhex("ffffffff"),"N")==struct.pack("<q",-1)
assert reverse_words(struct.pack("<q",-1),"N")==[bytes.fromhex("ffffffff")]
assert native_shape(struct.pack("<q",-1),"W")=="N"
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    (p/"one.c").write_text(decl_source.replace("exposed","one"))
    (p/"two.c").write_text(decl_source.replace("exposed","two"))
    (p/"main.c").write_text("const int target_a[]={1};const int target_b[]={2};int main(void){return 0;}\n")
    cc=os.environ.get("TEST_CC","gcc")
    subprocess.run([cc,"-O0","-fno-pie","-DCHOICE","-c",str(p/"one.c"),"-o",str(p/"one.o")],check=True)
    subprocess.run([cc,"-O0","-fno-pie","-c",str(p/"two.c"),"-o",str(p/"two.o")],check=True)
    subprocess.run([cc,"-no-pie",str(p/"one.o"),str(p/"two.o"),str(p/"main.c"),"-o",str(p/"game")],check=True)
    e=Elf(p/"game");syms=symbols(e);linked=syms["script_func_local_1"]
    assert len(linked)==2
    # A file with both possible targets cannot be assigned to either TU
    # without additional evidence. Distinct source expressions resolve it.
    a=list(declarations(decl_source.replace("#ifdef CHOICE\n JUMP(target_a),\n#else\n JUMP(target_b),\n#endif"," JUMP(target_a),")))[0]
    b=list(declarations(decl_source.replace("#ifdef CHOICE\n JUMP(target_a),\n#else\n JUMP(target_b),\n#endif"," JUMP(target_b),")))[0]
    defs=[("levels/a/script.c","a"*64,a),("levels/b/script.c","b"*64,b)]
    found,reason=bind_definitions(e,defs,linked,syms)
    assert reason is None and len(found)==2
    assert {x[0]:x[5][0][1] for x in found}=={"levels/a/script.c":"target_a","levels/b/script.c":"target_b"}
    found,reason=bind_definitions(e,[("levels/a/script.c","a"*64,d),("levels/b/script.c","b"*64,d)],linked,syms)
    assert not found and reason
print("PASS: conditional script shapes, signed LP64 words, and unique repeated local symbol bindings")

# Real donor levels/scripts.c has fixed-size static tentative declarations
# before the defining initializer. Rewriting only the definition leaves
# GCC emitting a second object. Ensure forward references still bind to
# the local assembler reservation, with no compiler-generated payload.
forward=r'''
#include <stdint.h>
typedef uintptr_t LevelScript;
static const LevelScript script_L1[2];
#define JUMP(target) 0x805,(uintptr_t)(target)
#define RETURN() 0x407
static const LevelScript target[]={RETURN(),};
uintptr_t read_forward(int i){return script_L1[i];}
static const LevelScript script_L1[]={JUMP(target),};
'''
path="levels/scripts.c"
native=convert(bytes.fromhex("05080000 15001000"),"HP")
row=dict(path=path,name="script_L1",ctype="LevelScript",local=True,source_sha256=v.sha(forward.encode()),alias=alias(path,"script_L1"),block=-1,offset=0,roles="HP",fixups=[[1,"target"]],raw_sha256=v.sha(bytes.fromhex("05080000 15001000")),sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=census([row],[]))
rewritten=rewrite(forward,path,[row])
assert "static const LevelScript script_L1[2];" not in rewritten
assert "extern const LevelScript script_L1[2];" in rewritten
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-scripts.inc").write_text(header([row]))
    (p/"source.c").write_text(rewritten)
    (p/"main.c").write_text(r'''
#include <stdint.h>
#include <stdlib.h>
#include <assert.h>
uintptr_t read_forward(int);
void banana_rom_scripts_init(void);
void sys_fatal(const char *s,...){(void)s;abort();}
int main(void){assert(!read_forward(0));banana_rom_scripts_init();assert(read_forward(0)==0x805&&read_forward(1));assert(*(const uintptr_t*)read_forward(1)==0x407);return 0;}
''')
    cc=os.environ.get("TEST_CC","gcc");elf=p/"game"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_SCRIPTS=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_scripts.c"),"-Wl,-T,"+str(ROOT/"tools/banana_scripts.ld"),"-o",str(elf)],check=True)
    verify(elf,data,allow_host=cc=="gcc")
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    (p/"scripts.arm64").write_bytes(MAGIC+native)
    subprocess.run(cmd,cwd=p,check=True)
print("PASS: fixed-size static forward declarations keep local script bindings without duplicate objects")

# Optimized shadow IDs are mapped from the original N64 enum, not from a
# new shadow-size/solidity payload. Legacy unoptimized reference stays H.
for old,new in SHADOW_IDS.items():
    raw=struct.pack(">BBHHH",0x16,0,old,0x96,100)
    canonical=convert(raw,"YS")
    assert struct.unpack("<QQ",canonical)==(0x16|(new<<16),0x00640096)
    assert native_shape(canonical,"HS","GeoLayout")=="YS"
    assert reverse_words(canonical,"YS")==[None,raw[4:]]
    assert native_shape(canonical,"HS","LevelScript")=="HS"
    assert convert(raw,"HS")!=canonical
assert native_shape(convert(bytes.fromhex("16000001 00960064"),"HS"),"HS","GeoLayout")=="HS"
try:convert(bytes.fromhex("16000003 00960064"),"YS")
except ValueError:pass
else:raise AssertionError("unknown original shadow ID accepted")
print("PASS: exact optimized-shadow enum normalization without changing size or solidity")

# Repeated short/identical arrays may have a representative recipe in a
# different ROM block. Follow the descriptor's actual segment offsets,
# requiring both full array digests and all descriptor fields to agree.
import array_rom
values_raw=struct.pack(">3h",-7,11,19)
indices_raw=struct.pack(">4H",1,0,2,1)
values=dict(ctype="s16",count=3,block=100,offset=0,sha256=v.sha(array_rom.swap(values_raw,2)))
indices=dict(ctype="u16",count=4,block=200,offset=0,sha256=v.sha(array_rom.swap(indices_raw,2)))
raw=struct.pack(">6hIII",1,2,0,0,30,4,0x06000040,0x06000060,0)
native=convert(raw,ANIM_ROLES)
image=bytearray(128)
image[8:32]=raw
image[64:70]=values_raw
image[96:104]=indices_raw
images={100:values_raw,200:indices_raw,300:bytes(image)}
assert animation_matches(native,values,indices,images)=={v.sha(raw):(300,8)}
bad=bytearray(image);bad[69]^=1
assert not animation_matches(native,values,indices,{300:bytes(bad)})
bad=bytearray(image);bad[103]^=1
assert not animation_matches(native,values,indices,{300:bytes(bad)})
bad=bytearray(image);bad[24]=5
assert not animation_matches(native,values,indices,{300:bytes(bad)})
# Two distinct original descriptors remain ambiguous, even when the
# independently linked target bytes are identical.
other=bytearray(image)
other[8:32]=struct.pack(">6hIII",1,2,0,0,30,4,0x06000042,0x06000060,0)
other[66:72]=values_raw
assert len(animation_matches(native,values,indices,{300:bytes(image),400:bytes(other)}))==2
print("PASS: animation pointer-target full-array provenance across duplicate ROM occurrences")

# Preserve the earlier independently matched descriptor when a duplicate
# byte-equivalent target pair introduces another possible raw candidate.
preferred_values=dict(values,block=300,offset=64)
preferred_indices=dict(indices,block=300,offset=96)
assert animation_matches(native,preferred_values,preferred_indices,
                         {300:bytes(image),400:bytes(other)})=={v.sha(raw):(300,8)}

# Baked tree-shadow decals are intentionally omitted in the pinned donor.
# Preserve all other GeoLayout words and pointer identities exactly.
row=dict(path="levels/bob/areas/1/geo.inc.c",name="bob_geo_000488",ctype="GeoLayout",roles="HHPH",fixups=[[2,"mesh"]])
marker=shadow_command(row)
raw=bytes.fromhex("04000000")+marker+bytes.fromhex("15010000 07004390 01000000")
native=convert(raw[:4]+raw[12:],row["roles"])
match=reviewed_shadow_match(row,native,{64:bytes(16)+raw},{"mesh":0x07004390})
assert match is not None and match["offset"]==16 and match["transform"]=="omit-baked-tree-shadow"
assert row_extent(match)==len(raw) and row_convert(match,raw)==native
assert not reviewed_shadow_match(row,native,{64:bytes(16)+raw},{"mesh":0x07004398})
assert not reviewed_shadow_match(dict(row,name="unknown"),native,{64:raw},{})
assert not scene_witnesses([match])
assert not reviewed_shadow_match(row,native,{64:raw[:-4]+bytes(4)},{})
print("PASS: reviewed baked tree-shadow removal preserves remaining scene commands and native pointer witnesses")

# Pinned donor model IDs in WF and TTM were renumbered; identify these
# commands by the actual source macro names and reverse only those fields.
roles,ptrs=roles_for("LevelScript","LOAD_MODEL_FROM_GEO(MODEL_WF_TOWER_TRAPEZOID_PLATORM,geo),LOAD_MODEL_FROM_GEO(MODEL_TTM_SLIDE_EXIT_PODIUM,geo),")
assert roles=="JPKP" and ptrs==[(1,"geo"),(3,"geo")]
raw=bytes.fromhex("2208002c 07000100 2208007b 07000200")
native=convert(raw,roles)
assert struct.unpack("<4Q",native)==(0x003b0822,0,0x003b0822,0)
assert reverse_words(native,roles)==[raw[:4],None,raw[8:12],None]
roles,ptrs=roles_for("LevelScript","OBJECT(MODEL_TTM_SLIDE_EXIT_PODIUM,0,0,0,0,0,0,0,bhv),")
assert roles=="QSSSWPM"
raw=bytes.fromhex("24181f7b 00000000 00000000 00000000 00000000 13000020")
native=convert(raw,roles)
assert struct.unpack_from("<Q",native,48)==(59,) and reverse_words(native,roles)[0]==raw[:4]
roles,ptrs=roles_for("LevelScript","WHIRLPOOL(0,ALL_ACTS,0,0,0,0),WHIRLPOOL(1,ACT_2|ACT_3|ACT_4|ACT_5|ACT_6,0,0,0,0),")
assert roles=="USSVSS"
raw=bytes.fromhex("3b0c0000 00000000 00000000 3b0c0102 00000000 00000000")
native=convert(raw,roles)
assert native[:4]==bytes.fromhex("3b0c003f") and native[24:28]==bytes.fromhex("3b0c013e")
assert b"".join(reverse_words(native,roles))==raw
try:convert(bytes.fromhex("3b0c0103 00000000 00000000"),"VSS")
except ValueError:pass
else:raise AssertionError("unexpected original whirlpool condition accepted")
print("PASS: exact reviewed WF/TTM model IDs and DDD/JRB whirlpool act masks")

# Widescreen menu and runtime tree-shadow/fade layouts are native donor
# expansions of reviewed original commands, not guessed ROM byte matches.
row=dict(path="levels/menu/geo.c",name="geo_menu_copy_button",ctype="GeoLayout",
         roles="HHHWHHPHHPHPHHHH",fixups=[[6,"geo_switch_anim_state"],[9,"dl_menu_copy_button"],[11,"dl_menu_copy_button_dynamic"]])
raw,native=reviewed_branch_recipe(row)
assert raw==bytes.fromhex("0b000000 04000000 1d000000 00080000 04000000 15010000 070061f8 05000000 05000000 01000000")
assert len(native)==16*8 and struct.unpack_from("<Q",native,5*8)==(0x0002000e,)
match=reviewed_shadow_match(row,native,{-1:bytes(8)+raw},{})
assert match is not None and match["transform"]=="reviewed-geo-branches" and match["offset"]==8
assert row_extent(match)==40 and row_convert(match,raw)==native
assert reviewed_shadow_match(row,native,{-1:raw[:-4]+bytes(4)},{}) is None
assert reviewed_branch_recipe(dict(row,fixups=[[6,"wrong"]]+row["fixups"][1:])) is None
assert reviewed_shadow_match(row,native[:-1]+bytes([1]),{-1:raw},{}) is None
row=dict(path="actors/tree/geo.inc.c",name="snow_tree_geo",ctype="GeoLayout",
         roles="HHYSHHPHPHHPHPHHHH",
         fixups=[[6,"geo_update_layer_transparency"],[8,"geo_switch_anim_state"],[11,"tree_seg3_dl_snowy_pine"],[13,"tree_seg3_dl_snowy_pine_transparent"]])
raw,native=reviewed_branch_recipe(row)
assert raw==bytes.fromhex("20000320 04000000 15040000 03032088 05000000 01000000")
assert struct.unpack_from("<2Q",native,16)==(0x80016,0xf00050)
match=reviewed_shadow_match(row,native,{12:raw},{})
assert match is not None and row_extent(match)==24 and row_convert(match,raw)==native
print("PASS: reviewed menu branches and tree-shadow/opacity GeoLayouts preserve exact native commands and fixups")

# Donor-only segment loads and a background node are insertions, not
# changes to the original level/scene command stream. Use synthetic
# segmented addresses; no ROM or private inputs are required.
def check_inserted(row,raw,insert_at,insert,original_roles,witnesses):
    native0=convert(raw,original_roles)
    native=native0[:8*insert_at]+insert+native0[8*insert_at:]
    match=reviewed_insertion_match(row,native,{-1:bytes(16)+raw},witnesses)
    assert match is not None and match["offset"]==16
    assert row_extent(match)==len(raw) and row_convert(match,raw)==native
    assert reviewed_insertion_match(row,native[:8*insert_at]+bytes(len(insert))+native[8*insert_at+len(insert):],{-1:raw},witnesses) is None
    assert reviewed_insertion_match(dict(row,name="unreviewed"),native,{-1:raw},witnesses) is None
    assert reviewed_insertion_match(row,native,{-1:raw[:-4]},witnesses) is None
    contract=dict(match,local=False,source_sha256="a"*64,alias=alias(row["path"],row["name"]),sha256=v.sha(native))
    data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[contract],unresolved=[],inventory=census([contract],[]))
    assert bundle(data,bytes(16)+raw)==MAGIC+native
    try:bundle(data,bytes(16)+raw[:-1]+bytes([raw[-1]^1]))
    except ValueError:pass
    else:raise AssertionError("changed original script accepted")
    return native
raw=bytes.fromhex("1b040000 180c0007 00100000 00101000 1a0c0009 00102000 00103000 180c0006 00104000 00105000 170c000d 00106000 00107000 1d040000 22080031 0e000100 02040000")
row=dict(path="levels/castle_inside/script.c",name="level_castle_inside_entry",ctype="LevelScript",
         roles="H"+"LDD"*6+"HHPH",fixups=[[21,"mesh"]])
insert=struct.pack("<6Q",0x0c18,0,0,0x0c17,0,0)
native=check_inserted(row,raw,13,insert,"H"+"LDD"*4+"HHPH",{"mesh":0x0e000100})
assert not reviewed_insertion_match(row,native,{-1:raw},{"mesh":0x0e000104})
# The synthetic scene uses the same original/native command shapes.
raw=bytes.fromhex("0800000a 00a00078 00a00078 04000000 0c000000 04000000 09000064 04000000 18000000 80200000 05000000 01000000")
row=dict(path="levels/ending/geo.c",name="ending_geo_000050",ctype="GeoLayout",
         roles="HSS"+"H"*5+"HZHPHH",fixups=[[11,"geo_exec_cake_end_screen"]])
check_inserted(row,raw,8,struct.pack("<2Q",0x00010019,0),
               "HSS"+"H"*5+"HPHH",{"geo_exec_cake_end_screen":0x80200000})
print("PASS: reviewed Castle segment-load and ending-background insertions preserve every original command")

# These PC-specific control-flow additions are generated from reviewed
# source logic, with no original ROM address claimed.
for path,name,roles,fixups in [
    ("levels/menu/script.c","level_main_menu_entry_1_skip","HLDDP",[[4,"level_main_scripts_entry"]]),
    ("levels/menu/script.c","level_main_menu_entry_2_skip","H",[]),
    ("levels/intro/script.c","level_intro_mario_head_regular","HP",[[1,"level_intro_mario_head_regular_skip"]]),
    ("levels/intro/script.c","level_intro_mario_head_dizzy","HP",[[1,"level_intro_mario_head_dizzy_skip"]]),
    ("levels/intro/script.c","level_intro_mario_head_regular_skip","HHHPBWPBWPLDDP",[[3,"lvl_intro_update"],[6,"script_intro_L1"],[9,"script_intro_L2"],[13,"level_main_menu_entry_1"]]),
    ("levels/intro/script.c","level_intro_mario_head_dizzy_skip","HHHPBWPBWPLDDP",[[3,"lvl_intro_update"],[6,"script_intro_L1"],[9,"script_intro_L2"],[13,"level_intro_splash_screen"]]),
]:
    row=dict(path=path,name=name,ctype="LevelScript",roles=roles,fixups=fixups,
             transform="generated-pc-control",block=-1,offset=0,raw_sha256=v.sha(b""),
             local=False,source_sha256="a"*64,alias=alias(path,name))
    native=generated_control(row)
    assert native is not None and len(native)==8*len(roles)
    row["sha256"]=v.sha(native)
    contract=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[row],unresolved=[],inventory=census([row],[]))
    assert contract["inventory"]["generated"]==1
    assert row_extent(row)==0 and bundle(contract,b"")==MAGIC+native
    assert generated_control(dict(row,name="not_reviewed")) is None
    try:row_convert(row,b"unexpected")
    except ValueError:pass
    else:raise AssertionError("generated script accepted payload")
    bad=dict(row,raw_sha256="f"*64)
    try:validate(dict(contract,rows=[bad]))
    except ValueError:pass
    else:raise AssertionError("generated script accepted fake original digest")
print("PASS: six reviewed PC menu/intro routing scripts have zero ROM input")

# Reviewed actor changes preserve the entire surrounding original graph.
# The new eye switch must not accidentally bind to another original DL.
for row,raw,old_roles,known in [
    (dict(path="actors/whomp/geo.inc.c",name="whomp_geo",ctype="GeoLayout",
          roles="HHHSHHSH",fixups=[]),
     bytes.fromhex("200007d0 04000000 11000000 0000ffce 04000000 16000033 00b40000 01000000"),
     "HHHSHHSH",{}),
    (dict(path="actors/king_bobomb/geo.inc.c",name="king_bobomb_geo",ctype="GeoLayout",
          roles="HHPHHSPHSPHHSPH",
          fixups=[[2,"geo_switch_anim_state"],[6,"king_bobomb_dl_eyes"],[9,"king_bobomb_dl_eyes_blink"],[13,"body"]]),
     bytes.fromhex("04000000 13040000 00000000 0500b2d0 13010000 00000000 0500b418 01000000"),
     "HHSPHSPH",{"body":0x0500b418}),
]:
    plan=reviewed_substitution(row)
    assert plan is not None
    at,span,roles,fixups,guard,old,new=plan
    assert roles==old_roles
    original=convert(raw,roles)
    native=original[:8*at]+new+original[8*at+len(old):]
    match=reviewed_substitution_match(row,native,{-1:bytes(16)+raw},known)
    assert match is not None and match["offset"]==16
    assert row_extent(match)==len(raw) and row_convert(match,raw)==native
    assert reviewed_substitution_match(row,native[:-1]+bytes([1]),{-1:raw},known) is None
    corrupt=bytearray(raw);corrupt[4*at+len(guard)-1]^=1
    assert reviewed_substitution_match(row,native,{-1:bytes(corrupt)},known) is None
    try:row_convert(match,bytes(corrupt))
    except ValueError:pass
    else:raise AssertionError("altered original actor command accepted")
    contract=dict(match,local=False,source_sha256="a"*64,alias=alias(row["path"],row["name"]),sha256=v.sha(native))
    data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[contract],unresolved=[],inventory=census([contract],[]))
    assert bundle(data,bytes(16)+raw)==MAGIC+native
print("PASS: Whomp shadow scale and King Bob-omb blinking layout preserve authenticated original geometry")

# Optional Goddard head opcode and the reviewed ending loop interior
# pointer. No other pointer expression is admitted by the contract.
assert roles_for("LevelScript","LOAD_MARIO_HEAD(REGULAR_FACE),EXIT(),")==("HH",[])
assert roles_for("LevelScript","JUMP(level_ending_entry+17),")==("HP",[(1,"level_ending_entry + 17")])
for expr in ("level_ending_entry+18","other+17","&level_ending_entry[17]"):
    try:roles_for("LevelScript","JUMP("+expr+"),")
    except ValueError:pass
    else:raise AssertionError("unreviewed interior script pointer accepted")
row=dict(path="levels/ending/script.c",name="level_ending_entry",ctype="LevelScript",
         local=False,source_sha256="a"*64,alias=alias("levels/ending/script.c","level_ending_entry"),
         roles="H"*18+"HP",fixups=[[19,"level_ending_entry + 17"]],block=-1,offset=0)
raw=bytes.fromhex("07040000")*18+bytes.fromhex("05080000 15000044")
native=convert(raw,row["roles"])
row.update(raw_sha256=v.sha(raw),sha256=v.sha(native))
data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[row],unresolved=[],inventory=census([row],[]))
assert bundle(data,raw)==MAGIC+native
assert check_pointer_witnesses(raw,row["fixups"],{"level_ending_entry":0x15000000},row["roles"])
assert not check_pointer_witnesses(raw,row["fixups"],{"level_ending_entry":0x15000004},row["roles"])
for bad in (dict(row,path="levels/other/script.c",alias=alias("levels/other/script.c",row["name"])),dict(row,fixups=[[19,"level_ending_entry + 18"]])):
    try:validate(dict(data,rows=[bad]))
    except ValueError:pass
    else:raise AssertionError("invalid interior pointer contract accepted")
print("PASS: exact reviewed ending loop index and optional head command shape")
