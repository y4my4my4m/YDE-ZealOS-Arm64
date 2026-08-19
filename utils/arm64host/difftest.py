#!/usr/bin/env python3
"""Differential test: encoder in aarch64.py vs llvm-mc ground truth.

Each case is a small program (one or more asm lines) plus the words this
encoder should produce for them. The program is assembled with llvm-mc,
disassembled with llvm-objdump, and the resolved words are compared. Branch
cases include their target so llvm resolves the displacement; the expected
word is computed from the known 4-byte layout.

Run: python3 difftest.py    (needs llvm-mc + llvm-objdump on PATH)
"""
import re
import subprocess
import sys

import aarch64 as a

X = {f"x{i}": i for i in range(31)}


def prog(lines, words):
    return (lines, words)


# Each entry: (asm_lines, expected_words). Non-branch entries are single
# instructions; branch entries lay out targets so displacements are known.
CASES = [
    # move wide
    prog(["movz x0, #0x1234"], [a.movz(0, 0x1234)]),
    prog(["movz x5, #0xabcd, lsl #16"], [a.movz(5, 0xABCD, 16)]),
    prog(["movk x0, #0xffff, lsl #48"], [a.movk(0, 0xFFFF, 48)]),
    prog(["movn x9, #0"], [a.movn(9, 0)]),
    prog(["movz w3, #0x7f"], [a.movz(3, 0x7F, 0, sf=0)]),
    # add/sub imm
    prog(["add x0, x1, #1"], [a.add_imm(0, 1, 1)]),
    prog(["sub sp, sp, #16"], [a.sub_imm(a.SP, a.SP, 16)]),
    prog(["add sp, sp, #16"], [a.add_imm(a.SP, a.SP, 16)]),
    prog(["adds x2, x3, #4095"], [a.adds_imm(2, 3, 4095)]),
    prog(["subs x0, x5, #1"], [a.subs_imm(0, 5, 1)]),
    prog(["cmp x7, #10"], [a.cmp_imm(7, 10)]),
    prog(["add x1, x2, #1, lsl #12"], [a.add_imm(1, 2, 1, sh=1)]),
    prog(["add w4, w5, #2"], [a.add_imm(4, 5, 2, sf=0)]),
    # add/sub reg
    prog(["add x0, x1, x2"], [a.add_reg(0, 1, 2)]),
    prog(["sub x3, x4, x5"], [a.sub_reg(3, 4, 5)]),
    prog(["adds x0, x1, x2"], [a.adds_reg(0, 1, 2)]),
    prog(["subs x0, x1, x2"], [a.subs_reg(0, 1, 2)]),
    prog(["cmp x9, x10"], [a.cmp_reg(9, 10)]),
    prog(["neg x0, x1"], [a.neg(0, 1)]),
    prog(["add x0, x1, x2, lsl #3"], [a.add_reg(0, 1, 2, shift=0, imm6=3)]),
    # logical reg
    prog(["and x0, x1, x2"], [a.and_reg(0, 1, 2)]),
    prog(["orr x0, x1, x2"], [a.orr_reg(0, 1, 2)]),
    prog(["eor x0, x1, x2"], [a.eor_reg(0, 1, 2)]),
    prog(["ands x0, x1, x2"], [a.ands_reg(0, 1, 2)]),
    prog(["mov x0, x1"], [a.mov_reg(0, 1)]),
    prog(["mvn x0, x1"], [a.mvn(0, 1)]),
    # mul/div
    prog(["mul x0, x1, x2"], [a.mul(0, 1, 2)]),
    prog(["madd x0, x1, x2, x3"], [a.madd(0, 1, 2, 3)]),
    prog(["msub x0, x1, x2, x3"], [a.msub(0, 1, 2, 3)]),
    prog(["sdiv x0, x1, x2"], [a.sdiv(0, 1, 2)]),
    prog(["udiv x0, x1, x2"], [a.udiv(0, 1, 2)]),
    # variable + immediate shifts
    prog(["lslv x0, x1, x2"], [a.lslv(0, 1, 2)]),
    prog(["lsrv x0, x1, x2"], [a.lsrv(0, 1, 2)]),
    prog(["asrv x0, x1, x2"], [a.asrv(0, 1, 2)]),
    prog(["lsl x0, x1, #4"], [a.lsl_imm(0, 1, 4)]),
    prog(["lsr x0, x1, #4"], [a.lsr_imm(0, 1, 4)]),
    prog(["asr x0, x1, #4"], [a.asr_imm(0, 1, 4)]),
    # cond select/set
    prog(["csel x0, x1, x2, eq"], [a.csel(0, 1, 2, "eq")]),
    prog(["cset x0, ne"], [a.cset(0, "ne")]),
    prog(["cset x3, lt"], [a.cset(3, "lt")]),
    # load/store
    prog(["str x0, [x1]"], [a.str_(0, 1, 0)]),
    prog(["str x0, [x1, #8]"], [a.str_(0, 1, 8)]),
    prog(["ldr x0, [x1, #16]"], [a.ldr(0, 1, 16)]),
    prog(["str w2, [x3, #4]"], [a.str_(2, 3, 4, sz=4)]),
    prog(["ldr w2, [x3, #4]"], [a.ldr(2, 3, 4, sz=4)]),
    prog(["strb w0, [x1, #1]"], [a.str_(0, 1, 1, sz=1)]),
    prog(["ldrb w0, [x1, #1]"], [a.ldr(0, 1, 1, sz=1)]),
    prog(["strh w0, [x1, #2]"], [a.str_(0, 1, 2, sz=2)]),
    prog(["ldrsw x0, [x1, #4]"], [a.ldrsw(0, 1, 4)]),
    prog(["stp x29, x30, [sp]"], [a.stp(29, 30, a.SP, 0)]),
    prog(["stp x29, x30, [sp, #-16]"], [a.stp(29, 30, a.SP, -16)]),
    prog(["ldp x29, x30, [sp, #16]"], [a.ldp(29, 30, a.SP, 16)]),
    # indirect branch / return
    prog(["ret"], [a.ret()]),
    prog(["ret x1"], [a.ret(1)]),
    prog(["br x9"], [a.br(9)]),
    prog(["blr x9"], [a.blr(9)]),
    # system + barriers
    prog(["mrs x9, tpidr_el1"], [a.mrs(9, "tpidr_el1")]),
    prog(["msr tpidr_el1, x9"], [a.msr("tpidr_el1", 9)]),
    prog(["mrs x0, cntvct_el0"], [a.mrs(0, "cntvct_el0")]),
    prog(["msr vbar_el1, x0"], [a.msr("vbar_el1", 0)]),
    prog(["msr ttbr0_el1, x1"], [a.msr("ttbr0_el1", 1)]),
    prog(["msr tcr_el1, x2"], [a.msr("tcr_el1", 2)]),
    prog(["msr mair_el1, x3"], [a.msr("mair_el1", 3)]),
    prog(["msr sctlr_el1, x4"], [a.msr("sctlr_el1", 4)]),
    prog(["nop"], [a.nop()]),
    prog(["dmb ish"], [a.dmb(0xB)]),
    prog(["dsb sy"], [a.dsb(0xF)]),
    prog(["isb"], [a.isb()]),
    # byte reverse
    prog(["rev x0, x1"], [a.rev(0, 1)]),
    prog(["rev w0, w1"], [a.rev(0, 1, sf=0)]),
    prog(["rev16 x0, x1"], [a.rev16(0, 1)]),
    # branches with known layout (target 8 bytes ahead => 2 instrs)
    prog(["b 1f", "nop", "1:", "ret"], [a.b(8), a.nop(), a.ret()]),
    prog(["bl 1f", "nop", "1:", "ret"], [a.bl(8), a.nop(), a.ret()]),
    prog(["b.eq 1f", "nop", "1:", "ret"], [a.b_cond("eq", 8), a.nop(), a.ret()]),
    prog(["b.ne 1f", "nop", "1:", "ret"], [a.b_cond("ne", 8), a.nop(), a.ret()]),
    prog(["cbz x3, 1f", "nop", "1:", "ret"], [a.cbz(3, 8), a.nop(), a.ret()]),
    prog(["cbnz x3, 1f", "nop", "1:", "ret"], [a.cbnz(3, 8), a.nop(), a.ret()]),
    # backward branch: target is the first instr, b at offset 4 => -4
    prog(["1:", "nop", "b 1b", "ret"], [a.nop(), a.b(-4), a.ret()]),
    # adr/adrp (pc-relative; target 8 ahead)
    prog(["adr x0, 1f", "nop", "1:", "ret"], [a.adr(0, 8), a.nop(), a.ret()]),
    # unscaled signed offsets, the form ZealC locals need
    prog(["ldur x0, [x1, #-8]"], [a.ldur(0, 1, -8)]),
    prog(["stur x0, [x1, #-8]"], [a.stur(0, 1, -8)]),
    prog(["ldur w0, [x1, #-4]"], [a.ldur(0, 1, -4, sz=4)]),
    prog(["ldur x0, [x1, #255]"], [a.ldur(0, 1, 255)]),
    prog(["ldur x0, [x1, #-256]"], [a.ldur(0, 1, -256)]),
    prog(["ldursb x0, [x1, #-1]"], [a.ldurs(0, 1, -1, sz=1)]),
    prog(["ldursh x0, [x1, #-2]"], [a.ldurs(0, 1, -2, sz=2)]),
    prog(["ldur d0, [x1, #-8]"], [a.ldur_fp(0, 1, -8)]),
    prog(["stur d0, [x1, #-8]"], [a.stur_fp(0, 1, -8)]),
    prog(["str d1, [x2, #32760]"], [a.str_fp(1, 2, 32760)]),
    prog(["ldr d1, [x2, #32760]"], [a.ldr_fp(1, 2, 32760)]),
    # BIC, CCMP, NEON popcount, LSE atomics
    prog(["bic x0, x1, x2"], [a.bic(0, 1, 2)]),
    prog(["ccmp x1, x2, #0, eq"], [a.ccmp_reg(1, 2, 0, "eq")]),
    prog(["ccmp x1, #5, #0, eq"], [a.ccmp_imm(1, 5, 0, "eq")]),
    prog(["cnt v0.8b, v1.8b"], [a.cnt_8b(0, 1)]),
    prog(["addv b0, v1.8b"], [a.addv_b(0, 1)]),
    prog([".arch armv8.1-a", "ldsetal x0, x1, [x2]"], [a.ldsetal(0, 1, 2)]),
    prog([".arch armv8.1-a", "ldclral x0, x1, [x2]"], [a.ldclral(0, 1, 2)]),
    prog([".arch armv8.1-a", "ldeoral x0, x1, [x2]"], [a.ldeoral(0, 1, 2)]),
    # test-bit branches
    prog(["tbz x3, #5, 1f", "nop", "1:", "ret"], [a.tbz(3, 5, 8), a.nop(), a.ret()]),
    prog(["tbnz x3, #40, 1f", "nop", "1:", "ret"], [a.tbnz(3, 40, 8), a.nop(), a.ret()]),
    # pc-relative literal load (the address-materialisation path)
    # .quad is pool data, not disassembled, so only the two instructions count
    prog(["ldr x0, 1f", "nop", "1:", ".quad 0"], [a.ldr_lit(0, 8), a.nop()]),
    prog(["ldr w0, 1f", "nop", "1:", ".quad 0"], [a.ldr_lit(0, 8, sf=0), a.nop()]),
    # bit ops
    prog(["clz x0, x1"], [a.clz(0, 1)]),
    prog(["rbit x0, x1"], [a.rbit(0, 1)]),
    prog(["clz w0, w1"], [a.clz(0, 1, sf=0)]),
    # logical immediates - the N:immr:imms bitmask encoder
    prog(["and x0, x1, #0xff"], [a.and_imm(0, 1, 0xFF)]),
    prog(["and x0, x1, #1"], [a.and_imm(0, 1, 1)]),
    prog(["orr x0, x1, #0xf000"], [a.orr_imm(0, 1, 0xF000)]),
    prog(["eor x0, x1, #0xffffffff"], [a.eor_imm(0, 1, 0xFFFFFFFF)]),
    prog(["ands x0, x1, #0x8000000000000000"],
         [a.ands_imm(0, 1, 0x8000000000000000)]),
    prog(["and x0, x1, #0x5555555555555555"],
         [a.and_imm(0, 1, 0x5555555555555555)]),
    prog(["and x0, x1, #0xfffffffffffff000"],
         [a.and_imm(0, 1, 0xFFFFFFFFFFFFF000)]),
    prog(["and w0, w1, #0x3f"], [a.and_imm(0, 1, 0x3F, sf=0)]),
    prog(["orr w0, w1, #0x80000000"], [a.orr_imm(0, 1, 0x80000000, sf=0)]),
    # load/store register offset
    prog(["ldr x0, [x1, x2]"], [a.ldr_reg(0, 1, 2)]),
    prog(["ldr x0, [x1, x2, lsl #3]"], [a.ldr_reg(0, 1, 2, shift=3)]),
    prog(["str x0, [x1, x2]"], [a.str_reg(0, 1, 2)]),
    prog(["ldr w0, [x1, w2, uxtw]"], [a.ldr_reg(0, 1, 2, sz=4, option="uxtw")]),
    prog(["ldrb w0, [x1, x2]"], [a.ldr_reg(0, 1, 2, sz=1)]),
    # pre/post-index
    prog(["ldr x0, [x1, #8]!"], [a.ldr_pre(0, 1, 8)]),
    prog(["ldr x0, [x1], #8"], [a.ldr_post(0, 1, 8)]),
    prog(["str x0, [x1, #-8]!"], [a.str_pre(0, 1, -8)]),
    prog(["str x0, [x1], #16"], [a.str_post(0, 1, 16)]),
    # pair pre/post-index - the actual prologue/epilogue forms
    prog(["stp x29, x30, [sp, #-16]!"], [a.stp_pre(29, 30, a.SP, -16)]),
    prog(["ldp x29, x30, [sp], #16"], [a.ldp_post(29, 30, a.SP, 16)]),
    # exclusives and atomics
    prog(["ldxr x0, [x1]"], [a.ldxr(0, 1)]),
    prog(["stxr w2, x0, [x1]"], [a.stxr(2, 0, 1)]),
    prog(["ldaxr x0, [x1]"], [a.ldaxr(0, 1)]),
    prog(["stlxr w2, x0, [x1]"], [a.stlxr(2, 0, 1)]),
    prog(["ldxr w0, [x1]"], [a.ldxr(0, 1, sz=4)]),
    # conditional select variants
    prog(["csinc x0, x1, x2, eq"], [a.csinc(0, 1, 2, "eq")]),
    prog(["csinv x0, x1, x2, ne"], [a.csinv(0, 1, 2, "ne")]),
    prog(["csneg x0, x1, x2, lt"], [a.csneg(0, 1, 2, "lt")]),
    # hints and traps
    prog(["wfi"], [a.wfi()]),
    prog(["wfe"], [a.wfe()]),
    prog(["sev"], [a.sev()]),
    prog(["brk #0"], [a.brk(0)]),
    prog(["brk #0x1234"], [a.brk(0x1234)]),
    # cache and TLB maintenance
    prog(["dc cvau, x0"], [a.dc_cvau(0)]),
    prog(["dc civac, x1"], [a.dc_civac(1)]),
    prog(["ic ivau, x2"], [a.ic_ivau(2)]),
    prog(["ic iallu"], [a.ic_iallu()]),
    prog(["tlbi vmalle1"], [a.tlbi_vmalle1()]),
    prog(["tlbi vmalle1is"], [a.tlbi_vmalle1is()]),
    prog(["tlbi vaae1is, x0"], [a.tlbi_vaae1is(0)]),
    # DAIF immediate mask - the CLI/STI replacement
    prog(["msr daifset, #2"], [a.msr_daifset(2)]),
    prog(["msr daifclr, #2"], [a.msr_daifclr(2)]),
    prog(["msr daifset, #0xf"], [a.msr_daifset(0xF)]),
    # more system registers
    prog(["mrs x0, currentel"], [a.mrs(0, "currentel")]),
    prog(["mrs x0, ctr_el0"], [a.mrs(0, "ctr_el0")]),
    prog(["mrs x0, mpidr_el1"], [a.mrs(0, "mpidr_el1")]),
    prog(["mrs x0, esr_el1"], [a.mrs(0, "esr_el1")]),
    prog(["mrs x0, far_el1"], [a.mrs(0, "far_el1")]),
    prog(["msr elr_el1, x0"], [a.msr("elr_el1", 0)]),
    prog(["msr spsr_el1, x0"], [a.msr("spsr_el1", 0)]),
    prog(["msr sp_el0, x0"], [a.msr("sp_el0", 0)]),
    prog(["mrs x0, cntfrq_el0"], [a.mrs(0, "cntfrq_el0")]),
    prog(["msr cntv_ctl_el0, x0"], [a.msr("cntv_ctl_el0", 0)]),
    prog(["msr cntv_tval_el0, x0"], [a.msr("cntv_tval_el0", 0)]),
    prog(["mrs x0, hcr_el2"], [a.mrs(0, "hcr_el2")]),
    prog(["msr hcr_el2, x0"], [a.msr("hcr_el2", 0)]),
    prog(["msr spsr_el2, x0"], [a.msr("spsr_el2", 0)]),
    prog(["msr elr_el2, x0"], [a.msr("elr_el2", 0)]),
    prog(["msr vbar_el2, x0"], [a.msr("vbar_el2", 0)]),
    # scalar floating point (x87 replacement)
    prog(["fadd d0, d1, d2"], [a.fadd(0, 1, 2)]),
    prog(["fsub d0, d1, d2"], [a.fsub(0, 1, 2)]),
    prog(["fmul d0, d1, d2"], [a.fmul(0, 1, 2)]),
    prog(["fdiv d0, d1, d2"], [a.fdiv(0, 1, 2)]),
    prog(["fadd s0, s1, s2"], [a.fadd(0, 1, 2, ftype=0)]),
    prog(["fcmp d0, d1"], [a.fcmp(0, 1)]),
    prog(["fneg d0, d1"], [a.fneg(0, 1)]),
    prog(["fsqrt d0, d1"], [a.fsqrt(0, 1)]),
    prog(["fmov d0, d1"], [a.fmov_reg(0, 1)]),
    prog(["fmov x0, d1"], [a.fmov_to_gpr(0, 1)]),
    prog(["fmov d0, x1"], [a.fmov_from_gpr(0, 1)]),
    prog(["scvtf d0, x1"], [a.scvtf(0, 1)]),
    prog(["fcvtzs x0, d1"], [a.fcvtzs(0, 1)]),
    prog(["ldr d0, [x1, #8]"], [a.ldr_fp(0, 1, 8)]),
    prog(["str d0, [x1, #16]"], [a.str_fp(0, 1, 16)]),
]


def llvm_words(lines):
    src = ".text\n" + "\n".join(lines) + "\n"
    subprocess.run(["llvm-mc", "-triple=aarch64", "-filetype=obj", "-o", "/tmp/_a64.o"],
                   input=src.encode(), check=True, stderr=subprocess.PIPE)
    out = subprocess.run(["llvm-objdump", "-d", "/tmp/_a64.o"],
                         capture_output=True, check=True).stdout.decode()
    words = []
    for m in re.finditer(r"^\s+[0-9a-f]+:\s+([0-9a-f]{8})\s", out, re.M):
        words.append(int(m.group(1), 16))
    return words


def main():
    npass = nfail = 0
    for lines, expected in CASES:
        try:
            got = llvm_words(lines)
        except subprocess.CalledProcessError as e:
            print(f"FAIL asm  {lines}: {e.stderr.decode().strip()}")
            nfail += 1
            continue
        if got != expected:
            nfail += 1
            print(f"FAIL {lines[0]!r}")
            for i, (g, e) in enumerate(zip(got, expected)):
                mark = "" if g == e else "  <-- mismatch"
                print(f"     [{i}] llvm={g:08x} enc={e:08x}{mark}")
            if len(got) != len(expected):
                print(f"     length: llvm={len(got)} enc={len(expected)}")
        else:
            npass += 1
    print(f"\n{npass} passed, {nfail} failed, {len(CASES)} total")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
