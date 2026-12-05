#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact ROM provenance for scene and compatible level command scripts.

Roles come from the pinned donor's CMD_BBBB/BBH/HH/W/PTR macros.
Each raw scalar word is widened according to its field layout; only
original symbol expressions are linked as pointers. Ambiguous lists,
modified level commands and unsupported preprocessor branches are not
externalized. No command bytes are stored in the structural contract.
"""
import argparse
from collections import Counter,defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import struct

import vertex_rom as v
from gfx_rom import split_args,contents,source_address,owner,select_equivalent
from elfmini import Elf,SHT_NOBITS,SHT_PROGBITS,SHF_ALLOC,SHF_WRITE,SHF_EXEC

SECTION=".banana_scripts"
MAGIC=b"SM64SCR1"
TYPES=("GeoLayout","LevelScript","struct Animation")
ANIM_ROLES="AAPPW"
ANIM_DECL=re.compile(r"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+struct[ \t]+Animation[ \t]+(?P<name>"+v.IDENT+r")[ \t]*=[ \t\r\n]*\{")
DECL=re.compile(r"(?m)^[ \t]*(?P<local>static[ \t]+)?(?:ALIGNED8[ \t]+)?const[ \t]+(?P<ctype>GeoLayout|LevelScript)[ \t]+(?P<name>"+v.IDENT+r")[ \t]*\[(?P<count>[0-9]*)\][ \t]*=[ \t\r\n]*\{")
# Role strings encode field shapes, not values. Pointer index maps to macro
# argument position; None denotes a null pointer in the pinned expansion.
GEO={
"BRANCH_AND_LINK":("HP",[0]),"END":("H",[]),"BRANCH":("HP",[1]),"RETURN":("H",[]),
"OPEN_NODE":("H",[]),"CLOSE_NODE":("H",[]),"ASSIGN_AS_VIEW":("H",[]),"UPDATE_NODE_FLAGS":("H",[]),
"NODE_SCREEN_AREA":("HSS",[]),"NODE_ORTHO":("H",[]),"CAMERA_FRUSTUM":("HS",[]),"CAMERA_FRUSTUM_WITH_FUNC":("HSP",[3]),
"NODE_START":("H",[]),"ZBUFFER":("H",[]),"RENDER_RANGE":("HS",[]),"SWITCH_CASE":("HP",[1]),
"CAMERA":("HSSSP",[7]),"TRANSLATE_ROTATE":("HSSS",[]),"TRANSLATE_ROTATE_WITH_DL":("HSSSP",[7]),
"TRANSLATE":("HS",[]),"TRANSLATE_WITH_DL":("HSP",[4]),"ROTATE":("HS",[]),"ROTATE_WITH_DL":("HSP",[4]),
"ROTATE_Y":("H",[]),"ROTATE_Y_WITH_DL":("HP",[2]),"TRANSLATE_NODE":("HS",[]),"TRANSLATE_NODE_WITH_DL":("HSP",[4]),
"ROTATION_NODE":("HS",[]),"ROTATION_NODE_WITH_DL":("HSP",[4]),"ANIMATED_PART":("HSP",[4]),
"BILLBOARD_WITH_PARAMS":("HS",[]),"BILLBOARD_WITH_PARAMS_AND_DL":("HSP",[4]),"BILLBOARD":("HS",[]),
"DISPLAY_LIST":("HP",[1]),"SHADOW":("HS",[]),"RENDER_OBJ":("H",[]),"ASM":("HP",[1]),
"BACKGROUND":("HP",[1]),"BACKGROUND_COLOR":("HP",[None]),"NOP_1A":("HS",[]),"COPY_VIEW":("H",[]),
"HELD_OBJECT":("HSP",[4]),"SCALE":("HW",[]),"SCALE_WITH_DL":("HWP",[2]),"NOP_1E":("HS",[]),"NOP_1F":("HSSS",[]),
"CULLING_RADIUS":("H",[])}
# Original LevelScript special shapes model deliberate native layout changes.
# Full native reference parity is required after all semantic transformations.
LEVEL={
"EXECUTE":("LDDP",[3]),"EXIT_AND_EXECUTE":("LDDP",[3]),"LOAD_RAW":("LDD",[]),"LOAD_MIO0":("LDD",[]),"LOAD_MIO0_TEXTURE":("LDD",[]),"FIXED_LOAD":("FDDD",[]),
"OBJECT":("OSSSWPM",[8]),"OBJECT_WITH_ACTS":("OSSSWPM",[8]),"LOAD_MODEL_FROM_DL":("CPT",[1]),
"EXIT":("H",[]),"SLEEP":("H",[]),"SLEEP_BEFORE_EXIT":("H",[]),"JUMP":("HP",[0]),"JUMP_LINK":("HP",[0]),
"RETURN":("H",[]),"JUMP_LINK_PUSH_ARG":("H",[]),"JUMP_N_TIMES":("H",[]),"LOOP_BEGIN":("H",[]),
"LOOP_UNTIL":("BW",[]),"JUMP_IF":("BWP",[2]),"JUMP_LINK_IF":("BWP",[2]),"SKIP":("H",[]),"SKIP_NOP":("H",[]),
"CALL":("HP",[1]),"CALL_LOOP":("HP",[1]),"SET_REG":("H",[]),"PUSH_POOL":("H",[]),"POP_POOL":("H",[]),
"LOAD_MARIO_HEAD":("H",[]),"INIT_LEVEL":("H",[]),"CLEAR_LEVEL":("H",[]),"ALLOC_LEVEL_POOL":("H",[]),"FREE_LEVEL_POOL":("H",[]),
"AREA":("BP",[1]),"END_AREA":("H",[]),"LOAD_MODEL_FROM_GEO":("HP",[1]),"MARIO":("HWP",[2]),
"WARP_NODE":("BB",[]),"PAINTING_WARP_NODE":("BB",[]),"INSTANT_WARP":("BSS",[]),"LOAD_AREA":("B",[]),
"CMD2A":("B",[]),"MARIO_POS":("BSS",[]),"CMD2C":("H",[]),"CMD2D":("H",[]),"TERRAIN":("HP",[0]),"ROOMS":("HP",[0]),
"SHOW_DIALOG":("B",[]),"TERRAIN_TYPE":("H",[]),"NOP":("H",[]),"TRANSITION":("BB",[]),"BLACKOUT":("B",[]),
"GAMMA":("B",[]),"SET_BACKGROUND_MUSIC":("HS",[]),"SET_MENU_MUSIC":("H",[]),"STOP_MUSIC":("H",[]),
"MACRO_OBJECTS":("HP",[0]),"WHIRLPOOL":("BSS",[]),"GET_OR_SET":("B",[])}
SHAPES={"B":(">4B","<4B"),"H":(">2BH","<2BH"),"S":(">2H","<2H"),"W":(">I","<I")}
MAX_WORDS=65536
WF_MODEL_NAMES={"MODEL_WF_TOWER_TRAPEZOID_PLATORM","MODEL_WF_TOWER_SQUARE_PLATORM","MODEL_WF_TOWER_SQUARE_PLATORM_UNUSED","MODEL_WF_TOWER_SQUARE_PLATORM_ELEVATOR"}
# Pinned optimized shadow renderer uses legacy-compatible replacement IDs.
SHADOW_IDS={0:5,1:5,99:5,2:8,10:7,11:6,12:6}

def need(ok,msg):
    if not ok:raise ValueError(msg)

def alias(path,name):
    return "__banana_script_"+v.sha((path+":"+name).encode())[:24]

def pointer_target(expr):
    # The only reviewed interior script pointer is the original ending
    # loop. Its offset is in LevelScript elements, not bytes.
    if isinstance(expr,str) and re.fullmatch(v.IDENT,expr):return expr,0
    if expr=="level_ending_entry + 17":return "level_ending_entry",17
    return None

def pointer_symbols(expr,ptr,syms):
    target=pointer_target(expr)
    if target is None:return []
    name,index=target
    return [item for item in syms.get(name,[]) if ptr and
            ptr==item[0]+8*index and (not index or (item[4]==1 and 8*index<item[1]))]

def roles_for(ctype,body):
    roles=[];expressions=[]
    for call in split_args(body):
        f=re.fullmatch(r"("+v.IDENT+r")\s*\((.*)\)",call,re.S)
        need(f is not None,"unsupported source macro or preprocessor")
        name,args=f[1],split_args(f[2])
        if ctype=="GeoLayout":
            need(name.startswith("GEO_"),"unknown scene macro")
            shape=GEO.get(name[4:])
        else:shape=LEVEL.get(name)
        need(shape is not None,"unsupported script macro: "+name)
        spec,indices=shape
        if ctype=="LevelScript":
            if name=="LOAD_MODEL_FROM_GEO" and args[0] in WF_MODEL_NAMES:
                spec="JP"
            elif name=="LOAD_MODEL_FROM_GEO" and args[0]=="MODEL_TTM_SLIDE_EXIT_PODIUM":
                spec="KP"
            elif name in ("OBJECT","OBJECT_WITH_ACTS") and args[0]=="MODEL_TTM_SLIDE_EXIT_PODIUM":
                spec="QSSSWPM"
            elif name in ("OBJECT","OBJECT_WITH_ACTS") and args[0]=="MODEL_NONE" and len(args)>=9 and args[8]=="bhvCheckerboardElevatorGroup" and re.sub(r"\s+","",args[7])=="BPARAM1(1)|BPARAM2(75)":
                # The VCUTM spawner was assigned an unused legacy model
                # ID; the pinned donor deliberately uses MODEL_NONE.
                spec="XSSSWPM"
            elif name=="WHIRLPOOL":
                acts=re.sub(r"\s+","",args[1])
                if acts=="ALL_ACTS":spec="USS"
                elif acts=="ACT_2|ACT_3|ACT_4|ACT_5|ACT_6":spec="VSS"
        ptr=iter(indices)
        for kind in spec:
            if kind=="P":
                ix=next(ptr)
                need(ix is None or ix<len(args),"missing pointer argument")
                expr="NULL" if ix is None else args[ix]
                if expr in ("NULL","0","0x0","0x00000000"):
                    roles.append("Z")
                else:
                    if ctype=="LevelScript" and re.fullmatch(r"level_ending_entry\s*\+\s*17",expr):
                        expr="level_ending_entry + 17"
                    target=pointer_target(expr)
                    need(target is not None and (not target[1] or ctype=="LevelScript"),"unsupported script pointer expression")
                    expressions.append((len(roles),expr));roles.append("P")
            else:roles.append(kind)
    need(0<len(roles)<=MAX_WORDS,"invalid script extent")
    return "".join(roles),expressions

# Standard pinned level dispatch: these are source identifiers and enum
# positions, not extracted ROM commands. RM2C requires an external custom
# level header and is outside the RG DS build configuration.
LEVEL_DISPATCH_PATH="levels/scripts.c"
LEVEL_DISPATCH_ROWS=(
    ("LEVEL_UNKNOWN_1",None),
    ("LEVEL_UNKNOWN_2",None),
    ("LEVEL_UNKNOWN_3",None),
    ("LEVEL_BBH","bbh"),
    ("LEVEL_CCM","ccm"),
    ("LEVEL_CASTLE","castle_inside"),
    ("LEVEL_HMC","hmc"),
    ("LEVEL_SSL","ssl"),
    ("LEVEL_BOB","bob"),
    ("LEVEL_SL","sl"),
    ("LEVEL_WDW","wdw"),
    ("LEVEL_JRB","jrb"),
    ("LEVEL_THI","thi"),
    ("LEVEL_TTC","ttc"),
    ("LEVEL_RR","rr"),
    ("LEVEL_CASTLE_GROUNDS","castle_grounds"),
    ("LEVEL_BITDW","bitdw"),
    ("LEVEL_VCUTM","vcutm"),
    ("LEVEL_BITFS","bitfs"),
    ("LEVEL_SA","sa"),
    ("LEVEL_BITS","bits"),
    ("LEVEL_LLL","lll"),
    ("LEVEL_DDD","ddd"),
    ("LEVEL_WF","wf"),
    ("LEVEL_ENDING","ending"),
    ("LEVEL_CASTLE_COURTYARD","castle_courtyard"),
    ("LEVEL_PSS","pss"),
    ("LEVEL_COTMC","cotmc"),
    ("LEVEL_TOTWC","totwc"),
    ("LEVEL_BOWSER_1","bowser_1"),
    ("LEVEL_WMOTR","wmotr"),
    ("LEVEL_UNKNOWN_32",None),
    ("LEVEL_BOWSER_2","bowser_2"),
    ("LEVEL_BOWSER_3","bowser_3"),
    ("LEVEL_UNKNOWN_35",None),
    ("LEVEL_TTM","ttm"),
    ("LEVEL_UNKNOWN_37",None),
    ("LEVEL_UNKNOWN_38",None),
)
LEVEL_DISPATCH_TEMPLATES=(
    "#define STUB_LEVEL(_0, _1, _2, _3, _4, _5, _6, _7, _8)\n#define DEFINE_LEVEL(_0, _1, _2, _3, _4, _5, _6, _7, _8, _9, _10) + 3\nstatic const LevelScript script_exec_level_table[2\n  #include \"level_defines.h\"\n#ifdef RM2C\n  #undef DEFINE_LEVEL\n  #define DEFINE_LEVEL(_0, _1) + 3\n  #include \"custom_level_defines.h\"\n#endif\n];\n#undef DEFINE_LEVEL\n#undef STUB_LEVEL\n\n",
    "#define STUB_LEVEL(_0, _1, _2, _3, _4, _5, _6, _7, _8)\n#ifdef RM2C\n#define DEFINE_LEVEL(_0, _1, _2, folder, _4, _5, _6, _7, _8, _9, _10) static const LevelScript script_exec_ ## folder [4 + 1]; \\\nstatic const LevelScript custom_script_exec_ ## folder [4 + 1];\n#else\n#define DEFINE_LEVEL(_0, _1, _2, folder, _4, _5, _6, _7, _8, _9, _10) static const LevelScript script_exec_ ## folder [4 + 1];\n#endif\n\n#include \"level_defines.h\"\n\n#undef DEFINE_LEVEL\n#undef STUB_LEVEL\n\n",
    "static const LevelScript script_exec_level_table[] = {\n    GET_OR_SET(/*op*/ OP_GET, /*var*/ VAR_CURR_LEVEL_NUM),\n#ifdef RM2C\n#define DEFINE_LEVEL(folder,levelenum) JUMP_IF(OP_EQ, levelenum, custom_script_exec_ ## folder),\n\n    #include \"levels/custom_level_defines.h\"\n\n#undef DEFINE_LEVEL\n#endif\n#define STUB_LEVEL(_0, _1, _2, _3, _4, _5, _6, _7, _8)\n#define DEFINE_LEVEL(_0, levelenum, _2, folder, _4, _5, _6, _7, _8, _9, _10) JUMP_IF(OP_EQ, levelenum, script_exec_ ## folder),\n    #include \"levels/level_defines.h\"\n    EXIT(),\n};\n#undef DEFINE_LEVEL\n",
    "#ifdef RM2C\n\n#define DEFINE_LEVEL(folder,_0) \\\nstatic const LevelScript custom_script_exec_ ## folder [] = { \\\n    EXECUTE(0x1B, _ ## folder ## _segment_1BSegmentRomStart, _ ## folder ## _segment_1BSegmentRomEnd, level_ ## folder ## _custom_entry), \\\n    RETURN(), \\\n};\n\n#include \"levels/custom_level_defines.h\"\n\n#undef DEFINE_LEVEL\n#endif\n\n#define DEFINE_LEVEL(_0, _1, _2, folder, _4, _5, _6, _7, _8, _9, _10) \\\nstatic const LevelScript script_exec_ ## folder [] = { \\\n    EXECUTE(0x1A, _ ## folder ## SegmentRomStart, _ ## folder ## SegmentRomEnd, level_ ## folder ## _entry), \\\n    RETURN(), \\\n};\n\n#include \"levels/level_defines.h\"\n#undef STUB_LEVEL\n#undef DEFINE_LEVEL\n\n",
)

def level_dispatch_rows(text):
    result=[]
    for line in v.clean_source(text).splitlines():
        line=line.strip()
        match=re.fullmatch(r"(STUB_LEVEL|DEFINE_LEVEL)\s*\((.*)\)",line)
        if match is None:continue
        args=split_args(match[2])
        active=match[1]=="DEFINE_LEVEL"
        need(len(args)==(11 if active else 9) and re.fullmatch(r"LEVEL_\w+",args[1]),
             "invalid public level definition")
        folder=args[3] if active else None
        need(folder is None or re.fullmatch(v.IDENT,folder),"invalid level folder")
        result.append((args[1],folder))
    need(tuple(result)==LEVEL_DISPATCH_ROWS,"pinned standard level table changed")
    return [(ident,folder) for ident,folder in result if folder is not None]

def dispatch_name(name):
    return name=="script_exec_level_table" or name in {
        "script_exec_"+folder for _,folder in LEVEL_DISPATCH_ROWS if folder}

def normalize_level_dispatch(text,level_defs):
    """Expand only the exact pinned standard C macro dispatch blocks.

    Original definitions and linkage are preserved. The normalized
    source is used for parsing and only staged when a dispatch row is
    actually externalized. Other source files are untouched.
    """
    entries=level_dispatch_rows(level_defs)
    forwards="".join("static const LevelScript script_exec_%s[5];\n"%folder for _,folder in entries)
    table="static const LevelScript script_exec_level_table[] = {\n"
    table+="    GET_OR_SET(OP_GET, VAR_CURR_LEVEL_NUM),\n"
    table+="".join("    JUMP_IF(OP_EQ, %s, script_exec_%s),\n"%(ident,folder) for ident,folder in entries)
    table+="    EXIT(),\n};\n"
    definitions="".join(
        "static const LevelScript script_exec_%s[] = {\n"
        "    EXECUTE(0x1A, _%sSegmentRomStart, _%sSegmentRomEnd, level_%s_entry),\n"
        "    RETURN(),\n};\n\n"%(folder,folder,folder,folder)
        for _,folder in entries)
    replacements=(
        '#ifdef RM2C\n#error "Standard RG DS dispatch staging requires the non-RM2C donor"\n#endif\n'
        "static const LevelScript script_exec_level_table[%d];\n\n"%(2+3*len(entries)),
        forwards+"\n",table,definitions)
    for before,after in zip(LEVEL_DISPATCH_TEMPLATES,replacements):
        need(text.count(before)==1,"pinned level dispatch macro template changed")
        text=text.replace(before,after,1)
    return text

def declarations(text):
    clean=v.clean_source(text)
    for m in DECL.finditer(clean):
        end=re.search(r"\}\s*;",clean[m.end():])
        need(end is not None,"unterminated script declaration")
        body=clean[m.end():m.end()+end.start()]
        shapes=[];reason="";errors=[];variant_count=0
        try:
            for variant in v.conditional_variants(body):
                variant_count+=1
                try:
                    shape=roles_for(m["ctype"],variant)
                    if shape not in shapes:shapes.append(shape)
                except ValueError as exc:reason=str(exc);errors.append(reason)
        except ValueError as exc:reason=str(exc);errors.append(reason)
        yield dict(start=m.start(),stop=m.end()+end.end(),ctype=m["ctype"],name=m["name"],local=bool(m["local"]),bound=int(m["count"]) if m["count"] else None,shape=shapes[0] if len(shapes)==1 else None,shapes=shapes,reason=reason or "ambiguous conditional shape",parse_errors=errors,variant_count=variant_count)

def animation_declarations(text):
    clean=v.clean_source(text)
    for m in ANIM_DECL.finditer(clean):
        end=re.search(r"\}\s*;",clean[m.end():])
        need(end is not None,"unterminated animation descriptor")
        shape=None;reason=""
        try:
            args=split_args(clean[m.end():m.end()+end.start()])
            need(len(args)==9 and all(re.fullmatch(v.IDENT,x) for x in args[6:8]),"unsupported animation initializer")
            shape=(ANIM_ROLES,[(2,args[6]),(3,args[7])])
        except ValueError as exc:reason=str(exc)
        yield dict(start=m.start(),stop=m.end()+end.end(),ctype="struct Animation",name=m["name"],local=bool(m["local"]),bound=None,shape=shape,reason=reason)

# Pinned donor PROPER_TREE_SHADOWS replaces these baked scene decals
# with runtime object shadows. Only the exact original named display
# list command may be removed, and every remaining native word must match.
BAKED_TREE_SHADOWS={
    ("levels/bob/areas/1/geo.inc.c","bob_geo_000488"):0x0700A470,
    ("levels/castle_courtyard/areas/1/geo.inc.c","castle_courtyard_geo_000218"):0x07005698,
    ("levels/castle_grounds/areas/1/geo.inc.c","castle_grounds_geo_00073C"):0x0700B1D0,
    ("levels/sl/areas/1/geo.inc.c","sl_geo_0003A8"):0x07008D58,
    ("levels/ssl/areas/1/geo.inc.c","ssl_geo_000648"):0x0700BD00,
    ("levels/thi/areas/1/geo.inc.c","thi_geo_000608"):0x070073C0,
    ("levels/thi/areas/2/geo.inc.c","thi_geo_0006D4"):0x07007538,
    ("levels/wf/areas/1/15/geo.inc.c","wf_geo_000958"):0x0700AFB8,
}

def shadow_command(row):
    ptr=BAKED_TREE_SHADOWS.get((row["path"],row["name"]))
    if row["ctype"]=="GeoLayout" and ptr is not None:
        return struct.pack(">II",0x15060000,ptr)
    return None

# Original display-list addresses from the reviewed US decompilation.
MENU_BUTTONS={"erase":0x070061C8,"copy":0x070061F8,"file":0x07006228,
              "score":0x07006258,"sound":0x07006288,"generic":0x070062B8}
TREE_LAYOUTS={"bubbly_tree_geo":("bubbly",0x0302FEE8,0xa0,400,5,1),
              "spiky_tree_geo":("spiky",0x03030FA0,0xa0,240,8,2),
              "snow_tree_geo":("snowy_pine",0x03032088,0x50,240,8,2),
              "palm_tree_geo":("palm",0x03033258,0xa0,240,8,2)}

def reviewed_branch_recipe(row):
    """Return an exact original command sequence and reviewed native expansion.
    Only the pinned source names, complete role shape and fixups are allowed.
    Constants are macro arguments/addresses, never copied reference ELF bytes.
    """
    if row["ctype"]!="GeoLayout":return None
    roles=[];fixups=[];native=bytearray()
    def word(role,value=0,target=None):
        if role=="P":fixups.append([len(roles),target])
        roles.append(role);native.extend(struct.pack("<Q",value))
    def command(op,arg=0,flag=0,role="H"):
        word(role,op|(flag<<8)|(arg<<16))
    def pointer(target):
        word("P",target=target)
    def dl(layer,target):
        command(0x15,flag=layer);pointer(target)
    def switch(target):
        command(0x0e,2);pointer(target);command(4)
    def raw_words(*words):return struct.pack(">"+"I"*len(words),*words)
    path,name=row["path"],row["name"]
    if path=="levels/menu/geo.c" and name.startswith("geo_menu_") and name.endswith("_button"):
        stem=name[len("geo_menu_"):-len("_button")]
        if stem not in MENU_BUTTONS:return None
        target="dl_menu_"+stem+"_button"
        raw=raw_words(0x0b000000,0x04000000,0x1d000000,524288,0x04000000,
                      0x15010000,MENU_BUTTONS[stem],0x05000000,0x05000000,0x01000000)
        command(0x0b);command(4);command(0x1d);word("W",524288);command(4)
        switch("geo_switch_anim_state");dl(1,target);dl(1,target+"_dynamic")
        command(5);command(5);command(5);command(1)
    elif path=="actors/tree/geo.inc.c" and name in TREE_LAYOUTS:
        stem,address,solidity,scale,optimized,legacy=TREE_LAYOUTS[name]
        target="tree_seg3_dl_"+stem
        raw=raw_words(0x20000320,0x04000000,0x15040000,address,0x05000000,0x01000000)
        shadow_role=None
        if row["roles"][2:4]=="YS":shadow_role="Y"
        elif row["roles"][2:4]=="HS":shadow_role="H"
        fade=any(x[1]=="geo_update_layer_transparency" for x in row["fixups"])
        if shadow_role is None and not fade:return None
        command(0x20,800);command(4)
        if shadow_role is not None:
            command(0x16,optimized if shadow_role=="Y" else legacy,role=shadow_role)
            word("S",solidity|(scale<<16));command(4)
        if fade:
            command(0x18);pointer("geo_update_layer_transparency")
            switch("geo_switch_anim_state")
        dl(4,target)
        if fade:dl(5,target+"_transparent");command(5)
        if shadow_role is not None:command(5)
        command(5);command(1)
    else:return None
    if "".join(roles)!=row["roles"] or fixups!=row["fixups"]:return None
    return raw,bytes(native)

def reviewed_insertion(row):
    # Exact, source-reviewed additions to the pinned donor. All original
    # commands remain subject to complete ROM and native digest checks.
    path,name,roles=row["path"],row["name"],row["roles"]
    expected_fixups=[]
    def unique_pointer(target):
        hits=[i for i,t in row["fixups"] if t==target]
        return hits[0] if len(hits)==1 else None
    # Reviewed additions found by comparing the pinned donor with retail
    # scripts. Anchor on the exact linked callback, not an absolute word
    # number that changes with GODDARD or other build-time features.
    skip_paths={
        ("levels/intro/script.c","level_intro_splash_screen"):("level_intro_mario_head_regular",1,True),
        ("levels/intro/script.c","level_intro_mario_head_regular"):("level_intro_mario_head_regular_skip",2,False),
        ("levels/menu/script.c","level_main_menu_entry_1"):("level_main_menu_entry_1_skip",4,False),
    }
    if row["ctype"]=="LevelScript" and (path,name) in skip_paths:
        target,flag,music=skip_paths[path,name]
        # The splash also jumps to the head at the final execute. Select
        # only the pointer with the four-word GET_OR_SET/JUMP_IF shape.
        hits=[i for i,t in row["fixups"] if t==target and i>=3 and roles[i-3:i+1]=="BBWP"]
        if len(hits)!=1:return None
        at=hits[0]-3;extra="BBWP"+("H" if music else "")
        words=(0x0501043c,0x00000c0c,flag,0)+((0x00000437,) if music else ())
        expected_fixups=[[at+3,target]]
    elif (path,name,row["ctype"])==("levels/scripts.c","level_main_scripts_entry","LevelScript"):
        ix=unique_pointer("lvl_init_from_save_file")
        if ix is None or ix<3 or roles[ix-3:ix+1]!="HHHP":return None
        at=ix-2;extra="H";words=(0x0415,)
    elif (path,name,row["ctype"])==("levels/intro/script.c","level_intro_entry_4","LevelScript"):
        ix=unique_pointer("lvl_init_intro_level_select")
        if ix is None or ix<1:return None
        at=ix-1;extra="HP";words=(0x0811,0)
        expected_fixups=[[ix,"lvl_init_intro_level_select"]]
    elif path=="levels/intro/geo.c" and name in ("intro_geo_mario_head_regular","intro_geo_mario_head_dizzy") and row["ctype"]=="GeoLayout":
        ix=unique_pointer("geo_intro_face_easter_egg")
        if ix is None or ix<1:return None
        at=ix-1;extra="HP";words=(0x18,0)
        expected_fixups=[[ix,"geo_intro_face_easter_egg"]]
    elif (path,name,row["ctype"])==("levels/sl/script.c","script_func_local_2","LevelScript"):
        # The optional cracked-ice platform is donor-authored placement.
        ix=unique_pointer("bhvUnusedPoundablePlatform")
        if ix is None or ix<5 or roles!="OSSSWPMOSSSWPMH":return None
        at=ix-5;extra="OSSSWPM"
        words=(0x001f1c24,(1843<<16)|4377,4361,0,0,0,55)
        expected_fixups=[[ix,"bhvUnusedPoundablePlatform"]]
    elif (path,name,row["ctype"])==("levels/castle_inside/script.c","level_castle_inside_entry","LevelScript"):
        # INIT_LEVEL followed by four original segment loads; the donor
        # adds common0 geometry/data before allocating the level pool.
        at=13;extra="LDDLDD"
        if not roles.startswith("H"+"LDD"*6+"H"):return None
        words=(0x0c18,0,0,0x0c17,0,0)
    elif (path,name,row["ctype"])==("levels/ending/geo.c","ending_geo_000050","GeoLayout"):
        # The donor enables the original EU-only background color in US.
        at=8;extra="HZ"
        if not roles.startswith("HSS"+"H"*5+"HZHP"):return None
        if [11,"geo_exec_cake_end_screen"] not in row["fixups"]:return None
        words=(0x00010019,0)
    else:return None
    stop=at+len(extra)
    if roles[at:stop]!=extra or [f for f in row["fixups"] if at<=f[0]<stop]!=expected_fixups:return None
    original=roles[:at]+roles[stop:]
    fixups=[[i if i<at else i-len(extra),target] for i,target in row["fixups"] if not at<=i<stop]
    return at,original,fixups,b"".join(struct.pack("<Q",w) for w in words)

def reviewed_insertion_match(row,native,images,witnesses):
    plan=reviewed_insertion(row)
    if plan is None:return None
    at,roles,fixups,insert=plan
    start=8*at
    if native[start:start+len(insert)]!=insert:return None
    projected=native[:start]+native[start+len(insert):]
    return projected_script_match(row,projected,roles,fixups,images,witnesses,"reviewed-script-insertion")

def projected_script_match(row,projected,roles,fixups,images,witnesses,transform,guard=None):
    # Use a bounded scalar anchor from the unchanged original commands.
    # Try the most distinctive complete words, then verify every byte
    # after canonical conversion and independently known pointer targets.
    if len(projected)!=8*len(roles):return None
    try:words=reverse_words(projected,roles)
    except ValueError:return None
    anchors=[]
    for i,word in enumerate(words):
        if word is None or word==bytes(4):continue
        tail=[]
        for w in words[i:i+6]:
            if w is None:break
            tail.append(w)
        anchors.append((i,b"".join(tail)))
    n=raw_extent(roles)
    for i,anchor in sorted(anchors,key=lambda x:-len(x[1]))[:12]:
        matches={};hits=0;overflow=False
        for block,image in sorted(images.items()):
            pos=image.find(anchor)
            while pos>=0:
                if pos%4==0:
                    hits+=1
                    if hits>10000:overflow=True;break
                    off=pos-4*i
                    if 0<=off and off+n<=len(image):
                        raw=image[off:off+n]
                        try:
                            if (guard is None or guard(raw)) and convert(raw,roles)==projected and check_pointer_witnesses(raw,fixups,witnesses,roles):
                                matches.setdefault(v.sha(raw),(block,off))
                        except ValueError:pass
                    if len(matches)>1:return None
                pos=image.find(anchor,pos+1)
            if overflow:break
        if overflow:continue
        if len(matches)!=1:return None
        sha,(block,off)=next(iter(matches.items()))
        return dict(row,transform=transform,block=block,offset=off,raw_sha256=sha)
    return None

def reviewed_substitution(row):
    # Source-reviewed substitutions: the original guard and full native
    # digest remain mandatory, including original pointer shapes.
    path,name,roles=row["path"],row["name"],row["roles"]
    fs=row["fixups"]
    if (path,name,row["ctype"])==("levels/ending/script.c","level_ending_entry","LevelScript"):
        # Donor ending returns to the title on START instead of looping.
        at=len(roles)-9
        if at<1 or roles[at:]!="HPBBHLDDP":return None
        if [f for f in fs if f[0]>=at]!=[[at+1,"lvl_end_screen_start_button_reset"],[at+8,"level_intro_mario_head_regular"]]:return None
        raw=bytes.fromhex("05080000")
        old=struct.pack("<2Q",0x0805,0)
        new=struct.pack("<9Q",0x00010812,0,0x4b010833,0,0x00780403,0x1000,0,0,0)
        old_roles=roles[:at]+"HP"
        fixups=[f for f in fs if f[0]<at]+[[at+1,"level_ending_entry + 17"]]
        return at,9,old_roles,fixups,raw,old,new
    if (path,name,row["ctype"])==("levels/castle_inside/script.c","script_func_local_2","LevelScript"):
        # The donor swaps consecutive warp IDs 6B and 6C. They are
        # followed by the unchanged 6D warp and RETURN.
        at=len(roles)-7;span=4;original_roles="BBBB"
        if at<0 or roles[at:]!="BBBBBBH" or any(i>=at for i,_ in fs):return None
        raw=bytes.fromhex("26086b06 026b0000 26086c06 026c0000")
        inserted=convert(raw[8:]+raw[:8],original_roles)
        return at,span,roles,fs,raw,convert(raw,original_roles),inserted
    if row["ctype"]!="GeoLayout":return None
    if (path,name)==("levels/ssl/spindel/geo.inc.c","ssl_geo_000764"):
        at=2;span=2;original_roles="HS"
        if not roles.startswith("HHHS") or any(at<=i<at+span for i,_ in fs):return None
        raw=bytes.fromhex("16000032 00b40000")
        inserted=struct.pack("<2Q",0x00320016,0x006400b4)
        original_fixups=fs
    elif (path,name)==("actors/whomp/geo.inc.c","whomp_geo"):
        at=5;span=2;original_roles="HS"
        if not roles.startswith("HHHSHHS"):return None
        if any(at<=i<at+span for i,_ in fs):return None
        raw=bytes.fromhex("16000033 00b40000")
        inserted=struct.pack("<2Q",0x00330016,0x006400b4)
        original_fixups=fs
    elif (path,name)==("actors/king_bobomb/geo.inc.c","king_bobomb_geo"):
        eyes=[i for i,target in fs if target=="king_bobomb_dl_eyes"]
        if len(eyes)!=1:return None
        at=eyes[0]-5;span=10;original_roles="HSP"
        if at<0 or roles[at:at+span]!="HPHHSPHSPH":return None
        if [f for f in fs if at<=f[0]<at+span]!=[[at+1,"geo_switch_anim_state"],[at+5,"king_bobomb_dl_eyes"],[at+8,"king_bobomb_dl_eyes_blink"]]:return None
        raw=bytes.fromhex("13040000 00000000 0500b2d0")
        inserted=struct.pack("<10Q",0x0002000e,0,4,0x0413,0,0,0x0413,0,0,5)
        original_fixups=([f for f in fs if f[0]<at]+[[at+2,"king_bobomb_seg5_dl_0500B2D0"]]+
                         [[i-span+len(original_roles),target] for i,target in fs if i>=at+span])
    else:return None
    old_roles=roles[:at]+original_roles+roles[at+span:]
    return at,span,old_roles,original_fixups,raw,convert(raw,original_roles),inserted

def reviewed_substitution_match(row,native,images,witnesses):
    plan=reviewed_substitution(row)
    if plan is None:return None
    at,span,roles,fixups,raw,old,new=plan
    if native[8*at:8*(at+span)]!=new:return None
    projected=native[:8*at]+old+native[8*(at+span):]
    off=raw_word_offset(roles,at)
    return projected_script_match(row,projected,roles,fixups,images,witnesses,
                                  "reviewed-actor-substitution",
                                  lambda data:data[off:off+len(raw)]==raw)

def reviewed_act_select(row):
    # In the native star selector, the skip branch is new and the init
    # callback moved ahead of the transition. The exit delay is 5 vs 1.
    if (row["path"],row["name"],row["ctype"])!=("levels/menu/script.c","level_main_menu_entry_2","LevelScript"):return None
    roles=row["roles"];fs=row["fixups"]
    hits=[i for i,t in fs if t=="level_main_menu_entry_2_skip" and i>=3 and roles[i-3:i+1]=="BBWP"]
    if len(hits)!=1:return None
    at=hits[0]-3
    if roles[at:at+10]!="BBWPHPBBHH" or not roles.endswith("HH") or at+10>len(roles)-2:return None
    if [f for f in fs if at<=f[0]<at+10]!=[[at+3,"level_main_menu_entry_2_skip"],[at+5,"lvl_init_act_selector_values_and_stars"]]:return None
    old=struct.pack("<6Q",0x10000833,0x00ffffff,0x00100403,0x000d0437,0x0811,0)
    new=struct.pack("<10Q",0x0501043c,0x00000c0c,16,0,0x0811,0,0x10000833,0x00ffffff,0x00100403,0x000d0437)
    original=roles[:at]+"BBHHHP"+roles[at+10:]
    return at,original,old,new

def act_select_project(row,native):
    plan=reviewed_act_select(row)
    if plan is None:return None
    at,roles,old,new=plan
    if native[8*at:8*at+len(new)]!=new or native[-16:]!=struct.pack("<2Q",0x00050404,0x0402):return None
    return native[:8*at]+old+native[8*at+len(new):-16]+struct.pack("<2Q",0x00010404,0x0402)

def act_select_convert(row,raw):
    plan=reviewed_act_select(row);need(plan is not None,"invalid star selector edit")
    at,roles,old,new=plan
    data=convert(raw,roles)
    need(data[8*at:8*at+len(old)]==old and data[-16:]==struct.pack("<2Q",0x00010404,0x0402),"original star selector control changed")
    return data[:8*at]+new+data[8*at+len(old):-16]+struct.pack("<2Q",0x00050404,0x0402)

def reviewed_debug_select(row):
    # The Zelda-style debug selector removes ten original translated
    # display lists and adds a new text callback. The old coordinates
    # are never embedded: only their command shape is authenticated and
    # the unchanged prefix/suffix must reproduce the full native digest.
    if (row["path"],row["name"],row["ctype"])!=("levels/intro/geo.c","intro_geo_000414","GeoLayout"):return None
    roles=row["roles"];fs=row["fixups"]
    hits=[i for i,t in fs if t=="geo_debug_level_select_strings"]
    if len(hits)!=1:return None
    at=hits[0]-3;before=at-2
    if before<0 or roles[before:]!="HHHHHPHHH":return None
    if [f for f in fs if f[0]>=before]!=[[at+3,"geo_debug_level_select_strings"]]:return None
    old_block="H"+"HSP"*10+"H"
    old_roles=roles[:before]+old_block+"HHHH"
    new=struct.pack("<5Q",0x0c,4,0x18,0,5)
    return before,at,old_roles,old_block,new

def debug_select_anchors(row,native):
    plan=reviewed_debug_select(row)
    if plan is None:return []
    before,at,roles,block,new=plan
    if native[8*at:8*(at+5)]!=new or native[8*before:8*at]!=struct.pack("<2Q",5,5) or native[-16:]!=struct.pack("<2Q",5,1):return []
    anchors=scalar_anchors(native[:8*before],row["roles"][:before])
    suffix=native[8*before:8*at]+native[-16:]
    return anchors+[(4*(before+len(block))+off,word) for off,word in scalar_anchors(suffix,"HHHH")]

def debug_select_convert(row,raw):
    plan=reviewed_debug_select(row);need(plan is not None,"invalid debug selector edit")
    before,at,roles,block,new=plan
    data=convert(raw,roles)
    start=8*before;end=start+8*len(block)
    part=data[start:end]
    need(part[:8]==struct.pack("<Q",4) and part[-8:]==struct.pack("<Q",5),"original debug selector node boundaries changed")
    for i in range(10):
        ix=1+3*i
        need(part[8*ix:8*ix+2]==bytes([0x11,0x81]),"original debug selector translate command changed")
        raw_pointer,=struct.unpack_from(">I",raw,4*(before+ix+2))
        need(raw_pointer>>24==7,"original debug selector display list segment changed")
    suffix=data[end:]
    need(suffix==struct.pack("<4Q",5,5,5,1),"original debug selector closing commands changed")
    return data[:start]+suffix[:16]+new+suffix[16:]

def reviewed_head_geo(row):
    # US retail has neither the SH/CN face callback nor the SH rumble
    # notice; the donor enables both in its native title-screen build.
    if row["path"]!="levels/intro/geo.c" or row["ctype"]!="GeoLayout" or row["name"] not in ("intro_geo_mario_head_regular","intro_geo_mario_head_dizzy"):return None
    roles=row["roles"];fs=row["fixups"]
    face=[i for i,t in fs if t=="geo_intro_face_easter_egg"]
    rumble=[i for i,t in fs if t=="geo_intro_rumble_pak_graphic"]
    if len(face)!=1 or len(rumble)!=1:return None
    at=face[0]-1;bt=rumble[0]-3
    if at<0 or bt<at+2 or roles[at:at+2]!="HP" or roles[bt:]!="HHHPHHH":return None
    if [f for f in fs if at<=f[0]<at+2 or bt<=f[0]<bt+5]!=[[at+1,"geo_intro_face_easter_egg"],[bt+3,"geo_intro_rumble_pak_graphic"]]:return None
    parameter=1 if row["name"].endswith("_dizzy") else 0
    first=struct.pack("<2Q",0x18,0)
    second=struct.pack("<5Q",0x0c,4,0x18|(parameter<<16),0,5)
    old=roles[:at]+roles[at+2:bt]+roles[bt+5:]
    return at,bt,old,first,second

def head_geo_project(row,native):
    p=reviewed_head_geo(row)
    if p is None:return None
    at,bt,roles,first,second=p
    if native[8*at:8*at+len(first)]!=first or native[8*bt:8*bt+len(second)]!=second:return None
    return native[:8*at]+native[8*at+len(first):8*bt]+native[8*bt+len(second):]

def head_geo_convert(row,raw):
    p=reviewed_head_geo(row);need(p is not None,"invalid title geometry additions")
    at,bt,roles,first,second=p
    data=convert(raw,roles);bt-=len(first)//8
    return data[:8*at]+first+data[8*at:8*bt]+second+data[8*bt:]

def generated_control(row):
    """Donor-authored PC menu routing: not retail ROM payload.
    Produce only explicitly reviewed commands and symbol fixup shapes.
    """
    path,name=row["path"],row["name"]
    # An empty control graph (branch-and-link NULL) is a structural
    # zero command, not a model or a reconstructed retail scene.
    if (path,name,row["ctype"])==("actors/test_platform/geo.inc.c","test_platform_geo","GeoLayout"):
        return bytes(16) if row["roles"]=="HZ" and not row["fixups"] else None
    if row["ctype"]!="LevelScript":return None
    roles=[];fixups=[];words=[]
    def add(role,value=0,target=None):
        if role=="P":fixups.append([len(roles),target])
        roles.append(role);words.append(value)
    def jump(target):
        add("H",0x0805);add("P",target=target)
    def execute(target):
        add("L",0x1001);add("D");add("D");add("P",target=target)
    def jump_eq(value,target):
        add("B",0x020c0c);add("W",value);add("P",target=target)
    if path=="levels/menu/script.c":
        if name=="level_main_menu_entry_1_skip":
            add("H",0x00100413) # SET_REG(LEVEL_CASTLE_GROUNDS)
            execute("level_main_scripts_entry")
        elif name=="level_main_menu_entry_2_skip":
            add("H",0x0402) # EXIT
        else:return None
    elif path=="levels/intro/script.c":
        if name in ("level_intro_mario_head_regular","level_intro_mario_head_dizzy"):
            jump(name+"_skip") # PC build without GODDARD_MFACE
        elif name in ("level_intro_mario_head_regular_skip","level_intro_mario_head_dizzy_skip"):
            regular=name=="level_intro_mario_head_regular_skip"
            add("H",0x041b);add("H",0x0414)
            add("H",0x0812|((1 if regular else 2)<<16))
            add("P",target="lvl_intro_update")
            jump_eq(100,"script_intro_L1");jump_eq(101,"script_intro_L2")
            execute("level_main_menu_entry_1" if regular else "level_intro_splash_screen")
        else:return None
    else:return None
    if "".join(roles)!=row["roles"] or fixups!=row["fixups"]:return None
    return b"".join(struct.pack("<Q",w) for w in words)

def row_extent(row):
    if row.get("transform")=="reviewed-act-select":
        plan=reviewed_act_select(row);need(plan is not None,"invalid star selector layout")
        return raw_extent(plan[1])
    if row.get("transform")=="reviewed-debug-select":
        plan=reviewed_debug_select(row);need(plan is not None,"invalid debug selector layout")
        return raw_extent(plan[2])
    if row.get("transform")=="reviewed-head-geo":
        plan=reviewed_head_geo(row);need(plan is not None,"invalid title geometry layout")
        return raw_extent(plan[2])
    if row.get("transform")=="reviewed-actor-substitution":
        plan=reviewed_substitution(row)
        need(plan is not None,"invalid reviewed actor substitution")
        return raw_extent(plan[2])
    if row.get("transform")=="generated-pc-control":
        need(generated_control(row) is not None,"invalid generated PC control")
        return 0
    if row.get("transform")=="reviewed-script-insertion":
        plan=reviewed_insertion(row)
        need(plan is not None,"invalid reviewed script insertion")
        return raw_extent(plan[1])
    if row.get("transform")=="reviewed-geo-branches":
        recipe=reviewed_branch_recipe(row)
        need(recipe is not None,"invalid reviewed GeoLayout branches")
        return len(recipe[0])
    return raw_extent(row["roles"])+(8 if row.get("transform")=="omit-baked-tree-shadow" else 0)

def shadow_strip(row,raw):
    marker=shadow_command(row)
    need(marker is not None,"unreviewed baked-shadow script")
    hits=[i for i in range(0,len(raw)-7,4) if raw[i:i+8]==marker]
    need(len(hits)==1,"missing or repeated original baked-shadow command")
    i=hits[0]
    need(row["roles"][i//4:i//4+1]!="P","shadow command starts inside a native pointer role")
    return raw[:i]+raw[i+8:]

def row_convert(row,raw):
    if row.get("transform")=="reviewed-act-select":return act_select_convert(row,raw)
    if row.get("transform")=="reviewed-debug-select":return debug_select_convert(row,raw)
    if row.get("transform")=="reviewed-head-geo":return head_geo_convert(row,raw)
    if row.get("transform")=="reviewed-actor-substitution":
        plan=reviewed_substitution(row)
        need(plan is not None,"invalid reviewed actor substitution")
        at,_,roles,_,guard,old,new=plan
        off=raw_word_offset(roles,at)
        need(raw[off:off+len(guard)]==guard,"original actor command changed")
        original=convert(raw,roles)
        return original[:8*at]+new+original[8*at+len(old):]
    if row.get("transform")=="generated-pc-control":
        native=generated_control(row)
        need(raw==b"" and native is not None,"invalid generated PC control input")
        return native
    if row.get("transform")=="reviewed-script-insertion":
        plan=reviewed_insertion(row)
        need(plan is not None,"invalid reviewed script insertion")
        at,roles,_,insert=plan
        original=convert(raw,roles)
        return original[:8*at]+insert+original[8*at:]
    if row.get("transform")=="reviewed-geo-branches":
        recipe=reviewed_branch_recipe(row)
        need(recipe is not None and raw==recipe[0],"original reviewed GeoLayout mismatch")
        return recipe[1]
    if row.get("transform")=="omit-baked-tree-shadow":
        raw=shadow_strip(row,raw)
    return convert(raw,row["roles"])

def reviewed_shadow_match(row,native,images,witnesses):
    recipe=reviewed_branch_recipe(row)
    if recipe is not None and recipe[1]==native:
        raw=recipe[0]
        candidates=[]
        for block,image in sorted(images.items()):
            pos=image.find(raw)
            while pos>=0:
                if pos%4==0:candidates.append((block,pos))
                pos=image.find(raw,pos+1)
        if candidates:
            block,off=candidates[0]
            return dict(row,transform="reviewed-geo-branches",block=block,
                        offset=off,raw_sha256=v.sha(raw))
    marker=shadow_command(row)
    if marker is None:return None
    candidate=dict(row,transform="omit-baked-tree-shadow")
    n=row_extent(candidate);matches={}
    for block,image in sorted(images.items()):
        pos=image.find(marker)
        while pos>=0:
            if pos%4==0:
                # The exact removed command is an independent anchor.
                # Enumerate every possible aligned position within the
                # reviewed source extent, then require full native parity.
                for at in range(0,n-7,4):
                    off=pos-at
                    if off<0 or off+n>len(image):continue
                    raw=image[off:off+n]
                    try:
                        stripped=shadow_strip(candidate,raw)
                        if convert(stripped,row["roles"])!=native:continue
                        if not check_pointer_witnesses(stripped,row["fixups"],witnesses,row["roles"]):continue
                    except ValueError:continue
                    matches.setdefault(v.sha(raw),(block,off))
            if len(matches)>1:return None
            pos=image.find(marker,pos+1)
    if len(matches)!=1:return None
    sha,(block,off)=next(iter(matches.items()))
    return dict(candidate,block=block,offset=off,raw_sha256=sha)

def raw_word_offset(roles,index):
    return 4*(index-roles[:index].count("M")-roles[:index].count("T"))

def raw_extent(roles):
    return 24 if roles==ANIM_ROLES else 4*(len(roles)-roles.count("M")-roles.count("T"))

def convert(raw,roles):
    need(len(raw)==raw_extent(roles),"script extent mismatch")
    if roles==ANIM_ROLES:
        fields=struct.unpack(">6hIII",raw)
        need(all(p and p%2==0 for p in fields[6:8]),"invalid animation array pointer")
        return struct.pack("<6h4xQQI4x",*fields[:6],0,0,fields[8])
    result=bytearray();at=0;carry=None
    for i,kind in enumerate(roles):
        if kind in "MT":
            need(carry is not None and carry[0]==kind,"invalid inserted level command field")
            result.extend(carry[1]+bytes(4));carry=None
            continue
        word=raw[at:at+4];at+=4
        if kind=="P":
            address,=struct.unpack(">I",word)
            need(address!=0 and address%4==0,"invalid original script pointer")
            result.extend(bytes(8))
        elif kind=="Z":
            need(word==bytes(4),"nonzero original null script pointer")
            result.extend(bytes(8))
        elif kind=="Y":
            op,unused,shadow=struct.unpack(">BBH",word)
            need((op,unused)==(0x16,0) and shadow in SHADOW_IDS,"unsupported original shadow type")
            result.extend(struct.pack("<BBH",op,unused,SHADOW_IDS[shadow])+bytes(4))
        elif kind=="N":
            value,=struct.unpack(">i",word)
            need(value<0,"invalid negative script word")
            result.extend(struct.pack("<q",value))
        elif kind=="D":
            address,=struct.unpack(">I",word)
            need(address!=0 and address%4==0,"invalid removed segmented load pointer")
            result.extend(bytes(8))
        elif kind=="L":
            op,length,seg=struct.unpack(">BBH",word)
            need((op,length) in ((0,16),(1,16),(0x17,12),(0x18,12),(0x1a,12)) and seg<32,"invalid segmented load header")
            result.extend(bytes([op,length,0,0])+bytes(4))
        elif kind=="F":
            need(word==bytes.fromhex("16100000"),"invalid fixed load header")
            result.extend(word+bytes(4))
        elif kind in ("J","K"):
            op,length,model=struct.unpack(">BBH",word)
            need((op,length)==(0x22,8) and (44<=model<=47 if kind=="J" else model==123),"unexpected original model ID")
            result.extend(struct.pack("<BBH",op,length,model+15 if kind=="J" else 59)+bytes(4))
        elif kind in ("U","V"):
            op,length,index,condition=word
            need((op,length)==(0x3b,12) and index in (0,1),"invalid original whirlpool command")
            need((kind=="U" and index==0 and condition==0) or (kind=="V" and condition==(2 if index==1 else 3)),"unexpected original whirlpool condition")
            result.extend(bytes([op,length,index,63 if kind=="U" else 62])+bytes(4))
        elif kind in ("O","Q","X"):
            op,length,acts,model=word
            need((op,length)==(0x24,0x18) and carry is None and roles[i:i+7] in (kind+"SSSWPM",kind+"SSSNPM"),"invalid original object command")
            if kind=="Q":
                need(model==123,"unexpected original podium model")
                model=59
            elif kind=="X":
                need(model==55,"unexpected original VCUTM spawner model")
                model=0
            result.extend(bytes([op,0x1c,acts,0])+bytes(4))
            carry=("M",struct.pack("<I",model))
        elif kind=="C":
            op,length,both=struct.unpack(">BBH",word)
            need((op,length)==(0x21,8) and carry is None and roles[i:i+3]=="CPT","invalid original model command")
            result.extend(bytes([op,12,0,0])+bytes(4))
            carry=("T",struct.pack("<HH",both>>12,both&0xfff))
        else:
            fmts=SHAPES[kind]
            result.extend(struct.pack(fmts[1],*struct.unpack(fmts[0],word))+bytes(4))
    need(at==len(raw) and carry is None,"incomplete level command conversion")
    return bytes(result)

def reverse_words(native,roles):
    """Find exact original word anchors, accounting for widened commands."""
    words=[]
    for i,kind in enumerate(roles):
        word=native[8*i:8*i+8]
        if kind=="P":words.append(None)
        elif kind in ("Z","D"):
            need(word==bytes(8),"native null pointer changed")
            words.append(bytes(4) if kind=="Z" else None)
        elif kind=="Y":
            op,unused,shadow,pad=struct.unpack("<BBHI",word)
            need((op,unused)==(0x16,0) and shadow in SHADOW_IDS.values() and not pad,"invalid optimized shadow command")
            # Several old IDs intentionally converge on the new circle or
            # square. Do not invent an inverse; anchor on unchanged words.
            words.append(None)
        elif kind=="N":
            value,=struct.unpack("<q",word)
            need(-(1<<31)<=value<0,"invalid signed native word")
            words.append(struct.pack(">i",value))
        else:
            need(word[4:]==bytes(4),"noncanonical scalar word")
            if kind in "MT":continue
            if kind=="L":
                need(word[:2] in (bytes([0,16]),bytes([1,16]),bytes([0x17,12]),bytes([0x18,12]),bytes([0x1a,12])) and word[2:4]==bytes(2),"native segmented command changed")
                words.append(None)
            elif kind=="F":
                need(word[:4]==bytes.fromhex("16100000"),"native fixed load changed");words.append(word[:4])
            elif kind in ("J","K"):
                op,length,model=struct.unpack("<BBH",word[:4])
                need((op,length)==(0x22,8) and (59<=model<=62 if kind=="J" else model==59),"unexpected native model ID")
                words.append(struct.pack(">BBH",op,length,model-15 if kind=="J" else 123))
            elif kind in ("U","V"):
                op,length,index,acts=word[:4]
                need((op,length)==(0x3b,12) and index in (0,1) and acts==(63 if kind=="U" else 62),"unexpected native whirlpool acts")
                need(kind!="U" or index==0,"unexpected all-acts whirlpool index")
                words.append(bytes([op,length,index,0 if kind=="U" else (2 if index==1 else 3)]))
            elif kind in ("O","Q","X"):
                need(word[:2]==bytes([0x24,0x1c]) and word[3]==0 and roles[i:i+7] in (kind+"SSSWPM",kind+"SSSNPM"),"native object command changed")
                model,=struct.unpack_from("<Q",native,8*(i+6));need(model<=255,"expanded native model ID")
                if kind=="Q":
                    need(model==59,"unexpected native podium model")
                    model=123
                elif kind=="X":
                    need(model==0,"unexpected native VCUTM spawner model")
                    model=55
                words.append(bytes([0x24,0x18,word[2],model]))
            elif kind=="C":
                need(word[:4]==bytes.fromhex("210c0000") and roles[i:i+3]=="CPT","native model load changed")
                layer,model,padding=struct.unpack_from("<HHI",native,8*(i+2))
                need(layer<16 and model<4096 and padding==0,"expanded native model/layer ID")
                words.append(struct.pack(">BBH",0x21,8,(layer<<12)|model))
            else:
                a,b=SHAPES[kind];words.append(struct.pack(a,*struct.unpack(b,word[:4])))
    return words

def symbols(elf):
    out=defaultdict(list)
    for name,addr,n,kind,bind,idx in elf.symbols():
        if kind not in (1,2) or not 0<idx<len(elf.sections):continue
        sec=elf.sections[idx]
        if sec.flags&SHF_ALLOC and sec.addr<=addr<=sec.addr+sec.size-n:
            out[name].append((addr,n,bind,sec,kind))
    return out

def canonical(native,roles,exprs,syms):
    need(len(native)==8*len(roles),"native script extent changed")
    if roles==ANIM_ROLES:
        need(native[12:16]==bytes(4) and native[36:40]==bytes(4),"noncanonical animation descriptor padding")
    else:reverse_words(native,roles)
    out=bytearray(native);fixups=[]
    for i,expr in exprs:
        ptr,=struct.unpack_from("<Q",native,i*8)
        matches=pointer_symbols(expr,ptr,syms)
        need(len(matches)==1,"ambiguous script pointer")
        fixups.append([i,expr]);struct.pack_into("<Q",out,i*8,0)
    return bytes(out),fixups

def scene_suffix(name):
    match=re.search(r"_geo_([0-9a-fA-F]{6})$",name)
    return int(match[1],16) if match else None

def scene_witnesses(rows):
    bases=defaultdict(set)
    for r in rows:
        if r.get("match_kind")=="canonical-equivalent" or "transform" in r:continue
        suffix=scene_suffix(r["name"])
        if r["ctype"]=="GeoLayout" and suffix is not None and r["offset"]>=suffix:
            bases[owner(r["path"])].add((r["block"],r["offset"]-suffix))
    return bases

def pointer_witnesses(gfx):
    out={}
    if gfx is not None:
        import gfx_rom
        for r in gfx_rom.validate(gfx):
            if r.get("match_kind")=="canonical-equivalent" or "transform" in r:continue
            loc=source_address(r["name"])
            if loc and r["block"]>=0 and r["offset"]==loc[1]:
                out[r["name"]]=(loc[0]<<24)|loc[1]
    return out

def check_pointer_witnesses(raw,fixups,witnesses,roles):
    for i,name in fixups:
        raw_index=i-roles[:i].count("M")-roles[:i].count("T")
        target,index=pointer_target(name)
        expected=witnesses.get(name)
        if expected is None and target in witnesses:expected=witnesses[target]+4*index
        if expected is not None and struct.unpack_from(">I",raw,4*raw_index)[0]!=expected:
            return False
    return True

def named_scene_match(row,native,images,bases,witnesses):
    suffix=scene_suffix(row["name"])
    if suffix is None or row["ctype"]!="GeoLayout":return None
    evidence=bases.get(owner(row["path"]),())
    if len(evidence)!=1:return None
    block,base=next(iter(evidence));off=base+suffix;n=raw_extent(row["roles"])
    image=images.get(block,b"")
    if off<0 or off%4 or off+n>len(image):return None
    raw=image[off:off+n]
    try:converted=convert(raw,row["roles"])
    except ValueError:return None
    if converted!=native or not check_pointer_witnesses(raw,row["fixups"],witnesses,row["roles"]):return None
    return dict(row,block=block,offset=off,raw_sha256=v.sha(raw))

def native_shape(native,roles,ctype=None):
    # CMD_W(a) can sign extend negative signed C expressions on LP64.
    if roles==ANIM_ROLES:return roles
    need(len(native)==8*len(roles),"native script extent changed")
    out=[]
    for i,kind in enumerate(roles):
        word=native[8*i:8*i+8]
        if kind=="W" and word[4:]==b"\xff"*4 and word[3]&128:kind="N"
        elif ctype=="GeoLayout" and kind=="H" and roles[i:i+2]=="HS" and word[:2]==b"\x16\0" and word[4:]==bytes(4):
            shadow,=struct.unpack_from("<H",word,2)
            if shadow in SHADOW_IDS.values():kind="Y"
        out.append(kind)
    return "".join(out)

def source_shapes(d):
    return d.get("shapes") or ([d["shape"]] if d["shape"] is not None else [])

def compatible_bindings(e,definition,symbol,syms):
    path,digest,d=definition
    need(symbol[2]==(0 if d["local"] else 1),"native declaration binding mismatch")
    raw=contents(e,symbol[:4]);matches={}
    reason=d.get("reason","unsupported script shape")
    for roles,exprs in source_shapes(d):
        try:
            need(d["bound"] is None or d["bound"]==len(roles),"native declaration mismatch")
            roles=native_shape(raw,roles,d["ctype"])
            native,fixups=canonical(raw,roles,exprs,syms)
            key=(roles,tuple(map(tuple,fixups)),native)
            matches[key]=(path,digest,d,roles,native,fixups)
        except ValueError as exc:reason=str(exc)
    need(len(matches)==1,reason if not matches else "ambiguous conditional native shape")
    return next(iter(matches.values()))

def local_reference_witnesses(e,src,syms):
    """Resolve duplicate local names via exact same-source references.

    A uniquely bound caller's linked pointer authenticates which local
    definition it references. Never infer ownership from address order.
    """
    result=defaultdict(set)
    for name,defs in src.items():
        if len(defs)!=1:continue
        linked=[x for x in syms.get(name,[]) if x[4]==1 and x[1] and x[3].type==SHT_PROGBITS]
        if len(linked)!=1:continue
        try:path,_,_,roles,native,fixups=compatible_bindings(e,defs[0],linked[0],syms)
        except ValueError:continue
        raw=contents(e,linked[0][:4])
        for i,expr in fixups:
            target,index=pointer_target(expr)
            if index or len(src.get(target,[]))<2:continue
            same=[d for d in src[target] if d[0]==path and d[2]["local"]]
            if len(same)!=1:continue
            ptr,=struct.unpack_from("<Q",raw,i*8)
            if ptr:result[(path,target)].add(ptr)
    return result


def bind_definitions(e,defs,linked,syms,witnesses=None):
    # Repeated static symbols across separate TUs are matched by exact extent,
    # field layout and every linked pointer. Only one-to-one edges survive.
    if len(defs)==len(linked)==1:
        return [compatible_bindings(e,defs[0],linked[0],syms)],None
    per_source=Counter(x[0] for x in defs)
    edges={};degrees=Counter();source_degrees=Counter()
    for i,d in enumerate(defs):
        if per_source[d[0]]!=1 or not d[2]["local"]:continue
        expected=(witnesses or {}).get((d[0],d[2]["name"]),set())
        if len(expected)>1:continue
        for j,s in enumerate(linked):
            if expected and s[0] not in expected:continue
            try:bound=compatible_bindings(e,d,s,syms)
            except ValueError:continue
            edges[i,j]=bound;degrees[j]+=1;source_degrees[i]+=1
    found=[bound for (i,j),bound in edges.items() if degrees[j]==source_degrees[i]==1]
    return found,None if len(found)==len(linked) else "ambiguous source or ELF symbol"

def animation_matches(native,values,indices,images):
    # Array recipes can choose an earlier byte-identical occurrence, even
    # in another block. A descriptor's actual segmented pointers must be
    # verified against BOTH complete independently authenticated arrays,
    # rather than compared with arbitrary representative recipe offsets.
    import array_rom
    need(values["ctype"]=="s16" and indices["ctype"]=="u16" and
         not any("transform" in r for r in (values,indices)),
         "incompatible animation array provenance")
    def exact_target(image,ptr,row):
        off=ptr&0xffffff;n=2*row["count"]
        return off%2==0 and off+n<=len(image) and v.sha(array_rom.swap(image[off:off+n],2))==row["sha256"]
    nums=struct.unpack_from("<6h",native);length,=struct.unpack_from("<I",native,32)
    anchor=struct.pack(">6h",*nums);matches={};preferred={}
    for block,image in sorted(images.items()):
        if block<0:continue
        off=image.find(anchor)
        while off>=0:
            if off%4==0 and off+24<=len(image):
                raw=image[off:off+24]
                pv,pi,ln=struct.unpack_from(">III",raw,12)
                if (0<pv>>24<32 and pv>>24==pi>>24 and ln==length and
                    exact_target(image,pv,values) and exact_target(image,pi,indices)):
                    if convert(raw,ANIM_ROLES)==native:
                        sha=v.sha(raw)
                        if len(matches)<2:matches.setdefault(sha,(block,off))
                        if (block==values["block"]==indices["block"] and
                            (pv&0xffffff,pi&0xffffff)==(values["offset"],indices["offset"])):
                            preferred.setdefault(sha,(block,off))
            if len(preferred)>1:return preferred
            off=image.find(anchor,off+1)
    return preferred or matches

def deferred_script_extent(row,kind):
    return row_extent(dict(row,transform=kind) if kind is not None else row)


def deferred_script_decode(row,raw,kind):
    return row_convert(dict(row,transform=kind) if kind is not None else row,raw)


def deferred_script_kinds(row):
    kinds={None}
    if reviewed_insertion(row) is not None:kinds.add("reviewed-script-insertion")
    if reviewed_substitution(row) is not None:kinds.add("reviewed-actor-substitution")
    if reviewed_act_select(row) is not None:kinds.add("reviewed-act-select")
    if reviewed_debug_select(row) is not None:kinds.add("reviewed-debug-select")
    if reviewed_head_geo(row) is not None:kinds.add("reviewed-head-geo")
    if reviewed_branch_recipe(row) is not None:kinds.add("reviewed-geo-branches")
    if shadow_command(row) is not None and set(row["roles"])<=set("BHSWNPZY"):kinds.add("omit-baked-tree-shadow")
    return kinds


def scalar_anchors(native,roles):
    words=reverse_words(native,roles);anchors=[]
    for i,word in enumerate(words):
        if word is None or word==bytes(4):continue
        tail=[]
        for w in words[i:i+8]:
            if w is None:break
            tail.append(w)
        anchors.append((4*i,b"".join(tail)))
    if not anchors:
        for i,k in enumerate(roles):
            if k=="L":
                j=i-roles[:i].count("M")-roles[:i].count("T")
                anchors.append((4*j,native[8*i:8*i+2]))
    return anchors


def deferred_script_row(row,native,source_arrays):
    from deferred_commands import make_plan
    plans=[];roles=row["roles"]
    hint=v.deferred.hint(row["name"])
    def add(kind,anchors=(),raw=None,hint=hint):
        plan=make_plan(kind,deferred_script_extent(row,kind),anchors,hint,raw,align=4)
        if plan is not None:plans.append(plan)
    if roles==ANIM_ROLES:
        refs=[source_arrays.get(name,[]) for _,name in row["fixups"]]
        need(len(refs)==2 and all(len(x)==1 for x in refs),"missing animation array reference")
        values,indices=(x[0] for x in refs)
        need(values["ctype"]=="s16" and indices["ctype"]=="u16" and not any("transform" in x for x in (values,indices)),"incompatible animation array reference")
        row=dict(row,array_refs=[dict(name=x["name"],count=x["count"],sha256=x["sha256"],ctype=x["ctype"]) for x in (values,indices)])
        add(None,[(0,struct.pack(">6h",*struct.unpack_from("<6h",native))),
                  (20,struct.pack(">I",struct.unpack_from("<I",native,32)[0]))])
    else:
        try:add(None,scalar_anchors(native,roles))
        except ValueError:pass
        insertion=reviewed_insertion(row)
        if insertion is not None:
            at,old_roles,_,insert=insertion
            if native[8*at:8*at+len(insert)]==insert:
                projected=native[:8*at]+native[8*at+len(insert):]
                add("reviewed-script-insertion",scalar_anchors(projected,old_roles))
        substitution=reviewed_substitution(row)
        if substitution is not None:
            at,span,old_roles,_,guard,old,new=substitution
            if native[8*at:8*(at+span)]==new:
                projected=native[:8*at]+old+native[8*(at+span):]
                add("reviewed-actor-substitution",[(raw_word_offset(old_roles,at),guard)]+scalar_anchors(projected,old_roles))
        projected=act_select_project(row,native)
        if projected is not None:
            add("reviewed-act-select",scalar_anchors(projected,reviewed_act_select(row)[1]))
        debug_anchors=debug_select_anchors(row,native)
        if debug_anchors:add("reviewed-debug-select",debug_anchors)
        projected=head_geo_project(row,native)
        if projected is not None:add("reviewed-head-geo",scalar_anchors(projected,reviewed_head_geo(row)[2]))
        branch=reviewed_branch_recipe(row)
        if branch is not None and branch[1]==native:
            add("reviewed-geo-branches",raw=branch[0],hint=None)
        marker=shadow_command(row)
        if marker is not None and set(roles)<=set("BHSWNPZY"):
            add("omit-baked-tree-shadow",[(-1,marker)],hint=None)
    need(plans,"no deferred script anchor or reviewed locator")
    return dict(row,block=v.deferred.DEFERRED,offset=0,plans=plans)


def deferred_animation_guard(row,plan,raw,block,image,off):
    if row["roles"]!=ANIM_ROLES:return True
    if block<0 or plan["kind"] is not None:return False
    pv,pi,_=struct.unpack_from(">III",raw,12)
    if not 0<pv>>24<32 or pv>>24!=pi>>24:return False
    import array_rom
    for ptr,ref in zip((pv,pi),row["array_refs"]):
        start=ptr&0xffffff;n=2*ref["count"]
        if start%2 or start+n>len(image) or v.sha(array_rom.swap(image[start:start+n],2))!=ref["sha256"]:
            return False
    return True


def export(donor,elf,rom=None,arrays=None,gfx=None,allow_host=False):
    src=defaultdict(list)
    source_arrays=defaultdict(list)
    if arrays is not None:
        import array_rom
        for r in array_rom.validate(arrays):source_arrays[r["name"]].append(r)
    for folder in ("actors","levels","bin"):
        for p in sorted((donor/folder).rglob("*.c")):
            path=p.relative_to(donor).as_posix();raw=p.read_bytes();text=raw.decode("utf-8")
            if path==LEVEL_DISPATCH_PATH:text=normalize_level_dispatch(text,(donor/"levels/level_defines.h").read_text())
            for d in list(declarations(text))+(list(animation_declarations(text)) if arrays is not None else []):src[d["name"]].append((path,v.sha(raw),d))
    e=Elf(elf);need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"expected native ARM64 ELF")
    syms=symbols(e);images=v.decoded_sources(rom,donor) if rom is not None else {}
    @lru_cache(maxsize=256)
    def hits(anchor):
        out=[]
        for block,image in images.items():
            pos=image.find(anchor)
            while pos>=0:
                if pos%4==0:out.append((block,pos))
                if len(out)>10000:return None
                pos=image.find(anchor,pos+1)
        return tuple(out)
    rows=[];unresolved=[];pending=[]
    witnesses=pointer_witnesses(gfx) if rom is not None else {}
    bound=[]
    local_witnesses=local_reference_witnesses(e,src,syms)
    for name,defs in sorted(src.items()):
        linked=[s for s in syms.get(name,[]) if s[4]==1 and s[1] and s[3].type==SHT_PROGBITS]
        if not linked:continue
        try:
            found,reason=bind_definitions(e,defs,linked,syms,local_witnesses)
            bound.extend(found)
            if reason:unresolved.append([name,reason])
        except ValueError as exc:unresolved.append([name,str(exc)])
    for path,digest,d,roles,native,fixups in bound:
        name=d["name"]
        try:
            row=dict(path=path,name=name,ctype=d["ctype"],local=d["local"],source_sha256=digest,alias=alias(path,name),roles=roles,fixups=fixups,sha256=v.sha(native))
            generated=generated_control(row)
            if generated is not None and generated==native:
                rows.append(dict(row,transform="generated-pc-control",block=-1,
                                 offset=0,raw_sha256=v.sha(b"")));continue
            if rom is None:
                rows.append(deferred_script_row(row,native,source_arrays));continue
            inserted=reviewed_insertion_match(row,native,images,witnesses)
            if inserted is None:inserted=reviewed_substitution_match(row,native,images,witnesses)
            if inserted is not None:
                rows.append(inserted);continue
            canonical_matches={}
            if roles==ANIM_ROLES:
                refs=[source_arrays.get(name,[]) for _,name in fixups]
                need(len(refs)==2 and all(len(x)==1 for x in refs),"missing exact animation array provenance")
                values,indices=(x[0] for x in refs)
                matches=animation_matches(native,values,indices,images)
            else:
                words=reverse_words(native,roles)
                anchors=[]
                for i,word in enumerate(words):
                    if word is None or word==bytes(4):continue
                    tail=[]
                    for w in words[i:i+6]:
                        if w is None:break
                        tail.append(w)
                    anchors.append((i,b"".join(tail)))
                anchors=sorted(anchors,key=lambda x:-len(x[1]))[:12]
                options=[(i,a,hits(a)) for i,a in anchors]
                options=[x for x in options if x[2] is not None]
                if not options:
                    # LOAD/EXECUTE normalize the segment field. Search all
                    # 32 possible original values, not a guessed segment.
                    for i,k in enumerate(roles):
                        if k!="L":continue
                        j=i-roles[:i].count("M")-roles[:i].count("T")
                        prefix=native[i*8:i*8+2]
                        groups=[hits(prefix+struct.pack(">H",seg)) for seg in range(32)]
                        if any(g is None for g in groups):continue
                        locations=tuple(sorted(set(pos for g in groups for pos in g)))
                        if len(locations)<=10000:options.append((j,prefix,locations))
                need(options,"no bounded scalar script anchor")
                at,_,locations=min(options,key=lambda x:len(x[2]))
                n=raw_extent(roles);matches={}
                for block,pos in locations:
                    off=pos-at*4;image=images[block]
                    if off<0 or off+n>len(image):continue
                    raw=image[off:off+n]
                    try:canonical_rom=convert(raw,roles)
                    except ValueError:continue
                    if canonical_rom!=native:continue
                    if len(canonical_matches)<2:canonical_matches.setdefault(v.sha(raw),(block,off))
                    if not check_pointer_witnesses(raw,fixups,witnesses,roles):continue
                    matches.setdefault(v.sha(raw),(block,off))
                    if len(matches)>1:break
            if len(matches)!=1:
                reason="no exact ROM script" if not matches else "ambiguous raw ROM script"
                if roles!=ANIM_ROLES and (canonical_matches or (d["ctype"]=="GeoLayout" and scene_suffix(name) is not None)):
                    pending.append((row,native,reason,matches or canonical_matches));continue
                transformed=reviewed_shadow_match(row,native,images,witnesses)
                if transformed is not None:
                    rows.append(transformed);continue
                raise ValueError(reason)
            rawsha,(block,off)=next(iter(matches.items()))
            rows.append(dict(row,block=block,offset=off,raw_sha256=rawsha))
        except ValueError as exc:unresolved.append([name,str(exc)])
    bases=scene_witnesses(rows) if rom is not None else {}
    for row,native,reason,matches in pending:
        match=named_scene_match(row,native,images,bases,witnesses)
        if match is not None:rows.append(match)
        elif matches:
            roles=row["roles"]
            rows.append(select_equivalent(row,matches,images,native,lambda raw:convert(raw,roles),raw_extent(roles)))
        else:
            transformed=reviewed_shadow_match(row,native,images,witnesses)
            if transformed is not None:rows.append(transformed)
            else:unresolved.append([row["name"],reason])
    unresolved.sort()
    rows.sort(key=lambda r:(r["path"],r["name"]))
    data=dict(format=1,donor=v.DONOR,reference_sha256=v.sha(e.data),rows=rows,unresolved=unresolved,inventory=census(rows,unresolved))
    validate(data)
    return data

def census(rows,unresolved):
    inv=dict(matched=len(rows),unresolved=len(unresolved),by_type=dict(Counter(r["ctype"] for r in rows)),reasons=dict(Counter(x[1] for x in unresolved)))
    count=sum(r.get("match_kind")=="canonical-equivalent" for r in rows)
    if count:inv["canonical_equivalent"]=count
    transforms=sum("transform" in r for r in rows)
    if transforms:inv["reviewed_transforms"]=transforms
    generated=sum(r.get("transform")=="generated-pc-control" for r in rows)
    if generated:inv["generated"]=generated
    count_deferred=sum(r["block"]==v.deferred.DEFERRED for r in rows)
    if count_deferred:inv["deferred"]=count_deferred
    return inv

def validate(data):
    need(isinstance(data,dict) and set(data)=={"format","donor","reference_sha256","rows","unresolved","inventory"} and data["format"]==1 and data["donor"]==v.DONOR and v.HEX.fullmatch(data["reference_sha256"]),"invalid script contract")
    rows=data["rows"];need(isinstance(rows,list) and 0<len(rows)<=30000,"invalid script census")
    seen=set();total=0
    for r in rows:
        late=r.get("block")==v.deferred.DEFERRED
        required={"path","name","ctype","local","source_sha256","alias","block","offset","roles","fixups","sha256"}|({"plans"} if late else {"raw_sha256"})
        if late and r["ctype"]=="struct Animation":required.add("array_refs")
        need(set(r)-{"match_kind","transform"}==required and r.get("match_kind","address-matched") in ("address-matched","canonical-equivalent") and not (r["ctype"]=="struct Animation" and r.get("match_kind")=="canonical-equivalent"),"invalid script row")
        path,name=r["path"],r["name"];v.safe_path(path)
        need(re.fullmatch(v.IDENT,name) and r["ctype"] in TYPES and (path,name) not in seen and r["alias"]==alias(path,name) and type(r["local"]) is bool,"invalid script identity")
        seen.add((path,name))
        need(all(isinstance(r[k],str) and v.HEX.fullmatch(r[k]) for k in (("source_sha256","sha256") if late else ("source_sha256","raw_sha256","sha256"))),"invalid script digest")
        roles=r["roles"];n=len(roles);fs=r["fixups"]
        need(isinstance(roles,str) and 0<n<=MAX_WORDS and (roles==ANIM_ROLES if r["ctype"]=="struct Animation" else set(roles)<=set("BHSWNPZLDFOCMTYJKQUVX")),"invalid script roles")
        need(isinstance(fs,list) and all(isinstance(x,list) and len(x)==2 and type(x[0]) is int and pointer_target(x[1]) is not None for x in fs) and [x[0] for x in fs]==[i for i,k in enumerate(roles) if k=="P"],"invalid script fixup inventory")
        if "X" in roles:
            need((path,name,r["ctype"])==("levels/vcutm/script.c","script_func_local_1","LevelScript") and roles.count("X")==4 and
                 all([i+5,"bhvCheckerboardElevatorGroup"] in fs for i,k in enumerate(roles) if k=="X"),"unreviewed VCUTM object model transformation")
        for _,expr in fs:
            target,index=pointer_target(expr)
            need(not index or (path,name,r["ctype"])==("levels/ending/script.c",target,"LevelScript") and index<n,
                 "interior pointer is not in the reviewed ending script")
        if "transform" in r:
            need(r.get("match_kind")!="canonical-equivalent" and (
                (r["transform"]=="omit-baked-tree-shadow" and shadow_command(r) is not None and set(roles)<=set("BHSWNPZY")) or
                (r["transform"]=="reviewed-geo-branches" and reviewed_branch_recipe(r) is not None) or
                (r["transform"]=="reviewed-script-insertion" and reviewed_insertion(r) is not None) or
                (r["transform"]=="reviewed-actor-substitution" and reviewed_substitution(r) is not None) or
                (r["transform"]=="reviewed-act-select" and reviewed_act_select(r) is not None) or
                (r["transform"]=="reviewed-debug-select" and reviewed_debug_select(r) is not None) or
                (r["transform"]=="reviewed-head-geo" and reviewed_head_geo(r) is not None) or
                (r["transform"]=="generated-pc-control" and generated_control(r) is not None)
            ),"invalid reviewed script transform")
        if r.get("transform")=="generated-pc-control":
            need(r["block"]==-1 and r["offset"]==0 and r["raw_sha256"]==v.sha(b"") and
                 r["sha256"]==v.sha(generated_control(r)),"invalid generated PC control contract")
        if late:
            from deferred_commands import validate as validate_plans
            validate_plans(r,deferred_script_kinds(r),deferred_script_extent,4,("omit-baked-tree-shadow",))
            if roles==ANIM_ROLES:
                refs=r["array_refs"]
                need(isinstance(refs,list) and len(refs)==2,"invalid deferred animation references")
                for ref,(_,name),ctype in zip(refs,fs,("s16","u16")):
                    need(isinstance(ref,dict) and set(ref)=={"name","count","sha256","ctype"} and ref["name"]==name and ref["ctype"]==ctype and type(ref["count"]) is int and 0<ref["count"]<=v.MAX_BLOCK//2 and isinstance(ref["sha256"],str) and v.HEX.fullmatch(ref["sha256"]),"invalid animation reference digest/extent")
        need(type(r["block"]) is int and v.deferred.DEFERRED<=r["block"]<=v.ROM_SIZE-16 and type(r["offset"]) is int and 0<=r["offset"]<=v.MAX_BLOCK-row_extent(r) and r["offset"]%4==0 and (r["block"]!=-1 or r["offset"]+row_extent(r)<=v.ROM_SIZE),"invalid script ROM extent")
        total+=8*n
    need(rows==sorted(rows,key=lambda r:(r["path"],r["name"])) and total<=v.MAX_TOTAL,"unordered or oversized script contract")
    unresolved=data["unresolved"];need(isinstance(unresolved,list) and all(isinstance(x,list) and len(x)==2 and re.fullmatch(v.IDENT,x[0]) and isinstance(x[1],str) for x in unresolved) and data["inventory"]==census(rows,unresolved),"invalid script coverage")
    return rows

def materialize(data,rom):
    rows=validate(data);ends={}
    for r in rows:
        if r["block"]>=0:ends[r["block"]]=max(ends.get(r["block"],0),r["offset"]+row_extent(r))
    images={b:v.mio0(rom,b,n) for b,n in ends.items()};images[-1]=rom
    from deferred_commands import resolve
    late=resolve(rows,rom,deferred_script_decode,4,deferred_animation_guard)
    for r in rows:
        if r["block"]==v.deferred.DEFERRED:native=late[r["alias"]]
        else:
            raw=images[r["block"]][r["offset"]:r["offset"]+row_extent(r)]
            need(v.sha(raw)==r["raw_sha256"],"script raw digest mismatch: "+r["name"])
            native=row_convert(r,raw)
        need(v.sha(native)==r["sha256"],"script native digest mismatch: "+r["name"])
        yield native

def bundle(data,rom):
    return MAGIC+b"".join(materialize(data,rom))

def reservation(r,d):
    tag,name,ctype=r["alias"],r["name"],r["ctype"];size=8*len(r["roles"])
    shapes=[(roles,exprs) for roles,exprs in source_shapes(d) if roles==r["roles"].replace("N","W").replace("Y","H") and [list(x) for x in exprs]==r["fixups"]]
    need(len(shapes)==1,"changed or ambiguous script pointer expressions")
    roles,exprs=shapes[0]
    roles=r["roles"]
    lines=[f'.pushsection {SECTION},"aw",%nobits',".balign 8",f'.{"local" if r["local"] else "global"} {name}',f".type {name},%object",f".global {tag}",f".hidden {tag}",f".type {tag},%object",name+":",tag+":",f".zero {size}",f".size {name},{size}",f".size {tag},{size}",".popsection"]
    slots=", ".join(f"{i}, (uintptr_t)({expr})" for i,expr in exprs) or "0"
    declaration=f"extern const {ctype} {name};" if ctype=="struct Animation" else f"extern const {ctype} {name}[{len(roles)}];"
    abi=40 if ctype=="struct Animation" else 8
    return (declaration+"\n"
            f"_Static_assert(sizeof({ctype})=={abi}, \"script ABI changed\");\n"
            f"__asm__({json.dumps(chr(10).join(lines)+chr(10))});\n"
            f'__attribute__((used,visibility("hidden"))) const uintptr_t {tag}_fixups[] = {{{slots}}};\n')

def rewrite(text,path,rows,level_defs=None):
    wanted={r["name"]:r for r in rows};seen=set()
    if path==LEVEL_DISPATCH_PATH and any(dispatch_name(name) for name in wanted):
        need(level_defs is not None,"missing pinned public level definitions")
        text=normalize_level_dispatch(text,level_defs)
    for d in sorted(list(declarations(text))+list(animation_declarations(text)),key=lambda d:d["start"],reverse=True):
        if d["name"] not in wanted:continue
        r=wanted[d["name"]]
        need(d["name"] not in seen and d["ctype"]==r["ctype"] and d["local"]==r["local"] and source_shapes(d),"changed script declaration")
        seen.add(d["name"]);text=text[:d["start"]]+reservation(r,d)+text[d["stop"]:]
    need(seen==set(wanted),"missing script declaration: "+path)
    # A static tentative definition (e.g. static const LevelScript L[4];)
    # normally gets its definition from the original initializer. Once that
    # initializer becomes an assembler reservation, GCC would otherwise emit
    # a second zero-filled object, colliding with the local assembler symbol.
    # Keep the C declaration non-defining; the assembler still binds it LOCAL.
    for r in rows:
        if not r["local"]:continue
        ctype=r["ctype"]
        name=r["name"]
        suffix=r"(?P<extent>\s*\[[^;\]\r\n]*\])" if ctype!="struct Animation" else r"(?P<extent>)"
        pattern=re.compile(r"(?m)^([ \t]*)static[ \t]+const[ \t]+"+re.escape(ctype)+r"[ \t]+"+re.escape(name)+suffix+r"[ \t]*;")
        text=pattern.sub(lambda match:match[1]+"extern const "+ctype+" "+name+match["extent"]+";",text)
    return text

def header(rows):
    return "".join('SCRIPT(%s, %d, %d, "%s")\n'%(r["alias"],len(r["roles"]),len(r["fixups"]),r["sha256"]) for r in rows)

def verify(elf,data,allow_host=False):
    rows=validate(data);e=Elf(elf);need(e.bits==64 and e.e=="<" and (allow_host or e.data[18:20]==b"\xb7\0"),"wrong script ELF")
    secs=[s for s in e.sections if s.name==SECTION];need(len(secs)==1,"missing script section")
    s=secs[0];end=s.addr+s.size
    need(s.type==SHT_NOBITS and s.flags&(SHF_ALLOC|SHF_WRITE|SHF_EXEC)==SHF_ALLOC|SHF_WRITE and s.addr%4096==s.size%4096==0,"script section not isolated NOBITS")
    phoff,=struct.unpack_from("<Q",e.data,32);size,n=struct.unpack_from("<HH",e.data,54)
    segs=[struct.unpack_from("<II6Q",e.data,phoff+i*size) for i in range(n)]
    need(not any(s.addr<p[3]+p[5] and p[3]<end for p in segs if p[0]==1 and p[5]) and any(p[0]==1 and p[1]==6 and p[3]<=s.addr<end<=p[3]+p[6] for p in segs) and not any(p[0]==0x6474e552 and s.addr<p[3]+p[6] and p[3]<end for p in segs),"script section not isolated RW memory")
    syms=symbols(e);spans=[]
    for r in rows:
        tags=syms.get(r["alias"],[]);need(len(tags)==1,"missing script alias")
        addr,n,bind,sec,kind=tags[0]
        need(kind==1 and sec.idx==s.idx and n==8*len(r["roles"]) and bind in (0,1) and addr%8==0 and s.addr<=addr<addr+n<=end,"invalid script reservation: "+r["name"])
        need(any(a==addr and size==n and b==(0 if r["local"] else 1) and c.idx==s.idx and k==1 for a,size,b,c,k in syms.get(r["name"],[])),"missing original script binding")
        spans.append((addr,addr+n))
        fs=syms.get(r["alias"]+"_fixups",[]);need(len(fs)==1,"missing script fixup table")
        raw=contents(e,fs[0][:4]);need(len(raw)==max(8,16*len(r["fixups"])),"wrong script fixup extent")
        for (slot,ptr),(i,target) in zip(struct.iter_unpack("<QQ",raw) if r["fixups"] else (),r["fixups"]):
            need(slot==i and len(pointer_symbols(target,ptr,syms))==1,"script fixup target mismatch: "+target)
    spans.sort();need(not any(a[1]>b[0] for a,b in zip(spans,spans[1:])),"overlapping script reservations")
    for sec in e.sections:
        if sec.type not in (4,9):continue
        width=24 if sec.type==4 else 16
        for off in range(sec.off,sec.off+sec.size,sec.entsize or width):
            addr,=struct.unpack_from("<Q",e.data,off);need(not s.addr<=addr<end,"relocation into script NOBITS")
    print("Verified",len(rows),"script reservations and",sum(len(r["fixups"]) for r in rows),"native pointer fixups")

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="mode",required=True)
    e=sub.add_parser("export");e.add_argument("--donor",type=Path,required=True);e.add_argument("--elf",type=Path,required=True);e.add_argument("--rom",type=Path,required=True);e.add_argument("--out",type=Path,required=True);e.add_argument("--arrays",type=Path);e.add_argument("--gfx",type=Path)
    d=sub.add_parser("export-deferred");d.add_argument("--donor",type=Path,required=True);d.add_argument("--elf",type=Path,required=True);d.add_argument("--out",type=Path,required=True);d.add_argument("--arrays",type=Path,required=True)
    c=sub.add_parser("verify");c.add_argument("--elf",type=Path,required=True);c.add_argument("--contract",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.mode in ("export","export-deferred"):
            rom=v.checked_rom(a.rom) if a.mode=="export" else None
            data=export(a.donor,a.elf,rom,v.load(a.arrays) if a.arrays else None,v.load(a.gfx) if a.mode=="export" and a.gfx else None)
            if rom is not None:
                for _ in materialize(data,rom):pass
            else:print("DEFERRED: script hashes, animation target hashes and linker fixups; ROM matching at first boot")
            with a.out.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"));f.write("\n")
            print("SCRIPT_CENSUS",json.dumps(data["inventory"],sort_keys=True))
        else:verify(a.elf,v.load(a.contract))
    except (ValueError,OSError,KeyError,TypeError,struct.error) as exc:p.exit(1,"Script contract rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
