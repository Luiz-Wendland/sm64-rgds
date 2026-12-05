#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deferred, content-authenticated raw asset lookup.

Build-time input is native source/ELF only. A recipe contains sizes,
hashes and a reviewed transform name, never a raw asset or ROM offset.
The first boot locates exact candidate bytes in the user's ROM.
"""
from collections import defaultdict
from functools import lru_cache
import hashlib
import re
import json
import os
from contextlib import contextmanager
from pathlib import Path
import time
import tempfile
from anchor_scan import Search

DEFERRED=-2
HEX=re.compile(r"[0-9a-f]{64}")
MAX_DECODED=128*1024*1024
INDEX_NAME="rom-offsets-us.json"
MAX_INDEX_BYTES=4*1024*1024
MAX_INDEX_ROWS=25000
_ACTIVE=None

def row_key(row):
    # Entire validated recipe identity, not only a symbol name. The index
    # contains locations and transform names, never asset bytes.
    return sha(json.dumps(row,sort_keys=True,separators=(",",":")).encode())

def validate_index(value,rom_sha):
    if not isinstance(value,dict) or set(value)!={"format","rom_sha256","rows"} or value["format"]!=1 or value["rom_sha256"]!=rom_sha:
        raise ValueError("offset index belongs to a different ROM or format")
    rows=value["rows"]
    if not isinstance(rows,dict) or len(rows)>MAX_INDEX_ROWS:raise ValueError("invalid offset index size")
    for key,entry in rows.items():
        if not isinstance(key,str) or not HEX.fullmatch(key) or not isinstance(entry,list) or len(entry)!=3:
            raise ValueError("invalid offset index entry")
        block,off,kind=entry
        if (type(block) is not int or not -1<=block<8*1024*1024 or type(off) is not int or
            not 0<=off<16*1024*1024 or (kind is not None and (not isinstance(kind,str) or not 1<=len(kind)<=80))):
            raise ValueError("invalid offset index location")
    return rows

def read_index(path,rom_sha):
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=MAX_INDEX_BYTES:
        raise ValueError("unsafe or oversized offset index")
    return validate_index(json.loads(path.read_text(encoding="utf-8")),rom_sha)

class Session:
    def __init__(self,rom,index_path,capture,progress,checkpoint=False):
        self.rom=rom;self.rom_sha=sha(rom);self.decoded={-1:rom};self.capture=capture;self.progress=progress
        self.decoded_bytes=len(rom);self.complete=False;self.extras={};self.bad_blocks=set()
        self.phase_total=0;self.progress_base=0
        self.hints={};self.found={};self.index_hits=0;self.scan_windows=0
        if index_path is not None and (index_path.exists() or index_path.is_symlink()):
            try:self.hints=read_index(index_path,self.rom_sha)
            except (ValueError,OSError,TypeError,KeyError) as exc:
                print("BANANA-ROM: ignoring offset index:",str(exc)[:180],flush=True)
        self.checkpoint_path=index_path if capture and checkpoint else None
        self.checkpoint_at=time.monotonic();self.checkpoint_count=0
        self.persisted=self.hints
    def candidate(self,row):
        return self.hints.get(row_key(row)) if self.hints else None
    def record(self,row,block,off,kind):
        if self.capture:
            key=row_key(row)
            if len(self.found)>=MAX_INDEX_ROWS and key not in self.found:
                raise ValueError("offset index row limit exceeded")
            self.found[key]=[block,off,kind]
            if self.checkpoint_path is not None and len(self.found)-self.checkpoint_count>=512:
                self.checkpoint()
    def index_payload(self,rows=None):
        value=dict(format=1,rom_sha256=self.rom_sha,rows=self.found if rows is None else rows)
        validate_index(value,self.rom_sha)
        payload=(json.dumps(value,sort_keys=True,separators=(",",":"))+"\n").encode()
        if len(payload)>MAX_INDEX_BYTES:raise ValueError("offset index too large")
        return payload
    def write_index(self,path):
        # Exclusive creation also works on FAT/exFAT SD cards. A partial
        # index from power loss is rejected on load; no asset cache depends on it.
        payload=self.index_payload()
        with path.open("xb") as f:
            try:
                f.write(payload);f.flush();os.fsync(f.fileno())
            except OSError:
                f.close();path.unlink(missing_ok=True);raise
    def refresh_index(self,path):
        """Refresh only from a successful, fully authenticated capture.

        Never retain unverified/stale rows from a previous build. Publish
        atomically in the same directory so interrupted writes cannot destroy
        a valid index; the index remains an optional performance hint.
        """
        if not self.capture:raise ValueError("offset index refresh requires capture")
        return self.replace_index(path,self.found)
    def replace_index(self,path,rows):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("unsafe offset index destination")
        if self.persisted==rows and path.is_file():
            return False
        payload=self.index_payload(rows)
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix=".rom-offsets-",delete=False) as f:
                tmp=Path(f.name)
                f.write(payload);f.flush();os.fsync(f.fileno())
            if path.is_symlink():raise ValueError("unsafe offset index destination")
            os.replace(tmp,path)
            self.persisted=dict(rows)
            return True
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
    def checkpoint(self,force=False):
        """Save only location hints; never mark an incomplete cache ready.
        Existing hints remain untrusted and every future match is checked.
        """
        if self.checkpoint_path is None or not self.found:return
        now=time.monotonic()
        if not force and now-self.checkpoint_at<15:return
        self.checkpoint_at=now;self.checkpoint_count=len(self.found)
        merged=dict(self.found)
        # Keep earlier hints for stages not reached yet; prefer fresh matches.
        for key,entry in self.hints.items():
            if len(merged)>=MAX_INDEX_ROWS:break
            merged.setdefault(key,entry)
        try:
            if self.replace_index(self.checkpoint_path,merged):
                print("BANANA-ROM: checkpoint de offsets",len(merged),flush=True)
        except (OSError,ValueError) as exc:
            print("BANANA-ROM: optional offset checkpoint not saved:",str(exc)[:180],flush=True)
    def stats(self):
        return dict(index_hits=self.index_hits,scan_windows=self.scan_windows,recorded=len(self.found),
                    decoded_blocks=len(self.decoded)-1,decoded_bytes=self.decoded_bytes,
                    invalid_blocks=len(self.bad_blocks))

@contextmanager
def session(rom,index_path=None,*,capture=False,progress=False,checkpoint=False):
    global _ACTIVE
    prev=_ACTIVE
    s=Session(rom,index_path,capture,progress,checkpoint);_ACTIVE=s
    try:yield s
    except BaseException:
        s.checkpoint(force=True)
        raise
    finally:_ACTIVE=prev

def current(rom):
    return _ACTIVE if _ACTIVE is not None and _ACTIVE.rom is rom else None

def cached_image(rom,block):
    s=current(rom)
    return s.decoded.get(block) if s is not None else None

def block_image(rom,block):
    """Decode only the requested block for location hints; never trust its contents."""
    if block==-1:return rom
    s=current(rom)
    if s is None:return images(rom).get(block)
    if block in s.decoded:return s.decoded[block]
    if block in s.bad_blocks:return None
    from vertex_rom import mio0
    try:decoded=mio0(rom,block)
    except ValueError:
        # Multiple stale hints can reference the same invalid location.
        # A failed decoder need never run twice on an immutable ROM.
        s.bad_blocks.add(block)
        return None
    if s.decoded_bytes+len(decoded)>MAX_DECODED:
        raise ValueError("deferred decoded ROM limit exceeded")
    s.decoded[block]=decoded;s.decoded_bytes+=len(decoded)
    return decoded

def detail(kind,done,total):
    if _ACTIVE is not None and _ACTIVE.progress:
        if type(done) is not int or type(total) is not int or not 0<=done<=total:
            raise ValueError("invalid preparation progress")
        print("BANANA-DETAIL:",kind,done,total,flush=True)

def begin_phase(phase,total=0):
    if _ACTIVE is not None:
        _ACTIVE.checkpoint(force=True)
        _ACTIVE.phase_total=total;_ACTIVE.progress_base=0
    print("BANANA-PROGRESS:",phase,flush=True)

class Progress:
    def __init__(self,rom,total):
        self.s=current(rom);self.last=0.0
        self.base=self.s.progress_base if self.s and self.s.phase_total else 0
        self.total=max(self.base+total,self.s.phase_total if self.s else 0)
        self.update(0,force=True)
    def update(self,done,scanned=None,windows=None,force=False):
        if self.s is None or not self.s.progress:return
        now=time.monotonic()
        if not force and now-self.last<0.4:return
        self.last=now
        detail("objects",self.base+done,self.total)
        if scanned is not None:detail("search",scanned,windows)
    def finish(self,done):
        self.update(done,force=True)
        if self.s is not None and self.s.phase_total:self.s.progress_base=self.base+done
        detail("search",0,0)

def scan_total(blocks,size,align):
    return sum(max(0,(len(image)-size)//align+1) for image in blocks.values())

class MissingROMAssets(ValueError):
    """Full unresolved inventory, while retaining concise launcher errors."""
    def __init__(self, label, names, preview=16, *, identities=None):
        self.names=tuple(sorted(names))
        self.identities=identities
        super().__init__("%s (%d): %s"%(label,len(self.names),", ".join(self.names[:preview])))

def sha(data):
    return hashlib.sha256(data).hexdigest()

def recipe(raw,kind=None):
    if not raw:raise ValueError("empty deferred payload")
    size=max(n for n in (1,2,4,8,16) if n<=len(raw))
    # A distinctive aligned window cuts down repeated zero/padding hits.
    offsets=range(0,len(raw)-size+1,size)
    off=max(offsets,key=lambda i:len(set(raw[i:i+size])))
    return dict(anchor_offset=off,anchor_size=size,anchor_sha256=sha(raw[off:off+size]),
                raw_sha256=sha(raw),kind=kind)

def validate(row,extent,kinds):
    if row["block"]!=DEFERRED:
        if "lookup" in row:raise ValueError("lookup on resolved row")
        return False
    items=row.get("lookup")
    if row["offset"]!=0 or not isinstance(items,list) or not 1<=len(items)<=2 or "generated" in row or "transform" in row or "raw_sha256" in row:
        raise ValueError("invalid deferred raw row")
    seen=set()
    for item in items:
        if not isinstance(item,dict) or set(item)!={"anchor_offset","anchor_size","anchor_sha256","raw_sha256","kind"}:
            raise ValueError("invalid deferred lookup fields")
        off,n=item["anchor_offset"],item["anchor_size"]
        if type(off) is not int or type(n) is not int or n not in (1,2,4,8,16) or not 0<=off<=extent-n or item["kind"] not in kinds:
            raise ValueError("invalid deferred lookup extent/transform")
        if any(not isinstance(item[k],str) or not HEX.fullmatch(item[k]) for k in ("anchor_sha256","raw_sha256")) or item["kind"] in seen:
            raise ValueError("invalid deferred lookup digest/duplicate")
        seen.add(item["kind"])
    return True

def discover(rom):
    # Preserve historical candidate ordering even after lazy hint decoding.
    candidates=[];p=rom.find(b"MIO0")
    while p>=0:
        candidates.append(p)
        if len(candidates)>4096:raise ValueError("too many compressed candidates")
        p=rom.find(b"MIO0",p+4)
    s=current(rom);out={-1:rom};total=len(rom)
    from vertex_rom import mio0
    detail("segments",0,len(candidates))
    for i,p in enumerate(candidates,1):
        if s is not None:decoded=block_image(rom,p)
        else:
            try:decoded=mio0(rom,p)
            except ValueError:decoded=None
        if decoded is not None:
            total+=len(decoded)
            if total>MAX_DECODED:raise ValueError("deferred decoded ROM limit exceeded")
            out[p]=decoded
        if i==len(candidates) or i%8==0:detail("segments",i,len(candidates))
    detail("segments",0,0)
    return out

@lru_cache(maxsize=1)
def _images(rom):
    return discover(rom)

def images(rom):
    s=current(rom)
    if s is None:return _images(rom)
    if not s.complete:
        s.decoded=discover(rom);s.complete=True
    return s.decoded

def hint(name):
    m=re.search(r"(?:^|_)([0-9A-Fa-f]{8})$",name)
    if not m:return None
    address=int(m[1],16)
    return address&0xffffff if 0<address>>24<32 else None

def resolve(rows,rom,extent,decode,allow_missing=False):
    """Return canonical native bytes keyed by reservation alias.

    Every result requires full original and native digests. A name is
    only an offset hint, never evidence. No guessed or partial result
    is returned. Only the requested anchor digests are indexed.
    """
    pending={r["alias"]:r for r in rows if r["block"]==DEFERRED}
    if not pending:return {}
    done={};s=current(rom);total=len(pending);progress=Progress(rom,total)
    def accept(key,item,block,image,off):
        if key not in pending:return False
        r=pending[key];n=extent(r)
        if off<0 or off+n>len(image):return False
        raw=image[off:off+n]
        if sha(raw)!=item["raw_sha256"]:return False
        try:native=decode(r,raw,item["kind"])
        except (ValueError,TypeError):return False
        if sha(native)!=r["sha256"]:return False
        done[key]=native;del pending[key]
        if s is not None:s.record(r,block,off,item["kind"])
        progress.update(len(done))
        return True
    # Offset metadata is an optimization, never a source of asset bytes.
    # Reuse only a matching recipe and still authenticate both raw/native.
    if s is not None and s.hints:
        for key,r in list(pending.items()):
            entry=s.candidate(r)
            if entry is None:continue
            block,off,kind=entry;image=block_image(rom,block)
            if image is None:continue
            for item in r["lookup"]:
                if item["kind"]==kind and accept(key,item,block,image,off):
                    s.index_hits+=1;break
    if not pending:
        progress.finish(len(done));return done
    blocks=images(rom)
    # Named segment offsets are checked in every decoded block first.
    for key,r in list(pending.items()):
        off=hint(r["name"])
        if off is None:continue
        for item in r["lookup"]:
            if any(accept(key,item,block,image,off) for block,image in blocks.items()):break
    groups=defaultdict(lambda:defaultdict(list))
    for key,r in pending.items():
        for item in r["lookup"]:
            groups[item["anchor_size"]][bytes.fromhex(item["anchor_sha256"])].append((key,item))
    for size,wanted in sorted(groups.items(),reverse=True):
        if not pending:break
        active={key for items in wanted.values() for key,_ in items if key in pending}
        if not active:continue
        print("BANANA-ROM: locating deferred",size,"byte anchors for",len(active),"assets",flush=True)
        windows=scan_total(blocks,size,1)
        progress.update(len(done),0,windows,force=True)
        with Search(wanted,size) as search:
            print("BANANA-ROM: anchor backend",search.backend,flush=True)
            # Raw N64 structures commonly use four-byte alignment. Search
            # that residue first across all images, then the other residues
            # only if needed. Every legal byte position is still visited
            # exactly once in the exhaustive fallback; no digest or extent
            # checks are weakened. Tiny anchors already have a cheap scanner.
            stride=4 if size>=4 else 1
            for residue in range(stride):
                if not active:break
                for block,image in blocks.items():
                    if not active:break
                    if len(image)-residue<size:continue
                    for p,digest in search.scan(image,stride,lambda n:progress.update(len(done),n,windows),residue=residue):
                        for key,item in wanted[digest]:
                            if key in active and accept(key,item,block,image,p-item["anchor_offset"]):
                                active.discard(key)
                        if not active:break
            scanned=search.scanned
        if s is not None:s.scan_windows+=scanned
        progress.update(len(done),scanned,windows,force=True)
    progress.finish(len(done))
    if pending and not allow_missing:
        names=sorted(r["name"] for r in pending.values())
        raise MissingROMAssets("deferred ROM match missing",names)
    return done
