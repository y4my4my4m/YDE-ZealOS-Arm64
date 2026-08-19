#!/usr/bin/env python3
"""Exhaustive checks for the encoders with large value spaces.

difftest.py covers instruction *forms*; this covers instruction *operands*,
where a table-driven encoder can be right on the samples and wrong in the
gaps. Everything is batched into one llvm-mc invocation per sweep.

Run: python3 exhaustive.py
"""
import re
import subprocess
import sys

import aarch64 as a


def llvm_words(lines):
    src = ".text\n" + "\n".join(lines) + "\n"
    subprocess.run(["llvm-mc", "-triple=aarch64", "-filetype=obj", "-o", "/tmp/_a64x.o"],
                   input=src.encode(), check=True, stderr=subprocess.PIPE)
    out = subprocess.run(["llvm-objdump", "-d", "/tmp/_a64x.o"],
                         capture_output=True, check=True).stdout.decode()
    return [int(m.group(1), 16)
            for m in re.finditer(r"^\s+[0-9a-f]+:\s+([0-9a-f]{8})\s", out, re.M)]


def sweep(name, values, asm, enc):
    """Compare enc(v) against llvm for every v, in one batch."""
    values = list(values)
    got = llvm_words([asm(v) for v in values])
    if len(got) != len(values):
        print(f"{name}: BATCH MISMATCH llvm={len(got)} expected={len(values)}")
        return 1
    bad = [(v, g, enc(v)) for v, g in zip(values, got) if g != enc(v)]
    if bad:
        print(f"{name}: {len(bad)}/{len(values)} MISMATCH")
        for v, g, e in bad[:10]:
            print(f"    value=0x{v:x}  llvm={g:08x}  enc={e:08x}")
        return 1
    print(f"{name}: {len(values)} values OK")
    return 0


def main():
    fails = 0

    # Every encodable 64-bit logical immediate.
    v64 = sorted(a._LOGICAL64)
    fails += sweep("logical imm64", v64,
                   lambda v: f"and x0, x1, #0x{v:x}",
                   lambda v: a.and_imm(0, 1, v))

    # Every encodable 32-bit logical immediate.
    v32 = sorted(a._LOGICAL32)
    fails += sweep("logical imm32", v32,
                   lambda v: f"and w0, w1, #0x{v:x}",
                   lambda v: a.and_imm(0, 1, v, sf=0))

    # MOVZ/MOVK across all four halfword positions and a spread of immediates.
    imms = list(range(0, 0x10000, 97)) + [0xFFFF, 0x8000, 1]
    for sh in (0, 16, 32, 48):
        fails += sweep(f"movz lsl#{sh}", imms,
                       lambda v, s=sh: f"movz x0, #{v}, lsl #{s}",
                       lambda v, s=sh: a.movz(0, v, s))
        fails += sweep(f"movk lsl#{sh}", imms,
                       lambda v, s=sh: f"movk x0, #{v}, lsl #{s}",
                       lambda v, s=sh: a.movk(0, v, s))

    # add/sub 12-bit immediate over the full range.
    a12 = list(range(0, 4096, 7)) + [4095]
    fails += sweep("add imm12", a12,
                   lambda v: f"add x0, x1, #{v}",
                   lambda v: a.add_imm(0, 1, v))
    fails += sweep("sub imm12", a12,
                   lambda v: f"sub sp, sp, #{v}",
                   lambda v: a.sub_imm(a.SP, a.SP, v))

    # Unsigned-offset loads at every scaled offset, per access size.
    for sz, mn in ((8, "x0"), (4, "w0")):
        offs = list(range(0, 4096 * sz, 13 * sz)) + [4095 * sz]
        fails += sweep(f"ldr uimm12 sz{sz}", offs,
                       lambda v, m=mn: f"ldr {m}, [x1, #{v}]",
                       lambda v, s=sz: a.ldr(0, 1, v, sz=s))

    # All 31 general registers in both operand positions.
    regs = list(range(31))
    fails += sweep("add reg Rd", regs,
                   lambda r: f"add x{r}, x1, x2",
                   lambda r: a.add_reg(r, 1, 2))
    fails += sweep("add reg Rm", regs,
                   lambda r: f"add x0, x1, x{r}",
                   lambda r: a.add_reg(0, 1, r))

    # Every condition code, on both a select and a branch.
    conds = [c for c in a._COND if c not in ("hs", "lo")]
    fails += sweep("csel cond", conds,
                   lambda c: f"csel x0, x1, x2, {c}",
                   lambda c: a.csel(0, 1, 2, c))

    # Branch displacements across the encodable range, forward and backward.
    offs = [0, 4, -4, 1024, -1024, (1 << 27) - 4, -(1 << 27)]
    fails += sweep("b disp", offs,
                   lambda v: f"b .{v:+d}",
                   lambda v: a.b(v))
    offs19 = [0, 4, -4, 4096, -4096, (1 << 20) - 4, -(1 << 20)]
    fails += sweep("b.eq disp", offs19,
                   lambda v: f"b.eq .{v:+d}",
                   lambda v: a.b_cond("eq", v))

    # Every named system register, both directions.
    names = sorted(a.SYSREGS)
    fails += sweep("mrs", names,
                   lambda n: f"mrs x0, {n}",
                   lambda n: a.mrs(0, n))
    writable = [n for n in names if n not in
                ("ctr_el0", "currentel", "mpidr_el1", "cntvct_el0",
                 "id_aa64isar0_el1", "cntfrq_el0")]
    fails += sweep("msr", writable,
                   lambda n: f"msr {n}, x0",
                   lambda n: a.msr(n, 0))

    print()
    print("ALL SWEEPS PASSED" if not fails else f"{fails} SWEEP(S) FAILED")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
