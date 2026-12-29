# Release review

**Current status: v1.0.0 device-test build. The archive audit does not establish rights to third-party content.**

| Field | Value |
| --- | --- |
| Tag | [v1.0.0](https://github.com/Luiz-Wendland/sm64-rgds/releases/tag/v1.0.0) |
| Current asset | `sm64-rgds-prebuilt.zip` |
| SHA-256 (GitHub asset metadata) | `56176a939841e61f829f523e36a70c95a07f82a678758bc90c5cf398bd057b81` |
| Original source | `78623d3` ([local provenance](development/README.md)) |
| Initial release snapshot | [`ff47987`](https://github.com/Luiz-Wendland/sm64-rgds/commit/ff47987b94d14c03dfcf96b5f1b577b89338f2d3) |
| Device | RG DS Plus / Banana OS 0.6.0.1 |

The hash was calculated locally and matched against the GitHub asset digest. The release includes `SHA256SUMS`.

## Verification and remaining review

- [x] Verify the current archive locally with `sha256sum` and `unzip -t`.
- [x] Check archive inventory, the build manifest and the bundled minimap artwork with the [package verifier](building.md).
- [ ] Confirm there are no ROMs, generated retail assets, saves, keys, private inputs or unintended files. A source-only build does not by itself prove complete ELF/data provenance.
- [ ] `minimap.pack` (12.8 MB bundled artwork): provenance and redistribution terms are still open. This is a known open item for the next maintainer; do not treat the pack as cleared for redistribution until its source and terms are documented (see [artwork](MINIMAP-ARTWORK.md)).
- [ ] Resolve redistribution terms and include all applicable notices (see [artwork](MINIMAP-ARTWORK.md), [menu notices](MENU-NOTICES.md) and [consolidation audit](FINAL-P4-CONSOLIDATION.md)).
- [ ] Test fresh preparation, cache reuse, normal gameplay on both screens, settings, save/reload, suspend/resume, audio and normal exit on the exact binary.
- [ ] Confirm the original map, music banners and menu function on the target hardware; distinguish presentation targets from measured performance.
- [x] Attach the direct installation ZIP and `SHA256SUMS` to the v1.0.0 release.

Do not rename internal folders in an already-built ZIP: launchers, verifiers and save paths currently depend on them. Changing paths requires coordinated packaging and migration tests.
