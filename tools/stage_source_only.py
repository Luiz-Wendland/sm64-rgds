#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a clean source-only SM64 candidate build.

No ROM or derived cache is an input. The remaining unconverted decompilation
tables are still present in source; a successful build is not a release gate.
Only filename C initializers and topology recipes are generated here.
"""
import argparse
import hashlib
import re
import json
from pathlib import Path
import subprocess
import sys

import basepack_rom as base
import stage_geometry as geo
import special_texture_rom as sky
import texture_rom as tex
import vertex_rom as v

def require(ok,message):
    if not ok:raise ValueError(message)

def once(text,old,new):
    require(text.count(old)==1,"pinned Makefile anchor changed: "+old.splitlines()[0])
    return text.replace(old,new,1)

def makefiles(main,split,topology,reference=False):
    skies=sky.validate(topology)
    if topology["format"]==2:
        main=once(main,"BACKEND_LDFLAGS :=\n","BACKEND_LDFLAGS :=\nBACKEND_CFLAGS += -DBANANA_ROM_SKYBOX=1\n")
    skyline="GENERATED_C_FILES += $(addprefix $(BUILD_DIR)/bin/,$(addsuffix _skybox.c,$(notdir $(basename $(wildcard textures/skyboxes/*.png)))))"
    main=once(main,skyline,"GENERATED_C_FILES += $(addprefix $(BUILD_DIR)/bin/,$(addsuffix _skybox.c,"+" ".join(sorted(skies))+"))")
    main=once(main,"$(SOUND_BIN_DIR)/sound_data.o: $(SOUND_FILES)","# Native EXTERNAL_DATA assembly contains filename strings only.\n# Runtime audio is reconstructed from the local ROM; no bank build dependency.")
    cake="$(BUILD_DIR)/levels/ending/cake.inc.c: levels/ending/cake.png\n\t$(call print,Splitting:,$<,$@)\n\t$(V)$(SKYCONV) $(SKYCONV_ARGS) --type cake --split $^ $(BUILD_DIR)/levels/ending"
    split=once(split,cake,"# US cake filename declarations are staged from topology before make.")
    main+=r'''
# This worktree is intentionally staged for source-only ELF compilation.
# Do not invoke the donor's default all/res target in this configuration.
ifneq ($(MAKECMDGOALS),banana-romfree-elf)
  $(error Use the explicit banana-romfree-elf target in a source-only worktree)
endif
ifneq ($(VERSION)$(NOEXTRACT)$(EXTERNAL_DATA)$(BANANA_SECOND)$(BANANA_ROM_TABLES)$(BANANA_ROM_COLLISION)$(BANANA_ROM_VERTICES)$(BANANA_ROM_ARRAYS)$(BANANA_ROM_GFX),us11111111)
  $(error Source-only candidate requires US external data and all reservation groups)
endif
.PHONY: banana-romfree-elf
banana-romfree-elf: $(EXE)
	@echo "PASS: source-only native candidate link (not release clearance)"
'''
    if reference:
        main=main.replace("banana-romfree-elf","banana-romfree-reference")
        main=once(main,"$(BANANA_ROM_COLLISION)$(BANANA_ROM_VERTICES)$(BANANA_ROM_ARRAYS)$(BANANA_ROM_GFX),us11111111",
                  "$(BANANA_ROM_COLLISION),us11111")
        main=once(main,".PHONY: banana-romfree-reference",
                  "ifneq ($(filter 1,$(BANANA_ROM_VERTICES) $(BANANA_ROM_ARRAYS) $(BANANA_ROM_GFX) $(BANANA_ROM_SCRIPTS)),)\n  $(error Reference build must retain native source objects for hashing)\nendif\n.PHONY: banana-romfree-reference")
        main=main.replace("PASS: source-only native candidate link (not release clearance)","PASS: public-input native reference link (NEVER DISTRIBUTE)")
    return main,split

def remove_dead_amp(donor):
    """Exclude only the pinned, documented, never-used alternate Amp model.

    The live Amp ends before the comment. Reject changed source, references
    outside the removed block (except harmless extern declarations), and
    anything other than the exact 24 reviewed declarations.
    """
    rel="actors/amp/model.inc.c"
    path=donor/rel
    raw=path.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    require(blob=="67185c8f2b21d24d15dd5216974f0de3eba60b1a","unused Amp source changed")
    text=raw.decode("utf-8")
    anchor="/**\n * Everything beyond this point is unused, and seems to be an attempt at a 3D modelled"
    require(text.count(anchor)==1,"unused Amp boundary changed")
    live,dead=text.split(anchor,1)
    names=set(re.findall(r"(?m)^UNUSED (?:static )?const (?:Lights1|Vtx|Gfx) (dAmpUnused3D\w+)",dead))
    expected={"dAmpUnused3DLights","dAmpUnused3DModelDl"}|{"dAmpUnused3DVtx%02d"%i for i in range(1,16)}|{"dAmpUnused3DElectricDl%d"%i for i in range(1,8)}
    require(names==expected and not re.search(r"dAmpUnused3D\w+",live),"unexpected alternate Amp declaration inventory")
    grep=subprocess.run(["git","-C",str(donor),"grep","-n","-E","dAmpUnused3D[[:alnum:]_]+","--",".",":!"+rel],
                        text=True,capture_output=True)
    require(grep.returncode in (0,1),"cannot prove unused Amp reference boundary")
    for line in grep.stdout.splitlines():
        source=line.split(":",2)[-1].strip()
        require(re.fullmatch(r"extern (?:const )?(?:Gfx|Vtx|Lights1) (dAmpUnused3D\w+)(?:\[\])?;",source)
                and re.search(r"dAmpUnused3D\w+",source)[0] in expected,
                "unexpected alternate Amp reference: "+line)
    path.write_text(live+"/* Unused alternate Amp geometry omitted in RG DS source-only build. */\n")
    print("PASS: omitted",len(names),"unreferenced alternate Amp declarations; live model retained")


def preflight(donor):
    require(subprocess.check_output(["git","-C",str(donor),"rev-parse","HEAD"],text=True).strip()==v.DONOR,"wrong donor revision")
    require(not (donor/"build").exists(),"source-only staging requires a fresh build tree")
    for p in donor.rglob("*"):
        if not p.is_file() or ".git" in p.relative_to(donor).parts:continue
        require(p.suffix.lower() not in (".z64",".n64",".v64",".arm64",".aifc",".aiff",".m64"),"unexpected ROM or generated asset input: "+p.relative_to(donor).as_posix())
    # A pinned source resource is distinct from an extracted retail PNG.
    rows=base.read_sources()
    expected={r[0] for r in rows}
    observed={p.relative_to(donor).as_posix() for d in ("actors","levels","textures") for p in (donor/d).rglob("*.png")}
    require(observed==expected,"unexpected extracted PNG inventory in clean donor")
    base.verify_public(donor,rows)
    remove_dead_amp(donor)

def stage(donor,contracts):
    preflight(donor)
    topology=json.loads((contracts/"special-us.json").read_text())
    geometry=geo.load_contracts(contracts)
    # Validate topology and Makefile anchors before rewriting any assets.
    make=donor/"Makefile";split=donor/"Makefile.split"
    _,split_new=makefiles(make.read_text(),split.read_text(),topology)
    geo.stage(donor,geometry)
    main,_=makefiles(make.read_text(),split.read_text(),topology)
    build=donor/"build/us_pc"
    tex.stage(tex.read_contract(),build)
    sky.stage(topology,build)
    if topology["format"]==2:sky.runtime_stage(donor)
    make.write_text(main);split.write_text(split_new)
    if (contracts/"direct-us.json").is_file():
        import direct_rom
        direct_rom.stage(donor,v.load(contracts/"direct-us.json"))
    print("PASS: source-only stage; 1267 filename initializers, 10 skybox declarations, cake declarations")

def stage_reference(donor,metadata):
    preflight(donor)
    topology=sky.runtime_contract()
    make=donor/"Makefile";split=donor/"Makefile.split"
    require("BANANA_ROM_TABLES" in make.read_text(),"apply the public RG DS hook first")
    main,split_new=makefiles(make.read_text(),split.read_text(),topology,reference=True)
    metadata.mkdir(parents=True,exist_ok=True)
    contract=metadata/"special-us.json"
    require(not contract.exists(),"reference metadata already exists")
    build=donor/"build/us_pc"
    tex.stage(tex.read_contract(),build)
    sky.stage(topology,build)
    sky.runtime_stage(donor)
    make.write_text(main);split.write_text(split_new)
    with contract.open("x") as f:json.dump(topology,f,sort_keys=True,separators=(",",":"));f.write("\n")
    print("PASS: staged ROM-independent reference inputs (reference ELF is not a release)")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--donor",required=True,type=Path)
    p.add_argument("--contracts",required=True,type=Path)
    p.add_argument("--reference",action="store_true")
    x=p.parse_args()
    try:
        if x.reference:stage_reference(x.donor,x.contracts)
        else:stage(x.donor,x.contracts)
    except (OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as exc:p.exit(1,"Source-only build rejected: "+str(exc)+"\n")
if __name__=="__main__":main()
