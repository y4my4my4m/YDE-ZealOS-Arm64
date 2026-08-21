#!/usr/bin/env python3
"""Disassemble a run of AArch64 code from KernelA64.ZXE by symbol or address.

Usage: dis.py <symbol|0xaddr> [words]
"""
import os
import subprocess
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from whereis import symbols, DEFAULT_BASE

ZXE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   '../../build/KernelA64.ZXE')
syms = symbols(ZXE)
want = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 32
if want.startswith('0x'):
    addr = int(want, 16)
else:
    hit = [s for s in syms if s[1] == want]
    if not hit:
        raise SystemExit('no symbol ' + want)
    addr = hit[0][0] + DEFAULT_BASE
# CZXE header is 32 bytes and the module base sits 0x20 past the file start.
off = addr - (DEFAULT_BASE - 0x20)
d = open(ZXE, 'rb').read()[off:off + n * 4]
open('/tmp/dis.bin', 'wb').write(d)
out = subprocess.run(['llvm-objdump', '-D', '-b', 'binary', '-m', 'aarch64',
                      '--adjust-vma=%#x' % addr, '/tmp/dis.bin'],
                     capture_output=True, text=True).stdout
for line in out.splitlines():
    if ':\t' in line:
        print(line)
