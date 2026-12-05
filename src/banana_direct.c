// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef BANANA_ROM_DIRECT
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "pc/platform.h"
#include "banana_sha256.h"

#define DIRECT(name, size, mutable, digest) extern unsigned char name[size];
#include "banana-direct.inc"
#undef DIRECT
extern unsigned char __banana_direct_ro_start[], __banana_direct_ro_end[], __banana_direct_rw_start[], __banana_direct_rw_end[];
static const struct VertexRange {
    unsigned char *data;
    size_t size;
    int mutable;
    const char *digest;
} spans[] = {
#define DIRECT(name, size, mutable, digest) {name, size, mutable, digest},
#include "banana-direct.inc"
#undef DIRECT
};
static int nibble(char c) {
    if (c>='0' && c<='9') return c-'0';
    if (c>='a' && c<='f') return c-'a'+10;
    return -1;
}
static int verify_bytes(const unsigned char *data,size_t size,const char *hex) {
    unsigned char expected[32];
    if (strlen(hex)!=64) return 0;
    for (size_t i=0;i<32;++i) {
        int a=nibble(hex[2*i]),b=nibble(hex[2*i+1]);
        if (a<0 || b<0) return 0;
        expected[i]=(unsigned char)((a<<4)|b);
    }
    return authenticate(data,size,expected);
}
void banana_rom_direct_init(void) {
    static int initialized;
    if (initialized) return;
    FILE *f=NULL;
    unsigned char *staged=NULL;
    uintptr_t starts[2]={(uintptr_t)__banana_direct_ro_start,(uintptr_t)__banana_direct_rw_start};
    uintptr_t ends[2]={(uintptr_t)__banana_direct_ro_end,(uintptr_t)__banana_direct_rw_end};
    long page=sysconf(_SC_PAGESIZE);
    size_t total=0;
    char magic[8];
    if (page<=0) goto invalid;
    for(int i=0;i<2;i++) if(starts[i]>ends[i]||starts[i]%(size_t)page||(ends[i]-starts[i])%(size_t)page)goto invalid;
    for (size_t i=0;i<sizeof spans/sizeof spans[0];++i) {
        const struct VertexRange *s=&spans[i];
        uintptr_t addr=(uintptr_t)s->data;
        uintptr_t start=starts[s->mutable],end=ends[s->mutable];
        if (addr<start || addr>end || !s->size || s->size>end-addr ||
            total>32u*1024u*1024u || s->size>32u*1024u*1024u-total) goto invalid;
        total+=s->size;
    }
    f=fopen("direct.arm64","rb");
    staged=malloc(total);
    if (!f || !staged || fread(magic,1,8,f)!=8 || memcmp(magic,"SM64DIR1",8) ||
        fread(staged,1,total,f)!=total || fgetc(f)!=EOF || ferror(f)) goto invalid;
    fclose(f);f=NULL;
    size_t at=0;
    // Authenticate every range before writing even one byte to game memory.
    for (size_t i=0;i<sizeof spans/sizeof spans[0];++i) {
        if (!verify_bytes(staged+at,spans[i].size,spans[i].digest)) goto invalid;
        at+=spans[i].size;
    }
    at=0;
    for (size_t i=0;i<sizeof spans/sizeof spans[0];++i) {
        memcpy(spans[i].data,staged+at,spans[i].size);
        at+=spans[i].size;
    }
    free(staged);staged=NULL;
    if (ends[0]>starts[0] && mprotect((void*)starts[0],ends[0]-starts[0],PROT_READ)!=0) goto invalid;
    initialized=1;
    fprintf(stderr,"BANANA-ROM: restored %zu direct ROM data spans (%zu bytes)\n",sizeof spans/sizeof spans[0],total);
    return;
invalid:
    if (f) fclose(f);
    free(staged);
    sys_fatal("Invalid or missing direct.arm64; run the ROM preparer");
}
#endif
