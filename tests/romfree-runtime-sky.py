#!/usr/bin/env python3
"""No-ROM source generation; synthetic first-boot dedup on host/ARM64."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import special_texture_rom as sky

def rejected(f):
    try:f()
    except ValueError:return
    raise AssertionError("invalid topology accepted")

contract=sky.runtime_contract()
assert sky.validate(contract)==contract["skyboxes"]
rejected(lambda:sky.runtime_map(contract))
bad=json.loads(json.dumps(contract));bad["skyboxes"]["bbh"]=[0]*64
rejected(lambda:sky.validate(bad))
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    # Source stage precedes the creation of any synthetic runtime map.
    sky.stage(contract,p/"build")
    assert not list(p.rglob("*.png"))
    for n in sky.NAMES:
        text=(p/"build/bin"/(n+"_skybox.c")).read_text()
        assert text.count(".rgba16") == 64 and f"{n}_skybox_ptrlist[80];" in text
    (p/"types.h").write_text("#define ALIGNED8 __attribute__((aligned(8)))\ntypedef unsigned char Texture;\n")
    (p/"pc").mkdir();(p/"pc/platform.h").write_text("void sys_fatal(const char *, ...);\n")
    (p/"loader.c").write_text(sky.runtime_loader_source())
    (p/"main.c").write_text(r'''
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include "types.h"
extern const Texture *bbh_skybox_ptrlist[80];
extern const Texture *const banana_bbh_skybox_slots[64];
void banana_skybox_runtime_init(void);
static int reject;
void sys_fatal(const char *s, ...) {
    (void)s; assert(reject);
    for (int i=0;i<80;i++) assert(!bbh_skybox_ptrlist[i]);
    exit(0);
}
int main(int argc, char **argv) {
    assert(argc==2);reject=!strcmp(argv[1],"reject");
    banana_skybox_runtime_init();
    assert(!reject);
    for (int row=0;row<8;row++)
        for (int col=0;col<10;col++)
            assert(bbh_skybox_ptrlist[row*10+col] == banana_bbh_skybox_slots[(row*8+col%8)%2]);
    assert(bbh_skybox_ptrlist[0]==bbh_skybox_ptrlist[2]);
    return 0;
}
''')
    cc=os.environ.get("TEST_CC","gcc");exe=p/"fixture"
    subprocess.run([cc,"-std=gnu11","-O2","-Wall","-Wextra","-Werror","-I"+str(p),
                    str(p/"loader.c"),str(p/"main.c"),*[str(x) for x in sorted((p/"build/bin").glob("*.c"))],"-o",str(exe)],check=True)
    cmd=[str(exe)] if cc=="gcc" else ["qemu-aarch64","-L","/usr/aarch64-linux-gnu",str(exe)]
    resolved=dict(format=1,donor=sky.DONOR,skyboxes={n:[i%2 for i in range(64)] for n in sky.NAMES})
    mapping=sky.runtime_map(resolved)
    assert len(mapping)==8+640
    f=p/sky.RUNTIME_MAP
    f.write_bytes(mapping);subprocess.run(cmd+["accept"],cwd=p,check=True)
    for altered in (mapping[:-1],mapping+b"x",mapping[:8]+b"\x03"+mapping[9:]):
        f.write_bytes(altered);subprocess.run(cmd+["reject"],cwd=p,check=True)
    f.unlink();subprocess.run(cmd+["reject"],cwd=p,check=True)
print("PASS: ROM-independent skybox compilation, exact dedup pointer restoration and invalid maps fail before writes")
