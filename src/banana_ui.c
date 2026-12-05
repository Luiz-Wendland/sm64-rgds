// Second screen for Super Mario 64 (sm64ex-alo) on the Anbernic RG DS under bananaOS.
// The bottom panel shows the level map with Mario and his heading, and the HUD (lives, coins, stars, red coins) and the
// name of the music, in the layout of the Nintendo 3DS port "Ultimate" (Epic0522/Super-Mario-64-3ds-port---Ultimate), whose
// original pictures can be loaded from an authorized local minimap.pack; otherwise
// the lower map is generated from the user's restored ROM collision data.
// The US ROM supplies Mario's face and the fallback HUD. GPL-3.0-or-later
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "sm64.h"
#include "types.h"
#include "seq_ids.h"
#include "level_table.h"
#include "game/area.h"
#include "game/level_update.h"
#include "game/ingame_menu.h"
#include "game/save_file.h"
#include "game/game_init.h"
#include "audio/external.h"
#include "banana_menu.h"

int banana_bottom_open(int *w, int *h);
int banana_bottom_resume(void);
void banana_bottom_close(void);
uint64_t banana_bottom_present(const uint8_t *rgba, int w, int h, const uint8_t *previous);

#define SW 320
#define SH 240
#define MAP_X 40 // 320 - 240 = 80, the map sits in the middle
#define MAP_SIZE 240
#define MAP_OFFSET 8192.0f
#define MAP_PIXELS (256u * 256u)
#define MAP_BYTES (MAP_PIXELS * sizeof(uint32_t))
#define ART_CACHE_SLOTS 4
#define DRAW_CAP 32

uint32_t *banana_map_cached(const int16_t *,size_t,int,int,float [3]);
#ifdef BANANA_ROM_COLLISION
const int16_t *banana_rom_map_terrain(int,int,size_t *);
#endif

struct bsprite { char name[33]; int w, h; uint32_t *px; int opaque; };
struct bmap {
    int level, area;
    uint32_t color;
    uint32_t *px;
    long offset;
    uint64_t age;
    int unreadable;
};
enum DrawKind { DRAW_SPRITE, DRAW_SCALED, DRAW_LINE };
struct Draw {
    enum DrawKind kind;
    const struct bsprite *sprite;
    int x,y,x1,y1;
};
struct Scene { unsigned count; struct Draw draw[DRAW_CAP]; };
struct Dirty { int lo[SH],hi[SH]; unsigned pixels; };


static struct {
    int state; // 0 = not tried/recovering, 1 = running, -1 = off
    int assets_loaded;
    struct bmap *maps; int nmaps;
    FILE *art_file;
    unsigned resident_maps;
    uint64_t map_clock;
    struct bsprite *spr; int nspr;
    struct bsprite *hud; int nhud,hud_ready;
    struct bmap generated;
    int map_level,map_area,map_attempted,map_valid;
    float projection[3];
    uint32_t fb[SW * SH];         /* retained gameplay composition */
    uint32_t background[SW * SH]; /* immutable until map/area changes */
    uint32_t overlay[SW * SH];    /* red menu / touch fallback only */
    uint32_t last[SW * SH];       /* last submitted source image */
    struct Scene scene;
    struct Dirty dirty;
    int base_valid,scene_valid,base_source,base_level,base_area;
    const struct bmap *base_map;
    int clipping,presented,last_overlay;
    int art_seen,art_level,art_area,art_source;
    int music_seen,music_seq;
    unsigned bottom_attempts;
    long bottom_retry_at;
    long last_ms;
} U;

static struct bsprite *spr_find(const char *name)
{
    /* Keep the HUD from the ROM-local pack. The optional original
     * artwork pack provides the illustrated maps and music bitmaps. */
    if (!strncmp(name,"music_",6)) {
        for (int i=0;i<U.nspr;i++) if (!strcmp(U.spr[i].name,name)) return &U.spr[i];
        return NULL;
    }
    for (int i = 0; i < U.nhud; i++) if (!strcmp(U.hud[i].name, name)) return &U.hud[i];
    return NULL;
}

static long now_ms(void)
{
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000L + t.tv_nsec / 1000000L;
}

static void free_sprites(struct bsprite *sprites,unsigned n)
{
    if(sprites)for(unsigned i=0;i<n;i++)free(sprites[i].px);
    free(sprites);
}

/* A successful replacement owns its file and pixels. A malformed new pack
 * cannot invalidate an existing one. Keep only the illustrated index here. */
static void release_artwork(void)
{
    if(U.art_file)fclose(U.art_file);
    for(int i=0;i<U.nmaps;i++)free(U.maps[i].px);
    free(U.maps);free_sprites(U.spr,U.nspr);
    U.art_file=NULL;U.maps=NULL;U.nmaps=0;U.spr=NULL;U.nspr=0;
    U.resident_maps=0;U.map_clock=0;
    U.base_valid=U.scene_valid=0;U.base_map=NULL;
    U.art_seen=U.music_seen=0;
}
static int file_extent(FILE *f,long *size)
{
    if(fseek(f,0,SEEK_END))return 0;
    *size=ftell(f);
    return *size>=12&&!fseek(f,0,SEEK_SET);
}
static int has_extent(FILE *f,long size,size_t bytes)
{
    long pos=ftell(f);
    return pos>=0&&pos<=size&&(uint64_t)(size-pos)>=bytes;
}
static void load_pack(const char *path, int local_hud)
{
    FILE *f=fopen(path,"rb");
    if(!f){fprintf(stderr,"BANANA-UI: no %s\n",path);return;}
    uint32_t nm=0,ns=0;
    struct bmap *maps=NULL;
    struct bsprite *sprites=NULL;
    long size;
    uint8_t hd[12];
    if(!file_extent(f,&size)||fread(hd,1,12,f)!=12||memcmp(hd,"BMMP",4))goto invalid;
    memcpy(&nm,hd+4,4);memcpy(&ns,hd+8,4);
    if(nm>128||ns>256||(local_hud&&nm))goto invalid;
    maps=nm?calloc(nm,sizeof *maps):NULL;
    sprites=ns?calloc(ns,sizeof *sprites):NULL;
    if((nm&&!maps)||(ns&&!sprites))goto invalid;
    for(uint32_t i=0;i<nm;i++){
        uint8_t h[6];
        if(fread(h,1,sizeof h,f)!=sizeof h||!has_extent(f,size,MAP_BYTES))goto invalid;
        maps[i].level=h[0];maps[i].area=h[1];memcpy(&maps[i].color,h+2,4);
        maps[i].offset=ftell(f);
        if(maps[i].offset<0||fseek(f,(long)MAP_BYTES,SEEK_CUR))goto invalid;
    }
    for(uint32_t i=0;i<ns;i++){
        uint8_t h[36];uint16_t w,height;
        if(fread(h,1,sizeof h,f)!=sizeof h)goto invalid;
        memcpy(sprites[i].name,h,32);
        memcpy(&w,h+32,2);memcpy(&height,h+34,2);
        if(!w||w>SW||!height||height>SH)goto invalid;
        size_t count=(size_t)w*height;
        if(!has_extent(f,size,count*4))goto invalid;
        sprites[i].w=w;sprites[i].h=height;sprites[i].px=malloc(count*4);
        if(!sprites[i].px||fread(sprites[i].px,4,count,f)!=count)goto invalid;
        sprites[i].opaque=1;
        for(size_t j=0;j<count;j++)if((sprites[i].px[j]>>24)!=255){sprites[i].opaque=0;break;}
    }
    /* Keep the original format; a valid original pack has no trailing data.
     * Do not reject previously tolerated trailing bytes in custom packs. */
    U.scene_valid=0;
    if(local_hud){
        fclose(f);free_sprites(U.hud,U.nhud);U.hud=sprites;U.nhud=ns;
    }else{
        release_artwork();U.maps=maps;U.nmaps=nm;U.spr=sprites;U.nspr=ns;U.art_file=f;
    }
    fprintf(stderr,"BANANA-UI: %s: %u maps, %u sprites%s\n",path,nm,ns,local_hud?"":" (indexed, 4-map LRU)");
    return;
invalid:
    fclose(f);free(maps);free_sprites(sprites,ns);
    fprintf(stderr,"BANANA-UI: invalid pack %s\n",path);
}
// pixels are bytes R,G,B,A. Keep the original straight-alpha integer math.
static inline void blend_pixel(uint32_t *dst,uint32_t px)
{
    uint32_t a=px>>24;
    if(!a)return;
    if(a==255){*dst=px;return;}
    uint32_t d=*dst;
    uint32_t r=((px&255)*a+(d&255)*(255-a))/255;
    uint32_t g=(((px>>8)&255)*a+((d>>8)&255)*(255-a))/255;
    uint32_t b=(((px>>16)&255)*a+((d>>16)&255)*(255-a))/255;
    *dst=0xFF000000u|(b<<16)|(g<<8)|r;
}
static inline void put(int x,int y,uint32_t px)
{
    if((unsigned)x>=SW||(unsigned)y>=SH)return;
    if(U.clipping&&(x<U.dirty.lo[y]||x>=U.dirty.hi[y]))return;
    blend_pixel(&U.fb[y*SW+x],px);
}
static int imax(int a,int b){return a>b?a:b;}
static int imin(int a,int b){return a<b?a:b;}
static void blit(const struct bsprite *s,int x,int y)
{
    if(!s)return;
    int y0=imax(0,y),y1=imin(SH,y+s->h);
    for(int row=y0;row<y1;row++){
        int x0=imax(0,x),x1=imin(SW,x+s->w);
        if(U.clipping){x0=imax(x0,U.dirty.lo[row]);x1=imin(x1,U.dirty.hi[row]);}
        if(x0>=x1)continue;
        uint32_t *dst=U.fb+row*SW+x0;
        const uint32_t *src=s->px+(row-y)*s->w+x0-x;
        if(s->opaque)memcpy(dst,src,(size_t)(x1-x0)*4);
        else for(int i=0;i<x1-x0;i++)blend_pixel(dst+i,src[i]);
    }
}
static void blit_scaled16(const struct bsprite *s,int x,int y)
{
    if(!s)return;
    for(int row=imax(0,y);row<imin(SH,y+16);row++){
        int x0=imax(0,x),x1=imin(SW,x+16);
        if(U.clipping){x0=imax(x0,U.dirty.lo[row]);x1=imin(x1,U.dirty.hi[row]);}
        const uint32_t *src=s->px+((row-y)*s->h/16)*s->w;
        for(int col=x0;col<x1;col++)blend_pixel(U.fb+row*SW+col,src[(col-x)*s->w/16]);
    }
}
static void blit_map(const struct bmap *m)
{
    for (int y = 0; y < MAP_SIZE; y++)
        for (int x = 0; x < MAP_SIZE; x++)
            put(MAP_X + x, y, m->px[(y * 256 / MAP_SIZE) * 256 + (x * 256 / MAP_SIZE)]);
}

static void line(int x0, int y0, int x1, int y1, uint32_t c)
{
    int n = (int)fmaxf(fabsf((float)(x1 - x0)), fabsf((float)(y1 - y0)));
    for (int i = 0; i <= n; i++) {
        float t = n ? (float)i / n : 0;
        int x = (int)(x0 + (x1 - x0) * t), y = (int)(y0 + (y1 - y0) * t);
        put(x, y, c); put(x + 1, y, c);
    }
}

#define RGBA(r, g, b) (0xFF000000u | ((b) << 16) | ((g) << 8) | (r))

static int level_index_for(s16 lvl, int *area)
{
    switch (lvl) {
        case LEVEL_BBH: return 1;
        case LEVEL_CCM: return 2;
        case LEVEL_CASTLE: return 3;
        case LEVEL_HMC: return 4;
        case LEVEL_SSL: return 5;
        case LEVEL_BOB: return 6;
        case LEVEL_SL: return 7;
        case LEVEL_WDW: return 8;
        case LEVEL_JRB: return 9;
        case LEVEL_THI: return 10;
        case LEVEL_TTC: return 11;
        case LEVEL_RR: return 12;
        case LEVEL_CASTLE_GROUNDS:
            if (save_file_get_flags() & SAVE_FLAG_MOAT_DRAINED) *area = 1; // drained moat is a save flag, not an area
            return 13;
        case LEVEL_BITDW: return 14;
        case LEVEL_VCUTM: return 15;
        case LEVEL_BITFS: return 16;
        case LEVEL_SA: return 17;
        case LEVEL_BITS: return 18;
        case LEVEL_LLL: return 19;
        case LEVEL_DDD: return 20;
        case LEVEL_WF: return 21;
        case LEVEL_CASTLE_COURTYARD: return 22;
        case LEVEL_PSS: return 23;
        case LEVEL_COTMC: return 24;
        case LEVEL_TOTWC: return 25;
        case LEVEL_BOWSER_1: return 26;
        case LEVEL_WMOTR: return 27;
        case LEVEL_BOWSER_2: return 28;
        case LEVEL_BOWSER_3: return 29;
        case LEVEL_TTM: return 30;
        default: return -1;
    }
}

static const struct bmap *find_map(int level,int area)
{
    struct bmap *m=NULL;
    for(int i=0;i<U.nmaps;i++)if(U.maps[i].level==level&&U.maps[i].area==area){m=&U.maps[i];break;}
    if(!m||m->unreadable||!U.art_file)return NULL;
    m->age=++U.map_clock;
    if(m->px){
        if(banana_profile_enabled)banana_profile_map(1);
        return m;
    }
    uint32_t *pixels=NULL;
    if(U.resident_maps>=ART_CACHE_SLOTS){
        struct bmap *victim=NULL;
        for(int i=0;i<U.nmaps;i++)if(U.maps[i].px&&(!victim||U.maps[i].age<victim->age))victim=&U.maps[i];
        if(victim){pixels=victim->px;victim->px=NULL;U.resident_maps--;}
    }
    if(!pixels)pixels=malloc(MAP_BYTES);
    if(!pixels||fseek(U.art_file,m->offset,SEEK_SET)||fread(pixels,4,MAP_PIXELS,U.art_file)!=MAP_PIXELS){
        free(pixels);m->unreadable=1;clearerr(U.art_file);
        fprintf(stderr,"BANANA-UI: map read failed level=%d area=%d; using terrain fallback\n",level,area+1);
        return NULL;
    }
    m->px=pixels;U.resident_maps++;
    if(banana_profile_enabled)banana_profile_map(0);
    return m;
}

/* Reuse bounded session maps on area changes. Never scan the ROM here. */
static const struct bmap *generated_map(int li,int area)
{
#ifdef BANANA_ROM_COLLISION
    if(!U.map_attempted||U.map_level!=li||U.map_area!=area){
        U.map_attempted=1;U.map_level=li;U.map_area=area;U.map_valid=0;
        size_t words=0;const int16_t *data=banana_rom_map_terrain(li,area,&words);
        uint32_t *pixels=data?banana_map_cached(data,words,li,area,U.projection):NULL;
        if(pixels){
            U.generated=(struct bmap){.level=li,.area=area,.color=0x17252b,.px=pixels};U.map_valid=1;
            fprintf(stderr,"BANANA-UI: terrain minimap ready level=%d area=%d (%zu words)\n",li,area+1,words);
        }else fprintf(stderr,"BANANA-UI: no terrain minimap for level=%d area=%d\n",li,area+1);
    }
    return U.map_valid?&U.generated:NULL;
#else
    (void)li;(void)area;return NULL;
#endif
}

/* A fixed-size display list preserves the original painter order. A scene
 * contains only values that actually affect pixels, not raw game state.
 * Missing sprites emit no commands. */
static void append_draw(struct Scene *s,struct Draw d)
{
    /* Maximum scene: 2 marker + 5 lives + 8 reds
     * + 5 stars + 5 coins + 1 banner = 26 commands. */
    if(s->count<DRAW_CAP)s->draw[s->count++]=d;
}
static void queue_sprite(struct Scene *s,const struct bsprite *sprite,int x,int y)
{
    if(sprite)append_draw(s,(struct Draw){DRAW_SPRITE,sprite,x,y,0,0});
}
static void queue_bl(struct Scene *s,const struct bsprite *sprite,int x,int bottom)
{
    if(sprite)queue_sprite(s,sprite,x,SH-bottom-sprite->h);
}
static void queue_number(struct Scene *s,int value,int x,int y)
{
    char n[8],name[16];
    if(value<0)value=0;
    if(value>999)value=999;
    snprintf(n,sizeof n,"%d",value);
    for(char *p=n;*p;p++,x+=12){
        snprintf(name,sizeof name,"hud_digit_%c",*p);queue_sprite(s,spr_find(name),x,y);
    }
}
static void queue_counter(struct Scene *s,const char *icon,int value,int right,int y)
{
    int digits=value>=100?3:value>=10?2:1;
    int dx=right-16-(digits-1)*12,xx=dx-14,ix=xx-16;
    queue_sprite(s,spr_find(icon),ix,y);queue_sprite(s,spr_find("hud_x"),xx,y);
    queue_number(s,value,dx,y);
}
static int same_draw(const struct Draw *a,const struct Draw *b)
{
    return a->kind==b->kind&&a->sprite==b->sprite&&a->x==b->x&&a->y==b->y&&a->x1==b->x1&&a->y1==b->y1;
}
static void clear_dirty(void)
{
    U.dirty.pixels=0;
    for(int y=0;y<SH;y++){U.dirty.lo[y]=SW;U.dirty.hi[y]=0;}
}
static void dirty_rect(int x0,int y0,int x1,int y1)
{
    x0=imax(0,x0);x1=imin(SW,x1);
    if(x0>=x1)return;
    for(int y=imax(0,y0);y<imin(SH,y1);y++){
        U.dirty.lo[y]=imin(U.dirty.lo[y],x0);
        U.dirty.hi[y]=imax(U.dirty.hi[y],x1);
    }
}
static void dirty_draw(const struct Draw *d)
{
    if(d->kind==DRAW_LINE)
        dirty_rect(imin(d->x,d->x1),imin(d->y,d->y1),imax(d->x,d->x1)+2,imax(d->y,d->y1)+1);
    else if(d->kind==DRAW_SCALED)dirty_rect(d->x,d->y,d->x+16,d->y+16);
    else dirty_rect(d->x,d->y,d->x+d->sprite->w,d->y+d->sprite->h);
}
static void paint_draw(const struct Draw *d)
{
    if(d->kind==DRAW_LINE)line(d->x,d->y,d->x1,d->y1,RGBA(255,255,255));
    else if(d->kind==DRAW_SCALED)blit_scaled16(d->sprite,d->x,d->y);
    else blit(d->sprite,d->x,d->y);
}

static const struct { int seq; const char *name; int w; } MUSIC[] = {
    { SEQ_SOUND_PLAYER, "music_silence", 64 }, { SEQ_EVENT_CUTSCENE_COLLECT_STAR, "music_victory", 128 },
    { SEQ_MENU_TITLE_SCREEN, "music_title_theme", 128 }, { SEQ_LEVEL_GRASS, "music_main_theme", 256 },
    { SEQ_LEVEL_INSIDE_CASTLE, "music_inside_castle", 256 }, { SEQ_LEVEL_WATER, "music_dire_dire_docks", 128 },
    { SEQ_LEVEL_HOT, "music_lethal_lava_land", 128 }, { SEQ_LEVEL_BOSS_KOOPA, "music_bowser_battle", 128 },
    { SEQ_LEVEL_SNOW, "music_snow_mountain", 128 }, { SEQ_LEVEL_SLIDE, "music_slider", 64 },
    { SEQ_LEVEL_SPOOKY, "music_haunted_house", 128 }, { SEQ_EVENT_PIRANHA_PLANT, "music_piranha_lullaby", 256 },
    { SEQ_LEVEL_UNDERGROUND, "music_hazy_maze_cave", 128 }, { SEQ_MENU_STAR_SELECT, "music_star_select", 128 },
    { SEQ_EVENT_POWERUP, "music_powerful_mario", 128 }, { SEQ_EVENT_METAL_CAP, "music_metal_mario", 128 },
    { SEQ_EVENT_KOOPA_MESSAGE, "music_koopa_message", 128 }, { SEQ_LEVEL_KOOPA_ROAD, "music_koopas_road", 128 },
    { SEQ_EVENT_HIGH_SCORE, "music_high_score", 128 }, { SEQ_EVENT_MERRY_GO_ROUND, "music_merry_go_round", 128 },
    { SEQ_EVENT_RACE, "music_race_fanfare", 128 }, { SEQ_EVENT_CUTSCENE_STAR_SPAWN, "music_star_spawn", 128 },
    { SEQ_EVENT_BOSS, "music_boss_battle", 128 }, { SEQ_EVENT_CUTSCENE_COLLECT_KEY, "music_key_clear", 128 },
    { SEQ_EVENT_ENDLESS_STAIRS, "music_endless_stairs", 128 }, { SEQ_LEVEL_BOSS_KOOPA_FINAL, "music_final_bowser", 128 },
    { SEQ_EVENT_CUTSCENE_CREDITS, "music_staff_roll", 128 }, { SEQ_EVENT_SOLVE_PUZZLE, "music_puzzle_solved", 128 },
    { SEQ_EVENT_TOAD_MESSAGE, "music_toad_message", 128 }, { SEQ_EVENT_PEACH_MESSAGE, "music_peach_message", 128 },
    { SEQ_EVENT_CUTSCENE_INTRO, "music_opening", 128 }, { SEQ_EVENT_CUTSCENE_VICTORY, "music_victory", 128 },
    { SEQ_EVENT_CUTSCENE_ENDING, "music_ending", 128 }, { SEQ_MENU_FILE_SELECT, "music_file_select", 128 },
    { SEQ_EVENT_CUTSCENE_LAKITU, "music_lakitu", 128 },
};

static int draw_frame(void)
{
    struct Scene next={0};
    int actual_area=gCurrAreaIndex>0?gCurrAreaIndex-1:0,area=actual_area;
    int li=level_index_for(gCurrLevelNum,&area);
    const struct bmap *m=(li>=0&&gCurrentArea)?find_map(li,area):NULL;
    if(li>=0&&gCurrentArea&&gCurrentArea->terrainData&&!m)m=generated_map(li,actual_area);
    int source=m?(m==&U.generated?2:1):0;
    if(!U.art_seen||U.art_level!=li||U.art_area!=area||U.art_source!=source){
        U.art_seen=1;U.art_level=li;U.art_area=area;U.art_source=source;
        if(li>=0&&gCurrentArea)
            fprintf(stderr,"BANANA-UI: map level=%d area=%d source=%s\n",li,area+1,
                    source==1?"minimap.pack":source==2?"terrain":"none");
    }
    /* For generated maps the descriptor address is reused. The real
     * collision area, not the drained-moat artwork variant, is its key. */
    int base_area=source==2?actual_area:area;
    int rebuild=!U.base_valid||U.base_source!=source||U.base_level!=li||
                U.base_area!=base_area||U.base_map!=m;
    if(rebuild){
        uint32_t bg=RGBA(17,24,33);
        if(m){uint32_t c=m->color;bg=RGBA((c>>16)&255,(c>>8)&255,c&255);}
        U.clipping=0;
        for(int i=0;i<SW*SH;i++)U.fb[i]=bg;
        if(m)blit_map(m);
        memcpy(U.background,U.fb,sizeof U.background);
        U.base_valid=1;U.base_source=source;U.base_level=li;U.base_area=base_area;U.base_map=m;
    }

    if(m&&gMarioState&&gMarioState->area==gCurrentArea&&gMarioState->marioObj){
        float fx,fy;
        if(m==&U.generated){
            fx=(gMarioState->pos[0]-U.projection[0])*U.projection[2]*(MAP_SIZE/256.0f);
            fy=(gMarioState->pos[2]-U.projection[1])*U.projection[2]*(MAP_SIZE/256.0f);
        }else{
            fx=(gMarioState->pos[0]+MAP_OFFSET)*(MAP_SIZE/(2*MAP_OFFSET));
            fy=(gMarioState->pos[2]+MAP_OFFSET)*(MAP_SIZE/(2*MAP_OFFSET));
        }
        fx=fminf(MAP_SIZE-1.0f,fmaxf(0.0f,fx));fy=fminf(MAP_SIZE-1.0f,fmaxf(0.0f,fy));
        float a = (float)gMarioState->faceAngle[1] * (6.2831853f / 65536.0f);
        int cx = MAP_X + (int)fx, cy = (int)fy;
        append_draw(&next,(struct Draw){DRAW_LINE,NULL,cx,cy,cx+(int)(sinf(a)*13),cy+(int)(cosf(a)*13)});
        const struct bsprite *head=spr_find("mario_face");
        if(head)queue_sprite(&next,head,cx-head->w/2,cy-head->h/2);
    }

    s16 flags = gHudDisplay.flags;
    if (flags != HUD_DISPLAY_NONE) {
        if (flags & HUD_DISPLAY_FLAG_LIVES) {
            queue_bl(&next,spr_find("mario_face"),8,218);
            queue_bl(&next,spr_find("hud_x"),24,218);
            queue_number(&next,gHudDisplay.lives,40,SH-218-16);
        }
        static const char *rc[4] = { "hud_red_coin_front", "hud_red_coin_tilt_right", "hud_red_coin_side", "hud_red_coin_tilt_left" };
        int reds = gRedCoinsCollected; if (reds > 8) reds = 8;
        for (int i = 0; i < reds; i++) {
            const struct bsprite *s = spr_find(rc[(gGlobalTimer & 6) >> 1]);
            if(s)append_draw(&next,(struct Draw){DRAW_SCALED,s,8+i*17,SH-3-16,0,0});
        }
        if(flags&HUD_DISPLAY_FLAG_STAR_COUNT)queue_counter(&next,"hud_star",gHudDisplay.stars,316,SH-218-16);
        if(flags&HUD_DISPLAY_FLAG_COIN_COUNT)queue_counter(&next,"hud_coin",gHudDisplay.coins,316,SH-198-16);
    }

    u16 seqArgs=get_current_background_music();
    int seq=seqArgs==0xFFFF?-1:(seqArgs&0x7F);
    const struct bsprite *banner=NULL;
    const char *banner_name=NULL;
    for(unsigned i=0;seq>=0&&i<sizeof MUSIC/sizeof MUSIC[0];i++){
        if(MUSIC[i].seq==seq){banner_name=MUSIC[i].name;banner=spr_find(banner_name);break;}
    }
    /* Original bitmap, dimensions, alpha and typography; no generic text
     * substitute when the corresponding artwork is not installed. */
    if(banner)queue_sprite(&next,banner,SW-4-banner->w,SH-3-banner->h);
    if(!U.music_seen||U.music_seq!=seq){
        U.music_seen=1;U.music_seq=seq;
        if(banner_name)fprintf(stderr,"BANANA-UI: music %s source=%s\n",
            banner_name,banner?"minimap.pack":"none");
    }

    /* Restore exactly the union of old/new changed draw bounds, then replay
     * every overlapping command in the original painter order. Row spans
     * intentionally include intervening pixels; this handles arbitrary
     * overlap, alpha, disappearing HUD elements and moving marker trails. */
    clear_dirty();
    if(rebuild||!U.scene_valid)dirty_rect(0,0,SW,SH);
    else{
        unsigned count=next.count>U.scene.count?next.count:U.scene.count;
        for(unsigned i=0;i<count;i++){
            int old=i<U.scene.count,now=i<next.count;
            if(old&&now&&same_draw(&U.scene.draw[i],&next.draw[i]))continue;
            if(old)dirty_draw(&U.scene.draw[i]);
            if(now)dirty_draw(&next.draw[i]);
        }
    }
    for(int y=0;y<SH;y++)if(U.dirty.lo[y]<U.dirty.hi[y]){
        int x=U.dirty.lo[y],n=U.dirty.hi[y]-x;
        memcpy(U.fb+y*SW+x,U.background+y*SW+x,(size_t)n*4);
        U.dirty.pixels+=(unsigned)n;
    }
    U.scene=next;U.scene_valid=1;
    if(!U.dirty.pixels)return 0;
    U.clipping=1;
    for(unsigned i=0;i<next.count;i++)paint_draw(&next.draw[i]);
    U.clipping=0;
    if(banana_profile_enabled)banana_profile_ui_compose(rebuild,U.dirty.pixels);
    return 1;
}

int banana_ui_available(void) { return U.state == 1; }
int banana_ui_active(void) { return U.state == 1 && U.hud_ready; }

void banana_ui_resume(void)
{
    const char *e=getenv("BANANA_SECOND");
    if(e&&*e=='0')return;
    U.presented=0;U.bottom_attempts=0;U.bottom_retry_at=0;U.last_ms=0;
    if(U.state==1&&banana_bottom_resume())return;
    U.state=0;
}
void banana_ui_shutdown(void)
{
    banana_bottom_close();
    release_artwork();free_sprites(U.hud,U.nhud);U.hud=NULL;U.nhud=0;
    U.hud_ready=0;U.assets_loaded=0;U.state=-1;U.presented=0;
}
void banana_ui_frame(void)
{
    if (U.state < 0) return;
    if (U.state == 0) {
        const char *e = getenv("BANANA_SECOND");
        int w, h;
        if(e&&*e=='0'){U.state=-1;return;}
        long now=now_ms();
        if(U.bottom_attempts&&now<U.bottom_retry_at)return;
        if(!banana_bottom_open(&w,&h)){
            U.bottom_attempts++;U.bottom_retry_at=now+500;
            if(U.bottom_attempts>=3){
                U.state=-1;
                banana_menu_panel_lost();
                fprintf(stderr,"BANANA-UI: bottom panel unavailable after 3 attempts; keeping upper HUD\n");
            }
            return;
        }
        if(!U.assets_loaded){
        const char *pack = getenv("SM64_MINIMAP_PACK");
        load_pack(pack && *pack ? pack : "minimap.pack", 0);
        fprintf(stderr,"BANANA-UI: artwork=%s; HUD=local ROM\n",
                U.nmaps||U.nspr?"optional minimap.pack":"terrain fallback");
        load_pack("hud.pack", 1);
        /* Never hide the upper HUD merely because a partial pack opened. */
        /* Legacy hud.pack still contains the eight health images so the
         * ROM reconstruction contract and cache remain unchanged. They
         * are not needed for the lower HUD to own its counters. */
        U.hud_ready=U.nhud>=18&&spr_find("mario_face")&&spr_find("hud_x")&&
                    spr_find("hud_coin")&&spr_find("hud_star");
        for(int i=0;i<10;i++){char name[20];snprintf(name,sizeof name,"hud_digit_%d",i);if(!spr_find(name))U.hud_ready=0;}
        static const char *const reds[]={"hud_red_coin_front","hud_red_coin_tilt_right","hud_red_coin_side","hud_red_coin_tilt_left"};
        for(unsigned i=0;i<sizeof reds/sizeof reds[0];i++)if(!spr_find(reds[i]))U.hud_ready=0;
        if(!U.hud_ready)fprintf(stderr,"BANANA-UI: incomplete local HUD; keeping upper HUD enabled\n");
        U.assets_loaded=1;
        }
        U.presented=0;
        U.state = 1;
    }
    int overlay=banana_menu_overlay_kind(),menu_dirty=banana_menu_dirty();
    int overlay_changed=!U.presented||overlay!=U.last_overlay;
    if(overlay==2&&!menu_dirty&&!overlay_changed)return;
    long t=now_ms();
    if(!menu_dirty&&!overlay_changed&&t-U.last_ms<33)return;
    U.last_ms=t;
    int changed=overlay==2?0:draw_frame();
    if(!changed&&!menu_dirty&&!overlay_changed)return;
    uint32_t *output=U.fb;
    if(overlay){
        output=U.overlay;
        if(overlay==1)memcpy(output,U.fb,sizeof U.fb);
    }
    banana_menu_draw(output);
    uint64_t bytes=banana_bottom_present((const uint8_t *)output,SW,SH,
                    U.presented?(const uint8_t *)U.last:NULL);
    memcpy(U.last,output,sizeof U.last);
    U.presented=1;U.last_overlay=overlay;
    if(bytes)banana_perf_bottom();
}
