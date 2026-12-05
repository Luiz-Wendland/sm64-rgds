// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef BANANA_SETTINGS_H
#define BANANA_SETTINGS_H
#include <string.h>
enum { BANANA_ORIGINAL, BANANA_RECOMMENDED, BANANA_CUSTOM };
enum { BANANA_OVERLAY_OFF, BANANA_OVERLAY_SIMPLE, BANANA_OVERLAY_DETAILED };
enum { BANANA_BIND_ACTIONS=18, BANANA_BIND_SLOTS=3, BANANA_UNBOUND=0xffff };
struct BananaImage { unsigned resolution,fps,filtering,dither; };
struct BananaSettings {
    struct BananaImage image,custom;
    unsigned custom_valid,overlay,deadzone,rumble,master,music,sfx,environment;
    unsigned binds[BANANA_BIND_ACTIONS][BANANA_BIND_SLOTS];
};
static inline int banana_image_valid(struct BananaImage v){
    return v.resolution<4&&(v.fps==30||v.fps==60)&&v.filtering<=1&&v.dither<=1;
}
static inline struct BananaImage banana_image_preset(int p){
    return (struct BananaImage){0,p==BANANA_ORIGINAL?30u:60u,1,1};
}
static inline int banana_image_equal(struct BananaImage a,struct BananaImage b){
    return a.resolution==b.resolution&&a.fps==b.fps&&a.filtering==b.filtering&&a.dither==b.dither;
}
static inline int banana_image_profile(struct BananaImage a){
    if(banana_image_equal(a,banana_image_preset(BANANA_ORIGINAL)))return BANANA_ORIGINAL;
    if(banana_image_equal(a,banana_image_preset(BANANA_RECOMMENDED)))return BANANA_RECOMMENDED;
    return BANANA_CUSTOM;
}
static inline void banana_remember_custom(struct BananaSettings *s){
    if(banana_image_valid(s->image)&&banana_image_profile(s->image)==BANANA_CUSTOM){
        s->custom=s->image;s->custom_valid=1;
    }
}
static inline int banana_select_preset(struct BananaSettings *s,int p){
    if(p==BANANA_CUSTOM){
        if(!s->custom_valid||!banana_image_valid(s->custom))return 0;
        s->image=s->custom;
    }else if(p==BANANA_ORIGINAL||p==BANANA_RECOMMENDED)s->image=banana_image_preset(p);
    else return 0;
    return 1;
}
static inline void banana_default_bindings(struct BananaSettings *s){
    static const unsigned defaults[BANANA_BIND_ACTIONS][2]={
        {0x002d,0x1000},{0x002e,0x1001},{0x001c,0x1006},
        {0x0010,0x1009},{0x0012,0x100a},{0x002c,0x101a},
        {0x0148,0x100b},{0x0150,0x100c},{0x014b,0x100d},{0x014d,0x100e},
        {BANANA_UNBOUND,BANANA_UNBOUND},{BANANA_UNBOUND,BANANA_UNBOUND},
        {BANANA_UNBOUND,BANANA_UNBOUND},{BANANA_UNBOUND,BANANA_UNBOUND},
        {0x0011,BANANA_UNBOUND},{0x001f,BANANA_UNBOUND},{0x001e,BANANA_UNBOUND},{0x0020,BANANA_UNBOUND}
    };
    for(unsigned i=0;i<BANANA_BIND_ACTIONS;i++){
        s->binds[i][0]=defaults[i][0];s->binds[i][1]=defaults[i][1];s->binds[i][2]=BANANA_UNBOUND;
    }
    s->deadzone=0;
}
/* Raw Guide/F1 and the separate F2 evdev key never enter this table.
 * Digital Start can be mapped; raw Start still owns system chords. */
static inline int banana_pad_key(unsigned key){
    return (key>=0x1000&&key<=0x100e&&key!=0x1005)||key==0x101a||key==0x101b;
}
static inline int banana_binding_action(const struct BananaSettings *s,unsigned key){
    int found=-1;
    for(int a=0;a<BANANA_BIND_ACTIONS;a++)for(int j=0;j<BANANA_BIND_SLOTS;j++)
        if(s->binds[a][j]==key){if(found>=0&&found!=a)return -2;found=a;}
    return found;
}
static inline void banana_binding_remove(struct BananaSettings *s,unsigned key){
    for(int a=0;a<BANANA_BIND_ACTIONS;a++)for(int j=0;j<BANANA_BIND_SLOTS;j++)
        if(s->binds[a][j]==key)s->binds[a][j]=BANANA_UNBOUND;
}
static inline int banana_binding_insert(struct BananaSettings *s,unsigned key,int action){
    if(action<0)return action==-1;
    if(action>=BANANA_BIND_ACTIONS)return 0;
    for(int j=0;j<BANANA_BIND_SLOTS;j++)if(s->binds[action][j]==BANANA_UNBOUND){
        s->binds[action][j]=key;return 1;
    }
    return 0;
}
/* 0 accepted, 1 explicit swap/move confirmation required, -1 invalid
 * or capacity/ambiguous legacy conflict. Never mutate input on failure. */
static inline int banana_binding_plan(const struct BananaSettings *s,unsigned key,int target,
                                      int confirmed,struct BananaSettings *out,unsigned *conflict){
    if(!banana_pad_key(key)||target< -1||target>=BANANA_BIND_ACTIONS)return -1;
    int old=banana_binding_action(s,key);unsigned other=BANANA_UNBOUND;
    *conflict=BANANA_UNBOUND;
    if(old==target){*out=*s;return 0;}
    if(target>=0)for(int j=0;j<BANANA_BIND_SLOTS;j++){
        unsigned k=s->binds[target][j];
        if(k!=key&&banana_pad_key(k)){
            if(other!=BANANA_UNBOUND&&other!=k)return -1;
            other=k;
        }
    }
    if(other!=BANANA_UNBOUND){
        if(old==-2||banana_binding_action(s,other)!=target)return -1;
        *conflict=other;
    }
    struct BananaSettings next=*s;
    banana_binding_remove(&next,key);
    if(other!=BANANA_UNBOUND)banana_binding_remove(&next,other);
    if(!banana_binding_insert(&next,key,target))return -1;
    if(other!=BANANA_UNBOUND&&!banana_binding_insert(&next,other,old))return -1;
    if(other!=BANANA_UNBOUND&&!confirmed)return 1;
    *out=next;return 0;
}
#endif
