# SM64 RG DS Plus — P0 final technical audit

Baseline: `211dbdb54883850f7379b481e6b137c6e2fcf005`, branch experimental/rgds-rom-later. Donor: AloUltraExt/sm64ex-alo `7ac5fa9c0e4b8dd4c42b06a08d32549da887e722`. Existing physical FPS is reported good by the maintainer; preserve it. Baseline public regressions [47555191101](https://github.com/Luiz-Wendland/sm64ex-bananaos/actions/runs/47555191101) and ARM64 link [47555191140](https://github.com/Luiz-Wendland/sm64ex-bananaos/actions/runs/47555191140) succeeded.

## P0.1 / P0.5 — source audit

| Area | Evidence in baseline | Later round |
|---|---|---|
| Simulation | donor pc_main.c produces one game iteration and audio update, then patches matrix, title, transitions, HUD, dialog, paintings and particles for a second render. | Keep US 30 Hz logic and nominal 60 Hz presentation. |
| Pacing | gfx_sdl2.c swaps, then waits the remaining frame interval with usleep. PC vsync and timer pacing are separate. Lower UI call sits between the two presentations. | P2/P3 measure before considering changes. |
| Controls | SDL map selects left stick movement and digital C-buttons. Game's adjust_analog_stick retains native threshold 8 and 64 magnitude limit. Port's extra threshold now defaults to 0. | Preserve existing saved values and controller mappings; physical confirmation P2. |
| Lower UI | banana_ui.c fills 76,800 pixels and draws 57,600 map pixels each eligible ~33 ms update. Equality comparison happens after complete redraw. | P1 static composition and event-driven dynamic layer, pixel equality. |
| Original maps | load_pack allocates 47 maps of 256x256x4 bytes = 11.75 MiB pixel data. A 4-map cache needs 1 MiB plus metadata and composition memory. | P1 indexed on-demand maps, keep exact original art. |
| Terrain | banana_map.c already has a bounded four-slot LRU for restored collision spans. | P1 audit invalidation and reuse rather than replace. |
| DRM | banana_bottom.c uses an existing SDL-owned DRM fd, separate CRTC, mapped dumb buffer and nearest scaling. Full physical panel writes; no pageflip synchronization or explicit successful-path teardown. | P1 writes and tearing; P2 lifetime and recovery. |
| Audio | donor SDL 32 kHz stereo S16 queue requests 512 samples; desired buffering 1100 frames, cap 6000. Menu pauses audio. | P2 review queue and device recovery. |
| Menu | staged settings, save rollback, focus and reconnect release gates already exist. | P2 audit edge cases; keep shortcuts and no extra options. |
| GLES | donor already contains three-point filtering, 64-entry shader pool, per-draw streaming VBO; texture cache in gfx_pc.c invalidates the entire pool on exhaustion. Dither uniforms already have some caching. | P3 verify flags, measure misses/uploads, inspect bounds; no speculative rewrite. |
| Loader | validated ROM, flock, staged reconstruction, digest-based cache and stamp-last publication; upper progress fallback for unconfirmed lower panel. | P4 review invariants only. |
| Package | deterministic archive, exact minimap/credits, target ABI audit. Existing candidate not cleared for redistribution. | P4 reconcile stale docs and provenance audit; no private CI, ROM or generated resources. |

Audit covers port-owned subsystems and their modified pinned-donor interfaces, not a line-by-line review of every inherited gameplay routine.

## P0.2 — telemetry

Set BANANA_PROFILE=1 in the launcher environment. Off by default, independent of BANANA_PERF_LOG and the existing red overlay. Bounded counters and one summary per ~second of active gameplay. No GL queries, sysfs writes, waits, render or gameplay changes. No per-frame allocation. Percentiles are exact for each window within capacity; omitted if saturated. Menu pauses and gaps greater than one second reset continuity, with gaps logged. Diagnostic IO itself can perturb timings; compare disabled.

- logic_hz, swaps_hz, base, interp: logic starts and actual swap returns, not independent scanout counts.
- frame, base_frame, interp_frame: swap-return intervals ending at each type, p50/p95/p99/max in milliseconds.
- swap, pacing_wait, logic_pair, bottom_call: SDL swap time, donor timer wait, full paired pass, lower UI time (including no-ops).
- input_to_swap: changed filtered pad to next returned swap, not sensor-to-photon. Multiple changes coalesced until swap.
- bottom_writes and bottom_bytes: actual full physical panel writes and visible pixel bytes.
- audio_queue_min/max_frames: pre-enqueue SDL queue samples; zero queue observations are not measured ALSA underruns.
- process_cpu_one_core_pct (may exceed 100 on multi-core), system_cpu_pct, RSS, peak RSS, available system memory, explicitly named CPU/SoC/GPU thermal zones.
- gpu_panfrost_fragment_pct and vertex_tiler_pct: per-client real job busy time deltas, deduplicated by DRM client ID and device. engine_max is the larger engine load, not aggregate GPU_ACTIVE. gpu_active_pct=NA; no hardware GPU_ACTIVE counter available through this reader. GPU clock separately, never as usage.

See [DRM usage stats](https://docs.kernel.org/gpu/drm-usage-stats.html) and [Panfrost](https://docs.kernel.org/gpu/panfrost.html). Profiling counters may be disabled by firmware; missing, changed, regressed, malformed or impossible (>100%) windows produce NA. No automatic profiling/sysfs setting change.

## P0.3 / P0.4 — pacing and control review

Pinned US HIGH_FPS_PC=1 USE_GLES=1 path preserves the donor scheduler and interpolator. Nominal target 16.667 ms swaps and 33.333 ms logic, not a measured result. Capture different base/interpolated intervals to see whether the lower call or waits affect pacing. Filtered pad timestamp is taken after the existing merge/menu gate; no claim of physical input or display latency.

## Physical baseline pending

Use an ordinary brief segment with both panels active at 320x240 and 640x480, collect BANANA-PROFILE v=1 from launch.log, compare with telemetry off. Record firmware, build, resolution and unavailable metrics. Check gentle analog deflection and neutral release. No full game census or mandatory long soak. Keep ROM, cache, config and saves. No fabricated physical data or performance regression claims.

## P0 acceptance

Source review and worklist, bounded optional telemetry, actual patch application and synthetic host/ARM64 tests, public ARM64 link and regression suite. Target-device measurements remain explicitly pending. P1–P4 are not implemented in this round.
