#!/usr/bin/env python3
from pathlib import Path
import sys,struct
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from source_png_rom import *
for fmt,raw,w in [("rgba16",bytes.fromhex("ffff f800 003f"),3),("ia16",bytes([8,17,90,255]),2),("ia8",bytes([0x12,0xfe]),2),("ia4",bytes([0x13,0x70]),3),("ia1",bytes([0xa0]),3)]:
    rgba=tex.pixels(raw,w,1,fmt)
    assert inverse(w,1,fmt,rgba)==raw
assert inverse(1,1,"rgba16",bytes([3,4,5,255])) is None
raw=bytes.fromhex("ffff f800 003f")
path="textures/fixture/a_custom.rgba16.png"
other="textures/fixture/b_custom.rgba16.png"
source_rows=[[path,"0"*40,100],[other,"1"*40,100]]
rgba=tex.pixels(raw,3,1,"rgba16")
row=match(path,3,1,rgba,{-1:b"prefix"+raw})
data=dict(format=1,donor=v.DONOR,rows=[row],unresolved=[other])
assert row["offset"]==6
assert local_rows(source_rows,data)==[source_rows[1]]
assert list(materialize(data,source_rows,b"prefix"+raw))==[(path,tex.png(3,1,rgba))]
try:list(materialize(data,source_rows,b"prefix"+raw[:-1]+b"\0"))
except ValueError:pass
else:raise AssertionError("corrupt raw image accepted")
try:validate(dict(data,unresolved=[]),source_rows)
except ValueError:pass
else:raise AssertionError("incomplete source census accepted")
assert match(path,3,1,rgba,{-1:b"unrelated"}) is None
print("PASS: exact inverse PNG format, ROM-derived pixel parity, and missing local source census")


# Deferred public-source image recipes store only hashes. Searchable
# images absent from the original ROM remain explicit local requirements.
late_row=deferred_row(path,3,1,rgba)
deferred=dict(format=2,donor=v.DONOR,rows=[late_row],unresolved=[other])
assert local_rows(source_rows,deferred)==source_rows
assert resolve_images(deferred,source_rows,b"prefix"+raw)==({path:tex.png(3,1,rgba)},[source_rows[1]])
assert resolve_images(deferred,source_rows,b"unrelated")==({},source_rows)
assert list(materialize(deferred,source_rows,b"prefix"+raw))==[(path,tex.png(3,1,rgba))]
try:list(materialize(deferred,source_rows,b"unrelated"))
except ValueError:pass
else:raise AssertionError("missing deferred image reported as reconstructed")
assert deferred_row(path,1,1,bytes([3,4,5,255])) is None
print("PASS: source-only image digest export; first-boot exact lookup and explicit missing-image fallback")

# Generated debug glyphs are the only deliberate image substitutions.
crash="textures/crash_screen_pc/crash_font_char_pc_custom_01.ia8.png"
fallback="textures/crash_screen_pc/crash_font_char_pc_custom_95.ia8.png"
gameplay="textures/segment2/custom/tex_puppycam_icon.rgba16.png"
sources=[[crash,"2"*40,100],[fallback,"3"*40,100],[gameplay,"4"*40,100]]
generated=[dict(path=p,kind="public-domain-vga8-v1",rgba_sha256=v.sha(crash_rgba(p))) for p in (crash,fallback)]
contract=dict(format=3,donor=v.DONOR,rows=[],unresolved=[gameplay],generated=generated)
assert len(CRASH_GLYPHS)==94*8
assert local_rows(sources,contract)==[sources[-1]]
images,missing=resolve_images(contract,sources,b"unrelated")
assert set(images)=={crash,fallback} and missing==[sources[-1]]
assert len(crash_rgba(crash))==256 and any(crash_rgba(crash))
assert crash_rgba(fallback)==crash_rgba("textures/crash_screen_pc/crash_font_char_pc_custom_31.ia8.png")
assert crash_slot(gameplay) is None
bad=dict(contract,generated=generated+[dict(path=gameplay,kind="public-domain-vga8-v1",rgba_sha256="0"*64)],unresolved=[])
try:validate(bad,sources)
except ValueError:pass
else:raise AssertionError("gameplay image accepted as generated crash glyph")
print("PASS: 8x8 public-domain diagnostic glyph generation, strict path and digest boundaries")

# Format 4: only allowlisted absent fixed paths can be omitted. A linked
# optional texture or any gameplay glyph must remain in the inventory.
unused="textures/touchcontrols/touch_button.rgba16.png"
active="textures/title_screen_bg/title_screen_bg.06648_en_custom.rgba16.png"
hud="textures/segment2/custom/segment2.02600.rgba16.png"
rows4=sorted([[unused,"1"*40,100],[active,"2"*40,100],[hud,"3"*40,100]])
assert optional_exclusions(rows4,[active.removesuffix(".png").encode()+b"\0"])==[unused]
c4=dict(format=4,donor=v.DONOR,rows=[],unresolved=sorted([active,hud]),generated=[],excluded_unlinked=[unused])
assert validate(c4,rows4)==[]
assert local_rows(rows4,c4)==[r for r in rows4 if r[0]!=unused]
assert resolve_images(c4,rows4,b"unrelated")==({},local_rows(rows4,c4))
assert active_rows(rows4,c4)==local_rows(rows4,c4)
try:validate(dict(c4,excluded_unlinked=[hud],unresolved=sorted([active,unused])),rows4)
except ValueError:pass
else:raise AssertionError("active gameplay HUD glyph excluded")
try:validate(dict(c4,unresolved=sorted([active,hud,unused])),rows4)
except ValueError:pass
else:raise AssertionError("overlapping optional and unresolved image accepted")
print("PASS: strict optional PNG exclusion, active source inventory and gameplay path protection")

# Format 5 never changes ordinary retail texture names, and always prefers
# authenticated original RGBA before applying a documented port-only fallback.
import hashlib
art_sources=sorted([[p,"5"*40,100] for p in PORT_ART_PATHS])
art=[port_art_row(p) for p in sorted(PORT_ART_PATHS)]
c5=dict(format=5,donor=v.DONOR,rows=[],unresolved=sorted(PORT_ART_PATHS),
        generated=[],excluded_unlinked=[],port_art=art)
assert validate(c5,art_sources)==[]
assert local_rows(art_sources,c5)==[]
made,missing=resolve_images(c5,art_sources,b"no ROM images in this synthetic fixture")
assert not missing and set(made)==PORT_ART_PATHS
for p in sorted(PORT_ART_PATHS):
    w,h,rgba=port_art(p)
    assert (w,h)==((80,24) if p==RUMBLE_PATH else (16,16))
    assert len(rgba)==w*h*4 and any(rgba[3::4])
    assert made[p]==tex.png(w,h,rgba)
    assert port_art_row(p)["rgba_sha256"]==hashlib.sha256(rgba).hexdigest()
w,h,shadow=spike_art()
assert shadow[3]==255 and shadow[-1]==0 and set(shadow[3::4])<=set(range(0,256,17))
assert len(set(shadow[3::4]))>=3
# Exact ROM match must win over an independent HUD graphic.
p=sorted(HUD_PATHS)[0]
raw5=bytes.fromhex("f801")*256
rgba5=tex.pixels(raw5,16,16,"rgba16")
r5=deferred_row(p,16,16,rgba5)
exact5=dict(c5,rows=[r5],unresolved=sorted(PORT_ART_PATHS-{p}))
matched,missing=resolve_images(exact5,art_sources,b"prefix"+raw5)
assert matched[p]==tex.png(16,16,rgba5) and matched[p]!=made[p] and not missing
# A non-IA8-reversible grayscale reference may still have exact IA16 bytes.
raw16=bytes([8,153])*256
rgba16=tex.pixels(raw16,16,16,"ia16")
shadowrow=deferred_row(SPIKE_PATH,16,16,rgba16,alternate=True)
assert shadowrow["fmt"]=="ia16" and shadowrow["size"]==512
shadow5=dict(c5,rows=[shadowrow],unresolved=sorted(PORT_ART_PATHS-{SPIKE_PATH}))
matched,missing=resolve_images(shadow5,art_sources,b"prefix"+raw16)
assert matched[SPIKE_PATH]==tex.png(16,16,rgba16) and not missing
bad=dict(c5,port_art=art[:-1])
try:validate(bad,art_sources)
except ValueError:pass
else:raise AssertionError("incomplete port-art policy accepted")
print("PASS: all 11 port-only textures generated locally, exact ROM priority, native extents and strict inventory")
