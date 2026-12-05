# Common handheld menu — SM64 implementation

Scope: one integrated Mario-only update. OoT is a design reference, not a modified repository. Retain P0–P4, original upper power meter, two screens, normal game saves and 30 Hz gameplay logic. All port-owned menu/setup UI is English.

## State and transaction

`src/banana_settings.h` defines a plain C settings snapshot; the donor configfile owns storage in conf/sm64config.txt, preserving native space-separated keys, existing bindings and volume units. Menu owns live/draft snapshots. Built-in image profiles compare four fields: resolution, FPS target, filtering, dithering. Original 320x240/30/3-point/on; Recommended 320x240/60/3-point/on; Custom recalls the most recent successfully applied non-built-in image. An older custom active image with no saved custom record seeds that record on load. Built-ins never overwrite it. Cancel never publishes a draft. A save failure restores every changed setting and releases a prepared framebuffer. No import/export, JSON, arbitrary files, autosave or save states.

New keys: banana_fps (30/60), banana_overlay (0/1/2), banana_custom_valid and four banana_custom_* keys. Legacy boolean banana_profiler migrates to Off/Simple, remains written for old readers; legacy in-range deadzone, rumble, controls, audio and image choices preserved. Existing atomic fsync/rename config save is authoritative. Only settings are persisted, not gameplay progress.

## Menu and control ownership

Five common tabs in order: Presets, Display, Controls, Audio, Advanced. Same 320x240 red Miyoo/OoT-derived font and rows. L/R tabs, raw physical D-pad, A select, B back/cancel, Start apply; touch release, list scroll, sliders, per-tab focus and lower repaint. Remove All and X/Y preset shortcuts. Environment audio is Advanced. Mapping is a Controls submenu; assign each 16 available standard physical gamepad keys to any 18 original N64 digital or stick-direction actions or Unassigned. Preserve keyboard bindings and non-edited entries; one existing gamepad conflict asks for swap/move confirmation, ambiguous/full legacy slots reject rather than discard silently. Restore controls confirms and stages only default bindings and additional deadzone 0. Guide/F1 and evdev F2 are outside mapping; raw Start still owns shortcuts even when mapped for gameplay. Rumble slider conditional on actual attached SDL Haptic or game-controller rumble capability and donor RUMBLE_FEEDBACK. Existing game-generated motor events and persisted strength used, clamp safe magnitude and duration, stop on menu/suspend/zero. Actual motor output on BananaOS remains unverified.

## Presentation and telemetry

The ALO HIGH_FPS_PC donor initially emits an interpolated midpoint, then patch_interpolations restores the current pose for its second draw. 30 mode defers the first display task before renderer/swap, patches it, then renders the canonical task once, pacing at the original 30 Hz. 60 mode retains midpoint + canonical draw and original 30 Hz logic/audio/rumble ticks. Rate changes reset timing. No frame skipping based on load, no FPS unlimited, no gameplay speed changes. No hard guarantee of physical target FPS.

Advanced overlay Off/Simple/Detailed. Simple displays Presentation x/s (returned software swaps) and Logic x Hz. Detailed shares the P0/P3 instrumentation and 1 Hz system sampling; no independent proc/sysfs polling pipeline. Process CPU normalized to one core, system CPU, Panfrost fragment/vertex-tiler job attribution, clock when exposed, GPU Active N/A, RSS/available RAM, identified CPU/SoC/GPU temp, frame interval and audio minimum queued frames. No claim of panel refresh or physical GPU utilization. Detailed alone does not flood stderr; BANANA_PROFILE=1 still enables full diagnostic log. Pause/resume invalidates measurement continuity. No kernel settings or new runtime dependencies.

## First launch

All user-visible loading steps, errors, retry/back actions and title in English. Same real progress domains, upper cover and lower progress, conservative upper fallback, no extra status noise; no change to recipes, asset preparation child, cache stamp or ROM requirement.

## Validation scope

Source-only host/ARM64 tests compile exact donor frame owner, state transaction and original stick logic; exercise legacy config migration, persistence across fresh processes, save failure rollback, preset recall and cancel, remap conflicts and raw chords, touch release and scroll, rumble availability gating, overlay data semantics, English first-launch preview and previous P0–P4 regressions. Public ARM64 reference/reservation link and package verification. Actual device cadence, rumble output, menu ergonomics and lower/upper layout pending physical test. Public redistribution/provenance restrictions remain as in P4.

## Final consistency review

Shared labels follow OoT `perf/p2-gpu` at `8d0b12e`: Original / Recommended / Custom; Presets / Display / Controls / Audio / Advanced. SM64 retains 30 Hz logic, nearest/three-point texture sampling, its own saved config format and rumble capability gating. Off avoids overlay clock reads and counter accumulation unless the separate opt-in log is active. Host presentations explicitly say host. Removing a dropped evdev device clears its stale recovery flag; normal neutral-input wake protection remains. The local builder stages only tracked port sources, rejects dirty/untracked checkouts, and ZIP verification rejects special permission bits and dangling output symlinks. Public metadata only; no change to release restrictions. Physical firmware/rootfs compatibility is still a separate gate.
