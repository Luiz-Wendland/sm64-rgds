# Changelog

## v1.0.1 (2026-12-29) — handover independence

- Self-contained build: only this repository plus one pinned public donor revision; no private repositories required. Documented x86_64 cross-build path.
- Declared `banana_audio_pause` in `banana_menu.h` (GCC 14 implicit-declaration fix).
- Tools, menus and performance overlay standardized to English.
- Retested on RG DS Plus on 2026-12-29. This release ships `game.elf` only; v1.0.0 remains the installable package.

## v1.0.0 (2026-12-05) — Device-test build

- Dual-screen gameplay, illustrated minimaps and music banners.
- English first-launch preparation with lower-screen progress.
- Red handheld menu with remembered image presets, controller remapping and audio settings.
- 30 and 60 FPS presentation targets, with original 30 Hz game logic.

Package source: `78623d3d69428459c90f3bbfa4e6138102b8c320`.

Public release approval remains pending; see [release review](docs/release-review.md).
