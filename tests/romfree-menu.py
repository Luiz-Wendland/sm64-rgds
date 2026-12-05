#!/usr/bin/env python3
"""Actual special-menu interaction, isolated game owners and framebuffer."""
from pathlib import Path
import subprocess,tempfile,os
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    headers={
        "ultra64.h":"""#include <stdint.h>
typedef struct { uint16_t button; int8_t stick_x,stick_y,ext_stick_x,ext_stick_y; } OSContPad;
#define START_BUTTON 0x1000
#define U_CBUTTONS 8
#define D_CBUTTONS 4
#define L_CBUTTONS 2
#define R_CBUTTONS 1
""",
        "pc/configfile.h":"""#include <stdbool.h>
#include "banana_settings.h"
#define MAX_VOLUME 127
extern unsigned configBananaOverlay;
void config_banana_get(struct BananaSettings *);
bool config_banana_commit(const struct BananaSettings *);
""",
        "pc/controller/controller_api.h":"void controller_reconfigure(void);\n",
        "pc/pc_main.h":"void game_exit(void);\n"
    }
    for name,data in headers.items():
        path=p/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data)
    src=p/"test.c"
    src.write_text(r'''
#include <assert.h>
#include <SDL2/SDL.h>
static Uint64 fake_ticks=100;
static unsigned tick_calls;
static Uint64 test_ticks(void){tick_calls++;return fake_ticks;}
#define SDL_GetTicks64 test_ticks
#include "banana_menu.c"
#undef SDL_GetTicks64
unsigned configBananaOverlay;
static struct BananaSettings live;
static int available=1,paused,save_ok=1,render_ok=1,applies,reconfigs,exits,rumble=1,rate_changes,mode_changes,stops;
int banana_ui_available(void){return available;}
void banana_audio_pause(int p){paused=p;}
void banana_controller_refresh(void){}
int banana_controller_rumble_available(void){return rumble;}
void banana_controller_stop_rumble(void){stops++;}
void banana_frame_rate_changed(void){rate_changes++;}
void banana_profile_set_overlay(unsigned m){(void)m;mode_changes++;}
unsigned banana_profile_overlay_lines(char lines[6][48]){
    for(unsigned i=0;i<6;i++)snprintf(lines[i],48,"Metric %u N/A",i);return 1;
}
int banana_render_validate_resolution(unsigned p){(void)p;return render_ok;}
static int cancelled_resolution;
void banana_render_cancel_resolution(void){cancelled_resolution++;}
void controller_reconfigure(void){reconfigs++;}
void game_exit(void){exits++;}
void config_banana_get(struct BananaSettings *s){*s=live;}
bool config_banana_commit(const struct BananaSettings *s){
    applies++;if(!save_ok)return false;
    live=*s;banana_remember_custom(&live);configBananaOverlay=live.overlay;return true;
}
int main(void){
    live=(struct BananaSettings){.image={3,60,1,1},.master=127,.music=83,.sfx=99,.environment=62,.rumble=65};
    banana_default_bindings(&live);live.deadzone=16;banana_remember_custom(&live);
    struct BananaSettings original=live;
    static uint32_t screen[320*240+2];screen[0]=screen[320*240+1]=0x12345678;
    assert(TAB_COUNT==5&&count_rows(PRESETS)==3&&count_rows(DISPLAY)==4);
    assert(!strcmp(tabs[DISPLAY],"Display")&&!strcmp(profiles[BANANA_CUSTOM],"Custom"));
    for(int i=0;i<TAB_COUNT;i++)assert(rgds_menu_text_width(tabs[i])<=60);
    menu.f2=1;menu.start=1;update_chord();
    assert(menu.open&&paused&&menu.blocked_start&&!menu.armed&&menu.tab==PRESETS);
    menu_pad(1u<<8);assert(menu.open&&!applies);
    menu.f2=0;menu.start=0;update_chord();menu_pad(0);assert(menu.armed);
    menu_pad(1u<<6);assert(menu.draft.image.fps==30&&menu.draft.image.resolution==0&&dirty());
    assert(menu.draft.music==83&&menu.draft.deadzone==16&&menu.draft.rumble==65);
    assert(!memcmp(menu.draft.binds,live.binds,sizeof live.binds));
    menu_pad(0);menu_pad(1u<<7);assert(!menu.open&&!paused&&!applies&&!memcmp(&live,&original,sizeof live));
    open_menu();choose_profile(BANANA_ORIGINAL);save_ok=0;apply();
    assert(menu.open&&menu.error==1&&cancelled_resolution==1&&!memcmp(&live,&original,sizeof live));
    save_ok=1;render_ok=0;apply();assert(menu.open&&menu.error==2);
    render_ok=1;apply();assert(!menu.open&&live.image.fps==30&&live.custom.resolution==3&&rate_changes==1);
    open_menu();choose_profile(BANANA_CUSTOM);
    assert(menu.draft.image.resolution==3&&menu.draft.image.fps==60);
    edit(RESOLUTION,-1);close_menu();assert(live.image.resolution==0&&live.custom.resolution==3);
    open_menu();choose_profile(BANANA_CUSTOM);apply();
    assert(live.image.resolution==3&&live.image.fps==60&&rate_changes==2&&live.music==83&&live.deadzone==16);
    open_menu();navigate(SDL_CONTROLLER_BUTTON_RIGHTSHOULDER);assert(menu.tab==DISPLAY);
    navigate(SDL_CONTROLLER_BUTTON_RIGHTSHOULDER);assert(menu.tab==CONTROLS);
    assert(count_rows(CONTROLS)==4);
    menu.rumble_available=0;assert(count_rows(CONTROLS)==3&&option_at(CONTROLS,2)==RESTORE);
    menu.rumble_available=1;
    edit(MAPPING,1);assert(menu.tab==MAPPING_TAB&&count_rows(menu.tab)==16);
    scroll_to(8);assert(menu.scroll==8);back();assert(menu.tab==CONTROLS);
    edit(MAPPING,1);assert(menu.scroll==8);scroll_to(0);
    struct BananaSettings before=menu.draft;
    edit(MAP_FIRST,1);assert(menu.dialog==DIALOG_ACTION&&menu.pick==0);
    dialog_move(1);dialog_accept();assert(menu.dialog==DIALOG_SWAP&&menu.conflict==0x1001);
    banana_menu_draw(screen+1);assert(screen[0]==0x12345678&&screen[320*240+1]==0x12345678);
    back();assert(!memcmp(&before,&menu.draft,sizeof before));
    edit(MAP_FIRST,1);dialog_move(1);dialog_accept();dialog_accept();
    assert(menu.dialog==DIALOG_NONE&&banana_binding_action(&menu.draft,0x1000)==1&&banana_binding_action(&menu.draft,0x1001)==0);
    assert(menu.draft.binds[0][0]==before.binds[0][0]);
    back();assert(menu.tab==CONTROLS);
    /* Touch changes only on release; scroll a mapping list without edits. */
    select_tab(AUDIO);touch_sample(1,230,52);assert(menu.draft.master==127);
    touch_sample(0,177,52);assert(menu.draft.master<20&&live.master==127);
    select_tab(CONTROLS);edit(MAPPING,1);scroll_to(0);
    before=menu.draft;touch_sample(1,50,150);touch_sample(1,50,65);touch_sample(0,50,65);
    assert(menu.scroll>0&&menu.dialog==DIALOG_NONE&&!memcmp(&before,&menu.draft,sizeof before));
    back();edit(DEADZONE,-1);assert(menu.draft.deadzone==12);
    apply();assert(!menu.open&&reconfigs==1&&live.master<20&&live.deadzone==12);
    open_menu();select_tab(CONTROLS);edit(RESTORE,1);assert(menu.dialog==DIALOG_RESTORE);
    dialog_accept();assert(menu.draft.deadzone==0&&menu.draft.rumble==65&&menu.draft.master==live.master);
    apply();assert(reconfigs==2&&live.deadzone==0&&live.rumble==65);
    open_menu();choose_profile(BANANA_ORIGINAL);edit(PROFILER,1);edit(PROFILER,1);
    assert(menu.draft.overlay==2);apply();assert(mode_changes==1&&live.overlay==2);
    banana_perf_step();int changed;const uint32_t *pixels=banana_perf_pixels(&changed);
    assert(changed&&pixels[BANANA_PERF_WIDTH*100]!=0);
    configBananaOverlay=1;banana_perf_step();pixels=banana_perf_pixels(&changed);
    assert(changed&&pixels[BANANA_PERF_WIDTH*100]==0&&pixels[0]!=0);
    /* Off: no clock calls and no counters. Each consumer starts fresh. */
    configBananaOverlay=0;perf_log_enabled=0;
    perf_from=0;steps=swaps=bottom=0;
    unsigned ticks_before=tick_calls,old_overlay_swaps=overlay_swaps;
    banana_perf_step();banana_perf_swap();banana_perf_bottom();
    assert(tick_calls==ticks_before&&!steps&&!swaps&&!bottom&&overlay_swaps==old_overlay_swaps);
    configBananaOverlay=1;banana_perf_step();
    for(unsigned i=0;i<60;i++)banana_perf_swap();
    fake_ticks+=1000;banana_perf_step();
    assert(!strcmp(perf_swaps,"Presentation 60.0/s host"));
    configBananaOverlay=0;perf_log_enabled=1;banana_perf_step();
    banana_perf_swap();banana_perf_bottom();assert(swaps==1&&bottom==1);
    perf_log_enabled=0;perf_from=0;
    configBananaOverlay=2;
    menu.start=1;menu.f1=1;update_chord();assert(exits==1);update_chord();assert(exits==1);
    menu.start=menu.f1=0;update_chord();
    open_menu();edit(MASTER,-1);unsigned draft=menu.draft.master;int old_exits=exits;
    banana_menu_resume();assert(menu.open&&paused&&menu.draft.master==draft);
    assert(menu.wake_gate&&menu.release_gate&&!menu.armed&&!menu.latched);
    menu.f1=menu.start=1;update_chord();assert(exits==old_exits);
    banana_menu_controller_changed();assert(menu.wake_gate&&menu.release_gate&&!menu.start);
    banana_menu_suspend();assert(menu.suspended&&menu.wake_gate);
    banana_menu_resume();assert(!menu.suspended&&menu.open);
    menu_pad(1u<<8);assert(menu.open&&menu.draft.master==draft);
    menu.f1=0;menu.f2=1;update_chord();assert(menu.open&&!menu.armed);
    SDL_Event e={.type=SDL_WINDOWEVENT};e.window.event=SDL_WINDOWEVENT_FOCUS_LOST;
    banana_menu_event(&e);assert(menu.suspended&&menu.wake_gate);
    e.window.event=SDL_WINDOWEVENT_FOCUS_GAINED;banana_menu_event(&e);
    assert(!menu.suspended&&menu.wake_gate&&!menu.armed);
    banana_menu_panel_lost();assert(!menu.open&&!paused&&menu.release_gate);
    OSContPad pad={.button=START_BUTTON,.stick_x=20};banana_menu_filter_pad(&pad);assert(!pad.button&&!pad.stick_x);
    /* An unplug after SYN_DROPPED must not strand wake_gate forever. */
    int fds[2];
    banana_menu_shutdown();assert(pipe(fds)==0);close(fds[1]);
    f2_fd=fds[0];f2_drop=1;rescan_at=UINT64_MAX;
    poll_f2();assert(f2_fd<0&&!f2_drop);
    assert(pipe(fds)==0);close(fds[1]);touch_fd=fds[0];touch_drop=1;
    poll_touch();assert(touch_fd<0&&!touch_drop);
    banana_menu_shutdown();banana_menu_shutdown();assert(f2_fd<0&&touch_fd<0&&selected_pad<0&&stops>0);
    return 0;
}
''')
    flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
    subprocess.run(["cc","-std=gnu11","-O2","-Wall","-Wextra","-I"+str(p),"-I"+str(ROOT/"src"),str(src),"-o",str(p/"test"),*flags],check=True)
    subprocess.run([str(p/"test")],check=True,env={**os.environ,"SDL_VIDEODRIVER":"dummy"})
print("PASS: common red menu, remembered preset, conflict swap/cancel, restore, rumble gating, touch, overlay and physical chord recovery")
