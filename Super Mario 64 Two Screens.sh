#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Experimental build. Keep its config and saves in a separate folder.
set -eu

ports=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
game="$ports/sm64ex-alo-exp"
cd "$game"
exec > >(tee launch.log) 2>&1

if [[ ! -x ./game.elf ]]; then
    printf '%s\n' 'ARM64 game.elf is missing.'
    exit 1
fi
export SDL_VIDEODRIVER="${SDL_VIDEODRIVER:-kmsdrm}"
export SDL_KMSDRM_FIRST="${BANANA_TOP:-${SDL_KMSDRM_FIRST:-DSI-2}}"
case "$SDL_KMSDRM_FIRST" in
    DSI-1) export BANANA_PANEL_ID="${BANANA_PANEL_ID:-2}" ;;
    DSI-2) export BANANA_PANEL_ID="${BANANA_PANEL_ID:-1}" ;;
    *)     export BANANA_PANEL_ID="${BANANA_PANEL_ID:-1}" ;;
esac
printf 'BANANA-LAUNCH: top=%s bottom=DSI-%s second=%s\n' "$SDL_KMSDRM_FIRST" "$BANANA_PANEL_ID" "${BANANA_SECOND:-1}"
if [[ -r /etc/banana/board ]]; then
    printf 'BANANA-LAUNCH: board='; cat /etc/banana/board || true
fi
# run-port on BananaOS 0.6.0.1 explicitly darkens the lower panel
# BEFORE entering this launcher. Restore it before the first-boot UI,
# not just immediately before game.elf. Use the original firmware helper.
log_backlights() {
    local p power brightness
    for p in /sys/class/backlight/*; do
        [[ -d "$p" ]] || continue
        power=?; brightness=?
        if [[ -r "$p/bl_power" ]]; then read -r power < "$p/bl_power" || true; fi
        if [[ -r "$p/actual_brightness" ]]; then read -r brightness < "$p/actual_brightness" || true; fi
        printf 'BANANA-LAUNCH: %s %s power=%s actual_brightness=%s\n' "$1" "${p##*/}" "$power" "$brightness"
    done
    if [[ -e /run/banana/panel-off ]]; then
        printf 'BANANA-LAUNCH: %s firmware panel-off marker present\n' "$1"
    fi
}
restore_lower_panel() {
    [[ "${BANANA_SECOND:-1}" != 0 && -r /usr/libexec/banana/one-panel ]] || return 0
    printf 'BANANA-LAUNCH: %s restoring both panels via firmware helper\n' "$1"
    if ! (
        . /usr/libexec/banana/one-panel || exit 1
        declare -F one_panel_dark >/dev/null && declare -F one_panel_restore >/dev/null || exit 1
        dark_rc=0
        one_panel_dark top || dark_rc=$?
        one_panel_restore || exit 1
        exit "$dark_rc"
    ); then
        printf '%s\n' 'BANANA-LAUNCH: optional one-panel helper failed; continuing'
    fi
}
log_backlights before-prepare
restore_lower_panel before-prepare
log_backlights preparation-display
# The helper opens SDL only on a genuine cache miss, and completely
# releases it before returning. A failed preparation never starts game.elf.
if [[ -f tools/install-profile.json ]]; then
    if [[ -x ./prepare-loading && "${BANANA_LOADING:-1}" != 0 ]]; then
        ./prepare-loading python3 -u -B tools/prepare_install.py prepare --game . --rom baserom.us.z64
    else
        python3 -u -B tools/prepare_install.py prepare --game . --rom baserom.us.z64
    fi
else
    python3 -B tools/prepare_rom.py baserom.us.z64 .
fi
mkdir -p conf

# Retain the firmware handoff safeguard: SDL teardown may change panel state.
restore_lower_panel after-prepare
log_backlights after-prepare
if [[ -r "${SM64_MINIMAP_PACK:-minimap.pack}" ]]; then
    printf 'BANANA-LAUNCH: original artwork available: %s\n' "${SM64_MINIMAP_PACK:-minimap.pack}"
else
    printf '%s\n' 'BANANA-LAUNCH: optional minimap.pack absent; using terrain fallback'
fi
printf '%s\n' 'BANANA-LAUNCH: preparation complete; starting game'
exec ./game.elf --savepath "$game/conf" --fullscreen
