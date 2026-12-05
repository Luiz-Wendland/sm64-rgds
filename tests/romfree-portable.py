#!/usr/bin/env python3
"""Targeted P2 regression on real runtime/persistence and patched donor paths."""
import os,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DONOR=Path(sys.argv[1]).resolve()
CC=os.environ.get("TEST_CC","cc")
ARM="aarch64" in CC
RUNNER=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if ARM else []
def extract(s,signature):
    start=s.index(signature)
    brace=s.index("{",start);depth=1
    for i in range(brace+1,len(s)):
        if s[i]=="{":depth+=1
        elif s[i]=="}":
            depth-=1
            if not depth:return s[start:i+1]
    raise AssertionError(signature)
def build(p,name,code,extra=(),flags=()):
    source=p/(name+".c");out=p/name;source.write_text(code)
    subprocess.run([CC,"-std=gnu11","-O2","-Wall","-Wextra","-Werror",
        "-DBANANA_SECOND_SCREEN=1","-I"+str(ROOT/"src"),"-I"+str(p),
        *flags,str(source),*map(str,extra),"-o",str(out)],check=True)
    return out
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    paths=("src/pc/gfx/gfx_sdl2.c","src/pc/pc_main.c","src/pc/audio/audio_sdl2.c",
           "src/pc/controller/controller_sdl2.c","src/pc/configfile.c",
           "src/pc/ultra_reimplementation.c","src/game/save_file.c","src/extras/text_save.c")
    for path in paths:
        target=p/path;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(DONOR/path,target)
    cmd=["git","apply",*("--include="+x for x in paths),str(ROOT/"alo-hook.patch")]
    subprocess.run(cmd[:2]+["--check"]+cmd[2:],cwd=p,check=True)
    subprocess.run(cmd,cwd=p,check=True)
    main=(p/paths[1]).read_text()
    assert main.index("if(!banana_video_ready())")<main.index("game_loop_one_iteration();")
    deinit=extract(main,"void game_deinit(void)")
    assert deinit.index("banana_ui_shutdown();")<deinit.index("gfx_shutdown();")
    video=(p/paths[0]).read_text()
    assert "SDL_GL_MakeCurrent(wnd,ctx)" in video and "banana_recovery_attempts>=10" in video
    assert "GLES reset reported" in video and "banana_video_take_redraw()" in main
    assert "banana_menu_controller_changed();" in (p/paths[3]).read_text()
    assert "banana_reset_pacing();" in video and "banana_runtime_poll()" in video
    ctrl=(p/paths[3]).read_text()
    assert "void banana_controller_refresh(void)" in ctrl and "clear_controller_state();" in ctrl
    life=build(p,"life",r'''
#include "banana_lifecycle.c"
#include <assert.h>
#include <unistd.h>
int main(void){
    assert(!observe_suspend(1000000000,1000000000));
    assert(!observe_suspend(1100000000,1100000001));
    assert(observe_suspend(1200000000,2200000000));
    assert(!observe_suspend(1300000000,2300000000));
    banana_runtime_init();banana_runtime_poll();
    assert(raise(SIGCONT)==0);
    assert(banana_runtime_poll()&WAKE);
    assert(!(banana_runtime_poll()&WAKE));
    assert(raise(SIGTERM)==0);
    assert(banana_runtime_poll()&QUIT);
    assert(banana_runtime_poll()&QUIT);
    return 0;
}
''')
    subprocess.run(RUNNER+[str(life)],check=True)
    native=(p/paths[5]).read_text()
    eeprom=build(p,"eeprom",r'''
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <sys/stat.h>
#include <sys/resource.h>
#include <signal.h>
#include <unistd.h>
typedef int32_t s32;typedef uint8_t u8;typedef int OSMesgQueue;
#define UNUSED __attribute__((unused))
#define EEPROM_SIZE 512
#define SAVE_FILENAME "sm64_save_file.bin"
typedef FILE fs_file_t;
static fs_file_t *fs_open(const char *name){return fopen(name,"rb");}
static size_t fs_read(fs_file_t *f,void *buf,size_t n){return fread(buf,1,n,f);}
static void fs_close(fs_file_t *f){fclose(f);}
static const char *fs_get_write_path(const char *name){return name;}
int banana_save_bytes(const char *,const void *,size_t);
FILE *banana_save_open(const char *,char **);
int banana_save_finish(FILE *,char *,const char *,int);
'''+extract(native,"s32 osEepromLongRead(")+"\n"+extract(native,"s32 osEepromLongWrite(")+r'''
static void expected(const u8 *bytes,size_t n){
    u8 b[512];FILE *f=fopen(SAVE_FILENAME,"rb");assert(f);
    assert(fread(b,1,sizeof b,f)==n&&!memcmp(b,bytes,n));fclose(f);
}
int main(void){
    u8 all[512],change[16],want[512];memset(all,0x47,sizeof all);memset(change,0x98,sizeof change);
    assert(osEepromLongWrite(NULL,0,all,512)==0);expected(all,512);
    assert(osEepromLongWrite(NULL,3,change,16)==0);
    memcpy(want,all,512);memcpy(want+24,change,16);expected(want,512);
    assert(osEepromLongWrite(NULL,64,change,1)<0);
    assert(osEepromLongRead(NULL,63,change,16)<0);
    assert(osEepromLongWrite(NULL,0,change,-1)<0);expected(want,512);
    // Force a genuine short/failed write without touching the prior file.
    struct rlimit old,limit;assert(!getrlimit(RLIMIT_FSIZE,&old));
    limit=old;limit.rlim_cur=8;signal(SIGXFSZ,SIG_IGN);
    assert(!setrlimit(RLIMIT_FSIZE,&limit));
    assert(osEepromLongWrite(NULL,0,all,512)<0);
    assert(!setrlimit(RLIMIT_FSIZE,&old));expected(want,512);
    char *tmp;FILE *f=banana_save_open(SAVE_FILENAME,&tmp);assert(f);
    assert(fwrite(all,1,512,f)==512);
    assert(!banana_save_finish(f,tmp,SAVE_FILENAME,0));expected(want,512);
    assert(!truncate(SAVE_FILENAME,7));
    assert(osEepromLongWrite(NULL,1,change,16)<0);expected(want,7);
    assert(!unlink(SAVE_FILENAME));
    assert(osEepromLongWrite(NULL,1,change,16)==0);
    memset(want,0,512);memcpy(want+8,change,16);expected(want,512);
    return 0;
}
''',extra=(ROOT/"src/banana_persist.c",))
    subprocess.run(RUNNER+[str(eeprom)],cwd=p,check=True)
    assert not list(p.glob("sm64_save_file.bin.*"))
    # Exercise real rollback code on both EEPROM and text-save paths.
    game=(p/paths[6]).read_text()
    pre=r'''
#include <assert.h>
#include <stdint.h>
#include <strings.h>
typedef int32_t s32;
#define FALSE 0
#define NUM_SAVE_FILES 4
#define MENU_DATA_MAGIC 1
#define SAVE_FILE_MAGIC 2
struct SaveFile {int value;};
struct MainMenuSaveData {int value;};
static struct {struct SaveFile files[4][2];struct MainMenuSaveData menuData[2];} gSaveBuffer;
static int gMainMenuDataModified,gSaveFileModified,fail;
#ifndef TEXTSAVES
static void add_save_block_signature(void *p,unsigned n,int m){(void)p;(void)n;(void)m;}
static s32 write_eeprom_data(void *p,s32 n){(void)p;(void)n;return fail;}
#else
static s32 write_text_save(int file){(void)file;return fail?-1:1;}
#endif
'''
    for text in (False,True):
        code=pre
        if not text:code+=extract(game,"static void save_main_menu_data(void)")+"\n"
        code+=extract(game,"void save_file_do_save(s32 fileIndex)")+r'''
int main(void){
    gSaveBuffer.files[0][0].value=7;gSaveBuffer.files[0][1].value=3;
    gSaveBuffer.menuData[0].value=5;gSaveBuffer.menuData[1].value=1;
    gSaveFileModified=gMainMenuDataModified=1;fail=1;
    save_file_do_save(0);assert(gSaveFileModified&&gMainMenuDataModified);
    assert(gSaveBuffer.files[0][1].value==3&&gSaveBuffer.menuData[1].value==1);
    fail=0;save_file_do_save(0);assert(!gSaveFileModified&&!gMainMenuDataModified);
#ifndef TEXTSAVES
    assert(gSaveBuffer.files[0][1].value==7&&gSaveBuffer.menuData[1].value==5);
#endif
    return 0;
}
'''
        exe=build(p,"textflags" if text else "binflags",code,flags=("-DTEXTSAVES",) if text else ())
        subprocess.run(RUNNER+[str(exe)],check=True)
    # Use exact lower DRM recovery functions with simulated kernel replies,
    # real fd ownership and real mmap lifetime. No real display or master.
    bottom=(ROOT/"src/banana_bottom.c").read_text()
    st=bottom[bottom.index("static struct Bottom {"):bottom.index("/* Own a duplicate")]
    mock=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/mman.h>
#define BLOG(...) ((void)0)
#define DRM_MODE_CONNECTED 1
#define DRM_IOCTL_MODE_DESTROY_DUMB 1
struct drm_mode_destroy_dumb{uint32_t handle;};
typedef struct {int connection;uint32_t encoder_id;} drmModeConnector;
typedef struct {uint32_t crtc_id;} drmModeEncoder;
typedef struct {int mode_valid;uint32_t buffer_id;struct{int hdisplay,vdisplay;} mode;} drmModeCrtc;
static drmModeConnector connector={1,2};static drmModeEncoder encoder={3};
static drmModeCrtc crtc={1,4,{320,240}};
static unsigned removed,destroyed,freed;static int fail;
static drmModeConnector *drmModeGetConnector(int fd,uint32_t id){assert(fd>=0&&id==1);return fail==1?NULL:&connector;}
static drmModeEncoder *drmModeGetEncoder(int fd,uint32_t id){assert(fd>=0&&id==2);return &encoder;}
static drmModeCrtc *drmModeGetCrtc(int fd,uint32_t id){assert(fd>=0&&id==3);return &crtc;}
static void drmModeFreeCrtc(drmModeCrtc *p){assert(p==&crtc);freed++;}
static void drmModeFreeEncoder(drmModeEncoder *p){assert(p==&encoder);freed++;}
static void drmModeFreeConnector(drmModeConnector *p){assert(p==&connector);freed++;}
static int drmModeRmFB(int fd,uint32_t id){assert(fd>=0&&id==4);removed++;return 0;}
static int drmIoctl(int fd,unsigned req,void *ptr){
    assert(fd>=0&&req==1&&((struct drm_mode_destroy_dumb*)ptr)->handle==5);destroyed++;return 0;
}
'''
    drm=build(p,"drm",mock+st+extract(bottom,"void banana_bottom_close(void)")+"\n"+
        extract(bottom,"int banana_bottom_resume(void)")+r'''
int main(void){
    int borrowed=open("/dev/null",O_RDONLY);assert(borrowed>=0);
    int fd=dup(borrowed);assert(fd>=0);
    uint8_t *mem=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);assert(mem!=MAP_FAILED);
    B=(struct Bottom){.fd=fd,.handle=5,.fb=4,.connector=1,.crtc=3,.W=320,.H=240,.ok=1,.px=mem,.size=4096};
    assert(banana_bottom_resume()&&freed==3&&!removed&&!destroyed);
    crtc.buffer_id=99;
    assert(!banana_bottom_resume()&&freed==6&&removed==1&&destroyed==1&&!B.ok&&B.fd<0);
    assert(fcntl(fd,F_GETFD)<0&&fcntl(borrowed,F_GETFD)>=0);
    banana_bottom_close();assert(removed==1&&destroyed==1);
    close(borrowed);return 0;
}
''')
    subprocess.run(RUNNER+[str(drm)],check=True)
    # Native SDL dummy has actual queue/pause semantics. ARM64 link is
    # separately exercised by public reference and candidate CI.
    if not ARM:
        audio_dir=p/"src/pc/audio"
        shutil.copyfile(DONOR/"src/pc/audio/audio_api.h",audio_dir/"audio_api.h")
        (p/"extras").mkdir();shutil.copyfile(ROOT/"src/banana_menu.h",p/"extras/banana_menu.h")
        shutil.copyfile(ROOT/"src/banana_render_stats.h",p/"extras/banana_render_stats.h")
        (p/"ultra64.h").write_text("typedef struct {unsigned short button;} OSContPad;\n")
        code=r'''
#include <assert.h>
#include "src/pc/audio/audio_sdl2.c"
int banana_profile_enabled;
void banana_profile_audio(int n){(void)n;}
int main(void){
    assert(audio_sdl_init()&&dev);
    uint8_t pcm[4096]={0};
    assert(!SDL_QueueAudio(dev,pcm,sizeof pcm));
    banana_audio_pause(1);
    assert(paused_by_owner&&SDL_GetAudioDeviceStatus(dev)==SDL_AUDIO_PAUSED);
    banana_audio_resume(1);
    assert(paused_by_owner&&!SDL_GetQueuedAudioSize(dev));
    SDL_Event event={.type=SDL_AUDIODEVICEREMOVED};event.adevice.which=dev;
    banana_audio_event(&event);assert(!dev);
    retry_at=0;banana_audio_retry();assert(dev&&paused_by_owner);
    assert(SDL_GetAudioDeviceStatus(dev)==SDL_AUDIO_PAUSED);
    banana_audio_pause(0);assert(!paused_by_owner);
    audio_sdl_play(pcm,sizeof pcm);assert(dev);
    audio_sdl_shutdown();assert(!dev&&!audio_started);
    return 0;
}
'''
        fixture=p/"audio.c";fixture.write_text(code);out=p/"audio"
        flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
        subprocess.run([CC,"-std=gnu11","-O2","-Wall","-Wextra","-Werror",
            "-DBANANA_SECOND_SCREEN=1","-DAAPI_SDL2=1","-I"+str(p),str(fixture),"-o",str(out),*flags],check=True)
        subprocess.run([str(out)],env={**os.environ,"SDL_AUDIODRIVER":"dummy"},check=True)
print("PASS: P2 signal handoff, native EEPROM atomic failure/rollback, save flags, DRM ownership and donor hooks")
