# SM64 RG DS Plus — P2 portable lifecycle

Baseline: P1 `4bcedfa522c46b2d4e55ab3127231bfec3294d44` (both public workflows passed). Scope P2 only. Firmware source checked for [0.5.3.6](https://github.com/JorreFog/BananaLinux/blob/v0.5.3.6/system/bananad/bananad.c), [0.6.0](https://github.com/JorreFog/BananaLinux/blob/v0.6.0/system/bananad/bananad.c), [0.6.0.1](https://github.com/JorreFog/BananaLinux/blob/v0.6.0.1/system/bananad/bananad.c): bananad sends SIGSTOP to the game group before sleep, SIGCONT on wake, SIGTERM for ordinary port shutdown. The port must not grab the lid, run another power daemon or change kernel settings.

| Stage | Implementation |
|---|---|
| P2.1 | Lock-free signal flags processed on the game thread; BOOTTIME-minus-MONOTONIC discontinuity fallback; SDL background/foreground. No work in signal handlers. |
| P2.2 | Rebind retained SDL/GLES context, check current window/context and GL version, query robustness reset status when exposed. Retry at 500 ms up to 10 attempts. If context genuinely lost, orderly exit; no recreation with stale texture/shader IDs. |
| P2.3 | Duplicate SDL-owned DRM descriptor (same file description), validate lower connector/CRTC/framebuffer/mode after resume, release owned objects and retry lower initialization if needed. Force full repaint even if the P1 retained frame is identical. Keep upper HUD and close unavailable lower menu after bounded retry failure. |
| P2.4 | Handle device removal/reopen and stopped audio; clear stale queued samples on wake, preserve menu pause. Startup without device remains retryable. |
| P2.5 | Retain 32kHz S16 stereo, 512 requested samples, 1100-frame target and 6000 cap. Check enqueue failure and rate-limit retry; no speculative changes to latency or buffering. |
| P2.6 | Reset donor frame_time and profiler continuity on wake. Pause game loop while upper context is unavailable; never run catch-up ticks. |
| P2.7 | Controller refresh while paused, prefer existing RG DS GUIDs, stop haptic on resume, clear stale state, release-gate chords and touches; handle SYN_DROPPED via authoritative evdev state. Clear keyboard state on focus loss. |
| P2.8 | Preserve default 0, saved values, SM64 original analog gate, C-buttons and mappings. Cache optional input trace environment flag. Physical drift check pending. |
| P2.9 | Preserve red menu, F2+Start, F1+Start, staged drafts, pause and rollback. Gate held wake buttons; recover without forcing settings apply. |
| P2.10 | Keep normal save formats and explicit in-game save timing. Native EEPROM writes use atomic same-directory temp, flush/fsync/rename; bounds check and reject partial updates to unreadable existing saves. Config parent-directory sync after existing atomic replacement. Text-save writer also stages and rolls back. Donor dirty flags and backup slot only commit on success. No autosave or save states. |
| P2.11 | Release F2/touch descriptors, indexed art/loaded HUD and owned DRM buffer/map/duplicate before SDL shutdown; haptic close before joystick close. Idempotent lower cleanup. |
| P2.12 | Standard Linux signal/clock and SDL/libdrm contracts; same firmware sleep protocol verified in three versions. Existing launcher retains firmware-specific optional panel helper. Actual suspend/driver/ALSA behavior still requires device test. |

## Persistence semantics

Atomic rename protects an existing complete file against a failed pre-rename write. File data is fsynced before rename, parent directory is synced where supported; FAT/exFAT may not support directory fsync. If a parent sync fails after rename, report it rather than pretending rollback occurred. No change to save names, checksums, file layout or configuration keys. Never automatically erase a malformed existing EEPROM. A genuine absent file can be initialized normally. The game still determines when the player saves. Graceful shutdown saves settings via the existing game_deinit, not gameplay progression that the player has not explicitly saved.

## Validation scope

Targeted host/ARM64 tests use actual patched donor functions for lifecycle, EEPROM, failure flags and lower DRM ownership; SDL dummy tests actual pause/queue/remove/reopen path; P1 retained-composition regression verifies force repaint/reopen and pack reuse, menu tests held chords and focus recovery. Public ARM64 source-only reference and reservation link, no private Actions. Physical device: ordinary gameplay and open-menu close/open, power sleep, test both panels, audio, gentle analog and release; disconnect/reconnect when practical, normal save and exit. No mandatory prolonged sessions or full game census. Permanently lost GLES contexts cannot currently resume in-process; safe controlled exit is intentional. No fabricated physical results, no new game features or P3 work.

The final review also handles the narrow reconnect race (the controller backend sets the release gate before publishing a new pad), freezes input ownership in explicit SDL background, and redraws the retained upper display list once on wake while the red menu is still open. A reported GL robustness reset is fatal to the existing object cache immediately, rather than retrying and accepting a cleared reset status. A permanently lost context is still a documented safe-exit condition.
