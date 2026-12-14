#!/usr/bin/env python3
"""Differential nearest-neighbor DRM span writes on host and ARM64."""
import os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
cc=os.environ.get("TEST_CC","cc")
with tempfile.TemporaryDirectory() as td:
    p=Path(td);fixture=p/"test.c"
    fixture.write_text(r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "banana_blit.c"
static uint32_t seed=0x1a2b3c4d;
static uint32_t rng(void){seed=seed*1664525u+1013904223u;return seed;}
static void check(int sw,int sh,int dw,int dh){
    size_t n=(size_t)sw*sh;
    unsigned stride=dw+7;
    uint32_t *src=malloc(n*4),*old=malloc(n*4),*dst=malloc((size_t)stride*dh*4);
    assert(src&&old&&dst);
    for(size_t i=0;i<n;i++)src[i]=rng();
    memset(dst,0xa5,(size_t)stride*dh*4);
    uint64_t bytes=banana_scale_delta((uint8_t*)dst,dw,dh,stride*4,(uint8_t*)src,sw,sh,NULL);
    assert(bytes==(uint64_t)dw*dh*4);
    for(int y=0;y<dh;y++){
        for(int x=0;x<dw;x++)assert(dst[(size_t)y*stride+x]==src[(size_t)(y*sh/dh)*sw+x*sw/dw]);
        for(unsigned x=dw;x<stride;x++)assert(dst[(size_t)y*stride+x]==0xa5a5a5a5u);
    }
    memcpy(old,src,n*4);
    assert(!banana_scale_delta((uint8_t*)dst,dw,dh,stride*4,(uint8_t*)src,sw,sh,(uint8_t*)old));
    for(unsigned iter=0;iter<48;iter++){
        unsigned changes=iter<8?1:iter%9+1;
        for(unsigned i=0;i<changes;i++){
            size_t at=iter==0?0:iter==1?n-1:rng()%n;
            src[at]^=0xff00ff01u;
        }
        uint64_t actual=0;
        for(int y=0;y<dh;y++)for(int x=0;x<dw;x++){
            size_t at=(size_t)(y*sh/dh)*sw+x*sw/dw;
            actual+=src[at]!=old[at]?4:0;
        }
        bytes=banana_scale_delta((uint8_t*)dst,dw,dh,stride*4,(uint8_t*)src,sw,sh,(uint8_t*)old);
        assert(bytes>=actual&&bytes<=(uint64_t)dw*dh*4);
        if(changes==1)assert(bytes==actual);
        for(int y=0;y<dh;y++){
            for(int x=0;x<dw;x++)assert(dst[(size_t)y*stride+x]==src[(size_t)(y*sh/dh)*sw+x*sw/dw]);
            for(unsigned x=dw;x<stride;x++)assert(dst[(size_t)y*stride+x]==0xa5a5a5a5u);
        }
        memcpy(old,src,n*4);
    }
    assert(!banana_scale_delta((uint8_t*)dst,dw,dh,dw*4-1,(uint8_t*)src,sw,sh,NULL));
    free(src);free(old);free(dst);
}
int main(void){
    check(320,240,320,240);check(320,240,640,480);check(320,240,480,360);
    check(320,240,1024,768);check(480,360,640,480);check(640,480,640,480);check(1024,768,640,480);
    check(320,240,240,320);check(320,240,137,103);check(19,13,47,31);
    check(47,31,19,13);check(1,1,7,11);check(7,11,1,1);
    return 0;
}
''')
    out=p/"test"
    subprocess.run([cc,"-std=c11","-O2","-Wall","-Wextra","-Werror","-I"+str(ROOT/"src"),
                    str(fixture),"-o",str(out)],check=True)
    runner=["qemu-aarch64","-L","/usr/aarch64-linux-gnu"] if "aarch64" in cc else []
    subprocess.run(runner+[str(out)],check=True)
print("PASS: exact full and partial scaling, odd/up/down dimensions, unchanged frames, pitch padding and byte counters")
