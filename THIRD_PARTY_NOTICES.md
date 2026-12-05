# Third-party notices

SM64 RGDS builds on several native Super Mario 64 projects. The [GPL-3.0 license text](LICENSE) applies to the original GASQBDUV port code and RG DS-specific integration marked GPL-3.0-or-later. It does not create a license grant for unrelated source, Nintendo game content or third-party artwork.

| Component | Scope and terms |
| --- | --- |
| [GASQBDUV/sm64ex-bananaos](https://github.com/GASQBDUV/sm64ex-bananaos) | Original Banana OS dual-screen port; its README declares GPL-3.0-or-later for its own code, patch, tools and launcher. |
| [AloUltraExt/sm64ex-alo](https://github.com/AloUltraExt/sm64ex-alo) and [sm64pc/sm64ex](https://github.com/sm64pc/sm64ex) | Native port lineage; no separate root license file was identified in the reviewed default branches. Retain original notices and confirm component-specific terms rather than inferring a blanket grant. |
| [n64decomp/sm64](https://github.com/n64decomp/sm64) | Original decompilation lineage. Its [CC0 1.0 notice](docs/licenses/n64decomp-sm64-CC0.txt) is retained locally; that waiver extends only to rights that its contributors can waive. |
| [Epic0522's 3DS Ultimate port](https://github.com/Epic0522/Super-Mario-64-3ds-port---Ultimate) and individual map authors | Original illustrated map pack and HUD/music artwork. See [minimap artwork](docs/MINIMAP-ARTWORK.md) for original permission statement, credits, exact revision and hash. The GPL does not license this artwork. |
| [cacuracaptors/oot-miyoomini](https://github.com/cacuracaptors/oot-miyoomini), DejaVu and font contributors | Menu layout and glyph adaptation; [complete local notices](docs/MENU-NOTICES.md) preserve the MIT and font terms. |
| [SDL2](https://www.libsdl.org/) | Runtime library; upstream zlib license. |
| Repository icon and screenshots | [Branding attribution](branding/README.md); original Nintendo game imagery is not covered by the GPL grant. |

## Distribution scope

Game assets are prepared locally from the player's own USA 1.0 ROM. The release archive is intended to exclude the ROM, generated retail game cache and player saves. The [release review](docs/release-review.md) and [consolidation audit](docs/FINAL-P4-CONSOLIDATION.md) record the unresolved file-backed data and artwork/provenance checks. Publication of source or a verified archive is not a determination of redistribution rights for every component.
