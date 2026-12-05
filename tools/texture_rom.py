#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Normal texture paths at build time, pixels from the user's ROM at runtime.

The contract is a projection of the public donor assets.json. No texture
pixels, extracted PNGs or placeholder images are stored in source control.
Skyboxes/cake and audio require separate reviewed recipes. A textures-only
ZIP made here is a diagnostic input, NEVER a complete res/base.zip.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import tempfile
import zipfile
import zlib

from vertex_rom import DONOR, checked_rom, mio0, ROM_SIZE, MAX_BLOCK

DEPTH={"rgba16":16,"ia16":16,"ia8":8,"ia4":4,"ia1":1}
DEFAULT=Path(__file__).with_name("textures-us.json")


def path_ok(path):
    p=PurePosixPath(path)
    if (not re.fullmatch(r"(?:actors|levels|textures)/[A-Za-z0-9_./+-]+\.png",path)
            or ".." in p.parts or str(p)!=path):
        raise ValueError("invalid texture path")
    return p


def validate(data,fixture=False):
    if (not isinstance(data,dict) or set(data)!={"format","donor","source","rows","special"}
            or data["format"]!=1 or data["donor"]!=DONOR or data["source"]!="assets.json"):
        raise ValueError("invalid texture manifest")
    names=set();previous=""
    rows=data["rows"]
    if not isinstance(rows,list) or not 1<=len(rows)<=4096:raise ValueError("invalid texture count")
    for row in rows:
        if not isinstance(row,list) or len(row)!=7:raise ValueError("invalid texture record")
        path,w,h,fmt,block,offset,size=row
        path_ok(path)
        if (path<=previous or fmt not in DEPTH or not path.endswith("."+fmt+".png")
                or any(type(n) is not int for n in (w,h,block,offset,size))
                or not 1<=w<=1024 or not 1<=h<=1024 or not -1<=block<=ROM_SIZE-16
                or size!=(w*h*DEPTH[fmt]+7)//8
                or not 0<=offset<=MAX_BLOCK-size
                or (block==-1 and offset+size>ROM_SIZE)):
            raise ValueError("invalid texture extent")
        previous=path;names.add(path)
    special=data["special"]
    if not isinstance(special,list) or special!=sorted(set(special)):
        raise ValueError("invalid special texture inventory")
    for p in special:
        path_ok(p)
        if p in names or not (p.startswith("textures/skyboxes/") or p=="levels/ending/cake.png"):
            raise ValueError("unrecognized special texture")
    if not fixture and (len(rows)!=1267 or len(special)!=11):
        raise ValueError("pinned US texture inventory changed")
    return rows


def project(assets):
    rows=[];special=[]
    for path,v in sorted(assets.items()):
        if not path.endswith(".png") or "us" not in v[-1]:continue
        if len(v)!=4:
            special.append(path);continue
        w,h,size,pos=v
        pos=pos["us"]
        rows.append([path,w,h,path.split(".")[-2],pos[0] if len(pos)==2 else -1,pos[-1],size])
    data=dict(format=1,donor=DONOR,source="assets.json",rows=rows,special=special)
    validate(data)
    return data


def read_contract(path=DEFAULT):
    data=json.loads(path.read_text())
    validate(data)
    return data


def c_name(path):
    # EXTERNAL_DATA donor rule: zeroterm(path without .png), then
    # hexdump into the C initializer. No PNG or dummy texture needed.
    path_ok(path)
    return "".join("0x%02X," % b for b in path.removesuffix(".png").encode("ascii")+b"\0")+"\n"


def stage(data,build):
    rows=validate(data)
    for path,*_ in rows:
        target=build/(path.removesuffix(".png")+".inc.c")
        target.parent.mkdir(parents=True,exist_ok=True)
        value=c_name(path)
        if target.exists() and target.read_text()!=value:
            raise ValueError("refusing to overwrite different texture input: "+path)
        target.write_text(value)
    print("Generated",len(rows),"real external texture path inputs, no ROM or image content")


def pixels(raw,w,h,fmt):
    count=w*h
    if fmt not in DEPTH or len(raw)!=(count*DEPTH[fmt]+7)//8:
        raise ValueError("texture extent mismatch")
    out=bytearray()
    if fmt=="rgba16":
        for (v,) in struct.iter_unpack(">H",raw):
            # Same floor scaling as donor n64graphics, not bit replication.
            out.extend(((v>>11)*255//31,((v>>6)&31)*255//31,((v>>1)&31)*255//31,255 if v&1 else 0))
    else:
        for i in range(count):
            if fmt=="ia16":grey,alpha=raw[2*i:2*i+2]
            elif fmt=="ia8":grey,alpha=(raw[i]>>4)*17,(raw[i]&15)*17
            elif fmt=="ia4":
                v=(raw[i//2]>>(4 if i%2==0 else 0))&15
                grey,alpha=(v>>1)*36,255 if v&1 else 0
            else:grey=alpha=255 if raw[i//8]&(1<<(7-i%8)) else 0
            out.extend((grey,grey,grey,alpha))
    if len(out)!=count*4:raise ValueError("pixel conversion mismatch")
    return bytes(out)


def png(w,h,rgba):
    if len(rgba)!=w*h*4:raise ValueError("invalid pixel data")
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
    scan=b"".join(b"\0"+rgba[i*w*4:(i+1)*w*4] for i in range(h))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+
            chunk(b"IDAT",zlib.compress(scan,6))+chunk(b"IEND",b""))


def images(data,rom,fixture=False):
    rows=validate(data,fixture=fixture)
    extents={}
    for path,w,h,fmt,block,offset,size in rows:
        if block>=0:extents[block]=max(extents.get(block,0),offset+size)
    blocks={b:mio0(rom,b,size) for b,size in extents.items()}
    blocks[-1]=rom
    for path,w,h,fmt,block,offset,size in rows:
        raw=blocks[block][offset:offset+size]
        yield path,w,h,pixels(raw,w,h,fmt)


def compare(data,rom,donor):
    # Pillow is used ONLY in the developer validation, not first boot.
    from PIL import Image
    count=0
    for path,w,h,rgba in images(data,rom):
        with Image.open(donor/path) as ref:
            if ref.size!=(w,h) or ref.convert("RGBA").tobytes()!=rgba:
                raise ValueError("donor pixel parity failed: "+path)
        count+=1
    return count


def write_texture_members(archive,data,rom):
    # Called by a future complete package preparer after other resource
    # recipes are verified. No implicit audio/skybox placeholders.
    for path,w,h,rgba in images(data,rom):
        archive.writestr("gfx/"+path,png(w,h,rgba),compress_type=zipfile.ZIP_STORED)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    v=sub.add_parser("verify-public-map")
    v.add_argument("--donor",required=True,type=Path)
    s=sub.add_parser("stage")
    s.add_argument("--build",required=True,type=Path)
    c=sub.add_parser("compare-private-pixels")
    c.add_argument("--donor",required=True,type=Path);c.add_argument("--rom",required=True,type=Path)
    a=p.parse_args()
    try:
        data=read_contract()
        if a.mode=="verify-public-map":
            if project(json.loads((a.donor/"assets.json").read_text()))!=data:
                raise ValueError("texture contract differs from pinned donor")
            print("Verified",len(data["rows"]),"ordinary US texture records,",len(data["special"]),"special images excluded")
        elif a.mode=="stage":stage(data,a.build)
        else:print("Verified donor pixel parity:",compare(data,checked_rom(a.rom),a.donor),"normal images")
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:p.exit(1,"Texture contract rejected: "+str(exc)+"\n")


if __name__=="__main__":main()
