#!/usr/bin/env python3
"""Native source-only metadata export followed by synthetic ROM matching."""
import copy
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import vertex_rom as v
import array_rom as a
import gfx_rom as g
import script_rom as s

def rejected(f):
    try:f()
    except ValueError:return
    raise AssertionError("invalid deferred command accepted")

source=r'''
#include <stdint.h>
typedef struct { uintptr_t w0,w1; } Gfx;
typedef uintptr_t GeoLayout;
typedef uintptr_t LevelScript;
typedef int16_t s16;
typedef uint16_t u16;
struct Animation { s16 a,b,c,d,e,f; const s16 *values; const u16 *indices; uint32_t length; };
const int points[3]={4,5,6};
#define gsSPVertex(a,b,c) {0x01003006,(uintptr_t)(a)}
#define gsSP2Triangles(a,b,c,d,e,f,g,h) {0x06000204,0x00040200}
#define gsDPPipeSync() {0xe7000000,0}
#define gsSPEndDisplayList() {0xdf000000,0}
const Gfx fixture_gfx[] = {
    gsSPVertex(points,3,0), gsSP2Triangles(0,1,2,0,2,1,0,0),
    gsDPPipeSync(), gsSPEndDisplayList(),
};
#define GEO_NODE_START() 0x0b
#define GEO_OPEN_NODE() 4
#define GEO_DISPLAY_LIST(a,b) 0x115,(uintptr_t)(b)
#define GEO_CLOSE_NODE() 5
#define GEO_END() 1
const GeoLayout fixture_scene[] = {
    GEO_NODE_START(), GEO_OPEN_NODE(), GEO_DISPLAY_LIST(1,fixture_gfx), GEO_CLOSE_NODE(), GEO_END(),
};
#define EXIT() 0x0402
const LevelScript fixture_level[] = { EXIT(), };
const s16 fixture_values[] = { -7, 11, 19 };
const u16 fixture_indices[] = { 1, 0, 2, 1 };
const struct Animation fixture_anim = { 1,2,0,0,30,4,fixture_values,fixture_indices,0 };
int main(void){return fixture_gfx[0].w0==0;}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td);f=p/"actors/fixture/model.inc.c";f.parent.mkdir(parents=True);f.write_text(source)
    cc=os.environ.get("TEST_CC","gcc");ref=p/"reference.elf"
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(f),"-o",str(ref)],check=True)
    arrays=a.export(p,ref,allow_host=cc=="gcc")
    gfx=g.export(p,ref,allow_host=cc=="gcc")
    scripts=s.export(p,ref,arrays=arrays,gfx=gfx,allow_host=cc=="gcc")
    assert gfx["inventory"]["deferred"]==1 and not gfx["unresolved"],gfx["unresolved"]
    assert scripts["inventory"]["deferred"]==3 and not scripts["unresolved"],scripts["unresolved"]
    # The reference and every manifest are created BEFORE a ROM exists.
    rawgfx=b"".join(g.RAW.pack(*x) for x in [(0x04200030,0x03000010),(0xbf000000,0x00000a14),(0xbf000000,0x00140a00),(0xe7000000,0),(0xb8000000,0)])
    rawgeo=bytes.fromhex("0b000000 04000000 15010000 03000020 05000000 01000000")
    rawlevel=bytes.fromhex("02040000")
    rawanim=struct.pack(">6hIII",1,2,0,0,30,4,0x03000100,0x03000110,0)
    vals=struct.pack(">3h",-7,11,19);inds=struct.pack(">4H",1,0,2,1)
    decoded=bytearray(512)
    for off,value in [(0x20,rawgfx),(0x60,rawgeo),(0x90,rawlevel),(0x100,vals),(0x110,inds),(0x140,rawanim)]:
        decoded[off:off+len(value)]=value
    flags=b"\xff"*((len(decoded)+7)//8)
    def compressed(data):
        return struct.pack(">4sIII",b"MIO0",len(data),16+len(flags),16+len(flags))+flags+bytes(data)
    rom=compressed(decoded)
    assert g.bundle(gfx,rom)==g.MAGIC+g.convert(rawgfx,4,[1])
    expected={"fixture_scene":rawgeo,"fixture_level":rawlevel,"fixture_anim":rawanim}
    assert s.bundle(scripts,rom)==s.MAGIC+b"".join(s.convert(expected[row["name"]],row["roles"]) for row in scripts["rows"])
    for contract in (gfx,scripts):
        assert all(row["block"]==v.deferred.DEFERRED and "raw_sha256" not in row and row["plans"] for row in contract["rows"])
        assert rawgfx.hex() not in json.dumps(contract)
    bad=copy.deepcopy(gfx);bad["rows"][0]["plans"][0]["extent"]+=8
    rejected(lambda:g.validate(bad))
    bad=copy.deepcopy(scripts);anim=next(row for row in bad["rows"] if row["name"]=="fixture_anim")
    anim["array_refs"][0]["count"]=0
    rejected(lambda:s.validate(bad))
    corrupt=bytearray(decoded);corrupt[0x100]^=1
    rejected(lambda:s.bundle(scripts,compressed(corrupt)))
    corrupt=bytearray(decoded);corrupt[0x20+3]^=1
    rejected(lambda:g.bundle(gfx,compressed(corrupt)))
    # Reviewed branch expansion has no runtime source C dependency.
    row=dict(path="levels/menu/geo.c",name="geo_menu_copy_button",ctype="GeoLayout",
        roles="HHHWHHPHHPHPHHHH",fixups=[[6,"geo_switch_anim_state"],[9,"dl_menu_copy_button"],[11,"dl_menu_copy_button_dynamic"]])
    raw,native=s.reviewed_branch_recipe(row)
    row.update(local=False,source_sha256="a"*64,alias=s.alias(row["path"],row["name"]),sha256=v.sha(native))
    row=s.deferred_script_row(row,native,{})
    data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[row],unresolved=[],inventory=s.census([row],[]))
    assert s.bundle(data,bytes(32)+raw)==s.MAGIC+native
print("PASS: ROM-independent Gfx, GeoLayout, LevelScript, Animation manifests; deferred native parity and pointer-target authentication")

# A signed behavior parameter is a native LP64 extension, not an extra
# command. The original 32-bit word must retain its exact bit pattern.
signed_roles="OSSSNPM"
signed_raw=bytes.fromhex("24181fdd 00000000 00000000 00000000 85000000 13001000")
signed_native=s.convert(signed_raw,signed_roles)
assert s.reverse_words(signed_native,signed_roles)[4]==bytes.fromhex("85000000")
assert struct.unpack_from("<q",signed_native,32)[0]==-2063597568
assert s.native_shape(signed_native,"OSSSWPM","LevelScript")==signed_roles
empty=dict(path="actors/test_platform/geo.inc.c",name="test_platform_geo",ctype="GeoLayout",roles="HZ",fixups=[])
assert s.generated_control(empty)==bytes(16)
assert s.generated_control(dict(empty,roles="HP",fixups=[[1,"other"]])) is None

# Two actual translation units use the same local name, with equal
# extents and identical pointer shapes. Their unique global callers
# authenticate ownership without requiring ROM or guessed ELF ordering.
with tempfile.TemporaryDirectory() as td:
    root=Path(td);inputs=[]
    for folder,val in (("alpha",11),("beta",22)):
        path=root/"levels"/folder/"script.c";path.parent.mkdir(parents=True)
        path.write_text('''#include <stdint.h>
typedef uintptr_t LevelScript;
#define SLEEP(a) (0x0403u | ((a)<<16))
#define RETURN() 0x0407
#define JUMP_LINK(a) 0x0806,(uintptr_t)(a)
static const LevelScript script_func_local_2[] = {
    SLEEP(%d), RETURN(),
};
const LevelScript level_%s_entry[] = { JUMP_LINK(script_func_local_2), RETURN(), };
'''%(val,folder))
        inputs.append(str(path))
    main=root/"main.c";main.write_text("int main(void){return 0;}\n")
    cc=os.environ.get("TEST_CC","gcc");elf=root/"linked"
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",*inputs,str(main),"-o",str(elf)],check=True)
    contract=s.export(root,elf,allow_host=cc=="gcc")
    assert not contract["unresolved"],contract["unresolved"]
    local=[r for r in contract["rows"] if r["name"]=="script_func_local_2"]
    assert len(local)==2 and local[0]["sha256"]!=local[1]["sha256"]
    for row in local:
        val=11 if "/alpha/" in row["path"] else 22
        raw=struct.pack(">BBHBBH",3,4,val,7,4,0)
        assert v.sha(s.convert(raw,"HH"))==row["sha256"]
print("PASS: signed object parameters, empty structural graph and duplicate local script ownership")


# Source-reviewed menu/intro modifications. Reconstruct only original
# commands and add the pinned port control flow with symbolic fixups.
# The ROM fixture is deliberately relocated and contains no retail data.
for path,name,ctype,roles,fixups,old in (
    ("levels/scripts.c","level_main_scripts_entry","LevelScript","HHHPH",[[3,"lvl_init_from_save_file"]],bytes.fromhex("1e040000 11080000 80203000 02040000")),
    ("levels/intro/script.c","level_intro_splash_screen","LevelScript","HBBWPHH",[[4,"level_intro_mario_head_regular"]],bytes.fromhex("1b040000 02040000")),
    ("levels/intro/script.c","level_intro_mario_head_regular","LevelScript","HBBWPH",[[4,"level_intro_mario_head_regular_skip"]],bytes.fromhex("1b040000 02040000")),
    ("levels/menu/script.c","level_main_menu_entry_1","LevelScript","HBBWPH",[[4,"level_main_menu_entry_1_skip"]],bytes.fromhex("1b040000 02040000")),
    ("levels/intro/script.c","level_intro_entry_4","LevelScript","HHPH",[[2,"lvl_init_intro_level_select"]],bytes.fromhex("1b040000 02040000")),
    ("levels/intro/geo.c","intro_geo_mario_head_regular","GeoLayout","HHPH",[[2,"geo_intro_face_easter_egg"]],bytes.fromhex("04000000 01000000")),
    ("levels/intro/geo.c","intro_geo_mario_head_dizzy","GeoLayout","HHPH",[[2,"geo_intro_face_easter_egg"]],bytes.fromhex("04000000 01000000")),
):
    row=dict(path=path,name=name,ctype=ctype,roles=roles,fixups=fixups,local=False,source_sha256="a"*64,alias=s.alias(path,name))
    plan=s.reviewed_insertion(row)
    assert plan is not None,name
    at,original,oldfixups,insert=plan
    projected=s.convert(old,original)
    native=projected[:8*at]+insert+projected[8*at:]
    row["sha256"]=v.sha(native)
    row=s.deferred_script_row(row,native,{})
    data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[row],unresolved=[],inventory=s.census([row],[]))
    assert s.bundle(data,bytes(64)+old)==s.MAGIC+native,name
    bad=bytearray(old);bad[-4]^=0x20
    rejected(lambda:s.bundle(data,bytes(64)+bad))
print("PASS: source-reviewed title/menu skip controls, level select and main pool restore from authenticated original scripts")


# Synthetic controls and scene layouts exercise exactly the reviewed
# structural edits without copying any original model/texture data.
def check_scene_edit(row,raw,native,kind):
    row.update(local=False,source_sha256="a"*64,alias=s.alias(row["path"],row["name"]),sha256=v.sha(native))
    row=s.deferred_script_row(row,native,{})
    assert any(p["kind"]==kind for p in row["plans"]),row["name"]
    data=dict(format=1,donor=v.DONOR,reference_sha256="b"*64,rows=[row],unresolved=[],inventory=s.census([row],[]))
    assert s.bundle(data,bytes(64)+raw)==s.MAGIC+native,row["name"]

# Ending: legacy self-jump uses a relocated pointer, whereas the donor
# returns to the title after its transition and START handling.
row=dict(path="levels/ending/script.c",name="level_ending_entry",ctype="LevelScript",
         roles="HHPBBHLDDP",fixups=[[2,"lvl_end_screen_start_button_reset"],[9,"level_intro_mario_head_regular"]])
raw=bytes.fromhex("03040001 05080000 15000100")
native=s.row_convert(dict(row,transform="reviewed-actor-substitution"),raw)
check_scene_edit(row,raw,native,"reviewed-actor-substitution")
row=dict(path="levels/ssl/spindel/geo.inc.c",name="ssl_geo_000764",ctype="GeoLayout",
         roles="HHHSH",fixups=[])
raw=bytes.fromhex("20000226 04000000 16000032 00b40000 01000000")
native=s.row_convert(dict(row,transform="reviewed-actor-substitution"),raw)
check_scene_edit(row,raw,native,"reviewed-actor-substitution")
row=dict(path="levels/wf/areas/1/15/geo.inc.c",name="wf_geo_000958",ctype="GeoLayout",
         roles="HHH",fixups=[])
raw=bytes.fromhex("200007d0 04000000 15060000 0700afb8 01000000")
native=s.row_convert(dict(row,transform="omit-baked-tree-shadow"),raw)
check_scene_edit(row,raw,native,"omit-baked-tree-shadow")
# Star selector: synthetic prefix includes a widened model field. This
# proves the converter works by role shape rather than raw word indices.
row=dict(path="levels/menu/script.c",name="level_main_menu_entry_2",ctype="LevelScript",
         roles="CP T".replace(" ","")+"BBWPHPBBHH"+"HH",
         fixups=[[1,"fixture_model"],[6,"level_main_menu_entry_2_skip"],[8,"lvl_init_act_selector_values_and_stars"]])
# The original fixture's MODEL_FROM_DL header is followed by its pointer.
raw=bytes.fromhex("21081005 07001000 33080010 ffffff00 03040010 3704000d 11080000 80201000 04040001 02040000")
native=s.row_convert(dict(row,transform="reviewed-act-select"),raw)
assert s.act_select_project(row,native)==s.convert(raw,s.reviewed_act_select(row)[1])
check_scene_edit(row,raw,native,"reviewed-act-select")
# Debug selector: original translation values are deliberately synthetic
# and need not be embedded in the contract. Exact closing nodes and
# original display-list segments are still checked.
row=dict(path="levels/intro/geo.c",name="intro_geo_000414",ctype="GeoLayout",
         roles="H"+"HHHHHPHHH",fixups=[[6,"geo_debug_level_select_strings"]])
raw=bytearray(bytes.fromhex("0b000000 04000000"))
for i in range(10):
    raw.extend(struct.pack(">BBh2hI",0x11,0x81,i*13,77,-9,0x07000100+i*8))
raw.extend(bytes.fromhex("05000000")+struct.pack(">4I",*([0x05000000]*3+[0x01000000])))
native=s.row_convert(dict(row,transform="reviewed-debug-select"),bytes(raw))
check_scene_edit(row,bytes(raw),native,"reviewed-debug-select")
bad=bytearray(raw);bad[8]=0x12
rejected(lambda:s.row_convert(dict(row,transform="reviewed-debug-select"),bad))
print("PASS: ending return, reviewed shadow fixes, and source-shaped selectors")


# Local scripts are qualified by their source path, never their duplicate
# ELF symbol names. Exercise actual reviewed edit shapes with synthetic
# object coordinates and pointer words, not retail level data.
def local_row(path,name,roles,fixups):
    return dict(path=path,name=name,ctype="LevelScript",roles=roles,fixups=fixups)

# Native model field is widened; the original spawner ID 0x37 becomes 0.
shape,expr=s.roles_for("LevelScript","OBJECT(MODEL_NONE, 1, 2, 3, 0, 90, 0, BPARAM1(1) | BPARAM2(75), bhvCheckerboardElevatorGroup), RETURN(),")
assert shape=="XSSSWPMH" and expr==[(5,"bhvCheckerboardElevatorGroup")]
roles="OSSSWPM"*2+"XSSSWPM"*4+"H"
fixups=[[i*7+5,"fixture_object" if i<2 else "bhvCheckerboardElevatorGroup"] for i in range(6)]
row=local_row("levels/vcutm/script.c","script_func_local_1",roles,fixups)
raw=b"".join(struct.pack(">4B6hII",0x24,0x18,0x1f,17 if i<2 else 55,i*31,12,-19,0,90,0,0,0x13000010+i*4) for i in range(6))+bytes.fromhex("07040000")
native=s.convert(raw,roles)
assert all(struct.unpack_from("<Q",native,(i*7+6)*8)[0]==(17 if i<2 else 0) for i in range(6))
check_scene_edit(row,raw,native,None)
bad=bytearray(raw);bad[2*24+3]=54
rejected(lambda:s.convert(bytes(bad),roles))

# Earlier native object slots must not shift the raw guard offset for
# the reordered castle warps.
roles="OSSSWPMBBBBBBH"
row=local_row("levels/castle_inside/script.c","script_func_local_2",roles,[[5,"fixture_object"]])
raw=struct.pack(">4B6hII",0x24,0x18,0x1f,9,1,2,3,0,0,0,0,0x13000010)+bytes.fromhex("26086b06 026b0000 26086c06 026c0000 26086d06 026d0000 07040000")
native=s.row_convert(dict(row,transform="reviewed-actor-substitution"),raw)
assert native[56:72]==s.convert(bytes.fromhex("26086c06 026c0000"),"BB")
check_scene_edit(row,raw,native,"reviewed-actor-substitution")
bad=bytearray(raw);bad[26]=0x6a
rejected(lambda:s.row_convert(dict(row,transform="reviewed-actor-substitution"),bytes(bad)))

# Optional donor cracked-ice placement retains the original snow-mound
# data and fixes up only the added behavior symbol.
row=local_row("levels/sl/script.c","script_func_local_2","OSSSWPMOSSSWPMH",[[5,"bhvSnowMoundSpawn"],[12,"bhvUnusedPoundablePlatform"]])
raw=struct.pack(">4B6hII",0x24,0x18,0x1f,0,5,6,7,0,0,0,0,0x13000010)+bytes.fromhex("07040000")
native=s.row_convert(dict(row,transform="reviewed-script-insertion"),raw)
assert len(native)==15*8 and struct.unpack_from("<Q",native,13*8)[0]==55
check_scene_edit(row,raw,native,"reviewed-script-insertion")
print("PASS: source-qualified local warp order, invisible spawner model and optional platform")


# Actual role/fixup layouts observed in the public ARM64 reference,
# using synthetic original scalar values and symbolic pointer targets.
roles="HSSHHHHHHPHHHHHSHHSSSZHHHHHPHHH"
row=dict(path="levels/intro/geo.c",name="intro_geo_000414",ctype="GeoLayout",
         roles=roles,fixups=[[9,"geo_intro_regular_backdrop"],[27,"geo_debug_level_select_strings"]])
plan=s.reviewed_debug_select(row)
assert plan is not None and plan[:2]==(22,24)
prefix=b"".join(struct.pack(">I",0x15010000+i) if k not in ("P","Z") else struct.pack(">I",0x07000100 if k=="P" else 0) for i,k in enumerate(roles[:22]))
raw=bytearray(prefix+bytes.fromhex("04000000"))
for i in range(10):
    raw.extend(struct.pack(">BBh2hI",0x11,0x81,i*13,77,-9,0x07000100+i*8))
raw.extend(bytes.fromhex("05000000")+struct.pack(">4I",*([0x05000000]*3+[0x01000000])))
native=s.debug_select_convert(row,bytes(raw))
check_scene_edit(row,bytes(raw),native,"reviewed-debug-select")
for name,backdrop in (("intro_geo_mario_head_regular","geo_intro_regular_backdrop"),("intro_geo_mario_head_dizzy","geo_intro_gameover_backdrop")):
    roles="HSSHHHHHHPHPHHHHHSHHPHHHHHPHHH"
    row=dict(path="levels/intro/geo.c",name=name,ctype="GeoLayout",roles=roles,
             fixups=[[9,backdrop],[11,"geo_intro_face_easter_egg"],[20,"geo_draw_mario_head_goddard"],[26,"geo_intro_rumble_pak_graphic"]])
    plan=s.reviewed_head_geo(row)
    assert plan is not None and plan[:2]==(10,23)
    original=plan[2]
    raw=b"".join(struct.pack(">I",0x13001000+i*4 if k=="P" else 0x15010000+i) for i,k in enumerate(original))
    native=s.head_geo_convert(row,raw)
    assert s.head_geo_project(row,native)==s.convert(raw,original)
    check_scene_edit(row,raw,native,"reviewed-head-geo")
print("PASS: real ARM64 reference shapes for debug selector and two regional title callback additions")
