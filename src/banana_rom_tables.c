// SPDX-License-Identifier: GPL-3.0-or-later
#ifdef BANANA_ROM_TABLES
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

#include <ultra64.h>
#include "types.h"
#include "game/memory.h"
#include "pc/platform.h"

_Static_assert(sizeof(void *) == 8, "The DMA packs use the ARM64 layout");
_Static_assert(offsetof(struct DmaTable, anim) == 16, "DMA header layout changed");
_Static_assert(sizeof(struct Animation) == 40 && offsetof(struct Animation, values) == 16,
               "Animation header layout changed");

void *banana_rom_dma_table(const char *path, unsigned count, unsigned max_record)
{
    FILE *f = fopen(path, "rb");
    struct DmaTable *table = NULL;
    if (!f) goto invalid;
    if (fseek(f, 0, SEEK_END) != 0) goto invalid;
    long length = ftell(f);
    size_t header = offsetof(struct DmaTable, anim) + count * sizeof(struct OffsetSizePair);
    if (length < 0 || (size_t)length < header || length > 1024 * 1024 ||
        fseek(f, 0, SEEK_SET) != 0) goto invalid;
    table = malloc(length);
    if (!table || fread(table, 1, length, f) != (size_t)length || table->count != count) goto invalid;
    for (unsigned i = 0; i < count; ++i) {
        size_t offset = table->anim[i].offset;
        unsigned size = table->anim[i].size;
        if (offset < header || offset > (size_t)length || size == 0 || size > max_record ||
            ((size + 15u) & ~15u) > (size_t)length - offset) goto invalid;
    }
    fclose(f);
    fprintf(stderr, "BANANA-ROM: %s, %u DMA entries\n", path, count);
    return table;

invalid:
    if (f) fclose(f);
    free(table);
    sys_fatal("Invalid or missing %s; run the ROM preparer before launching", path);
    return NULL;
}
#endif

#ifdef BANANA_ROM_COLLISION
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "pc/platform.h"

/* The link keeps the upstream symbols and replaces each object's bytes with an
 * RW reservation. They are filled before gameplay first takes their addresses. */
#define COLLISION(level, name, block, offset, size, crc) extern unsigned char name[];
#include "collision-us.inc"
#undef COLLISION
extern unsigned char __banana_collision_start[], __banana_collision_end[];

static const struct CollisionSpan {
    unsigned char *data;
    size_t size;
    uint32_t crc;
} spans[] = {
#define COLLISION(level, name, block, offset, size, crc) {name, size, crc},
#include "collision-us.inc"
#undef COLLISION
};


/* Exact area identities from the pinned collision recipe (45 playable areas).
 * The game copies terrain into its level pool; use the authenticated original
 * span, not an unbounded pointer into the live pool. */
const int16_t *banana_rom_map_terrain(int level,int area,size_t *words)
{
    const unsigned char *data=NULL;
    if(!words||area<0||area>=8)return NULL;
    *words=0;
    switch(level*8+area){
        case 1*8+0: data=bbh_seg7_collision_level; break;
        case 2*8+0: data=ccm_seg7_area_1_collision; break;
        case 2*8+1: data=ccm_seg7_area_2_collision; break;
        case 3*8+0: data=inside_castle_seg7_area_1_collision; break;
        case 3*8+1: data=inside_castle_seg7_area_2_collision; break;
        case 3*8+2: data=inside_castle_seg7_area_3_collision; break;
        case 4*8+0: data=hmc_seg7_collision_level; break;
        case 5*8+0: data=ssl_seg7_area_1_collision; break;
        case 5*8+1: data=ssl_seg7_area_2_collision; break;
        case 5*8+2: data=ssl_seg7_area_3_collision; break;
        case 6*8+0: data=bob_seg7_collision_level; break;
        case 7*8+0: data=sl_seg7_area_1_collision; break;
        case 7*8+1: data=sl_seg7_area_2_collision; break;
        case 8*8+0: data=wdw_seg7_area_1_collision; break;
        case 8*8+1: data=wdw_seg7_area_2_collision; break;
        case 9*8+0: data=jrb_seg7_area_1_collision; break;
        case 9*8+1: data=jrb_seg7_area_2_collision; break;
        case 10*8+0: data=thi_seg7_area_1_collision; break;
        case 10*8+1: data=thi_seg7_area_2_collision; break;
        case 10*8+2: data=thi_seg7_area_3_collision; break;
        case 11*8+0: data=ttc_seg7_collision_level; break;
        case 12*8+0: data=rr_seg7_collision_level; break;
        case 13*8+0: data=castle_grounds_seg7_collision_level; break;
        case 14*8+0: data=bitdw_seg7_collision_level; break;
        case 15*8+0: data=vcutm_seg7_collision; break;
        case 16*8+0: data=bitfs_seg7_collision_level; break;
        case 17*8+0: data=sa_seg7_collision; break;
        case 18*8+0: data=bits_seg7_collision_level; break;
        case 19*8+0: data=lll_seg7_area_1_collision; break;
        case 19*8+1: data=lll_seg7_area_2_collision; break;
        case 20*8+0: data=ddd_seg7_area_1_collision; break;
        case 20*8+1: data=ddd_seg7_area_2_collision; break;
        case 21*8+0: data=wf_seg7_collision_070102D8; break;
        case 22*8+0: data=castle_courtyard_seg7_collision; break;
        case 23*8+0: data=pss_seg7_collision; break;
        case 24*8+0: data=cotmc_seg7_collision_level; break;
        case 25*8+0: data=totwc_seg7_collision; break;
        case 26*8+0: data=bowser_1_seg7_collision_level; break;
        case 27*8+0: data=wmotr_seg7_collision; break;
        case 28*8+0: data=bowser_2_seg7_collision_lava; break;
        case 29*8+0: data=bowser_3_seg7_collision_level; break;
        case 30*8+0: data=ttm_seg7_area_1_collision; break;
        case 30*8+1: data=ttm_seg7_area_2_collision; break;
        case 30*8+2: data=ttm_seg7_area_3_collision; break;
        case 30*8+3: data=ttm_seg7_area_4_collision; break;
        default:return NULL;
    }
    for(size_t i=0;i<sizeof spans/sizeof spans[0];i++)if(spans[i].data==data){
        *words=spans[i].size/sizeof(int16_t);return (const int16_t *)(const void *)data;
    }
    return NULL;
}

static uint32_t crc32(const unsigned char *data, size_t size)
{
    uint32_t crc = UINT32_MAX;
    while (size--) {
        crc ^= *data++;
        for (int bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

void banana_rom_collision_init(void)
{
    FILE *f = fopen("collision.arm64", "rb");
    char magic[8];
    if (!f || fread(magic, 1, sizeof magic, f) != sizeof magic ||
        memcmp(magic, "SM64COL1", sizeof magic) != 0) goto invalid;
    for (size_t i = 0; i < sizeof spans / sizeof spans[0]; ++i) {
        const struct CollisionSpan *s = &spans[i];
        if (fread(s->data, 1, s->size, f) != s->size || crc32(s->data, s->size) != s->crc)
            goto invalid;
    }
    if (fgetc(f) != EOF || ferror(f)) goto invalid;
    fclose(f);
    uintptr_t start = (uintptr_t)__banana_collision_start;
    size_t length = (uintptr_t)__banana_collision_end - start;
    long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0 || start % (size_t)page_size || length % (size_t)page_size ||
        mprotect((void *)start, length, PROT_READ) != 0)
        sys_fatal("Could not protect the restored collision pages");
    fprintf(stderr, "BANANA-ROM: restored %zu level collision spans\n", sizeof spans / sizeof spans[0]);
    return;

invalid:
    if (f) fclose(f);
    sys_fatal("Invalid or missing collision.arm64; run the ROM preparer before launching");
}
#endif

#ifdef BANANA_ROM_TABLES
/* Independent asset groups are restored before game memory is used. */
void banana_rom_assets_init(void)
{
#ifdef BANANA_ROM_SKYBOX
    extern void banana_skybox_runtime_init(void);
    banana_skybox_runtime_init();
#endif
#ifdef BANANA_ROM_COLLISION
    banana_rom_collision_init();
#endif
#ifdef BANANA_ROM_VERTICES
    extern void banana_rom_vertices_init(void);
    banana_rom_vertices_init();
#endif
#ifdef BANANA_ROM_ARRAYS
    extern void banana_rom_arrays_init(void);
    banana_rom_arrays_init();
#endif
#ifdef BANANA_ROM_GFX
    extern void banana_rom_gfx_init(void);
    banana_rom_gfx_init();
#endif
#ifdef BANANA_ROM_SCRIPTS
    extern void banana_rom_scripts_init(void);
    banana_rom_scripts_init();
#endif
 
}
#endif
