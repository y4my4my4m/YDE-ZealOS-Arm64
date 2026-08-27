#!/usr/bin/env python3
"""Name the function containing a runtime address in KernelA64.ZXE.

IET_REL32_EXPORT entries in the patch table carry a symbol name and its offset
from the module base, so sorting them turns a faulting ELR into symbol+offset.
Only exports appear: the answer is the nearest one at or below the address.

Patch entry: U8 etype, U32 value, NUL-terminated name, then per-kind payload
(LoadPass1 in KLoad.ZC). The module base defaults to where ZealBooter places
the kernel on QEMU virt.

Usage: whereis.py 0x4007b3c0 [more addresses]
"""
import os
import struct
import sys

IET_END = 0
IET_REL32_EXPORT = 16
IET_IMM32_EXPORT = 17
IET_REL64_EXPORT = 18
IET_IMM64_EXPORT = 19
IET_ABS_ADDR = 20
IET_CODE_HEAP = 21
IET_ZEROED_CODE_HEAP = 22
IET_DATA_HEAP = 23
IET_ZEROED_DATA_HEAP = 24

#Export-table offsets are module relative, past the 0x20 CZXE header, so the
#symbol base is final_address + 0x20. A raw file offset is VA - 0x400007E0;
#do not mix the two.
DEFAULT_BASE = 0x40000800


def symbols(path):
    d = open(path, 'rb').read()
    patch_off = struct.unpack_from('<q', d, 16)[0]
    out = []
    i = patch_off
    while i < len(d):
        etype = d[i]
        i += 1
        if etype == IET_END:
            break
        val = struct.unpack_from('<I', d, i)[0]
        i += 4
        j = d.index(b'\0', i)
        name = d[i:j].decode('latin1')
        i = j + 1
        if etype in (IET_REL32_EXPORT, IET_REL64_EXPORT):
            out.append((val, name))
        elif etype == IET_ABS_ADDR:
            i += 4 * val
        elif etype in (IET_CODE_HEAP, IET_ZEROED_CODE_HEAP):
            i += 4 + 4 * val
        elif etype in (IET_DATA_HEAP, IET_ZEROED_DATA_HEAP):
            i += 8 + 4 * val
        elif etype in (IET_IMM32_EXPORT, IET_IMM64_EXPORT):
            pass
        else:
            i += 4 * val
    out.sort()
    return out


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, '..', '..', 'build', 'KernelA64.ZXE')
    base = int(os.environ.get('A64_BASE', hex(DEFAULT_BASE)), 0)
    syms = symbols(path)
    for arg in sys.argv[1:]:
        a = int(arg, 0) - base
        best = None
        for off, name in syms:
            if off <= a:
                best = (off, name)
            else:
                break
        if best:
            print('%s  %s +0x%X' % (arg, best[1], a - best[0]))
        else:
            print('%s  below first export (+0x%X)' % (arg, a))


if __name__ == '__main__':
    main()
