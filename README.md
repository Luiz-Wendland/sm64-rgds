<p align="center">
  <img src="branding/icon.png" alt="SM64 RGDS" width="128" />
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

## Features

- Upper-screen gameplay with a lower-screen minimap and HUD.
- Illustrated maps and music banners, with a terrain-map fallback.
- Original 30 Hz game logic and 30 or 60 FPS presentation targets.
- Red settings menu with image presets, a remembered Custom setup and button remapping.
- English first-launch progress with game assets prepared from your own ROM.

| Gameplay (top screen) | Minimap (bottom screen) |
| :---: | :---: |
| ![Mario outside Peach's Castle](docs/screenshots/gameplay.png) | ![Castle grounds minimap](docs/screenshots/map.png) |

Both screens were captured together on an RG DS Plus running Banana OS 0.6.0.1.

## Screenshots

| Presets | Audio |
| :---: | :---: |
| ![Presets on the lower screen during gameplay](docs/screenshots/presets.png) | ![Audio settings on the lower screen during gameplay](docs/screenshots/audio.png) |

## Compatibility

First launch, gameplay and the settings screen were observed on **RG DS Plus / Banana OS 0.6.0.1**. Other hardware and firmware are untested here.

## Installation

Download the private test package from [Releases](https://github.com/Luiz-Wendland/sm64-rgds/releases). See the [changelog](CHANGELOG.md) for this build's details.

Requires your own Super Mario 64 USA 1.0 N64 ROM. The ZIP does not include a ROM, generated cache or saves.

See the [installation guide](docs/installation.md) for instructions.

## Credits

- [AloUltraExt/sm64ex-alo](https://github.com/AloUltraExt/sm64ex-alo) — donor port and interpolation.
- [Epic0522 and the SM64 3DS Ultimate contributors](docs/MINIMAP-ARTWORK.md) — illustrated maps, music banners and artwork credits.
- [Luiz-Wendland](https://github.com/Luiz-Wendland/sm64ex-bananaos) — Banana OS and RG DS integration.
