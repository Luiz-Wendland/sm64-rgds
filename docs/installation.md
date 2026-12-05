# Installation

Requires your own USA 1.0 N64 ROM of *Super Mario 64*. Game assets are prepared locally on first launch.

## Device-test package (Anbernic RG DS Plus / Banana OS)

1. Download `sm64-rgds-release-1.0.zip` from [Releases](https://github.com/Luiz-Wendland/sm64-rgds/releases/tag/v1.0.0). This is a private test build.
2. Extract the installation ZIP.
3. Copy the launcher and game folder together into `/data/roms/ports/`, preserving their names.
4. Place your ROM at `/data/roms/ports/sm64ex-alo-exp/baserom.us.z64`.
5. Launch **Super Mario 64 Two Screens** from the Ports menu.

Expected layout (selected files):

```text
/data/roms/ports/
  Super Mario 64 Two Screens.sh
  sm64ex-alo-exp/
    game.elf
    baserom.us.z64 (your own ROM)
    minimap.pack
    prepare-loading
    tools/
```

Keep the device powered on during asset preparation. A valid cache can be reused; an updated runtime may require verification or reconstruction.

## Updating

Close the game and back up the game folder. Replace only packaged files. Keep your ROM and `conf/`, `res/`, generated cache and `rom-offsets-us.json` if present. Do not mix executables with recipes or manifests from different builds. Do not rename the launcher or game directory manually.

## Troubleshooting

Check `sm64ex-alo-exp/launch.log` inside Ports for launch errors. Report the firmware, build identity, settings and relevant logs; do not share ROMs, game data, caches or saves. See [Controls](controls.md) and [Release review](release-review.md).
