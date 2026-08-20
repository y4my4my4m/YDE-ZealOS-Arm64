#!/usr/bin/env python3
"""Rank the AArch64 backend's gaps by how often real code hits them.

Every unlowered opcode emits BRK #ic_code and every unhandled operand mode emits
BRK #0xEnn / #0xFnn, so scanning the emitted modules for BRK immediates measures
what is missing without running anything. BRK is 0xD4200000 | imm16 << 5.
"""
import json
import os
import struct
import sys
from collections import Counter

ICS = {int(k): v for k, v in
       json.load(open(os.path.join(os.path.dirname(__file__), 'icnames.json'))).items()}


def code_of(path):
    d = open(path, 'rb').read()
    if len(d) < 32:
        return b''
    _, patch_off, _ = struct.unpack_from('<qqq', d, 8)
    if not 32 <= patch_off <= len(d):
        return b''
    return d[32:patch_off]


def main():
    op = Counter()
    mode = Counter()
    per_file = {}
    total_words = 0
    for path in sys.argv[1:]:
        code = code_of(path)
        total_words += len(code) // 4
        hits = 0
        for i in range(0, len(code) - 3, 4):
            w = struct.unpack_from('<I', code, i)[0]
            if w & 0xFFE0001F == 0xD4200000:
                imm = (w >> 5) & 0xFFFF
                hits += 1
                if imm < 256:
                    op[imm] += 1
                elif 0xC000 <= imm <= 0xC0FF:
                    op[('null-operand', imm & 0xFF)] += 1
                elif 0xD000 <= imm <= 0xD0FF:
                    op[('bad-result-mode', imm & 0xFF)] += 1
                else:
                    mode[imm] += 1
        if hits:
            per_file[os.path.basename(path)] = hits

    print(f"modules {len(sys.argv) - 1}, instructions {total_words}, "
          f"traps {sum(op.values()) + sum(mode.values())}\n")
    print("unlowered opcodes, by frequency:")
    for key, n in op.most_common():
        if isinstance(key, tuple):
            kind, ic = key
            print(f"  {n:7d}  {ic:3d} {ICS.get(ic, '?'):<22} [{kind}]")
        else:
            print(f"  {n:7d}  {key:3d} {ICS.get(key, '?')}")
    if mode:
        print("\nunhandled operand modes:")
        for imm, n in mode.most_common():
            print(f"  {n:7d}  0x{imm:04X}")
    print("\nworst modules:")
    for f, n in sorted(per_file.items(), key=lambda kv: -kv[1])[:12]:
        print(f"  {n:7d}  {f}")


if __name__ == '__main__':
    main()
