#!/usr/bin/env python3
"""Compile the exact patched donor frame owner; verify native and high FPS."""
from pathlib import Path
import subprocess,os,sys,tempfile,shutil
ROOT=Path(__file__).resolve().parents[1];DONOR=Path(sys.argv[1]).resolve()
CC=os.environ.get("TEST_CC","cc")
def func(s,name):
    start=s.index(name);opening=s.index("{",start);depth=1
    for i in range(opening+1,len(s)):
        if s[i]=="{":depth+=1
        elif s[i]=="}":
            depth-=1
            if not depth:return s[start:i+1]
    raise AssertionError(name)
with tempfile.TemporaryDirectory() as td:
    p=Path(td);paths=("src/pc/pc_main.c","src/pc/gfx/gfx_sdl2.c")
    for name in paths:
        dest=p/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(DONOR/name,dest)
    cmd=["git","apply",*("--include="+x for x in paths),str(ROOT/"alo-hook.patch")]
    subprocess.run(cmd[:2]+["--check"]+cmd[2:],cwd=p,check=True);subprocess.run(cmd,cwd=p,check=True)
    main=(p/paths[0]).read_text();video=(p/paths[1]).read_text()
    source=p/"rate.c"
    source.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#define BANANA_SECOND_SCREEN 1
#define HIGH_FPS_PC 1
#define RUMBLE_FEEDBACK 1
#define FRAMERATE 30
typedef int Gfx;
struct SPTask {struct {struct {uintptr_t data_ptr;} t;} task;};
static Gfx pose;static struct SPTask task;static struct SPTask *gGfxSPTask=&task;
static bool inited=true;
static unsigned configBananaFps=60;
static int frames,ends,logic,audio,rumble,patches,starts,bottom,interp,delays,skip_list,records[8],pacing;
static double frame_rate,perf_freq=60000;
static void gfx_run(Gfx *dl){assert(frames<8);records[frames++]=*dl;}
static void exec_display_list_unused(void) __attribute__((unused));
static void exec_display_list_unused(void){}
void exec_display_list(struct SPTask *);
static void gfx_start_frame(void){starts++;}
static void gfx_end_frame(void){ends++;}
static void game_loop_one_iteration(void){logic++;pose=100+logic;if(!skip_list)exec_display_list(&task);}
static void change_audio_volumes(void){}
static void audio_frame(void){audio++;}
static void thread6_rumble_loop(void *p){(void)p;rumble++;}
static int banana_video_ready(void){return 1;}
static int banana_menu_tick(void){return 0;}
static int banana_video_take_redraw(void){return 0;}
static void banana_profile_pause(void){}
static void banana_profile_logic_begin(void){}
static void banana_perf_step(void){}
static void banana_render_logic_tick(void){}
static uint64_t banana_profile_stamp(void){return 0;}
static void banana_ui_frame(void){bottom++;}
static void banana_profile_bottom_done(uint64_t n){(void)n;}
static void banana_profile_interpolated(void){interp++;}
static void banana_profile_logic_end(void){}
static void SDL_Delay(unsigned n){assert(n==33);delays++;}
void mtx_patch_interpolated(void){pose=200+logic;patches++;}
void patch_screen_transition_interpolated(void){}
void patch_title_screen_scales(void){}
void patch_interpolated_dialog(void){}
void patch_interpolated_hud(void){}
void patch_interpolated_paintings(void){}
void patch_interpolated_bubble_particles(void){}
void patch_interpolated_snow_particles(void){}
static void banana_reset_pacing(void){pacing++;}
'''+main[main.index("static int banana_defer_display;"):main.index("void exec_display_list(struct SPTask *spTask)")].split("#endif")[0]+
        func(main,"void exec_display_list(struct SPTask *spTask)")+"\n"+
        func(main,"static inline void patch_interpolations(void)")+"\n"+
        func(main,"void produce_one_frame(void)")+"\n"+
        func(video,"void banana_frame_rate_changed(void)")+r'''
int main(void){
    task.task.t.data_ptr=(uintptr_t)&pose;
    banana_frame_rate_changed();assert(frame_rate==1000&&pacing==1);
    produce_one_frame();assert(logic==1&&audio==1&&rumble==1&&frames==2&&ends==2&&patches==1&&bottom==1&&starts==2&&interp==1);
    assert(records[0]==101&&records[1]==201);
    configBananaFps=30;banana_frame_rate_changed();assert(frame_rate==2000&&pacing==2);
    produce_one_frame();assert(logic==2&&audio==2&&rumble==2&&frames==3&&ends==3&&patches==2&&bottom==2&&starts==3&&interp==1);
    assert(records[2]==202&&!banana_defer_display&&!banana_deferred_task);
    skip_list=1;produce_one_frame();assert(logic==3&&frames==3&&ends==3&&delays==1&&!banana_deferred_task);
    skip_list=0;configBananaFps=60;banana_frame_rate_changed();
    produce_one_frame();assert(logic==4&&audio==4&&rumble==4&&frames==5&&ends==5&&patches==3&&interp==2);
    assert(records[3]==104&&records[4]==204&&frame_rate==1000);
    return 0;
}
''')
    out=p/"rate"
    subprocess.run([CC,"-std=c11","-O2","-Wall","-Wextra","-Werror",str(source),"-o",str(out)],check=True)
    runner=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if "aarch64" in CC else []
    subprocess.run(runner+[str(out)],check=True)
print("PASS: exact donor frame owner, one canonical draw at 30 / midpoint+canonical at 60, unchanged logic/audio/rumble ticks and pacing")
