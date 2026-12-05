#!/usr/bin/env python3
"""Compile the actual BMMP loader and lower-screen renderer with synthetic art."""
import re,struct,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/"src/banana_ui.c").read_text()
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    hdr=r'''
#ifndef FIXTURE_SM64_H
#define FIXTURE_SM64_H
#include <stdint.h>
typedef int16_t s16;
typedef uint16_t u16;
struct Area {const int16_t *terrainData;};
struct MarioState {struct Area *area;void *marioObj;float pos[3];s16 faceAngle[3];};
struct Hud {s16 flags,lives,stars,coins,wedges;};
extern struct Area *gCurrentArea;
extern struct MarioState *gMarioState;
extern struct Hud gHudDisplay;
extern int gCurrAreaIndex,gCurrLevelNum,gRedCoinsCollected,gGlobalTimer;
#define HUD_DISPLAY_NONE 0
#define HUD_DISPLAY_FLAG_LIVES 1
#define HUD_DISPLAY_FLAG_CAMERA_AND_POWER 2
#define HUD_DISPLAY_FLAG_STAR_COUNT 4
#define HUD_DISPLAY_FLAG_COIN_COUNT 8
#define SAVE_FLAG_MOAT_DRAINED 1
int save_file_get_flags(void);
u16 get_current_background_music(void);
#endif
'''
    headers={"sm64.h":hdr,"types.h":'#include "sm64.h"\n',
             "ultra64.h":"typedef struct {unsigned short button;} OSContPad;\n"}
    for name in ("game/area.h","game/level_update.h","game/ingame_menu.h","game/save_file.h","game/game_init.h","audio/external.h"):
        headers[name]='#include "sm64.h"\n'
    for prefix,name in (("LEVEL_","level_table.h"),("SEQ_","seq_ids.h")):
        values=sorted(set(re.findall(r"\b"+prefix+r"[A-Z0-9_]+\b",source)))
        headers[name]="enum {"+",".join(values)+"};\n"
    for name,data in headers.items():
        path=p/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data)
    def sprite(name,w,h,color):
        return struct.pack("<32sHH",name.encode(),w,h)+struct.pack("<I",color)*w*h
    art=struct.pack("<4sII",b"BMMP",1,2)
    art+=struct.pack("<BBI",13,0,0x123456)+struct.pack("<I",0xff3366bb)*(256*256)
    art+=sprite("music_main_theme",32,8,0xffdeab11)+sprite("hud_coin",2,2,0xff010203)
    (p/"minimap.pack").write_bytes(art)
    hud_sprites=[sprite("hud_coin",2,2,0xffabcdef),
                 sprite("mario_face",16,16,0xffdf5511),
                 sprite("hud_x",16,16,0xffaabbcc),
                 sprite("hud_digit_4",16,16,0xffdd9911),
                 sprite("hud_health_8",32,32,0xff22cc33),
                 sprite("hud_health_7",32,32,0xffbb2233)]
    (p/"hud.pack").write_bytes(struct.pack("<4sII",b"BMMP",0,len(hud_sprites))+b"".join(hud_sprites))
    test=p/"test.c"
    test.write_text(r'''
#include <assert.h>
#define BANANA_ROM_COLLISION 1
#include "banana_ui.c"
static int terrain_calls,generated_calls,save_flags;
static int16_t terrain[]={0};
static uint32_t generated[256*256];
static struct Area area={terrain};
struct Area *gCurrentArea=&area;
struct MarioState *gMarioState=NULL;
struct Hud gHudDisplay;
int gCurrAreaIndex=1,gCurrLevelNum=LEVEL_CASTLE_GROUNDS,gRedCoinsCollected,gGlobalTimer;
static u16 music=SEQ_LEVEL_GRASS;
int save_file_get_flags(void){return save_flags;}
u16 get_current_background_music(void){return music;}
int banana_bottom_open(int *w,int *h){*w=320;*h=240;return 1;}
int banana_bottom_resume(void){return 1;}
void banana_bottom_close(void){}
void banana_menu_panel_lost(void){}
uint64_t banana_bottom_present(const uint8_t *pixels,int w,int h,const uint8_t *prev){(void)pixels;(void)prev;return (uint64_t)w*h*4;}
int banana_menu_is_open(void){return 0;}
int banana_menu_overlay_kind(void){return 0;}
int banana_profile_enabled;
void banana_profile_ui_compose(int background,unsigned pixels){(void)background;(void)pixels;}
void banana_profile_map(int hit){(void)hit;}
int banana_menu_dirty(void){return 0;}
void banana_menu_draw(uint32_t *pixels){(void)pixels;}
void banana_perf_bottom(void){}
const int16_t *banana_rom_map_terrain(int level,int a,size_t *words){
    (void)level;assert(a==0||a==1);terrain_calls++;*words=1;return terrain;
}
uint32_t *banana_map_cached(const int16_t *data,size_t words,int li,int a,float projection[3]){
    (void)li;(void)a;assert(data==terrain&&words==1);generated_calls++;
    projection[0]=projection[1]=0;projection[2]=1;
    for(int i=0;i<256*256;i++)generated[i]=0xff998877;
    return generated;
}
int main(void){
    load_pack("minimap.pack",0);load_pack("hud.pack",1);
    assert(U.nmaps==1&&U.nspr==2&&U.nhud==6);
    assert(spr_find("hud_coin")->px[0]==0xffabcdef);
    draw_frame();
    assert(terrain_calls==0&&generated_calls==0);
    assert(U.fb[100*SW+100]==0xff3366bb);
    assert(U.fb[(SH-3-8)*SW+(SW-4-32)]==0xffdeab11);
    /* Damage, recovery, and zero health must not change ANY lower pixels,
     * even though the legacy pack still contains power sprites. */
    gHudDisplay=(struct Hud){.flags=HUD_DISPLAY_FLAG_LIVES|HUD_DISPLAY_FLAG_CAMERA_AND_POWER,.lives=4,.wedges=8};
    draw_frame();
    static uint32_t hidden[SW*SH];memcpy(hidden,U.fb,sizeof hidden);
    assert(U.fb[6*SW+8]==0xffdf5511);
    assert(U.fb[6*SW+24]==0xffaabbcc);
    assert(U.fb[6*SW+40]==0xffdd9911);
    for(int wedges=0;wedges<=8;wedges++){
        gHudDisplay.wedges=wedges;
        assert(!draw_frame()&&!memcmp(hidden,U.fb,sizeof hidden));
    }
    gHudDisplay.flags=HUD_DISPLAY_NONE;
    /* Missing drawn area uses actual ROM terrain, not a different map.
     * Castle moat is a visual variation, not a separate collision area. */
    save_flags=1;draw_frame();
    assert(terrain_calls==1&&generated_calls==1&&U.map_area==0);
    assert(U.fb[100*SW+100]==0xff998877);
    music=SEQ_EVENT_CUTSCENE_INTRO;draw_frame();
    assert(U.fb[(SH-3-8)*SW+(SW-4-32)]!=0xffdeab11);
    /* Missing original pack: terrain still works, no fabricated banner. */
    release_artwork();save_flags=0;music=SEQ_LEVEL_GRASS;draw_frame();
    assert(U.fb[100*SW+100]==0xff998877);
    assert(U.fb[(SH-3-8)*SW+(SW-4-32)]!=0xffdeab11);
    assert(spr_find("hud_coin")->px[0]==0xffabcdef);
    return 0;
}
''')
    flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
    subprocess.run(["cc","-std=gnu11","-O2","-Wall","-Wextra","-I"+str(p),"-I"+str(ROOT/"src"),str(test),"-o",str(p/"test"),*flags,"-lm"],check=True)
    run=subprocess.run([str(p/"test")],cwd=p,capture_output=True,text=True,check=True)
    assert "source=minimap.pack" in run.stderr and "source=terrain" in run.stderr
    assert "music music_main_theme source=minimap.pack" in run.stderr
    assert "music music_opening source=none" in run.stderr
print("PASS: original map/banner pixels, area fallback, ROM-local HUD and source logs")
