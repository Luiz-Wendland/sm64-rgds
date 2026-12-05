# Release review

**Current status: private device-test candidate. Public redistribution has not been approved.**

| Field | Value |
| --- | --- |
| Tag | [v1.0.0](https://github.com/Luiz-Wendland/sm64-rgds/releases/tag/v1.0.0) |
| Current asset | `sm64-rgds-release-1.0.zip` |
| SHA-256 (GitHub asset metadata) | `56176a939841e61f829f523e36a70c95a07f82a678758bc90c5cf398bd057b81` |
| Original source | [`78623d3`](https://github.com/Luiz-Wendland/sm64ex-bananaos/commit/78623d3d69428459c90f3bbfa4e6138102b8c320) |
| Initial release snapshot | [`ff47987`](https://github.com/Luiz-Wendland/sm64-rgds/commit/ff47987b94d14c03dfcf96b5f1b577b89338f2d3) |
| Device | RG DS Plus / Banana OS 0.6.0.1 |

The hash above was obtained from GitHub metadata, not recalculated from the downloaded archive.

## Maintainer checks before public distribution

- [ ] Verify the current archive locally with `sha256sum` and `unzip -t`.
- [ ] Check archive inventory and run the exact source-matched verifier from [Building](building.md).
- [ ] Verify the build manifest and bundled minimap artwork against their recorded hashes.
- [ ] Confirm there are no ROMs, generated retail assets, saves, keys, private inputs or unintended files. A source-only build does not by itself prove complete ELF/data provenance.
- [ ] Resolve redistribution terms and include all applicable notices (see [artwork](MINIMAP-ARTWORK.md), [menu notices](MENU-NOTICES.md) and [consolidation audit](FINAL-P4-CONSOLIDATION.md)).
- [ ] Test fresh preparation, cache reuse, normal gameplay on both screens, settings, save/reload, suspend/resume, audio and normal exit on the exact binary.
- [ ] Confirm the original map, music banners and menu function on the target hardware; distinguish presentation targets from measured performance.
- [ ] Once reviewed, distribute a direct installation ZIP named `sm64-rgds-prebuilt.zip` and its own `SHA256SUMS`, with accurate release notes. Generate checksums from the final uploaded bytes, not the old archive.

Do not rename internal folders in an already-built ZIP: launchers, verifiers and save paths currently depend on them. Changing paths requires coordinated packaging and migration tests.
