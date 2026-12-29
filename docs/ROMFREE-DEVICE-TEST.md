# Local ROM-free SM64 device-test candidate

The public build at `462c26e` passed link/package smoke and produced an
offline audit kit. A real US ROM audit reported 15,446 reconstructed
structures, 2,015 resource archive members, 106 complementary images
and zero exact residual signature hits within the existing scope.
Regression-only `0665547` passed too. These are reconstruction gates,
not release permission or proof of gameplay on the RG DS Plus.

The candidate can now be built locally from a clean public checkout,
without a ROM, private CI, cached private assets or changes to the donor
checkout. The same pinned donor, GLES, dual screen, interpolation and
deferred recipes as public CI are used. The script does not upload files.

## AArch64 Linux build

Use an ARM64 Ubuntu 24.04 environment like the existing public CI, with
an adequate writable temporary directory. Install build-essential, git,
pkg-config, python3, python3-pil, libsdl2-dev, libdrm-dev,
libgles2-mesa-dev, libpng-dev and zlib1g-dev. Then from the committed
repository checkout:

```sh
JOBS=4 bash tools/build_local_candidate.sh "$HOME/sm64-device-test"
```

The output directory must not already exist. On an x86_64 Linux PC
with Docker and working ARM64 binfmt/QEMU emulation, the same native
ARM64 commands can be run in an ARM64 container:

```sh
mkdir -p "$HOME/sm64-output"
docker run --rm --platform linux/arm64 \
  -v "$PWD:/src:ro" -v "$HOME/sm64-output:/out" \
  -w /src ubuntu:24.04 bash -ec '
    apt-get update
    apt-get install -y build-essential git pkg-config python3 python3-pil libsdl2-dev libdrm-dev libgles2-mesa-dev libpng-dev zlib1g-dev ca-certificates
    git config --global --add safe.directory /src
    JOBS=4 bash tools/build_local_candidate.sh /out/candidate
  '
```

Do not mount the ROM into that container. The ARM64 Ubuntu build is a
test candidate, not a verified BananaOS SDK/sysroot build; compare
the GLIBC/GLIBCXX and shared library requirements in `build-info.txt`
against the device if launch fails. Docker emulation can be slow.

## Cross build from an x86_64 Linux host

The helper also accepts a cross compiler, so an x86_64 machine can build
the AArch64 ELF without a container. It needs any public AArch64
cross-compiler (for example the Bootlin
`aarch64--glibc--stable-2025.08-1` release from
<https://toolchains.bootlin.com/>), target SDL2 headers and
`libSDL2-2.0.so.0`, and the libdrm headers. The cross path stops after
the ELF and its ABI audit; the device-test ZIP needs native host helpers,
so run the native or container path for a full package.

```sh
CROSS_CC=/path/to/aarch64-buildroot-linux-gnu-gcc \
CROSS_SDLCONFIG="$PWD/tools/sdl2-config-cross.sh" \
SDL2_CFLAGS="-I/path/to/SDL2/include" \
SDL2_LIBS="-L/path/to/usr/lib -l:libSDL2-2.0.so.0" \
CROSS_DRM_CFLAGS="-I/path/to/libdrm -I/path/to/libdrm/include/drm" \
JOBS=4 bash tools/build_local_candidate.sh "$HOME/sm64-cross"
```

`tools/sdl2-config-cross.sh` only prints what those variables hold, so the
same helper works with any SDK layout. `build-info.txt` records the ELF
digest, `readelf -h`, `readelf -d` and the version requirements.

## Exact local candidate audit and device test

The output contains a private installation ZIP, a linked data census,
ABI/build information and a matching source/metadata-only audit kit.
After building, use your own ROM locally, outside the build container:

```sh
cd "$HOME/sm64-device-test"
python3 audit-kit/audit_firstboot.py \
  --rom /path/to/baserom.us.z64 --report rom-audit.json
```

For the Docker example use `$HOME/sm64-output/candidate` instead.
Confirm reconstruction and residual checks both pass, and compare
the candidate ELF digest in `build-info.txt` with the audit kit's
`public-residual-signatures.json`. The report covers reconstruction,
not runtime behavior or the provenance of all remaining linked code/data.

Extract only `sm64-private-device-test-not-release.zip` to Ports.
Place the verified USA ROM beside game.elf, then launch. No donor
PNG import is required for the current format-5 candidate. The original 3DS-style minimap.pack is bundled by the installation packager with its attribution. Without it, the bottom panel generates a topographic map from the 45 authenticated static collision spans. Map generation occurs on area entry, not in the first-boot Python asset scan. Dynamic objects and original donor artwork are not reproduced by this fallback.
Test the loading screen and SDL/DRM handoff on cold boot; on second
boot verify the cache is reused and no loading screen opens. Test title,
file select, castle, Bob-omb Battlefield, both panels, controls, audio,
save/reload, and 320x240 frame pacing. Verify the generated diagnostic
font and eleven independent port-art images visually. Report launch.log,
firmware version, resolution and failure details if any.

## Release remains blocked pending review

The earlier public census identified 3,554 unclassified file-backed
objects (196,155 bytes including aliases), including 535 behavior-name
candidates, and remaining non-symbol data ranges. P3's later source-only
census identified 3,565 objects (269,884 bytes); 65,552 bytes were the
port's own initialized GL texture metadata, moved to BSS in P4. See the
current P4 census rather than treating these historical counts as clearance. No exact matches in
556 informative signatures does not establish absence of transformed,
short, pointer-bearing or unlabelled retail data. The source-only
reference ELF is never distributed. Do not publish the candidate ZIP or
claim complete redistribution clearance until the remaining provenance
review and physical validation are completed. The public workflow
continues publishing metadata only.

## Menu and controls (OoT P1.7 reference)

The 320x240 red menu follows the common handheld grammar described in [FINAL-SPECIAL-MENU.md](FINAL-SPECIAL-MENU.md). F2+Start opens, F1+Start exits, L/R changes tabs, D-pad moves or edits, A selects, B goes back/cancels, Start applies; touch commits on release. Presets, Display, Controls, Audio, Advanced; no All, X Defaults or Y Vanilla. Physical shortcuts and navigation are independent of gameplay mappings. Original/Recommended/Custom change only image preferences. Fresh configurations use 320x240/60 and zero additional deadzone; existing valid preferences are retained. No save states or autosave. Real device readability, touch, rumble and cadence remain physical acceptance gates.

## First-boot acceleration (verified location hints)

The source-only contracts still build without the ROM. A one-time offline audit on a PC can now produce an optional location-only table:

```sh
python3 audit-kit/audit_firstboot.py --rom /path/to/baserom.us.z64 \\
  --report rom-audit.json --offset-index rom-offsets-us.json
```

Copy only the offset JSON (not the ROM or generated files) into the candidate game directory beside game.elf, or place it in the local packaging contracts directory. The index is keyed by the exact ROM SHA-256 and complete recipe identity. The reader checks full original/native digests and the existing command guards. Stale/malformed/out-of-range entries fall back to the existing lookup; the index is never trusted as asset content. The install transaction now shares one ROM and one decoded MIO0 set across all stages, and writes each verified group to staging before the next. Local successful preparation can create an index for future installs. The loading process also emits throttled `BANANA-DETAIL: objects DONE TOTAL` and `BANANA-DETAIL: search DONE TOTAL` events for the UI; search counters are per pass, not an overall percentage. No UI layout change in this phase. Cold and warm boot times still require physical measurement.

The cold-install fallback now has an optional packaged native `tools/anchor-scan.so` with an exact bounded SHA-256 window scanner. It selects ARM SHA2 at runtime when supported, otherwise a portable C implementation, and falls back to Python if the library is unavailable. It retains full original/native validation and command guards. The audit kit includes source only: on a PC, optionally compile `cc -O3 -fPIC -shared anchor_scan.c -o anchor-scan.so` before running the audit. The public CI checks native and Python output parity, including both ARM implementations where available. No device compiler, extra crypto library, or retail payload is included. Timings from synthetic search fixtures are not full ROM/device boot timings.

The installer now decodes offset-index blocks lazily and only discovers the full ROM when fallback lookup is needed. It reuses the same special sky/cake conversion for topology and archive generation, verifies archive members with bounded reads, and reports real per-stage object counts, search windows, block discovery and final file verification. The offset index remains optional; set `SM64_OFFSET_INDEX=/absolute/path/rom-offsets-us.json` for the local builder to include the validated hint file. Historical offsets are only hints, even when the canonical recipe digest matches; every native row is still authenticated on-device.

## First-time setup view (OoT reference 6394bbf)

The current Mario setup uses the simplified two-panel hierarchy: game identity on top and the actual preparation task, real numerator/denominator, progress bar and separate ROM search indicator below. Unknown totals use an indeterminate segment. If the lower panel is dark or its state is unknown, progress is mirrored to the upper screen. Percentages are measured work items, not time estimates. Only a successful child exit marks the entire preparation ready. Existing verified caches open no video. On BananaOS the helper attempts the offscreen stacked SDL renderer, with the previously working single-panel KMSDRM path as fallback. It releases SDL before game.elf starts. Errors distinguish missing/wrong ROM, storage failure and other verification failures; A retries and B exits, including touch targets, with an input-less timeout. Synthetic previews and child-status fixtures do not prove the stacked renderer or input routing works on RG DS Plus; validate both on hardware. No asset or renderer changes were needed for the view.

## Unindexed and updated installations

For raw hashed anchors of at least four bytes, the fallback now checks
four-byte-aligned windows first and only searches the remaining three
residue classes if needed. This favors typical N64 structures without
assuming alignment: an exhaustive miss still checks each byte position
once and full raw/native digest checks remain mandatory. Synthetic
regressions cover all residues, the end boundary and exhaustive misses.

After a successful cache publication, the installer now atomically
refreshes stale or incomplete offset metadata using only authenticated
locations captured in that run. A malformed index is repaired and
a matching index is left untouched. This makes later recipe/cache
updates avoid repeating old scans. It does not remove the need for
a cold/warm boot comparison on the real device.

## Cache durability and area map reuse

Preparation now holds a non-blocking per-installation file lock, flushes
verified staged files before replacement and syncs destination directories
where supported before publishing the cache stamp. A mismatched identity
is rejected without reading generated assets; a matching identity still
requires full SHA-256 checks of every output.

The new asset identity is separate from the validated executable profile.
Identical asset contracts, tools and ROM can survive menu-only ELF
rebuilds; the reference ELF provenance hash alone is excluded from the
asset key, never from the package profile. Any actual row, fixup, recipe
or runtime tool change invalidates the cache. Existing installations using
the old executable-bound key may require one rebuild. Launch logs report
elapsed verification/preparation seconds for real cold/warm comparisons.

The second screen keeps a four-entry LRU terrain-map cache with matched
projection parameters (1 MiB maximum pixel storage, touched lazily).
Returning to a recently visited area reuses its map without rasterizing
terrain again. Physical frame pacing and loading-to-game handoff are
still separate checks.

## First-boot memory and scan refinements

The native anchor scanner ABI is now 2. It searches absolute positions
in the original immutable ROM/decompressed buffer for every alignment
residue, without copying an entire image for each nonzero residue.
Old native libraries are rejected and the exact Python fallback remains
available. Differential fixtures cover every residue, duplicate hits and
end boundaries. The MIO0 decoder copies whole literal runs and bounded
LZ backreferences instead of looping over individual copied bytes; tests
cover overlapping runs, every prefix and truncated input. Invalid block
locations are remembered within the session. Launch logs include
decoded bytes, decoded block count and invalid block count to support
device-side memory measurements.

## Interrupted first boot and local accelerated ZIP

Location-only metadata is checkpointed atomically at phase boundaries
and periodically during long lookups (at least 512 additional matches
and 15 seconds). A retry can reuse it even if the asset transaction
never completed. Previous hints for unreached stages are preserved but
remain untrusted; every accepted asset still requires its digest checks.
Only complete asset publication writes the cache-ready stamp.

An existing device-generated or offline-audited offset index can now be
added to an already-built **private** candidate without compiling again:

```sh
python3 tools/package_candidate.py \
  --candidate /path/to/sm64-private-device-test-not-release.zip \
  --offset-index /path/to/rom-offsets-us.json \
  --out /path/to/sm64-private-fastboot.zip
```

The command checks the candidate inventory, permissions and profile
digests, validates the ROM identity and retains only exact matching
recipe keys. It does not read a ROM or change the executable. The log
reports coverage, not verified device speed. To regenerate the index
offline from your own ROM while reusing previous locations, run
audit_firstboot.py with `--use-offset-index OLD --offset-index NEW`.
This path never publishes a ROM, generated assets, or candidate ZIP.

## Dual-panel handoff and firmware compatibility checks

The launcher preserves the explicitly selected top panel and defaults
the lower connector to its opposite. Optional one-panel firmware helpers
are isolated and no longer abort launch just because their interface is
missing or returns failure. Launch logs identify the panel selection and
the preparation-to-game boundary. The loading helper restores its video
environment between attempts, supports cancellation even after child
output closes and does not enable stacked loading when the second panel
was explicitly disabled. The game tries existing DRM card descriptors
without acquiring master, rejects an upper-panel target, frees failed
dumb buffers/framebuffers/mappings, and retries lower-panel initialization
at most three times at 500 ms intervals. No kernel changes or Vulkan.

These are software-side checks, not physical validation. Test both
BananaOS 0.5.3.6 and 0.6.0 (or the actual installed firmware), cold and
warm boots, F2+Start, exit/re-entry and sleep/resume separately. Compare
the build-info GLIBC/GLIBCXX requirements with the target; the Ubuntu
ARM64 candidate is not a verified BananaOS sysroot build.

## Zelda clean-install regression and recovery

Reviewed OoT `perf/p2-gpu` commit
`049977d075a0ed72884a2e36803d8d5e994749aa`: its preparation lock
previously opened before the fresh output directory existed. SM64 locks
the already-extracted game root instead and creates missing output
directories before any generated asset replacement. The new regression
exercises the actual preparation entry point from a fresh game directory
through warm cache reuse, a simulated interrupted stage, cache corruption
and successful reconstruction. The fixture substitutes synthetic game data,
not an actual retail ROM. No cache directory is assumed to exist.

Only exact marked temporary staging directories from this installer are
reclaimed under the preparation lock. Unmarked directories (including
older versions), symlinks, configuration, saves and ROM files are not
removed. Destination parents are validated before publication and
symlinks cannot redirect generated files outside the installation. The
ROM loader rejects wrong-size files before reading the full input and
still verifies the exact ROM digest. Storage permission errors are
reported as storage errors by the loading helper.

## Actual target ABI requirements

Public ARM64 CI exports only a JSON dependency/version requirement report
for the exact game ELF, loading helper and native scanner, bound by their
SHA-256 digests. Both development workflows now explicitly require the
maintainer's public repository. An Ubuntu ARM64 link is not by itself
BananaOS compatibility. The local builder also produces target-abi.json.
When an already extracted firmware root is available, use
`SM64_TARGET_ROOTFS=/path/to/rootfs` with build_local_candidate.sh; a
missing/ambiguous DSO, interpreter or required version node then rejects
the candidate before packaging. No new SDK or firmware download is
performed. The standalone read-only auditor accepts the same three
binaries and `--rootfs`; it does not use ldd or execute target code.

The synthetic fixture links actual AArch64 versioned DSOs and checks
missing dependencies, incompatible versions and root-contained symlinks.
The rootfs comparison is conservative (e.g. duplicate SONAME locations
or custom RUNPATH require review) and does not resolve unversioned
individual symbols or dynamic driver loads. SDL/DRM, touch, audio,
cold/warm boot and frame pacing remain physical acceptance gates.

## Original lower-panel art and issue #2 (BananaOS 0.6.0.1)

The installation packager copies the versioned root-level `minimap.pack`
unchanged next to `game.elf` with its attribution. For manual installs,
copy the identical file yourself (or set SM64_MINIMAP_PACK). It is not
part of ROM reconstruction or cache identity. The existing BMMP
loader uses the illustrated map first, terrain only when that area is
absent, and draws each music bitmap at its original size/alpha in the
lower-right corner. Missing music art is left blank. All HUD sprites
come from the ROM-local hud.pack; no original typography is recreated.
For a lost pack, the existing tools/get_minimap_pack.sh is the local
author-art acquisition route described in the main README. The maintainer
has requested versioning the original pack and bundling it in the intended
release ZIP; retain its [credits and provenance](MINIMAP-ARTWORK.md).
The personal test package now includes both. Public release authorization
remains an independent gate.

The v0.6.0.1 run-port explicitly invokes one_panel_dark top before
launching a port. Previously our one_panel_restore happened only after
preparation. The launcher now invokes the same firmware helper before
preparation and retains the post-preparation restore; logs record the
backlight power/brightness and firmware marker at the two boundaries.
The upper loading screen now also shows the phase, real count and bar,
plus an indication that more details are on the lower screen. No change
to the renderer, reconstruction or save paths.

Physical acceptance (not yet executed): keep ROM, cache, config and
saves. Relaunch with the original pack installed; capture an illustrated
area (e.g. Castle Grounds or Bob-omb Battlefield) with an active music
banner. Check launch.log for pack counts and the map/music source lines.
For a cold-boot check use a separate installation directory or a backed
up cache; compare lower backlight states before preparation, during
loading and after handoff, with lower panel initially on and off. Do not
delete a working cache just to test the artwork.

## Simplified first-boot UI (physical-test feedback)

The loading helper keeps the red palette and frame, but removes the
checklist, competing stage/task numbering, elapsed timer, offline label
and technical port subtitle. The main bar and count are scoped to the
current action (for example, 24 of 79 ROM blocks); an indeterminate bar
is used when there is no known total. A smaller, explicitly labelled ROM
search bar appears only while a nested search is reported by the extractor.
No phase percentage is presented as overall installation progress.
The cover retains the M badge and game title, with English First Launch text.
The upper panel mirrors progress when single-panel mode is used or the
lower backlight cannot be confirmed on. The read-only probe follows the
BananaOS DSI-1 device-tree phandle and observes actual_brightness, bl_power
and the firmware panel-off marker; it rechecks during loading, and an
unknown result is treated conservatively. No firmware writes were added.
The existing launcher still restores the second panel before preparation.
Portuguese accents are composed on the existing bitmap glyphs, not loaded
from an external font. Native previews cover actual count changes,
subsearches, indeterminate work, both lower-panel states and errors.

## Original upper power meter

The circular energy/power meter belongs exclusively to the upper gameplay
screen. The original donor `render_hud_power_meter` and
`render_dl_power_meter` are unchanged, including position, animation,
HIGH_FPS_PC interpolation, damage, swimming, emphasis, zero health, and
45-tick recovery delay before hiding. When the lower HUD is active,
`render_hud` renders only this meter through the original upper HUD
display-list path; when the lower panel is unavailable, the normal full
upper HUD remains the fallback. Both modes call the same state machine once
per logical HUD update. The lower panel keeps the Mario-face lives counter,
map, coins, stars, red coins and music. No health sprite is drawn below,
even if the existing local HUD pack contains the legacy images. ROM
recipes, cache identity, assets and configuration are unchanged.
Host and ARM64/QEMU tests exercise the actual donor state machine and
upper-only routing; lower framebuffer tests verify that health changes
do not alter any lower pixel. Physical display behavior remains to verify.

## RG DS Plus analog deadzone default

The port's additional SDL radial threshold now defaults to 0 (both the
global RG DS configuration and the startup defaults). The red menu
accepts 0 through 28 in the existing four-unit increments; Restore controls
stages 0 and standard button bindings. Presets do not touch deadzone. Saved stick_deadzone values are
still read after initialization and are not migrated: a saved 16 stays
16 until the player changes it. The existing original SM64
adjust_analog_stick function, raw axis scaling, camera and button
mappings are untouched. In particular, a zero port deadzone does not
remove the game's original per-axis neutral filter or its 64-unit
magnitude limit. A player with drift can raise the port slider.

The regression applies the actual hook to the pinned donor, compiles
its real configfile.c and the red menu, tests new/old profiles and
separate-process reloads, and exercises the unchanged SDL movement
gate and original game stick adjustment with synthetic inputs.
Physical acceptance: compare the same small stick deflection at 16 and
0 in a safe area, release the stick and check that Mario remains still,
then reopen the menu and restart the game to confirm the saved value.
If physical drift occurs, raise the deadzone in four-unit steps. Do not
erase a working configuration, ROM, cache or save to test this.

## P0 — Final portable review instrumentation

See [FINAL-P0-AUDIT.md](FINAL-P0-AUDIT.md) for the pinned baseline, exact log semantics, targeted device procedure, and scope of the remaining four rounds. The profile is optional and diagnostic; no renderer optimization, panel cache change, or gameplay tuning is included in P0.

## P1 — Retained lower-screen rendering

See [FINAL-P1-LOWER-SCREEN.md](FINAL-P1-LOWER-SCREEN.md). Verify the original illustrated map, Mario marker, rotating red coins, power visibility, music transitions, menu open/close and Settings touch hint. Compare `bottom_bytes`, `ui_dirty_pixels`, `ui_backgrounds` and `ui_map_reads` using the same P0 diagnostic session. No cache rebuild or ROM changes. Live scanout remains potentially tearable; no new DRM event ownership or blocking wait was added.

## P2 — Portable lifecycle and persistence

See [FINAL-P2-PORTABLE.md](FINAL-P2-PORTABLE.md). Test lid close/open and power sleep from normal gameplay and the open red menu; confirm both screens, input release, music, normal in-game saves and clean F1+Start exit. Use an existing valid cache and isolated copied configuration/saves for failure testing. Firmware v0.5.3.6, v0.6.0 and v0.6.0.1 use the same stop/continue protocol. This is source compatibility evidence, not a hardware certification of every firmware.

## P3 — Renderer and fidelity

See [FINAL-P3-RENDERER.md](FINAL-P3-RENDERER.md). Check castle grounds, Bob-omb Battlefield, water/transparency, shadows, fog/skybox, and an ordinary dialog/transition at the existing resolution. Compare nearest and three-point filtering with the existing menu; verify the upper profiler, second screen, power visibility, music and normal game speed. `BANANA_PROFILE=1` now includes startup preloading and renderer work counters. No change to the asset cache format or save path. Software Mesa test results are not measured Panfrost speed or hardware visual certification.

## P4 — Consolidated device-test candidate

See [FINAL-P4-CONSOLIDATION.md](FINAL-P4-CONSOLIDATION.md). The new archive manifest records every packaged member without changing the runtime asset identity. Use `tools/package_candidate.py --verify` on a matching development checkout to verify the complete current private ZIP, its actual ARM64 profile and dependency requirements without loading the ROM or executing the game. For updates, overwrite packaged files only; do not delete the game folder or its existing ROM, cache, offset index, settings and saves.

## Integrated special menu acceptance

Use a copied existing config. Verify Recommended -> 1024x768/60 -> Apply -> Original -> Apply -> Custom -> Apply, including restart, without changing audio, deadzone or remaps. Cancel a staged edit and confirm neither active nor remembered image changes. Remap one conflicting button, cancel and confirm the swap separately; F1/F2+Start and physical menu navigation must survive remapping. Check 30 Hz logic at both presentation targets. Select Simple and Detailed; rates count software presentations, GPU_ACTIVE remains N/A unless actual hardware data becomes available. Rumble appears only when the connected SDL device supports it; check actual in-game events on hardware. Verify First Launch English screens with a separate empty cache, then cache-hit direct launch. Existing cache format and reconstruction are not changed.

For a supplied, unpacked BananaOS firmware root, set `SM64_TARGET_ROOTFS=/path/to/rootfs` when building to make the existing static ABI comparison a hard gate. Without it, the result records requirements only. Build from a committed checkout without untracked files; put output outside the repository.
