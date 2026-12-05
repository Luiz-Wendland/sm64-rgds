// SPDX-License-Identifier: GPL-3.0-or-later
/* Exact short-window SHA-256 search. No ROM or game data in this library.
 * Public ABI: bounded cursor/chunk, full digest comparison, one hit per position.
 * ARMv8 SHA2 is runtime-selected; generic builds also work without crypto ISA.
 */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#if defined(__aarch64__) && defined(__linux__)
#include <arm_neon.h>
#include <sys/auxv.h>
#include <asm/hwcap.h>
#define HAVE_ARM_SHA2 1
#endif

static const uint32_t initial[8]={
    0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
    0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19
};
static const uint32_t k[64]={
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
};
static uint32_t be32(const unsigned char *p){
    return (uint32_t)p[0]<<24|(uint32_t)p[1]<<16|(uint32_t)p[2]<<8|p[3];
}
static uint32_t rotr(uint32_t v,unsigned n){return (v>>n)|(v<<(32-n));}
static void words(const unsigned char *p,unsigned width,uint32_t w[16]){
    unsigned char b[64]={0};
    memcpy(b,p,width);b[width]=0x80;b[62]=(unsigned char)(width*8>>8);b[63]=(unsigned char)(width*8);
    for(unsigned i=0;i<16;i++)w[i]=be32(b+4*i);
}
static void hash_portable(const unsigned char *p,unsigned width,uint32_t out[8]){
    uint32_t w[64];words(p,width,w);
    for(unsigned i=16;i<64;i++){
        uint32_t a=w[i-15],b=w[i-2];
        w[i]=w[i-16]+(rotr(a,7)^rotr(a,18)^(a>>3))+w[i-7]+(rotr(b,17)^rotr(b,19)^(b>>10));
    }
    uint32_t a=initial[0],b=initial[1],c=initial[2],d=initial[3];
    uint32_t e=initial[4],f=initial[5],g=initial[6],h=initial[7];
    for(unsigned i=0;i<64;i++){
        uint32_t t=h+(rotr(e,6)^rotr(e,11)^rotr(e,25))+((e&f)^(~e&g))+k[i]+w[i];
        uint32_t u=(rotr(a,2)^rotr(a,13)^rotr(a,22))+((a&b)^(a&c)^(b&c));
        h=g;g=f;f=e;e=d+t;d=c;c=b;b=a;a=t+u;
    }
    uint32_t x[8]={a,b,c,d,e,f,g,h};
    for(unsigned i=0;i<8;i++)out[i]=initial[i]+x[i];
}
#ifdef HAVE_ARM_SHA2
__attribute__((target("arch=armv8-a+crypto")))
static void hash_arm(const unsigned char *p,unsigned width,uint32_t out[8]){
    uint32_t w[16];words(p,width,w);
    uint32x4_t a=vld1q_u32(initial),b=vld1q_u32(initial+4),m[4];
    for(unsigned i=0;i<4;i++)m[i]=vld1q_u32(w+4*i);
    for(unsigned i=0;i<16;i++){
        unsigned q=i&3;
        if(i>=4){
            m[q]=vsha256su0q_u32(m[q],m[(q+1)&3]);
            m[q]=vsha256su1q_u32(m[q],m[(q+2)&3],m[(q+3)&3]);
        }
        uint32x4_t wk=vaddq_u32(m[q],vld1q_u32(k+4*i)),old=a;
        a=vsha256hq_u32(a,b,wk);
        b=vsha256h2q_u32(b,old,wk);
    }
    vst1q_u32(out,vaddq_u32(a,vld1q_u32(initial)));
    vst1q_u32(out+4,vaddq_u32(b,vld1q_u32(initial+4)));
}
#endif
typedef void (*hash_fn)(const unsigned char *,unsigned,uint32_t [8]);
struct table {
    uint32_t *keys,*slots,*tiny;
    size_t mask,count;
    unsigned width,hardware;
    hash_fn hash;
};
struct banana_hit {size_t pos;uint32_t id;};

unsigned banana_anchor_abi(void){return 2;}
void banana_anchor_free(void *opaque){
    struct table *t=opaque;
    if(t){free(t->keys);free(t->slots);free(t->tiny);free(t);}
}
static size_t slot_for(const struct table *t,const uint32_t h[8]){
    size_t s=(h[0]*UINT32_C(0x9e3779b1))&t->mask;
    while(t->slots[s]&&memcmp(t->keys+8*(t->slots[s]-1),h,8*sizeof(uint32_t)))
        s=(s+1)&t->mask;
    return s;
}
void *banana_anchor_create(const unsigned char *digests,size_t count,unsigned width,int force_portable){
    if(!digests||!count||count>100000||!width||width>32)return NULL;
    struct table *t=calloc(1,sizeof *t);if(!t)return NULL;
    size_t capacity=2;
    while(capacity<count*2)capacity*=2;
    t->mask=capacity-1;t->count=count;t->width=width;t->hash=hash_portable;
#ifdef HAVE_ARM_SHA2
    if(!force_portable&&(getauxval(AT_HWCAP)&HWCAP_SHA2)){t->hash=hash_arm;t->hardware=1;}
#else
    (void)force_portable;
#endif
    t->keys=malloc(count*8*sizeof(uint32_t));t->slots=calloc(capacity,sizeof(uint32_t));
    if(!t->keys||!t->slots)goto fail;
    for(size_t i=0;i<count;i++){
        uint32_t *key=t->keys+8*i;
        for(unsigned j=0;j<8;j++)key[j]=be32(digests+32*i+4*j);
        size_t s=slot_for(t,key);
        if(t->slots[s])goto fail;
        t->slots[s]=(uint32_t)i+1;
    }
    if(width<=2){
        unsigned n=width==1?256:65536;
        t->tiny=malloc(n*sizeof(uint32_t));if(!t->tiny)goto fail;
        for(unsigned i=0;i<n;i++){
            unsigned char bytes[2]={(unsigned char)(width==1?i:i>>8),(unsigned char)i};
            uint32_t h[8];t->hash(bytes,width,h);
            t->tiny[i]=t->slots[slot_for(t,h)];
        }
    }
    return t;
fail:
    banana_anchor_free(t);return NULL;
}
unsigned banana_anchor_hardware(const void *opaque){
    const struct table *t=opaque;return t?t->hardware:0;
}
/* Advances cursor by exactly the windows scanned, including hit-capacity
 * early returns. Positions are aligned to residue, never beyond length. */
int banana_anchor_scan(void *opaque,const unsigned char *data,size_t length,size_t *cursor,
                       unsigned stride,unsigned residue,size_t windows,struct banana_hit *hits,size_t capacity){
    struct table *t=opaque;
    if(!t||!data||!cursor||!stride||stride>32||!windows||!hits||!capacity||
       capacity>8192||residue>=stride||*cursor%stride!=residue||length>128u*1024u*1024u)return -1;
    if(length<t->width||*cursor>length-t->width)return 0;
    size_t pos=*cursor,n=0;
    while(pos<=length-t->width&&windows--){
        const unsigned char *p=data+pos;uint32_t id;
        if(t->tiny)id=t->tiny[t->width==1?p[0]:((unsigned)p[0]<<8|p[1])];
        else{
            uint32_t h[8];t->hash(p,t->width,h);
            id=t->slots[slot_for(t,h)];
        }
        if(id){hits[n].pos=pos;hits[n].id=id-1;n++;}
        pos+=stride;
        if(n==capacity)break;
    }
    *cursor=pos;return (int)n;
}
