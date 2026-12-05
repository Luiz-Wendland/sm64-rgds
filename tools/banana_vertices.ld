/* SPDX-License-Identifier: GPL-3.0-or-later */
SECTIONS {
    .banana_vertices (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE)) {
        __banana_vertices_start = .;
        KEEP(*(.banana_vertices))
        . = ALIGN(CONSTANT(MAXPAGESIZE));
        __banana_vertices_end = .;
    }
}
INSERT AFTER .bss;
