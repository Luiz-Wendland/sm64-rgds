# Building from Source

This repository contains the source snapshot of [`78623d3`](https://github.com/Luiz-Wendland/sm64ex-bananaos/commit/78623d3d69428459c90f3bbfa4e6138102b8c320) plus release documentation and branding. The original development repository retains the build history. The [v1.0.0 tag](https://github.com/Luiz-Wendland/sm64-rgds/tree/v1.0.0) identifies the initial release snapshot, not the original build commit.

## Prerequisites and build

- AArch64 Linux host, native compiler, SDL2, libdrm and GLES development files.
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
python3 -B tools/package_candidate.py --verify /path/to/sm64-rgds-release-1.0.zip
```

Package verification does not establish physical compatibility or permission to distribute. See [Release review](release-review.md) and [Development](development/README.md).
