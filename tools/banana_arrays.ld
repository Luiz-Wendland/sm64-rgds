/* SPDX-License-Identifier: GPL-3.0-or-later */
SECTIONS {
    .banana_arrays (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE)) {
        __banana_arrays_start = .;
        KEEP(*(.banana_arrays))
        . = ALIGN(CONSTANT(MAXPAGESIZE));
        __banana_arrays_end = .;
    }
}
INSERT AFTER .bss;
