# Contributing

Thanks for helping improve this native dual-screen port.

## Reporting issues

Use the repository's Issues page. Include the RG DS model, firmware version, release/build revision, resolution and presentation target where applicable, a short reproduction procedure, and relevant logs or screenshots. Describe whether the problem affects the upper screen, lower screen, controls, audio, saves or preparation. Keep logs free of personal information. Do not attach ROMs, extracted game data, saves, private build inputs, keys or copyrighted assets.

## Changes

- Keep original gameplay behavior and the normal save system intact.
- Preserve both displays and existing installation paths; document any required migration.
- Test relevant host checks and report separately what has actually been tested on physical hardware. Host swaps are not independent panel-FPS measurements.
- Keep dependencies pinned and use the build instructions in [docs/building.md](docs/building.md).
- Respect original author attribution, component-specific licenses and [third-party notices](THIRD_PARTY_NOTICES.md). Only submit changes you are entitled to contribute under the applicable terms.

## Commit messages

Use [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/), in English, with a short imperative description. Examples:

- `feat(menu): add a documented setting`
- `fix(input): preserve held-button state`
- `perf(renderer): reduce redundant work`
- `docs(readme): clarify installation`
- `chore(repo): maintain third-party notices`
