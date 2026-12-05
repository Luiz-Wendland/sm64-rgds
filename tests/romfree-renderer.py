#!/usr/bin/env python3
"""Exercise real patched P3 cache and GLES source; no ROM or hardware."""
from pathlib import Path
import os,re,shutil,subprocess,sys,tempfile
ROOT=Path(__file__).resolve().parents[1]
DONOR=Path(sys.argv[1]).resolve()
CC=os.environ.get("TEST_CC","cc")
ARM="aarch64" in CC
RUNNER=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if ARM else []
def extract(s,signature):
    start=s.index(signature);brace=s.index("{",start);depth=1
    for i in range(brace+1,len(s)):
        if s[i]=="{":depth+=1
        elif s[i]=="}":
            depth-=1
            if not depth:return s[start:i+1]
    raise AssertionError(signature)
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    names=("src/pc/gfx/gfx_pc.c","src/pc/gfx/gfx_opengl.c","Makefile")
    for name in names:
        dst=p/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(DONOR/name,dst)
    cmd=["git","apply",*("--include="+x for x in names),str(ROOT/"alo-hook.patch")]
    subprocess.run(cmd[:2]+["--check"]+cmd[2:],cwd=p,check=True)
    subprocess.run(cmd,cwd=p,check=True)
    assert "-DBANANA_SECOND_SCREEN=1 -DTHREE_POINT_FILTERING=1" in (p/"Makefile").read_text()
    pc=(p/names[0]).read_text()
    gl=(p/names[1]).read_text()
    assert "checksum=0; /* Never checksum" in extract(pc,"static void import_texture(int tile)")
    assert "BANANA_COMBINER_CAP" in pc and "color_combiner_next" in pc
    cache=pc[pc.index("struct TextureHashmapNode {"):pc.index("struct ColorCombiner {")]
    if not cache.strip().endswith("} gfx_texture_cache;"):
        cache=pc[pc.index("struct TextureHashmapNode {"):pc.index("} gfx_texture_cache;")+len("} gfx_texture_cache;")]
    lookup=pc[pc.index("static void banana_tex_unlink_lru"):pc.index("static bool gfx_texture_cache_lookup")]
    lookup=lookup.rsplit("#endif",1)[0]
    source=p/"cache.c";source.write_text(r'''
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define BANANA_SECOND_SCREEN 1
#define EXTERNAL_DATA 1
#define MAX_CACHED_TEXTURES 4
#define HASH_SHIFT 0
#define HASHMAP_LEN 8
#define HASH_MASK 7
#include "banana_render_stats.h"
int banana_profile_enabled=1;
static uint64_t counters[BANANA_GFX_COUNT];
void banana_profile_render(unsigned e,uint64_t v){assert(e<BANANA_GFX_COUNT);counters[e]+=v;}
static void sys_fatal(const char *s){fprintf(stderr,"%s\n",s);abort();}
static char *sys_strdup(const char *s){return strdup(s);}
static size_t string_hash(const uint8_t *p){size_t h=0;while(*p)h=31*h+*p++;return h;}
'''+cache+r'''
static struct {struct TextureHashmapNode *textures[2];} rendering_state;
static unsigned allocated,selected[2],flushed;
static unsigned new_texture(void){return ++allocated;}
static void select_texture(int tile,unsigned id){selected[tile]=id;}
static void sampler(int tile,bool linear,unsigned s,unsigned t){(void)tile;assert(!linear&&!s&&!t);}
static struct {
    unsigned(*new_texture)(void);
    void(*select_texture)(int,unsigned);
    void(*set_sampler_parameters)(int,bool,unsigned,unsigned);
} api={new_texture,select_texture,sampler},*gfx_rapi=&api;
static void gfx_flush(void){flushed++;}
'''+lookup+r'''
static struct TextureHashmapNode *get(const char *name,int hit,int tile){
    struct TextureHashmapNode *n=NULL;
    assert(banana_named_texture_lookup(tile,&n,(const uint8_t*)name)==hit);
    assert(n&&selected[tile]==n->texture_id);
    return n;
}
int main(void){
    char stack[32]="level/a.rgba16";
    struct TextureHashmapNode *a=get(stack,0,0);
    strcpy(stack,"overwritten");
    assert(get("level/a.rgba16",1,0)==a);
    struct TextureHashmapNode *b=get("level/b.rgba16",0,1);
    struct TextureHashmapNode *c=get("level/c.rgba16",0,0);
    struct TextureHashmapNode *d=get("level/d.rgba16",0,0);
    rendering_state.textures[0]=a;rendering_state.textures[1]=b;
    unsigned cid=c->texture_id;
    assert(get("level/e.rgba16",0,0)==c&&c->texture_id==cid);
    assert(flushed==1&&allocated==4&&gfx_texture_cache.pool_pos==4);
    assert(get("level/a.rgba16",1,0)==a&&get("level/b.rgba16",1,1)==b);
    assert(get("level/d.rgba16",1,0)==d);
    assert(get("level/A.rgba16",0,0)==c); /* real filesystem case identity */
    assert(allocated==4&&flushed==2&&counters[BANANA_GFX_TEX_EVICT]==2);
    for(unsigned i=0;i<200;i++){
        char name[32];snprintf(name,sizeof name,"unique/%u",i);get(name,0,0);
        assert(!strcmp((const char*)a->texture_addr,"level/a.rgba16"));
        assert(!strcmp((const char*)b->texture_addr,"level/b.rgba16"));
    }
    // Every live entry occurs exactly once in the hash chains and LRU.
    unsigned seen=0,n=0;
    for(unsigned i=0;i<HASHMAP_LEN;i++)for(struct TextureHashmapNode *p=gfx_texture_cache.hashmap[i];p;p=p->next){
        unsigned bit=1u<<(p-gfx_texture_cache.pool);assert(!(seen&bit)&&p->bucket==i);seen|=bit;assert(++n<=4);
    }
    assert(n==4&&seen==15);n=seen=0;
    struct TextureHashmapNode *last=NULL;
    for(struct TextureHashmapNode *p=gfx_texture_cache.oldest;p;p=p->newer){
        unsigned bit=1u<<(p-gfx_texture_cache.pool);assert(!(seen&bit)&&p->older==last);seen|=bit;last=p;assert(++n<=4);
    }
    assert(n==4&&seen==15&&last==gfx_texture_cache.newest);
    for(unsigned i=0;i<4;i++)free((void*)gfx_texture_cache.pool[i].texture_addr);
    return 0;
}
''')
    out=p/"cache"
    subprocess.run([CC,"-std=gnu11","-O2","-Wall","-Wextra","-Werror",
        "-I"+str(ROOT/"src"),str(source),"-o",str(out)],check=True)
    subprocess.run(RUNNER+[str(out)],check=True)
    if not ARM:
        # Full real backend, compiled with small game-owner stubs and actual
        # donor combiner code, on Mesa software GLES3 (no synthetic GL mocks).
        for name in ("gfx_cc.c","gfx_cc.h","gfx_rendering_api.h","gfx_screen_config.h","gfx_pc.h"):
            shutil.copyfile(DONOR/"src/pc/gfx"/name,p/"src/pc/gfx"/name)
        (p/"src/pc/platform.h").write_text('#include <stdarg.h>\nvoid sys_fatal(const char *,...) __attribute__((noreturn));\n')
        (p/"src/pc/configfile.h").write_text('#include <stdbool.h>\nextern bool configBananaDither,configBananaProfiler;\nextern unsigned configBananaResolution;\n')
        (p/"PR").mkdir()
        (p/"PR/gbi.h").write_text('#include <stdint.h>\ntypedef uint64_t Gfx;\n#define G_TX_CLAMP 2\n#define G_TX_MIRROR 1\n')
        (p/"ultra64.h").write_text("typedef struct {unsigned short button;} OSContPad;\n")
        (p/"extras").mkdir()
        for name in ("banana_menu.h","banana_render_stats.h"):
            shutil.copyfile(ROOT/"src"/name,p/"extras"/name)
        fixture=p/"gles.c";fixture.write_text(r'''
#include <assert.h>
#include <math.h>
#include "src/pc/gfx/gfx_opengl.c"
bool configBananaDither=true,configBananaProfiler=false;
unsigned configBananaResolution;
int banana_profile_enabled=1;
static uint64_t counts[BANANA_GFX_COUNT];
void banana_profile_render(unsigned e,uint64_t n){assert(e<BANANA_GFX_COUNT);counts[e]+=n;}
int banana_video_ready(void){return 1;}
const struct BananaResolution banana_resolutions[BANANA_RESOLUTION_COUNT]={{320,240,"320"},{480,360,"480"},{640,480,"640"},{1024,768,"1024"}};
struct GfxDimensions gfx_current_dimensions={320,240,4.0f/3.0f};
const uint32_t *banana_perf_pixels(int *changed){static uint32_t p[BANANA_PERF_WIDTH*BANANA_PERF_HEIGHT];*changed=0;return p;}
void sys_fatal(const char *format,...){va_list a;va_start(a,format);vfprintf(stderr,format,a);va_end(a);fputc('\n',stderr);abort();}
static void clean(const char *at){GLenum e=glGetError();if(e){fprintf(stderr,"%s GL error 0x%x\n",at,e);abort();}}
static struct ShaderProgram *shader(uint32_t id){
    struct ShaderProgram *p=gfx_opengl_lookup_shader(id);
    if(!p){gfx_opengl_unload_shader(current_shader_program);p=gfx_opengl_create_and_load_new_shader(id);}
    else if(p!=current_shader_program){gfx_opengl_unload_shader(current_shader_program);gfx_opengl_load_shader(p);}
    clean("shader");return p;
}
static void pixel(unsigned x,unsigned y,int r,int g,int b){
    uint8_t got[4];glReadPixels(x,y,1,1,GL_RGBA,GL_UNSIGNED_BYTE,got);clean("read");
    if(abs((int)got[0]-r)>2||abs((int)got[1]-g)>2||abs((int)got[2]-b)>2){
        fprintf(stderr,"pixel got %u,%u,%u expected %d,%d,%d\n",got[0],got[1],got[2],r,g,b);abort();
    }
}
static void triangle(float u,float v){
    float data[]={-1,-1,0,1,u,v,3,-1,0,1,u,v,-1,3,0,1,u,v};
    gfx_opengl_draw_triangles(data,18,1);clean("draw");
}
int main(void){
    assert(!SDL_Init(SDL_INIT_VIDEO));
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,SDL_GL_CONTEXT_PROFILE_ES);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION,3);SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION,0);
    SDL_Window *window=SDL_CreateWindow("fixture",0,0,64,48,SDL_WINDOW_OPENGL|SDL_WINDOW_HIDDEN);
    if(!window)sys_fatal("SDL window: %s",SDL_GetError());
    SDL_GLContext context=SDL_GL_CreateContext(window);if(!context)sys_fatal("SDL context: %s",SDL_GetError());
    gfx_opengl_init();clean("init");
    assert(textures[0].width==1&&textures[0].height==1&&!textures[0].object);
    // GL names deliberately exceed the old 1024-index metadata array.
    GLuint reserved[1200];glGenTextures(1200,reserved);
    GLuint h=gfx_opengl_new_texture();
    assert(h==1&&textures[h].object>1024);
    const uint8_t rgba[]={255,0,0,255,0,255,0,255,0,0,255,255,255,255,255,255};
    gfx_opengl_select_texture(0,h);gfx_opengl_upload_texture(rgba,2,2);
    gfx_opengl_set_sampler_parameters(0,true,G_TX_CLAMP,G_TX_CLAMP);
    struct ShaderProgram *first=shader(SHADER_TEXEL0<<9);
    assert(first&&first->num_floats==6);
    uint64_t vs_before=counts[BANANA_GFX_VERTEX_COMPILE],hits_before=counts[BANANA_GFX_VERTEX_HIT];
    shader((SHADER_TEXEL0<<9)|SHADER_TEXEL0);
    assert(counts[BANANA_GFX_VERTEX_COMPILE]==vs_before&&counts[BANANA_GFX_VERTEX_HIT]==hits_before+1);
    shader(SHADER_TEXEL0<<9);assert(current_shader_program==first);
    gfx_opengl_start_frame();
    gfx_opengl_set_viewport(0,0,320,240);gfx_opengl_set_scissor(0,0,320,240);
    triangle(0.5f,0.375f);pixel(10,10,64,128,64);
    uint64_t uniforms=counts[BANANA_GFX_UNIFORM];triangle(0.5f,0.375f);
    assert(counts[BANANA_GFX_UNIFORM]==uniforms);
    gfx_opengl_set_sampler_parameters(0,false,G_TX_CLAMP,G_TX_CLAMP);
    triangle(0.45f,0.35f);pixel(10,10,255,0,0);
    assert(counts[BANANA_GFX_UNIFORM]>uniforms);
    // Main/capture blits use separate bindings; a subsequent game draw
    // without texture re-selection must sample the same source object.
    gfx_opengl_set_use_alpha(true);
    gfx_opengl_end_frame();clean("end frame");
    assert(gl_state.blend);
    gfx_opengl_start_frame();gfx_opengl_set_use_alpha(false);
    triangle(0.45f,0.35f);pixel(10,10,255,0,0);
    GLint bound=0;set_active_texture(0);glGetIntegerv(GL_TEXTURE_BINDING_2D,&bound);
    assert((GLuint)bound==textures[h].object);
    // Exercise more than the donor's 64 program slots, preserving pointers.
    for(unsigned i=0;i<8;i++)for(unsigned j=0;j<8;j++)
        shader(SHADER_OPT_ALPHA|(i<<9)|(j<<21));
    assert(shader_program_pool_size>64&&gfx_opengl_lookup_shader(SHADER_TEXEL0<<9)==first);
    // Check every original precompiled combination, including fog/noise.
    const uint32_t donor_ids[]={0x01200200,0x00000045,0x00000200,0x01200a00,0x00000a00,0x01a00045,0x00000551,0x01045045,0x05a00a00,0x01200045,0x05045045,0x01045a00,0x01a00a00,0x0000038d,0x01081081,0x0120038d,0x03200045,0x03200a00,0x01a00a6f,0x01141045,0x07a00a00,0x05200200,0x03200200,0x09200200,0x0920038d,0x09200045,0x09200a00};
    for(unsigned i=0;i<sizeof donor_ids/sizeof donor_ids[0];i++)shader(donor_ids[i]);
    // Validated target remains available until commit; cancellation leaves
    // the current main target untouched.
    GLuint original=main_rt.framebuffer_id;
    assert(banana_render_validate_resolution(1));
    GLuint trial=banana_pending_rt.framebuffer_id;assert(trial&&trial!=original);
    assert(banana_render_validate_resolution(1)&&banana_pending_rt.framebuffer_id==trial);
    banana_render_cancel_resolution();assert(!banana_pending_rt.framebuffer_id&&main_rt.framebuffer_id==original);
    assert(banana_render_validate_resolution(1));
    trial=banana_pending_rt.framebuffer_id;
    configBananaResolution=1;gfx_current_dimensions.width=480;gfx_current_dimensions.height=360;
    gfx_opengl_start_frame();assert(main_rt.framebuffer_id==trial&&!banana_pending_rt.framebuffer_id);
    assert(current_width==480&&current_height==360);
    clean("resize");
    assert(banana_render_validate_resolution(3));
    configBananaResolution=3;gfx_current_dimensions.width=1024;gfx_current_dimensions.height=768;
    gfx_opengl_start_frame();assert(current_width==1024&&current_height==768);
    clean("1024 resize");
    gfx_opengl_shutdown();clean("shutdown");
    assert(!banana_texture_count&&!shader_program_pool_size&&!banana_vertex_shader_count);
    glDeleteTextures(1200,reserved);
    SDL_GL_DeleteContext(context);SDL_DestroyWindow(window);SDL_Quit();
    printf("PASS: Mesa GLES3 actual shaders, three-point pixel, nearest, binding restoration, uniform reuse, >64 programs and transactional resize\n");
    return 0;
}
''')
        out=p/"gles"
        flags=subprocess.check_output(["sdl2-config","--cflags","--libs"],text=True).split()
        subprocess.run([CC,"-std=gnu11","-O2","-Wall","-Wextra",
            "-DBANANA_SECOND_SCREEN=1","-DTHREE_POINT_FILTERING=1","-DRAPI_GL=1",
            "-DWAPI_SDL2=1","-DUSE_GLES=1","-I"+str(p),str(fixture),
            str(p/"src/pc/gfx/gfx_cc.c"),"-o",str(out),*flags,"-lGLESv2","-lm"],check=True)
        subprocess.run([str(out)],env={**os.environ,"SDL_VIDEODRIVER":"offscreen",
            "LIBGL_ALWAYS_SOFTWARE":"1","EGL_PLATFORM":"surfaceless"},check=True)
print("PASS: P3 exact-name LRU, active texture protection, bounded cache and real donor patch")
