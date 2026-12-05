# Original minimap artwork

This is the original BMMP package from the SM64 3DS Ultimate artwork, supplied by the maintainer for the RG DS port. The package is not a ROM, nor is it a generated retail ROM cache. The loader remains unchanged in format.

- Upstream: https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate
- Upstream source revision used to reproduce the exact supplied pack: `ded2ad283290436687bc81cc4b52c9833e7b09c3`.
- Size: 12,770,674 bytes; 47 illustrated maps, 59 sprites including 34 music banners.
- SHA-256: `1878f3fdbf7e165e1c2f3a67ea601ce2aac24b8e72c09f6b0d4192ba559ca2bd`.
- Credits: Epic0522 (map/HUD pictures, layout, music-banner art and concept), alecpike (Bob-omb Battlefield), Turtle Boy (Lethal Lava Land and Whomp's Fortress), SlyP54 (Castle Grounds), Bruz (Castle Interior), and SM64DS minimap contributors documented by Mario Wiki, as listed upstream.
- The original port's README records Epic0522's permission and requests attribution. This notice preserves that statement and does not assert blanket redistribution permission from all other rights holders or apply the GPL to artwork. Super Mario 64 belongs to Nintendo.

The installation packager includes the unmodified `minimap.pack` at `ports/sm64ex-alo-exp/minimap.pack`, next to `game.elf`, together with this notice. The original bitmaps have priority; absent maps use the terrain fallback. The ROM-local HUD, cache and save directories are unchanged. The maintainer requested inclusion in installation ZIPs (including the intended release ZIP). The exact file is pinned by SHA-256. Inclusion in a personal test candidate does not remove the independent public redistribution review.
