<p align="center">
  <img src="branding/icon.webp" alt="Power Star" width="128" />
</p>

<h1 align="center">SM64 RGDS</h1>

<p align="center">
  A native dual-screen port of Super Mario 64 for the Anbernic RG DS Plus running Banana OS.
</p>

<p align="center">
  <a href="https://github.com/Luiz-Wendland/sm64-rgds/releases">Download</a> ·
  <a href="docs/installation.md">Installation</a> ·
  <a href="docs/controls.md">Controls</a> ·
  <a href="docs/building.md">Building</a>
</p>

This project builds on [GASQBDUV's original Super Mario 64 port for Banana OS](https://github.com/GASQBDUV/sm64ex-bananaos). Their work on the dual-screen adaptation is the foundation of SM64 RGDS.

## Features

- Dual-screen support with gameplay on the upper screen.
- Live level maps, HUD and music information on the lower screen.
- Illustrated minimaps with a terrain-map fallback.
- Original 30 Hz game logic with optional 60 FPS interpolation.
- Image presets, button remapping and audio settings.
- Game assets prepared locally from your own ROM on first launch.

| Gameplay (top screen) | Minimap (bottom screen) |
| :---: | :---: |
| ![Mario outside Peach's Castle](docs/screenshots/gameplay.png) | ![Castle grounds minimap](docs/screenshots/map.png) |

Both screens were captured together on an RG DS Plus running Banana OS 0.6.0.1.

## Screenshots

| Presets | Audio |
| :---: | :---: |
| ![Presets on the lower screen during gameplay](docs/screenshots/presets.png) | ![Audio settings on the lower screen during gameplay](docs/screenshots/audio.png) |

## Compatibility

Tested for first launch, gameplay and settings on the RG DS Plus running Banana OS 0.6.0.1. Other devices and firmware are untested. The full game and sustained performance have not been certified by these checks.

## Development history

Early native GLES tests showed a promising performance foundation. Rather than replace that renderer, we built on GASQBDUV's dual-screen adaptation and worked through platform, menu, resource and ROM-independent preparation problems. See the [development retrospective](docs/development/history/architecture.md) and [historical hardware measurements](docs/development/history/legacy-experiments.md) for why this route was selected.

## Installation

The current package is available for private device testing only. See [Releases](https://github.com/Luiz-Wendland/sm64-rgds/releases). See the [changelog](CHANGELOG.md) for this build's details.

Requires your own Super Mario 64 USA 1.0 N64 ROM. Game assets are prepared locally. The package is intended to exclude ROMs, generated caches and saves.

See the [installation guide](docs/installation.md) for instructions. See [release review](docs/release-review.md) for outstanding checks and [development documentation](docs/development/README.md) for source provenance.

## Credits

- [GASQBDUV/sm64ex-bananaos](https://github.com/GASQBDUV/sm64ex-bananaos) — original Banana OS dual-screen port, lower-screen rendering and integration. Special thanks for making this project possible.
- [Epic0522/Super Mario 64 3DS Port Ultimate](https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate) — minimap and HUD design, illustrated maps and music banners. Full artwork attribution: [MINIMAP-ARTWORK.md](docs/MINIMAP-ARTWORK.md).
- [AloUltraExt/sm64ex-alo](https://github.com/AloUltraExt/sm64ex-alo), [sm64pc/sm64ex](https://github.com/sm64pc/sm64ex) and [n64decomp/sm64](https://github.com/n64decomp/sm64) — native port and decompilation lineage.
- [cacuracaptors/oot-miyoomini](https://github.com/cacuracaptors/oot-miyoomini) — options menu design; see [menu notices](docs/MENU-NOTICES.md).
- [JorreFog/BananaLinux](https://github.com/JorreFog/BananaLinux) — Banana OS and the handheld platform.

Super Mario 64 belongs to Nintendo. This is an unofficial fan project. The GPL notice for port code does not license third-party artwork or Nintendo content. Public redistribution clearance remains under review.
