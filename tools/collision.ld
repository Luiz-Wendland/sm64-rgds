/* SPDX-License-Identifier: GPL-3.0-or-later */
SECTIONS
{
    .banana_collision (NOLOAD) : ALIGN(CONSTANT(MAXPAGESIZE))
    {
        __banana_collision_start = .;
        KEEP(*(.banana_collision.*))
        . = ALIGN(CONSTANT(MAXPAGESIZE));
        __banana_collision_end = .;
    }
}
INSERT AFTER .bss;
