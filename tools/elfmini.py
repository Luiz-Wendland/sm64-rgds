"""elfmini.py: leitor minimo de ELF32/ELF64 (big ou little endian), so o que o port precisa:
secoes, simbolos e relocacoes (REL e RELA). Sem dependencias."""
import struct

SHT_PROGBITS, SHT_SYMTAB, SHT_RELA, SHT_NOBITS, SHT_REL = 1, 2, 4, 8, 9
SHF_WRITE, SHF_ALLOC, SHF_EXEC = 1, 2, 4
SHN_ABS = 0xFFF1


class Section:
    __slots__ = ("idx", "name", "type", "flags", "addr", "off", "size", "link", "info", "alignment", "entsize")


class Elf:
    def __init__(self, path):
        d = open(path, "rb").read()
        if len(d) < 16 or d[:4] != b"\x7fELF" or d[4] not in (1, 2) or d[5] not in (1, 2):
            raise ValueError("ELF invalido: " + str(path))
        self.path = path
        self.data = d
        self.bits = 32 if d[4] == 1 else 64
        self.e = e = ">" if d[5] == 2 else "<"
        if self.bits == 32:
            shoff, = struct.unpack_from(e + "I", d, 0x20)
            shentsize, shnum, shstrndx = struct.unpack_from(e + "HHH", d, 0x2E)
            section_fmt = "IIIIIIIIII"
        else:
            shoff, = struct.unpack_from(e + "Q", d, 0x28)
            shentsize, shnum, shstrndx = struct.unpack_from(e + "HHH", d, 0x3A)
            section_fmt = "IIQQQQIIQQ"
        if shnum and (shentsize < struct.calcsize(e + section_fmt) or
                      shstrndx >= shnum or shoff + shnum * shentsize > len(d)):
            raise ValueError("tabela de secoes ELF invalida: " + str(path))
        if shoff and not shnum:
            raise ValueError("numeracao estendida ELF nao suportada: " + str(path))
        self.sections = []
        for i in range(shnum):
            f = struct.unpack_from(e + section_fmt, d, shoff + i * shentsize)
            s = Section()
            s.idx = i
            s.name = f[0]
            s.type, s.flags, s.addr, s.off, s.size, s.link, s.info, s.alignment, s.entsize = f[1:]
            if s.type != SHT_NOBITS and s.off + s.size > len(d):
                raise ValueError("secao ELF fora do arquivo: " + str(path))
            self.sections.append(s)
        if shnum:
            stroff = self.sections[shstrndx].off
            for s in self.sections:
                s.name = self._cstr(stroff + s.name)
        self._syms = None

    def _cstr(self, off):
        end = self.data.index(b"\0", off)
        return self.data[off:end].decode("latin-1")

    def section_bytes(self, s):
        if s.type == SHT_NOBITS:
            return bytes(s.size)
        return self.data[s.off:s.off + s.size]

    def symbols(self):
        """lista de (nome, valor, tamanho, tipo, bind, shndx)"""
        if self._syms is not None:
            return self._syms
        e, d = self.e, self.data
        out = []
        for s in self.sections:
            if s.type != SHT_SYMTAB:
                continue
            stroff = self.sections[s.link].off
            fmt = "IIIBBH" if self.bits == 32 else "IBBHQQ"
            width = struct.calcsize(e + fmt)
            ent = s.entsize or width
            if ent < width or s.size % ent:
                raise ValueError("tabela de simbolos ELF invalida")
            for k in range(s.size // ent):
                fields = struct.unpack_from(e + fmt, d, s.off + k * ent)
                if self.bits == 32:
                    n, val, size, info, other, shndx = fields
                else:
                    n, info, other, shndx, val, size = fields
                if n == 0:
                    continue
                out.append((self._cstr(stroff + n), val, size, info & 0xF, info >> 4, shndx))
        self._syms = out
        return out

    def relocs_for(self, sec):
        """deslocamentos (dentro da secao `sec`) que tem relocacao"""
        e, d = self.e, self.data
        offs = []
        for s in self.sections:
            if s.type in (SHT_REL, SHT_RELA) and s.info == sec.idx:
                width = (8 if s.type == SHT_REL else 12) if self.bits == 32 else (16 if s.type == SHT_REL else 24)
                ent = s.entsize or width
                if ent < width or s.size % ent:
                    raise ValueError("tabela de relocacoes ELF invalida")
                for k in range(s.size // ent):
                    off, = struct.unpack_from(e + ("I" if self.bits == 32 else "Q"), d, s.off + k * ent)
                    offs.append(off)
        return offs
