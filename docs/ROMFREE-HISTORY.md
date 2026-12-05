# ROM-free development history

Historical milestones from earlier commits, not current build instructions. See the root README for current status.

## ROM-free continuation (experimental)

The OoT approach is now being applied to render geometry as well as the
47 terrain collisions. `tools/vertex_rom.py export` reads an exact
private AArch64 reference and the verified US ROM once. It finds each
linked const Vtx array in the pinned donor, inverts the exact 24-byte
GBI_FLOATS ABI to N64's 16-byte vertices, matches the entire array against
ROM/MIO0, and verifies the runtime conversion byte for byte. The contract
contains only source/symbol identities, counts, offsets and digests;
unmatched or ambiguous arrays are listed explicitly. The source-only
materializer replaces only verified declarations with typed assembly
NOBITS storage, preserving the local/global symbol and creating a unique
hidden loader alias. No renderer or per-frame changes. The runtime checks
every SHA-256 before restoring any vertex, then protects the pages.
The fixture compiles and executes the actual loader, including rejection
of forged, missing and truncated data. Production export and full-link
validation are separate. This does not establish complete ROM-free SM64:
remaining geometry/display lists, object collision, animation, text,
skybox/texture/audio resources and final clean-package audit remain gates.
Do not distribute an ELF or base.zip from a private reference build.

The ordinary texture path also uses the public donor asset map: 1267 US
textures with exact dimensions, format, offsets and MIO0 blocks, excluding
11 special skybox/cake images. `texture_rom.py stage --build PATH` emits
only the real EXTERNAL_DATA filename initializers without PNGs or ROM;
`write_texture_members` produces original texture pixels locally using
Python's standard library. The decoder follows the donor's five actual
formats and exact floor scaling, and the developer comparison checks every
RGBA pixel against the pinned donor extraction. This is not yet a full
res/base.zip: special images, the native sound banks/sequences, and the
remaining linked asset categories still require verified reconstruction.

### Special US images (skybox and ending)
`special_texture_rom.py` reproduces the donor's combined images, edge
expansion, tile deduplication, 80-entry skybox pointer lists and 48 cake
textures. It verifies the eleven public ROM extents. The private exporter
generates only a first-occurrence index map; the source-only stage emits
the matching C references without creating PNGs. Private comparison must
match the original donor PNGs, generated C and all split tile pixels.
The public CI compares synthetic inputs directly with the pinned skyconv.
This is a component of the eventual complete resource ZIP, not a complete
ROM-free build. The retail topology contract and Makefile/launcher wiring
remain separate gates; do not package a partial resource ZIP.

```sh
python3 tools/special_texture_rom.py export --rom baserom.us.z64 --out special-us.json
python3 tools/special_texture_rom.py compare-private --rom baserom.us.z64 --donor donor --contract special-us.json
python3 tools/special_texture_rom.py stage --contract special-us.json --build donor/build/us_pc
```

### Native US music sequences
`sequence_rom.py` verifies the retail sequence table against the 34
independent public asset extents and reads the SFX sequence 0 from its
validated ROM header. It writes the donor's little-endian 64-bit sequence
table and reversed bank sets. It does not serialize the N64 CTL/TBL as
native banks: those require their own conversion and private parity tests.
The public test uses synthetic payloads only. The real donor's sequence 0
and padding must pass private byte-for-byte comparison before enabling
this recipe in the first-boot package.

### Native US sound banks
`sound_bank_rom.py` parses the original 38-bank CTL/TBL tables and
219 ADPCM samples. It reconstructs the native pointer-sized records,
little-endian codebooks/loops, big-endian ADSR envelopes, shared sample
banks and donor-compatible padding without decoding or encoding audio.
The public CI uses synthetic data and the independent donor serializer.
Retail parity is a separate mandatory private CI gate, and no generated
audio is committed or distributed. This component is not yet wired into
the launcher or the complete base.zip generator.

### Complete external resource archive (private validation)
`basepack_rom.py` combines the 1,267 ordinary textures, eleven special
images and their split tiles, and all four native audio resources.
It writes a deterministic, exact-census ZIP to a temporary file and checks
every CRC before atomically replacing the destination. The separate
`basepack-source-us.json` inventory records pinned public donor PNG blob
identities only; those files are not bundled or implicitly cleared for
distribution. Without them the preparer emits only `retail-only.zip`,
never a purported complete `res/base.zip`. Private comparison checks
all donor resource paths, every retail pixel, and all native sound bytes.
The launcher is deliberately unchanged until resource and executable gates
are both met.

### Pointer-free geometry and actor animation
`array_rom.py` exports only authenticated structural recipes for linked
collision, macro-object, trajectory, moving-surface, room, actor animation
and fixed-width scalar arrays whose full native bytes match ROM data.
The previously verified 47 terrain arrays are excluded from this second
reservation mechanism. Its stage composes vertex and scalar rewrites
against the original source hashes and retains the original symbols.
The first-boot loader authenticates every span before restoring any byte
and protects the section read-only. The real census and final joint link
remain private CI gates. Gfx, GeoLayout, LevelScript, BehaviorScript and
Animation pointer-bearing data are counted separately, not reinterpreted
as pointer-free ROM data. This is not distribution clearance.

### Fast3D display-list reservations (first supported subset)
`gfx_rom.py` converts original Fast3D commands to the pinned donor's
native F3DEX2 Gfx records (16 bytes per command). Whole lists must match
the native reference after pointer masking, with unique raw ROM provenance.
Original C pointer expressions are retained in separately linked fixup tables;
the cache has zero pointer slots. Both raw and canonical data are authenticated.
Unrecognized macros, commands, expansions and ambiguous provenance remain
explicitly unresolved. The public host/ARM64 fixture tests restore and
authenticate real linked pointers. The private census and isolated real
Gfx link are separate gates; do not treat this subset as complete geometry
coverage or ROM-free clearance.

### Integrated private candidate
`stage_geometry.py --donor donor --contracts metadata` composes all
three geometry reservation passes against the same reference ELF and
unmodified source hashes. It preserves the original linker expressions
and refuses conflicting declarations. Asset initialization no longer
depends on enabling the terrain reservation.

For a locally authorized private test, stage the exact executable, tools,
all corresponding contracts, and the 114 pinned PNGs under
`source-resources/` (their donor-relative paths). Run
`python3 tools/prepare_install.py profile --game . --external-data`
once in the private build directory. The launcher checks that profile,
regenerates the complete `res/base.zip` and geometry caches from the
local ROM, and reuses the cache only while every output SHA-256 matches.
No source images are bundled by this change. The profile is not
distribution approval. A missing contract or source PNG fails closed;
a failed rebuild does not publish partial generated resources.

### Native linker and display-list coverage
The donor uses `-rdynamic`, which can localize hidden loader aliases at final link. The audit accepts the resulting local or global alias only with the exact extent, address, original symbol binding and isolated writable NOBITS checks intact. Tests link with `-rdynamic` to reproduce the production configuration. Gfx export also expands pinned light structures, fog, light color and texture block macros; unsupported or nonmatching commands remain unresolved. Actual donor macro expansion is compared in both GBI modes with synthetic resources.

### Source-only native link gate
The private reference exporter creates structural metadata. A separate CI
job checks out only public source and downloads those recipes; it does not
check out the private ROM repository. `stage_source_only.py` refuses a
preexisting build or extracted retail images, composes the three geometry
passes and emits filename-only texture references and the special sky/cake
C declarations. The explicit `banana-romfree-elf` Make target bypasses
retail audio assembly and the donor basepack target, using external resource
filenames instead. A successful link is an input-independence milestone,
not clearance: unmatched original arrays, Gfx, scripts, other source-derived
data and the 114 additional PNGs remain subject to the release audit.

### Scene and level command scripts
`script_rom.py` supports exact whole-array GeoLayout and compatible LevelScript provenance. It handles BBH/BBBB/HH/W endian conversion, widening to 64-bit words, null pointers and linker-provided data/function fixups. Modified object or segmented-memory commands and ambiguous script variants are not accepted. The optional `scripts-us.json` contract participates in combined staging and first-boot installation. This is not full script coverage; private reference export and verification are mandatory.

Actor Animation descriptors are also eligible when the two referenced arrays already have independent exact provenance in the same compressed ROM segment. The original segmented offsets must match both array recipes. The mixed 24-byte N64 to 40-byte native layout preserves all six halfwords, length and both native linker pointers. Unmatched descriptors remain in the private census.

The Gfx exporter optionally consumes the independently verified vertex contract. A segmented symbol suffix can disambiguate raw lists only when another exact vertex match confirms both segment offset and source owner in that compressed block, and the whole converted list still matches the native reference. Otherwise the conservative whole-list search is retained. Direct `&light.l` references are supported. Diagnostic counts distinguish zero exact candidates from multiple raw variants.

When multiple regional or optional vertex declarations share one linked name, the exporter selects a declaration only if its strict numeric initializer reproduces the complete native reference exactly and uniquely. Source-only staging replaces only that initializer, leaving the alternate preprocessor branch untouched. No variant is inferred from the symbol name alone.

The pointer-free array contract also covers fixed-size `Lights0` through `Lights7` records. Their byte-valued colors, directions and union padding must match the full original ROM record exactly; the staged symbol retains its original struct type and ABI size so display-list fixups remain valid. Counts classify these as lighting data.

For GeoLayouts with original six-digit source offsets, a first pass of unambiguous exact ROM matches establishes per-owner scene bases. The second pass can disambiguate shorter repeated lists only at a uniquely witnessed base with full canonical parity. Independently reconstructed Gfx addresses may further constrain original segmented pointer words. These constraints are checked during export and the exact raw digest is still verified during first boot.

The level script converter now includes the original-to-native object and display-list model ID layout changes and the donor's NO_SEGMENTED_MEMORY LOAD/EXECUTE normalization. It derives widened fields from the original command words, rather than carrying model IDs or segment data in the contract. Full native parity remains required; modified gameplay layouts and unrecognized preprocessor variants remain unresolved.

A second Gfx export pass uses only independently matched first-pass lists. Original named Gfx offsets can add owner/segment evidence; a native symbol+delta pointer is constrained only when at least two distinct exact first-pass raw lists agree and no conflicting observation exists. This resolves ambiguous masked-pointer candidates without embedding their original values or changing gameplay commands. Inferred matches never seed further witnesses.

### Canonical-equivalent reconstruction
An exact original address is not necessary when the complete converted native command sequence is identical and the native reference proves every separate pointer fixup. The exporter prefers independently witnessed addresses. If several raw sequences are equivalent after conversion, it can select a deterministic recipe with `match_kind: canonical-equivalent`. Both the original raw digest and full canonical native digest remain mandatory. These recipes are counted separately, are never used as original-address witnesses, and do not establish the identity of the original N64 pointer words. Unsupported or genuinely nonmatching data is still unresolved. No original command bytes are added to the structural metadata.

The composed source rewriter orders mixed scalar and Lights declarations by their original source offsets before replacement. Interleaved light records and scalar arrays in `bin/segment2.c` no longer invalidate offsets for subsequent Gfx rewrites. The regression also checks that an unrelated display list remains intact.

### Linked-data audit
`audit_remaining.py` inventories every allocated file-backed non-executable ELF object, contract-unresolved linked objects, unexpectedly file-backed reservation names, and unlabelled data gaps. It also searches informative complete object signatures in the original ROM/MIO0 using raw and 16-/32-bit byte-swapped representations. Only symbol identities, extents, digests and match metadata are written. The report is explicitly inconclusive: transformed data, executable code and unidentified gaps still require provenance review. It never grants permission to redistribute a binary.

### Installation candidate packaging
`package_candidate.py --elf PATH --contracts PATH --out sm64-private-candidate.zip` verifies all four geometry reservation sections and the 47 terrain collision spans, validates the structural contracts and creates a deterministic ZIP from an explicit launcher/ELF/runtime-tools whitelist. The ZIP includes the pinned original minimap.pack and its attribution, and excludes ROM, extracted resources, caches, saves and the 114 extra donor PNGs. `prepare_install.py import-sources --game PATH --donor PATH` copies those exact PNGs from a locally authorized donor checkout only after their entire pinned inventory passes validation. The package is a private test fixture, not a release or evidence of redistribution permission. CI can build and unpack it without uploading the executable.

### Direct audited data objects
The direct ROM stage consumes the linked-data audit's exact raw/16-bit/32-bit object matches. It uses -fdata-sections and the existing collision link wrapper to isolate individual matching object sections. Every input section must have the exact audited digest, extent and original symbol, with no other data object or incoming relocation into its bytes. The linker keeps all references and allocates separate page-aligned NOBITS areas for read-only and writable objects. Restoration authenticates the entire cache before writing and runs at PC main entry, before audio and math initialization. Writable tables remain writable. The direct contract participates in the clean source-only build, package profile and first-boot cache. This does not resolve transformed or unidentified data automatically; the audit remains a review gate.

The Gfx converter also supports native combined geometry clear/set commands, matrix references with exact original flag conversion, and perspective normalization. The linked-data audit uses a smaller complete-string search only for named US dialogue text arrays; short generic binary objects retain the conservative threshold. Direct recipes accept the smaller extent only for those raw dialogue matches.

Conditional script initializers are now enumerated within a strict bound and accepted only when the linked native extent, field layout and every pointer identify a unique shape. Repeated local script names in different files no longer fail solely for sharing a name: one-to-one source/ELF matches are required. Negative signed CMD_W expressions preserve their actual LP64 sign extension. LOAD/EXECUTE-only scripts can search all 32 original segment headers when ordinary scalar anchors are unavailable. Full ROM reconstruction and native SHA-256 parity remain mandatory; ambiguous source assignments are not guessed.

The Gfx exporter now enumerates bounded conditional initializer layouts and uses actual linked native pointer/command roles to choose an unambiguous restoration shape. Byte-offset expressions such as `(u8*)symbol + 0x8` must resolve to the exact native delta. Lists lacking unchanged RDP or END anchors can search reversibly converted legacy command headers; the complete converted list and native digest still must agree. No donor-specific visual changes are removed just to obtain a ROM match.

The vertex exporter now understands four explicitly reviewed donor transformations covering five symbols: combined 64x64 flame/smoke texture UVs, the centered Mr. I eyeball, the native trademark quad UV and IA font UV correction. Each is inverted against the actual native reference, matched as complete original ROM records, then reapplied with original and native digest verification. All other fields are untouched. The optimized shadow quad is a donor-specific construction and remains separately subject to provenance review, not mislabeled as original ROM data.

Four macro-object tables now have explicit, reviewed original-to-donor transformations for the existing impossible-coin and CCM slide 1-up fixes. Only the documented coordinate/yaw fields are adjusted; all other records come from the ROM. The original and transformed full arrays must match exact digests. No gameplay fix is disabled to make extraction easier. The castle room table remains unresolved until exact provenance is established.

Fixed-size tentative static script declarations in `levels/scripts.c` are rewritten as non-defining C declarations when their initializer is replaced by a NOBITS reservation. The local assembly symbol and original references are preserved. Host/ARM64 regression covers a forward reference before the definition and verifies local symbol binding after the link.

The last catalogued vertex exception, the optimized `vertex_shadow` primitive, has an explicit generated-geometry recipe (not counted as an original ROM-address match). It is accepted only if the unit-quad formula reproduces all native bytes. The last room-array exception has a two-byte reviewed castle room correction; the whole original array and corrected native digest are still authenticated. The final real-ROM census remains a CI gate.

### Additional PNG reconstruction gate
`source_png_rom.py` compares each pinned extra PNG to the complete decoded ROM address space. It only accepts a reversible retail pixel format and complete exact RGBA reconstruction. Private export independently decodes the generated PNG and compares it to the pinned donor reference. The optional `source-png-us.json` contains addresses, dimensions and digests only, with a complete unresolved list. The install profile binds that recipe, recreates any proven images and imports only the remaining exact PNGs locally. This is deliberately not blanket permission to redistribute the donor's custom artwork. No placeholder or changed gameplay art is generated.

GeoLayout export now recognizes the pinned donor's optimized shadow enum (circle=5, square=6, permanent square=7, spike=8). The corresponding old N64 IDs are converted while the original scale, solidity and all other commands remain unchanged. Multiple legacy IDs can converge on one optimized ID, so matching skips that noninvertible header as an anchor and requires full canonical native equality. Ordinary legacy scripts and hardcoded rectangle shadows keep their existing path.

Known donor texture-joining changes for flame, impact smoke and Chuckya now have reviewed Gfx transformations. The two original 64x32 texture load sequences must agree exactly and have the original 0x1000 split pointer delta before the second load is removed. Only mask/height/load-count fields change. The original larger raw command extent is independently authenticated and the complete transformed native Gfx digest must match. These rows do not seed pointer-address witnesses. Unrecognized changes remain unresolved.

Animation descriptor provenance now follows the original segmented
pointers and verifies both complete referenced arrays against their
independently authenticated native digests. Byte-identical array copies
may live at different offsets or in different ROM blocks from the
representative array recipe. The complete descriptor must still match
the native reference and multiple distinct raw descriptors are rejected.
No animation flags, frame count or joint data are changed.

The star environment-map display list also has a scoped 32x64 to 32x32
texture-load correction matching the pinned donor's actual texture size.
The original command layout and dimensions must match before the two
height-dependent fields are adjusted; complete native Gfx parity is
required.

The Fast3D converter recognizes the donor's set-first geometry macro when
the original set/clear masks are disjoint. Static texture rectangles are
decoded as a complete three-command sequence, including both legacy
half-command encodings. Outside this sequence the legacy perspective
normalization command keeps its original interpretation. Native parity
is still mandatory.

The texture-rectangle path targets the actual F3DEX_GBI_2E build: X/Y coordinates are expanded into the three native command words. The real donor-header differential fixture exercises both the set-first macro and the rectangle.

The seven reviewed outdoor GeoLayouts with PROPER_TREE_SHADOWS omit
one original baked decal display-list call. The recipe matches only the
named original segmented pointer and layer, removes that exact two-word
command, then verifies every remaining native word and known pointer
association. The raw extent and complete raw digest remain authenticated.
No transformed layout is used as an independent original-address witness.

The eight donor-authored three-command tree wrappers are generated from
their documented pipe-sync, decal combiner and branch structure, with
the original linked subtree target checked exactly. They are counted
separately from ROM-address matches and have zero raw input bytes.
Reviewed burn-smoke fixes preserve the donor's culling, fade and IA
texture conversion; split impact-smoke loads may differ only in the
first tile's T mask. Every candidate still requires full native parity.

Multiple Gfx definitions of one regional name can now bind to the
unique compatible linked reference. The pinned IA text US/CN branch is
explicitly selected when the alternate regions have the same shape.
Each selected declaration gets its own source-slice digest, so staging
leaves every inactive branch unchanged. Full native ROM parity is still
required; unresolved or ambiguous symbols are not silently accepted.

The pinned WF tower-platform and TTM slide-podium model renumberings
are represented by explicit reversible command roles derived from the
named source macros. DDD/JRB whirlpool conditions are similarly mapped
to the donor's act masks. Other object and model commands are unchanged.
All altered original and native fields must match exactly.

The six widescreen menu-button layouts and four runtime tree layouts
have reviewed branch-expansion recipes. Each requires an exact complete
original command sequence (including the original display-list address),
the pinned donor's native role shape, the exact linked symbol inventory,
and full native reference parity. The original ROM sequence is verified
again during installation. No extra native reference bytes are shipped.

### Reviewed script insertions
The Castle interior's common0 segment loads and the US ending's
background node are handled as explicit donor additions at their
original command boundaries. The converter searches the unmodified
original stream, verifies its complete native projection and existing
pointer witnesses, and reconstructs the additional native words.
Public synthetic fixtures test both the raw digest and final native
digest, including rejected tampering. No private input is used by
those regressions.

The wood-course selector display list spans an unusual regional
preprocessor boundary: only EU closes the first declaration and
opens a second. The converter normalizes that exact pinned split
before selecting the US declaration. A public fixture checks both
US and EU output against the original donor using the real C
preprocessor, and staging replaces only the selected US declaration.

Six native intro/menu skip and routing scripts are donor-authored PC
control logic, not retail ROM assets. Their reviewed zero-input
recipes are counted separately, require the exact native reference
and linked symbol shape, and verify their own digest before staging.
The public differential regression compiles the real pinned donor
declarations and headers on host and ARM64 with synthetic targets.

### Reviewed shared trees and HUD state
Four shared tree geometry lists retain the original geometry and move
only the two original setup commands into the donor wrappers. Five HUD
and IA text lists preserve the donor's exact filter, blend, clamp and
texture-scale changes. Original HUD matching is region-offset independent.
The public regression compiles the real donor declarations in legacy and
native GBI modes with synthetic symbols; no ROM or private build is used.

The reviewed actor substitutions preserve the Whomp shadow scale
correction and King Bob-omb eye-switch graph. They authenticate the
old original fields (including the original eye display-list target)
and compare the complete converted layout to the native reference.
Public tests compile the actual donor macro expansions in both branches.

The thirteen additional donor control Gfx recipes cover blinking-eye
setup/geometry routing, widescreen menu button routing, and shadow
state setup. They are generated from reviewed command semantics, not
from retail bytes. Every command and linked pointer offset is checked
against the actual public donor macro expansion. The public regressions
also exercise the rejection of corrupted projected actor scripts.

The optimized shadow cleanup now has a reviewed runtime-quad expansion:
the original five state-restoration commands are authenticated and
retained exactly, and the quad points to the independently reconstructed
vertex_shadow symbol. Three additional donor control lists cover the
screen shading and tree-shadow texture setup. The US cake ending list
uses its reviewed segment address only with independent segment evidence;
a public full-list GBI test checks all 48 quads and 96 linked references.
No ending texture data or other retail asset payload is included in the
public fixture. Real ROM/ELF coverage remains a separate validation.

### Public source-shape census
`python3 -B tools/public_shape_census.py --donor PATH` inventories
every Gfx, GeoLayout and LevelScript declaration recognized in the
pinned public source. The report includes exact parser diagnostics for
unparsed and partially supported conditional branches, and records
fixed-size declaration mismatches. This runs before the cross-compiler
installation in public CI and requires neither ROM nor ELF. It includes
inactive configurations and must not be interpreted as a new linked
ROM coverage percentage or a release clearance.

### Complete standard source parser gate
The four public LevelScript parser exceptions are addressed by the
Goddard head opcode role, a narrowly reviewed ending self-loop pointer
(element 17, with separate native and original word strides), and
explicit expansion of the pinned standard level dispatch macro blocks.
The dispatch expansion includes all 31 per-level wrappers and the
jump table; original/normalized native symbol shapes and the staged
NOBITS reservations are checked using real donor headers in public
host and ARM64 tests. The source census now gates on no unparsed or
partial declarations for this standard donor tree. External RM2C custom
level definitions are not part of the RG DS build and are explicitly
excluded; no ROM/ELF coverage or distribution claim follows from this gate.

### Deferred public reference contracts (in development)
The vertex and pointer-free array exporters now accept
`export-deferred --donor PATH --elf REFERENCE --out CONTRACT`.
Neither mode accepts or reads a ROM. The reference must be a native
link built with the same donor configuration; it is a build-only
intermediate and must never be distributed. The deferred rows contain
only counts, source identities, complete hashes and hashed search
anchors. A named offset is a hint, not proof. At first boot, the
existing preparer locates the exact bytes in the authenticated US
ROM (including MIO0 blocks) and checks the native digest before
publishing caches. Unmatched rows fail closed. The public host and
ARM64 fixtures compile first, then create their synthetic ROM input.
This is a new build-input-independence step, not retail validation
or release clearance. Gfx, script, direct data and skybox topology
still need their equivalent deferred build path.

### ROM-independent skybox topology and public reference link
The format-2 special texture contract reserves 64 *filename* slots
per skybox, without reading the ROM. The first run decodes the original
sky images, deduplicates tiles exactly as before, and saves the local
640-byte index table plus its header to `skybox-map.arm64`. The native
loader checks the complete table before restoring the 80 pointers per
sky. Identical tiles still share their original deduplicated filename
and pointer, so this does not intentionally expand GPU texture use.
The map and base.zip participate in the verified first-boot cache.

`stage_source_only.py --reference --donor PATH --contracts PATH`
stages a fresh patched public donor with the ROM-independent topology
and the public filename map. The explicit `banana-romfree-reference`
target retains source geometry solely to derive native hashes. The
public ARM64 workflow attempts this real link and exports the deferred
vertex/array manifests; its intermediate executable is deleted, never
uploaded or distributed. This is not the device ZIP. Deferred Gfx,
GeoLayout, LevelScript, Animation and other linked-data recipes must
be integrated and validated before producing a complete candidate.

### Deferred command-stream contracts
The public native reference also emits `gfx-us.json` and
`scripts-us.json` without reading a ROM. These contracts bind every
linked pointer expression to the actual native source/ELF, and store
only the canonical digest, word/command roles, reviewed transformation
identities and hashed lookup anchors. Original pointers are never
trusted as native addresses. First boot searches the validated local
ROM and its MIO0 blocks, restores only exact canonical matches, and
checks both original array targets of every deferred Animation
descriptor. The generated-only reviewed control lists retain their
zero-ROM-input path. Unknown or nonmatching commands stop preparation;
a deferred match is not a witness of an original segmented address.
Public synthetic host and ARM64 tests create the native reference and
all manifests before constructing the test ROM. This is not a new
retail reconstruction census, and actual first-boot scan time has not
yet been measured on the RG DS Plus.

### First-boot loading screen
The launcher can use the standalone `prepare-loading` ARM64 helper.
It runs the local Python preparer, forwards its complete log, and
opens a small SDL2 loading screen only when a genuine cache miss
produces a preparation-stage event. The nine segments identify
completed/active stages, not a fabricated time percentage. It uses
an original small geometric installer font, not extracted artwork.
On a valid cache hit it never opens SDL. On success or failure it
releases the display before the launcher can start the main ELF.
If SDL cannot acquire the display, preparation continues with logs.
`BANANA_LOADING=0` explicitly bypasses the helper for troubleshooting.
Physical KMSDRM handoff on both BananaOS versions still needs testing.
The helper is optional for older candidates and can be included in
a locally built candidate with `package_candidate.py --loading PATH`.

### US text reservations from public native inputs
The direct exporter can derive deferred contracts for the linked
US dialogue text, course/act names and extra encoded-text arrays.
It uses only the reference ELF; no source payload is serialized.
The pinned public US dialogue header differs from the upstream US
header in a single reviewed letter in DIALOG_161. The build's actual
text converter independently encodes the corrected and original
variants, verifies the exact native object and emits a one-byte
transformation plus complete hashes. The same exact local ROM
lookup validates all other selected text objects. The direct linker
rejects shared, relocated or mismatching object sections.
The rest of the linked-data census still needs review.

### Remaining pointer-free numeric objects
The direct deferred exporter now also identifies the reviewed Goddard
animation/face vertex and face-index arrays, math lookup tables, and
the reviewed US audio tables. Goddard scalar names must have a matching
s16/u16 initializer in the pinned donor's dynlist sources. Each row
retains the native mutability and exact byte extent; the first boot
requires the corresponding big-endian ROM byte digest. No pointer-bearing
DynList or AnimDataInfo descriptor is classified as a scalar array.
The dialog-161 edit is restricted to its reviewed physical line.
This does not yet establish that all retail data can be restored;
the public link and synthetic runtime tests are separate gates.

### Deferred complementary PNG contracts
The public build uses `source_png_rom.py --deferred` to derive
pixel digests and raw lookup hashes from the pinned donor's additional
PNG files without accessing a ROM. These are prospective matches only.
On first boot, exact local ROM matches are reconstructed before checking
the remaining authorized source inputs. Noninvertible or nonmatching
images are explicitly reported, not replaced by blank placeholders or
silently accepted. The normal texture/audio pack remains transactional.
A missing custom image still prevents startup; this does not certify
a ROM-only first boot for custom donor artwork.

### Goddard dynamic command reservations
All nine pinned Goddard DynList declarations are inspected with their
actual native ABI. The reference link must bind every pointer operand
to its named source symbol (or exact small source name literal).
The deferred recipes store only native hashes, structural fixup
indices, source identities and hashed raw search anchors. Original
24-byte commands widen to 40-byte native records; the source-only
candidate's pointer-free sections are removed by the existing direct
linker. Startup first authenticates the full local cache, then restores
the native pointer operands from checked fixup tables. Mutable data
remains writable. The face feature is not disabled.
The US dialog correction now uses the reviewed charmap prefix rather
than invoking textconv outside the donor build's preprocessing context.
This does not prove retail ROM matches or release clearance.

### Public residual data and package smoke gate
The source-only linked census now separates exact contract fixup names and
extents, loader span shapes, and complete known SHA-256 digest literals
from remaining native objects and data gaps. These categories are review
evidence, not licensing clearance. Behavior scripts and other unknown
objects remain in the census. The public workflow also exercises the actual
installation archive assembly with the native loading helper, validates
its member inventory, and deletes the non-cleared archive rather than
uploading it. No private CI input or retail assets are used.
For an exact complementary-image preflight on the user's own device or PC,
run `prepare_install.py check-sources --game PATH --rom PATH/baserom.us.z64`.
The deferred search checks the local ROM and lists only the actual remaining
source requirements; no assets or cache are written by this command.

### Local generation of PC diagnostic font and removal of dead Amp data
The source-only staging step removes the exact pinned, explicitly unused
alternate 3D Amp model after checking its Git blob, 24 declaration names
and all tracked references outside that block. The active Amp model and
its display lists remain untouched. Both reference and reservation builds
use the same verified source transformation.
The format-3 complementary-image contract generates the 95 PC crash-screen
glyphs locally from Daniel Hepper's public-domain VGA bitmap font
(`font8x8_basic.h`, blob `125cf165c93f0bcf954d570aa6e3c84d9b6bacf4`).
The 95th slot is a visible question mark. This is an intentional
diagnostic-screen font substitution, not retail font parity; no gameplay,
HUD, title or touch texture is substituted by that generator. Its path
allowlist and RGBA digests are validated, and older format-1/2 contracts
retain their original behavior. The first-boot log distinguishes generated
glyphs from exact ROM-reconstructed images. Other complementary images
still require exact local ROM matches or authorized local inputs.

### Optional source resource liveness gate
Format 4 adds an explicit `excluded_unlinked` inventory for nine
reviewed optional fixed-name resource paths (JP intro, old crash font,
mouse, Puppycam, two rumble textures, two touchscreen textures and a
superseded custom glyph path). Exclusion is not based on guessed
configuration flags: the reference ELF must not contain the extensionless
external-data path in any allocated file-backed section, and the final
reservation ELF and installation profile independently repeat that check.
A known ordinary external-data path witnesses the build mode. Linked
optional textures remain required; the nine active custom HUD glyphs and
the spike shadow texture are never eligible for this exclusion. The
basepack member inventory and first-boot requirements now omit only the
verified unlinked paths. This is a resource liveness gate, not a claim
of full retail reconstruction or public redistribution clearance.

### Independent art for the eleven active port-only additions
The source history identifies the extra nine HUD letters and punctuation
as additions (AloXado320 commit e375d9167ae1229b5a59d65d80234449d84349ca),
the English Rumble Pak card as custom artwork (888d6be9045639e44592947c081c415f5792c456),
and the spike tree shadow as a donor QoL addition (81160ddf7ebdf300463b075b0a58237d030f42e6).
The public workflow explicitly selects `--generated-port-art` for the
format-5 candidate. It tries exact ROM reconstruction first, including
an IA16 alternative for the noninvertible custom shadow. Only those eleven
fixed paths have an independently generated fallback: colored outlined
public-domain VGA glyphs, a new Rumble Pak indicator and an antialiased
eight-point tree shadow. The new artwork is NOT pixel-identical to the
donor and must be visually validated on-device. All 1,267 ordinary
retail texture paths, native draw commands, gameplay and rumble behavior
remain unchanged. No donor PNG is packaged. A strict format-4 export
without this flag retains the original local-source requirement.
The synthetic public gate checks that every active complementary PNG
can be produced even when none of the custom assets exists in the ROM;
it does not prove retail first-boot reconstruction of geometry/audio,
runtime compatibility, fidelity or distribution clearance.

### Offline retail first-boot audit kit (no private build)
The public ARM64 workflow publishes a separate source/metadata-only
`sm64-rom-firstboot-audit-kit`. It contains no ELF, donor PNG, original
ROM, reconstructed assets or caches. On a PC with Python 3, unpack the
kit and run:
```sh
python3 audit_firstboot.py --rom /path/to/baserom.us.z64 --report rom-audit.json
```
Every actual reconstruction family runs independently, retaining the
complete missing-symbol list instead of stopping after the first
failed family. The direct scalar and Goddard searches are both exercised.
The normal HUD/DMA/collision function is shared with the real installer.
The base resource archive is built and checked in a temporary directory,
then removed. The residual linked-data signature pass matches only
informative complete named objects against raw and endian-swapped
local ROM bytes; the public kit contains only hashes. No ROM or asset
bytes are placed in the JSON report, and there is no network access.
A successful reconstruction and no signature hits are evidence for
proceeding to physical validation, not blanket copyright clearance.
The end user's game installation remains ZIP + ROM; this is a
developer diagnostic kit for obtaining real-ROM feedback offline.

