// SPDX-License-Identifier: GPL-3.0-or-later
/* Original RG DS topographic map painter. Input is locally restored static
 * collision data, never donor minimap artwork. The CPU paints only on area
 * entry; the normal lower-screen compositor reuses the 256x256 result. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <math.h>
#include <float.h>
#include <string.h>

#define MAP_N 256
struct point { float x,y,z; };
typedef void (*triangle_cb)(void *,const struct point *,int,float);

static int has_force(int type){
    return type==4||type==0xe||type==0x24||type==0x25||type==0x27||type==0x2c||type==0x2d;
}
static int hidden(int type){
    return type==0x0a||type==0x12||type==0x38||type==0x72||type==0x5;
}
static struct point vertex(const int16_t *v,int i){
    return (struct point){v[3*i],v[3*i+1],v[3*i+2]};
}
static int walk(const int16_t *data,size_t n,triangle_cb cb,void *ctx){
    if(!data||n<3||data[0]!=0x40||data[1]<=0)return 0;
    int nv=data[1];
    if((size_t)nv>(n-2)/3)return 0;
    const int16_t *v=data+2;size_t p=2+3u*(size_t)nv;
    while(p<n){
        int type=data[p++];
        /* Everything after COL_TRI_STOP is object/waterbox metadata,
         * not static triangles. Do not interpret it as vertex indices. */
        if(type==0x41||type==0x42)return 1;
        if(type<0||(type>=0x40&&type<0x65)||p==n)return 0;
        int count=data[p++],stride=3+has_force(type);
        if(count<0||(size_t)count>(n-p)/(size_t)stride)return 0;
        for(int j=0;j<count;j++,p+=stride){
            int a=data[p],b=data[p+1],c=data[p+2];
            if(a<0||b<0||c<0||a>=nv||b>=nv||c>=nv)return 0;
            if(hidden(type))continue;
            struct point t[3]={vertex(v,a),vertex(v,b),vertex(v,c)};
            float ax=t[1].x-t[0].x,ay=t[1].y-t[0].y,az=t[1].z-t[0].z;
            float bx=t[2].x-t[0].x,by=t[2].y-t[0].y,bz=t[2].z-t[0].z;
            float nx=ay*bz-az*by,ny=az*bx-ax*bz,nz=ax*by-ay*bx;
            float norm=sqrtf(nx*nx+ny*ny+nz*nz);
            /* Up-facing terrain only. Invisible/death/camera planes must
             * not cover the traversable map. Vertical walls have no area. */
            if(norm>0.0f&&ny>norm*0.025f)cb(ctx,t,type,ny/norm);
        }
    }
    return 0;
}
struct bounds {float xmin,xmax,zmin,zmax,ymin,ymax;int triangles;};
static void bound_triangle(void *ctx,const struct point *t,int type,float slope){
    (void)type;(void)slope;struct bounds *b=ctx;
    for(int i=0;i<3;i++){
        b->xmin=fminf(b->xmin,t[i].x);b->xmax=fmaxf(b->xmax,t[i].x);
        b->zmin=fminf(b->zmin,t[i].z);b->zmax=fmaxf(b->zmax,t[i].z);
        b->ymin=fminf(b->ymin,t[i].y);b->ymax=fmaxf(b->ymax,t[i].y);
    }
    b->triangles++;
}
static uint32_t rgba(int r,int g,int b){return UINT32_C(0xff000000)|(uint32_t)(b<<16)|(uint32_t)(g<<8)|(uint32_t)r;}
static int channel(float v){return (int)fmaxf(0,fminf(255,v));}
struct paint {float x0,z0,scale,ymin,yrange;int style;float *depth;uint32_t *pixels;};
static float edge(float ax,float az,float bx,float bz,float x,float z){return (bx-ax)*(z-az)-(bz-az)*(x-ax);}
static void paint_triangle(void *ctx,const struct point *t,int type,float slope){
    struct paint *p=ctx;float x[3],z[3];
    for(int i=0;i<3;i++){x[i]=(t[i].x-p->x0)*p->scale;z[i]=(t[i].z-p->z0)*p->scale;}
    float area=edge(x[0],z[0],x[1],z[1],x[2],z[2]);
    if(fabsf(area)<0.001f)return;
    int xmin=(int)fmaxf(0,floorf(fminf(x[0],fminf(x[1],x[2]))));
    int xmax=(int)fminf(MAP_N-1,ceilf(fmaxf(x[0],fmaxf(x[1],x[2]))));
    int zmin=(int)fmaxf(0,floorf(fminf(z[0],fminf(z[1],z[2]))));
    int zmax=(int)fminf(MAP_N-1,ceilf(fmaxf(z[0],fmaxf(z[1],z[2]))));
    int r=105,g=157,b=91;
    switch(p->style){
        case 1:case 3:case 4:case 11:case 21:case 22:case 23:r=153;g=145;b=126;break;
        case 2:case 7:r=173;g=201;b=217;break;
        case 5:r=202;g=163;b=90;break;
        case 8:case 9:case 17:case 20:r=91;g=163;b=197;break;
        case 14:case 16:case 18:case 19:case 26:case 28:case 29:r=158;g=105;b=86;break;
        case 12:case 25:case 27:r=177;g=165;b=213;break;
        default:break;
    }
    if(type==1){r=224;g=94;b=44;}
    else if(type==0xd||type==0xe){r=66;g=146;b=208;}
    else if((type>=0x21&&type<=0x27)||type==0x2d){r=183;g=130;b=67;}
    for(int yy=zmin;yy<=zmax;yy++)for(int xx=xmin;xx<=xmax;xx++){
        float fx=xx+0.5f,fz=yy+0.5f;
        float a=edge(x[1],z[1],x[2],z[2],fx,fz)/area;
        float c=edge(x[0],z[0],x[1],z[1],fx,fz)/area;
        float bb=1.0f-a-c;
        if(a<-.0001f||bb<-.0001f||c<-.0001f)continue;
        float h=a*t[0].y+bb*t[1].y+c*t[2].y;size_t at=(size_t)yy*MAP_N+xx;
        if(h<=p->depth[at])continue;
        p->depth[at]=h;
        float shade=.72f+.22f*slope+.32f*(h-p->ymin)/p->yrange;
        p->pixels[at]=rgba(channel(r*shade),channel(g*shade),channel(b*shade));
    }
}
/* projection = world X origin, world Z origin, pixels per world unit. */
int banana_map_build(const int16_t *data,size_t words,int style,uint32_t *pixels,float projection[3]){
    if(!pixels||!projection||words>1024u*1024u)return 0;
    struct bounds b={FLT_MAX,-FLT_MAX,FLT_MAX,-FLT_MAX,FLT_MAX,-FLT_MAX,0};
    if(!walk(data,words,bound_triangle,&b)||!b.triangles)return 0;
    float width=fmaxf(b.xmax-b.xmin,b.zmax-b.zmin);
    if(width<1.0f)return 0;
    float scale=232.0f/width;
    float x0=(b.xmin+b.xmax)/2.0f-128.0f/scale;
    float z0=(b.zmin+b.zmax)/2.0f-128.0f/scale;
    float *depth=malloc(MAP_N*MAP_N*sizeof *depth);
    if(!depth)return 0;
    memset(pixels,0,MAP_N*MAP_N*sizeof *pixels);
    for(int i=0;i<MAP_N*MAP_N;i++)depth[i]=-FLT_MAX;
    struct paint p={x0,z0,scale,b.ymin,fmaxf(b.ymax-b.ymin,1),style,depth,pixels};
    if(!walk(data,words,paint_triangle,&p)){free(depth);return 0;}
    unsigned filled=0;
    /* Outline silhouette and large height discontinuities, not every
     * triangulation seam. The sampled depth buffer is immutable here. */
    for(int y=1;y<MAP_N-1;y++)for(int x=1;x<MAP_N-1;x++){
        int i=y*MAP_N+x;
        if(depth[i]==-FLT_MAX)continue;
        filled++;
        const int neighbors[]={i-1,i+1,i-MAP_N,i+MAP_N};
        for(int j=0;j<4;j++)if(depth[neighbors[j]]== -FLT_MAX||
              fabsf(depth[i]-depth[neighbors[j]])>fmaxf(160.0f,4.0f/scale)){
            pixels[i]=rgba(54,66,71);break;
        }
    }
    free(depth);
    if(!filled)return 0;
    projection[0]=x0;projection[1]=z0;projection[2]=scale;
    return 1;
}


/* Bounded session LRU: collision spans are immutable after restoration.
 * Four slots, populated on demand, without extra first-boot work. */
#define MAP_CACHE_SLOTS 4
struct map_cache_entry {
    const int16_t *terrain;
    size_t words;
    int level,area,valid;
    uint64_t age;
    float projection[3];
    uint32_t pixels[MAP_N*MAP_N];
};
static struct map_cache_entry map_cache[MAP_CACHE_SLOTS];
static uint64_t map_cache_clock;

uint32_t *banana_map_cached(const int16_t *data,size_t words,int level,int area,float projection[3]){
    if(!data||!projection)return NULL;
    struct map_cache_entry *victim=&map_cache[0];
    for(unsigned i=0;i<MAP_CACHE_SLOTS;i++){
        struct map_cache_entry *e=&map_cache[i];
        if(e->valid&&e->terrain==data&&e->words==words&&e->level==level&&e->area==area){
            e->age=++map_cache_clock;
            memcpy(projection,e->projection,sizeof e->projection);
            return e->pixels;
        }
        if(!e->valid||(victim->valid&&e->age<victim->age))victim=e;
    }
    victim->valid=0;
    if(!banana_map_build(data,words,level,victim->pixels,victim->projection))return NULL;
    victim->terrain=data;victim->words=words;victim->level=level;victim->area=area;
    victim->age=++map_cache_clock;victim->valid=1;
    memcpy(projection,victim->projection,sizeof victim->projection);
    return victim->pixels;
}
