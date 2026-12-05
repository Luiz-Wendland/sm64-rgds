#!/usr/bin/env python3
"""Real patched configuration + menu, disk persistence and original stick math."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
donor=Path(sys.argv[1]).resolve()

def run(*args, **kwargs):
    return subprocess.run(list(map(str,args)),check=True,**kwargs)

def function(source,signature):
    start=source.index(signature)
    opening=source.index("{",start)
    depth=1
    for i in range(opening+1,len(source)):
        if source[i]=="{":depth+=1
        elif source[i]=="}":
            depth-=1
            if not depth:return source[start:i+1]
    raise AssertionError(signature)

def left_gate(source):
    start=source.index("    uint32_t magnitude_sq = (uint32_t)(leftx * leftx)")
    end=source.index("\n    }",start)+len("\n    }")
    return source[start:end]

with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    patched=("src/pc/configfile.c","src/pc/configfile.h",
             "src/pc/controller/controller_sdl2.c","src/game/game_init.c",
             "src/pc/pc_main.c")
    headers=("src/pc/platform.h","src/pc/gfx/gfx_screen_config.h",
             "src/pc/gfx/gfx_window_manager_api.h",
             "src/pc/controller/controller_api.h","src/pc/fs/fs.h")
    for name in patched+headers:
        dst=p/name;dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(donor/name,dst)
    (p/"src/extras").mkdir()
    shutil.copyfile(ROOT/"src/banana_settings.h",p/"src/extras/banana_settings.h")
    includes=["--include="+name for name in patched]
    run("git","apply","--check",*includes,ROOT/"alo-hook.patch",cwd=p)
    run("git","apply",*includes,ROOT/"alo-hook.patch",cwd=p)
    controller=patched[2];game=patched[3]
    # No change to controller axis gate, original per-axis filter or startup ordering.
    gate=left_gate((p/controller).read_text())
    assert gate==left_gate((donor/controller).read_text())
    adjust=function((p/game).read_text(),"void adjust_analog_stick(")
    assert adjust==function((donor/game).read_text(),"void adjust_analog_stick(")
    main=(p/patched[4]).read_text()
    assert "config_banana_default_controls();" in main
    assert main.index("config_banana_default_controls();")<main.index("configfile_load(configfile_name());")
    inc=p/"include";inc.mkdir()
    (inc/"config.h").write_text("#define MORE_VANILLA_CAM_STUFF 0\n")
    (inc/"ultra64.h").write_text(r'''
#ifndef TEST_ULTRA64_H
#define TEST_ULTRA64_H
#include <stdint.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef struct {uint16_t button;int8_t stick_x,stick_y,ext_stick_x,ext_stick_y;} OSContPad;
#define START_BUTTON 0x1000
#define U_CBUTTONS 8
#define D_CBUTTONS 4
#define L_CBUTTONS 2
#define R_CBUTTONS 1
#endif
''')
    # Only the filesystem transport and unrelated renderer/audio callbacks
    # are stubbed. configfile_load/save/apply and menu code are real.
    (p/"src/pc/pc_main.h").write_text("void game_exit(void);\n")
    fixture=p/"test.c"
    fixture.write_text(r'''
#include <assert.h>
#include <math.h>
#include "pc/fs/fs.h"
#include "banana_menu.c"
fs_file_t *fs_open(const char *name){
    FILE *f=fopen(name,"r");if(!f)return NULL;
    fs_file_t *file=calloc(1,sizeof(*file));assert(file);file->handle=f;return file;
}
void fs_close(fs_file_t *f){fclose(f->handle);free(f);}
const char *fs_readline(fs_file_t *f,char *dst,uint64_t n){return fgets(dst,(int)n,f->handle);}
bool fs_eof(fs_file_t *f){return feof(f->handle)!=0;}
static int fail_write;
const char *fs_get_write_path(const char *name){return fail_write?"missing-directory/config.txt":name;}
int banana_ui_available(void){return 1;}
void banana_audio_pause(int paused){(void)paused;}
void banana_controller_refresh(void){}
int banana_controller_rumble_available(void){return 1;}
void banana_controller_stop_rumble(void){}
void banana_frame_rate_changed(void){}
void banana_profile_set_overlay(unsigned mode){(void)mode;}
unsigned banana_profile_overlay_lines(char lines[6][48]){memset(lines,0,6*48);return 0;}
int banana_render_validate_resolution(unsigned p){(void)p;return 1;}
void banana_render_cancel_resolution(void){}
void controller_reconfigure(void){}
void game_exit(void){}
#define UNUSED __attribute__((unused))
struct Controller {int rawStickX,rawStickY;float stickX,stickY,stickMag;};
'''+adjust+r'''
static void sdl_left(OSContPad *pad,int16_t leftx,int16_t lefty){
'''+gate+r'''
}
static float magnitude(int16_t x,int16_t y){
    OSContPad pad={.button=START_BUTTON|U_CBUTTONS};
    sdl_left(&pad,x,y);
    assert(pad.button==(START_BUTTON|U_CBUTTONS));
    struct Controller c={.rawStickX=pad.stick_x,.rawStickY=pad.stick_y};
    adjust_analog_stick(&c);return c.stickMag;
}
static void check_menu(unsigned expected){
    char value[24],want[24];
    snprintf(want,sizeof want,"%u",expected);
    open_menu();assert(menu.open);
    assert(menu.draft.deadzone==expected&&!dirty());
    assert(!strcmp(detail(DEADZONE,value),want));
    close_menu();assert(!menu.open);
}
int main(int argc,char **argv){
    assert(argc==2);
    assert(configStickDeadzone==0); /* actual static RG DS default */
    config_banana_default_controls();
    assert(configStickDeadzone==0);
    configfile_load(configfile_name());config_banana_normalize();
    if(!strcmp(argv[1],"new")){
        assert(configStickDeadzone==0&&configBananaSaveOk);
        check_menu(0);
        assert(magnitude(0,0)==0&&magnitude(409*7,0)==0);
        assert(magnitude(409*8,0)==2);
        assert(magnitude(-409*8,0)==2);
        assert(magnitude(32767,32767)==64);
    }else if(!strcmp(argv[1],"legacy")){
        assert(configStickDeadzone==16&&configKeyA[0]==0x0123);
        check_menu(16);
        assert(magnitude(409*8,0)==0);
        open_menu();edit(MASTER,-1);apply();
        assert(!menu.open&&configStickDeadzone==16&&configKeyA[0]==0x0123);
    }else if(!strcmp(argv[1],"zero")){
        assert(configStickDeadzone==16&&configKeyA[0]==0x0123);
        open_menu();select_tab(CONTROLS);menu.row=0;
        slider(DEADZONE,174);
        assert(menu.draft.deadzone==0&&dirty());
        edit(DEADZONE,-1);assert(menu.draft.deadzone==0);
        edit(DEADZONE,1);assert(menu.draft.deadzone==4);
        edit(DEADZONE,-1);assert(menu.draft.deadzone==0);
        apply();assert(!menu.open&&configStickDeadzone==0&&configKeyA[0]==0x0123);
        check_menu(0);
    }else if(!strcmp(argv[1],"defaults")||!strcmp(argv[1],"vanilla")){
        assert(configStickDeadzone==16&&configKeyA[0]==0x0123);
        open_menu();choose_profile(!strcmp(argv[1],"defaults")?BANANA_RECOMMENDED:BANANA_ORIGINAL);
        assert(menu.draft.deadzone==16&&menu.draft.binds[0][0]==0x0123);
        apply();assert(!menu.open&&configStickDeadzone==16&&configKeyA[0]==0x0123);
        open_menu();select_tab(CONTROLS);edit(RESTORE,1);assert(menu.dialog==DIALOG_RESTORE);
        dialog_accept();assert(menu.draft.deadzone==0&&configStickDeadzone==16);
        apply();assert(!menu.open&&configStickDeadzone==0);
        check_menu(0);
    }else if(!strcmp(argv[1],"custom")){
        struct BananaSettings before,after;config_banana_get(&before);
        assert(before.image.resolution==3&&before.image.fps==60&&before.custom_valid);
        assert(banana_image_equal(before.custom,before.image)&&before.overlay==1);
        assert(before.music==83&&before.rumble==65&&before.deadzone==16);
        open_menu();choose_profile(BANANA_ORIGINAL);
        assert(menu.draft.image.resolution==0&&menu.draft.image.fps==30);
        fail_write=1;apply();assert(menu.open&&menu.error==1);
        config_banana_get(&after);assert(!memcmp(&before,&after,sizeof before));
        fail_write=0;apply();assert(!menu.open);
        config_banana_get(&after);assert(after.image.fps==30&&after.custom.resolution==3&&after.custom.fps==60);
        assert(after.music==83&&after.rumble==65&&after.deadzone==16&&after.overlay==1);
        assert(!memcmp(after.binds,before.binds,sizeof after.binds));
    }else if(!strcmp(argv[1],"custom-reload")){
        struct BananaSettings before,after;config_banana_get(&before);
        assert(before.image.fps==30&&before.custom_valid&&before.custom.resolution==3);
        open_menu();choose_profile(BANANA_CUSTOM);edit(RESOLUTION,-1);close_menu();
        config_banana_get(&after);assert(!memcmp(&before,&after,sizeof before));
        open_menu();choose_profile(BANANA_CUSTOM);apply();assert(!menu.open);
        config_banana_get(&after);assert(after.image.resolution==3&&after.image.fps==60);
        assert(after.music==83&&after.rumble==65&&after.deadzone==16&&after.overlay==1);
        assert(!memcmp(after.binds,before.binds,sizeof after.binds));
        open_menu();select_tab(CONTROLS);edit(MAPPING,1);edit(MAP_FIRST,1);
        menu.pick=1;dialog_accept();assert(menu.dialog==DIALOG_SWAP);
        dialog_accept();assert(menu.dialog==DIALOG_NONE);
        assert(banana_binding_action(&menu.draft,0x1000)==1&&banana_binding_action(&menu.draft,0x1001)==0);
        apply();config_banana_get(&after);
        assert(after.binds[0][0]==0x0123&&banana_binding_action(&after,0x1000)==1);
    }else if(!strcmp(argv[1],"custom-controls-reload")){
        struct BananaSettings v;config_banana_get(&v);
        assert(v.image.resolution==3&&v.image.fps==60&&v.custom_valid);
        assert(banana_binding_action(&v,0x1000)==1&&banana_binding_action(&v,0x1001)==0);
        assert(v.binds[0][0]==0x0123&&v.music==83&&v.rumble==65&&v.deadzone==16);
    }else if(!strcmp(argv[1],"reload")){
        assert(configStickDeadzone==0);
        check_menu(0);
        assert(magnitude(409*8,0)==2&&magnitude(0,0)==0);
        /* A user can still deliberately increase and save for drift. */
        open_menu();select_tab(CONTROLS);menu.row=0;
        slider(DEADZONE,236);assert(menu.draft.deadzone==28);
        apply();assert(!menu.open&&configStickDeadzone==28);
        check_menu(28);
    }else if(!strcmp(argv[1],"raised")){
        assert(configStickDeadzone==28);check_menu(28);
    }else if(!strcmp(argv[1],"external")){
        assert(configStickDeadzone==32);
        open_menu();edit(MASTER,-1);apply();
        assert(!menu.open&&configStickDeadzone==32);
    }else assert(0);
    return 0;
}
''')
    flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
    binary=p/"test"
    run("cc","-std=gnu11","-O2","-Wall","-Wextra","-DBANANA_SECOND_SCREEN",
        "-I"+str(inc),"-I"+str(p/"src"),"-I"+str(ROOT/"src"),
        fixture,p/"src/pc/configfile.c",ROOT/"src/banana_persist.c","-o",binary,*flags,"-lm")
    env={**os.environ,"SDL_VIDEODRIVER":"dummy"}
    def check(profile,mode,expected):
        run(binary,mode,cwd=profile,env=env)
        config=dict(line.split(maxsplit=1) for line in (profile/"sm64config.txt").read_text().splitlines())
        assert config["stick_deadzone"]==str(expected),(mode,config["stick_deadzone"])
    def profile(name,value=None):
        d=p/name;d.mkdir()
        if value is not None:
            (d/"sm64config.txt").write_text("stick_deadzone "+str(value)+"\nkey_a 0123 1000 ffff\n")
        return d
    new=profile("new");check(new,"new",0);check(new,"reload",28);check(new,"raised",28)
    old=profile("old",16);check(old,"legacy",16);check(old,"zero",0);check(old,"reload",28);check(old,"raised",28)
    for mode in ("defaults","vanilla"):
        d=profile(mode,16);check(d,mode,0);check(d,"reload",28)
    check(profile("external",32),"external",32)
    custom=profile("custom",16)
    with (custom/"sm64config.txt").open("a") as f:
        f.write("banana_resolution 3\nbanana_profiler true\nmusic_volume 83\nrumble_strength 65\n")
    check(custom,"custom",16);check(custom,"custom-reload",16);check(custom,"custom-controls-reload",16)
print("PASS: actual RG DS config/menu on disk; zero/legacy deadzone, preserved personal settings, custom profile round-trip, rollback and remap")
