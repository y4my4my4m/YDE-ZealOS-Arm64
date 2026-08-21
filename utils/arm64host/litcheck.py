#!/usr/bin/env python3
"""Report branches whose target is an inline 64-bit literal.

A64EmitLit64 emits LDR <lit>,#8 / B #12 / 8 bytes of data. Those 8 bytes are not
instructions, so any branch landing on them is a label address computed against a
layout that is no longer the one emitted. Executing them faults with EC 0.

Usage: litcheck.py <module.ZXE> [more]
"""
import struct
import sys

LDR_LIT_X = 0x58000000          # LDR Xt, #imm19*4
B_IMM     = 0x14000000          # B  #imm26*4
BCOND     = 0x54000000          # B.cond #imm19*4
CB        = 0x34000000          # CBZ/CBNZ #imm19*4
TB        = 0x36000000          # TBZ/TBNZ #imm14*4


def sx(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def scan(path):
    d = open(path, 'rb').read()
    # Code starts after the 32-byte CZXE header; addresses here are file-relative.
    n = (len(d) - 32) // 4
    w = list(struct.unpack_from('<%dI' % n, d, 32))

    lits = set()
    for i in range(n - 3):
        if (w[i] & 0xFF000000) == LDR_LIT_X and ((w[i] >> 5) & 0x7FFFF) == 2 \
           and w[i + 1] == (B_IMM | 3):
            lits.add(i + 2)
            lits.add(i + 3)

    bad = []
    for i in range(n):
        x = w[i]
        if (x & 0xFC000000) == B_IMM:
            t = i + sx(x & 0x3FFFFFF, 26)
        elif (x & 0xFF000010) == BCOND or (x & 0x7E000000) == CB:
            t = i + sx((x >> 5) & 0x7FFFF, 19)
        elif (x & 0x7E000000) == TB:
            t = i + sx((x >> 5) & 0x3FFF, 14)
        else:
            continue
        if t in lits:
            bad.append((i, t))
    return len(lits) // 2, bad


for p in sys.argv[1:]:
    nlit, bad = scan(p)
    print('%s: %d literals, %d branches into one' % (p, nlit, len(bad)))
    for i, t in bad[:20]:
        print('  +0x%X -> +0x%X' % (i * 4 + 32, t * 4 + 32))
