/* SPDX-License-Identifier: GPL-3.0-or-later */
SECTIONS {
    .banana_gfx (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE)) {
        __banana_gfx_start = .;
        KEEP(*(.banana_gfx))
        . = ALIGN(CONSTANT(MAXPAGESIZE));
        __banana_gfx_end = .;
    }
}
INSERT AFTER .bss;
