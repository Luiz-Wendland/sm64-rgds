#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# sdl2-config replacement for cross builds (see docs/ROMFREE-DEVICE-TEST.md).
# It prints the target flags from the environment; the caller owns the paths:
#   SDL2_CFLAGS="-I/path/to/SDL2/include"
#   SDL2_LIBS="-L/path/to/usr/lib -l:libSDL2-2.0.so.0"
set -euo pipefail
case "${1:-}" in
    --cflags) printf '%s\n' "${SDL2_CFLAGS:?set SDL2_CFLAGS to the target SDL2 include flags}" ;;
    --libs) printf '%s\n' "${SDL2_LIBS:?set SDL2_LIBS to the target SDL2 link flags}" ;;
    --prefix) printf '%s\n' "${SDL2_PREFIX:-/usr}" ;;
    --version) printf '%s\n' "${SDL2_VERSION:-2.32.10}" ;;
    *) echo "usage: $0 --cflags|--libs|--prefix|--version" >&2; exit 2 ;;
esac
