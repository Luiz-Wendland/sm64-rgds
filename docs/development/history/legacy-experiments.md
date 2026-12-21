# Earlier SM64 hardware experiments — retained evidence

Curated from the previous shared native-port development records, reviewed 2026-12-05. These are historical report findings, not new measurements; original run and revision identifiers are informational. No original external Gist, game executable, ROM, save or generated assets are required to read this record.

| Historical source | Result | Limits |
| --- | --- | --- |
| Shared renderer research report 4, native recipe 23c0326 | ARM64 game built with host armips <cstdint> and AArch64 link-driver fixes, launched through Ports on Banana OS 0.5.3.6, reached entrance | USA 30 Hz build; actual new-frame rate not measured |
| Same report, first hardware runs | 21.1% and 24.6% process CPU (one core), 42.8–45.2 MiB RSS in two short samples; separate fragment samples 9.08–10.54%, vertex/tiler 0.77–1.66% | Different, uncontrolled scenes; GPU per-engine fdinfo not aggregate GPU_ACTIVE |
| Same report, initial integration failures | Return to menu after 65 s, status 0, trigger unknown; later ALSA open failed as device busy while process continued | Do not infer crash cause or audible result |
| Comment 7333449587, 741792d | 12 consecutive windows, level 16 area 1: 60.00 completed SDL presentations/s; p95 16.70–16.73 ms; Fast3D 1.37–2.67 ms, swap 12.07–13.73 ms, process CPU 22–33% of one core | Separate 4 s Panfrost sample fragment 20.13%, vertex/tiler 2.29%; no independent panel flip or unique frame count |
| Comment 7342825815, 1c41be6 | Two last windows level 6 area 1: 60.00 swaps/s, 30.00 logic/s, p95 16.70–16.71 ms; ALSA opened, no reported failures/stalls/dropped PCM at shutdown | No paired speedup comparison; GPU unavailable |
| Comment 7342955751, 1c41be6 | Gameplay sample level 16 area 1: 60.00 completed swaps/s, 29.51 logic ticks/s, 16.71 ms p95 | Detailed diagnostic, not protocol-valid A/B; no uninterrupted 60-second epoch, GPU N/D |
| 05 December 2026, Banana OS 0.6.0.1 | Title-screen 320×240, dual-screen active 59.48–60.00 host swaps/s; lower off 59.82–60.02 | Later separate port baseline; see [actual validation record](../../hardware-validation.md); not worst gameplay scene or exact current package |

The early recipe was already using a native PC Fast3D/GLES path rather than the separate RGDS64 renderer. This evidence explains why we preserved that class of architecture and built on GASQBDUV's original two-screen Banana OS adaptation. The selected route is described in the [retrospective](architecture.md).
