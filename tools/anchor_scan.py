#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional native short SHA-256 window search with a byte-identical fallback."""
import hashlib
import os
from pathlib import Path

_NATIVE=None
_TRIED=False
CHUNK=65536
CAPACITY=1024

def load_native(path):
    import ctypes as C
    lib=C.CDLL(str(path))
    class Hit(C.Structure):
        _fields_=[("pos",C.c_size_t),("id",C.c_uint32)]
    lib.banana_anchor_abi.argtypes=[];lib.banana_anchor_abi.restype=C.c_uint
    if lib.banana_anchor_abi()!=2:raise ValueError("anchor scanner ABI mismatch")
    lib.banana_anchor_create.argtypes=[C.c_char_p,C.c_size_t,C.c_uint,C.c_int]
    lib.banana_anchor_create.restype=C.c_void_p
    lib.banana_anchor_hardware.argtypes=[C.c_void_p];lib.banana_anchor_hardware.restype=C.c_uint
    lib.banana_anchor_free.argtypes=[C.c_void_p];lib.banana_anchor_free.restype=None
    lib.banana_anchor_scan.argtypes=[C.c_void_p,C.c_char_p,C.c_size_t,C.POINTER(C.c_size_t),
        C.c_uint,C.c_uint,C.c_size_t,C.POINTER(Hit),C.c_size_t]
    lib.banana_anchor_scan.restype=C.c_int
    return C,lib,Hit

def get_native():
    global _NATIVE,_TRIED
    if os.environ.get("BANANA_ANCHOR_NATIVE")=="0":return None
    if not _TRIED:
        _TRIED=True
        path=Path(__file__).with_name("anchor-scan.so")
        if path.is_file() and not path.is_symlink():
            try:_NATIVE=load_native(path)
            except (OSError,ImportError,AttributeError,ValueError) as exc:
                print("BANANA-ROM: native scanner unavailable:",str(exc)[:140],flush=True)
    return _NATIVE

class Search:
    def __init__(self,wanted,width,*,native=None,force_portable=False):
        self.wanted=set(wanted)
        if not self.wanted or any(len(x)!=32 for x in self.wanted) or not 1<=width<=32:
            raise ValueError("invalid anchor search")
        self.digests=tuple(sorted(self.wanted));self.width=width;self.scanned=0
        self.native=get_native() if native is None else native
        self.ptr=None;self.backend="python"
        if self.native:
            C,lib,Hit=self.native
            self.ptr=lib.banana_anchor_create(b"".join(self.digests),len(self.digests),width,force_portable)
            if self.ptr:
                self.backend="sha2" if lib.banana_anchor_hardware(self.ptr) else "portable"
                self.hits=(Hit*CAPACITY)()
    def __enter__(self):return self
    def __exit__(self,*args):
        if self.ptr:
            self.native[1].banana_anchor_free(self.ptr);self.ptr=None
    def scan(self,image,align,tick=lambda n:None,*,residue=0):
        """Scan absolute byte positions; no sliced copy of the input image."""
        if (type(image) is not bytes or type(align) is not int or not 1<=align<=32 or
            type(residue) is not int or not 0<=residue<align):
            raise ValueError("invalid search image/stride/residue")
        last=len(image)-self.width;start=residue
        if self.ptr:
            C,lib,_=self.native;cursor=C.c_size_t(start)
            while start<=last:
                n=lib.banana_anchor_scan(self.ptr,image,len(image),C.byref(cursor),align,residue,CHUNK,self.hits,CAPACITY)
                stop=cursor.value
                valid=0<=n<=CAPACITY and start<stop<=last+align and stop%align==residue and stop-start<=CHUNK*align
                found=[]
                if valid:
                    previous=start-align
                    for hit in self.hits[:n]:
                        pos=hit.pos;idx=hit.id
                        if (not previous<pos<stop or pos<start or pos%align!=residue or idx>=len(self.digests)
                            or hashlib.sha256(image[pos:pos+self.width]).digest()!=self.digests[idx]):
                            valid=False;break
                        found.append((pos,self.digests[idx]));previous=pos
                if not valid:
                    print("BANANA-ROM: native scanner cursor/digest check failed; using Python",flush=True)
                    break
                self.scanned+=(stop-start)//align;start=stop;tick(self.scanned)
                yield from found
            if start>last:return
        # Exact reference path; may resume after a rejected native chunk.
        view=memoryview(image);width=self.width
        for pos in range(start,last+1,align):
            self.scanned+=1
            digest=hashlib.sha256(view[pos:pos+width]).digest()
            if digest in self.wanted:yield pos,digest
            if self.scanned%8192==0:tick(self.scanned)
        tick(self.scanned)
