# Performance

## Gameplay observations

In the maintainer's gameplay testing on the RG DS Plus, no noticeable performance problems were reported. The native Fast3D / GLES path has shown useful headroom in earlier tests. The 1024×768 internal-resolution option with a 60 FPS presentation target appears promising; it has not been established as sustained 60 FPS in a controlled, representative high-resolution benchmark.

The original 30 Hz game simulation remains unchanged. Internal resolution and presentation target can be selected separately.

| Internal resolution | Presentation targets |
| --- | --- |
| 320×240 | 30 / 60 FPS |
| 480×360 | 30 / 60 FPS |
| 640×480 | 30 / 60 FPS |
| 1024×768 | 30 / 60 FPS |

The settings are verified in [the menu source](../src/banana_menu.c). The recommended preset uses 320×240 and 60 FPS; higher resolutions can be selected manually.

## Historical measurements

Earlier native builds on the RG DS Plus recorded the following host-side rates:

| Test | Completed upper presentations/s |
| --- | ---: |
| Early native GLES gameplay, 741792d (12 windows) | 60.00 |
| Later title screen, 320×240, both panels active | 59.48–60.00 |
| Same title screen test, lower panel off | 59.82–60.02 |

See [hardware validation](hardware-validation.md) and [historical experiments](development/history/legacy-experiments.md) for the original build identifiers, conditions and measurement limitations. Host swaps are not an independent panel-flip or unique-frame count. These are historical observations, not a controlled benchmark of the current release at 1024×768. A representative high-resolution test across heavier levels is still needed to quantify sustained performance.
