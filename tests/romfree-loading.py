#!/usr/bin/env python3
"""First-boot UI process boundary; no game/ROM/DRM dependency."""
import os
import signal
import time
from pathlib import Path
import subprocess
import tempfile
import sys
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
    p=Path(td);helper=p/"prepare-loading"
    flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
    subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",str(ROOT/"tools/firstboot_loading.c"),"-o",str(helper),*flags],check=True)
    def run(code,driver="dummy"):
        return subprocess.run([str(helper),sys.executable,"-u","-c",code],
            env={**os.environ,"SDL_VIDEODRIVER":driver},capture_output=True,text=True,timeout=15)
    x=run("print('cache valido')","invalid-sdl-fixture")
    assert x.returncode==0 and "cache valido" in x.stdout and "video unavailable" not in x.stderr
    x=run("print('BANANA-PROGRESS: 1');print('BANANA-PROGRESS: 8');print('BANANA-PROGRESS: 9')")
    assert x.returncode==0 and "BANANA-PROGRESS: 9" in x.stdout
    x=run("print('BANANA-PROGRESS: 2');raise SystemExit(17)")
    assert x.returncode==17
    x=run("print('BANANA-PROGRESS: 1');print('BANANA-PROGRESS: 9')","invalid-sdl-fixture")
    assert x.returncode==0 and "video unavailable" in x.stderr
    x=run("print('x'*2000);print('BANANA-PROGRESS: 1');raise SystemExit(3)")
    assert x.returncode==3 and "BANANA-PROGRESS: 1" in x.stdout
    x=run("print('BANANA-PROGRESS: 3');print('BANANA-DETAIL: objects 4500 8455');print('BANANA-DETAIL: search 100 200');print('BANANA-DETAIL: objects 9999 8455');print('BANANA-PROGRESS: 9');print('BANANA-DETAIL: verify 3 21');print('BANANA-DETAIL: verify 21 21')")
    assert x.returncode==0 and "BANANA-DETAIL: verify 21 21" in x.stdout
    x=run("print('BANANA-ERROR: rom');raise SystemExit(2)")
    assert x.returncode==2
    # Cancellation must work even if the child closes both output pipes
    # and keeps running (the previous blocking waitpid could hang).
    child=subprocess.Popen([str(helper),sys.executable,"-u","-c",
        "import os,time,signal;signal.signal(signal.SIGTERM,signal.SIG_IGN);print('ready',flush=True);os.close(1);os.close(2);time.sleep(30)"],
        env={**os.environ,"SDL_VIDEODRIVER":"dummy"},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        assert child.stdout.readline().strip()=="ready"
        time.sleep(.1)
        child.send_signal(signal.SIGTERM)
        child.communicate(timeout=6)
        assert child.returncode==128+signal.SIGTERM
    finally:
        if child.poll() is None:child.kill();child.communicate()
    # Launcher hands off only on success; preserves an explicit top choice.
    ports=p/"ports";game=ports/"sm64ex-alo-exp";(game/"tools").mkdir(parents=True)
    launcher=ports/"Super Mario 64 Two Screens.sh"
    launcher.write_bytes((ROOT/launcher.name).read_bytes())
    (game/"tools/install-profile.json").write_text("{}")
    (game/"tools/prepare_install.py").write_text("pass")
    elf=game/"game.elf"
    elf.write_text('#!/bin/bash\nprintf "%s %s\\n" "$SDL_KMSDRM_FIRST" "$BANANA_PANEL_ID" > handoff\n')
    elf.chmod(0o755)
    helper_script=game/"prepare-loading"
    helper_script.write_text("#!/bin/bash\nexit 17\n");helper_script.chmod(0o755)
    env={**os.environ,"BANANA_SECOND":"0","BANANA_TOP":"DSI-1","BANANA_PANEL_ID":"2","BANANA_LOADING":"1"}
    result=subprocess.run(["bash",str(launcher)],env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==17 and not (game/"handoff").exists()
    helper_script.write_text("#!/bin/bash\nexit 0\n")
    result=subprocess.run(["bash",str(launcher)],env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode==0 and (game/"handoff").read_text().strip()=="DSI-1 2"
    from PIL import Image
    import hashlib
    digests=set()
    out=Path(os.environ["SM64_LOADING_PREVIEW_DIR"]) if os.environ.get("SM64_LOADING_PREVIEW_DIR") else p
    out.mkdir(parents=True,exist_ok=True)
    upper={};lower={}
    names=("search","ready","error","working","textures43","textures74",
           "single43","single74","dark43","dark74","blocks24","blocks63","unknown")
    for i,name in enumerate(names):
        ppm=p/(name+".ppm")
        subprocess.run([str(helper),"--preview",str(ppm),str(i)],check=True)
        im=Image.open(ppm)
        assert im.size==(320,240 if i in (6,7) else 480)
        assert im.getpixel((0,0))==(25,9,12)
        assert len(im.getcolors(320*480))>20
        digests.add(hashlib.sha256(im.tobytes()).hexdigest())
        im.save(out/(name+".png"))
        upper[name]=im.crop((0,0,320,240))
        if im.height==480:lower[name]=im.crop((0,240,320,480))
    assert len(digests)==len(names)
    # A confirmed lit lower panel leaves the upper cover unchanged.
    assert upper["textures43"].tobytes()==upper["textures74"].tobytes()
    assert upper["blocks24"].tobytes()==upper["blocks63"].tobytes()
    # Exact phase-local bar extents, including dark/unknown fallback.
    def assert_bar(im,done,total,y=143):
        filled=264*done//total
        assert im.getpixel((28+filled-1,y))==(240,116,117),(done,total,y)
        assert im.getpixel((28+filled,y))==(81,36,46),(done,total,y)
    for name,done in (("textures43",880),("textures74",1511),("dark43",880),("dark74",1511)):
        assert_bar(lower[name],done,2015)
    for name,done in (("single43",880),("single74",1511),("dark43",880),("dark74",1511)):
        assert_bar(upper[name],done,2015)
    assert upper["dark43"].tobytes()==upper["single43"].tobytes()
    assert upper["dark74"].tobytes()==upper["single74"].tobytes()
    assert_bar(lower["blocks24"],24,79)
    assert_bar(lower["blocks63"],63,79)
    assert_bar(lower["search"],4632,8455)
    assert_bar(lower["search"],240000,1000000,201)
    assert upper["unknown"].getpixel((28,143)) in ((240,116,117),(81,36,46))
    # Test the actual UTF-8 glyph metrics and backlight probe with an
    # isolated device-tree/sysfs fixture; never touch real backlights.
    dt=p/"dt";sysfs=p/"backlights";marker=p/"panel-off"
    (dt/"dsi@fe060000/panel@0").mkdir(parents=True)
    (dt/"backlight-fixture").mkdir()
    (sysfs/"backlight-fixture").mkdir(parents=True)
    phandle=b"\x00\x00\x00\x2a"
    (dt/"dsi@fe060000/panel@0/backlight").write_bytes(phandle)
    (dt/"backlight-fixture/phandle").write_bytes(phandle)
    power=sysfs/"backlight-fixture/bl_power";brightness=sysfs/"backlight-fixture/actual_brightness"
    power.write_text("0\n");brightness.write_text("10\n")
    fixture=p/"view-fixture.c"
    fixture.write_text(r'''
#define main loading_main
#include "firstboot_loading.c"
#undef main
#include <assert.h>
int main(int argc,char **argv){
    assert(argc==5);
    assert(panel_visible_at(argv[1],argv[2],argv[3])==atoi(argv[4]));
    assert(width("Preparação",1)==width("Preparacao",1));
    assert(width("execução",2)==width("execucao",2));
    assert(width("textures and audio",2)<=260);
    assert(width("First Launch",2)<=260);
    assert(width("Preparation failed",2)<=280);
    for(unsigned i=0;i<sizeof phases/sizeof phases[0];i++){
        for(const char *t=phases[i].first;*t;t++)assert((unsigned char)*t<128);
        for(const char *t=phases[i].second;*t;t++)assert((unsigned char)*t<128);
    }
    const char *mark="çãí";
    struct Glyph g=glyph(&mark);
    assert(g.index=='c'-32&&g.mark==CEDILLA);
    assert(accent_alpha(g,rgds_menu_width[g.index],2,11,0)>0);
    g=glyph(&mark);assert(g.index=='a'-32&&g.mark==TILDE);
    g=glyph(&mark);assert(g.index=='i'-32&&g.mark==ACUTE&&!*mark);
    return 0;
}
''')
    fixture_bin=p/"view-fixture"
    subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
                    "-I"+str(ROOT/"tools"),str(fixture),"-o",str(fixture_bin),*flags],check=True)
    def probe(expected):
        subprocess.run([str(fixture_bin),str(dt),str(sysfs),str(marker),str(expected)],check=True)
    probe(1);power.write_text("4\n");probe(0)
    power.write_text("0\n");brightness.write_text("0\n");probe(0)
    brightness.write_text("10\n");marker.write_text("firmware marker\n");probe(0)
    marker.unlink();brightness.unlink();probe(-1)
print("PASS: simplified two-panel loading, exact primary/inner counters, English loading text, font metrics, conservative backlight fallback, cache-hit no SDL and child lifecycle")
