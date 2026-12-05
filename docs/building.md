# Building

On AArch64 Linux, start with a clean checkout and the native compiler, SDL2, libdrm and GLES development files. Run:

```sh
JOBS=4 bash tools/build_local_candidate.sh "$HOME/sm64-device-test"
```

Use a new output directory. The build does not need a ROM; the device does at first launch. See the [local build guide](ROMFREE-DEVICE-TEST.md) for dependencies and archive verification.

The distributed test ZIP records [source `78623d3`](https://github.com/Luiz-Wendland/sm64ex-bananaos/commit/78623d3d69428459c90f3bbfa4e6138102b8c320) and donor `7ac5fa9c0e4b8dd4c42b06a08d32549da887e722` in its build manifest.
