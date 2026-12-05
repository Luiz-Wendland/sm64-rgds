#!/usr/bin/env python3
"""Prove section-local removal and both storage mutabilities on host/AArch64."""
from pathlib import Path
import os,subprocess,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from direct_rom import *
raw=bytes(range(64));other=bytes(range(64,128))
rows=[dict(name=name,alias=alias(name),size=64,mutable=mutable,block=-1,offset=offset,transform="raw",sha256=sha(value),raw_sha256=sha(value)) for name,mutable,offset,value in [("fixture_ro",False,0,raw),("fixture_rw",True,64,other)]]
data=dict(format=1,donor=DONOR,reference_sha256="a"*64,rows=rows,unresolved=[],inventory=census(rows,[]))
assert bundle(data,raw+other)==MAGIC+raw+other
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"pc").mkdir();(p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-direct.inc").write_text("".join('DIRECT(%s, %d, %d, "%s")\n'%(r["alias"],r["size"],r["mutable"],r["sha256"]) for r in rows))
    (p/"data.c").write_text("const unsigned char fixture_ro[]={"+",".join(map(str,raw))+"};\nunsigned char fixture_rw[]={"+",".join(map(str,other))+"};\n")
    (p/"main.c").write_text(r'''
#include <assert.h>
#include <stdlib.h>
#include <string.h>
extern const unsigned char fixture_ro[];
extern unsigned char fixture_rw[];
void banana_rom_direct_init(void);
static int reject;
void sys_fatal(const char *s,...){(void)s;assert(reject&&!fixture_rw[0]&&!fixture_ro[1]);exit(0);}
int main(int argc,char **argv){
    assert(argc==2);reject=!strcmp(argv[1],"reject");
    assert(!fixture_rw[0]&&!fixture_ro[1]);
    banana_rom_direct_init();
    assert(!reject&&fixture_ro[63]==63&&fixture_rw[0]==64);
    fixture_rw[0]=7;assert(fixture_rw[0]==7);
    banana_rom_direct_init();assert(fixture_rw[0]==7&&fixture_ro[63]==63);
    return 0;
}
''')
    cc=os.environ.get("TEST_CC","gcc")
    objcopy="objcopy" if cc=="gcc" else "aarch64-linux-gnu-objcopy"
    for source,dst in [(p/"data.c",p/"data.o"),(p/"main.c",p/"main.o"),(ROOT/"src/banana_direct.c",p/"loader.o")]:
        subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-fno-pie","-fdata-sections","-DBANANA_ROM_DIRECT=1","-I"+str(p),"-I"+str(ROOT/"src"),"-c",str(source),"-o",str(dst)],check=True)
    elf=p/"game"
    link([cc,"-no-pie","-rdynamic",str(p/"data.o"),str(p/"main.o"),str(p/"loader.o"),"-o",str(elf)],objcopy,data,allow_host=cc=="gcc")
    assert raw not in elf.read_bytes() and other not in elf.read_bytes()
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    (p/"direct.arm64").write_bytes(MAGIC+raw+other);subprocess.run(cmd+["accept"],cwd=p,check=True)
    (p/"direct.arm64").write_bytes(MAGIC+raw+other[:-1]+b"x");subprocess.run(cmd+["reject"],cwd=p,check=True)
print("PASS: direct object-section removal, authenticated restore, mutable data remains writable")


# Compile an independently authored native text fixture, then resolve
# exact raw bytes from synthetic local input without a build-time ROM.
with tempfile.TemporaryDirectory() as td:
    p=Path(td);cc=os.environ.get("TEST_CC","gcc");elf=p/"reference"
    text=b"\x11\x25\x33\x44\x55\x66\x77\xff"
    name="dialog_text_DIALOG_000"
    source=p/"text.c";source.write_text("const unsigned char "+name+"[]={"+",".join(map(str,text))+"};\nint main(void){return 0;}\n")
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(source),"-o",str(elf)],check=True)
    data=export_deferred(p,elf,allow_host=True)
    assert data["inventory"]["deferred"]==1 and not data["unresolved"]
    assert data["rows"][0]["block"]==late.DEFERRED
    assert bundle(data,b"padding"+text+b"more")==MAGIC+text
    try:bundle(data,b"padding"+text[:-1]+b"x")
    except ValueError:pass
    else:raise AssertionError("wrong text accepted")
    native=b"\x11\x36\x44\x55\x66\xff";original=native[:1]+b"\x37"+native[2:]
    row=dict(name=DIALOG_FIX,alias=alias(DIALOG_FIX),size=len(native),mutable=False,
             block=late.DEFERRED,offset=0,sha256=sha(native),edit=[1,0x37,0x36],
             lookup=[late.recipe(native,"raw"),late.recipe(original,"dialog161-letter")])
    data=dict(format=1,donor=DONOR,reference_sha256="a"*64,rows=[row],unresolved=[],inventory=census([row],[]))
    assert bundle(data,b"junk"+original)==MAGIC+native
print("PASS: deferred encoded text export and reviewed one-letter correction, no ROM at compile time")

# Scalar Goddard data and math/audio lookup tables are sourced from
# verified declarations and byte-swapped at first boot, not widened.
with tempfile.TemporaryDirectory() as td:
    p=Path(td);cc=os.environ.get("TEST_CC","gcc")
    god=p/"src/goddard/dynlists/fixture.c";god.parent.mkdir(parents=True)
    god.write_text('#include <stdint.h>\ntypedef int16_t s16;\nstatic s16 animdata_mario_fixture_1[][3] = {{0x1234, -17, 42}};\nfloat gSineTable[]={1.25f,-0.75f};\nint main(void){return animdata_mario_fixture_1[0][0]==0;}\n')
    elf=p/"reference";subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(god),"-o",str(elf)],check=True)
    data=export_deferred(p,elf,allow_host=True)
    rows={r["name"]:r for r in data["rows"]}
    assert set(rows)=={"animdata_mario_fixture_1","gSineTable"}
    assert all(r["mutable"] for r in rows.values())
    import struct
    raw={"animdata_mario_fixture_1":struct.pack(">3h",0x1234,-17,42),"gSineTable":struct.pack(">2f",1.25,-0.75)}
    result=bundle(data,b"synthetic"+b"padding".join(raw.values()))
    assert result==MAGIC+b"".join(transform(raw[r["name"]],r["lookup"][0]["kind"]) for r in data["rows"])
    invalid=json.loads(json.dumps(data));invalid["rows"][0]["lookup"][0]["kind"]="raw"
    try:validate(invalid)
    except ValueError:pass
    else:raise AssertionError("incorrect numeric endian transform accepted")
print("PASS: deferred Goddard scalar and numeric lookup tables preserve native bytes and mutability")


# Native DynList commands use 40-byte LP64 records; original records
# use 24 bytes. Link a real pointer, a string target and signed/unsigned
# scalar unions, and prove both the canonical data and restored fixups.
import goddard_rom as gd
with tempfile.TemporaryDirectory() as td:
    p=Path(td);cc=os.environ.get("TEST_CC","gcc");objcopy="objcopy" if cc=="gcc" else "aarch64-linux-gnu-objcopy"
    path=p/gd.PREFIX/"dynlist_mario_master.c";path.parent.mkdir(parents=True)
    path.write_text(r'''
#include <stdint.h>
struct DynList { int32_t cmd; union {void *ptr;int32_t word;} w1,w2; struct {float x,y,z;} vec; };
int target=42;
#define BeginList() {53716,{0},{0},{0,0,0}}
#define EndList() {58,{0},{0},{0,0,0}}
#define LinkWithPtr(x) {29,{(void*)(x)},{0},{0,0,0}}
#define StartGroup(x) {16,{(void*)(x)},{0},{0,0,0}}
#define SetSkinWeight(i,v) {32,{0},{(void*)(intptr_t)(i)},{(v),0,0}}
struct DynList dynlist_mario_master[]={
    BeginList(),LinkWithPtr(&target),StartGroup("fixture_name"),SetSkinWeight(-1,50.0f),EndList(),
};
''')
    main=p/"main.c";main.write_text("int main(void){return 0;}\n");ref=p/"ref"
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(path),str(main),"-o",str(ref)],check=True)
    data=export_deferred(p,ref,allow_host=True)
    assert data["inventory"]["goddard_commands"]==1
    row=data["rows"][0];assert row["fixups"]==[[1,"&target"],[2,'"fixture_name"']]
    raw=b"".join(gd.RAW.pack(*fields) for fields in [
        (53716,0,0,0,0,0),(29,0x80123400,0,0,0,0),(16,0x80123401,0,0,0,0),
        (32,0,0xffffffff,0x42480000,0,0),(58,0,0,0,0,0)])
    native=gd.decode(row,raw,gd.KIND)
    assert sha(native)==row["sha256"] and bundle(data,b"padding!"+raw)==MAGIC+native
    bad=bytearray(raw);bad[-1]=1
    try:bundle(data,b"padding!"+bytes(bad))
    except ValueError:pass
    else:raise AssertionError("changed Goddard scalar accepted")
    gd.stage(p,[row])
    (p/"pc").mkdir();(p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"banana-direct.inc").write_text('DIRECT(%s, %d, 1, "%s")\n'%(row["alias"],row["size"],row["sha256"]))
    main.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
extern int target;
extern unsigned char dynlist_mario_master[];
void banana_rom_direct_init(void);
void banana_rom_goddard_fixups(void);
void sys_fatal(const char *msg,...){(void)msg;exit(9);}
int main(void){
    uintptr_t v=1;
    memcpy(&v,dynlist_mario_master+48,8);assert(v==0);
    banana_rom_direct_init();banana_rom_goddard_fixups();
    memcpy(&v,dynlist_mario_master+48,8);assert(v==(uintptr_t)&target);
    memcpy(&v,dynlist_mario_master+88,8);assert(!strcmp((const char*)v,"fixture_name"));
    return 0;
}
''')
    objects=[]
    for i,source in enumerate((path,main,p/"src/extras/banana_goddard_fixups.c",ROOT/"src/banana_direct.c")):
        obj=p/(str(i)+".o");objects.append(str(obj))
        subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-fdata-sections","-DBANANA_ROM_DIRECT=1",
                        "-I"+str(p),"-I"+str(ROOT/"src"),"-c",str(source),"-o",str(obj)],check=True)
    elf=p/"game";link([cc,"-no-pie",*objects,"-o",str(elf)],objcopy,data,allow_host=cc=="gcc")
    (p/"direct.arm64").write_bytes(MAGIC+native)
    cmd=[str(elf)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(elf)]
    subprocess.run(cmd,cwd=p,check=True)
print("PASS: Goddard 24-to-40-byte command conversion, NOBITS reservation and verified native pointer restoration")


# Independently generated values: exercise each residual table's exact
# native extent, storage classification and endian transform. No retail ROM.
with tempfile.TemporaryDirectory() as td:
    p=Path(td);cc=os.environ.get("TEST_CC","gcc");elf=p/"reference"
    import struct
    source=["#include <stdint.h>"];raw={}
    for index,(name,(width,size)) in enumerate(sorted(REVIEWED_RESIDUAL_TABLES.items())):
        ctype={1:"uint8_t",2:"uint16_t",4:"uint32_t"}[width]
        values=[(index*31+i*197+19)% (1<<(8*width)) for i in range(size//width)]
        if name=="gEndWavingPos":
            values[::4]=[0]*9
        raw[name]=struct.pack(">"+{1:"B",2:"H",4:"I"}[width]*(size//width),*values)
        source.append(("const " if index%2==0 else "")+ctype+" "+name+"[]={"+",".join(map(str,values))+"};")
    source.append("int main(void){return 0;}")
    file=p/"residual.c";file.write_text("\n".join(source)+"\n")
    subprocess.run([cc,"-std=gnu11","-O0","-fno-pie","-no-pie",str(file),"-o",str(elf)],check=True)
    data=export_deferred(p,elf,allow_host=True);rows=data["rows"]
    assert {r["name"] for r in rows}==set(REVIEWED_RESIDUAL_TABLES)
    assert all(r["size"]==REVIEWED_RESIDUAL_TABLES[r["name"]][1] for r in rows)
    assert {r["mutable"] for r in rows}=={False,True}
    rom=b"".join(raw[r["name"]]+b"fixture-gap" for r in rows)
    assert bundle(data,rom)==MAGIC+b"".join(transform(raw[r["name"]],numeric_mode(REVIEWED_RESIDUAL_TABLES[r["name"]][0])) for r in rows)
    invalid=json.loads(json.dumps(data));invalid["rows"][0]["size"]-=1
    try:validate(invalid)
    except ValueError:pass
    else:raise AssertionError("reviewed residual extent change accepted")
    corrupt=bytes([rom[0]^1])+rom[1:]
    try:bundle(data,corrupt)
    except ValueError:pass
    else:raise AssertionError("corrupted residual table accepted")
print("PASS: reviewed residual scalar table recipes, exact extents and endian restoration")

# A future nonzero index/speed must not silently use the all-zero header
# shortcut. Synthetic bytes only; preserve the exact mixed-field ABI.
try:check_scalar_layout("gEndWavingPos",bytes([1,0])+bytes(70))
except ValueError:pass
else:raise AssertionError("changed ending spline byte fields accepted")
