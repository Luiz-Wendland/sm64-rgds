// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef BANANA_ROM_GFX
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "pc/platform.h"
#include "banana_sha256.h"
#define GFX(tag,count,n,digest) extern unsigned char tag[16*(count)]; extern const uintptr_t tag##_fixups[];
#include "banana-gfx.inc"
#undef GFX
extern unsigned char __banana_gfx_start[],__banana_gfx_end[];
static const struct Span {
    unsigned char *data;
    size_t count,n;
    const uintptr_t *fixups;
    const char *digest;
} spans[]={
#define GFX(tag,count,n,digest) {tag,count,n,tag##_fixups,digest},
#include "banana-gfx.inc"
#undef GFX
};
static int nibble(char c){
    if(c>='0'&&c<='9')return c-'0';
    if(c>='a'&&c<='f')return c-'a'+10;
    return -1;
}
static int verified(const void *p,size_t n,const char *hex){
    unsigned char hash[32];
    if(strlen(hex)!=64)return 0;
    for(size_t i=0;i<32;i++){
        int a=nibble(hex[2*i]),b=nibble(hex[2*i+1]);
        if(a<0||b<0)return 0;
        hash[i]=(unsigned char)((a<<4)|b);
    }
    return authenticate(p,n,hash);
}
void banana_rom_gfx_init(void){
    FILE *f=NULL;
    unsigned char *buf=NULL;
    uintptr_t start=(uintptr_t)__banana_gfx_start,end=(uintptr_t)__banana_gfx_end;
    long page=sysconf(_SC_PAGESIZE);
    size_t total=0,at=0;
    unsigned char magic[8];
    if(sizeof(uintptr_t)!=8||page<=0||start>=end||start%(size_t)page||(end-start)%(size_t)page)goto invalid;
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];uintptr_t a=(uintptr_t)s->data;
        if(!s->count||s->count>65536||s->n>s->count||a<start||a>end||16*s->count>end-a||total>32u*1024u*1024u-16*s->count)goto invalid;
        total+=16*s->count;
    }
    f=fopen("gfx.arm64","rb");buf=malloc(total);
    if(!f||!buf||fread(magic,1,8,f)!=8||memcmp(magic,"SM64GFX1",8)||fread(buf,1,total,f)!=total||fgetc(f)!=EOF||ferror(f))goto invalid;
    fclose(f);f=NULL;
    // Verify all spans and all linker-provided fixup slots before writing.
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];size_t j=0;
        if(!verified(buf+at,16*s->count,s->digest))goto invalid;
        for(size_t k=0;k<s->count;k++){
            uint64_t w0,w1;
            memcpy(&w0,buf+at+16*k,8);memcpy(&w1,buf+at+16*k+8,8);
            unsigned op=(unsigned)(w0>>24);
            if(op==1||op==0xde||op==0xfd||op==0xdc||op==0xda){
                if(j>=s->n||s->fixups[2*j]!=k||!s->fixups[2*j+1]||w1)goto invalid;
                j++;
            }
        }
        if(j!=s->n)goto invalid;
        at+=16*s->count;
    }
    at=0;
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];
        memcpy(s->data,buf+at,16*s->count);
        for(size_t j=0;j<s->n;j++){
            uintptr_t ptr=s->fixups[2*j+1];
            memcpy(s->data+16*s->fixups[2*j]+8,&ptr,8);
        }
        at+=16*s->count;
    }
    free(buf);buf=NULL;
    if(mprotect((void*)start,end-start,PROT_READ))goto invalid;
    fprintf(stderr,"BANANA-ROM: restored %zu display lists (%zu bytes)\n",sizeof spans/sizeof spans[0],total);
    return;
invalid:
    if(f)fclose(f);
    free(buf);
    sys_fatal("Invalid or missing gfx.arm64; run the ROM preparer");
}
#endif
