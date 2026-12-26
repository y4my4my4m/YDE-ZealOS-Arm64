#!/usr/bin/env python3
"""Static checks over every function in an a64dbg.py core.

Walks each function's control flow from its entry, tracking SP, and reports:

  restore   a callee-saved register popped from a slot it was not saved in
  clobber   a callee-saved register written before it was saved
  join      two paths reaching one instruction with different SP
  pop       RET leaving a different argument count popped than the CHashFun has
  overrun   code reaching past the heap block that holds it
  dead      a scratch register written twice with no read between (--dead)

SP is a constant plus one unknown per call whose target is not a constant; the
callee pops its arguments, so an unknown is solved at the first join or restore
that constrains it. A function with an unsolved unknown at a restore counts as
unverified, not as passing.

  a64check.py DIR [--dead] [--only NAME] [-v]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path = [p for p in sys.path if os.path.abspath(p or '.') != HERE]

import argparse  # noqa: E402
import collections  # noqa: E402
import importlib.util  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402

_s = importlib.util.spec_from_file_location('a64dbg',
                                            os.path.join(HERE, 'a64dbg.py'))
dbg = importlib.util.module_from_spec(_s)
_s.loader.exec_module(dbg)

SP, FP, LR = 31, 29, 30
HEAP_CTRL_SIGNATURE = int.from_bytes(b'HcSV', 'little')
FF_DOT_DOT_DOT = 1 << 14        # CHashClass.flags, U16 at +0x56
CALLEE_SAVED = range(19, 29)
SCRATCH = range(10, 14)


def sx(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


class SPVal:
    """constant + sum of unknown call pops"""
    __slots__ = ('c', 'u')

    def __init__(self, c, u=()):
        self.c, self.u = c, tuple(sorted(u))

    def add(self, n):
        return SPVal(self.c + n, self.u)

    def __eq__(self, o):
        return self.c == o.c and self.u == o.u

    def __repr__(self):
        return '%d%s' % (self.c, ''.join('+u%X' % x for x in self.u))


CHASHFUN_EXE_ADDR = 0x98


class Fun:
    def __init__(self, addr):
        self.addr = addr
        self.pop = None         # bytes above the entry SP at RET
        self.issues = []
        self.unverified = False
        self.end = addr
        self.busy = False
        self.insns = {}
        self.leaders = set()
        self.tables = None


def adr_disp(w):
    return sx((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21)


class Checker:
    def __init__(self, core):
        self.core = core
        self.funs = {}

    def w(self, a):
        return self.core.u32(a)

    def const_lit(self, pc, w):
        return self.core.u64(pc + (sx(w >> 5 & 0x7FFFF, 19) << 2))

    def const_before(self, pc, rn):
        """The constant that the code ending at pc leaves in xn, or None."""
        w = self.w(pc - 4)
        if w & 0x9F00001F == 0x10000000 | rn:
            return pc - 4 + adr_disp(w)
        if self.w(pc - 16) == 0x58000040 | rn:
            return self.const_lit(pc - 16, self.w(pc - 16))
        v = 0
        while w & 0xFF80001F == 0xF2800000 | rn:            # movk
            v |= (w >> 5 & 0xFFFF) << (w >> 21 & 3) * 16
            pc -= 4
            w = self.w(pc - 4)
        if w & 0xFF80001F != 0xD2800000 | rn:               # movz
            return None
        return v | (w >> 5 & 0xFFFF) << (w >> 21 & 3) * 16

    def fun(self, addr):
        f = self.funs.get(addr)
        if f is None:
            f = self.funs[addr] = Fun(addr)
            self.walk(f)
        return f

    def solve(self, sol, a, b):
        """True when a == b holds, binding at most one unknown."""
        a, b = self.sub(sol, a), self.sub(sol, b)
        ua = collections.Counter(a.u)
        ub = collections.Counter(b.u)
        both = ua & ub
        ua, ub = ua - both, ub - both
        if not ua and not ub:
            return a.c == b.c
        if sum(ua.values()) + sum(ub.values()) == 1:
            (x,) = list(ua) or list(ub)
            v = b.c - a.c if ua else a.c - b.c
            if v < 0 or v & 7 or v > 8 * 64:
                return False
            sol[x] = v
            return True
        return None

    def sub(self, sol, a):
        c, u = a.c, []
        for x in a.u:
            if x in sol:
                c += sol[x]
            else:
                u.append(x)
        return SPVal(c, u)

    def walk(self, f):
        f.busy = True
        core = self.core
        seen, sol = {}, {}
        # state: SP, SP at `mov x29,sp`, save slots, constants in registers,
        # SP the enclosing sub-block returns to
        work = [(f.addr, SPVal(0), None, (), (), None)]
        rets = []
        while work:
            pc, sp, fp, saves, consts, sub = work.pop()
            consts = dict(consts)
            saves = dict(saves)
            f.leaders.add(pc)
            while True:
                if pc in seen:
                    old_sp, old_fp = seen[pc]
                    if self.solve(sol, old_sp, sp) is False:
                        f.issues.append(('join', pc, '%r against %r' % (
                            self.sub(sol, old_sp), self.sub(sol, sp))))
                    break
                w = self.w(pc)
                if w is None or len(seen) > 200000:
                    f.issues.append(('walk', pc, 'left RAM'))
                    break
                seen[pc] = (sp, fp)
                f.insns[pc] = w
                f.end = max(f.end, pc + 4)
                nxt = pc + 4
                rd, rn = w & 31, w >> 5 & 31
                for r in self.writes(w):
                    if r not in saves:
                        f.issues.append(('clobber', pc, 'x%d' % r))

                if w & 0xFF8003FF == 0xD10003FF:            # sub sp,sp,#imm
                    sp = sp.add(-(w >> 10 & 0xFFF) << (12 if w >> 22 & 1 else 0))
                elif w & 0xFF8003FF == 0x910003FF:          # add sp,sp,#imm
                    sp = sp.add((w >> 10 & 0xFFF) << (12 if w >> 22 & 1 else 0))
                elif w == 0x910003FD:                       # mov x29,sp
                    fp = sp
                elif w == 0x910003BF:                       # mov sp,x29
                    if fp is None:
                        f.issues.append(('walk', pc, 'SP from an unset x29'))
                        break
                    sp = fp
                elif w & 0xFFE0FFFF == 0xCB2063FF:          # sub sp,sp,xM
                    v = consts.get(w >> 16 & 31)
                    if v is None:
                        f.unverified = True
                        break
                    sp = sp.add(-v)
                elif w & 0xFFE0FFFF == 0x8B2063FF:          # add sp,sp,xM
                    v = consts.get(w >> 16 & 31)
                    if v is None:
                        f.unverified = True
                        break
                    sp = sp.add(v)
                elif w & 0xFF80001F == 0x9100001F:          # add sp,xN,#imm
                    if rn != FP or fp is None:
                        f.unverified = True
                        break
                    sp = fp.add((w >> 10 & 0xFFF) << (12 if w >> 22 & 1 else 0))
                elif w & 0xFFE00FE0 == 0xF8000FE0:          # str xT,[sp,#i]!
                    if rd == 12 and consts.get(12) == pc + 8 \
                            and self.w(pc + 4) & 0xFC000000 == 0x14000000:
                        # IC_SUB_CALL: a block in this frame, back at pc+8
                        t = pc + 4 + (sx(self.w(pc + 4) & 0x3FFFFFF, 26) << 2)
                        f.leaders.update((t, pc + 8))
                        f.insns[pc + 4] = self.w(pc + 4)
                        work.append((t, sp.add(-16), fp, tuple(saves.items()),
                                     (), sp))
                        work.append((pc + 8, sp, fp, tuple(saves.items()), (),
                                     sub))
                        break
                    sp = sp.add(sx(w >> 12 & 0x1FF, 9))
                    if rd in CALLEE_SAVED and rd not in saves:
                        saves[rd] = sp
                elif w & 0xFFE00FE0 == 0xF84007E0:          # ldr xT,[sp],#i
                    self.restore(f, sol, pc, saves, rd, sp)
                    sp = sp.add(sx(w >> 12 & 0x1FF, 9))
                elif w & 0xFFC003E0 == 0xA98003E0:          # stp ..,[sp,#i]!
                    sp = sp.add(sx(w >> 15 & 0x7F, 7) << 3)
                    for r, n in (rd, 0), (w >> 10 & 31, 8):
                        if r in CALLEE_SAVED and r not in saves:
                            saves[r] = sp.add(n)
                elif w & 0xFFC003E0 == 0xA8C003E0:          # ldp ..,[sp],#i
                    self.restore(f, sol, pc, saves, rd, sp)
                    self.restore(f, sol, pc, saves, w >> 10 & 31, sp.add(8))
                    sp = sp.add(sx(w >> 15 & 0x7F, 7) << 3)
                elif w & 0xFC000000 == 0x94000000:          # bl
                    t = pc + (sx(w & 0x3FFFFFF, 26) << 2)
                    n = self.call(t)
                    sp = SPVal(sp.c, sp.u + (pc,)) if n is None else sp.add(n)
                    consts = {}
                elif w & 0xFFFFFC1F == 0xD63F0000:          # blr
                    t = consts.get(rn)
                    n = None
                    e = self.extern_fun(pc, rn)
                    if e:
                        n = self.arg_bytes(e)
                    elif t is not None and core.ok(t):
                        n = self.call(t)
                    sp = SPVal(sp.c, sp.u + (pc,)) if n is None else sp.add(n)
                    consts = {}
                elif w & 0xFFFFFC1F == 0xD65F0000:          # ret
                    rets.append((pc, sp))
                    break
                elif w & 0xFC000000 == 0x14000000:          # b
                    nxt = pc + (sx(w & 0x3FFFFFF, 26) << 2)
                    if self.is_entry(nxt, f):
                        rets.append((pc, None))
                        break
                    f.leaders.add(nxt)
                elif w & 0xFF000010 == 0x54000000 or \
                        w & 0x7E000000 == 0x34000000:       # b.cond, cb(n)z
                    t = pc + (sx(w >> 5 & 0x7FFFF, 19) << 2)
                    f.leaders.add(nxt)
                    work.append((t, sp, fp, tuple(saves.items()),
                                 tuple(consts.items()), sub))
                elif w & 0x7E000000 == 0x36000000:          # tb(n)z
                    t = pc + (sx(w >> 5 & 0x3FFF, 14) << 2)
                    f.leaders.add(nxt)
                    work.append((t, sp, fp, tuple(saves.items()),
                                 tuple(consts.items()), sub))
                elif w & 0xFFFFFC1F == 0xD61F0000:          # br
                    if self.w(pc - 4) == 0xF84107EC and rn == 12:
                        # IC_RET: ldr x12,[sp],#16 / br x12
                        if sub is None:
                            rets.append((pc, sp))
                        elif self.solve(sol, sp, sub) is False:
                            f.issues.append(('sub', pc, 'block entered at %r, '
                                             'leaves %r' % (sub, sp)))
                    elif not self.switch(f, pc, sp, fp, saves, consts, work,
                                         sub):
                        if rn == 16 and consts.get(16):
                            rets.append((pc, None))
                        else:
                            f.unverified = True
                    break
                elif w & 0x3F20001F == 0x0B00001F:          # add/sub xzr,..
                    f.issues.append(('zrsp', pc, 'shifted-register add/sub '
                                     'writes xzr, not sp'))
                elif w & 0xFFE0001F == 0xD4200000:          # brk
                    imm = w >> 5 & 0xFFFF
                    if imm not in (0xA003,):
                        f.issues.append(('brk', pc, '#0x%04X%s' % (
                            imm, dbg.stub_name(imm))))
                    break
                elif w & 0xFF000000 == 0x58000000:          # ldr xT,=lit
                    consts[rd] = self.const_lit(pc, w)
                elif w & 0x9F000000 == 0x10000000:          # adr
                    consts[rd] = pc + adr_disp(w)
                elif w & 0xFF800000 == 0xD2800000:          # movz
                    consts[rd] = (w >> 5 & 0xFFFF) << (w >> 21 & 3) * 16
                elif w & 0xFF800000 == 0xF2800000:          # movk
                    if consts.get(rd) is not None:
                        s = (w >> 21 & 3) * 16
                        consts[rd] = consts[rd] & ~(0xFFFF << s) \
                            | (w >> 5 & 0xFFFF) << s
                elif w & 0xFFE0FFE0 == 0xAA0003E0:          # mov xD,xM
                    consts[rd] = consts.get(w >> 16 & 31)
                elif w & 0xFFE0FC1F == 0xEB00001F:          # cmp xN,xM
                    consts['bound'] = consts.get(w >> 16 & 31)
                elif w & 0xFFC0001F == 0xF9400010 and core.ok(consts.get(rn)):
                    # ldr x16,[xN,#i]: IC_CALL_INDIRECT2 through a global
                    consts[16] = core.u64(consts[rn] + (w >> 10 & 0xFFF) * 8)
                elif not self.no_rd(w):
                    consts.pop(rd, None)
                pc = nxt
        pops = set()
        for pc, sp in rets:
            if sp is None:
                continue
            s = self.sub(sol, sp)
            if not s.u:
                pops.add(s.c)
        if len(pops) == 1:
            f.pop = pops.pop()
        elif pops:
            f.issues.append(('pop', f.addr, 'returns with %s' % sorted(pops)))
        f.busy = False

    def restore(self, f, sol, pc, saves, reg, sp):
        if reg not in CALLEE_SAVED or reg not in saves:
            return
        r = self.solve(sol, saves[reg], sp)
        if r is False:
            f.issues.append(('restore', pc, 'x%d saved at %r, popped at %r' % (
                reg, self.sub(sol, saves[reg]), self.sub(sol, sp))))
        elif r is None:
            f.unverified = True

    @staticmethod
    def writes(w):
        """Callee-saved general registers this instruction writes."""
        op = w >> 25 & 15
        if op & 5 == 4:                                     # loads, stores
            if w >> 26 & 1:
                return ()                                   # FP registers
            if w & 0x3A000000 == 0x28000000:
                rs = (w & 31, w >> 10 & 31) if w >> 22 & 1 else ()
            elif w & 0x3B000000 == 0x18000000:
                rs = (w & 31,)                              # literal
            elif w & 0x3A000000 == 0x38000000:
                rs = (w & 31,) if w >> 22 & 3 else ()
            elif w & 0x3F000000 == 0x08000000:              # exclusive
                rs = (w & 31,) if w >> 22 & 1 else (w >> 16 & 31,)
            else:
                rs = ()
        elif op & 14 == 8 or op & 7 == 5:                   # data processing
            rs = (w & 31,)
        elif w & 0xFFF00000 == 0xD5300000:                  # mrs
            rs = (w & 31,)
        elif w & 0x7F36FC00 == 0x1E260000 or w & 0x7F20FC00 == 0x1E200000 \
                and w >> 16 & 7 in (0, 1, 4, 5, 6):         # fmov, fcvt to xN
            rs = (w & 31,)
        else:
            rs = ()
        return [r for r in rs if r in CALLEE_SAVED]

    @staticmethod
    def no_rd(w):
        """Stores leave the Rt field's register alone."""
        single = w & 0x3A000000 == 0x38000000 and not w >> 22 & 3
        pair = w & 0x3A000000 == 0x28000000 and not w >> 22 & 1
        return single or pair or w & 31 == 31

    def is_entry(self, a, f):
        return a in self.core.funs and a != f.addr

    def call(self, t):
        """Bytes the callee pops, or None when that is not known."""
        if not self.core.ok(t):
            return None
        g = self.funs.get(t)
        if g and g.busy:
            return self.declared(t)
        g = self.fun(t)
        return g.pop if g.pop is not None else self.declared(t)

    def extern_fun(self, pc, rn):
        """The CHashFun of 'xn=&fun->exe_addr; ldr xn,[xn]; blr xn'. Until the
        function is compiled exe_addr is UndefinedExtern, which pops nothing."""
        if self.w(pc - 4) != 0xF9400000 | rn << 5 | rn:
            return None
        e = (self.const_before(pc - 4, rn) or 0) - CHASHFUN_EXE_ADDR
        ty = self.core.u32(e + 0x10) if self.core.ok(e, 0xA8) else 0
        return e if ty & dbg.HTT_FUN else None

    def declared(self, t):
        e = self.core.funs.get(t)
        return self.arg_bytes(e) if e else None

    def arg_bytes(self, e):
        n, flags = self.core.u32(e + 0x88), self.core.u32(e + 0x54) >> 16
        if flags & FF_DOT_DOT_DOT:
            return 0                    # the caller pops
        return 8 * n if n < 64 else None

    def tables(self, f):
        """Every jump table base loaded between f and the next function."""
        out, p = set(), f.addr
        while p == f.addr or p not in self.core.funs and p < f.addr + 0x100000:
            if self.w(p) & 0xFFE0FC00 == 0xB8A07800:
                for q in range(p - 4, p - 28, -4):
                    if self.w(q) & 0x9F000000 == 0x10000000:
                        out.add(q + adr_disp(self.w(q)))
                        break
            p += 4
        return out

    def switch(self, f, pc, sp, fp, saves, consts, work, sub):
        """adr x11,table; ldrsw x12,[x11,x10,lsl #2]; add x12,x11,x12;
        br x12"""
        w = self.w(pc - 8)
        if w & 0xFFE0FC00 != 0xB8A07800:
            return False
        tbl = consts.get(w >> 5 & 31)
        if not self.core.ok(tbl):
            return False
        if f.tables is None:
            f.tables = self.tables(f)
        # switch [] has no bound; its table runs to the next one.
        n, bound = 0, consts.get('bound') or 65536
        while n < min(bound, 65536) and (not n or tbl + 4 * n not in f.tables):
            t = self.core.u32(tbl + 4 * n)
            if t is not None:
                t = tbl + sx(t, 32)
            if t is None or not f.addr <= t < f.addr + 0x100000 or t & 3 \
                    or t >= tbl and tbl > f.addr:
                break
            work.append((t, sp, fp, tuple(saves.items()), (), sub))
            f.leaders.add(t)
            n += 1
        f.end = max(f.end, tbl + 4 * n)
        return n > 0


READ_ALL = ('str', 'stur', 'strb', 'strh', 'sturb', 'sturh', 'stp', 'cmp',
            'cmn', 'tst', 'cbz', 'cbnz', 'tbz', 'tbnz', 'br', 'blr', 'ret',
            'msr', 'b', 'bl', 'brk', 'dmb', 'dsb', 'isb', 'stlr', 'dc', 'ic',
            'tlbi', 'fcmp', 'prfm', 'ccmp', 'nop', 'stlrb', 'stlrh')


def rw(t):
    """(reads, writes) of general registers for one llvm-mc line"""
    m, _, ops = t.partition(' ')
    regs = [(int(x.group(1)), x.start())
            for x in re.finditer(r'\b[xw](\d+)\b', ops)]
    if m in READ_ALL or m.startswith('b.'):
        rd = {r for r, _ in regs}
        wr = set()
    elif m == 'movk' or m.startswith('bf'):
        rd = {r for r, _ in regs}
        wr = {regs[0][0]} if regs else set()
    elif m == 'ldp':
        wr = {r for r, p in regs if p < ops.find('[')}
        rd = {r for r, p in regs if p > ops.find('[')}
    else:
        first = ops.split(',')[0].strip()
        k = re.match(r'^[xw](\d+)$', first)
        wr = {int(k.group(1))} if k else set()
        rd = {r for r, p in regs if p > 0} if k else {r for r, _ in regs}
    b = re.search(r'\[x(\d+)[^]]*\](!|, #)', ops)
    if b:
        wr = wr | {int(b.group(1))}
    return rd, wr


def decode(words):
    words = sorted(set(words))
    enc = {}
    for i in range(0, len(words), 50000):
        part = words[i:i + 50000]
        src = '\n'.join('[%s]' % ','.join(
            '0x%02x' % b for b in struct.pack('<I', w)) for w in part)
        p = subprocess.run(['llvm-mc', '--disassemble', '--triple=aarch64',
                            '--mattr=+v8a', '--show-encoding'], input=src,
                           capture_output=True, text=True)
        for line in p.stdout.splitlines():
            m = re.search(r'^\s*(.*?)\s*// encoding: \[([^\]]+)\]', line)
            if m:
                b = bytes(int(x, 16) for x in m.group(2).split(','))
                enc[struct.unpack('<I', b)[0]] = re.sub(r'\s+', ' ', m.group(1))
    return enc


def shape(t):
    return re.sub(r'#-?(0x)?[0-9a-f]+', '#n', re.sub(r'\b[xw](?!1[0-3]\b)\d+\b',
                                                     'xR', t))


def dead_defs(ck, enc):
    out = []
    for f in ck.funs.values():
        last = {}
        prev = None
        for pc in sorted(f.insns):
            if pc in f.leaders or prev is not None and pc != prev + 4:
                last = {}
            prev = pc
            t = enc.get(f.insns[pc])
            if not t:
                last = {}
                continue
            rd, wr = rw(t)
            for r in rd:
                last.pop(r, None)
            for r in wr:
                if r in SCRATCH and r in last:
                    out.append((f, last[r], pc, r))
                if r in SCRATCH:
                    last[r] = pc
            if t.split(' ')[0] in ('bl', 'blr', 'b', 'br', 'ret') \
                    or t.startswith(('b.', 'cb', 'tb')):
                last = {}
    return out


def block_size(core, a):
    """Payload bytes of the heap object at a, or None. CMemUsed is hc, size."""
    if not core.ok(a - 16, 16):
        return None
    hc, n = core.u64(a - 16), core.u64(a - 8)
    if core.ok(hc, 16) and core.u32(hc + 8) == HEAP_CTRL_SIGNATURE:
        return n - 16
    return None


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dir')
    ap.add_argument('--dead', action='store_true')
    ap.add_argument('--only')
    ap.add_argument('-v', action='store_true')
    a = ap.parse_args()
    core = dbg.Core(a.dir)
    ck = Checker(core)
    sys.setrecursionlimit(20000)
    entries = [x for x in core.funs if x & 3 == 0]
    if a.only:
        entries = [core.by_name[a.only]]
    for x in entries:
        ck.fun(x)
    kinds = collections.defaultdict(list)
    for f in ck.funs.values():
        for k, pc, why in f.issues:
            kinds[k].append((f, pc, why))
        e = core.funs.get(f.addr)
        n = ck.arg_bytes(e) if e else None
        if None not in (n, f.pop) and n != f.pop:
            kinds['pop'].append((f, f.addr, 'pops %d, its CHashFun has %d' % (
                f.pop, n)))
        n = block_size(core, f.addr)
        if n is not None and f.end > f.addr + n:
            kinds['overrun'].append((f, f.end, 'block holds 0x%X bytes, code '
                                     'needs 0x%X' % (n, f.end - f.addr)))
    print('%d functions, %d instructions, %d unverified' % (
        len(ck.funs), sum(len(f.insns) for f in ck.funs.values()),
        sum(f.unverified for f in ck.funs.values())))
    for k, v in sorted(kinds.items()):
        print('%-8s %d' % (k, len(v)))
    for k, v in sorted(kinds.items()):
        for f, pc, why in v if a.v or k != 'brk' else v[:10]:
            print('%-8s 0x%X %-40s %s' % (k, pc, core.sym(pc), why))
    if a.dead:
        enc = decode(w for f in ck.funs.values() for w in f.insns.values())
        groups = collections.defaultdict(list)
        for f, d, r, reg in dead_defs(ck, enc):
            groups[(reg, shape(enc[f.insns[d]]),
                    shape(enc[f.insns[r]]))].append((d, r))
        print('\ndead scratch writes: %d sites, %d shapes' % (
            sum(map(len, groups.values())), len(groups)))
        for (reg, x, y), v in sorted(groups.items(), key=lambda g: -len(g[1])):
            print('%6d  x%d  %-34s then %-34s %s' % (
                len(v), reg, x, y, core.sym(v[0][1])))


if __name__ == '__main__':
    main()
