// SPDX-License-Identifier: GPL-3.0-or-later
#include "banana_menu.h"

#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/input.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "pc/configfile.h"
#include "pc/controller/controller_api.h"
#include "pc/pc_main.h"

int banana_ui_available(void);
void banana_audio_pause(int paused);

/* OoT RG DS P1.7 menu, adapted to SM64 (reference 10b3666e8c9b).
 * Same 320x240 list geometry, controls and font; red theme. Only implemented
 * options are registered. No save states, autosave, cheats or dummy actions. */
enum { PRESETS, DISPLAY, CONTROLS, AUDIO, ADVANCED, TAB_COUNT, MAPPING_TAB=TAB_COUNT, VIEW_COUNT };
enum { WIDTH=320, HEIGHT=240, ROWS=8, LIST_Y=50, ROW_H=16, FOOTER_Y=216 };
enum { ORIGINAL, RECOMMENDED, MY_SETUP, RESOLUTION, FPS, FILTERING, DITHER,
       DEADZONE, MAPPING, RUMBLE, RESTORE, MASTER, MUSIC, SFX, PROFILER, ENV,
       MAP_FIRST, OPTION_COUNT=MAP_FIRST+16 };
enum { CHOICE, TOGGLE, SLIDER, PROFILE, ACTION, MAP_ROW };
enum { DIALOG_NONE, DIALOG_ACTION, DIALOG_SWAP, DIALOG_RESTORE };
const struct BananaResolution banana_resolutions[BANANA_RESOLUTION_COUNT]={
    {320,240,"320X240"},{480,360,"480X360"},{640,480,"640X480"},{1024,768,"1024X768"}
};
static const char *const profiles[]={"Original","Recommended","Custom"};
static const unsigned pad_keys[]={0x1000,0x1001,0x1002,0x1003,0x1009,0x100a,
    0x101a,0x101b,0x1004,0x1006,0x1007,0x1008,0x100b,0x100c,0x100d,0x100e};
static const char *const actions[]={"N64 A","N64 B","N64 Start","N64 L","N64 R","N64 Z",
    "C-Up","C-Down","C-Left","C-Right","D-Up","D-Down","D-Left","D-Right",
    "Stick Up","Stick Down","Stick Left","Stick Right"};
#define MAP(label) {MAPPING_TAB,MAP_ROW,0,0,0,label,"A: choose a game action. Physical menu shortcuts stay fixed."}
static const struct Option {
    int cat,kind,lo,hi,step;
    const char *label,*help;
} options[OPTION_COUNT]={
    {PRESETS,PROFILE,0,0,0,"Original","Original presentation: 320x240, 30 FPS. Personal preferences are kept."},
    {PRESETS,PROFILE,0,0,0,"Recommended","RG DS Plus: 320x240, 60 FPS target. Personal preferences are kept."},
    {PRESETS,PROFILE,0,0,0,"Custom","Recall your last applied custom image settings."},
    {DISPLAY,CHOICE,0,3,1,"Resolution","Internal GLES resolution. Physical panel mode is unchanged."},
    {DISPLAY,CHOICE,0,1,1,"Frame rate target","30 or 60 presentations per second. Game logic stays at 30 Hz."},
    {DISPLAY,CHOICE,0,1,1,"Texture filtering","Choose nearest pixels or the original N64 three-point filter."},
    {DISPLAY,TOGGLE,0,1,1,"RDP dithering","Original-style opaque RGBA16 dithering."},
    {CONTROLS,SLIDER,0,28,4,"Stick deadzone","0 keeps the original SM64 filter only. Increase if the stick drifts."},
    {CONTROLS,ACTION,0,0,0,"Button mapping","Assign physical buttons to N64 actions. F1/F2 shortcuts stay fixed."},
    {CONTROLS,SLIDER,0,100,5,"Rumble strength","Available when the connected controller reports rumble support."},
    {CONTROLS,ACTION,0,0,0,"Restore controls","Restore mappings and stick deadzone only. Start applies."},
    {AUDIO,SLIDER,0,MAX_VOLUME,8,"Master volume","Overall audio volume."},
    {AUDIO,SLIDER,0,MAX_VOLUME,8,"Music volume","Background music volume."},
    {AUDIO,SLIDER,0,MAX_VOLUME,8,"Sound effects","Game sound effect volume."},
    {ADVANCED,CHOICE,0,2,1,"Performance overlay","Off, Simple, or Detailed. Presentation counts host swap returns."},
    {ADVANCED,SLIDER,0,MAX_VOLUME,8,"Environment","Environmental audio volume."},
    MAP("A"),MAP("B"),MAP("X"),MAP("Y"),MAP("L"),MAP("R"),MAP("L2"),MAP("R2"),
    MAP("Select"),MAP("Start"),MAP("L3"),MAP("R3"),MAP("D-pad Up"),MAP("D-pad Down"),
    MAP("D-pad Left"),MAP("D-pad Right")
};
#undef MAP
_Static_assert(sizeof pad_keys/sizeof pad_keys[0]==OPTION_COUNT-MAP_FIRST,"mapping rows");
_Static_assert(sizeof actions/sizeof actions[0]==BANANA_BIND_ACTIONS,"action names");
static const char *const tabs[VIEW_COUNT]={"Presets","Display","Controls","Audio","Advanced","Button mapping"};
static struct {
    int open,changed,tab,row,scroll,error,release_gate,armed;
    int selected[VIEW_COUNT],saved_scroll[VIEW_COUNT];
    struct BananaSettings live,draft;
    int dialog,pick,rumble_available;
    unsigned map_key,conflict;
    int f1,f2,start,blocked_start,chord_seen,quit_seen,suspended,wake_gate;
    uint32_t previous,latched,repeat_mask;
    uint64_t repeat_at;
} menu;
static int f2_fd=-1,touch_fd=-1;
static SDL_JoystickID selected_pad=-1;
static struct input_absinfo touch_x,touch_y;
static int touch_px,touch_py,touch_contact,touch_held,touch_active,touch_moved,touch_start_x,touch_start_y,touch_scroll,touch_slider,touch_kind;
static uint64_t rescan_at;
static int touch_drop,f2_drop;
static unsigned steps,swaps,bottom;
static uint64_t perf_from,overlay_from;

static int clamp_int(int v,int lo,int hi){return v<lo?lo:v>hi?hi:v;}
static int key_bit(const unsigned long *bits,unsigned k){
    return !!((bits[k/(sizeof(long)*8)]>>(k%(sizeof(long)*8)))&1ul);
}
static void scan_evdev(void){
    glob_t paths;
    if(glob("/dev/input/event*",0,NULL,&paths)!=0)return;
    for(size_t i=0;i<paths.gl_pathc;i++){
        if(f2_fd>=0&&touch_fd>=0)break;
        int fd=open(paths.gl_pathv[i],O_RDONLY|O_NONBLOCK|O_CLOEXEC);
        if(fd<0)continue;
        char name[256]="",physical[128]="";
        ioctl(fd,EVIOCGNAME(sizeof name),name);ioctl(fd,EVIOCGPHYS(sizeof physical),physical);
        unsigned long bits[(KEY_MAX+sizeof(long)*8)/(sizeof(long)*8)]={0};
        if(f2_fd<0&&strstr(name,"adc-keys-back")&&
           ioctl(fd,EVIOCGBIT(EV_KEY,sizeof bits),bits)>=0&&key_bit(bits,BTN_Z)){
            f2_fd=fd;f2_drop=0;memset(bits,0,sizeof bits);
            menu.f2=ioctl(fd,EVIOCGKEY(sizeof bits),bits)>=0&&key_bit(bits,BTN_Z);
            menu.chord_seen=menu.f2&&menu.start;menu.changed=1;
            fprintf(stderr,"BANANA-MENU: F2 evdev %s (%s), held=%d\n",paths.gl_pathv[i],name,menu.f2);
        }else if(touch_fd<0&&strstr(name,"Goodix")&&!strcmp(physical,"input/ts")&&
           ioctl(fd,EVIOCGABS(ABS_X),&touch_x)==0&&ioctl(fd,EVIOCGABS(ABS_Y),&touch_y)==0&&
           touch_x.maximum>touch_x.minimum&&touch_y.maximum>touch_y.minimum){
            touch_fd=fd;touch_px=touch_x.value;touch_py=touch_y.value;
            memset(bits,0,sizeof bits);
            touch_contact=touch_held=ioctl(fd,EVIOCGKEY(sizeof bits),bits)>=0&&key_bit(bits,BTN_TOUCH);
            touch_active=0;touch_drop=0;menu.changed=1;
            fprintf(stderr,"BANANA-MENU: bottom touch %s (%s)\n",paths.gl_pathv[i],name);
        }else close(fd);
    }
    globfree(&paths);
}
static void ensure_evdev(void){
    uint64_t now=SDL_GetTicks64();
    if((f2_fd<0||touch_fd<0)&&now>=rescan_at){rescan_at=now+1000;scan_evdev();}
}
static SDL_GameController *controller(void){
    SDL_GameController *current=selected_pad<0?NULL:SDL_GameControllerFromInstanceID(selected_pad);
    if(current&&SDL_GameControllerGetAttached(current))return current;
    SDL_GameController *fallback=NULL;
    for(int i=0;i<SDL_NumJoysticks();i++){
        SDL_JoystickID id=SDL_JoystickGetDeviceInstanceID(i);
        SDL_GameController *p=SDL_GameControllerFromInstanceID(id);
        if(!p||!SDL_GameControllerGetAttached(p))continue;
        char guid[33];SDL_JoystickGetGUIDString(SDL_JoystickGetDeviceGUID(i),guid,sizeof guid);
        if(!strcmp(guid,"190000004b4800000111000000010000")||!strcmp(guid,"19009b4d4b4800000111000000010000")){
            fallback=p;break;
        }
        if(!fallback)fallback=p;
    }
    SDL_JoystickID id=fallback?SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(fallback)):-1;
    if(id!=selected_pad){
        selected_pad=id;menu.armed=0;menu.latched=menu.previous=0;
        menu.release_gate=menu.wake_gate=1;menu.repeat_at=menu.repeat_mask=0;
        if(id>=0)fprintf(stderr,"BANANA-MENU: selected controller %d\n",(int)id);
    }
    return fallback;
}
static int count_rows(int cat){
    int n=0;for(int i=0;i<OPTION_COUNT;i++)if(options[i].cat==cat&&(i!=RUMBLE||menu.rumble_available))n++;
    return n;
}
static int option_at(int cat,int row){
    if(row<0)return -1;
    for(int i=0;i<OPTION_COUNT;i++)if(options[i].cat==cat&&(i!=RUMBLE||menu.rumble_available)){if(row--==0)return i;}
    return -1;
}
static int max_scroll(void){int n=count_rows(menu.tab)-ROWS;return n>0?n:0;}
static void normalize(void){
    int n=count_rows(menu.tab);
    menu.row=clamp_int(menu.row,0,n?n-1:0);menu.scroll=clamp_int(menu.scroll,0,max_scroll());
    if(menu.row<menu.scroll)menu.scroll=menu.row;
    if(menu.row>=menu.scroll+ROWS)menu.scroll=menu.row-ROWS+1;
}
static void scroll_to(int first){
    menu.scroll=clamp_int(first,0,max_scroll());
    menu.row=clamp_int(menu.row,menu.scroll,menu.scroll+ROWS-1);normalize();menu.changed=1;
}
static void select_tab(int cat){
    if(cat<0)cat=TAB_COUNT-1;
    if(cat==MAPPING_TAB&&menu.tab!=CONTROLS)return;
    if(cat<0||cat>=VIEW_COUNT)return;
    menu.selected[menu.tab]=menu.row;menu.saved_scroll[menu.tab]=menu.scroll;
    menu.tab=cat;menu.row=menu.selected[cat];menu.scroll=menu.saved_scroll[cat];
    normalize();menu.changed=1;menu.error=0;
}
static void read_live(void){
    config_banana_get(&menu.live);menu.draft=menu.live;
}
static int dirty(void){return memcmp(&menu.live,&menu.draft,sizeof menu.live)!=0;}
static void close_menu(void){
    menu.open=0;menu.changed=1;menu.release_gate=1;menu.armed=0;menu.latched=0;menu.dialog=DIALOG_NONE;
    touch_active=0;perf_from=overlay_from=0;steps=swaps=bottom=0;
    banana_audio_pause(0);fprintf(stderr,"BANANA-MENU: closed\n");
}
static void open_menu(void){
    if(menu.open||!banana_ui_available()||menu.suspended)return;
    menu.open=menu.changed=menu.release_gate=1;menu.armed=0;menu.previous=menu.latched=0;
    menu.repeat_at=0;menu.repeat_mask=0;menu.error=0;touch_active=0;menu.dialog=DIALOG_NONE;
    menu.rumble_available=banana_controller_rumble_available();
    memset(menu.selected,0,sizeof menu.selected);memset(menu.saved_scroll,0,sizeof menu.saved_scroll);
    menu.tab=PRESETS;menu.row=menu.scroll=0;read_live();
    banana_controller_stop_rumble();banana_audio_pause(1);
    fprintf(stderr,"BANANA-MENU: opened\n");
}
static void apply(void){
    if(menu.dialog)return;
    if(!dirty()){close_menu();return;}
    if(menu.draft.image.resolution!=menu.live.image.resolution&&!banana_render_validate_resolution(menu.draft.image.resolution)){
        menu.error=2;menu.changed=1;return;
    }
    if(config_banana_commit(&menu.draft)){
        if(memcmp(menu.live.binds,menu.draft.binds,sizeof menu.live.binds))controller_reconfigure();
        if(menu.live.image.fps!=menu.draft.image.fps)banana_frame_rate_changed();
        if(menu.live.overlay!=menu.draft.overlay)banana_profile_set_overlay(menu.draft.overlay);
        if(menu.live.rumble!=menu.draft.rumble)banana_controller_stop_rumble();
        fprintf(stderr,"BANANA-MENU: applied image=%u fps=%u filter=%u deadzone=%u overlay=%u dither=%u\n",
            menu.draft.image.resolution,menu.draft.image.fps,menu.draft.image.filtering,
            menu.draft.deadzone,menu.draft.overlay,menu.draft.image.dither);
        close_menu();
    }else{
        banana_render_cancel_resolution();menu.error=1;menu.changed=1;
    }
}
static int value_of(const struct BananaSettings *s,int k){
    switch(k){
    case RESOLUTION:return s->image.resolution;
    case FPS:return s->image.fps==60;
    case FILTERING:return s->image.filtering;
    case DITHER:return s->image.dither;
    case DEADZONE:return s->deadzone;
    case RUMBLE:return s->rumble;
    case MASTER:return s->master;
    case MUSIC:return s->music;
    case SFX:return s->sfx;
    case ENV:return s->environment;
    case PROFILER:return s->overlay;
    default:return k>=MAP_FIRST&&k<OPTION_COUNT?banana_binding_action(s,pad_keys[k-MAP_FIRST]):-1;
    }
}
static void set_value(int k,int v){
    switch(k){
    case RESOLUTION:menu.draft.image.resolution=v;break;
    case FPS:menu.draft.image.fps=v?60:30;break;
    case FILTERING:menu.draft.image.filtering=v;break;
    case DITHER:menu.draft.image.dither=v;break;
    case DEADZONE:menu.draft.deadzone=v;break;
    case RUMBLE:menu.draft.rumble=v;break;
    case MASTER:menu.draft.master=v;break;
    case MUSIC:menu.draft.music=v;break;
    case SFX:menu.draft.sfx=v;break;
    case ENV:menu.draft.environment=v;break;
    case PROFILER:menu.draft.overlay=v;break;
    default:break;
    }
    menu.changed=1;menu.error=0;
}
static void choose_profile(int p){
    if(!banana_select_preset(&menu.draft,p)){
        if(p==BANANA_CUSTOM)select_tab(DISPLAY);
        else return;
    }
    menu.changed=1;menu.error=0;
}
static const char *action_name(int action){
    return action==-2?"Multiple":action<0?"Unassigned":actions[action];
}
static const char *pad_name(unsigned key){
    for(unsigned i=0;i<sizeof pad_keys/sizeof pad_keys[0];i++)if(pad_keys[i]==key)return options[MAP_FIRST+i].label;
    return "Unknown";
}
static void edit(int k,int delta){
    if(k<0||k>=OPTION_COUNT||menu.dialog)return;
    const struct Option *o=&options[k];
    if(o->kind==PROFILE){choose_profile(k-ORIGINAL);return;}
    if(k==MAPPING){select_tab(MAPPING_TAB);return;}
    if(k==RESTORE){menu.dialog=DIALOG_RESTORE;menu.changed=1;return;}
    if(o->kind==MAP_ROW){
        menu.map_key=pad_keys[k-MAP_FIRST];menu.pick=banana_binding_action(&menu.draft,menu.map_key);
        if(menu.pick< -1)menu.pick=-1;
        menu.dialog=DIALOG_ACTION;menu.changed=1;menu.error=0;return;
    }
    int v=clamp_int(value_of(&menu.draft,k),o->lo,o->hi);
    if(o->kind==TOGGLE)v=!v;
    else if(o->kind==CHOICE){v+=delta;if(v>o->hi)v=o->lo;if(v<o->lo)v=o->hi;}
    else v=clamp_int(v+delta*o->step,o->lo,o->hi);
    set_value(k,v);
}
static void slider(int k,int x){
    if(k<0||k>=OPTION_COUNT||options[k].kind!=SLIDER||menu.dialog)return;
    const struct Option *o=&options[k];
    int v=o->lo+(clamp_int(x-174,0,62)*(o->hi-o->lo)+31)/62;
    if(k==DEADZONE||k==RUMBLE)v=o->lo+((v-o->lo+o->step/2)/o->step)*o->step;
    set_value(k,clamp_int(v,o->lo,o->hi));
}
static void dialog_move(int delta){
    if(menu.dialog!=DIALOG_ACTION)return;
    menu.pick+=delta;if(menu.pick>=BANANA_BIND_ACTIONS)menu.pick=-1;
    if(menu.pick< -1)menu.pick=BANANA_BIND_ACTIONS-1;
    menu.changed=1;menu.error=0;
}
static void dialog_accept(void){
    if(menu.dialog==DIALOG_RESTORE){
        banana_default_bindings(&menu.draft);menu.dialog=DIALOG_NONE;menu.changed=1;menu.error=0;return;
    }
    if(menu.dialog==DIALOG_ACTION||menu.dialog==DIALOG_SWAP){
        struct BananaSettings next;unsigned conflict;
        int r=banana_binding_plan(&menu.draft,menu.map_key,menu.pick,menu.dialog==DIALOG_SWAP,&next,&conflict);
        if(r==1){menu.conflict=conflict;menu.dialog=DIALOG_SWAP;}
        else if(r==0){menu.draft=next;menu.dialog=DIALOG_NONE;menu.error=0;}
        else {menu.dialog=DIALOG_ACTION;menu.error=3;}
        menu.changed=1;
    }
}
static void back(void){
    if(menu.dialog){menu.dialog=DIALOG_NONE;menu.error=0;menu.changed=1;}
    else if(menu.tab==MAPPING_TAB)select_tab(CONTROLS);
    else close_menu();
}
static void navigate(unsigned button){
    if(!menu.open)return;
    if(menu.dialog){
        if(button==SDL_CONTROLLER_BUTTON_B)back();
        else if(button==SDL_CONTROLLER_BUTTON_A)dialog_accept();
        else if(button==SDL_CONTROLLER_BUTTON_DPAD_LEFT||button==SDL_CONTROLLER_BUTTON_DPAD_UP)dialog_move(-1);
        else if(button==SDL_CONTROLLER_BUTTON_DPAD_RIGHT||button==SDL_CONTROLLER_BUTTON_DPAD_DOWN)dialog_move(1);
        return;
    }
    switch(button){
        case SDL_CONTROLLER_BUTTON_LEFTSHOULDER:
            if(menu.tab!=MAPPING_TAB)select_tab((menu.tab+TAB_COUNT-1)%TAB_COUNT);break;
        case SDL_CONTROLLER_BUTTON_RIGHTSHOULDER:
            if(menu.tab!=MAPPING_TAB)select_tab((menu.tab+1)%TAB_COUNT);break;
        case SDL_CONTROLLER_BUTTON_DPAD_UP:menu.row--;normalize();menu.changed=1;break;
        case SDL_CONTROLLER_BUTTON_DPAD_DOWN:menu.row++;normalize();menu.changed=1;break;
        case SDL_CONTROLLER_BUTTON_DPAD_LEFT:edit(option_at(menu.tab,menu.row),-1);break;
        case SDL_CONTROLLER_BUTTON_DPAD_RIGHT:case SDL_CONTROLLER_BUTTON_A:edit(option_at(menu.tab,menu.row),1);break;
        case SDL_CONTROLLER_BUTTON_B:back();break;
        case SDL_CONTROLLER_BUTTON_START:apply();break;
        default:break;
    }
}
static int touch_fallback(void){return f2_fd<0&&touch_fd>=0&&!menu.open;}
static void tap(int x,int y){
    if(!menu.open){if(touch_fallback()&&x>=0&&x<82&&y>=0&&y<20)open_menu();return;}
    if(menu.dialog){
        if(y>=170&&y<210){if(x<160)back();else dialog_accept();}
        else if(menu.dialog==DIALOG_ACTION&&y>=105&&y<150){if(x<160)dialog_move(-1);else dialog_move(1);}
        return;
    }
    if(menu.tab!=MAPPING_TAB&&y>=22&&y<39&&x>=4&&x<319){
        int cat=(x-4)/63;if(cat<TAB_COUNT)select_tab(cat);return;
    }
    if(y>=FOOTER_Y&&y<240){if(x<110)back();else if(x>=210)apply();return;}
    if(x>=286&&y>=50&&y<178&&max_scroll()){
        if(y<78)scroll_to(menu.scroll-ROWS);
        else if(y>=150)scroll_to(menu.scroll+ROWS);
        else scroll_to((y-78)*max_scroll()/71);
        return;
    }
    if(x>=4&&x<284&&y>=LIST_Y&&y<LIST_Y+ROWS*ROW_H){
        int row=menu.scroll+(y-LIST_Y)/ROW_H,k=option_at(menu.tab,row);
        if(k<0)return;
        menu.row=row;menu.changed=1;menu.error=0;
        if(options[k].kind==PROFILE||options[k].kind==ACTION||options[k].kind==MAP_ROW)edit(k,1);
        else if(x>=168){
            if(options[k].kind==SLIDER)slider(k,x);
            else edit(k,options[k].kind==CHOICE&&x<198?-1:1);
        }
    }
}
static int scale_axis(int value,struct input_absinfo a,int n){
    if(value<=a.minimum)return 0;if(value>=a.maximum)return n-1;
    return (int)((int64_t)(value-a.minimum)*n/(a.maximum-a.minimum+1));
}
static void touch_sample(int held,int x,int y){
    if(held&&!touch_held){
        touch_active=!menu.suspended&&!menu.wake_gate&&(menu.open||touch_fallback())&&!menu.f1&&!menu.f2&&!menu.start;
        touch_moved=0;touch_start_x=x;touch_start_y=y;touch_scroll=menu.scroll;touch_slider=-1;touch_kind=0;
        if(menu.open&&!menu.dialog&&x>=286&&y>=78&&y<150&&max_scroll())touch_kind=2;
        else if(menu.open&&!menu.dialog&&x>=4&&x<284&&y>=LIST_Y&&y<LIST_Y+ROWS*ROW_H){
            int k=option_at(menu.tab,menu.scroll+(y-LIST_Y)/ROW_H);
            if(k>=0){touch_kind=1;if(options[k].kind==SLIDER&&x>=168&&x<240)touch_slider=k;}
        }
    }
    if(touch_active){
        int dx=x-touch_start_x,dy=y-touch_start_y;
        if(abs(dx)>=6||abs(dy)>=6)touch_moved=1;
        if(touch_moved&&menu.open){
            if(touch_kind==2)scroll_to((clamp_int(y,78,149)-78)*max_scroll()/71);
            else if(touch_kind==3||(touch_kind==1&&abs(dy)>=abs(dx)&&abs(dy)>=6)){
                touch_kind=3;scroll_to(touch_scroll-dy/ROW_H);
            }else if(!held&&touch_kind==1&&touch_slider>=0&&abs(dx)>abs(dy)){
                menu.row=menu.scroll+(touch_start_y-LIST_Y)/ROW_H;normalize();slider(touch_slider,x);
            }
        }
        if(!held&&touch_held){if(!touch_moved)tap(touch_start_x,touch_start_y);touch_active=0;}
    }
    touch_held=held;
}
static void update_chord(void){
    if(menu.wake_gate){
        menu.blocked_start=menu.start;
        menu.chord_seen=menu.quit_seen=0;
        return;
    }
    int chord=!menu.suspended&&menu.f2&&menu.start;
    if(chord&&!menu.chord_seen){
        menu.blocked_start=1;menu.latched=0;open_menu();
        fprintf(stderr,"BANANA-MENU: F2+Start detected (open=%d)\n",menu.open);
    }
    menu.chord_seen=chord;
    int quit=!menu.suspended&&menu.f1&&menu.start&&!menu.f2;
    if(quit&&!menu.quit_seen){menu.blocked_start=1;game_exit();}
    menu.quit_seen=quit;
    if(!menu.start)menu.blocked_start=0;
}
static void poll_f2(void){
    ensure_evdev();if(f2_fd<0)return;
    struct input_event e;ssize_t n;
    while((n=read(f2_fd,&e,sizeof e))==(ssize_t)sizeof e){
        if(e.type==EV_SYN&&e.code==SYN_DROPPED){f2_drop=1;menu.wake_gate=menu.release_gate=1;continue;}
        if(f2_drop){
            if(e.type==EV_SYN&&e.code==SYN_REPORT){
                unsigned long bits[(KEY_MAX+sizeof(long)*8)/(sizeof(long)*8)]={0};
                if(ioctl(f2_fd,EVIOCGKEY(sizeof bits),bits)>=0){menu.f2=key_bit(bits,BTN_Z);f2_drop=0;}
            }
            continue;
        }
        if(e.type==EV_KEY&&e.code==BTN_Z&&e.value!=2){menu.f2=e.value!=0;update_chord();}
    }
    if(n==0||(n<0&&errno!=EAGAIN&&errno!=EWOULDBLOCK&&errno!=EINTR)){
        close(f2_fd);f2_fd=-1;f2_drop=0;menu.f2=menu.chord_seen=0;rescan_at=0;menu.changed=1;
        fprintf(stderr,"BANANA-MENU: F2 disconnected; touch fallback enabled\n");
    }
}
static void poll_touch(void){
    if(touch_fd<0)return;
    struct input_event e;ssize_t n;
    while((n=read(touch_fd,&e,sizeof e))==(ssize_t)sizeof e){
        if(e.type==EV_SYN&&e.code==SYN_DROPPED){touch_drop=1;touch_active=0;continue;}
        if(touch_drop){
            if(e.type==EV_SYN&&e.code==SYN_REPORT){
                unsigned long bits[(KEY_MAX+sizeof(long)*8)/(sizeof(long)*8)]={0};
                struct input_absinfo x,y;
                if(ioctl(touch_fd,EVIOCGKEY(sizeof bits),bits)>=0&&
                   ioctl(touch_fd,EVIOCGABS(ABS_X),&x)==0&&ioctl(touch_fd,EVIOCGABS(ABS_Y),&y)==0){
                    touch_contact=touch_held=key_bit(bits,BTN_TOUCH);
                    touch_px=x.value;touch_py=y.value;touch_drop=0;
                }
            }
            continue;
        }
        if(e.type==EV_ABS&&e.code==ABS_X)touch_px=e.value;
        if(e.type==EV_ABS&&e.code==ABS_Y)touch_py=e.value;
        if(e.type==EV_KEY&&e.code==BTN_TOUCH)touch_contact=e.value!=0;
        if(e.type==EV_SYN&&e.code==SYN_REPORT){
            if(menu.wake_gate){touch_active=0;touch_held=touch_contact;}
            else touch_sample(touch_contact,scale_axis(touch_px,touch_x,WIDTH),scale_axis(touch_py,touch_y,HEIGHT));
        }
    }
    if(n==0||(n<0&&errno!=EAGAIN&&errno!=EWOULDBLOCK&&errno!=EINTR)){
        close(touch_fd);touch_fd=-1;touch_drop=0;touch_active=touch_contact=touch_held=0;rescan_at=0;menu.changed=1;
    }
}
static const int menu_buttons[]={SDL_CONTROLLER_BUTTON_DPAD_UP,SDL_CONTROLLER_BUTTON_DPAD_DOWN,
    SDL_CONTROLLER_BUTTON_DPAD_LEFT,SDL_CONTROLLER_BUTTON_DPAD_RIGHT,SDL_CONTROLLER_BUTTON_LEFTSHOULDER,
    SDL_CONTROLLER_BUTTON_RIGHTSHOULDER,SDL_CONTROLLER_BUTTON_A,SDL_CONTROLLER_BUTTON_B,
    SDL_CONTROLLER_BUTTON_START,SDL_CONTROLLER_BUTTON_X,SDL_CONTROLLER_BUTTON_Y};
static uint32_t button_bit(int button){
    for(unsigned i=0;i<sizeof menu_buttons/sizeof menu_buttons[0];i++)if(menu_buttons[i]==button)return UINT32_C(1)<<i;
    return 0;
}
static void reset_input_gate(void){
    menu.armed=0;menu.latched=menu.previous=0;
    menu.repeat_at=menu.repeat_mask=0;menu.release_gate=menu.wake_gate=1;
    menu.chord_seen=menu.quit_seen=0;touch_active=0;
}
void banana_menu_suspend(void){
    menu.suspended=1;menu.f1=menu.start=0;reset_input_gate();banana_controller_stop_rumble();
}
void banana_menu_controller_changed(void){
    selected_pad=-1;menu.start=menu.f1=0;reset_input_gate();
}
void banana_menu_shutdown(void){
    if(f2_fd>=0)close(f2_fd);
    if(touch_fd>=0)close(touch_fd);
    f2_fd=touch_fd=-1;f2_drop=touch_drop=0;selected_pad=-1;
    touch_contact=touch_held=touch_active=0;
}
void banana_menu_resume(void){
    banana_menu_shutdown();
    rescan_at=0;menu.suspended=0;menu.f1=menu.f2=menu.start=0;
    menu.blocked_start=0;reset_input_gate();menu.changed=1;
    perf_from=overlay_from=0;steps=swaps=bottom=0;
    /* Re-open evdev instead of replaying pre-suspend touches/chords. */
}
void banana_menu_panel_lost(void){
    if(menu.open)close_menu();
    reset_input_gate();
}
int banana_menu_event(const SDL_Event *event){
    if(event->type==SDL_WINDOWEVENT){
        if(event->window.event==SDL_WINDOWEVENT_FOCUS_LOST){
            banana_menu_suspend();
        }else if(event->window.event==SDL_WINDOWEVENT_FOCUS_GAINED){
            menu.suspended=0;reset_input_gate();
            SDL_GameController *pad=controller();
            menu.start=pad&&SDL_GameControllerGetButton(pad,SDL_CONTROLLER_BUTTON_START);
            menu.f1=pad&&SDL_GameControllerGetButton(pad,SDL_CONTROLLER_BUTTON_GUIDE);
            menu.chord_seen=menu.f2&&menu.start;menu.quit_seen=menu.f1&&menu.start;
        }
    }
    if(event->type==SDL_CONTROLLERDEVICEADDED||event->type==SDL_CONTROLLERDEVICEREMOVED){
        if(event->type==SDL_CONTROLLERDEVICEREMOVED&&event->cdevice.which==selected_pad){
            selected_pad=-1;menu.start=menu.f1=menu.blocked_start=menu.chord_seen=menu.quit_seen=0;
            reset_input_gate();
        }
        return 0;
    }
    if(event->type==SDL_CONTROLLERBUTTONDOWN||event->type==SDL_CONTROLLERBUTTONUP){
        if(!controller()||event->cbutton.which!=selected_pad)return 0;
        int down=event->type==SDL_CONTROLLERBUTTONDOWN,b=event->cbutton.button;
        if(b==SDL_CONTROLLER_BUTTON_START||b==SDL_CONTROLLER_BUTTON_GUIDE){
            if(b==SDL_CONTROLLER_BUTTON_START)menu.start=down;else menu.f1=down;
            poll_f2();update_chord();
        }
        if(down&&menu.open&&menu.armed&&!menu.suspended&&!menu.wake_gate&&!menu.f1&&!menu.f2)
            menu.latched|=button_bit(b);
        return menu.open||menu.blocked_start||menu.f1||menu.f2;
    }
    /* SDL owns the upper display. Bottom contacts are read directly from
     * its evdev node; never treat an upper touch or synthetic mouse as a menu tap. */
    if(event->type==SDL_FINGERDOWN||event->type==SDL_FINGERUP||event->type==SDL_FINGERMOTION)return 1;
    if(event->type==SDL_MOUSEBUTTONDOWN||event->type==SDL_MOUSEBUTTONUP)
        return event->button.which==SDL_TOUCH_MOUSEID||menu.open;
    return 0;
}
static void menu_pad(uint32_t raw){
    if(!menu.open||menu.suspended||menu.wake_gate){menu.latched=menu.previous=0;return;}
    if(!menu.armed){
        if(!raw&&!menu.f1&&!menu.f2&&!menu.start&&!touch_held)menu.armed=1;
        menu.previous=raw;menu.latched=0;return;
    }
    if(menu.f1||menu.f2){menu.armed=0;menu.latched=0;menu.previous=raw;return;}
    uint32_t edge=(raw&~menu.previous)|menu.latched;
    menu.latched=0;menu.previous=raw;
    uint64_t now=SDL_GetTicks64();uint32_t repeat=raw&15u;
    if(repeat!=menu.repeat_mask){menu.repeat_mask=repeat;menu.repeat_at=now+300;}
    else if(repeat&&now>=menu.repeat_at){edge|=repeat;menu.repeat_at=now+110;}
    /* Start/B and raw physical navigation cannot accidentally apply
     * a second edit in the same input batch. X/Y are not preset hotkeys. */
    static const unsigned order[]={8,7,4,5,0,1,2,3,6};
    for(unsigned i=0;i<sizeof order/sizeof order[0];i++)if(edge&(UINT32_C(1)<<order[i])){
        navigate(menu_buttons[order[i]]);break;
    }
}
int banana_menu_tick(void){
    /* The donor normally reconnects only when gameplay reads a pad.
     * While paused, refresh it here so a disconnected controller cannot
     * strand the player in the menu. */
    banana_controller_refresh();
    SDL_GameController *pad=controller();
    if(!menu.suspended){
        menu.start=pad&&SDL_GameControllerGetButton(pad,SDL_CONTROLLER_BUTTON_START);
        menu.f1=pad&&SDL_GameControllerGetButton(pad,SDL_CONTROLLER_BUTTON_GUIDE);
    }
    poll_f2();update_chord();poll_touch();
    uint32_t raw=0;
    if(pad&&!menu.suspended)for(unsigned i=0;i<sizeof menu_buttons/sizeof menu_buttons[0];i++)
        if(SDL_GameControllerGetButton(pad,menu_buttons[i]))raw|=UINT32_C(1)<<i;
    if(menu.wake_gate&&!menu.suspended&&!raw&&!menu.start&&!menu.f1&&!menu.f2&&
       !touch_held&&!touch_drop&&!f2_drop){
        menu.wake_gate=0;menu.chord_seen=menu.quit_seen=menu.blocked_start=0;
    }
    if(menu.open){
        int rumble=banana_controller_rumble_available();
        if(rumble!=menu.rumble_available){menu.rumble_available=rumble;normalize();menu.changed=1;}
    }
    menu_pad(raw);
    return menu.open;
}
void banana_menu_filter_pad(OSContPad *pad){
    if(menu.blocked_start)pad->button&=~START_BUTTON;
    if(menu.open||menu.release_gate||menu.wake_gate||menu.f1||menu.f2||menu.suspended){
        if(!menu.open&&!menu.suspended&&!menu.wake_gate&&!pad->button&&abs(pad->stick_x)<=8&&abs(pad->stick_y)<=8&&
           !menu.start&&!menu.f1&&!menu.f2)menu.release_gate=0;
        pad->button=0;pad->stick_x=pad->stick_y=0;
    }
    pad->ext_stick_x=pad->ext_stick_y=0;
    static int trace=-1;
    if(trace<0)trace=getenv("BANANA_INPUT_TRACE")!=NULL;
    if(trace){
        static int previous=-1,x,y;
        if(previous!=pad->button||x!=pad->stick_x||y!=pad->stick_y){
            previous=pad->button;x=pad->stick_x;y=pad->stick_y;
            fprintf(stderr,"BANANA-INPUT: buttons=%04x stick=%d,%d camera=%x\n",previous,x,y,
                previous&(U_CBUTTONS|D_CBUTTONS|L_CBUTTONS|R_CBUTTONS));
        }
    }
}

#define RGDS_MENU_FONT_BITMAP
/* Compact ASCII glyphs, area-downsampled from cacuracaptors/oot-miyoomini
 * 2a7f3799 port/miyoo/font_menu.h (DejaVu Sans Condensed Bold).
 * Font notices: THIRD_PARTY_NOTICES.md. No ROM/font file or translations. */
#ifndef RGDS_MENU_FONT_H
#define RGDS_MENU_FONT_H
#define RGDS_MENU_FONT_HGT 13
static const unsigned char rgds_menu_width[95]={
    3,4,5,7,6,9,8,3,4,4,5,7,3,4,3,3,6,6,6,6,6,6,6,6,6,6,4,4,7,7,7,5,
    9,7,7,7,7,6,6,7,7,3,3,7,6,9,7,8,7,8,7,6,6,7,7,10,7,6,6,4,3,4,7,5,
    5,6,6,5,6,6,4,6,6,3,3,6,3,9,6,6,6,6,4,5,4,6,6,8,6,6,5,6,3,6,7,
};

static inline unsigned rgds_menu_char(unsigned char c){return c>=32&&c<=126?c-32:'?'-32;}
static inline int rgds_menu_text_width(const char *s){
    int w=0;for(;*s;s++)w+=rgds_menu_width[rgds_menu_char((unsigned char)*s)];return w;
}
#ifdef RGDS_MENU_FONT_BITMAP
static const unsigned short rgds_menu_offset[95]={
    0,39,91,156,247,325,442,546,585,637,689,754,845,884,936,975,1014,1092,1170,1248,1326,1404,1482,1560,1638,1716,1794,1846,1898,1989,2080,2171,
    2236,2353,2444,2535,2626,2717,2795,2873,2964,3055,3094,3133,3224,3302,3419,3510,3614,3705,3809,3900,3978,4056,4147,4238,4368,4459,4537,4615,4667,4706,4758,4849,
    4914,4979,5057,5135,5200,5278,5356,5408,5486,5564,5603,5642,5720,5759,5876,5954,6032,6110,6188,6240,6305,6357,6435,6513,6617,6695,6773,6838,6916,6955,7033,
};
static const unsigned char rgds_menu_alpha[7124]={
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,190,166,0,0,206,180,0,0,205,178,0,0,
    183,157,0,0,107,89,0,0,133,116,0,0,206,180,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,38,188,68,192,29,41,204,74,208,32,26,132,48,135,21,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,46,149,39,154,0,0,8,113,135,103,141,5,0,
    229,252,245,252,246,143,0,0,224,15,217,21,0,84,199,250,198,251,198,20,24,126,174,120,178,58,6,0,139,99,131,105,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,20,18,0,0,0,1,107,102,3,0,14,204,251,247,241,0,76,255,113,82,40,0,33,247,248,202,100,
    0,0,37,161,212,255,59,47,77,109,112,252,81,51,210,249,246,171,9,0,0,92,82,0,0,0,0,37,33,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,4,4,0,0,1,10,2,0,
    66,216,219,88,0,62,182,5,0,167,114,89,186,20,171,65,0,0,148,143,123,172,97,154,1,0,0,25,151,155,64,184,
    64,135,140,25,0,0,0,129,120,152,151,144,159,0,0,43,183,24,179,100,95,188,0,0,163,85,0,88,217,216,93,0,
    2,27,4,0,0,15,17,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,6,1,0,0,0,0,32,194,253,242,79,0,0,0,107,252,78,51,37,
    0,0,0,82,247,158,9,5,37,11,28,226,216,244,131,61,245,52,105,251,40,129,244,221,216,5,89,251,126,43,205,254,
    120,0,7,161,250,255,217,204,237,51,0,0,16,24,2,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,34,187,57,37,203,62,24,131,40,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,4,54,10,0,94,230,5,0,201,143,0,21,255,80,
    0,58,255,48,0,59,255,48,0,23,255,79,0,0,206,140,0,0,100,227,4,0,5,64,11,0,0,0,0,0,0,0,
    0,0,0,0,0,14,52,0,0,15,243,70,0,0,167,177,0,0,105,246,5,0,73,255,34,0,72,255,34,0,103,247,
    6,0,164,181,0,13,241,75,0,17,62,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,9,1,0,
    23,24,166,20,22,111,188,217,187,105,54,184,244,182,51,80,54,166,53,77,0,7,60,6,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,223,19,0,0,0,0,0,234,20,0,0,13,134,134,245,
    143,134,35,14,146,146,246,154,146,38,0,0,0,234,20,0,0,0,0,0,234,20,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,26,204,77,37,255,85,87,212,5,45,40,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,49,104,104,55,113,240,240,126,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    26,204,77,32,255,96,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,2,210,0,53,185,0,124,
    113,0,196,41,16,220,0,85,152,0,156,80,0,195,13,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,4,3,0,0,0,133,248,246,119,0,60,255,118,130,254,46,130,255,18,31,255,115,148,255,5,18,255,134,
    133,255,16,29,255,118,69,255,98,111,255,54,0,154,254,253,140,0,0,0,19,17,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,5,182,230,223,0,0,5,128,184,242,
    0,0,0,0,148,242,0,0,0,0,148,242,0,0,0,0,148,242,0,0,0,60,173,245,60,22,0,255,255,255,255,92,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    6,3,0,0,55,221,254,245,121,0,62,111,54,195,254,23,0,0,0,133,254,22,0,0,46,238,152,0,0,48,235,169,
    4,0,38,237,219,84,80,16,82,255,255,255,255,52,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,8,3,0,0,33,232,255,247,141,0,22,86,53,187,255,22,0,13,
    43,183,226,6,0,92,255,255,133,0,0,1,9,146,255,44,54,59,28,156,255,52,93,251,255,251,152,1,0,9,30,11,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,93,236,156,0,0,17,230,243,170,0,0,149,146,218,170,0,51,228,15,218,170,0,154,201,142,238,217,79,116,188,
    188,245,232,104,0,0,0,218,170,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,22,236,236,236,214,0,24,255,129,100,91,0,24,255,175,151,51,0,
    23,194,153,229,244,25,0,0,0,84,255,83,55,79,28,152,255,58,64,239,255,252,148,0,0,3,26,14,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,4,0,0,0,68,221,255,
    228,15,18,241,171,44,80,10,90,255,122,137,62,0,116,255,213,192,252,51,103,255,75,25,255,119,42,254,109,60,255,92,
    0,129,252,255,179,6,0,0,15,22,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,101,236,236,236,236,65,43,100,100,186,252,29,0,0,2,223,176,0,0,0,75,255,
    70,0,0,0,179,219,2,0,0,31,253,116,0,0,0,133,247,19,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,6,5,0,0,10,183,253,252,173,5,78,255,
    95,109,255,61,40,249,125,137,245,28,5,175,248,249,163,3,95,255,42,58,255,80,108,255,56,71,255,93,20,206,255,255,
    198,14,0,0,24,23,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,3,1,0,0,6,166,251,238,92,0,102,255,68,143,247,22,139,255,7,89,255,83,80,255,166,207,255,100,0,97,
    164,147,255,78,15,48,21,167,240,14,33,249,255,235,75,0,0,9,29,5,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,2,44,41,0,10,222,208,0,6,134,125,0,0,0,
    0,0,8,177,166,0,10,222,208,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,2,44,41,0,10,222,208,0,6,134,125,0,0,0,0,0,8,177,166,0,14,223,195,0,57,222,
    70,0,32,63,2,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,9,94,41,0,0,42,144,237,198,35,13,194,231,138,41,0,0,14,207,222,126,31,
    0,0,0,0,54,157,242,187,32,0,0,0,0,15,106,44,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,14,148,148,148,148,148,38,12,130,130,130,130,130,34,11,120,120,120,120,120,31,15,162,162,
    162,162,162,42,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,16,111,17,0,
    0,0,0,12,182,243,161,58,0,0,0,0,27,122,218,211,38,0,0,19,110,207,221,41,11,171,244,173,71,2,0,17,
    123,25,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,6,0,0,78,238,254,196,18,69,81,94,255,94,0,0,102,255,60,0,59,251,135,0,0,90,
    167,3,0,0,91,159,0,0,0,140,246,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,30,124,164,140,53,0,0,
    0,64,205,107,57,87,192,107,0,11,199,43,75,129,95,70,192,35,76,143,51,204,109,218,105,122,96,100,112,82,174,0,
    161,105,123,94,76,141,52,204,107,217,169,197,24,11,199,44,79,133,112,126,33,0,0,63,205,112,64,103,177,12,0,0,
    0,29,120,158,129,40,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,149,236,177,2,0,0,25,225,247,235,47,0,0,92,248,132,242,119,0,0,179,216,45,197,
    209,2,30,240,221,141,208,245,57,109,252,199,187,196,249,139,199,218,25,0,15,195,228,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,48,225,235,233,208,103,0,52,244,178,84,209,239,24,52,244,173,72,205,227,14,52,244,252,250,254,167,5,52,244,147,
    3,127,248,77,52,244,171,61,168,249,81,52,244,255,254,237,152,8,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,4,6,0,0,0,50,188,249,
    252,197,31,25,226,232,109,73,128,44,105,253,118,0,0,0,0,132,255,72,0,0,0,0,110,253,109,0,0,0,0,32,
    233,224,86,50,106,39,0,65,208,254,254,215,36,0,0,1,20,21,2,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,234,224,178,51,0,56,255,
    166,126,229,243,34,56,255,100,0,56,255,132,56,255,100,0,7,255,161,56,255,100,0,49,255,136,56,255,155,108,219,248,
    42,56,255,255,244,197,65,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,236,236,236,30,56,255,166,108,108,14,56,255,145,74,71,
    0,56,255,255,255,246,0,56,255,110,16,15,0,56,255,155,90,90,19,56,255,255,255,255,54,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,236,
    236,236,30,56,255,166,108,108,14,56,255,145,74,71,0,56,255,255,255,246,0,56,255,110,16,15,0,56,255,100,0,0,
    0,56,255,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,6,5,0,0,0,60,205,254,252,197,24,27,242,219,87,74,145,36,114,255,68,0,
    0,0,0,141,255,27,25,216,216,84,119,255,65,11,113,255,100,35,248,206,61,81,255,100,0,79,228,255,255,218,57,0,
    0,1,27,20,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,52,236,92,0,55,236,87,56,255,100,0,60,255,94,56,255,145,74,117,255,94,56,255,
    255,255,255,255,94,56,255,110,16,72,255,94,56,255,100,0,60,255,94,56,255,100,0,60,255,94,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,92,56,255,100,56,255,
    100,56,255,100,56,255,100,56,255,100,56,255,100,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,50,
    236,94,54,255,102,54,255,102,54,255,102,54,255,102,54,255,102,62,255,98,195,255,50,212,110,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,48,225,135,1,93,229,148,52,244,147,96,242,167,7,
    52,244,222,242,166,10,0,52,244,255,232,51,0,0,52,244,210,235,212,35,0,52,244,147,76,237,212,29,52,244,147,0,
    78,241,214,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,47,223,143,0,0,0,51,242,155,0,0,0,51,242,155,0,0,0,51,242,155,0,
    0,0,51,242,155,0,0,0,51,242,191,90,90,61,51,242,255,255,255,175,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,48,228,228,49,0,49,228,228,48,53,247,255,145,1,144,255,247,53,53,247,203,213,62,213,202,247,53,53,247,133,215,
    193,216,132,247,53,53,247,115,131,255,133,113,247,53,53,247,115,39,154,40,113,247,53,53,247,115,0,0,0,113,247,53,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,188,0,37,236,87,56,255,255,66,40,255,94,56,255,
    222,187,40,255,94,56,255,110,250,94,255,94,56,255,80,158,214,255,94,56,255,80,39,253,255,94,56,255,80,0,171,255,
    94,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,6,3,0,0,0,0,63,203,252,248,174,31,0,31,234,218,89,114,240,197,3,109,253,
    101,0,3,162,245,52,134,255,64,0,0,129,249,76,113,254,95,0,2,157,246,56,38,239,208,66,92,234,208,5,0,79,
    221,255,253,195,42,0,0,0,3,24,19,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,48,225,235,234,211,111,0,52,244,187,101,202,246,
    63,52,244,147,0,122,251,92,52,244,222,185,240,234,35,52,244,211,150,128,41,0,52,244,147,0,0,0,0,52,244,147,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,6,4,0,0,0,0,63,203,252,248,177,33,0,31,234,218,89,114,240,200,
    3,109,253,101,0,3,162,246,53,134,255,63,0,0,129,249,75,113,254,88,0,2,157,245,52,39,239,205,66,92,234,201,
    3,0,78,219,254,255,202,36,0,0,0,2,25,154,222,37,0,0,0,0,0,13,89,61,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,48,225,235,233,205,92,0,52,244,187,
    111,224,235,14,52,244,147,7,185,232,12,52,244,239,228,241,92,0,52,244,189,139,244,163,0,52,244,147,5,162,245,58,
    52,244,147,0,54,246,171,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,6,4,0,0,5,170,252,254,218,23,78,255,113,71,129,23,83,255,136,52,2,0,
    9,185,255,255,217,28,0,0,34,123,255,121,66,120,52,84,255,116,58,228,255,255,209,22,0,1,19,25,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,227,236,236,236,
    236,184,104,108,239,214,108,84,0,0,228,184,0,0,0,0,228,184,0,0,0,0,228,184,0,0,0,0,228,184,0,0,
    0,0,228,184,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,52,236,92,0,107,236,39,56,255,100,0,116,255,42,56,255,100,0,116,
    255,42,56,255,100,0,116,255,42,51,255,106,0,122,255,37,15,248,190,58,202,242,6,0,106,246,255,243,93,0,0,0,
    8,30,6,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,187,200,22,0,14,179,213,116,253,72,0,47,247,146,36,241,158,2,128,246,63,0,186,218,
    48,199,214,3,0,98,250,143,245,126,0,0,30,228,252,237,52,0,0,0,166,255,194,3,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,147,215,20,23,201,194,13,25,227,128,107,253,54,58,238,231,47,73,251,88,
    55,248,111,100,210,210,85,130,246,36,8,237,165,160,144,164,147,179,224,1,0,188,212,229,87,106,221,220,168,0,0,131,
    255,240,44,55,249,254,112,0,0,80,248,207,21,29,217,244,65,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,106,231,89,0,72,230,124,7,197,221,62,210,211,14,0,54,237,239,242,70,0,0,0,170,255,190,1,
    0,0,62,239,232,244,79,0,10,204,217,54,203,218,18,128,249,84,0,67,245,151,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,190,212,9,
    0,177,220,63,255,126,78,255,110,0,166,245,223,210,4,0,27,243,255,63,0,0,0,182,230,0,0,0,0,182,230,0,
    0,0,0,182,230,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,121,236,236,236,236,169,56,108,108,180,255,116,0,0,34,240,182,1,0,6,203,
    228,21,0,0,143,252,62,0,0,78,254,192,90,90,74,158,255,255,255,255,210,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,15,56,56,18,68,255,218,70,68,255,40,0,68,255,40,0,68,
    255,40,0,68,255,40,0,68,255,40,0,68,255,40,0,68,255,210,66,17,64,64,21,0,0,0,0,0,0,0,0,0,
    0,0,0,0,202,15,0,154,83,0,82,155,0,15,222,0,0,194,43,0,122,115,0,50,187,0,1,201,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,24,56,56,10,89,223,255,44,0,64,255,44,0,64,255,44,0,64,255,44,0,64,
    255,44,0,64,255,44,0,64,255,44,85,215,255,44,27,64,64,11,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,77,235,115,0,0,0,50,233,121,229,81,0,3,139,48,0,28,149,13,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,164,164,164,164,122,62,62,62,62,46,0,0,0,0,0,0,0,0,0,0,47,125,19,0,
    0,1,129,137,3,0,0,3,27,5,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,4,50,76,59,3,0,58,236,206,248,177,0,10,43,80,165,255,14,92,254,187,
    205,255,26,153,239,10,162,255,26,68,247,249,191,255,26,0,13,16,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,16,56,12,0,0,0,72,255,54,0,0,0,72,255,59,69,35,0,72,
    255,218,243,248,53,72,255,106,16,241,159,72,255,60,0,212,183,72,255,138,51,248,146,72,255,188,255,229,32,0,0,0,
    22,7,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,7,66,70,13,23,219,250,236,126,128,255,49,0,23,157,244,0,0,0,114,255,91,28,46,10,180,255,255,
    116,0,0,19,22,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,6,
    56,23,0,0,0,26,255,104,0,26,72,36,255,104,32,238,246,215,255,104,129,254,34,76,255,104,154,246,0,32,255,104,
    117,255,73,111,255,104,17,214,255,188,255,104,0,4,25,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,10,68,62,3,0,25,223,230,237,
    185,2,129,251,58,96,255,66,157,252,220,220,220,83,115,252,48,4,70,23,11,184,255,253,228,30,0,0,20,22,1,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,4,36,56,1,167,251,228,54,230,209,50,
    206,255,255,254,21,225,192,0,21,225,192,0,21,225,192,0,21,225,192,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,25,71,14,50,20,34,239,
    246,214,255,104,131,254,34,76,255,104,153,246,0,33,255,104,108,255,103,140,255,104,10,184,246,162,255,101,6,75,22,124,
    255,58,9,229,255,240,126,0,0,0,7,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,16,56,12,0,0,0,
    72,255,54,0,0,0,72,255,58,68,38,0,72,255,218,251,248,38,72,255,115,48,255,101,72,255,57,23,255,108,72,255,
    54,22,255,108,72,255,54,22,255,108,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,16,56,12,72,255,54,24,84,18,72,255,54,72,255,54,72,255,54,72,255,54,72,255,54,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,15,56,12,70,255,56,23,84,18,70,255,56,70,255,56,70,255,56,70,255,56,70,255,
    56,107,255,36,255,171,0,9,0,0,0,0,0,0,0,0,0,0,0,0,0,0,14,54,23,0,0,0,65,245,105,0,
    0,0,65,245,105,3,37,50,65,245,107,105,243,122,65,245,201,236,114,0,65,245,252,223,38,0,65,245,142,212,212,29,
    65,245,105,46,223,211,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,16,56,
    12,72,255,54,72,255,54,72,255,54,72,255,54,72,255,54,72,255,54,72,255,54,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,14,50,17,70,23,9,73,24,0,74,255,222,251,228,201,251,230,9,74,255,107,92,255,110,87,255,53,74,255,
    56,72,255,60,68,255,60,74,255,54,72,255,58,68,255,60,74,255,54,72,255,58,68,255,60,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,14,50,14,68,38,0,72,255,218,251,248,38,72,255,115,48,255,101,72,255,
    57,23,255,108,72,255,54,22,255,108,72,255,54,22,255,108,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,10,69,64,5,0,
    26,224,244,248,207,11,130,253,32,64,255,98,157,242,0,21,255,125,116,255,68,99,255,83,12,188,255,254,166,3,0,0,
    22,18,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,14,50,15,69,35,0,72,255,218,243,248,53,72,255,106,16,241,159,72,255,60,0,212,183,
    72,255,138,51,248,146,72,255,188,255,229,32,72,255,54,22,7,0,70,250,53,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,25,70,14,50,20,32,238,246,214,
    255,104,129,254,34,76,255,104,154,246,0,32,255,104,117,255,73,111,255,104,17,214,255,188,255,104,0,4,25,26,255,104,
    0,0,0,25,250,102,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,14,50,15,69,
    72,255,214,255,72,255,145,17,72,255,59,0,72,255,54,0,72,255,54,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,43,77,54,7,87,253,208,237,94,134,227,
    69,22,15,37,199,250,251,93,44,26,8,217,167,108,253,253,245,79,0,11,30,8,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,26,172,60,0,75,255,122,45,226,255,254,226,38,255,90,0,38,255,90,
    0,32,255,135,37,2,188,253,196,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,16,50,9,6,50,18,84,255,43,32,255,94,84,255,42,32,255,94,84,
    255,43,38,255,94,68,255,104,132,255,94,9,219,255,184,255,94,0,6,24,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,41,37,3,2,35,
    45,150,227,32,26,214,171,63,244,95,76,247,80,3,206,181,168,220,9,0,112,246,248,132,0,0,39,228,235,53,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,34,39,0,35,30,0,44,29,136,231,0,211,185,8,249,
    111,76,255,45,238,237,61,255,50,17,253,156,182,208,159,242,3,0,210,247,126,151,248,184,0,0,150,255,70,95,255,124,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,35,45,6,6,44,36,77,245,111,109,245,80,0,140,243,
    243,143,0,0,53,235,236,56,0,7,189,219,219,193,8,129,240,66,65,239,133,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,42,
    37,2,2,36,44,152,227,33,27,216,166,57,243,104,72,246,78,1,192,192,167,220,9,0,91,244,250,133,0,0,19,214,
    236,55,0,1,19,193,189,4,0,35,239,226,63,0,0,2,10,2,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,26,50,50,50,29,131,254,254,255,145,0,0,150,239,42,0,116,250,67,0,81,253,144,
    48,27,158,255,255,255,146,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,31,56,1,0,0,93,254,222,3,0,0,157,214,0,0,0,0,166,200,0,0,0,88,230,162,0,0,
    0,179,253,111,0,0,0,0,178,197,0,0,0,0,161,205,0,0,0,0,130,247,136,2,0,0,13,114,139,2,0,0,
    0,0,0,0,0,0,0,0,0,0,0,60,2,0,234,8,0,234,8,0,234,8,0,234,8,0,234,8,0,234,8,0,
    234,8,0,234,8,0,234,8,0,57,2,0,0,0,0,0,0,0,0,0,0,0,0,0,52,35,0,0,0,0,204,255,
    114,0,0,0,0,191,179,0,0,0,0,176,187,0,0,0,0,139,240,98,1,0,0,89,253,196,3,0,0,173,200,0,
    0,0,0,181,183,0,0,0,124,239,151,0,0,0,130,119,19,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,4,136,205,147,67,108,55,23,141,72,142,215,171,19,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,
};
#endif
#endif


/* Geometry and proportional antialiasing match OoT P1.7, red instead of green. */
enum { MENU_BG=0x19090c, MENU_CARD=0x39151e, MENU_TEXT=0xf9eee7,
    MENU_DIM=0xc6a1a6, MENU_HELP=0x2b1017, MENU_HELP_TEXT=0xf0d9d7,
    MENU_ACCENT=0xf07475, MENU_SEL=0x83333e, MENU_TRACK=0x51242e,
    MENU_OFF=0x56424a, MENU_WARN=0xffb060, MENU_ON_TEXT=0x2d0e13 };
static uint32_t pixel(unsigned rgb){return 0xff000000u|((rgb&255)<<16)|(rgb&0xff00)|(rgb>>16);}
static void fill(uint32_t *p,int x,int y,int w,int h,unsigned rgb){
    uint32_t c=pixel(rgb);
    int l=clamp_int(x,0,WIDTH),r=clamp_int(x+w,0,WIDTH),t=clamp_int(y,0,HEIGHT),b=clamp_int(y+h,0,HEIGHT);
    for(int j=t;j<b;j++)for(int i=l;i<r;i++)p[j*WIDTH+i]=c;
}
static void rounded(uint32_t *p,int x,int y,int w,int h,int r,unsigned rgb){
    if(r>h/2)r=h/2;if(r>w/2)r=w/2;
    for(int i=0;i<r;i++){
        int dx=0,dy=r-i-1;
        while(dx<r&&(r-dx)*(r-dx)+dy*dy>r*r)dx++;
        fill(p,x+dx,y+i,w-2*dx,1,rgb);fill(p,x+dx,y+h-i-1,w-2*dx,1,rgb);
    }
    if(h>2*r)fill(p,x,y+r,w,h-2*r,rgb);
}
int banana_ui_text_width(const char *s){return rgds_menu_text_width(s);}
void banana_ui_label(uint32_t *p,int width,int height,int x,int y,const char *s,uint32_t rgb){
    if(!p||!s||width<=0||height<=0)return;
    for(;*s;s++){
        unsigned g=rgds_menu_char((unsigned char)*s),w=rgds_menu_width[g],off=rgds_menu_offset[g];
        for(unsigned j=0;j<RGDS_MENU_FONT_HGT;j++)for(unsigned i=0;i<w;i++){
            unsigned a=rgds_menu_alpha[off+j*w+i];if(!a)continue;
            int xx=x+(int)i,yy=y+(int)j;if(xx<0||xx>=width||yy<0||yy>=height)continue;
            uint8_t *q=(uint8_t *)(p+(size_t)yy*width+xx);
            q[0]=(uint8_t)((((rgb>>16)&255u)*a+q[0]*(255-a)+127)/255);
            q[1]=(uint8_t)((((rgb>>8)&255u)*a+q[1]*(255-a)+127)/255);
            q[2]=(uint8_t)(((rgb&255u)*a+q[2]*(255-a)+127)/255);q[3]=255;
        }
        x+=(int)w;
    }
}
static void text_at(uint32_t *p,int width,int x,int y,const char *s,uint32_t rgb){
    banana_ui_label(p,width,width==WIDTH?HEIGHT:BANANA_PERF_HEIGHT,x,y,s,rgb);
}
static void label(uint32_t *p,int x,int y,const char *s,unsigned c){text_at(p,WIDTH,x,y,s,c);}
static void centered(uint32_t *p,int x,int y,int w,const char *s,unsigned c){
    int left=x+(w-rgds_menu_text_width(s))/2;label(p,left<x?x:left,y,s,c);
}
static void help_text(uint32_t *p,const char *s){
    for(int j=0;*s&&j<2;j++){
        char line[96];size_t n=0,last=0;int w=0;
        while(s[n]&&n<sizeof line-1){
            int a=rgds_menu_width[rgds_menu_char((unsigned char)s[n])];
            if(w+a>300)break;w+=a;if(s[n]==' ')last=n;n++;
        }
        if(s[n]&&last)n=last;if(!n)return;
        memcpy(line,s,n);line[n]=0;label(p,10,179+12*j,line,MENU_HELP_TEXT);
        s+=n;while(*s==' ')s++;
    }
}
static const char *detail(int k,char text[24]){
    int v=value_of(&menu.draft,k);
    if(k==ORIGINAL)return "30 FPS";
    if(k==RECOMMENDED)return "60 FPS";
    if(k==MY_SETUP){
        if(!menu.draft.custom_valid)return "Not saved";
        snprintf(text,24,"%s/%u",banana_resolutions[menu.draft.custom.resolution].label,menu.draft.custom.fps);return text;
    }
    if(k==RESOLUTION)return banana_resolutions[v].label;
    if(k==FPS)return v?"60 FPS":"30 FPS";
    if(k==FILTERING)return v?"3-point":"Pixel";
    if(k==PROFILER)return v==2?"Detailed":v==1?"Simple":"Off";
    if(k==MAPPING)return "Configure";
    if(k==RESTORE)return "Restore";
    if(k>=MAP_FIRST)return action_name(v);
    if(options[k].kind==TOGGLE)return v?"On":"Off";
    if(k==DEADZONE)snprintf(text,24,"%d",v);
    else if(k==RUMBLE)snprintf(text,24,"%d%%",v);
    else snprintf(text,24,"%d%%",(v*100+MAX_VOLUME/2)/MAX_VOLUME);
    return text;
}
int banana_menu_dirty(void){return menu.changed;}
int banana_menu_is_open(void){return menu.open;}
int banana_menu_overlay_kind(void){return menu.open?2:touch_fallback()?1:0;}
static void draw_dialog(uint32_t *p){
    char b[80];
    rounded(p,9,42,302,168,10,MENU_CARD);
    if(menu.dialog==DIALOG_RESTORE){
        centered(p,12,55,296,"Restore controls?",MENU_ACCENT);
        centered(p,12,83,296,"Restore buttons and stick deadzone.",MENU_TEXT);
        centered(p,12,103,296,"Other preferences stay unchanged.",MENU_TEXT);
        centered(p,12,123,296,"Start applies after confirmation.",MENU_DIM);
    }else{
        snprintf(b,sizeof b,"Assign %s",pad_name(menu.map_key));
        centered(p,12,55,296,b,MENU_ACCENT);
        if(menu.dialog==DIALOG_SWAP){
            snprintf(b,sizeof b,"%s is assigned to %s.",action_name(menu.pick),pad_name(menu.conflict));
            centered(p,12,82,296,b,MENU_TEXT);
            int old=banana_binding_action(&menu.draft,menu.map_key);
            snprintf(b,sizeof b,"%s becomes %s.",pad_name(menu.conflict),action_name(old));
            centered(p,12,105,296,b,MENU_TEXT);
            centered(p,12,128,296,old<0?"Move assignment or cancel?":"Swap buttons or cancel?",MENU_DIM);
        }else{
            centered(p,12,83,296,"Choose a game action",MENU_DIM);
            rounded(p,24,107,272,35,8,MENU_TRACK);
            centered(p,25,118,32,"<",MENU_ACCENT);centered(p,60,118,200,action_name(menu.pick),MENU_TEXT);
            centered(p,263,118,32,">",MENU_ACCENT);
            if(menu.error==3)centered(p,12,149,296,"Conflicting or full bindings; unbind first.",MENU_WARN);
        }
    }
    rounded(p,20,170,134,33,10,MENU_TRACK);rounded(p,166,170,134,33,10,MENU_ACCENT);
    centered(p,20,180,134,"B Cancel",MENU_TEXT);
    centered(p,166,180,134,menu.dialog==DIALOG_SWAP?"A Confirm":menu.dialog==DIALOG_RESTORE?"A Restore":"A Select",MENU_ON_TEXT);
}
void banana_menu_draw(uint32_t *p){
    menu.changed=0;
    if(!menu.open){
        if(touch_fallback()){
            rounded(p,2,2,78,17,8,MENU_CARD);centered(p,2,4,78,"Settings",MENU_TEXT);
        }
        return;
    }
    normalize();int n=count_rows(menu.tab);
    fill(p,0,0,320,240,MENU_BG);
    label(p,8,3,menu.tab==MAPPING_TAB?"Button mapping":"Settings",MENU_TEXT);
    char status[48];
    snprintf(status,sizeof status,"Preset: %s",profiles[banana_image_profile(menu.draft.image)]);
    label(p,312-rgds_menu_text_width(status),3,status,MENU_ACCENT);
    if(menu.dialog){draw_dialog(p);return;}
    if(menu.tab!=MAPPING_TAB){
        for(int i=0;i<TAB_COUNT;i++){
            int x=4+i*63,y=22;
            rounded(p,x,y,60,17,8,i==menu.tab?MENU_ACCENT:MENU_CARD);
            centered(p,x,y+2,60,tabs[i],i==menu.tab?MENU_ON_TEXT:MENU_HELP_TEXT);
        }
    }else label(p,8,23,"Choose a physical button",MENU_DIM);
    char range[48];int last=clamp_int(menu.scroll+ROWS,0,n);
    int k=option_at(menu.tab,menu.row);
    snprintf(range,sizeof range,"%d-%d/%d",n?menu.scroll+1:0,last,n);
    label(p,8,38,range,MENU_DIM);label(p,250,38,menu.tab==MAPPING_TAB?"B Back":"L/R tabs",MENU_DIM);
    rounded(p,3,49,313,129,7,MENU_CARD);
    for(int vis=0;vis<ROWS&&menu.scroll+vis<n;vis++){
        int o=option_at(menu.tab,menu.scroll+vis),y=LIST_Y+vis*ROW_H,selected=menu.scroll+vis==menu.row;
        int v=value_of(&menu.draft,o);const struct Option *opt=&options[o];char buf[24];const char *str=detail(o,buf);
        if(selected)rounded(p,5,y,279,15,5,MENU_SEL);
        label(p,10,y+1,opt->label,selected?0xffffff:MENU_TEXT);
        if(opt->kind==PROFILE){
            if(banana_image_profile(menu.draft.image)==o-ORIGINAL)label(p,145,y+1,"*",MENU_ACCENT);
            label(p,282-rgds_menu_text_width(str),y+1,str,MENU_TEXT);
        }else if(opt->kind==ACTION||opt->kind==MAP_ROW){
            if(opt->kind==MAP_ROW&&v!=value_of(&menu.live,o))label(p,158,y+1,"*",MENU_ACCENT);
            rounded(p,168,y+1,116,14,7,MENU_TRACK);centered(p,168,y+1,116,str,MENU_TEXT);
        }else{
            if(v!=value_of(&menu.live,o))label(p,158,y+1,"*",MENU_ACCENT);
            if(opt->kind==TOGGLE){
                label(p,208,y+1,str,v?MENU_ACCENT:MENU_DIM);
                rounded(p,245,y+1,37,13,6,v?MENU_ACCENT:MENU_OFF);
                rounded(p,v?270:247,y+3,10,9,4,0xffffff);
            }else if(opt->kind==SLIDER){
                int f=(clamp_int(v,opt->lo,opt->hi)-opt->lo)*62/(opt->hi-opt->lo);
                rounded(p,174,y+6,62,4,2,MENU_TRACK);
                if(f>0)rounded(p,174,y+6,f,4,2,MENU_ACCENT);
                rounded(p,170+f,y+3,8,10,4,MENU_ACCENT);
                label(p,282-rgds_menu_text_width(str),y+1,str,MENU_TEXT);
            }else{
                rounded(p,168,y+1,116,14,7,MENU_TRACK);
                centered(p,168,y+1,19,"<",MENU_ACCENT);
                centered(p,187,y+1,78,str,MENU_TEXT);
                centered(p,265,y+1,19,">",MENU_ACCENT);
            }
        }
    }
    if(max_scroll()){
        rounded(p,286,50,30,28,7,menu.scroll?MENU_SEL:MENU_HELP);
        rounded(p,286,150,30,28,7,menu.scroll<max_scroll()?MENU_SEL:MENU_HELP);
        centered(p,286,57,30,"Up",MENU_ACCENT);centered(p,286,157,30,"Dn",MENU_ACCENT);
        rounded(p,298,78,6,72,3,MENU_TRACK);
        int thumb=72*ROWS/n;if(thumb<8)thumb=8;
        rounded(p,298,78+(72-thumb)*menu.scroll/max_scroll(),6,thumb,3,MENU_ACCENT);
    }
    rounded(p,4,179,312,35,5,MENU_HELP);
    if(k>=0)help_text(p,k==MY_SETUP&&!menu.draft.custom_valid?"Change Display and apply to remember your own setup.":options[k].help);
    if(menu.error)label(p,10,202,menu.error==2?"Resolution unavailable":"Save failed - retry",MENU_WARN);
    else if(dirty())label(p,10,202,"* Unsaved changes - Start applies",MENU_ACCENT);
    else label(p,10,202,"D-pad: navigate   A: edit",MENU_DIM);
    rounded(p,4,FOOTER_Y,102,23,11,MENU_TRACK);
    centered(p,4,221,102,menu.tab==MAPPING_TAB?"B Back":"B Cancel",MENU_TEXT);
    centered(p,110,221,100,menu.tab==MAPPING_TAB?"A Edit":"L/R Tabs",MENU_DIM);
    rounded(p,214,FOOTER_Y,102,23,11,MENU_ACCENT);centered(p,214,221,102,"Start Apply",MENU_ON_TEXT);
}

static char perf_game[48]="Logic -- Hz";
static char perf_swaps[48]="Presentation --/s host";
static unsigned overlay_steps,overlay_swaps,overlay_mode;
static int overlay_dirty=1,perf_log_enabled=-1;
void banana_perf_step(void){
    if(perf_log_enabled<0)perf_log_enabled=getenv("BANANA_PERF_LOG")!=NULL;
    if(overlay_mode!=configBananaOverlay){
        overlay_mode=configBananaOverlay;overlay_dirty=1;overlay_from=0;
        snprintf(perf_game,sizeof perf_game,"Logic -- Hz");
        snprintf(perf_swaps,sizeof perf_swaps,"Presentation --/s host");
    }
    /* Like OoT, Off does not sample time unless diagnostic logging is requested. */
    if(!overlay_mode&&!perf_log_enabled)return;
    uint64_t now=SDL_GetTicks64();
    if(overlay_mode){
        if(!overlay_from){
            overlay_from=now;overlay_steps=overlay_swaps=0;overlay_dirty=1;
            snprintf(perf_game,sizeof perf_game,"Logic -- Hz");
            snprintf(perf_swaps,sizeof perf_swaps,"Presentation --/s host");
        }
        else if(now-overlay_from>=1000){
            double elapsed=(now-overlay_from)/1000.0;
            snprintf(perf_game,sizeof perf_game,"Logic %.1f Hz",overlay_steps/elapsed);
            snprintf(perf_swaps,sizeof perf_swaps,"Presentation %.1f/s host",overlay_swaps/elapsed);
            overlay_from=now;overlay_steps=overlay_swaps=0;overlay_dirty=1;
        }
        overlay_steps++;
    }else overlay_from=0;
    if(!perf_log_enabled)return;
    if(!perf_from){perf_from=now;steps=swaps=bottom=0;}
    if(now-perf_from>=5000){
        double elapsed=(now-perf_from)/1000.0;
        fprintf(stderr,"BANANA-PERF: %.2f s game/s=%.2f top-swaps/s=%.2f bottom-writes/s=%.2f\n",
                elapsed,steps/elapsed,swaps/elapsed,bottom/elapsed);
        perf_from=now;steps=swaps=bottom=0;
    }
    steps++;
}

void banana_perf_swap(void) {
    if(perf_from)++swaps;
    if(overlay_mode&&overlay_from)++overlay_swaps;
}
void banana_perf_bottom(void) { if(perf_from)++bottom; }

const uint32_t *banana_perf_pixels(int *changed){
    static uint32_t pixels[BANANA_PERF_WIDTH*BANANA_PERF_HEIGHT];
    static unsigned last_generation;
    char lines[6][48];
    unsigned generation=0;
    if(overlay_mode==BANANA_OVERLAY_DETAILED){
        generation=banana_profile_overlay_lines(lines);
        if(last_generation!=generation)overlay_dirty=1;
    }
    last_generation=generation;
    *changed=overlay_dirty;
    if(overlay_dirty){
        unsigned height=overlay_mode==BANANA_OVERLAY_DETAILED?BANANA_PERF_HEIGHT:33;
        for(unsigned i=0;i<sizeof pixels/sizeof pixels[0];i++)
            pixels[i]=i/BANANA_PERF_WIDTH>=height?0:i%BANANA_PERF_WIDTH<3?0xff4036a3:0xdc1c101a;
        text_at(pixels,BANANA_PERF_WIDTH,9,3,perf_swaps,0xffeadb);
        text_at(pixels,BANANA_PERF_WIDTH,9,17,perf_game,0xffeadb);
        if(overlay_mode==BANANA_OVERLAY_DETAILED)
            for(unsigned i=0;i<6;i++)text_at(pixels,BANANA_PERF_WIDTH,9,33+13*i,lines[i],0xffeadb);
        overlay_dirty=0;
    }
    return pixels;
}
