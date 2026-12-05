#!/usr/bin/env python3
"""Compare actual P1 and pinned P0 lower renderer; synthetic scene transitions."""
import hashlib,re,struct,subprocess,sys,tempfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
baseline=Path(sys.argv[1]).resolve()
current=ROOT/"src/banana_ui.c"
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
             "ultra64.h":"typedef struct {unsigned short button;} OSContPad;\n",
             "game/hud.h":"int banana_hud_power_visible(void);\n"}
    for name in ("game/area.h","game/level_update.h","game/ingame_menu.h",
                 "game/save_file.h","game/game_init.h","audio/external.h"):
        headers[name]='#include "sm64.h"\n'
    for prefix,name in (("LEVEL_","level_table.h"),("SEQ_","seq_ids.h")):
        vals=sorted(set(re.findall(r"\b"+prefix+r"[A-Z0-9_]+\b",current.read_text())))
        headers[name]="enum {"+",".join(vals)+"};\n"
    for name,data in headers.items():
        path=p/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data)

    def pixels(w,h,seed,opaque=False):
        # Alpha and RGB vary independently, so painter order and clipping
        # are visible in a pixel-exact comparison, not only solid rectangles.
        v=[((255 if opaque else (0,53,128,255)[(x+y+seed)%4])<<24)
           |(((x*7+seed*13)&255)<<16)|(((y*11+seed*3)&255)<<8)|((x+y+seed*29)&255)
           for y in range(h) for x in range(w)]
        return struct.pack("<%dI"%len(v),*v)
    def sprite(name,w,h,seed,opaque=False):
        return struct.pack("<32sHH",name.encode(),w,h)+pixels(w,h,seed,opaque)
    keys=[(13,0),(13,1),(3,0),(3,1),(6,0),(6,1),(7,0)]
    art_sprites=[sprite("music_main_theme",256,19,81),
                 sprite("music_inside_castle",128,13,82,True),
                 sprite("music_opening",60,29,83),
                 sprite("hud_coin",16,16,88,True)]
    art=struct.pack("<4sII",b"BMMP",len(keys),len(art_sprites))
    for i,(level,area) in enumerate(keys):
        art+=struct.pack("<BBI",level,area,0x203040+i*0x010303)+pixels(256,256,i+1)
    art+=b"".join(art_sprites)
    (p/"minimap.pack").write_bytes(art)
    (p/"truncated.pack").write_bytes(art[:200000])
    (p/"late.pack").write_bytes(art)
    names=[("mario_face",16,16),("hud_x",16,16),("hud_coin",16,16),("hud_star",16,16)]
    names += [("hud_digit_%d"%i,16,16) for i in range(10)]
    names += [("hud_health_%d"%i,32,32) for i in range(1,9)]
    names += [(n,13+i,19-i) for i,n in enumerate(
              ("hud_red_coin_front","hud_red_coin_tilt_right","hud_red_coin_side","hud_red_coin_tilt_left"))]
    hud=[sprite(n,w,h,100+i,i%3==0) for i,(n,w,h) in enumerate(names)]
    (p/"hud.pack").write_bytes(struct.pack("<4sII",b"BMMP",0,len(hud))+b"".join(hud))
    without_power=[data for (n,_,_),data in zip(names,hud) if not n.startswith("hud_health_")]
    (p/"hud-no-power.pack").write_bytes(struct.pack("<4sII",b"BMMP",0,len(without_power))+b"".join(without_power))
    fixture=p/"test.c"
    fixture.write_text(r'''
#include <assert.h>
#include <unistd.h>
#define BANANA_ROM_COLLISION 1
#include UI_SOURCE
static int save_flags,terrain_calls,menu_mode,menu_dirty,present_calls;
static int16_t terrain[]={0};
static uint32_t generated[256*256],shown[SW*SH];
static struct Area area={terrain};
static struct MarioState mario={.area=&area,.marioObj=&area};
struct Area *gCurrentArea=&area;
struct MarioState *gMarioState=&mario;
struct Hud gHudDisplay={.flags=15,.lives=4,.stars=1,.coins=5,.wedges=8};
int gCurrAreaIndex=1,gCurrLevelNum=LEVEL_CASTLE_GROUNDS,gRedCoinsCollected,gGlobalTimer;
static u16 music=SEQ_LEVEL_GRASS;
/* The pinned P0 reference renders every other element as before, with
 * the now-upper-only power meter suppressed. The current renderer has no
 * power visibility hook at all. */
#ifndef CURRENT
int banana_hud_power_visible(void){return 0;}
#endif
int save_file_get_flags(void){return save_flags;}
u16 get_current_background_music(void){return music;}
int banana_bottom_open(int *w,int *h){*w=320;*h=240;return 1;}
int banana_menu_is_open(void){return menu_mode==2;}
int banana_menu_dirty(void){return menu_dirty;}
void banana_menu_draw(uint32_t *p){
    menu_dirty=0;
    if(menu_mode==2)for(int i=0;i<SW*SH;i++)p[i]=0xff0010c0u+(unsigned)(i%23);
    else if(menu_mode==1)for(int y=2;y<19;y++)for(int x=2;x<80;x++)p[y*SW+x]=0xff224488u;
}
void banana_perf_bottom(void){present_calls++;}
const int16_t *banana_rom_map_terrain(int level,int a,size_t *words){
    (void)level;(void)a;terrain_calls++;*words=1;return terrain;
}
uint32_t *banana_map_cached(const int16_t *data,size_t words,int li,int a,float projection[3]){
    assert(data==terrain&&words==1);
    projection[0]=-100;projection[1]=-200;projection[2]=0.06f;
    for(int i=0;i<256*256;i++)generated[i]=0xff000000u|((unsigned)(i*13+li*83+a*151)&0xffffffu);
    return generated;
}
#ifdef CURRENT
int banana_profile_enabled=1;
static unsigned composes,backgrounds,last_dirty,reads,hits;
void banana_profile_ui_compose(int rebuild,unsigned pixels){composes++;backgrounds+=rebuild;last_dirty=pixels;}
void banana_profile_map(int hit){if(hit)hits++;else reads++;}
int banana_menu_overlay_kind(void){return menu_mode;}
static int retained_scanout=1,bottom_closed,panel_lost;
int banana_bottom_resume(void){return retained_scanout;}
void banana_bottom_close(void){bottom_closed++;}
void banana_menu_panel_lost(void){panel_lost++;menu_mode=0;}
uint64_t banana_scale_delta(uint8_t *,int,int,uint32_t,const uint8_t *,int,int,const uint8_t *);
uint64_t banana_bottom_present(const uint8_t *src,int w,int h,const uint8_t *previous){
    return banana_scale_delta((uint8_t*)shown,SW,SH,SW*4,src,w,h,previous);
}
#else
void banana_bottom_present(const uint8_t *src,int w,int h){assert(w==SW&&h==SH);memcpy(shown,src,sizeof shown);}
#endif
static void dump(const uint32_t *p){assert(fwrite(p,sizeof *p,SW*SH,stdout)==SW*SH);}
static void draw(void){draw_frame();dump(U.fb);}
static void present(void){U.last_ms=-1000000;banana_ui_frame();dump(shown);}
int main(int argc,char **argv){
    assert(argc==2);
    load_pack("minimap.pack",0);load_pack("hud.pack",1);
    assert(U.nmaps==7&&U.nhud==26);
#ifdef CURRENT
    assert(U.resident_maps==0);
#endif
    draw();
#ifdef CURRENT
    assert(composes==1&&backgrounds==1&&last_dirty==SW*SH&&reads==1);
#endif
    draw();
#ifdef CURRENT
    assert(composes==1&&backgrounds==1&&reads==1&&hits>0);
#endif
    mario.pos[0]=1000;mario.pos[2]=-500;mario.faceAngle[1]=5000;draw();
#ifdef CURRENT
    assert(composes==2&&backgrounds==1&&last_dirty<SW*SH/2);
#endif
    /* Disappearing/reappearing sprites, clipping and arbitrary alpha overlap. */
    for(int i=0;i<40;i++){
        mario.pos[0]=(float)((i*913)%20000-10000);
        mario.pos[2]=(float)((i*1733)%20000-10000);
        mario.faceAngle[1]=(s16)(i*3901);
        gHudDisplay.flags=(i%7)?15:0;
        gHudDisplay.lives=i%2?4:23;gHudDisplay.stars=i*13;gHudDisplay.coins=i*29;
        gHudDisplay.wedges=i%9;
        gRedCoinsCollected=i%9;gGlobalTimer=i*2;
        music=i%3==0?SEQ_LEVEL_GRASS:i%3==1?SEQ_LEVEL_INSIDE_CASTLE:SEQ_EVENT_CUTSCENE_INTRO;
        draw();
    }
    /* Map variant and actual-area changes, including missing art fallback. */
    save_flags=1;draw();
    save_flags=0;gCurrLevelNum=LEVEL_CASTLE;gCurrAreaIndex=1;draw();
    gCurrAreaIndex=2;draw();gCurrLevelNum=LEVEL_BOB;gCurrAreaIndex=1;draw();
    gCurrAreaIndex=2;draw();gCurrLevelNum=LEVEL_SL;gCurrAreaIndex=1;draw();
    gCurrLevelNum=LEVEL_CASTLE_GROUNDS;gCurrAreaIndex=1;draw();
    gCurrLevelNum=LEVEL_CASTLE;gCurrAreaIndex=3;draw();draw();
    gCurrentArea=NULL;draw();gCurrentArea=&area;draw();
    gMarioState=NULL;draw();gMarioState=&mario;draw();
    music=0xffff;draw();
    /* Menu output must never become the retained game background. */
    U.state=1;U.presented=0;
    menu_mode=0;menu_dirty=1;present();
    int before=present_calls;present();assert(present_calls==before);
    menu_mode=2;menu_dirty=1;present();before=present_calls;present();assert(present_calls==before);
    menu_mode=0;menu_dirty=1;present();
    menu_mode=1;menu_dirty=1;present();present();
    menu_mode=0;menu_dirty=1;present();
#ifdef CURRENT
    /* Wake without visual changes must force a full submission; keep
     * existing packs, and repaint after losing/reopening the lower scanout. */
    U.assets_loaded=1;int calls=present_calls;struct bmap *maps=U.maps;
    banana_ui_resume();assert(U.state==1&&!U.presented);
    U.last_ms=-1000000;banana_ui_frame();assert(present_calls==calls+1&&U.maps==maps);
    retained_scanout=0;banana_ui_resume();assert(U.state==0&&!U.presented);
    U.last_ms=-1000000;banana_ui_frame();assert(U.state==1&&U.maps==maps);
    assert(!panel_lost&&!bottom_closed);
    /* Exact four-map LRU. Touch the first, evict the second, revisit. */
    load_pack("minimap.pack",0);assert(!U.resident_maps);
    assert(find_map(13,0)&&find_map(13,1)&&find_map(3,0)&&find_map(3,1));
    assert(U.resident_maps==4);
    assert(find_map(13,0)&&find_map(6,0));
    assert(U.resident_maps==4&&U.maps[0].px&&!U.maps[1].px);
    assert(find_map(13,1)&&U.resident_maps==4);
    struct bmap *retained=U.maps;
    load_pack("truncated.pack",0);assert(U.maps==retained&&U.resident_maps==4);
    load_pack("late.pack",0);assert(!U.resident_maps);
    assert(!truncate("late.pack",12));assert(!find_map(13,0)&&!U.resident_maps);
    assert(!find_map(13,0)&&U.maps[0].unreadable);
    gCurrLevelNum=LEVEL_CASTLE_GROUNDS;gCurrAreaIndex=1;save_flags=0;
    draw_frame();assert(U.art_source==2);
    /* Every real illustrated map: exact bytes, bounded resident storage. */
    load_pack(argv[1],0);assert(U.nmaps==47&&U.nspr==59&&!U.resident_maps);
    FILE *f=fopen(argv[1],"rb");assert(f);static uint32_t expected[256*256];
    for(int i=0;i<U.nmaps;i++){
        struct bmap *m=&U.maps[i];
        assert(find_map(m->level,m->area)==m&&m->px&&U.resident_maps<=4);
        assert(!fseek(f,m->offset,SEEK_SET)&&fread(expected,4,256*256,f)==256*256);
        assert(!memcmp(expected,m->px,sizeof expected));
    }
    fclose(f);banana_ui_shutdown();banana_ui_shutdown();
    assert(bottom_closed==2&&!U.art_file&&!U.maps&&!U.hud&&!U.assets_loaded);
    /* Readiness depends only on actual lower HUD sprites, not health. */
    assert(!rename("hud-no-power.pack","hud.pack"));
    U.state=0;U.bottom_attempts=0;U.bottom_retry_at=0;
    banana_ui_frame();assert(U.nhud==18&&banana_ui_active());
    banana_ui_shutdown();
#else
    (void)argv;
#endif
    return 0;
}
''')
    flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
    results=[]
    for is_current,source in ((False,baseline),(True,current)):
        out=p/("p1" if is_current else "p0")
        args=["cc","-std=gnu11","-O2","-Wall","-Wextra","-Werror","-I"+str(p),
              "-I"+str(ROOT/"src"),'-DUI_SOURCE="'+str(source)+'"',str(fixture)]
        if is_current:args+=["-DCURRENT",str(ROOT/"src/banana_blit.c")]
        subprocess.run(args+["-o",str(out),*flags,"-lm"],check=True)
        with (p/(out.name+".rgba")).open("wb") as stream:
            subprocess.run([str(out),str(ROOT/"minimap.pack")],cwd=p,stdout=stream,check=True)
        results.append(p/(out.name+".rgba"))
    size=results[0].stat().st_size
    assert size==results[1].stat().st_size and size%(320*240*4)==0
    with results[0].open("rb") as a,results[1].open("rb") as b:
        for index in range(size//(320*240*4)):
            assert a.read(320*240*4)==b.read(320*240*4),("pixel regression",index)
    print("PASS:",size//(320*240*4),"exact lower-screen frames versus P0 with power excluded; static no-op, menu isolation, 47 map reads and four-slot LRU")
