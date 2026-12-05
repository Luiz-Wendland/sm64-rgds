#!/usr/bin/env python3
"""Synthetic AArch64 ABI fixtures, no ROM or SDK download."""
from pathlib import Path
import subprocess
import sys
import tempfile
import os
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
import audit_target_abi as a
cc=os.environ.get("TEST_CC","aarch64-linux-gnu-gcc")
with tempfile.TemporaryDirectory() as td:
    t=Path(td);root=t/"rootfs";lib=root/"usr/lib";lib.mkdir(parents=True)
    (root/"lib").symlink_to("/usr/lib")
    code=t/"lib.c";code.write_text("int fixture(void){return 1;}\n")
    script=t/"versions.map";script.write_text("FIXTURE_2 { global: fixture; local: *; };\n")
    provider=lib/"libfixture.so.1"
    def build_provider():
        subprocess.run([cc,"-shared","-fPIC","-nostdlib",str(code),
            "-Wl,-soname,libfixture.so.1","-Wl,--version-script="+str(script),"-o",str(provider)],check=True)
    build_provider()
    consumer=t/"consumer.c";consumer.write_text("extern int fixture(void); int use_fixture(void){return fixture();}\n")
    so=t/"consumer.so"
    subprocess.run([cc,"-shared","-fPIC","-nostdlib",str(consumer),str(provider),"-o",str(so)],check=True)
    req=a.audit([so])
    assert req["status"]=="requirements-only"
    assert req["binaries"]["consumer.so"]["requires"]=={"libfixture.so.1":["FIXTURE_2"]}
    assert a.audit([so],root)["status"]=="static-pass"
    script.write_text("FIXTURE_1 { global: fixture; local: *; };\n")
    build_provider()
    fail=a.audit([so],root)
    assert fail["status"]=="static-fail"
    assert any(x["reason"]=="missing symbol versions" and x["versions"]==["FIXTURE_2"] for x in fail["comparison"]["issues"])
    provider.unlink()
    assert any(x["reason"]=="missing library" for x in a.audit([so],root)["comparison"]["issues"])
    (lib/"loop").symlink_to("loop")
    try:a.resolve_inside(root,lib/"loop")
    except ValueError:pass
    else:raise AssertionError("rootfs link loop accepted")
    (lib/"escape").symlink_to("../../../../outside")
    try:a.resolve_inside(root,lib/"escape")
    except ValueError:pass
    else:raise AssertionError("rootfs escape accepted")
print("PASS: ARM64 ELF requirements, actual versioned DSOs, missing versions/dependencies and rooted symlinks")
