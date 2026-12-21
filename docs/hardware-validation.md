# Hardware validation on the RG DS Plus

Private test on 2026-12-05 on an RG DS Plus with Banana OS 0.6.0.1. The test
session used its own `conf/` and the lower panel DSI-1 at 1024×768. The
renderer reported `Mali-G52 r1 (Panfrost), OpenGL ES 3.1 Mesa 25.0.7`. The
AArch64 test ELF has SHA-256
`b0a227493049e480a92c593108d3c561cdd10bb35b4e74a4eae371088f5c13b3`.

## Menu, controls and image

- Physical opening with F2 + Start was recorded. The ex-alo special menu and
  the Puppycam are not present in that ELF's symbol table. Start-alone events
  reached the game as `0x1000`. The session ended with status 0.
- The physical input log confirmed `BTN_Z` (309) on the F2 device,
  `BTN_START` (315), A (305) and left (546) on the integrated controller.
  Analog samples were observed with zero camera mask, in addition to
  C-buttons left (`0x0002`) and down (`0x0004`). This does not replace a
  complete trace of each direction at rest and in motion, nor individual
  physical confirmation of L2 and R1.
- Switching to 320×240 resized the internal framebuffer. 640×480 also
  initialized. The resolution and overlay preferences were loaded on the
  next opening; trials at the two remaining resolutions are still pending.
  The final capture confirms the overlay on the upper panel and the centered
  face as a single marker, with music in the lower-right corner.
- The RGBA16 dithering path ran with the option enabled on Panfrost; the
  visual on/off comparison on the same frame has not been made yet.
- The configuration was written to the experimental `conf/`, separate from
  the existing installation. The game created the experimental save file.
  The menu uses the SDL audio device pause while it suspends the loop; a
  complete audible verification and normal progress recording with a star
  are still missing.

## Performance comparison

Same ELF, internal resolution 320×240, upper overlay active and title
screen, without playing. Ranges from three roughly five-second windows per
mode:

| Lower panel | Game updates/s | Upper swaps/s | Lower writes/s |
| --- | ---: | ---: | ---: |
| Active | 29.74–30.00 | 59.48–60.00 | 0.20–0.60 |
| Disabled | 29.91–30.01 | 59.82–60.02 | 0 |

The game simulates at about 30 Hz and sends an intermediate frame for each
logic frame. That explains the swap rate close to 60 Hz; swaps are not game
updates nor an independent measurement of the physical panel rate. The
title screen is not a representative test of the heaviest stages.

## Preparation and audit

- Preparation in an empty directory: missing ROM and wrong ROM (including
  an 8 MiB file with an incorrect hash) failed without creating assets. The
  correct US ROM generated the three files, a second run reused them, and
  verification with a sentinel save confirmed the preparer did not touch it.
- The fields and arrays of the 209 rebuilt animations and 7 demos were
  compared with the previous private link. All matched. On the RG DS Plus,
  the executable opened the external tables and passed through the intro and
  the map. No compiler is called by the launcher.
- The auditor found the 26 HUD samples in the conventional ELF. It also
  found **9,972 bytes** of Bob-omb Battlefield collision derived from the
  ROM's MIO0, including in the `EXTERNAL_DATA=1` link. That link changes
  where textures and audio live, but it is not enough to clear the ELF. That
  private build's `base.zip` contains extracted data. No distributable
  installation ZIP was generated or published.
- Captures and private binaries stayed out of Git. The map used in the test
  came from a local pack. Redistribution permission for the Ultimate maps
  for this fork has not been confirmed.

## Separating collision with the OoT method

The later ARM64 `EXTERNAL_DATA=1` link has SHA-256
`93edffbadf3806d89f2b89b4a473e6401d0ba986e3811f8dbb3f7e75cc893ab8`.
The 47 area collision tables (396,204 bytes) moved to `.banana_collision`,
a writable NOBITS reservation, page-aligned, with no overlap with file
bytes or GNU RELRO. The link keeps the symbols the stage scripts already
use. The preparer uses MIO0 offsets and CRCs of the ARM64 layout; the ROM
is still validated by SHA-256.

- Each of the 47 rebuilt tables matches the previous private ELF byte for
  byte. The 47 sequences were complete in the old file and do not appear in
  the new ELF. This covers the listed terrain tables, not dynamic object
  collision.
- An AArch64 fixture under QEMU ran the real loader: it restored the 47
  tables, rejected missing files and altered bytes, and proved the region
  became read-only after restoration.
- The complete ELF prepared and restored the 47 tables on the RG DS Plus,
  using an empty temporary directory, offscreen Panfrost and a private
  `base.zip`. The log reached the game loop. There was no visual check or
  collision test while playing in that run.
- The auditor still confirms **384 bytes of rendered vertices** from
  Bob-omb Battlefield in the ELF, converted from the ROM's s16 positions to
  port floats. That build's `res/base.zip` remains private and there is
  still no ZIP a player can install before supplying a ROM.
