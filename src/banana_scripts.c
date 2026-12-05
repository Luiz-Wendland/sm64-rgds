// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef BANANA_ROM_SCRIPTS
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "pc/platform.h"
#include "banana_sha256.h"
#define SCRIPT(tag,count,n,digest) extern unsigned char tag[8*(count)]; extern const uintptr_t tag##_fixups[];
#include "banana-scripts.inc"
#undef SCRIPT
extern unsigned char __banana_scripts_start[],__banana_scripts_end[];
static const struct Span {
    unsigned char *data;
    size_t count,n;
    const uintptr_t *fixups;
    const char *digest;
} spans[]={
#define SCRIPT(tag,count,n,digest) {tag,count,n,tag##_fixups,digest},
#include "banana-scripts.inc"
#undef SCRIPT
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
void banana_rom_scripts_init(void){
    FILE *f=NULL;
    unsigned char *buf=NULL;
    uintptr_t start=(uintptr_t)__banana_scripts_start,end=(uintptr_t)__banana_scripts_end;
    long page=sysconf(_SC_PAGESIZE);
    size_t total=0,at=0;
    unsigned char magic[8];
    if(sizeof(uintptr_t)!=8||page<=0||start>=end||start%(size_t)page||(end-start)%(size_t)page)goto invalid;
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];uintptr_t a=(uintptr_t)s->data;
        if(!s->count||s->count>65536||s->n>s->count||a<start||a>end||8*s->count>end-a||total>32u*1024u*1024u-8*s->count)goto invalid;
        total+=8*s->count;
    }
    f=fopen("scripts.arm64","rb");buf=malloc(total);
    if(!f||!buf||fread(magic,1,8,f)!=8||memcmp(magic,"SM64SCR1",8)||fread(buf,1,total,f)!=total||fgetc(f)!=EOF||ferror(f))goto invalid;
    fclose(f);f=NULL;
    // Verify all spans and all linker-provided fixup slots before writing.
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];size_t j=0;
        if(!verified(buf+at,8*s->count,s->digest))goto invalid;
        for(size_t k=0;k<s->count;k++){
            uint64_t word;
            memcpy(&word,buf+at+8*k,8);
            // Mixed animation headers may contain two nonzero halfwords in the upper 32 bits.
            // The exact compiled SHA-256 covers all scalar words and padding.
            if(j<s->n&&s->fixups[2*j]==k){
                if(word||!s->fixups[2*j+1])goto invalid;
                j++;
            }
        }
        if(j!=s->n)goto invalid;
        at+=8*s->count;
    }
    at=0;
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++){
        const struct Span *s=&spans[i];
        memcpy(s->data,buf+at,8*s->count);
        for(size_t j=0;j<s->n;j++){
            uintptr_t ptr=s->fixups[2*j+1];
            memcpy(s->data+8*s->fixups[2*j],&ptr,8);
        }
        at+=8*s->count;
    }
    free(buf);buf=NULL;
    if(mprotect((void*)start,end-start,PROT_READ))goto invalid;
    fprintf(stderr,"BANANA-ROM: restored %zu scene/level scripts (%zu bytes)\n",sizeof spans/sizeof spans[0],total);
    return;
invalid:
    if(f)fclose(f);
    free(buf);
    sys_fatal("Invalid or missing scripts.arm64; run the ROM preparer");
}
#endif
