#!/usr/bin/env python3
"""Public differential validation of donor-authored PC script commands."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import script_rom as s

donor=Path(sys.argv[1]).resolve()
cc=os.environ.get("TEST_CC","gcc")
names={
 "levels/menu/script.c":{"level_main_menu_entry_1_skip","level_main_menu_entry_2_skip"},
 "levels/intro/script.c":{"level_intro_mario_head_regular","level_intro_mario_head_dizzy",
                         "level_intro_mario_head_regular_skip","level_intro_mario_head_dizzy_skip"},
}
defs=[]
for path,wanted in names.items():
    text=(donor/path).read_text()
    found=[(path,d,text[d["start"]:d["stop"]]) for d in s.declarations(text) if d["name"] in wanted]
    assert {d["name"] for _,d,_ in found}==wanted
    defs.extend(found)
# Compile the actual selected donor declarations and header macros.
# Dummy targets only stand in for code addresses, never retail data.
intro=(donor/"src/menu/title_screen.h").read_text()
intro_enum=re.search(r"enum LevelScriptIntroArgs\s*\{[^}]*\};",intro).group(0)
source=r'''
#define _LANGUAGE_C
#include <stdint.h>
#include <PR/mbi.h>
#include "level_commands.h"
typedef uintptr_t LevelScript;
const LevelScript script_intro_L1[]={EXIT()};
const LevelScript script_intro_L2[]={EXIT()};
const LevelScript level_main_scripts_entry[]={EXIT()};
const LevelScript level_main_menu_entry_1[]={EXIT()};
const LevelScript level_intro_splash_screen[]={EXIT()};
int lvl_intro_update(int arg){return arg;}
const LevelScript common0_loads[]={LOAD_MIO0(8,0,0),LOAD_RAW(15,0,0)};
'''+"\n"+intro_enum+"\n"
source+="\n".join("extern const LevelScript "+d["name"]+"[];" for _,d,_ in defs)+"\n"
source+="\n".join(text for _,_,text in defs)+"\nint main(void){return 0;}\n"
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"fixture.c").write_text(source)
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",
                    "-DVERSION_US","-DNO_SEGMENTED_MEMORY",
                    "-I"+str(donor/"include"),"-I"+str(donor),
                    str(p/"fixture.c"),"-o",str(p/"fixture")],check=True)
    elf=s.Elf(p/"fixture");syms=s.symbols(elf)
    for path,d,text in defs:
        name=d["name"]
        _,_,_,roles,native,fixups=s.compatible_bindings(
            elf,(path,"a"*64,d),syms[name][0],syms)
        row=dict(path=path,name=name,ctype="LevelScript",roles=roles,fixups=fixups)
        assert s.generated_control(row)==native,name
    actual=s.contents(elf,syms["common0_loads"][0][:4])
    row=dict(path="levels/castle_inside/script.c",name="level_castle_inside_entry",
             ctype="LevelScript",roles="H"+"LDD"*6+"H",fixups=[])
    assert s.reviewed_insertion(row)[3]==actual
print("PASS: actual donor US PC script declarations, pointer shapes and common0 load macros")

# Check the reviewed actor edits against actual declarations and donor
# command macros. Extract GEO_* macro definitions only, so unrelated
# renderer/game includes and asset files are not required for the test.
geo_header=(donor/"include/geo_commands.h").read_text()
macro_lines=[];continuing=False
for line in geo_header.splitlines():
    if line.startswith("#define GEO_") or continuing:
        macro_lines.append(line);continuing=line.rstrip().endswith("\\")
geo_macros="\n".join(macro_lines)
actor_cases=[("actors/whomp/geo.inc.c","whomp_geo"),
             ("actors/king_bobomb/geo.inc.c","king_bobomb_geo")]
actor_defs=[]
targets=set()
for path,name in actor_cases:
    text=(donor/path).read_text()
    d=next(d for d in s.declarations(text) if d["name"]==name)
    actor_defs.append((path,d,text[d["start"]:d["stop"]]))
    for roles,exprs in s.source_shapes(d):
        targets.update(expr for _,expr in exprs)
prefix=r'''
#define _LANGUAGE_C
#include <stdint.h>
#include <PR/mbi.h>
#include "command_macros_base.h"
#define LAYER_OPAQUE 1
#define LAYER_ALPHA 4
#define SHADOW_CIRCLE_4_VERTS 5
#define SHADOW_RECTANGLE_HARDCODED_OFFSET 50
typedef uintptr_t GeoLayout;
'''+geo_macros+"\n"
prefix+="\n".join("const unsigned long "+target+"[1]={1};" for target in sorted(targets))+"\n"
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    for mode,blink in (("old",0),("new",1)):
        declarations_text=[]
        for path,d,text in actor_defs:
            if mode=="old" and d["name"]=="whomp_geo":
                text=text.replace("0xB4, 100","0xB4, 0")
            declarations_text.append(text)
        (p/"fixture.c").write_text(prefix+"\n"+"\n".join(declarations_text)+"\nint main(void){return 0;}\n")
        subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",
                        "-DKING_BOBOMB_BLINK_EYES="+str(blink),
                        "-I"+str(donor/"include"),str(p/"fixture.c"),"-o",str(p/mode)],check=True)
    eo,en=s.Elf(p/"old"),s.Elf(p/"new");osym,nsym=s.symbols(eo),s.symbols(en)
    for path,d,text in actor_defs:
        name=d["name"]
        old_d=next(iter(s.declarations(text.replace("0xB4, 100","0xB4, 0"))))
        _,_,_,old_roles,old_native,old_fixups=s.compatible_bindings(eo,(path,"a"*64,old_d),osym[name][0],osym)
        _,_,_,roles,native,fixups=s.compatible_bindings(en,(path,"a"*64,d),nsym[name][0],nsym)
        row=dict(path=path,name=name,ctype="GeoLayout",roles=roles,fixups=fixups)
        at,span,projected_roles,projected_fixups,guard,old,new=s.reviewed_substitution(row)
        assert projected_roles==old_roles and projected_fixups==old_fixups,name
        assert old_native[8*at:8*at+len(old)]==old,name
        assert old_native[:8*at]+new+old_native[8*at+len(old):]==native,name
        words=s.reverse_words(old_native,old_roles)
        old_pointers=dict(old_fixups)
        raw=b"".join(word if word is not None else (
            bytes.fromhex("16000001") if old_roles[i]=="Y" else
            (0x0500b2d0 if old_pointers[i]=="king_bobomb_seg5_dl_0500B2D0" else 0x05001000+4*i).to_bytes(4,"big"))
            for i,word in enumerate(words))
        match=s.reviewed_substitution_match(row,native,{-1:bytes(16)+raw},{})
        assert match is not None and s.row_convert(match,raw)==native,name
print("PASS: actual donor Whomp shadow and King Bob-omb eye graph ABI parity")

# Full standard dispatch expansion: compile the actual original macro
# blocks, then the normalized form, and stage every linked dispatch
# object. No actual level assets or ROM bytes are used.
path=s.LEVEL_DISPATCH_PATH
text=(donor/path).read_text()
level_defs=(donor/"levels/level_defines.h").read_text()
entries=s.level_dispatch_rows(level_defs)
assert len(entries)==31
normalized=s.normalize_level_dispatch(text,level_defs)
expected={"script_exec_level_table"}|{"script_exec_"+folder for _,folder in entries}
assert {d["name"] for d in s.declarations(normalized) if s.dispatch_name(d["name"])}==expected
prefix=r'''
#define _LANGUAGE_C
#include <stdint.h>
#include <PR/mbi.h>
#include "level_commands.h"
typedef uintptr_t LevelScript;
'''
prefix+="\n".join("const LevelScript level_"+folder+"_entry[]={EXIT()};" for _,folder in entries)+"\n"
fixture=prefix+"\n".join(s.LEVEL_DISPATCH_TEMPLATES)+"\nint main(void){return script_exec_level_table[0]==0;}\n"
normal=s.normalize_level_dispatch(fixture,level_defs)
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    def compile_fixture(name,text,stage=False):
        (p/"fixture.c").write_text(text)
        subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie","-DVERSION_US","-DNO_SEGMENTED_MEMORY",
                        "-I"+str(donor/"include"),"-I"+str(donor/"levels"),"-I"+str(donor),
                        str(p/"fixture.c"),*(["-Wl,-T,"+str(ROOT/"tools/banana_scripts.ld")] if stage else []),
                        "-o",str(p/name)],check=True)
        return p/name
    old=s.Elf(compile_fixture("original",fixture));new=s.Elf(compile_fixture("normalized",normal))
    osym,nsym=s.symbols(old),s.symbols(new)
    ds={d["name"]:d for d in s.declarations(normal) if d["name"] in expected}
    rows=[];payload=bytearray()
    for name,d in sorted(ds.items()):
        _,_,_,roles,native,fixups=s.compatible_bindings(old,(path,"a"*64,d),osym[name][0],osym)
        _,_,_,roles2,native2,fixups2=s.compatible_bindings(new,(path,"a"*64,d),nsym[name][0],nsym)
        assert (roles,native,fixups)==(roles2,native2,fixups2),name
        assert (roles=="LDDPH" if name!="script_exec_level_table" else roles=="B"+"BWP"*31+"H")
        words=s.reverse_words(native,roles)
        raw=b"".join(w if w is not None else (
            bytes([native[i*8],native[i*8+1],0,0x1a]) if roles[i]=="L" else
            (0x15001000+4*i).to_bytes(4,"big")) for i,w in enumerate(words))
        assert s.convert(raw,roles)==native
        row=dict(path=path,name=name,ctype="LevelScript",local=True,source_sha256=s.v.sha(fixture.encode()),
                 alias=s.alias(path,name),block=-1,offset=len(payload),roles=roles,fixups=fixups,
                 raw_sha256=s.v.sha(raw),sha256=s.v.sha(native))
        rows.append(row);payload.extend(raw)
    data=dict(format=1,donor=s.v.DONOR,reference_sha256=s.v.sha(old.data),rows=rows,unresolved=[],inventory=s.census(rows,[]))
    assert len(rows)==32 and len(s.bundle(data,bytes(payload)))==len(s.MAGIC)+sum(8*len(r["roles"]) for r in rows)
    staged=s.rewrite(fixture,path,rows,level_defs=level_defs)
    s.verify(compile_fixture("staged",staged,True),data,allow_host=cc=="gcc")
    assert "static const LevelScript script_exec_level_table[" not in staged
    try:s.normalize_level_dispatch(fixture,level_defs.replace("LEVEL_BOB","LEVEL_FAKE"))
    except ValueError:pass
    else:raise AssertionError("changed level table accepted")
print("PASS: actual standard 31-level dispatch macro expansion and all 32 script reservations")

# The ending script's two real configuration branches must bind
# correctly, including the old loop's pointer to its own element 17.
path="levels/ending/script.c";text=(donor/path).read_text()
d=next(d for d in s.declarations(text) if d["name"]=="level_ending_entry")
assert not d["parse_errors"] and len(s.source_shapes(d))==2
prefix=r'''
#define _LANGUAGE_C
#include <stdint.h>
#include <PR/mbi.h>
#include "level_commands.h"
#define FALSE 0
#define WARP_TRANSITION_FADE_FROM_COLOR 1
#define WARP_TRANSITION_FADE_INTO_COLOR 0
typedef uintptr_t LevelScript;
const LevelScript ending_geo_000050[]={0};
const LevelScript level_intro_mario_head_regular[]={EXIT()};
int lvl_play_the_end_screen_sound(int a){return a;}
int lvl_end_screen_start_button_reset(int a){return a;}
'''
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    for start in (0,1):
        source=prefix+text[d["start"]:d["stop"]]+"\nint main(void){return level_ending_entry[0]==0;}\n"
        (p/"fixture.c").write_text(source)
        subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie","-DVERSION_US","-DNO_SEGMENTED_MEMORY",
                        "-DQOL_FEATURE_ENDING_SCREEN_START="+str(start),"-I"+str(donor/"include"),"-I"+str(donor),
                        str(p/"fixture.c"),"-o",str(p/"fixture")],check=True)
        elf=s.Elf(p/"fixture");syms=s.symbols(elf);sym=syms[d["name"]][0]
        _,_,_,roles,native,fixups=s.compatible_bindings(elf,(path,"a"*64,d),sym,syms)
        if not start:
            i=next(i for i,target in fixups if target=="level_ending_entry + 17")
            raw=s.contents(elf,sym[:4]);ptr,=s.struct.unpack_from("<Q",raw,8*i)
            assert ptr==sym[0]+17*8 and len(s.pointer_symbols("level_ending_entry + 17",ptr,syms))==1
            assert not s.pointer_symbols("level_ending_entry + 17",ptr+8,syms)
        else:assert not any(" + " in target for _,target in fixups)
print("PASS: actual ending script branches and native self-loop pointer offset")
