# SM64 RG DS Plus — P1 lower-screen optimization

Baseline: [ac5479f](https://github.com/Luiz-Wendland/sm64ex-bananaos/commit/ac5479f4265a020d3ae2bcff1607223ce5581581), P0. The original BMMP artwork, ROM-local HUD, layout, marker coordinates, power-meter state machine, music, top renderer and game timing stay unchanged.

| Stage | Implementation |
|---|---|
| P1.1 | Retain pre-rendered 320x240 background, invalidated by map identity/source and actual area. |
| P1.2 | Fixed-capacity dynamic draw list, preserving original painter order. |
| P1.3 | Compare visual commands, skip unchanged scenes; restore old/new changed row spans and replay overlapping commands. |
| P1.4 | Clip sprite work to dirty spans; opaque rows memcpy, original integer alpha blend for other pixels, identical nearest-neighbor red coins. |
| P1.5 | Parse and validate BMMP offsets and sprite extents without loading map pixels. |
| P1.6 | Four-map LRU with buffer reuse; read only a requested map, keep original artwork and HUD sprites. Invalid or short map read falls back to terrain. |
| P1.7 | Retain existing four-slot immutable collision-map cache and current-area failure memoization. Use actual collision area for drained-moat fallback; avoid new terrain rasterization on ordinary redraw. |
| P1.8 | Scale only changed source row spans into the physical DRM buffer; exact byte count, pitch padding untouched. |
| P1.9 | Review synchronization: retain SDL-owned DRM fd, no new master, no page-flip event consumer and no blocking vblank wait. Smaller writes reduce the live-buffer update window but do not guarantee tear-free scanout. Proper independently synchronized scanout needs physical validation; do not risk the working dual-panel path merely to add it. |
| P1.10 | Differential fixture compares actual pinned P0 and P1 renderer pixels for synthetic map/HUD/alpha/transition/menu scenarios; tests exact reads of all 47 real map records and host/ARM64 pitched scaler. |

The game composition and menu overlay are separate buffers so closing the red menu or losing the touch Settings hint cannot leave stale overlay pixels. No menu options were added. The existing ~33 ms eligible lower-panel update cadence is unchanged; dirty menu transitions still present immediately. Original maps are opened read-only for the session. Loading a malformed replacement does not discard a valid prior pack. Retain the existing process-lifetime DRM ownership; suspend/reopen/teardown is P2.

## Memory and work

47 x 256 x 256 x 4 = 12,320,768 bytes (11.75 MiB) of original map pixels previously allocated eagerly. Four resident maps require at most 1,048,576 bytes (1 MiB), a theoretical reduction of 10.75 MiB in map pixels. The new 320x240 background and separate overlay add 614,400 bytes (0.586 MiB), plus small metadata, dirty-span and draw-list storage. Net pixel-storage reduction is approximately 10.16 MiB, before allocator overhead, page cache and actual RSS. HUD and music pixels remain resident. The separate existing terrain cache is unchanged. The SD card is read only on map misses; an area transition can therefore include a 256 KiB read instead of all maps loading at startup.

The old 76,800-pixel clear and 57,600-pixel map blend per eligible update are now performed only when the background changes. A static scene causes no restoration, repaint or DRM write. Dynamic changes restore the union of previous/new affected spans, preserving overlap and alpha. DRM writes are exact nearest-neighbor equivalents of a complete scale; a span can include unchanged pixels between changed endpoints. No full-panel wait or CPU/GPU synchronization is introduced.

## Evidence and limits

P0's BANANA_PROFILE=1 adds ui_composes, ui_backgrounds, ui_dirty_pixels, ui_map_reads and ui_map_hits; bottom_bytes now counts actual physical pixel writes, not full panel size for every update. The counters are optional and report the work performed, not estimated FPS improvements. Compare a brief ordinary gameplay segment using P0 vs P1. Device testing must confirm SD transition latency, physical scanout/tearing, and both panels; host/QEMU pixel equality does not certify physical timing. No private workflow, ROM, cache format, save or renderer change. No P2 or later implementation in this round.
