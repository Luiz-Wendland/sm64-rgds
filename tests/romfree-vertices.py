#!/usr/bin/env python3
"""Real compiler/link/loader test with original synthetic vertices only."""
import copy
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from vertex_rom import *
raw=RAW.pack(-8,9,20,0,32,-64,b"\x11\x22\x33\x44")+RAW.pack(9,10,11,0,7,8,b"\x45\x67\x89\xab")
native=widen(raw)
assert narrow(native)==raw
try:narrow(native[:-1]+b"\xff")
except ValueError:pass
else:raise AssertionError("bad padding accepted")
# literal-only MIO0 fixture
rom=struct.pack(">4sIII",b"MIO0",len(raw),20,20)+b"\xff"*4+raw
assert mio0(rom,0)==raw
name="fixture_vertex"
path="levels/fixture/model.inc.c"
source='''typedef union { struct {float x[3]; unsigned short flag; short tc[2]; unsigned char cn[4];} v; long long alignment;} Vtx;
static const Vtx fixture_vertex[] = {
  {{{-8,9,20},0,{32,-64},{0x11,0x22,0x33,0x44}}},
  {{{9,10,11},0,{7,8},{0x45,0x67,0x89,0xab}}},
};
float vertex_read(void){return fixture_vertex[0].v.x[0];}
'''
row=dict(path=path,name=name,local=True,source_sha256=sha(source.encode()),alias=alias(path,name),
         block=0,offset=0,count=2,sha256=sha(native))
data=dict(format=1,donor=DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],
          inventory=dict(source_names=1,linked_names=1,matched=1,unresolved=0,not_linked=0))
assert bundle(data,rom)==MAGIC+native
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    # Real pinned assets.json includes a string-valued @comment entry.
    (p/"assets.json").write_text(json.dumps({"@comment":"metadata only","fixture":[1,{"us":[0,0]}]}))
    assert decoded_sources(rom,p)[0]==raw
    (p/"pc").mkdir()
    (p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-vertices.inc").write_text(emit_header([row]))
    (p/"source.c").write_text(rewrite(source,path,[row]))
    (p/"main.c").write_text(r'''
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <assert.h>
#include <stdio.h>
void banana_rom_vertices_init(void);
float vertex_read(void);
static int reject;
void sys_fatal(const char *s,...){
    (void)s;
    assert(reject);
    assert(vertex_read()==0.f);
    exit(0);
}
int main(int argc,char **argv){
    assert(argc==2);
    reject=!strcmp(argv[1],"reject");
    assert(vertex_read()==0.f);
    banana_rom_vertices_init();
    assert(!reject);
    assert(vertex_read()==-8.f);
    return 0;
}
''')
    cc="gcc"
    import os
    cc=os.environ.get("TEST_CC",cc)
    target=p/"player"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-no-pie","-rdynamic",
                    "-DBANANA_ROM_VERTICES=1","-I"+str(p),"-I"+str(ROOT/"src"),
                    str(p/"source.c"),str(p/"main.c"),str(ROOT/"src/banana_vertices.c"),
                    "-Wl,-T,"+str(ROOT/"tools/banana_vertices.ld"),"-o",str(target)],check=True)
    verify(target,data,allow_host=(cc=="gcc"))
    assert native not in target.read_bytes()
    command=[str(target)]
    if cc!="gcc":command=["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(target)]
    cache=p/"vertices.arm64"
    cache.write_bytes(bundle(data,rom))
    subprocess.run(command+["accept"],cwd=p,check=True)
    for altered in (MAGIC+native[:-1], MAGIC+native[:-1]+bytes([native[-1]^1]), MAGIC+native+b"x"):
        cache.write_bytes(altered)
        subprocess.run(command+["reject"],cwd=p,check=True)
    cache.unlink()
    subprocess.run(command+["reject"],cwd=p,check=True)
print("PASS: real linked source-only reservations and SHA-256 loader; corruption/missing cache leaves memory untouched")

# Regional/optional declarations may share the same source symbol. Match the
# literal native initializer to the reference and rewrite ONLY that variant.
variant_source="""#if VERSION_CN
static const Vtx same[] = {
 {{{1,2,3},0,{4,5},{0x10,0x20,0x30,0xff}}},
};
#else
static const Vtx same[] = {
 {{{-9,2,3},0,{4,5},{0x10,0x20,0x30,0xff}}},
};
#endif
"""
path="levels/intro/leveldata.c"
ds=list(declarations(variant_source))
assert len(ds)==2
value=NATIVE.pack(-9,2,3,0,4,5,bytes([16,32,48,255]))
assert numeric_initializer(ds[1])==value
assert numeric_initializer(ds[0])!=value
assert select_declaration([(path,"a"*64,d) for d in ds],value)[2]==ds[1]
r=dict(path=path,name="same",local=True,source_sha256=sha(variant_source.encode()),alias=alias(path,"same"),block=-1,offset=0,count=1,sha256=sha(value))
result=rewrite(variant_source,path,[r])
assert result.count(r["alias"]+":")==1
assert "{{{1,2,3}" in result and "{{{-9,2,3}" not in result
assert select_declaration([(path,"a"*64,d) for d in [ds[1],ds[1]]],value) is None
print("PASS: duplicate regional source variants selected by complete exact native initializer")

# Native donor UV/position corrections are reconstructed from original
# records; no original position/color payload is serialized in a recipe.
for kind,old,new,count,field,indices in [
    ("center-eyeball-y",None,None,8,1,range(8)),
    ("trademark-uv",544,512,4,4,(1,2)),
    ("font-uv",480,512,4,4,(2,3)),
    ("joined-texture-uv",None,None,8,5,range(4,8)),
]:
    values=[[i,15,2,0,3,4,b"\x01\x02\x03\x04"] for i in range(count)]
    for i in indices:
        values[i][field]= (0 if i%4<2 else 200) if kind=="center-eyeball-y" else ((992 if i<6 else 0) if kind=="joined-texture-uv" else old)
    raw=b"".join(RAW.pack(*r) for r in values)
    transformed=edit_vertices(raw,kind)
    assert transformed!=raw and edit_vertices(transformed,kind,reverse=True)==raw
    assert widen(transformed)!=widen(raw)
    bad=[r[:] for r in values];bad[next(iter(indices))][field]=777
    try:edit_vertices(b"".join(RAW.pack(*r) for r in bad),kind)
    except ValueError:pass
    else:raise AssertionError("unexpected original field accepted")
print("PASS: exact reviewed native vertex transformations and reverse parity")

# Generated shadow geometry has a separate provenance label and consumes
# no ROM bytes. The native digest and exact 4-vertex layout are mandatory.
quad=generated_shadow()
assert len(quad)==64
assert [r[:3] for r in RAW.iter_unpack(quad)]==[(-1,0,-1),(1,0,-1),(-1,0,1),(1,0,1)]
path="bin/segment2.c";name="vertex_shadow"
row=dict(path=path,name=name,local=True,source_sha256="a"*64,alias=alias(path,name),block=-1,offset=0,count=4,sha256=sha(widen(quad)),generated="shadow-quad-v1")
data=dict(format=1,donor=DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=dict(source_names=1,linked_names=1,matched=1,unresolved=0,not_linked=0,generated=1))
assert bundle(data,b"")==MAGIC+widen(quad)
assert bundle(data,b"unrelated bytes")==MAGIC+widen(quad)
print("PASS: exact procedurally generated donor shadow geometry")
