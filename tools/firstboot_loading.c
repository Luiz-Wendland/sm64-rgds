// SPDX-License-Identifier: GPL-3.0-or-later
/* First-time setup view adapted from the OoT RG DS prep_view.py layout.
 * The parent owns presentation only; the child owns all verification/storage.
 * No retail artwork, loading-time renderer changes, or simulated percentages.
 */
#define _POSIX_C_SOURCE 200809L
#include <SDL2/SDL.h>
#include <errno.h>
#include <glob.h>
#include <limits.h>
#include <inttypes.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#define RGDS_MENU_FONT_BITMAP
#include "firstboot_font.h"

enum { W=320,H=240 };
enum { BG=0x19090c,CARD=0x39151e,ACCENT=0xf07475,WHITE=0xf9eee7,
    MUTED=0xc6a1a6,LINE=0x65333e,TRACK=0x51242e,INNER=0x2b1017,
    GOOD=0x9ad4a1,WARN=0xffb060 };
struct Counter {uint64_t done,total;};
struct View {
    int phase,ready,error,changed;
    struct Counter objects,search,segments,verify;
    int error_code; /* 1 ROM, 2 storage, 3 other */
};
static struct View state;
static uint32_t pixels[W*H*2];
static uint32_t *canvas=pixels;
static volatile sig_atomic_t interrupted;
static void stop(int sig){interrupted=sig;}
static SDL_Window *window;
static SDL_Renderer *renderer;
static SDL_Texture *texture;
static SDL_GameController *pads[16];
static unsigned pad_count;
static int video_tried,stacked;
static int lower_visible=-1;
static uint64_t last_panel_probe;
static const char *const video_vars[]={"SDL_VIDEODRIVER","SDL_BANANA_PANELS","EGL_PLATFORM"};
static char *video_original[3];
static int video_environment_saved;
static int save_video_environment(void){
    for(unsigned i=0;i<3;i++){
        const char *v=getenv(video_vars[i]);
        if(v&&!(video_original[i]=strdup(v))){
            for(unsigned j=0;j<i;j++){free(video_original[j]);video_original[j]=NULL;}
            return 0;
        }
    }
    video_environment_saved=1;return 1;
}
static void restore_video_environment(void){
    if(!video_environment_saved)return;
    for(unsigned i=0;i<3;i++){
        if(video_original[i])setenv(video_vars[i],video_original[i],1);
        else unsetenv(video_vars[i]);
    }
}

static uint64_t started;
struct Action {const char *first,*second;};
static const struct Action phases[]={
    {"Verifying","files"},{"Verifying","local resources"},
    {"Preparing","game data"},{"Rebuilding","vertices"},
    {"Rebuilding","data tables"},{"Rebuilding","display lists"},
    {"Preparing scripts","and animations"},{"Rebuilding","game data"},
    {"Preparing","textures and audio"},{"Verifying","and saving"}
};
static uint64_t mono_ms(void){
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)!=0)return 0;
    return (uint64_t)t.tv_sec*1000u+(uint64_t)t.tv_nsec/1000000u;
}
static uint32_t rgb(unsigned c){return UINT32_C(0xff000000)|((c&255u)<<16)|(c&0xff00u)|(c>>16);}
static void fill(int x,int y,int w,int h,unsigned c){
    int l=x<0?0:x,r=x+w>W?W:x+w,t=y<0?0:y,b=y+h>H?H:y+h;
    uint32_t v=rgb(c);
    for(int j=t;j<b;j++)for(int i=l;i<r;i++)canvas[j*W+i]=v;
}
static void roundrect(int x,int y,int w,int h,int r,unsigned c){
    for(int i=0;i<r;i++){
        int dx=0,dy=r-i-1;
        while(dx<r&&(r-dx)*(r-dx)+dy*dy>r*r)dx++;
        fill(x+dx,y+i,w-2*dx,1,c);
        fill(x+dx,y+h-i-1,w-2*dx,1,c);
    }
    fill(x,y+r,w,h-2*r,c);
}
/* Add the Portuguese marks to the existing bitmap glyphs, without
 * changing the in-game menu font or introducing a runtime font dependency.
 * Width and painting share the same UTF-8 decoder. */
enum { PLAIN,ACUTE,GRAVE,TILDE,CIRCUMFLEX,CEDILLA };
struct Glyph {unsigned index,mark;};
static struct Glyph glyph(const char **text){
    const unsigned char *p=(const unsigned char *)*text;
    unsigned ch=*p++,mark=PLAIN;
    if(ch==0xc3&&*p>=0x80&&*p<=0xbf){
        unsigned latin=*p++;
        switch(latin){
        case 0xa0:ch='a';mark=GRAVE;break;
        case 0xa1:ch='a';mark=ACUTE;break;
        case 0xa2:ch='a';mark=CIRCUMFLEX;break;
        case 0xa3:ch='a';mark=TILDE;break;
        case 0xa7:ch='c';mark=CEDILLA;break;
        case 0xa9:ch='e';mark=ACUTE;break;
        case 0xaa:ch='e';mark=CIRCUMFLEX;break;
        case 0xad:ch='i';mark=ACUTE;break;
        case 0xb3:ch='o';mark=ACUTE;break;
        case 0xb4:ch='o';mark=CIRCUMFLEX;break;
        case 0xb5:ch='o';mark=TILDE;break;
        case 0xba:ch='u';mark=ACUTE;break;
        default:ch='?';break;
        }
    }else if(ch>=0x80){
        while((*p&0xc0)==0x80)p++;
        ch='?';
    }
    *text=(const char *)p;
    return (struct Glyph){rgds_menu_char((unsigned char)ch),mark};
}
static int width(const char *s,int scale){
    int w=0;while(*s)w+=rgds_menu_width[glyph(&s).index];
    return w*scale;
}
static unsigned accent_alpha(struct Glyph g,unsigned w,unsigned x,unsigned y,unsigned original){
    if(g.mark==PLAIN)return original;
    int dx=(int)x-(int)(w/2);
    if(g.mark==ACUTE&&g.index=='i'-32&&y>=2&&y<=4)original=0;
    unsigned a=0;
    switch(g.mark){
    case ACUTE:
        if((y==1&&dx==0)||(y==2&&dx==-1))a=230;
        break;
    case GRAVE:
        if((y==1&&dx==-1)||(y==2&&dx==0))a=230;
        break;
    case TILDE:
        if((y==1&&(dx==-2||dx==-1||dx==1))||
           (y==2&&(dx==-2||dx==0||dx==1)))a=220;
        break;
    case CIRCUMFLEX:
        if((y==1&&dx==0)||(y==2&&(dx==-1||dx==1)))a=230;
        break;
    case CEDILLA:
        if((y==11&&dx==0)||(y==12&&(dx==-1||dx==0)))a=230;
        break;
    default:break;
    }
    return a>original?a:original;
}
static void text(int x,int y,const char *s,unsigned c,int scale){
    while(*s){
        struct Glyph g=glyph(&s);
        unsigned w=rgds_menu_width[g.index],off=rgds_menu_offset[g.index];
        for(unsigned j=0;j<RGDS_MENU_FONT_HGT;j++)for(unsigned i=0;i<w;i++){
            unsigned a=accent_alpha(g,w,i,j,rgds_menu_alpha[off+j*w+i]);if(!a)continue;
            for(int dy=0;dy<scale;dy++)for(int dx=0;dx<scale;dx++){
                int xx=x+(int)i*scale+dx,yy=y+(int)j*scale+dy;
                if(xx<0||xx>=W||yy<0||yy>=H)continue;
                uint8_t *q=(uint8_t *)(canvas+yy*W+xx);
                q[0]=(uint8_t)((((c>>16)&255u)*a+q[0]*(255-a)+127)/255);
                q[1]=(uint8_t)((((c>>8)&255u)*a+q[1]*(255-a)+127)/255);
                q[2]=(uint8_t)(((c&255u)*a+q[2]*(255-a)+127)/255);q[3]=255;
            }
        }
        x+=(int)w*scale;
    }
}
static void centered(int y,const char *s,unsigned c,int scale){text((W-width(s,scale))/2,y,s,c,scale);}
static void right(int x,int y,const char *s,unsigned c){text(x-width(s,1),y,s,c,1);}
static void base(unsigned edge){
    fill(0,0,W,H,BG);roundrect(10,10,300,220,8,CARD);
    fill(20,10,280,2,edge);
}
static unsigned pct(struct Counter v){
    return v.total?(unsigned)(v.done*100/v.total):0;
}
static void bar(int x,int y,int w,int h,struct Counter v,unsigned c,uint64_t tick){
    fill(x,y,w,h,TRACK);
    if(v.total){
        int n=(int)(v.done*(uint64_t)w/v.total);
        if(n>0)fill(x,y,n,h,c);
    }else{
        int n=w/5,p=(int)(tick/100%(uint64_t)(2*(w-n)));
        if(p>w-n)p=2*(w-n)-p;
        fill(x+p,y,n,h,c);
    }
}
struct Progress {
    struct Action action;
    struct Counter main;
    const char *unit;
    int searching;
};
static struct Progress current_progress(void){
    int phase=state.phase>=0&&state.phase<=9?state.phase:0;
    struct Progress v={phases[phase],state.objects,phase==2?"groups":phase==8?"files":"items",0};
    if(state.ready){
        v.action=(struct Action){"Ready","Starting the game"};
        v.main=(struct Counter){1,1};
    }else if(state.verify.total){
        v.action=(struct Action){"Verifying","game data"};
        v.main=state.verify;v.unit="checks";
    }else if(state.segments.total){
        v.action=(struct Action){"Decompressing","the ROM"};
        v.main=state.segments;v.unit="blocks";
    }else v.searching=state.search.total!=0;
    return v;
}
static void error_panel(void){
    base(WARN);text(20,18,"Preparation failed",WARN,2);fill(20,48,280,1,LINE);
    if(state.error_code==1){
        text(20,60,"ROM missing or incorrect",WHITE,1);
        text(20,82,"Use Super Mario 64 USA (z64).",MUTED,1);
        text(20,99,"File: baserom.us.z64",MUTED,1);
        text(20,116,"Place the ROM beside game.elf.",MUTED,1);
    }else if(state.error_code==2){
        text(20,60,"Unable to write to the SD card",WHITE,1);
        text(20,82,"Check available storage",MUTED,1);
        text(20,99,"and make sure the card is writable.",MUTED,1);
    }else{
        text(20,60,"Game data could not be verified.",WHITE,1);
        text(20,82,"The game will not start.",MUTED,1);
        text(20,99,"See launch.log for details.",MUTED,1);
    }
    text(20,145,"Fix the problem, then try again.",MUTED,1);
    roundrect(20,170,136,32,6,ACCENT);roundrect(164,170,136,32,6,TRACK);
    text(88-width("A Retry",1)/2,179,"A Retry",BG,1);
    text(232-width("B Back",1)/2,179,"B Back",WHITE,1);
}
/* Show exactly one primary progress domain, plus a subordinate search
 * only when a real inner search is active. Never show an install-wide
 * percentage derived from a per-phase counter. */
static void centered_fit(int y,const char *s,unsigned c,int max_width){
    centered(y,s,c,width(s,2)<=max_width?2:1);
}
static void cover_panel(void){
    base(ACCENT);
    roundrect(134,25,52,52,26,ACCENT);centered(32,"M",BG,3);
    centered(87,"SUPER MARIO 64",WHITE,2);
    fill(43,122,234,1,LINE);
    centered(139,state.ready?"Ready":"First Launch",ACCENT,2);
    centered(177,state.ready?"Starting the game...":"Follow the progress below.",MUTED,1);
    centered(203,"Keep your device powered on.",MUTED,1);
}
static void progress_panel(uint64_t elapsed,int upper){
    if(state.error){error_panel();return;}
    base(ACCENT);
    if(upper){
        roundrect(21,20,30,30,15,ACCENT);text(36-width("M",2)/2,23,"M",BG,2);
        text(61,22,"First Launch",WHITE,2);
    }else centered(22,"Preparing assets",WHITE,2);
    fill(20,55,280,1,LINE);
    roundrect(20,66,280,148,8,INNER);
    struct Progress v=current_progress();
    centered_fit(77,v.action.first,state.ready?GOOD:WHITE,260);
    centered_fit(105,v.action.second,state.ready?GOOD:WHITE,260);
    bar(28,137,264,13,v.main,state.ready?GOOD:ACCENT,elapsed);
    if(state.ready)centered(158,"Game data ready",GOOD,2);
    else if(v.main.total){
        char count[96];
        snprintf(count,sizeof count,"%" PRIu64 " of %" PRIu64 " %s",v.main.done,v.main.total,v.unit);
        centered_fit(156,count,WHITE,264);
    }else centered(160,"Working...",MUTED,1);
    if(v.searching){
        char count[24];
        snprintf(count,sizeof count,"%u%%",pct(state.search));
        text(28,184,"ROM search",MUTED,1);right(292,184,count,ACCENT);
        bar(28,199,264,5,state.search,ACCENT,elapsed);
    }else if(!state.ready){
        centered(190,v.main.total&&v.main.done==v.main.total?
                 "Finishing this step...":"Keep your device powered on.",MUTED,1);
    }
}
/* BananaOS maps DSI-1 (the physical lower panel) through the device-tree
 * backlight phandle, as in one-panel. Confirm actual light, not merely
 * stacked SDL output. Unknown/off always keeps progress on the upper
 * display. Never write sysfs or clear the firmware marker here. */
static int join_path(char *out,size_t n,const char *base,const char *suffix){
    int len=snprintf(out,n,"%s/%s",base,suffix);
    return len>=0&&(size_t)len<n;
}
static int read_cell(const char *path,unsigned char value[4]){
    FILE *f=fopen(path,"rb");if(!f)return 0;
    int ok=fread(value,1,4,f)==4&&fgetc(f)==EOF&&!ferror(f);
    fclose(f);return ok;
}
static int read_number(const char *path,int *value){
    FILE *f=fopen(path,"r");if(!f)return 0;
    int ok=fscanf(f,"%d",value)==1&&*value>=0;
    fclose(f);return ok;
}
static int panel_visible_at(const char *dt,const char *sys,const char *marker){
    if(access(marker,F_OK)==0)return 0;
    char path[PATH_MAX],pattern[PATH_MAX],base[PATH_MAX];
    unsigned char wanted[4],found[4];
    if(!join_path(path,sizeof path,dt,"dsi@fe060000/panel@0/backlight")||
       !read_cell(path,wanted)||!join_path(pattern,sizeof pattern,dt,"backlight*/phandle"))return -1;
    glob_t matches={0};
    if(glob(pattern,0,NULL,&matches)!=0){globfree(&matches);return -1;}
    int visible=-1;
    unsigned seen=0;
    for(size_t i=0;i<matches.gl_pathc;i++){
        const char *p=matches.gl_pathv[i];
        if(!read_cell(p,found)||memcmp(wanted,found,4))continue;
        if(++seen!=1){visible=-1;break;}
        const char *name=p+strlen(dt)+1;
        const char *end=strchr(name,'/');
        if(!end||end==name||(size_t)(end-name)>=sizeof base)continue;
        size_t n=(size_t)(end-name);memcpy(base,name,n);base[n]=0;
        char dir[PATH_MAX];int power,brightness;
        if(!join_path(dir,sizeof dir,sys,base)||!join_path(path,sizeof path,dir,"bl_power")||
           !read_number(path,&power))continue;
        if(power!=0){visible=0;continue;}
        if(join_path(path,sizeof path,dir,"actual_brightness")&&read_number(path,&brightness))
            visible=brightness>0;
    }
    globfree(&matches);return visible;
}
static void probe_lower(uint64_t now){
    if(!stacked)return;
    if(last_panel_probe&&now-last_panel_probe<1000)return;
    int first=!last_panel_probe;
    last_panel_probe=now;
    int visible=panel_visible_at("/proc/device-tree","/sys/class/backlight","/run/banana/panel-off");
    if(first||visible!=lower_visible){
        lower_visible=visible;state.changed=1;
        fprintf(stderr,"BANANA-LOADING: lower backlight %s; upper %s\n",
                visible==1?"on":visible==0?"off":"unknown",visible==1?"cover":"progress fallback");
    }
}
static void compose(uint64_t elapsed,int stack,int visible){
    canvas=pixels;
    if(stack){
        if(state.error||visible!=1)progress_panel(elapsed,1);
        else cover_panel();
        canvas=pixels+W*H;
    }
    progress_panel(elapsed,!stack);canvas=pixels;
}
static void close_video(void){
    for(unsigned i=0;i<pad_count;i++)SDL_GameControllerClose(pads[i]);
    pad_count=0;
    if(texture)SDL_DestroyTexture(texture);
    if(renderer)SDL_DestroyRenderer(renderer);
    if(window)SDL_DestroyWindow(window);
    texture=NULL;renderer=NULL;window=NULL;stacked=0;lower_visible=-1;last_panel_probe=0;
    SDL_Quit();
    restore_video_environment();
}
static void refresh_pads(void){
    for(unsigned i=0;i<pad_count;i++)SDL_GameControllerClose(pads[i]);
    pad_count=0;
    int n=SDL_NumJoysticks();
    for(int i=0;i<n&&pad_count<sizeof pads/sizeof pads[0];i++){
        if(SDL_IsGameController(i)){
            SDL_GameController *p=SDL_GameControllerOpen(i);
            if(p)pads[pad_count++]=p;
        }
    }
}
static int try_video(int stack){
    if(stack){
        SDL_setenv("SDL_VIDEODRIVER","offscreen",1);
        SDL_setenv("SDL_BANANA_PANELS","stack",1);
        SDL_setenv("EGL_PLATFORM","",1);
    }
    if(SDL_Init(SDL_INIT_VIDEO)!=0)return 0;
    SDL_DisplayMode mode={0};
    int w=W,h=H;
    if(SDL_GetCurrentDisplayMode(0,&mode)==0&&mode.w>0&&mode.h>0){w=mode.w;h=mode.h;}
    window=SDL_CreateWindow("SM64 - Preparing assets",SDL_WINDOWPOS_CENTERED,SDL_WINDOWPOS_CENTERED,
                            w,h,SDL_WINDOW_FULLSCREEN_DESKTOP);
    if(!window)return 0;
    renderer=SDL_CreateRenderer(window,-1,stack?SDL_RENDERER_ACCELERATED:SDL_RENDERER_SOFTWARE);
    if(!renderer&&!stack)renderer=SDL_CreateRenderer(window,-1,0);
    if(!renderer)return 0;
    if(SDL_GetRendererOutputSize(renderer,&w,&h)!=0||w<=0||h<=0)return 0;
    stacked=stack&&(int64_t)h*4>=(int64_t)w*5;
    if(stack&&!stacked)return 0;
    if(SDL_RenderSetLogicalSize(renderer,W,stacked?H*2:H)!=0)return 0;
    SDL_SetHint(SDL_HINT_RENDER_SCALE_QUALITY,"0");
    texture=SDL_CreateTexture(renderer,SDL_PIXELFORMAT_RGBA32,SDL_TEXTUREACCESS_STREAMING,W,stacked?H*2:H);
    if(!texture)return 0;
    SDL_ShowCursor(SDL_DISABLE);
    const char *driver=SDL_GetCurrentVideoDriver();
    if(driver&&strcmp(driver,"dummy")&&SDL_InitSubSystem(SDL_INIT_GAMECONTROLLER)==0){
        const char *mapping=",retrogame_joypad,a:b1,b:b0,back:b8,guide:b10,dpdown:b14,dpleft:b15,dpright:b16,dpup:b13,leftshoulder:b4,leftstick:b11,lefttrigger:b6,leftx:a0,lefty:a1,rightshoulder:b5,rightstick:b12,righttrigger:b7,start:b9,x:b2,y:b3,platform:Linux,";
        char full[512];
        const char *guids[]={"190000004b4800000111000000010000","19009b4d4b4800000111000000010000"};
        for(unsigned i=0;i<2;i++){snprintf(full,sizeof full,"%s%s",guids[i],mapping);SDL_GameControllerAddMapping(full);}
        refresh_pads();
    }
    fprintf(stderr,"BANANA-LOADING: %s %s\n",driver?driver:"unknown",stacked?"stacked":"single");
    probe_lower(mono_ms());
    return 1;
}
static void open_video(void){
    if(video_tried++)return;
    const char *driver=getenv("SDL_VIDEODRIVER"),*force=getenv("BANANA_LOADING_STACK");
    int board=access("/etc/banana/board",F_OK)==0;
    const char *second=getenv("BANANA_SECOND");
    int allow_stack=board&&(!second||strcmp(second,"0"))&&
        (!driver||!strcmp(driver,"kmsdrm")||!strcmp(driver,"offscreen"))&&(!force||strcmp(force,"0"));
    if(allow_stack){
        if(try_video(1))return;
        fprintf(stderr,"BANANA-LOADING: stacked video unavailable; trying original single-panel path\n");
        close_video();
        SDL_setenv("SDL_VIDEODRIVER","kmsdrm",1);SDL_setenv("SDL_BANANA_PANELS","",1);
    }
    if(try_video(0))return;
    fprintf(stderr,"BANANA-LOADING: video unavailable (%s); continuing in log mode\n",SDL_GetError());
    close_video();
}
static void draw(void){
    if(!renderer)return;
    compose(mono_ms()-started,stacked,lower_visible);
    if(SDL_UpdateTexture(texture,NULL,pixels,W*4)!=0)return;
    SDL_SetRenderDrawColor(renderer,0,0,0,255);SDL_RenderClear(renderer);
    SDL_RenderCopy(renderer,texture,NULL,NULL);SDL_RenderPresent(renderer);
    state.changed=0;
}
static void progress_line(const char *line){
    int n;char tail;
    if(sscanf(line,"BANANA-PROGRESS: %d %c",&n,&tail)==1){
        if(n<1||n>9||n<state.phase)return;
        if(n!=state.phase){
            state.phase=n;state.objects=state.search=state.segments=state.verify=(struct Counter){0,0};
        }
        state.changed=1;open_video();return;
    }
    char kind[24];uint64_t done,total;
    if(sscanf(line,"BANANA-DETAIL: %23s %" SCNu64 " %" SCNu64 " %c",kind,&done,&total,&tail)==3){
        /* Limits protect both arithmetic and UI from untrusted log text. */
        if(!state.phase||total>UINT64_C(1000000000)||done>total)return;
        struct Counter *counter=NULL;
        if(!strcmp(kind,"objects"))counter=&state.objects;
        else if(!strcmp(kind,"search"))counter=&state.search;
        else if(!strcmp(kind,"segments"))counter=&state.segments;
        else if(!strcmp(kind,"verify"))counter=&state.verify;
        if(!counter)return;
        if(counter==&state.objects&&counter->total==total&&done<counter->done)return;
        *counter=(struct Counter){done,total};state.changed=1;return;
    }
    if(sscanf(line,"BANANA-ERROR: %23s %c",kind,&tail)==1){
        state.error_code=!strcmp(kind,"rom")?1:!strcmp(kind,"storage")?2:3;
    }
}
static int child_status(int status){
    return WIFEXITED(status)?WEXITSTATUS(status):WIFSIGNALED(status)?128+WTERMSIG(status):1;
}
static void events(void){
    if(!renderer)return;
    SDL_Event ev;
    while(SDL_PollEvent(&ev)){
        if(ev.type==SDL_QUIT)interrupted=SIGTERM;
        if(ev.type==SDL_CONTROLLERDEVICEADDED||ev.type==SDL_CONTROLLERDEVICEREMOVED)refresh_pads();
    }
}
static void update_view(uint64_t now,uint64_t *last_draw){
    if(!renderer)return;
    probe_lower(now);
    if(now-*last_draw<125)return;
    if(state.changed||!current_progress().main.total)draw();
    *last_draw=now;
}
static int run_child(char **argv){
    int fd[2];if(pipe(fd)!=0){perror("pipe");return 1;}
    pid_t pid=fork();
    if(pid<0){perror("fork");close(fd[0]);close(fd[1]);return 1;}
    if(pid==0){
        setpgid(0,0);
        struct sigaction d={0};d.sa_handler=SIG_DFL;sigemptyset(&d.sa_mask);
        sigaction(SIGINT,&d,NULL);sigaction(SIGTERM,&d,NULL);
        close(fd[0]);
        if(dup2(fd[1],STDOUT_FILENO)<0||dup2(fd[1],STDERR_FILENO)<0)_exit(126);
        if(fd[1]>STDERR_FILENO)close(fd[1]);
        execvp(argv[1],argv+1);perror("exec");_exit(127);
    }
    setpgid(pid,pid);close(fd[1]);
    char line[256];size_t used=0;int overflow=0,eof=0,cancelled=0,failed=0;
    uint64_t last_draw=0,cancel_at=0;
    while(!eof){
        events();
        uint64_t now=mono_ms();
        if(interrupted&&!cancelled){kill(-pid,SIGTERM);cancelled=1;cancel_at=now;}
        if(cancelled&&now-cancel_at>2000)kill(-pid,SIGKILL);
        update_view(now,&last_draw);
        struct pollfd p={fd[0],POLLIN|POLLHUP,0};
        int n=poll(&p,1,50);
        if(n<0){if(errno==EINTR)continue;failed=1;break;}
        if(!n)continue;
        char buf[4096];ssize_t got=read(fd[0],buf,sizeof buf);
        if(got<0){if(errno==EINTR)continue;failed=1;break;}
        if(!got){eof=1;break;}
        fwrite(buf,1,(size_t)got,stdout);fflush(stdout);
        for(ssize_t i=0;i<got;i++){
            if(buf[i]=='\n'){
                if(!overflow){line[used]=0;progress_line(line);}
                used=0;overflow=0;
            }else if(used+1<sizeof line&&!overflow)line[used++]=buf[i];
            else overflow=1;
        }
    }
    close(fd[0]);
    if(failed)kill(-pid,SIGKILL);
    /* A child can close its output before it exits. Keep cancellation
     * responsive after EOF as well; never block in waitpid indefinitely. */
    int status;pid_t done;
    for(;;){
        done=waitpid(pid,&status,WNOHANG);
        if(done==pid||(done<0&&errno!=EINTR))break;
        events();
        uint64_t now=mono_ms();
        if(interrupted&&!cancelled){kill(-pid,SIGTERM);cancelled=1;cancel_at=now;}
        if(cancelled&&now-cancel_at>2000)kill(-pid,SIGKILL);
        update_view(now,&last_draw);
        poll(NULL,0,50);
    }
    int rc=done==pid?child_status(status):1;
    if(failed)rc=1;
    if(interrupted)rc=128+interrupted;
    return rc;
}
static int retry_or_exit(void){
    open_video();
    if(!renderer)return 0;
    state.error=1;draw();
    const char *driver=SDL_GetCurrentVideoDriver();
    if(driver&&!strcmp(driver,"dummy"))return 0;
    /* Ignore buttons held while the child was preparing. */
    SDL_FlushEvents(SDL_FIRSTEVENT,SDL_LASTEVENT);
    uint64_t start=mono_ms();int neutral=0;
    while(!interrupted){
        SDL_GameControllerUpdate();
        int held=0;
        for(unsigned i=0;i<pad_count;i++)held|=SDL_GameControllerGetButton(pads[i],SDL_CONTROLLER_BUTTON_A)||
            SDL_GameControllerGetButton(pads[i],SDL_CONTROLLER_BUTTON_B);
        if(!held)neutral=1;
        SDL_Event e;
        while(SDL_PollEvent(&e)){
            if(e.type==SDL_QUIT)return 0;
            if(e.type==SDL_CONTROLLERDEVICEADDED||e.type==SDL_CONTROLLERDEVICEREMOVED){refresh_pads();neutral=0;}
            if(e.type==SDL_CONTROLLERBUTTONDOWN&&neutral){
                if(e.cbutton.button==SDL_CONTROLLER_BUTTON_A)return 1;
                if(e.cbutton.button==SDL_CONTROLLER_BUTTON_B)return 0;
            }
            if(e.type==SDL_KEYDOWN&&!e.key.repeat){
                if(e.key.keysym.sym==SDLK_RETURN)return 1;
                if(e.key.keysym.sym==SDLK_ESCAPE)return 0;
            }
            if(e.type==SDL_MOUSEBUTTONUP&&e.button.button==SDL_BUTTON_LEFT&&e.button.which!=SDL_TOUCH_MOUSEID){
                /* SDL transforms mouse events into logical coordinates. */
                int x=e.button.x,y=e.button.y-(stacked?H:0);
                if(y>=170&&y<202){if(x>=20&&x<156)return 1;if(x>=164&&x<300)return 0;}
            }
            if(e.type==SDL_FINGERUP){
                int x=(int)(e.tfinger.x*W),y=(int)(e.tfinger.y*(stacked?2*H:H))-(stacked?H:0);
                if(y>=170&&y<202){if(x>=20&&x<156)return 1;if(x>=164&&x<300)return 0;}
            }
        }
        /* An input-less fallback must never trap the launcher. */
        if(!pad_count&&mono_ms()-start>=12000)return 0;
        SDL_Delay(50);
    }
    return 0;
}
static int preview(const char *path,int mode){
    state=(struct View){.phase=3,.objects={4632,8455},.search={240000,1000000}};
    if(mode==1){state.phase=9;state.ready=1;}
    if(mode==2){state.error=1;state.error_code=1;}
    if(mode==3){state.phase=1;state.objects=(struct Counter){0,0};state.search=(struct Counter){0,0};}
    if(mode>=4&&mode<=9){
        state.phase=8;state.objects=(struct Counter){mode%2==0?880:1511,2015};
        state.search=(struct Counter){0,0};
    }
    if(mode==10||mode==11){
        state.phase=3;state.objects=(struct Counter){0,8455};
        state.segments=(struct Counter){mode==10?24:63,79};state.search=(struct Counter){0,0};
    }
    if(mode==12){state.phase=1;state.objects=state.search=(struct Counter){0,0};}
    int stack=mode!=6&&mode!=7;
    int visible=mode==8||mode==9?0:mode==12?-1:1;
    compose(83000,stack,visible);
    FILE *f=fopen(path,"wb");if(!f)return 1;
    fprintf(f,"P6\n%d %d\n255\n",W,stack?H*2:H);
    for(size_t i=0;i<(size_t)W*H*(stack?2:1);i++){
        const uint8_t *p=(const uint8_t *)(pixels+i);
        if(fwrite(p,1,3,f)!=3){fclose(f);return 1;}
    }
    return fclose(f)!=0;
}
int main(int argc,char **argv){
    if(argc==4&&!strcmp(argv[1],"--preview")){
        int mode=atoi(argv[3]);if(mode<0||mode>12)return 2;
        return preview(argv[2],mode);
    }
    if(argc<2){fprintf(stderr,"usage: prepare-loading COMMAND [ARGS...]\n");return 2;}
    struct sigaction action={0};action.sa_handler=stop;sigemptyset(&action.sa_mask);
    if(sigaction(SIGINT,&action,NULL)||sigaction(SIGTERM,&action,NULL))return 1;
    if(!save_video_environment()){fprintf(stderr,"BANANA-LOADING: cannot save video environment\n");return 1;}
    int rc;
    do{
        state=(struct View){0};started=mono_ms();
        rc=run_child(argv);
        if(!rc){
            if(renderer&&state.phase){state.ready=1;state.phase=9;draw();SDL_Delay(250);}
            break;
        }
        if(interrupted||!retry_or_exit())break;
        /* Release the display between independent preparation attempts. */
        close_video();video_tried=0;
    }while(1);
    close_video();
    for(unsigned i=0;i<3;i++)free(video_original[i]);
    return rc;
}
