#!/usr/bin/env python3
"""ROM-free fixtures for native sequence tables and bounds."""
from pathlib import Path
import struct
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from sequence_rom import *

data=read_contract()
entries=[bytes([i])*17 for i in range(COUNT)]
packed=pack_sequences(entries)
assert len(packed)%64==0 and struct.unpack_from("<HH",packed)==(3,35)
for i,value in enumerate(entries):
    offset,size=struct.unpack_from("<QI",packed,8+i*16)
    assert offset%16==0 and size==32
    assert packed[offset:offset+17]==value
sets=pack_banksets(data["banksets"])
for i,banks in enumerate(data["banksets"]):
    offset,=struct.unpack_from("<H",sets,i*2)
    assert sets[offset:offset+1+len(banks)]==bytes([len(banks),*reversed(banks)])

# Build only a synthetic header and payloads at the public locations.
rom=bytearray(ROM_SIZE)
base=SEQ_BASE
struct.pack_into(">HH",rom,base,3,COUNT)
offset=align(4+COUNT*8,16)
first_len=data["rows"][0][1]-base-offset
struct.pack_into(">II",rom,base+4,offset,first_len)
rom[base+offset:base+offset+first_len]=b"\xa5"*first_len
for i,(_,addr,size) in enumerate(data["rows"],1):
    struct.pack_into(">II",rom,base+4+i*8,addr-base,align(size,16))
    rom[addr:addr+size]=bytes([i])*size
result=rom_sequences(data,rom)
assert len(result)==35 and result[0]==b"\xa5"*first_len
for i,(_,_,size) in enumerate(data["rows"],1):
    assert result[i]==bytes([i])*size
struct.pack_into(">I",rom,base+12,0xffffffff)
try:rom_sequences(data,rom)
except ValueError:pass
else:raise AssertionError("out of bounds sequence accepted")
print("PASS: native sequence and bank-set serialization and retail table validation")
