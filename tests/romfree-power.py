#!/usr/bin/env python3
"""Original upper power meter: exercise the actual donor HUD and split routing."""
from pathlib import Path
import os,shutil,subprocess,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
donor=Path(sys.argv[1]).resolve()
cc=os.environ.get("TEST_CC","cc")
with tempfile.TemporaryDirectory() as td:
    p=Path(td);(p/"src/game").mkdir(parents=True)
    for name in ("hud.c","hud.h","area.c"):
        shutil.copyfile(donor/"src/game"/name,p/"src/game"/name)
    patch=ROOT/"alo-hook.patch"
    subprocess.run(["git","apply","--check","--include=src/game/hud.c",str(patch)],cwd=p,check=True)
    subprocess.run(["git","apply","--include=src/game/hud.c",str(patch)],cwd=p,check=True)
    hud=(p/"src/game/hud.c").read_text()
    original=(donor/"src/game/hud.c").read_text()
    a="void animate_power_meter_emphasized(void)"
    b="/**\n * Renders the amount of lives"
    # The native display list, coordinates, HIGH_FPS_PC interpolation, state
    # transitions, visibility timer and draw are restored byte for byte.
    start="void render_dl_power_meter(s16 numHealthWedges)"
    assert hud[hud.index(start):hud.index(b)]==original[original.index(start):original.index(b)]
    assert hud[:hud.index("void render_hud(void)")]==original[:original.index("void render_hud(void)")]
    assert "banana_hud_power_tick" not in hud and "banana_hud_power_visible" not in hud
    patchtext=patch.read_text()
    assert "banana_hud_power_tick" not in patchtext
    assert "diff --git a/src/game/area.c " not in patchtext
    area=(donor/"src/game/area.c").read_text()
    assert "render_hud();" in area[area.index("void render_game(void)"):]
    assert "hud_health_" not in (ROOT/"src/banana_ui.c").read_text()
    state=hud[hud.index("struct PowerMeterHUD {"):hud.index("s16 sCameraHUDStatus")]
    machine=hud[hud.index(a):hud.index(b)]
    enums=(p/"src/game/hud.h").read_text()
    enums=enums[enums.index("enum PowerMeterAnimation"):enums.index("enum CameraHUDLut")]
    fixture=p/"test.c"
    fixture.write_text(r'''
#include <stdint.h>
#include <stddef.h>
#include <assert.h>
typedef int8_t s8;
typedef int16_t s16;
typedef int32_t s32;
typedef float f32;
#define BANANA_SECOND_SCREEN 1
#define POWER_X 140
#define POWER_Y 166
#define HUD_DISPLAY_NONE 0
#define HUD_DISPLAY_FLAG_CAMERA_AND_POWER 1
#define HUD_DISPLAY_FLAG_EMPHASIZE_POWER 2
#define HUD_DISPLAY_FLAG_LIVES 4
#define HUD_DISPLAY_FLAG_COIN_COUNT 8
#define HUD_DISPLAY_FLAG_STAR_COUNT 16
#define HUD_DISPLAY_FLAG_KEYS 32
#define HUD_DISPLAY_FLAG_TIMER 64
#define ACT_FLAG_SWIMMING 128
#define CAMERA_MODE_INSIDE_CANNON 7
#define SHOW_LIVES 1
#define SHOW_COINS 1
#define SHOW_STARS 1
#define SHOW_CAM 1
#define SHOW_TIMER 1
#define EXT_OPTIONS_MENU 1
static int configHUD=1,lower=1;
static struct {s16 flags,wedges;} gHudDisplay;
static struct {unsigned action;} camera;
static __typeof__(camera) *gPlayerCameraState=&camera;
static struct Cam {int mode;} cam;
static struct {struct Cam *camera;} area={&cam},*gCurrentArea=&area;
static unsigned upper_draws,other_draws,ortho_calls;
int banana_ui_active(void){return lower;}
static void create_dl_ortho_matrix(void){ortho_calls++;}
static void render_dl_power_meter(s16 wedges){assert(wedges==gHudDisplay.wedges);upper_draws++;}
static void render_hud_mario_lives(void){other_draws++;}
static void render_hud_coins(void){other_draws++;}
static void render_hud_stars(void){other_draws++;}
static void render_hud_keys(void){other_draws++;}
static void render_hud_camera_status(void){other_draws++;}
static void render_hud_timer(void){other_draws++;}
static void render_hud_cannon_reticle(void){other_draws++;}
'''+enums+state+machine+hud[hud.index("void render_hud(void)"):]+r'''
static int visible(void){return sPowerMeterHUD.animation!=POWER_METER_HIDDEN;}
static void reset(void){
    gHudDisplay.flags=HUD_DISPLAY_NONE;gHudDisplay.wedges=8;
    camera.action=0;render_hud();
    assert(!visible()&&sPowerMeterVisibleTimer==0);
    upper_draws=other_draws=ortho_calls=0;
    gHudDisplay.flags=HUD_DISPLAY_FLAG_CAMERA_AND_POWER;
}
static void ticks(int n){for(int i=0;i<n;i++)render_hud();}
int main(void){
    reset();ticks(120);assert(!visible()&&!upper_draws);
    gHudDisplay.wedges=7;render_hud();
    assert(visible()&&upper_draws==1&&sPowerMeterVisibleTimer==1);
    ticks(120);assert(visible());
    gHudDisplay.wedges=8;ticks(46);assert(visible());
    ticks(16);assert(!visible());unsigned draws=upper_draws;
    ticks(90);assert(upper_draws==draws);
    reset();camera.action=ACT_FLAG_SWIMMING;ticks(240);
    assert(visible()&&upper_draws==240);
    camera.action=0;ticks(46);assert(visible());ticks(16);assert(!visible());
    reset();gHudDisplay.wedges=7;render_hud();
    gHudDisplay.wedges=8;ticks(20);gHudDisplay.wedges=7;ticks(120);assert(visible());
    gHudDisplay.wedges=8;ticks(62);assert(!visible());
    reset();gHudDisplay.wedges=7;gHudDisplay.flags|=HUD_DISPLAY_FLAG_EMPHASIZE_POWER;
    ticks(90);assert(visible()&&sPowerMeterHUD.animation==POWER_METER_EMPHASIZED);
    assert(upper_draws==90&&!other_draws);
    reset();gHudDisplay.wedges=0;render_hud();assert(visible()&&upper_draws==1);
    gHudDisplay.flags=HUD_DISPLAY_NONE;render_hud();assert(!visible()&&upper_draws==1);
    // Lower active: only power on upper. Lower unavailable: original full
    // HUD, with same power timer and no duplicate update.
    reset();gHudDisplay.wedges=7;
    gHudDisplay.flags|=HUD_DISPLAY_FLAG_LIVES|HUD_DISPLAY_FLAG_COIN_COUNT|
        HUD_DISPLAY_FLAG_STAR_COUNT|HUD_DISPLAY_FLAG_KEYS|HUD_DISPLAY_FLAG_TIMER;
    render_hud();assert(upper_draws==1&&!other_draws&&sPowerMeterVisibleTimer==1&&ortho_calls==1);
    lower=0;render_hud();assert(upper_draws==2&&other_draws==6&&sPowerMeterVisibleTimer==2);
    lower=1;render_hud();assert(upper_draws==3&&other_draws==6&&sPowerMeterVisibleTimer==3);
    configHUD=0;render_hud();assert(upper_draws==3&&sPowerMeterVisibleTimer==3);
    return 0;
}
''')
    binary=p/"test"
    subprocess.run([cc,"-std=gnu11","-Wall","-Wextra","-Werror",str(fixture),"-o",str(binary)],check=True)
    runner=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if "aarch64" in cc else []
    subprocess.run(runner+[str(binary)],check=True)
print("PASS: original upper power meter draw/animation, damage, swimming, zero health, full-health delay, HUD split/fallback")
