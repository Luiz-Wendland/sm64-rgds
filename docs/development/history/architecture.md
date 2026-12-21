# Development retrospective: why SM64 RGDS preserves the native GLES foundation

The RG DS Plus needed a game that feels like a native two-screen handheld port, not another experiment that happens to display Nintendo 64 graphics. SM64 RGDS is an evolution of [GASQBDUV's original Banana OS dual-screen port](https://github.com/GASQBDUV/sm64ex-bananaos), with [AloUltraExt's sm64ex-alo](https://github.com/AloUltraExt/sm64ex-alo) as the pinned native code lineage and lower-screen art/design from [Epic0522's 3DS Ultimate port](https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate). The most important engineering decision here was different from OoT: preserve a rendering and gameplay path that already worked.

## 1. Early hardware experiments

An earlier native ARM64/GLES experiment on Banana OS 0.5.3.6 used the PC Fast3D frontend with the handheld's SDL/EGL/GLES/Panfrost stack. It required host armips and final AArch64 link fixes, but reached the entrance of the game. An early session returned to the launcher after 65 s (reason not established), and a later launch encountered an ALSA device-busy error. These were real bring-up issues, not evidence that the renderer needed replacement.

The later `741792d` experiment recorded twelve consecutive windows at 60.00 completed SDL presentations/s in level 16, area 1, with 16.70–16.73 ms p95 swap intervals. Fast3D submission took 1.37–2.67 ms, while swap took 12.07–13.73 ms. The separate GPU sample showed 20.13% fragment and 2.29% vertex/tiler activity. Another revision, `1c41be6`, also reached 60 host swaps/s. This indicated headroom in those sampled scenes and supported keeping the native GLES path. It was not a controlled speedup comparison or a guarantee of unique physical frames. See [retained early reports](legacy-experiments.md).

## 2. Why not replace a working renderer?

The larger N64-port research included software rasterization, shared renderer experiments and per-game source conversions. None justified replacing a good SM64 frontend with a second graphics stack. The PC Fast3D path was already working on the target GPU, and its native game simulation/interpolation was a better fit for this game than a cross-process bridge or a generic experimental renderer.

We compared several established ports during the final source review: SM64EX nightly, CoopDX, FunKey, PSP, 3DS Ultimate, Miyoo64 and OMM. Some contained useful cache or porting ideas; others shared the same cache weaknesses, used platform-specific graphics backends or altered gameplay outside our scope. There was no demonstrated reason to import a PSP/3DS hardware renderer, software rasterizer, networking/mod engine or moveset changes. These were targeted source comparisons, not a series of failed RG DS hardware builds. Details: [P3 renderer review](../../FINAL-P3-RENDERER.md).

GASQBDUV's existing adaptation was the natural starting point for the current product because its two-screen presentation and native game integration had already solved much of the relevant platform problem. We owe this foundation to the original authors; this is not a claim that we wrote the port from scratch.

## 3. Making the lower screen useful without wasting resources

The port retains the original illustrated map/HUD/music presentation and fallback terrain maps. The P0 audit showed a full lower-screen redraw at each eligible update even when little changed, and 47 maps loaded eagerly. The P1 work introduced retained composition, dirty row spans, exact painter ordering and a four-map cache. The theoretical map pixel memory dropped from 11.75 MiB to at most 1 MiB (before other buffers and overhead). The tests preserve pixels rather than claiming that the GPU or FPS became faster simply because less work is performed.

We deliberately kept one SDL-owned DRM path rather than adding an independent compositor/master or blocking vblank wait. Resume and connector failures required their own lifetime handling. See [P0 audit](../../FINAL-P0-AUDIT.md), [P1 lower-screen optimization](../../FINAL-P1-LOWER-SCREEN.md) and [P2 portable lifecycle](../../FINAL-P2-PORTABLE.md).

## 4. The physical integration problems

The work was not limited to rendering. Earlier and later tests required a reliable special menu, correct F2 + Start and F1 + Start behavior, separation of the analog stick from digital camera controls, preservation of the existing save format and an English first-launch flow. The lower screen could be darkened by the firmware launcher; restoring it through the firmware helper before asset preparation and after SDL teardown is part of the platform design, not a second display driver.

The physical validation on 05 December 2026, on Banana OS 0.6.0.1, observed both displays, menu entry, preferences persisting and the original map/music marker presentation. At the title screen, 320×240, the older device-test ELF achieved 59.48–60.00 upper swaps/s with the lower display active and 59.82–60.02 with it disabled, with about 30 logic ticks/s. That is useful evidence for retaining the two-panel design, but the title screen is not the worst gameplay workload. The exact final candidate still needs its own physical regression checks, including audio, saving progress and suspend/resume. See [hardware validation](../../hardware-validation.md).

## 5. The long ROM-independent build effort

The distribution work was the most substantial redesign. Moving textures and sound into external files did not make a conventional binary free of ROM-derived data. The audit found 9,972 bytes of Bob-omb Battlefield collision even with EXTERNAL_DATA=1. It also found 384 bytes of rendered vertices represented as native floats. Both exposed a much larger problem: geometry, collision, animations, Gfx, level scripts, tables and other data could still be embedded by an otherwise valid native link.

The first approach used private-reference extraction and exact structural contracts. The 47 collision tables (396,204 bytes) moved to checked native reservations, with verified local reconstruction. The technique was expanded to vertices, arrays, actor animation, display lists, script streams and complementary resource formats. Some attempted matches failed or were ambiguous; forward declarations caused duplicate symbols, and exact exceptions in optimized geometry/tables had to be handled without reverting donor changes. The solution was to preserve symbol semantics, derive source-only structural reservations where supported, authenticate reconstruction against the player's ROM and reject unresolved or tampered inputs rather than silently generate placeholders.

The P3 native link reported 8,455 vertex, 1,694 array, 3,758 Gfx, 1,123 script and 416 direct reservations plus 47 terrain collisions, with zero unresolved structural rows in that report. It also identified remaining unclassified file-backed data. A complete set of structural contracts does not automatically establish the provenance or redistribution status of every ELF byte. The illustrated minimap pack has separate attribution and redistribution considerations. The final installation candidate includes exact archive and cache checks; it is not automatically a cleared public release.

See [ROM-free development history](../../ROMFREE-HISTORY.md), [device-test and local build](../../ROMFREE-DEVICE-TEST.md), [final consolidation](../../FINAL-P4-CONSOLIDATION.md) and [release review](../../release-review.md).

## 6. Why this is the selected technical approach

| Decision | Engineering reason |
| --- | --- |
| Keep the GASQBDUV/ALO native game and Fast3D → GLES renderer | It has demonstrated handheld gameplay and good historical presentation cadence. Avoid introducing a new architecture to solve an unmeasured problem. |
| Original 30 Hz simulation with optional interpolated 60 presentation | Preserve the game's timing instead of equating swaps with logic or doubling game speed. |
| Optimize the existing two-screen UI and resource lifetime | Reduce actual redraw, memory and upload work while retaining the maps, HUD, music and gameplay fidelity. |
| Evidence-based cache, shader and framebuffer fixes | Correct bounds, identity, eviction and state-restoration errors without replacing a functioning pipeline or claiming a speculative FPS increase. |
| Firmware-compatible SDL/DRM lifecycle | No extra display owner, kernel changes or competing power daemon. |
| Verified player-side asset preparation | Keep the first launch self-contained with a user's ROM and durable caches, rather than requiring a private build repository. |

The current approach is the best-supported technical foundation for our goals, not a claim that it is the fastest possible SM64 port or that every scene and release is certified at 60 FPS. The earlier native GLES results were a reason to preserve what worked; the current work improves maintainability, fidelity, UI, resource correctness and preparation. Future renderer changes need a real, matched workload and visible improvement to justify them.

Current entry points: [development](../README.md), [hardware validation](../../hardware-validation.md), [release review](../../release-review.md).
