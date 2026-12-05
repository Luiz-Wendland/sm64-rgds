# SM64 RG DS Plus — P3 technical evolution and fidelity

Baseline P2 [bc0ca95](https://github.com/Luiz-Wendland/sm64ex-bananaos/commit/bc0ca950f3ca40cf6890340574f89b44939bbf93); public [regressions](https://github.com/Luiz-Wendland/sm64ex-bananaos/actions/runs/47558758909) and [ARM64 link](https://github.com/Luiz-Wendland/sm64ex-bananaos/actions/runs/47558758853) passed. Donor AloUltraExt/sm64ex-alo 7ac5fa9c0e4b8dd4c42b06a08d32549da887e722. Actual target: VERSION=us, EXTERNAL_DATA=1, USE_GLES=1, HIGH_FPS_PC=1, BANANA_SECOND=1, TARGET_ARCH=armv8-a, default compiler optimization -O2. Preserve good existing performance, no speculative -Ofast/LTO or Vulkan.

## P3.1 — selective comparison of other ports

| Reference | Inspected evidence / decision |
|---|---|
| [SM64EX nightly](https://github.com/sm64pc/sm64ex/blob/d7ca2c04364a6dd0dac58b47151e04e26887e6f0/src/pc/gfx/gfx_pc.c) | Same 64-entry combiner and whole-pool texture rollover; not an improvement to merge. |
| [CoopDX](https://github.com/coop-deluxe/sm64coopdx/blob/8cd6e5977d9f920d51ca71f2c61801d019ed79c6/src/pc/gfx/gfx_pc.c) | Bounded cyclic CPU combiner mapping; independently implement safe reuse in existing ALO architecture. Do not merge network, scripts, model/texture mods or incompatible shader keys. |
| [FunKey](https://github.com/FunKey-Project/sm64-port/blob/f8662af1ebe6d51f215b67ba35382400ddbd3e88/src/pc/gfx/gfx_pc.c) | Same cache structure; CPU-oriented simplification does not justify replacing hardware GLES or removing sky/fog. |
| [PSP](https://github.com/z2442/sm64-port/blob/ff976df2dbae134388da6600ec0324744c2ad8fb/src/pc/gfx/gfx_psp.c) | PSP-specific backend; no direct GU/Media Engine import into Linux GLES. |
| [3DS Ultimate](https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate/blob/ded2ad283290436687bc81cc4b52c9833e7b09c3/src/pc/gfx/gfx_3ds.c) | Hardware-specific 3DS backend; retain already-integrated original maps/banners and existing attribution, no PICA200 dependencies. |
| [Miyoo64](https://github.com/mr-finster/miyoo64) | Project documents dual-core software drawing and ROM-local reconstruction; no reason to replace working Panfrost with software rasterization or import save states. |
| [OMM](https://github.com/PeachyPeachSM64/sm64ex-omm) | Public default branch documents model/texture caching and moveset changes, not the requested renderer source path (404). Do not import gameplay or assume implementation/license compatibility. |

No new third-party source or copyrighted artwork imported; improvements implemented in the existing pinned donor patch. Comparison is targeted, not a comprehensive review or license clearance of every external project.

## P3.2 — fidelity

- Explicitly enable the donor THREE_POINT_FILTERING path in the actual port build; the existing enabled texture filtering option uses three-point N64 sampling, disabled uses nearest. GLSL shader equations, coordinate convention and wrap modes remain donor code. This changes filtered pixels compared with earlier bilinear builds; physical performance/appearance must be checked.
- Preserve current RGB555/dither matrices and noise clock, but upload valid noise parameters on first use and after actual changes. Preserve alpha threshold, fog formula, texture edge, depth format (16-bit), depth test and decal offset; no new sorting or global depth bias.
- Color-target copies use replacement, not accidental leftover N64 alpha blend; restore original game blend state. Preserve capture pass for game features. No new readbacks or synchronization.
- Water, skyboxes, shadows, particles and camera/platform/object interpolation stay on ALO's existing paths. No evidence justifies replacing their equations or changing physical/gameplay logic.

## P3.3 — efficiency and resource correctness

1. External texture identity is the exact resolved PNG name. Previously RDP texel length was passed to a checksum routine on the name pointer (out-of-bounds read risk); preload also used checksum zero while demand did not. Unify keys; own name storage; cold LRU eviction with both selected tile records pinned. Keep existing 4096-object capacity and precache preference. No full cache reset or global invalidation.
2. GL object names are opaque, not valid dense array indices. Use a bounded 4096-handle table with separate GL names, dimensions and filtering, including neutral slot zero. Cache actual texture bindings per unit, restore game binding when framebuffer/overlay drawing changes it. Upload size and sampler parameters remain exact.
3. CPU color-combiner records safely recycle after flush; stable linked-program slots bounded at 256, never evict a program still referenced by a combiner. Exhaustion is an explicit error rather than writing beyond arrays. Vertex shader stages reused by exact source (64 cached, overflow compiles transiently), fragment stages and program links stay separate. Bound shader-source writes, clamp driver log lengths, verify links and skip inactive attribute locations without changing strides.
4. Per-program cached filter/size arrays and noise/dither values; GL program and texture binding caches; no GL query in ordinary draw for blending. Preserve the streaming VBO path (no unmeasured subdata/orphan/ring changes). Count actual draws/triangles, VBO bytes, texture hits/misses/evictions/uploads/bytes/binds, program binds, vertex stage hits/compiles, program links, uniform writes and combiner misses via optional P0 profiler, including startup separately.
5. Menu validation allocates the actual candidate main render target and retains it until the config transaction commits. Failed config save cancels candidate; next frame switches only to complete target, then releases old owned objects. Keep 16-bit depth and existing capture dimensions. Clean up program/texture/target/VBO objects on valid-context shutdown; if context permanently lost, free CPU shader source copies and let SDL release context. Do not add GPU waits or new kernel changes.

## P3.4 — targeted validation and boundaries

Actual patched donor tests: exact-name eviction under saturation, selected tile protection, bounded hash/LRU integrity on host and ARM64/QEMU; actual full backend on software Mesa GLES3: filtering pixel vs calculated three-point, nearest, >1024 GL name, >64 linked programs, vertex-stage reuse, uniform cache, render-target binding restoration and transactional resize; existing P0/P1/P2 tests and public ARM64 reference/reservation link. Device follow-up: brief same segment P2 vs P3 (320x240 and 640x480 if used), look at trees/fog, water, shadows, particles, transitions, camera and dual-screen HUD/music; compare BANANA_PROFILE startup/steady counters. No performance claims based on Mesa/QEMU. Retain normal settings, cache format, original HUD/power visibility, controls, save timing and 30 Hz logic / 60 Hz presentation. No P4 cleanup, ZIP publication or physical certification here.
