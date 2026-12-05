/* SPDX-License-Identifier: GPL-3.0-or-later */
SECTIONS {
    .banana_scripts (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE)) {
        __banana_scripts_start = .;
        KEEP(*(.banana_scripts))
        . = ALIGN(CONSTANT(MAXPAGESIZE));
        __banana_scripts_end = .;
    }
}
INSERT AFTER .bss;
