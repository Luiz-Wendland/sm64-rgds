<p align="center">
  <img src="branding/icon.webp" alt="Power Star" width="112" />
</p>

<h1 align="center">SM64 RGDS</h1>

<p align="center">A native dual-screen port of Super Mario 64 for the Anbernic RG DS Plus and original RG DS (experimental) running Banana OS.</p>
<p align="center"><em>Explore Peach's Castle on the top screen, with live level maps, HUD and music information below.</em></p>

<p align="center">
  <a href="#compatibility-and-performance"><img src="branding/readme/device.svg" alt="RG DS Plus" /></a>
  <img src="branding/readme/platform.svg" alt="Banana OS · ARM64" />
  <img src="branding/readme/screens.svg" alt="Dual-screen" />
  <a href="#license"><img src="branding/readme/license.svg" alt="GPL-3.0+ code" /></a>
</p>

<p align="center">
  <a href="https://github.com/Luiz-Wendland/sm64-rgds/releases/latest/download/sm64-rgds-prebuilt.zip"><img src="branding/readme/download.svg" alt="Download the latest prebuilt ZIP" width="218" /></a>
  <a href="docs/installation.md"><img src="branding/readme/install.svg" alt="Installation guide" width="218" /></a>
  <a href="docs/controls.md"><img src="branding/readme/controls.svg" alt="Controls guide" width="218" /></a>
</p>

<p align="center">
  <a href="https://github.com/Luiz-Wendland/sm64-rgds/releases">Releases</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="docs/building.md">Building</a> ·
  <a href="https://github.com/Luiz-Wendland/sm64-rgds/issues">Report an issue</a>
</p>

| Upper screen — Gameplay | Lower screen — Live minimap and HUD |
| :---: | :---: |
| ![Mario outside Peach's Castle on the upper display](docs/screenshots/gameplay.png) | ![Castle grounds minimap on the lower display](docs/screenshots/map.png) |

<p align="center"><sub>Both displays were captured together on an RG DS Plus running Banana OS 0.6.0.1.</sub></p>

Built on [GASQBDUV's original Super Mario 64 port for Banana OS](https://github.com/GASQBDUV/sm64ex-bananaos). The original dual-screen adaptation is the foundation of SM64 RGDS.

## Features

| **A dedicated second screen** | **Native GPU rendering** |
| --- | --- |
| Illustrated live level maps, player marker, HUD and music information, with a terrain-map fallback. | Fast3D / OpenGL ES on ARM64; internal resolution selectable from 320×240 to 1024×768. |

| **Smooth presentation** | **Local asset preparation** |
| --- | --- |
| Optional 60 FPS interpolation with original 30 Hz game logic, image presets, button remapping and audio settings. | First-launch preparation from your own USA 1.0 ROM, with a persistent cache and the original save system. |

## Download and installation

> **Note (2026-12-29):** the v1.0.1 release ships only `game.elf`, with no
> installable ZIP yet. The latest installable release is
> [v1.0.0](https://github.com/Luiz-Wendland/sm64-rgds/releases/tag/v1.0.0);
> download `sm64-rgds-prebuilt.zip` from there until a v1.0.1 package is
> published.

| Banana OS · RG DS Plus | |
| --- | --- |
| **[Download sm64-rgds-prebuilt.zip](https://github.com/Luiz-Wendland/sm64-rgds/releases/latest/download/sm64-rgds-prebuilt.zip)** | Prebuilt ARM64 package |
| [SHA256SUMS](https://github.com/Luiz-Wendland/sm64-rgds/releases/latest/download/SHA256SUMS) | Verify the ZIP checksum |
| [Release notes and older versions](https://github.com/Luiz-Wendland/sm64-rgds/releases) | Changes and previous builds |

**Required:** your own legally obtained USA 1.0 N64 ROM of Super Mario 64.

1. Download and extract the prebuilt ZIP.
2. Copy the launcher and included game directory together into `/data/roms/ports/`, preserving their names.
3. Place the ROM at `/data/roms/ports/sm64ex-alo-exp/baserom.us.z64`.
4. Launch **Super Mario 64 Two Screens** from the Ports menu.

The first launch prepares game assets locally and reuses the generated cache on later launches. No compilation is required for the prebuilt package. No ROM download is provided.

For exact file paths and update instructions, see the [installation guide](docs/installation.md). Keep your existing ROM, settings and saves when updating.

## Compatibility and performance

First launch, gameplay and settings were tested on the **RG DS Plus** (Banana OS 0.6.0.1 originally; retested on the Plus on 2026-12-29 after the independence cleanup). Original **RG DS (640×480 per panel)** support is experimental and unverified on hardware. Use the same Banana OS ZIP. The open release and provenance checks are tracked in the [release review](docs/release-review.md).

Performance has been very good in the maintainer's gameplay sessions, with no noticeable performance problems reported. Given the observed headroom, 1024×768 at a 60 FPS presentation target appears achievable and is worth trying. This is a qualitative expectation, not a measured sustained-60-FPS result at that resolution. Earlier title-screen tests at 320×240 recorded 59.48–60.00 host swaps/s with both screens active.

[Performance notes and historical measurements](docs/performance.md).

## Screenshots

| Image presets | Audio settings |
| :---: | :---: |
| ![Presets on the lower screen during gameplay](docs/screenshots/presets.png) | ![Audio settings on the lower screen during gameplay](docs/screenshots/audio.png) |

[View all device captures](docs/screenshots/).

## Development

Early GLES tests demonstrated a promising foundation. This port preserves the existing native renderer rather than replacing it, focusing on dual-screen integration, resource management, menu consistency and ROM-independent preparation.

### Build inputs and independence

This repository is self-contained for maintenance. A build uses only the files here plus one pinned public donor revision, `AloUltraExt/sm64ex-alo` at `7ac5fa9c0e4b8dd4c42b06a08d32549da887e722`. No private repository, submodule, sibling checkout or pre-generated file is required, and no ROM is read at build time. The private `rgds64` and `dobra-rgds` projects are not used, so ownership can be transferred without them. See the [build guide](docs/building.md).

[Development retrospective](docs/development/history/architecture.md) · [Historical evidence](docs/development/history/README.md) · [Build guide](docs/building.md) · [Release review](docs/release-review.md) · [Contributing](CONTRIBUTING.md)

## Credits

- [GASQBDUV/sm64ex-bananaos](https://github.com/GASQBDUV/sm64ex-bananaos) — original Banana OS dual-screen port, lower-screen rendering and integration. Special thanks for making this project possible.
- [Epic0522/Super Mario 64 3DS Port Ultimate](https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate) — minimap and HUD design, illustrated maps and music banners. Full artwork attribution: [MINIMAP-ARTWORK.md](docs/MINIMAP-ARTWORK.md).
- [AloUltraExt/sm64ex-alo](https://github.com/AloUltraExt/sm64ex-alo), [sm64pc/sm64ex](https://github.com/sm64pc/sm64ex) and [n64decomp/sm64](https://github.com/n64decomp/sm64) — native port and decompilation lineage.
- [cacuracaptors/oot-miyoomini](https://github.com/cacuracaptors/oot-miyoomini) — options menu design; see [menu notices](docs/MENU-NOTICES.md).
- [JorreFog/BananaLinux](https://github.com/JorreFog/BananaLinux) — Banana OS and the handheld platform.

Individual map authors and font contributors are listed in the [third-party notices](THIRD_PARTY_NOTICES.md).

## License

The original Banana OS port code and RG DS-specific integration use [GPL-3.0-or-later](LICENSE). Other upstream components, fonts and artwork retain their own terms. See [third-party notices](THIRD_PARTY_NOTICES.md), [minimap artwork](docs/MINIMAP-ARTWORK.md) and [menu notices](docs/MENU-NOTICES.md).

Super Mario 64 belongs to Nintendo. This is an unofficial fan project, not affiliated with Nintendo or Anbernic. Game content, artwork and trademarks are not licensed by the port's code license. See the [release review](docs/release-review.md) for outstanding provenance and redistribution checks.
