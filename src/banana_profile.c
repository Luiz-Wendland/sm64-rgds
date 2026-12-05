// SPDX-License-Identifier: GPL-3.0-or-later
/* P0 read-only observations on the game thread. No GL queries, extra
 * GPU synchronization, kernel settings, or per-frame allocation. */
#ifdef BANANA_SECOND_SCREEN
#define _POSIX_C_SOURCE 200809L
#include <ctype.h>
#include <dirent.h>
#include <glob.h>
#include <inttypes.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "banana_render_stats.h"

#define NS UINT64_C(1000000000)
#define CAP 256
#define GPU_CAP 16
int banana_profile_enabled;
static int initialized,log_enabled,overlay_detailed;
static unsigned overlay_generation=1;
static int overlay_valid;
static char overlay_lines[6][48];
unsigned banana_profile_overlay_lines(char lines[6][48]){
    static const char waiting[6][48]={
        "CPU 1c N/A | Sys N/A","PF jobs F N/A | T N/A","GPU clock N/A | Active N/A",
        "RAM RSS N/A","Temp CPU/SOC N/A | GPU N/A","Frame N/A | Audio N/A"
    };
    memcpy(lines,overlay_valid?overlay_lines:waiting,sizeof overlay_lines);
    return overlay_generation;
}

struct Samples { uint64_t v[CAP],sum,max; unsigned n,kept,slow25,slow33; };
static void sample(struct Samples *s,uint64_t n){
    if(s->kept<CAP)s->v[s->kept++]=n;
    s->n++;s->sum+=n;if(n>s->max)s->max=n;
    s->slow25+=n>25000000;s->slow33+=n>33333334;
}
static int cmp(const void *a,const void *b){
    uint64_t x=*(const uint64_t*)a,y=*(const uint64_t*)b;
    return (x>y)-(x<y);
}
static uint64_t percentile(const struct Samples *s,unsigned p){
    unsigned rank=(s->kept*p+99)/100;return rank?s->v[rank-1]:0;
}
static double ms(uint64_t n){return n/1000000.0;}
static void print_samples(const char *key,struct Samples *s){
    fprintf(stderr," %s_n=%u",key,s->n);
    if(!s->n){fprintf(stderr," %s_mean_ms=NA %s_p95_ms=NA %s_max_ms=NA",key,key,key);return;}
    fprintf(stderr," %s_mean_ms=%.3f %s_max_ms=%.3f",key,ms(s->sum)/s->n,key,ms(s->max));
    if(s->kept==s->n){
        qsort(s->v,s->kept,sizeof s->v[0],cmp);
        fprintf(stderr," %s_p50_ms=%.3f %s_p95_ms=%.3f %s_p99_ms=%.3f",key,ms(percentile(s,50)),
                key,ms(percentile(s,95)),key,ms(percentile(s,99)));
    }else fprintf(stderr," %s_quantiles=NA",key);
}
static uint64_t clock_ns(clockid_t id){
    struct timespec t;if(clock_gettime(id,&t)||t.tv_sec<0)return 0;
    return (uint64_t)t.tv_sec*NS+(uint64_t)t.tv_nsec;
}
uint64_t banana_profile_now(void){return clock_ns(CLOCK_MONOTONIC);}

struct Client {uint64_t id,ns[2],hz;char pdev[64];};
struct Gpu {struct Client c[GPU_CAP];unsigned n;int valid;};
/* Exact Panfrost fdinfo job busy time, not hardware GPU_ACTIVE.
 * -1 = another driver, 0 = missing/malformed, 1 = valid record. */
static int parse_client(FILE *f,struct Client *c){
    char line[256];unsigned mask=0;int driver=0,bad=0;
    *c=(struct Client){0};
    while(fgets(line,sizeof line,f)){
        unsigned long long n;char word[64],tail;
        if(sscanf(line,"drm-driver: %63s %c",word,&tail)==1){driver=!strcmp(word,"panfrost");continue;}
        if(sscanf(line,"drm-pdev: %63s %c",word,&tail)==1){strcpy(c->pdev,word);continue;}
        if(!strncmp(line,"drm-client-id:",14)){
            const char *p=line+14;while(isspace((unsigned char)*p))p++;
            if(!isdigit((unsigned char)*p)||sscanf(p,"%llu %c",&n,&tail)!=1||(mask&1))bad=1;
            else{c->id=n;mask|=1;}continue;
        }
        const char *keys[]={"drm-engine-fragment:","drm-engine-vertex-tiler:"};
        for(unsigned i=0;i<2;i++){
            size_t k=strlen(keys[i]);if(strncmp(line,keys[i],k))continue;
            const char *p=line+k;while(isspace((unsigned char)*p))p++;
            if(!isdigit((unsigned char)*p)||sscanf(p,"%llu %63s %c",&n,word,&tail)!=2||
               strcmp(word,"ns")||(mask&(2u<<i)))bad=1;
            else{c->ns[i]=n;mask|=2u<<i;}
        }
        if(sscanf(line,"drm-engine-capacity-fragment: %llu %c",&n,&tail)==1&&n!=1)bad=1;
        if(sscanf(line,"drm-engine-capacity-vertex-tiler: %llu %c",&n,&tail)==1&&n!=1)bad=1;
        if(sscanf(line,"drm-curfreq-fragment: %llu %63s %c",&n,word,&tail)==2&&!strcmp(word,"Hz"))c->hz=n;
    }
    return !driver?-1:(!bad&&mask==7&&!ferror(f));
}
static int same_client(const struct Client *a,const struct Client *b){return a->id==b->id&&!strcmp(a->pdev,b->pdev);}
static int gpu_add(struct Gpu *g,const struct Client *c){
    for(unsigned i=0;i<g->n;i++)if(same_client(&g->c[i],c)){
        for(unsigned k=0;k<2;k++)if(c->ns[k]>g->c[i].ns[k])g->c[i].ns[k]=c->ns[k];
        if(c->hz)g->c[i].hz=c->hz;
        return 1;
    }
    if(g->n==GPU_CAP)return 0;
    g->c[g->n++]=*c;return 1;
}
static struct Gpu gpu_snapshot(void){
    struct Gpu g={0};DIR *d=opendir("/proc/self/fdinfo");if(!d)return g;
    struct dirent *e;unsigned checked=0;int ok=1;
    while((e=readdir(d))){
        if(!isdigit((unsigned char)e->d_name[0]))continue;
        if(++checked>256){ok=0;break;}
        char *end;strtoul(e->d_name,&end,10);if(*end)continue;
        char path[64];int n=snprintf(path,sizeof path,"/proc/self/fdinfo/%s",e->d_name);
        if(n<0||(size_t)n>=sizeof path){ok=0;break;}
        FILE *f=fopen(path,"r");if(!f)continue;
        struct Client c;int r=parse_client(f,&c);fclose(f);
        if(r==0)ok=0;
        else if(r==1&&!gpu_add(&g,&c)){ok=0;break;}
    }
    closedir(d);g.valid=ok&&g.n>0;return g;
}
static int gpu_delta(const struct Gpu *a,const struct Gpu *b,uint64_t elapsed,double pct[2]){
    if(!a->valid||!b->valid||a->n!=b->n||!elapsed)return 0;
    uint64_t sum[2]={0,0};
    for(unsigned i=0;i<b->n;i++){
        const struct Client *old=NULL,*new=&b->c[i];
        for(unsigned j=0;j<a->n;j++)if(same_client(&a->c[j],new)){old=&a->c[j];break;}
        if(!old)return 0;
        for(unsigned k=0;k<2;k++){
            if(new->ns[k]<old->ns[k])return 0;
            uint64_t n=new->ns[k]-old->ns[k];
            if(n>UINT64_MAX-sum[k])return 0;
            sum[k]+=n;
        }
    }
    if(sum[0]>elapsed||sum[1]>elapsed)return 0;
    pct[0]=100.0*sum[0]/elapsed;pct[1]=100.0*sum[1]/elapsed;return 1;
}
struct Cpu {uint64_t busy,total;int valid;};
static struct Cpu cpu_snapshot(void){
    struct Cpu c={0};FILE *f=fopen("/proc/stat","r");if(!f)return c;
    unsigned long long u,n,s,i,w,irq,soft,steal;
    if(fscanf(f,"cpu %llu %llu %llu %llu %llu %llu %llu %llu",&u,&n,&s,&i,&w,&irq,&soft,&steal)==8){
        c.busy=u+n+s+irq+soft+steal;c.total=c.busy+i+w;c.valid=1;
    }
    fclose(f);return c;
}
struct Memory {long long rss,peak,avail;};
static struct Memory memory_stats(void){
    FILE *f=fopen("/proc/self/status","r");char line[256];unsigned long long v;
    long long rss=-1,peak=-1,avail=-1;
    if(f){while(fgets(line,sizeof line,f)){
        if(sscanf(line,"VmRSS: %llu kB",&v)==1)rss=(long long)v;
        if(sscanf(line,"VmHWM: %llu kB",&v)==1)peak=(long long)v;
    }fclose(f);}
    f=fopen("/proc/meminfo","r");
    if(f){while(fgets(line,sizeof line,f))if(sscanf(line,"MemAvailable: %llu kB",&v)==1){avail=(long long)v;break;}fclose(f);}
    const char *keys[]={"rss_kib","peak_rss_kib","system_available_kib"};
    long long values[]={rss,peak,avail};
    if(log_enabled)for(unsigned i=0;i<3;i++){
        if(values[i]>=0)fprintf(stderr," %s=%lld",keys[i],values[i]);
        else fprintf(stderr," %s=NA",keys[i]);
    }
    return (struct Memory){rss,peak,avail};
}
struct Temperature {int got[3];long v[3];};
static struct Temperature temperature_stats(void){
    glob_t paths={0};const char *names[]={"cpu","soc","gpu"};int got[3]={0};long v[3]={0};
    if(!glob("/sys/class/thermal/thermal_zone*/type",0,NULL,&paths)){
        for(size_t i=0;i<paths.gl_pathc&&i<64;i++){
            const char *path=paths.gl_pathv[i];char type[64],temp[PATH_MAX];
            FILE *f=fopen(path,"r");if(!f)continue;
            int ok=fscanf(f,"%63s",type)==1;fclose(f);if(!ok)continue;
            int k=-1;
            for(int j=0;j<3;j++){
                char expected[32];snprintf(expected,sizeof expected,"%s-thermal",names[j]);
                if(!strcmp(type,expected)||!strcmp(type,names[j]))k=j;
            }
            size_t n=strlen(path);if(k<0||n<4||n>=sizeof temp)continue;
            memcpy(temp,path,n-4);memcpy(temp+n-4,"temp",5);
            f=fopen(temp,"r");if(!f)continue;
            long t;ok=fscanf(f,"%ld",&t)==1&&t>=-40000&&t<=150000;fclose(f);
            if(ok){if(!got[k]||t>v[k])v[k]=t;got[k]=1;}
        }
    }
    globfree(&paths);
    if(log_enabled)for(int i=0;i<3;i++){
        if(got[i])fprintf(stderr," %s_temp_c=%.1f",names[i],v[i]/1000.0);
        else fprintf(stderr," %s_temp_c=NA",names[i]);
    }
    struct Temperature t={0};memcpy(t.got,got,sizeof got);memcpy(t.v,v,sizeof v);return t;
}
struct Window {
    struct Samples frame,base_frame,interp_frame,swap,wait,logic,bottom,input;
    unsigned base,interp,logic_n,writes,changes,coalesced,audio_n,audio_empty;
    unsigned ui_composes,ui_backgrounds,ui_map_reads,ui_map_hits;
    uint64_t bytes,ui_pixels,gfx[BANANA_GFX_COUNT];
    int audio_min,audio_max;
};
static struct Window w;
static uint64_t startup_gfx[BANANA_GFX_COUNT];
static int startup_reported;
static const char *const gfx_keys[BANANA_GFX_COUNT]={
    "gfx_draws",
    "gfx_triangles",
    "gfx_vbo_bytes",
    "gfx_tex_hits",
    "gfx_tex_misses",
    "gfx_tex_evictions",
    "gfx_tex_uploads",
    "gfx_tex_bytes",
    "gfx_tex_binds",
    "gfx_program_binds",
    "gfx_vertex_hits",
    "gfx_vertex_compiles",
    "gfx_program_links",
    "gfx_uniform_writes",
    "gfx_combiner_misses",
};
static void print_gfx(const uint64_t *counters){
    for(unsigned i=0;i<BANANA_GFX_COUNT;i++)fprintf(stderr," %s=%" PRIu64,gfx_keys[i],counters[i]);
}
static struct Gpu gpu_before;
static struct Cpu cpu_before;
static uint64_t start_ns,process_before,last_logic,logic_start,last_swap,pending;
static int interp,input_valid;
static unsigned buttons_before;
static int axes_before[4];

static void reset_window(uint64_t now){
    w=(struct Window){0};start_ns=now;process_before=clock_ns(CLOCK_PROCESS_CPUTIME_ID);
    cpu_before=cpu_snapshot();gpu_before=gpu_snapshot();
}
static void metric(char out[16],int valid,double value,const char *unit,int decimal){
    if(!valid||value!=value||value>999999.0||value< -999999.0){strcpy(out,"N/A");return;}
    snprintf(out,16,decimal?"%.1f%s":"%.0f%s",value,unit);
}
static void overlay_report(int process_ok,double process_pct,int cpu_ok,double cpu_pct,
                           int gpu_ok,const double pct[2],uint64_t hz,
                           struct Memory mem,struct Temperature temp){
    char a[16],b[16];
    metric(a,process_ok,process_pct,"%",0);metric(b,cpu_ok,cpu_pct,"%",0);
    snprintf(overlay_lines[0],48,"CPU 1c %.12s | Sys %.12s",a,b);
    metric(a,gpu_ok,gpu_ok?pct[0]:0,"% ",0);metric(b,gpu_ok,gpu_ok?pct[1]:0,"%",0);
    snprintf(overlay_lines[1],48,"PF jobs F %.12s| T %.12s",a,b);
    metric(a,hz!=0,hz/1000000.0,"MHz",0);
    snprintf(overlay_lines[2],48,"GPU %.12s | Active N/A",a);
    metric(a,mem.rss>=0,mem.rss/1024.0,"MiB",0);
    metric(b,mem.avail>=0,mem.avail/1024.0,"MiB",0);
    snprintf(overlay_lines[3],48,"RAM RSS %.12s | Avail %.12s",a,b);
    int k=temp.got[0]?0:1;
    metric(a,temp.got[k],temp.v[k]/1000.0,"C",0);metric(b,temp.got[2],temp.v[2]/1000.0,"C",0);
    snprintf(overlay_lines[4],48,"%s %.12s | GPU %.12s",k==0?"CPU":"SoC",a,b);
    metric(a,w.frame.n!=0,w.frame.n?ms(w.frame.sum)/w.frame.n:0,"ms",1);
    metric(b,w.audio_n!=0,w.audio_min,"fr",0);
    snprintf(overlay_lines[5],48,"Frame %.12s | Audio min %.12s",a,b);
    overlay_valid=1;overlay_generation++;
}
static void report(uint64_t now){
    uint64_t elapsed=now-start_ns,process=clock_ns(CLOCK_PROCESS_CPUTIME_ID);
    struct Cpu cpu=cpu_snapshot();struct Gpu gpu=gpu_snapshot();double pct[2]={0,0};
    int process_ok=elapsed&&process_before&&process>=process_before;
    double process_pct=process_ok?100.0*(process-process_before)/elapsed:0;
    int cpu_ok=cpu.valid&&cpu_before.valid&&cpu.total>cpu_before.total&&cpu.busy>=cpu_before.busy&&cpu.busy-cpu_before.busy<=cpu.total-cpu_before.total;
    double cpu_pct=cpu_ok?100.0*(cpu.busy-cpu_before.busy)/(cpu.total-cpu_before.total):0;
    int gpu_ok=gpu_delta(&gpu_before,&gpu,elapsed,pct);
    uint64_t hz=0;for(unsigned i=0;i<gpu.n;i++)if(gpu.c[i].hz>hz)hz=gpu.c[i].hz;
    if(log_enabled){
        fprintf(stderr,"BANANA-PROFILE v=1 window_s=%.3f logic_hz=%.3f swaps_hz=%.3f base=%u interp=%u",
                (double)elapsed/NS,(double)w.logic_n*NS/elapsed,(double)(w.base+w.interp)*NS/elapsed,w.base,w.interp);
        print_samples("frame",&w.frame);print_samples("base_frame",&w.base_frame);print_samples("interp_frame",&w.interp_frame);
        print_samples("swap",&w.swap);print_samples("pacing_wait",&w.wait);print_samples("logic_pair",&w.logic);
        print_samples("bottom_call",&w.bottom);print_samples("input_to_swap",&w.input);
        fprintf(stderr," frame_over25ms=%u frame_over33ms=%u input_changes=%u input_coalesced=%u bottom_writes=%u bottom_bytes=%" PRIu64,
                w.frame.slow25,w.frame.slow33,w.changes,w.coalesced,w.writes,w.bytes);
        fprintf(stderr," ui_composes=%u ui_backgrounds=%u ui_dirty_pixels=%" PRIu64 " ui_map_reads=%u ui_map_hits=%u",
                w.ui_composes,w.ui_backgrounds,w.ui_pixels,w.ui_map_reads,w.ui_map_hits);
        print_gfx(w.gfx);
        if(w.audio_n)fprintf(stderr," audio_queue_min_frames=%d audio_queue_max_frames=%d audio_empty_observations=%u",w.audio_min,w.audio_max,w.audio_empty);
        else fprintf(stderr," audio_queue_min_frames=NA audio_queue_max_frames=NA audio_empty_observations=NA");
        if(process_ok)fprintf(stderr," process_cpu_one_core_pct=%.2f",process_pct);
        else fprintf(stderr," process_cpu_one_core_pct=NA");
        if(cpu_ok)fprintf(stderr," system_cpu_pct=%.2f",cpu_pct);
        else fprintf(stderr," system_cpu_pct=NA");
        if(gpu_ok)fprintf(stderr," gpu_panfrost_fragment_pct=%.2f gpu_panfrost_vertex_tiler_pct=%.2f gpu_panfrost_engine_max_pct=%.2f",
                    pct[0],pct[1],pct[0]>pct[1]?pct[0]:pct[1]);
        else fprintf(stderr," gpu_panfrost_fragment_pct=NA gpu_panfrost_vertex_tiler_pct=NA gpu_panfrost_engine_max_pct=NA");
        fprintf(stderr," gpu_active_pct=NA");
        if(hz)fprintf(stderr," gpu_clock_hz=%" PRIu64,hz);else fprintf(stderr," gpu_clock_hz=NA");
    }
    struct Memory mem=memory_stats();struct Temperature temp=temperature_stats();
    if(log_enabled)fputc('\n',stderr);
    if(overlay_detailed)overlay_report(process_ok,process_pct,cpu_ok,cpu_pct,gpu_ok,pct,hz,mem,temp);
    reset_window(banana_profile_now());
}
static void clear_continuity(void){
    start_ns=last_logic=logic_start=last_swap=pending=0;input_valid=interp=0;
    if(overlay_valid){overlay_valid=0;overlay_generation++;}
}
void banana_profile_pause(void){if(banana_profile_enabled)clear_continuity();}
void banana_profile_init(void){
    if(initialized)return;
    const char *e=getenv("BANANA_PROFILE");log_enabled=e&&!strcmp(e,"1");initialized=1;
    banana_profile_enabled=log_enabled||overlay_detailed;
    if(log_enabled)fprintf(stderr,"BANANA-PROFILE begin v=1 input_latency=filtered_pad_to_swap_return gpu_active=unavailable\n");
}
void banana_profile_set_overlay(unsigned mode){
    banana_profile_init();
    int detail=mode==2;
    if(detail!=overlay_detailed){overlay_detailed=detail;clear_continuity();}
    banana_profile_enabled=log_enabled||overlay_detailed;
}
void banana_profile_render(unsigned event,uint64_t value){
    if(!banana_profile_enabled||event>=BANANA_GFX_COUNT)return;
    uint64_t *v=start_ns?w.gfx:(!startup_reported?startup_gfx:NULL);
    if(v)v[event]+=value;
}
void banana_profile_logic_begin(void){
    banana_profile_init();
    if(!banana_profile_enabled)return;
    if(!startup_reported){
        if(log_enabled){fprintf(stderr,"BANANA-PROFILE startup");print_gfx(startup_gfx);fputc('\n',stderr);}
        startup_reported=1;
    }
    uint64_t now=banana_profile_now();if(!now)return;
    if(last_logic&&now-last_logic>NS){
        if(log_enabled)fprintf(stderr,"BANANA-PROFILE discontinuity gap_ms=%.3f\n",ms(now-last_logic));
        clear_continuity();
    }
    if(!start_ns)reset_window(now);
    else if(now-start_ns>=NS){report(now);now=banana_profile_now();}
    logic_start=last_logic=now;interp=0;w.logic_n++;
}
void banana_profile_logic_end(void){
    if(!banana_profile_enabled||!logic_start)return;
    uint64_t now=banana_profile_now();if(now>=logic_start)sample(&w.logic,now-logic_start);
    logic_start=0;
}
void banana_profile_interpolated(void){if(banana_profile_enabled)interp=1;}
static void input_at(uint64_t now,unsigned buttons,int x,int y,int ex,int ey){
    int axes[]={x,y,ex,ey};
    if(input_valid&&(buttons!=buttons_before||memcmp(axes,axes_before,sizeof axes))){
        w.changes++;if(!pending)pending=now;else w.coalesced++;
    }
    buttons_before=buttons;memcpy(axes_before,axes,sizeof axes);input_valid=1;
}
void banana_profile_input(unsigned buttons,int x,int y,int ex,int ey){
    if(!banana_profile_enabled||!start_ns)return;
    uint64_t now=banana_profile_now();if(now)input_at(now,buttons,x,y,ex,ey);
}
static void swap_at(uint64_t begin,uint64_t now){
    if(now<begin)return;
    sample(&w.swap,now-begin);
    if(interp)w.interp++;else w.base++;
    if(last_swap&&now>=last_swap){
        uint64_t d=now-last_swap;sample(&w.frame,d);sample(interp?&w.interp_frame:&w.base_frame,d);
    }
    last_swap=now;
    if(pending&&now>=pending){sample(&w.input,now-pending);pending=0;}
}
void banana_profile_swap_done(uint64_t begin){if(banana_profile_enabled&&start_ns)swap_at(begin,banana_profile_now());}
static void duration(struct Samples *s,uint64_t begin){
    uint64_t now=banana_profile_now();if(now>=begin)sample(s,now-begin);
}
void banana_profile_wait_done(uint64_t begin){if(banana_profile_enabled&&start_ns)duration(&w.wait,begin);}
void banana_profile_bottom_done(uint64_t begin){if(banana_profile_enabled&&start_ns)duration(&w.bottom,begin);}
void banana_profile_bottom_write(uint64_t bytes){if(banana_profile_enabled&&start_ns){w.writes++;w.bytes+=bytes;}}
void banana_profile_ui_compose(int background,unsigned pixels){
    if(banana_profile_enabled&&start_ns){w.ui_composes++;w.ui_backgrounds+=background!=0;w.ui_pixels+=pixels;}
}
void banana_profile_map(int hit){
    if(banana_profile_enabled&&start_ns){if(hit)w.ui_map_hits++;else w.ui_map_reads++;}
}
void banana_profile_audio(int queued){
    if(!banana_profile_enabled||!start_ns||queued<0)return;
    if(!w.audio_n||queued<w.audio_min)w.audio_min=queued;
    if(!w.audio_n||queued>w.audio_max)w.audio_max=queued;
    w.audio_n++;w.audio_empty+=queued==0;
}
#endif
