// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef BANANA_ROM_VERTICES
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "pc/platform.h"
#include "banana_sha256.h"

#define VERTEX(name, size, digest) extern unsigned char name[size];
#include "banana-vertices.inc"
#undef VERTEX
extern unsigned char __banana_vertices_start[], __banana_vertices_end[];
static const struct VertexRange {
    unsigned char *data;
    size_t size;
    const char *digest;
} spans[] = {
#define VERTEX(name, size, digest) {name, size, digest},
#include "banana-vertices.inc"
#undef VERTEX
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
void banana_rom_vertices_init(void) {
    FILE *f=NULL;
    unsigned char *staged=NULL;
    uintptr_t start=(uintptr_t)__banana_vertices_start,end=(uintptr_t)__banana_vertices_end;
    long page=sysconf(_SC_PAGESIZE);
    size_t total=0;
    char magic[8];
    if (page<=0 || start>=end || start%(size_t)page || (end-start)%(size_t)page) goto invalid;
    for (size_t i=0;i<sizeof spans/sizeof spans[0];++i) {
        const struct VertexRange *s=&spans[i];
        uintptr_t addr=(uintptr_t)s->data;
        if (addr<start || addr>end || !s->size || s->size>end-addr ||
            total>32u*1024u*1024u || s->size>32u*1024u*1024u-total) goto invalid;
        total+=s->size;
    }
    f=fopen("vertices.arm64","rb");
    staged=malloc(total);
    if (!f || !staged || fread(magic,1,8,f)!=8 || memcmp(magic,"SM64VTX1",8) ||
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
    if (mprotect((void*)start,end-start,PROT_READ)!=0) goto invalid;
    fprintf(stderr,"BANANA-ROM: restored %zu render vertex spans (%zu bytes)\n",sizeof spans/sizeof spans[0],total);
    return;
invalid:
    if (f) fclose(f);
    free(staged);
    sys_fatal("Invalid or missing vertices.arm64; run the ROM preparer");
}
#endif
