#!/usr/bin/env python3
"""Cross-linked pointer-free array fixture: restore, verify, reject tampering."""
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from array_rom import *

source="""typedef short Collision; typedef unsigned short u16;
static const Collision fixture_col[] = {1,-2,30,40};
const u16 fixture_anim[] = {1, 3, 65530, 9};
int col_read(int i){return fixture_col[i];}
unsigned anim_read(int i){return fixture_anim[i];}
"""
path="actors/fixture/anims/data.inc.c"
raw=struct.pack(">4h4H",1,-2,30,40,1,3,65530,9)
native=swap(raw,2)
rows=[]
for name,ctype,local,offset in [("fixture_anim","u16",False,8),("fixture_col","Collision",True,0)]:
    rows.append(dict(path=path,name=name,ctype=ctype,local=local,source_sha256=vtx.sha(source.encode()),alias=identity(path,name),block=-1,offset=offset,count=4,sha256=vtx.sha(native[offset:offset+8])))
data=dict(format=1,donor=vtx.DONOR,reference_sha256="a"*64,rows=rows,unresolved=[],inventory=dict(source_names=2,linked_names=2,matched=2,unresolved=0,not_linked=0,by_category={"actor_animation":1,"collision":1}),pointer_inventory={})
assert bundle(data,raw)==MAGIC+native[8:]+native[:8]
assert len(list(declarations(source)))==2
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-arrays.inc").write_text(header(rows))
    (p/"source.c").write_text(rewrite(source,path,rows))
    (p/"main.c").write_text(r'''
#include <stdlib.h>
#include <string.h>
#include <assert.h>
void banana_rom_arrays_init(void);
int col_read(int);
unsigned anim_read(int);
static int reject;
void sys_fatal(const char *s,...){
    (void)s;
    assert(reject && col_read(1)==0 && anim_read(2)==0);
    exit(0);
}
int main(int argc,char **argv){
    assert(argc==2);
    reject=!strcmp(argv[1],"reject");
    assert(col_read(1)==0 && anim_read(2)==0);
    banana_rom_arrays_init();
    assert(!reject && col_read(1)==-2 && anim_read(2)==65530);
    return 0;
}
''')
    cc=os.environ.get("TEST_CC","gcc")
    target=p/"fixture"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_ARRAYS=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_arrays.c"),"-Wl,-T,"+str(ROOT/"tools/banana_arrays.ld"),"-o",str(target)],check=True)
    verify(target,data,allow_host=cc=="gcc")
    cmd=[str(target)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(target)]
    cache=p/"arrays.arm64"
    cache.write_bytes(bundle(data,raw))
    subprocess.run(cmd+["accept"],cwd=p,check=True)
    for bad in [MAGIC+native[:-1],bundle(data,raw)[:-1]+b"x",bundle(data,raw)+b"x"]:
        cache.write_bytes(bad);subprocess.run(cmd+["reject"],cwd=p,check=True)
    cache.unlink();subprocess.run(cmd+["reject"],cwd=p,check=True)
print("PASS: pointer-free typed reservations, native ABI and authenticated restoration")

# Lights1 has identical byte fields and explicit union padding in both ABIs.
light_source=r'''
#include <stdint.h>
typedef struct { uint8_t bytes[24]; } __attribute__((aligned(8))) Lights1;
#define gdSPDefLights1(a,b,c,d,e,f,g,h,i) {{a,b,c,0,a,b,c,0,d,e,f,0,d,e,f,0,g,h,i,0,0,0,0,0}}
static const Lights1 lamp=gdSPDefLights1(1,2,3,4,5,6,7,8,9);
unsigned light_read(int i){return lamp.bytes[i];}
'''
path="actors/fixture/model.inc.c"
raw=bytes([1,2,3,0,1,2,3,0,4,5,6,0,4,5,6,0,7,8,9,0,0,0,0,0])
d=list(declarations(light_source))
assert len(d)==1 and d[0]["ctype"]=="Lights1" and d[0]["bound"]==24
row=dict(path=path,name="lamp",ctype="Lights1",local=True,source_sha256=vtx.sha(light_source.encode()),alias=identity(path,"lamp"),block=-1,offset=0,count=24,sha256=vtx.sha(raw))
data=dict(format=1,donor=vtx.DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=dict(source_names=1,linked_names=1,matched=1,unresolved=0,not_linked=0,by_category={"lighting":1}),pointer_inventory={})
assert bundle(data,raw)==MAGIC+raw
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-arrays.inc").write_text(header([row]))
    (p/"source.c").write_text(rewrite(light_source,path,[row]))
    (p/"main.c").write_text(r'''
#include <stdlib.h>
#include <assert.h>
unsigned light_read(int);
void banana_rom_arrays_init(void);
void sys_fatal(const char *s,...){(void)s;abort();}
int main(void){assert(!light_read(0));banana_rom_arrays_init();assert(light_read(0)==1 && light_read(8)==4 && light_read(16)==7 && !light_read(23));return 0;}
''')
    cc=os.environ.get("TEST_CC","gcc");elf=p/"game"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic","-DBANANA_ROM_ARRAYS=1","-I"+str(p),"-I"+str(ROOT/"src"),str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_arrays.c"),"-Wl,-T,"+str(ROOT/"tools/banana_arrays.ld"),"-o",str(elf)],check=True)
    verify(elf,data,allow_host=cc=="gcc")
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    (p/"arrays.arm64").write_bytes(bundle(data,raw));subprocess.run(cmd,cwd=p,check=True)
print("PASS: native light record externalization and exact byte layout")

# Lighting declarations are discovered in a separate pass from arrays.
# The two groups must be rewritten by source offset, not discovery order.
interleaved="""
static const Lights1 lamp=gdSPDefLights1(1,2,3,4,5,6,7,8,9);
static const s16 data[]={1,2,3};
static const Lights1 lamp2=gdSPDefLights1(2,3,4,5,6,7,8,9,10);
const Gfx untouched[]={gsSPEndDisplayList(),};
"""
rows=[dict(row,name="lamp",alias=identity(path,"lamp")),
      dict(row,name="data",ctype="s16",count=3,alias=identity(path,"data")),
      dict(row,name="lamp2",alias=identity(path,"lamp2"))]
result=rewrite(interleaved,path,rows)
assert all(r["alias"]+":" in result for r in rows)
assert "const Gfx untouched[]={gsSPEndDisplayList(),};" in result
assert "gdSPDefLights1(" not in result and "data[]={1,2,3}" not in result
assert "extern const s16 data[3];" in result
print("PASS: interleaved light/array rewrite preserves following display lists")

# Exercise each reviewed donor position/yaw transformation independently.
for name,edits in MACRO_EDITS.items():
    count=5*(max(r for r,_,_,_ in edits)+1)+1
    words=[0]*count
    for rec,field,old,new in edits:words[rec*5+field]=old&65535
    if name=="bits_seg7_macro_objs":words[28*5]=0x155
    raw=struct.pack(">%dH"%count,*words)
    edited=edit_macro_array(raw,name)
    assert edited!=raw and edit_macro_array(edited,name,reverse=True)==raw
    fields=struct.unpack(">%dH"%count,edited)
    for rec,field,old,new in edits:assert fields[rec*5+field]==new&65535
    if name=="bits_seg7_macro_objs":assert fields[28*5]==0x2155
    rec,field,_,_=edits[0];words[rec*5+field]^=1
    try:edit_macro_array(struct.pack(">%dH"%count,*words),name)
    except ValueError:pass
    else:raise AssertionError("incorrect original macro field accepted")
print("PASS: reviewed macro-object position and yaw changes round-trip without altering other fields")

raw=bytearray(range(64));raw[18:20]=b"\x09\x09"
edited=edit_room_array(bytes(raw))
assert edited[:18]==raw[:18] and edited[20:]==raw[20:] and edited[18:20]==b"\x11\x11"
assert edit_room_array(edited,True)==raw
try:edit_room_array(edited)
except ValueError:pass
else:raise AssertionError("room fix accepted unexpected original bytes")
print("PASS: exact two-byte donor castle room correction")
