#!/usr/bin/env python3
"""Compile actual P0 profiler and verify its hooks against the pinned donor."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
donor=Path(sys.argv[1]).resolve()
cc=os.environ.get("TEST_CC","cc")
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    files=("src/pc/pc_main.c","src/pc/gfx/gfx_sdl2.c",
           "src/pc/controller/controller_entry_point.c","src/pc/audio/audio_sdl2.c")
    for name in files:
        dst=p/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(donor/name,dst)
    cmd=["git","apply",*("--include="+n for n in files),str(ROOT/"alo-hook.patch")]
    subprocess.run(cmd[:2]+["--check"]+cmd[2:],cwd=p,check=True)
    subprocess.run(cmd,cwd=p,check=True)
    main=(p/files[0]).read_text()
    assert main.index("banana_profile_logic_begin();")<main.index("    game_loop_one_iteration();")
    interp_hook=main.index("banana_profile_interpolated();")
    assert interp_hook<main.index("    patch_interpolations();",interp_hook)<main.index("banana_profile_logic_end();")
    assert "if(banana_defer_display){banana_deferred_task=spTask;return;}" in main
    canonical=main.index("if(native_rate){")
    assert canonical<main.index("patch_interpolations();",canonical)<main.index("exec_display_list(banana_deferred_task);",canonical)
    swap=(p/files[1]).read_text();i=swap.index("uint64_t profile_swap")
    assert i<swap.index("SDL_GL_SwapWindow(wnd);",i)<swap.index("banana_profile_swap_done(profile_swap);",i)
    ctrl=(p/files[2]).read_text()
    assert ctrl.index("banana_menu_filter_pad(pad);")<ctrl.index("banana_profile_input(pad->button")
    fixture=p/"test.c"
    fixture.write_text(r'''
#define BANANA_SECOND_SCREEN 1
#include "banana_profile.c"
#include <assert.h>
static struct Client client(const char *text,int expected){
    FILE *f=tmpfile();assert(f);fputs(text,f);rewind(f);
    struct Client c;assert(parse_client(f,&c)==expected);fclose(f);return c;
}
int main(void){
    unsetenv("BANANA_PROFILE");banana_profile_logic_begin();
    assert(!banana_profile_enabled&&!start_ns);initialized=0;
    struct Samples a={0};
    for(unsigned i=1;i<=100;i++)sample(&a,(uint64_t)i*1000000);
    assert(a.n==100&&a.kept==100&&a.slow25==75&&a.slow33==67);
    assert(percentile(&a,50)==50000000&&percentile(&a,95)==95000000);
    for(unsigned i=0;i<CAP;i++)sample(&a,1);
    assert(a.kept==CAP&&a.n>CAP);
    struct Client c=client("drm-driver: panfrost\n"
        "drm-client-id: 14\ndrm-engine-fragment: 100000000 ns\n"
        "drm-engine-vertex-tiler: 200000000 ns\ndrm-curfreq-fragment: 600000000 Hz\n",1);
    assert(c.id==14&&c.hz==600000000);
    client("drm-driver: panfrost\ndrm-client-id: 14\ndrm-curfreq-fragment: 600000000 Hz\n",0);
    client("drm-driver: panfrost\ndrm-client-id: 14\ndrm-engine-fragment: 1 us\ndrm-engine-vertex-tiler: 2 ns\n",0);
    client("drm-driver: v3d\ndrm-client-id: 14\n",-1);
    struct Gpu old={.valid=1},now={.valid=1};
    assert(gpu_add(&old,&c)&&gpu_add(&old,&c)&&old.n==1);
    c.ns[0]+=300000000;c.ns[1]+=600000000;
    assert(gpu_add(&now,&c));double out[2];
    assert(gpu_delta(&old,&now,NS,out)&&out[0]==30.0&&out[1]==60.0);
    now.c[0].ns[0]=1;assert(!gpu_delta(&old,&now,NS,out));
    now.c[0]=c;now.c[0].id=15;assert(!gpu_delta(&old,&now,NS,out));
    now.c[0]=c;now.c[0].ns[0]+=NS;assert(!gpu_delta(&old,&now,NS,out));
    banana_profile_enabled=1;start_ns=NS;w=(struct Window){0};
    input_at(NS+1,0,0,0,0,0);assert(!w.changes&&!pending);
    input_at(NS+2000000,1,10,0,0,0);input_at(NS+3000000,1,12,0,0,0);
    swap_at(NS+10000000,NS+16000000);
    assert(w.changes==2&&w.coalesced==1&&w.input.n==1&&w.input.v[0]==14000000&&w.base==1&&!pending);
    interp=1;swap_at(NS+29000000,NS+33000000);
    assert(w.frame.n==1&&w.frame.v[0]==17000000&&w.interp_frame.n==1&&w.interp==1);
    banana_profile_render(BANANA_GFX_DRAW,3);banana_profile_render(BANANA_GFX_VBO_BYTES,192);
    assert(w.gfx[BANANA_GFX_DRAW]==3&&w.gfx[BANANA_GFX_VBO_BYTES]==192);
    banana_profile_bottom_write(307200);banana_profile_audio(0);banana_profile_audio(1100);
    assert(w.bytes==307200&&w.writes==1&&w.audio_min==0&&w.audio_max==1100&&w.audio_empty==1);
    banana_profile_pause();assert(!start_ns&&!input_valid&&!last_swap&&!pending);
    setenv("BANANA_PROFILE","1",1);initialized=0;banana_profile_logic_begin();
    assert(banana_profile_enabled&&start_ns&&w.logic_n==1);
    banana_profile_logic_end();assert(w.logic.n==1);
    report(start_ns+NS);
    unsetenv("BANANA_PROFILE");initialized=0;overlay_detailed=0;
    banana_profile_init();assert(!banana_profile_enabled);
    banana_profile_set_overlay(1);assert(!banana_profile_enabled);
    banana_profile_set_overlay(2);assert(banana_profile_enabled&&!log_enabled);
    char lines[6][48];unsigned generation=banana_profile_overlay_lines(lines);
    assert(strstr(lines[2],"Active N/A"));
    overlay_report(1,53,1,21,1,(double[]){34,12},600000000,
        (struct Memory){81920,90000,262144},(struct Temperature){.got={1,0,0},.v={48000,0,0}});
    assert(banana_profile_overlay_lines(lines)!=generation);
    assert(strstr(lines[0],"53%")&&strstr(lines[1],"34%")&&strstr(lines[2],"600MHz"));
    assert(strstr(lines[3],"80MiB")&&strstr(lines[4],"48C"));
    banana_profile_pause();banana_profile_overlay_lines(lines);assert(strstr(lines[0],"N/A"));
    banana_profile_set_overlay(0);assert(!banana_profile_enabled);
    return 0;
}
''')
    out=p/"test"
    subprocess.run([cc,"-std=c11","-O2","-Wall","-Wextra","-Werror","-I"+str(ROOT/"src"),str(fixture),"-o",str(out)],check=True)
    runner=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if "aarch64" in cc else []
    r=subprocess.run(runner+[str(out)],capture_output=True,text=True,check=True)
    assert "BANANA-PROFILE v=1 window_s=1.000" in r.stderr
    assert "gpu_active_pct=NA" in r.stderr and "gpu_panfrost_engine_max_pct=NA" in r.stderr
    assert "process_cpu_one_core_pct=" in r.stderr and "rss_kib=" in r.stderr
print("PASS: P0 telemetry, exact GPU counters, duplicate clients, input timing, pause and actual donor hooks")
