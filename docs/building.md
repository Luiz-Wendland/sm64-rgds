# Building from Source

This repository contains the source used for the device-test package. Original build revision: `78623d3d69428459c90f3bbfa4e6138102b8c320`; the [v1.0.0 tag](https://github.com/Luiz-Wendland/sm64-rgds/tree/v1.0.0) identifies the local source snapshot. No other maintainer repository is required for the current source build. See [development history](development/README.md).

## Repository layout

The root files are part of the build, not leftovers: `alo-hook.patch` is applied to the pinned donor tree, `minimap.pack` is the versioned complementary artwork included in the package (see [minimap artwork](MINIMAP-ARTWORK.md)), and `Super Mario 64 Two Screens.sh` is the device launcher shipped in the prebuilt ZIP. The port sources live in `src/banana_*.c`, package/test tooling in `tools/` and `tests/`, and historical audit notes in `docs/` (`FINAL-*`, `development/history/`).

## Prerequisites and build

- AArch64 Linux host with a native compiler, or an x86_64 host with a public AArch64 cross compiler (`CROSS_CC`, see the [local build guide](ROMFREE-DEVICE-TEST.md)).
- SDL2, libdrm and GLES development files for the target.
- Pinned donor revision `7ac5fa9c0e4b8dd4c42b06a08d32549da887e722`.
- Python 3 and dependencies in the [local build guide](ROMFREE-DEVICE-TEST.md).

From a clean checkout, choose a new output directory:

```sh
JOBS=4 bash tools/build_local_candidate.sh "$HOME/sm64-device-test"
```

This builds a private candidate without a ROM. It does not certify the target rootfs or authorize redistribution.

## Verify a package

Run from the matching source checkout, using the actual installation archive:

```sh
cp /path/to/sm64-rgds-prebuilt.zip ./sm64-private-review.zip
python3 -B tools/package_candidate.py --verify ./sm64-private-review.zip
```

Package verification does not establish physical compatibility or permission to distribute. See [Release review](release-review.md) and [Development](development/README.md).
