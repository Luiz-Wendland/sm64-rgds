#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Local developer build only; never uploads an executable or reads a ROM.
set -euo pipefail
usage() {
    printf '%s\n' 'Usage: bash tools/build_local_candidate.sh NEW_OUTPUT_DIRECTORY' \
        'Native AArch64 Linux toolchain (or an AArch64 Linux container), or a cross build:' \
        '  CROSS_CC=/path/aarch64-linux-gcc CROSS_SDLCONFIG=/path/sdl2-config-cross.sh \\' \
        '  SDL2_CFLAGS=-I.../include SDL2_LIBS="-L.../lib -l:libSDL2-2.0.so.0" \\' \
        '  CROSS_DRM_CFLAGS=-I.../libdrm -I.../libdrm/include/drm \\' \
        '  bash tools/build_local_candidate.sh NEW_OUTPUT_DIRECTORY' \
        'JOBS=2 by default; the native run also writes a private device-test ZIP.' \
        'A cross build produces the AArch64 ELF and its ABI audit only.' \
        'No ROM, extracted data, private GitHub Actions or release upload.'
}
if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
if [[ $# != 1 ]]; then usage >&2; exit 2; fi
cross_cc=${CROSS_CC:-}
if [[ -z "$cross_cc" ]]; then
    if [[ $(uname -m) != aarch64 || $(gcc -dumpmachine) != aarch64* ]]; then
        printf '%s\n' 'Use an AArch64 Linux environment with native GCC, or set CROSS_CC (see docs/ROMFREE-DEVICE-TEST.md).' >&2
        exit 2
    fi
    native=1
    cc_cmd=gcc; cxx_cmd=g++; cross=
    sdl_config=sdl2-config
    drm_cflags=$(pkg-config --cflags libdrm)
else
    native=0
    [[ -x "$cross_cc" && "$($cross_cc -dumpmachine)" == aarch64* ]] || { echo 'CROSS_CC must be an executable AArch64 compiler' >&2; exit 2; }
    : "${CROSS_SDLCONFIG:?set CROSS_SDLCONFIG to a sdl2-config-compatible script}'}"
    : "${SDL2_CFLAGS:?set SDL2_CFLAGS for the target SDL2 headers}"
    : "${SDL2_LIBS:?set SDL2_LIBS for the target SDL2 library}"
    : "${CROSS_DRM_CFLAGS:?set CROSS_DRM_CFLAGS for the target libdrm headers}"
    [[ -x "$CROSS_SDLCONFIG" ]] || { echo 'CROSS_SDLCONFIG must be executable' >&2; exit 2; }
    cc_cmd=$cross_cc
    if [[ -n ${CROSS_CXX:-} ]]; then cxx_cmd=$CROSS_CXX
    elif [[ "$cross_cc" == *gcc && -x "${cross_cc%gcc}g++" ]]; then cxx_cmd=${cross_cc%gcc}g++
    else echo 'set CROSS_CXX to a matching C++ compiler' >&2; exit 2; fi
    # The donor Makefile builds OBJCOPY/CPP from CROSS; keep it a full path prefix.
    [[ "$cross_cc" == *gcc ]] && cross=${cross_cc%gcc} || { echo 'CROSS_CC must end in gcc' >&2; exit 2; }
    [[ -x "${cross}objcopy" && -x "${cross}cpp" ]] || { echo 'CROSS_CC needs sibling objcopy and cpp' >&2; exit 2; }
    sdl_config=$CROSS_SDLCONFIG
    drm_cflags=$CROSS_DRM_CFLAGS
fi
jobs=${JOBS:-2}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]] && (( jobs <= 64 )) || { echo 'Invalid JOBS (1..64)' >&2; exit 2; }
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
out=$(realpath -m -- "$1")
[[ "$out" != / && ! -e "$out" && ! -L "$out" ]] || { echo 'Output must be a new directory' >&2; exit 2; }
[[ -z $(git -C "$root" status --porcelain --untracked-files=all) ]] || { echo 'Use a clean committed source checkout (including untracked files)' >&2; exit 2; }
for cmd in git make readelf python3 sha256sum; do command -v "$cmd" >/dev/null; done
if [[ $native == 1 ]]; then
    for cmd in gcc g++ sdl2-config pkg-config; do command -v "$cmd" >/dev/null; done
    pkg-config --exists libdrm
fi
unset PYTHONOPTIMIZE
mkdir -p -- "$(dirname -- "$out")"
work=$(mktemp -d)
result=''
cleanup() {
    rm -rf -- "$work"
    if [[ -n "$result" ]]; then rm -rf -- "$result"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
result=$(mktemp -d -- "$(dirname -- "$out")/.sm64-local-build.XXXXXXXX")
donor="$work/donor"
contracts="$work/contracts"
pin=7ac5fa9c0e4b8dd4c42b06a08d32549da887e722
cd "$root"
git clone --no-checkout https://github.com/AloUltraExt/sm64ex-alo.git "$donor"
git -C "$donor" checkout --detach "$pin"
stage_sources() {
    git -C "$donor" apply "$root/alo-hook.patch"
    # Only committed source paths may enter the donor, even with ignored local files.
    local sources=()
    mapfile -d '' -t sources < <(git -C "$root" ls-files -z -- 'src/banana_*.c' 'src/banana_*.h')
    (cd "$root" && cp -- "${sources[@]}" "$donor/src/extras/")
    cp "$root"/tools/{collision-us.inc,collision.ld,collision_recipe.py,link_collision.py} "$donor/src/extras/"
}
flags=(NOEXTRACT=1 VERSION=us EXTERNAL_DATA=1 CROSS="$cross" CC="$cc_cmd" CXX="$cxx_cmd" TARGET_ARCH=armv8-a
    SDLCONFIG="$sdl_config" "BANANA_DRM_CFLAGS=$drm_cflags"
    USE_GLES=1 HIGH_FPS_PC=1 BANANA_SECOND=1 BANANA_ROM_TABLES=1 BANANA_ROM_COLLISION=1)

stage_sources
python3 -B tools/stage_source_only.py --reference --donor "$donor" --contracts "$contracts"
make -C "$donor" -j"$jobs" banana-romfree-reference EXE=build/us_pc/reference.elf "${flags[@]}"
ref="$donor/build/us_pc/reference.elf"
python3 -B tools/vertex_rom.py export-deferred --donor "$donor" --elf "$ref" --out "$contracts/vertices-us.json"
python3 -B tools/array_rom.py export-deferred --donor "$donor" --elf "$ref" --out "$contracts/arrays-us.json"
python3 -B tools/gfx_rom.py export-deferred --donor "$donor" --elf "$ref" --out "$contracts/gfx-us.json"
python3 -B tools/script_rom.py export-deferred --donor "$donor" --elf "$ref" --arrays "$contracts/arrays-us.json" --out "$contracts/scripts-us.json"
python3 -B tools/source_png_rom.py --deferred --generated-port-art --donor "$donor" --elf "$ref" --out "$contracts/source-png-us.json"
python3 -B tools/direct_rom.py export-deferred --donor "$donor" --elf "$ref" --out "$contracts/direct-us.json"
# Only this fresh temporary donor is reset. Never touch the user's checkout.
git -C "$donor" reset --hard HEAD
git -C "$donor" clean -fdx
stage_sources
python3 -B tools/stage_source_only.py --donor "$donor" --contracts "$contracts"
make -C "$donor" -j"$jobs" banana-romfree-elf EXE=build/us_pc/game.elf "${flags[@]}" \
    BANANA_ROM_VERTICES=1 BANANA_ROM_ARRAYS=1 BANANA_ROM_GFX=1 BANANA_ROM_SCRIPTS=1
elf="$donor/build/us_pc/game.elf"
if [[ $native == 1 ]]; then
    # Host-side helpers for the device-test ZIP; a cross build stops at the ELF.
    gcc -std=c11 -O2 -Wall -Wextra -Werror tools/firstboot_loading.c \
        -o "$work/prepare-loading" $(sdl2-config --cflags --libs)
    gcc -std=c11 -O3 -Wall -Wextra -Werror -fPIC -shared tools/anchor_scan.c -o "$work/anchor-scan.so"
    python3 -B tests/romfree-anchor-scan.py --library "$work/anchor-scan.so"
fi

# The same strict reservation and source-resource gates as public CI.
python3 -B - "$contracts" "$elf" "$result" <<'PY'
import json, sys, shutil
from pathlib import Path
sys.path.insert(0, "tools")
import audit_remaining as audit
import stage_geometry as geo
import source_png_rom as extra
import basepack_rom as base
import direct_rom
import prepare_install as install
root, elf, out = map(Path, sys.argv[1:])
rows=base.read_sources()
recipe=extra.load(root/extra.NAME,rows)
assert recipe is not None and recipe["format"]==5
assert not extra.local_rows(rows,recipe)
images,missing=extra.resolve_images(recipe,rows,b"synthetic-no-custom-assets")
assert not missing and len(images)==len(extra.active_rows(rows,recipe))
extra.verify_linked_exclusions(recipe,rows,elf)
contracts=geo.load_contracts(root)
assert set(contracts)=={"vertices","arrays","gfx","scripts"}
for name,mod,_ in geo.groups(contracts):
    mod.verify(elf,contracts[name])
contracts["direct"]=direct_rom.load(root/"direct-us.json")
direct_rom.verify(elf,contracts["direct"])
assert not any(d["unresolved"] for d in contracts.values())
assert len({d["reference_sha256"] for d in contracts.values()})==1
native=audit.Elf(elf)
report=audit.inventory(native,contracts,None)
review=report["public_metadata_review"]
assert not report["reserved_names_in_file"]
assert not report["unresolved_linked_objects"]
assert not review["missing_fixup_shapes"] and not review["missing_span_shapes"]
assert not any(row["name"].startswith("dAmpUnused3D") for row in report["objects"])
(root/"public-residual-signatures.json").write_text(json.dumps(audit.residual_signatures(native,contracts),sort_keys=True,separators=(",",":"))+"\n")
(out/"linked-census.json").write_text(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n")
kit=out/"audit-kit"
kit.mkdir()
source=set(install.REQUIRED)|{"direct_rom.py","goddard_rom.py","audit_firstboot.py","anchor_scan.c"}
metadata={g+"-us.json" for g in contracts}|{"special-us.json","source-png-us.json","public-residual-signatures.json"}
for directory,names in ((Path("tools"),source),(root,metadata)):
    for name in sorted(names):
        p=directory/name
        assert p.is_file() and not p.is_symlink()
        assert p.suffix in (".py",".json",".inc") or name=="anchor_scan.c"
        shutil.copyfile(p,kit/name)
PY
# Optional location-only hints produced offline; never required for linking.
if [[ -n ${SM64_OFFSET_INDEX:-} ]]; then
    [[ -f "$SM64_OFFSET_INDEX" && ! -L "$SM64_OFFSET_INDEX" ]] || { echo "Invalid offset index path" >&2; exit 2; }
    cp -- "$SM64_OFFSET_INDEX" "$contracts/rom-offsets-us.json"
fi
# Inspect all three packaged binaries. A locally available firmware root
# can make static dependency/version compatibility a hard build gate.
abi_args=()
if [[ -n ${SM64_TARGET_ROOTFS:-} ]]; then
    abi_args+=(--rootfs "$SM64_TARGET_ROOTFS")
fi
if [[ $native == 1 ]]; then
    python3 -B tools/audit_target_abi.py "$elf" "$work/prepare-loading" "$work/anchor-scan.so" \
        --out "$result/target-abi.json" "${abi_args[@]}"
else
    python3 -B tools/audit_target_abi.py "$elf" --out "$result/target-abi.json" "${abi_args[@]}"
    cp -- "$elf" "$result/game.elf"
    {
        printf 'source_commit='; git rev-parse HEAD
        printf 'donor_commit=%s\n' "$pin"
        printf 'candidate_elf_sha256='; sha256sum "$elf" | cut -d' ' -f1
        printf 'build_mode=cross\n'
        readelf -h "$elf"
        readelf -d "$elf"
        readelf --version-info "$elf"
    } > "$result/build-info.txt"
    [[ ! -e "$out" && ! -L "$out" ]]
    mv -T --no-clobber -- "$result" "$out"
    result=''
    printf 'Cross-built AArch64 ELF: %s/game.elf\n' "$out"
    printf '%s\n' 'ELF and ABI audit only; the device-test ZIP needs AArch64 host helpers.'
    exit 0
fi
archive=sm64-private-device-test-not-release.zip
python3 -B tools/package_candidate.py --elf "$elf" --contracts "$contracts" \
    --loading "$work/prepare-loading" --scanner "$work/anchor-scan.so" --out "$result/$archive"
python3 -B tools/package_candidate.py --verify "$result/$archive" > "$result/package-verification.log"
{
    printf 'source_commit='; git rev-parse HEAD
    printf 'donor_commit=%s\n' "$pin"
    printf 'candidate_elf_sha256='; sha256sum "$elf" | cut -d' ' -f1
    printf 'loading_helper_sha256='; sha256sum "$work/prepare-loading" | cut -d' ' -f1
    printf 'archive_sha256='; sha256sum "$result/$archive" | cut -d' ' -f1
    gcc --version
    readelf -d "$elf"
    readelf --version-info "$elf"
    readelf -d "$work/prepare-loading"
    readelf --version-info "$work/prepare-loading"
    readelf -d "$work/anchor-scan.so"
    readelf --version-info "$work/anchor-scan.so"
} > "$result/build-info.txt"
# Publish only into the requested local directory. Refuse an unexpected race.
[[ ! -e "$out" && ! -L "$out" ]]
mv -T --no-clobber -- "$result" "$out"
[[ ! -d "$result" ]] || { echo 'Output directory appeared during build' >&2; exit 1; }
result=''
printf 'Local private candidate: %s/%s\n' "$out" "$archive"
printf '%s\n' 'Audit kit and ABI evidence included separately. Not public release clearance.'
