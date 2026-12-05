// SPDX-License-Identifier: GPL-3.0-or-later
/* Pure nearest-neighbor span writer for the lower DRM scanout. The source
 * is the fixed 320x240 RGBA composition; previous may be NULL for full
 * presentation. Destination row padding is never written. */
#include <stdint.h>
#include <stddef.h>
#include <string.h>

static int ceil_scale(int x,int dst,int src)
{
    return (int)(((int64_t)x*dst+src-1)/src);
}
uint64_t banana_scale_delta(uint8_t *dst,int dw,int dh,uint32_t pitch,
                            const uint8_t *src,int sw,int sh,const uint8_t *previous)
{
    static int xmap[8192],map_src,map_dst;
    if(!dst||!src||dw<=0||dh<=0||sw<=0||sh<=0||
       dw>8192||dh>8192||sw>8192||sh>8192||
       pitch<(uint32_t)dw*4||pitch%4||
       ((uintptr_t)dst%4)||((uintptr_t)src%4)||
       (previous&&(uintptr_t)previous%4))return 0;
    if(dw!=map_dst||sw!=map_src){
        for(int x=0;x<dw;x++)xmap[x]=(int)((int64_t)x*sw/dw);
        map_src=sw;map_dst=dw;
    }
    uint64_t bytes=0;
    int last_sy=-1,lo=0,hi=0;
    for(int y=0;y<dh;y++){
        int sy=(int)((int64_t)y*sh/dh);
        const uint32_t *row=(const uint32_t *)(src+(size_t)sy*sw*4);
        if(sy!=last_sy){
            last_sy=sy;int a=0,b=sw;
            if(previous){
                const uint32_t *old=(const uint32_t *)(previous+(size_t)sy*sw*4);
                if(!memcmp(row,old,(size_t)sw*4))a=b;
                else{
                    while(a<b&&row[a]==old[a])a++;
                    while(b>a&&row[b-1]==old[b-1])b--;
                }
            }
            lo=ceil_scale(a,dw,sw);hi=ceil_scale(b,dw,sw);
        }
        if(lo>=hi)continue;
        uint32_t *out=(uint32_t *)(dst+(size_t)y*pitch);
        if(dw==sw)memcpy(out+lo,row+lo,(size_t)(hi-lo)*4);
        else for(int x=lo;x<hi;x++)out[x]=row[xmap[x]];
        bytes+=(uint64_t)(hi-lo)*4;
    }
    return bytes;
}
