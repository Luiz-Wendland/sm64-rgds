#!/usr/bin/env python3
"""Check source-only Makefile transformations against the exact public donor."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from stage_source_only import *
donor=Path(sys.argv[1])
preflight(donor)
topology={"format":1,"donor":v.DONOR,"skyboxes":{n:[0]*64 for n in sky.SKIES}}
main,split=makefiles((donor/"Makefile").read_text(),(donor/"Makefile.split").read_text(),topology)
assert "banana-romfree-elf: $(EXE)" in main
assert "$(SOUND_BIN_DIR)/sound_data.o: $(SOUND_FILES)" not in main
assert "$(BUILD_DIR)/levels/ending/cake.inc.c: levels/ending/cake.png" not in split
assert all(n in main for n in sky.SKIES)
try:makefiles(main,split,topology)
except ValueError:pass
else:raise AssertionError("double staging accepted")
print("PASS: clean donor census and source-only build rules (no ROM or extracted resources)")
