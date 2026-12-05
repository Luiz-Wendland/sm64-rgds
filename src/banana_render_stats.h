// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef BANANA_RENDER_STATS_H
#define BANANA_RENDER_STATS_H
#include <stdint.h>
enum BananaGfxStat {
    BANANA_GFX_DRAW,
    BANANA_GFX_TRIANGLES,
    BANANA_GFX_VBO_BYTES,
    BANANA_GFX_TEX_HIT,
    BANANA_GFX_TEX_MISS,
    BANANA_GFX_TEX_EVICT,
    BANANA_GFX_TEX_UPLOAD,
    BANANA_GFX_TEX_BYTES,
    BANANA_GFX_TEX_BIND,
    BANANA_GFX_PROGRAM_BIND,
    BANANA_GFX_VERTEX_HIT,
    BANANA_GFX_VERTEX_COMPILE,
    BANANA_GFX_PROGRAM_LINK,
    BANANA_GFX_UNIFORM,
    BANANA_GFX_COMBINER_MISS,
    BANANA_GFX_COUNT
};
extern int banana_profile_enabled;
void banana_profile_render(unsigned event,uint64_t value);
void banana_profile_init(void);
#define BANANA_GFX_STAT(event,value) do { if(banana_profile_enabled)banana_profile_render(event,(uint64_t)(value)); } while(0)
#endif
