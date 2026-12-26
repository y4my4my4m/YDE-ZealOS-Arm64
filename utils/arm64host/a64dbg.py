#!/usr/bin/env python3
"""Debugger for the AArch64 guest, symbols included.

Code compiled on the target has no symbols on the host, but the guest holds
them: every CHashFun in a task's hash table carries a name and exe_addr, every
CHashClass a member list. Guest RAM is a host file here, so a stopped guest is
already a core dump and the hash tables are read straight out of it.

  a64dbg.py run DIR [--timeout S] [--break SYM|ADDR] [--watch ADDR] [--hits N]
      Boot the newest ISO and stop at the first synchronous exception, on the
      vector entry, before the fault reporter touches a register. On a timeout
      the guest is stopped where it stands, so a hang yields a core too.
      Leaves ram.bin, regs.json, serial.log and screen.ppm in DIR.
      --nostop leaves exceptions to the guest's own debugger.
      --junk SEED starts with random bytes in RAM, as hardware does.
  a64dbg.py bt DIR                  backtrace with arguments
  a64dbg.py sym DIR ADDR...         address to symbol+offset
  a64dbg.py addr DIR NAME...        symbol to address
  a64dbg.py dis DIR SYM|ADDR [N]    disassemble N words
  a64dbg.py p DIR CLASS ADDR        print a class through its member list
  a64dbg.py x DIR ADDR [N]          N qwords, symbolised
  a64dbg.py hits DIR [DEPTH]        call chain of every --watch/--break hit;
                                    --until VALUE ends a run when the watched
                                    qword takes that value
  a64dbg.py live DIR [N]            backtraces of a run in progress, N samples
  a64dbg.py tasks DIR               every task with its saved backtrace
  a64dbg.py doc DIR [TASK]          text of the document each task prints to
  a64dbg.py do DIR CMD...           input on a live run, each one of: type TEXT,
                                    move X Y, click|press|release [BUTTON],
                                    shot NAME, wait S, exe FILE, or a monitor
                                    command. exe writes a host file over
                                    SCRATCH in the RAM disk and includes it.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '../..'))
# dis.py here shadows the stdlib module that argparse pulls in.
sys.path = [p for p in sys.path if os.path.abspath(p or '.') != HERE]

import argparse  # noqa: E402
import bisect  # noqa: E402
import collections  # noqa: E402
import contextlib  # noqa: E402
import glob  # noqa: E402
import importlib.util  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import mmap  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

_s = importlib.util.spec_from_file_location('whereis',
                                            os.path.join(HERE, 'whereis.py'))
_w = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_w)
symbols, DEFAULT_BASE = _w.symbols, _w.DEFAULT_BASE

RAM_BASE = 0x40000000
RAM_SIZE = 2 << 30
SYS_TASK = 0x40800300		# in SYS_FIXED_AREA
KERNEL = os.path.join(REPO, 'build/KernelA64.ZXE')
FW = os.environ.get('FW', '/usr/share/edk2/aarch64/QEMU_EFI.fd')
FWVARS = os.environ.get('FWVARS', '/usr/share/edk2/aarch64/QEMU_VARS.fd')

HTT_EXPORT_SYS_SYM = 0x1
HTT_GLOBAL_VAR = 0x8
HTT_CLASS = 0x10
HTT_INTERNAL_TYPE = 0x20
HTT_FUN = 0x40
HTF_IMPORT = 0x04000000

# KernelA.HH classes are packed. These are the few needed before the guest's
# own CHashClass entries can describe everything else.
CTASK_SIG = 0x08
CTASK_HASH_TABLE = (
    0x78 + 9 * 8        # up to parent_task, then nine task links
    + 11 * 8            # win_width .. scroll_z
    + 18 * 8            # rip .. r15
    + 4 * 8             # gs, fpu_mmx, swap_counter, draw_it
    + 144 + 32 + 4096   # task_title, task_name, wallpaper_data
    + 8                 # four attr bytes, win_z_num, pad
    + 8                 # stack
    + 4 * 8 + 8 * 8     # except links, rbp, ch, callers[8]
    + 8                 # three flags, pad[5]
    + 10 * 8)           # answer .. last_ode_time


class Stub:
    """GDB remote protocol over QEMU's unix socket."""

    def __init__(self, path):
        for _ in range(100):
            try:
                self.s = socket.socket(socket.AF_UNIX)
                self.s.connect(path)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise SystemExit('no gdbstub at ' + path)
        self.buf = b''
        self.regs = None

    def send(self, pkt):
        d = pkt.encode('latin1')
        self.s.sendall(b'$' + d + b'#%02x' % (sum(d) & 0xFF))

    def recv(self, timeout=None):
        end = None if timeout is None else time.time() + timeout
        while True:
            i = self.buf.find(b'$')
            j = self.buf.find(b'#', i) if i >= 0 else -1
            if j >= 0 and len(self.buf) >= j + 3:
                p = self.buf[i + 1:j]
                self.buf = self.buf[j + 3:]
                self.s.sendall(b'+')
                return p.decode('latin1')
            left = None if end is None else end - time.time()
            if left is not None and left <= 0:
                return None
            self.s.settimeout(left)
            try:
                d = self.s.recv(65536)
            except socket.timeout:
                return None
            if not d:
                raise EOFError('guest exited')
            self.buf += d

    def cmd(self, pkt, timeout=20):
        self.send(pkt)
        return self.recv(timeout)

    def _xml(self, name):
        out, off = '', 0
        while True:
            r = self.cmd('qXfer:features:read:%s:%x,ff0' % (name, off))
            if not r or r[0] not in 'ml':
                return out
            out += r[1:]
            off += len(r) - 1
            if r[0] == 'l':
                return out

    def reg_map(self):
        if self.regs is None:
            self.regs, n = {}, 0
            for f in re.findall(r'href="([^"]+)"', self._xml('target.xml')):
                for tag in re.findall(r'<reg [^>]+>', self._xml(f)):
                    a = dict(re.findall(r'(\w+)="([^"]*)"', tag))
                    n = int(a.get('regnum', n))
                    self.regs[a['name']] = (n, int(a['bitsize']) // 8)
                    n += 1
        return self.regs

    def reg(self, name):
        n, size = self.reg_map()[name]
        r = self.cmd('p%x' % n)
        if not r or r[0] == 'E':
            return None
        return int.from_bytes(bytes.fromhex(r)[:size], 'little')

    def all_regs(self):
        names = ['x%d' % i for i in range(31)] + ['sp', 'pc', 'cpsr']
        m = self.reg_map()
        for want in ('ELR_EL1', 'ESR_EL1', 'FAR_EL1', 'SPSR_EL1', 'TPIDR_EL1',
                     'TPIDR_EL0', 'VBAR_EL1', 'SCTLR_EL1', 'CNTV_CTL_EL0'):
            if want in m:
                names.append(want)
        return {n: self.reg(n) for n in names if n in m}


class Core:
    def __init__(self, d):
        self.dir = d
        global RAM_SIZE
        f = open(os.path.join(d, 'ram.bin'), 'rb')
        RAM_SIZE = os.fstat(f.fileno()).st_size
        self.m = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)
        p = os.path.join(d, 'regs.json')
        self.regs = json.load(open(p)) if os.path.exists(p) else {}
        self.syms, self.funs, self.classes = [], {}, {}
        self.by_name = {}
        self._load()

    def ok(self, a, n=8):
        return a is not None and RAM_BASE <= a <= RAM_BASE + RAM_SIZE - n

    def rd(self, a, n):
        o = a - RAM_BASE
        return self.m[o:o + n]

    def u64(self, a):
        return struct.unpack('<Q', self.rd(a, 8))[0] if self.ok(a) else None

    def i64(self, a):
        return struct.unpack('<q', self.rd(a, 8))[0]

    def u32(self, a):
        return struct.unpack('<I', self.rd(a, 4))[0] if self.ok(a, 4) else None

    def cstr(self, a, n=200):
        if not self.ok(a, 1):
            return None
        s = self.rd(a, min(n, RAM_BASE + RAM_SIZE - a)).split(b'\0', 1)[0]
        return s.decode('latin1')

    def tasks(self):
        """The task ring from TPIDR_EL1, addr and signature checked."""
        out, t = [], self.regs.get('TPIDR_EL1', SYS_TASK)
        while self.ok(t) and t not in out and self.u64(t) == t \
                and self.rd(t + CTASK_SIG, 4) == b'TskS':
            out.append(t)
            t = self.u64(t + 0x80)
        return out

    def _load(self):
        seen, add = set(), []
        for t in self.tasks():
            h = self.u64(t + CTASK_HASH_TABLE)
            while self.ok(h) and h not in seen:
                seen.add(h)
                nxt, mask, _, body = struct.unpack('<4Q', self.rd(h, 32))
                if mask & (mask + 1) or mask > 1 << 24 or not self.ok(body):
                    break
                for b in range(mask + 1):
                    e = self.u64(body + 8 * b)
                    n = 0
                    while self.ok(e, 0xA8) and n < 100000:
                        add.append(e)
                        e, n = self.u64(e), n + 1
                h = nxt
        for e in add:
            ty, name = self.u32(e + 0x10), self.cstr(self.u64(e + 8))
            if not name:
                continue
            if ty & HTT_FUN and not ty & HTF_IMPORT:
                a = self.u64(e + 0x98)
                if self.ok(a):
                    self.funs[a] = e
                    self.syms.append((a, name))
                    self.by_name.setdefault(name, a)
            elif ty & HTT_EXPORT_SYS_SYM:
                a = self.u64(e + 0x40)
                if self.ok(a):
                    self.syms.append((a, name))
                    self.by_name.setdefault(name, a)
            elif ty & HTT_GLOBAL_VAR:
                a = self.u64(e + 0x78)
                if self.ok(a):
                    self.syms.append((a, name))
                    self.by_name.setdefault(name, a)
            elif ty & (HTT_CLASS | HTT_INTERNAL_TYPE):
                self.classes.setdefault(name, e)
        k = os.path.join(self.dir, 'kernel.zxe')
        if os.path.exists(k):
            for off, name in symbols(k):
                self.syms.append((off + DEFAULT_BASE, name))
                self.by_name.setdefault(name, off + DEFAULT_BASE)
        self.syms = sorted(set(self.syms))
        self.keys = [a for a, _ in self.syms]

    def sym(self, a):
        """Nearest symbol at or below a. A distance past 1MB names nothing."""
        i = bisect.bisect_right(self.keys, a) - 1
        if i < 0 or a - self.keys[i] > 1 << 20:
            return '0x%X' % a
        base = self.keys[i]
        # A CHashFun name beats an asm label at the same address.
        names = [n for k, n in self.syms[max(0, i - 4):i + 5] if k == base]
        n = next((n for n in names if self.by_name.get(n) == base
                  and base in self.funs), names[-1])
        off = a - base
        return n + ('+0x%X' % off if off else '')

    def fun_at(self, a):
        i = bisect.bisect_right(self.keys, a) - 1
        while i >= 0 and a - self.keys[i] < 1 << 20:
            if self.keys[i] in self.funs:
                return self.keys[i], self.funs[self.keys[i]]
            i -= 1
        return None, None

    def src(self, e):
        s = self.cstr(self.u64(e + 0x18)) if e else None
        return s[3:] if s and s.startswith('FL:') else (s or '')

    def members(self, e):
        """(name, offset, size, class name, pointer stars, reg) down a class."""
        out, base = [], self.u64(e + 0x70)
        if self.ok(base, 0x80) and self.u64(base + 0x58):
            out += self.members(base)
        m, n = self.u64(e + 0x58), 0
        while self.ok(m, 0x60) and n < 4000:
            c = self.u64(m + 0x30)
            cn = self.cstr(self.u64(c + 8)) if self.ok(c, 0x80) else '?'
            st = self.rd(c + 0x54, 1)[0] if self.ok(c, 0x80) else 0
            out.append((self.cstr(self.u64(m + 0x28)) or '', self.i64(m + 0x50),
                        self.i64(m + 0x58), cn, st,
                        struct.unpack('<b', self.rd(m + 0x4E, 1))[0]))
            m, n = self.u64(m), n + 1
        return out

    def val(self, v):
        """A qword as hex, with the string or symbol it names."""
        s = '0x%X' % v
        if self.ok(v):
            i = bisect.bisect_right(self.keys, v) - 1
            if i >= 0 and v - self.keys[i] < 0x4000:
                return s + ' <' + self.sym(v) + '>'
            t = self.cstr(v, 48)
            if t and len(t) > 2 and all(32 <= ord(c) < 127 for c in t):
                return s + ' "' + t + '"'
        return s

    def resolve(self, a):
        if re.match(r'^0x[0-9a-fA-F]+$', a):
            return int(a, 16)
        m = re.match(r'^(\w+)(?:\+(0x[0-9a-fA-F]+|\d+))?$', a)
        if m and m.group(1) in self.regs:
            v = self.regs[m.group(1)]
        elif m and m.group(1) in self.by_name:
            v = self.by_name[m.group(1)]
        else:
            raise SystemExit('no symbol ' + a)
        return v + int(m.group(2) or '0', 0)


EC = {0x00: 'undefined instruction', 0x07: 'FP/SIMD trap',
      0x0E: 'illegal execution state', 0x21: 'instruction abort',
      0x22: 'PC alignment', 0x25: 'data abort', 0x26: 'SP alignment',
      0x2F: 'SError', 0x3C: 'BRK'}


def stub_name(imm):
    for line in open(os.path.join(HERE, 'stubmap.txt'), errors='ignore'):
        f = line.split(None, 2)
        if len(f) >= 3 and re.match(r'^[0-9A-Fa-f]{4}$', f[0]) \
                and int(f[0], 16) == imm:
            return ' ' + f[1] + ' ' + f[2].strip()
    if imm & 0xF000 == 0xC000:
        return ' null operand, IC opcode 0x%X' % (imm & 0xFFF)
    if imm & 0xF000 == 0xD000:
        return ' unlowered store, IC opcode 0x%X' % (imm & 0xFFF)
    if imm < 0x100:
        return ' unlowered IC opcode 0x%X' % imm
    return {0xA003: ' Panic/Debug', 0xA1F0: ' bring-up arena exhausted'}.get(
        imm, '')


def describe(core):
    r = core.regs
    if r.get('stopped') != 'exception':
        return '%s at %s' % (r.get('stopped', '?'), core.sym(r['pc']))
    esr = r['ESR_EL1']
    ec = esr >> 26
    s = '%s  ESR 0x%08X  FAR 0x%X  at %s' % (
        EC.get(ec, 'EC 0x%02X' % ec), esr, r['FAR_EL1'],
        core.sym(r['ELR_EL1']))
    if ec == 0x3C:
        s += '  #0x%04X%s' % (esr & 0xFFFF, stub_name(esr & 0xFFFF))
    elif ec == 0x25:
        s += '  (%s)' % ('write' if esr & 0x40 else 'read')
    return s


def frames(core, ctx=None):
    r = core.regs
    if ctx:
        pc, fp = ctx
    else:
        pc = r['ELR_EL1'] if r.get('stopped') == 'exception' else r['pc']
        fp = r['x29']
    out = [(pc, fp)]
    seen = set()
    while core.ok(fp, 16) and fp not in seen and len(out) < 64:
        seen.add(fp)
        lr = core.u64(fp + 8)
        fp = core.u64(fp)
        if not lr:
            break
        out.append((lr - 4, fp))
    return out


def cmd_tasks(core, a):
    """Every task in the ring: flags, wake time and saved backtrace."""
    off = {m[0]: m[1] for m in core.members(core.classes['CTask'])}
    now = core.u64(core.by_name['counts'] + next(
        m[1] for m in core.members(core.classes['CCountsGlobals'])
        if m[0] == 'jiffies'))
    print('jiffies %d' % now)
    for t in core.tasks():
        f = core.u64(t + off['task_flags'])
        print('\n0x%X %-28s flags 0x%X wake %+d' % (
            t, repr(core.cstr(t + off['task_name'])), f,
            core.i64(t + off['wake_jiffy']) - now))
        ctx = core.u64(t + off['rip']), core.u64(t + off['a64_x29'])
        backtrace(core, ctx)


DOCT_NEW_LINE, DOCT_SOFT_NEW_LINE, DOCT_TAB = 1, 2, 3


def doc_text(core, doc):
    ent = {m[0]: m[1] for m in core.members(core.classes['CDocEntryBase'])}
    out, e, n = [], core.u64(doc), 0
    while core.ok(e, 0x40) and e != doc and n < 100000:
        t = core.rd(e + ent['type_u8'], 1)[0]
        if t == DOCT_NEW_LINE:
            out.append('\n')
        elif t == DOCT_SOFT_NEW_LINE:
            pass
        elif t == DOCT_TAB:
            out.append('\t')
        else:
            out.append(core.cstr(core.u64(e + ent['tag']), 4000) or '')
        e, n = core.u64(e), n + 1
    return ''.join(out)


def cmd_doc(core, a):
    """The put_doc of every task, or of those whose name starts with TASK."""
    off = {m[0]: m[1] for m in core.members(core.classes['CTask'])}
    seen = set()
    for t in core.tasks():
        name = core.cstr(t + off['task_name'])
        doc = core.u64(t + off['put_doc'])
        if not core.ok(doc) or doc in seen or a.args \
                and not name.startswith(tuple(a.args)):
            continue
        seen.add(doc)
        print('==== %s\n%s' % (name, doc_text(core, doc).strip()))


def cmd_bt(core, a):
    print(describe(core))
    backtrace(core)


def backtrace(core, ctx=None):
    for i, (pc, fp) in enumerate(frames(core, ctx)):
        base, e = core.fun_at(pc)
        print('#%-2d 0x%08X %-34s %s' % (i, pc, core.sym(pc), core.src(e)))
        if e and core.ok(fp, 0x60) and core.sym(pc).split('+')[0] \
                == core.cstr(core.u64(e + 8)):
            n = core.u32(e + 0x88)
            ms = core.members(e)[:n]
            if ms and n <= 12:
                print('      ' + ', '.join(
                    '%s=%s' % (m[0], core.val(core.u64(fp + 0x10 + 8 * j)))
                    for j, m in enumerate(ms)))


def cmd_sym(core, a):
    for s in a.args:
        v = core.resolve(s)
        _, e = core.fun_at(v)
        print('0x%X  %s  %s' % (v, core.sym(v), core.src(e)))


def cmd_addr(core, a):
    for s in a.args:
        for n in sorted(core.by_name):
            if n == s or ('*' in s and re.fullmatch(s.replace('*', '.*'), n)):
                print('0x%X  %s' % (core.by_name[n], n))


def disasm(core, addr, n):
    words = [core.rd(addr + 4 * i, 4) for i in range(n)]
    src = '\n'.join('[' + ','.join('0x%02x' % b for b in w) + ']' for w in words)
    out = []
    for w in words:
        out.append(None)
    p = subprocess.run(['llvm-mc', '--disassemble', '--triple=aarch64',
                        '--mattr=+v8a', '--show-encoding'], input=src,
                       capture_output=True, text=True)
    enc = {}
    for line in p.stdout.splitlines():
        m = re.search(r'^\s*(.*?)\s*// encoding: \[([^\]]+)\]', line)
        if m:
            b = bytes(int(x, 16) for x in m.group(2).split(','))
            enc[b] = re.sub(r'\s+', ' ', m.group(1))
    return [(addr + 4 * i, w, enc.get(w)) for i, w in enumerate(words)]


def cmd_dis(core, a):
    addr = core.resolve(a.args[0])
    n = int(a.args[1], 0) if len(a.args) > 1 else 40
    here = core.regs.get('ELR_EL1') if core.regs.get('stopped') == 'exception' \
        else core.regs.get('pc')
    lit = set()
    for va, w, t in disasm(core, addr, n):
        v = struct.unpack('<I', w)[0]
        note = ''
        if va in lit:
            q = core.u64(va)
            t = '.quad ' + core.val(q)
        elif va - 4 in lit and va not in lit:
            continue
        elif t:
            m = re.match(r'^(bl?|b\.\w+|cbn?z \w+,|tbn?z \w+, #\d+,) ?#(-?\d+)$', t)
            if m:
                note = core.sym(va + int(m.group(2)))
            m = re.match(r'^ldr (x\d+), #(\d+)$', t)
            if m:
                lit.add(va + int(m.group(2)))
                note = '= ' + core.val(core.u64(va + int(m.group(2))))
        print('%s %08X  %08X  %-40s %s' % ('=>' if va == here else '  ', va, v,
                                          t or '.word', note))


def cmd_p(core, a):
    cls, addr = a.args[0], core.resolve(a.args[1])
    if cls not in core.classes:
        raise SystemExit('no class ' + cls)
    print('%s @ 0x%X' % (cls, addr))
    for name, off, size, cn, st, _ in core.members(core.classes[cls]):
        if size == 8 or st:
            v = core.val(core.u64(addr + off))
        elif size in (1, 2, 4):
            v = '0x%X' % int.from_bytes(core.rd(addr + off, size), 'little')
        else:
            v = '(%d bytes) %s' % (size, core.rd(addr + off,
                                                 min(size, 32)).hex(' ', 8))
        print('  +0x%-4X %-24s %-16s %s' % (off, name, (cn or '') + '*' * st, v))


def cmd_x(core, a):
    addr = core.resolve(a.args[0])
    for i in range(int(a.args[1], 0) if len(a.args) > 1 else 16):
        print('0x%X: %s' % (addr + 8 * i, core.val(core.u64(addr + 8 * i))))


def qmp(sock, *cmds):
    s = socket.socket(socket.AF_UNIX)
    s.connect(sock)
    s.settimeout(30)
    f = s.makefile('rw')
    f.readline()
    for name, args in (('qmp_capabilities', {}),) + cmds:
        f.write(json.dumps({'execute': name, 'arguments': args}) + '\n')
        f.flush()
        while True:
            r = json.loads(f.readline())
            if 'return' in r or 'error' in r:
                break
    s.close()
    return r


def hmp(sock, line):
    return qmp(sock, ('human-monitor-command', {'command-line': line}))


SCRATCH = '/System/Media/Lib/AV1Tables.ZC'    # 180 KB, read only at boot


def disk_file(core, path):
    """Address and size of a file in the guest's RedSea RAM disk."""
    base = core.u64(core.by_name['SYS_RAM_DISTRO_BASE'])
    off, _, clus = struct.unpack('<3q', core.rd(base + 8, 24))
    for want in path.strip('/').split('/'):
        p = base + (clus - off) * 512
        size = core.i64(p + 48)
        for e in range(p + 64, p + size, 64):
            name = core.rd(e + 2, 38).split(b'\0')[0].decode('latin1')
            if name == want and not core.rd(e, 2)[1] & 1:
                clus, size = struct.unpack('<2q', core.rd(e + 40, 16))
                break
        else:
            raise SystemExit('no %s on the RAM disk' % path)
    return base + (clus - off) * 512, size


def put(d, host, path=SCRATCH):
    addr, size = disk_file(Core(d), path)
    b = open(host, 'rb').read()
    if len(b) > size:
        raise SystemExit('%s is over the %d bytes of %s' % (host, size, path))
    with open(os.path.join(d, 'ram.bin'), 'r+b') as f:
        f.seek(addr - RAM_BASE)
        f.write(b.ljust(size, b'\n'))


KEYS = dict(zip(' \n\t;=,-./`[\\]\'', (
    'spc', 'ret', 'tab', 'semicolon', 'equal', 'comma', 'minus', 'dot', 'slash',
    'grave_accent', 'bracket_left', 'backslash', 'bracket_right', 'apostrophe')))
SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))


def key(ch):
    if ch in SHIFTED:
        return 'shift-' + key(SHIFTED[ch])
    if ch.isupper():
        return 'shift-' + ch.lower()
    return KEYS.get(ch, ch)


def act(d, line):
    """One input command on a live guest; anything else goes to the monitor."""
    sock = os.path.join(d, 'qmp.sock')
    op, _, arg = line.partition(' ')
    btn = lambda down: ('input-send-event', {'events': [  # noqa: E731
        {'type': 'btn', 'data': {'down': down, 'button': arg or 'left'}}]})
    if op == 'shot':
        return hmp(sock, 'screendump ' + os.path.join(d, arg + '.ppm'))
    if op == 'type':
        for ch in arg.replace('\\n', '\n'):
            hmp(sock, 'sendkey %s 40' % key(ch))
            time.sleep(0.12)
    elif op == 'move':
        # usb-tablet spans 0..0x7FFF across the 800x600 screen.
        x, y = (int(v) * 0x7FFF // n for v, n in zip(arg.split(), (799, 599)))
        qmp(sock, ('input-send-event', {'events': [
            {'type': 'abs', 'data': {'axis': 'x', 'value': x}},
            {'type': 'abs', 'data': {'axis': 'y', 'value': y}}]}))
    elif op in ('press', 'release'):
        qmp(sock, btn(op == 'press'))
    elif op == 'click':
        qmp(sock, btn(True))
        time.sleep(0.15)
        qmp(sock, btn(False))
    elif op == 'wait':
        time.sleep(float(arg))
    elif op == 'exe':
        put(d, arg)
        act(d, 'type #include "::%s";\n' % SCRATCH[:-3])
    else:
        return hmp(sock, line)


def peek(ram, a):
    with open(ram, 'rb') as f:
        f.seek(a - RAM_BASE)
        return struct.unpack('<Q', f.read(8))[0]


def chain(ram, r, depth=24):
    out, fp = [r['pc'], r['x30']], r['x29']
    while RAM_BASE <= fp < RAM_BASE + RAM_SIZE - 16 and len(out) < depth:
        out.append(peek(ram, fp + 8))
        nxt = peek(ram, fp)
        if nxt <= fp:
            break
        fp = nxt
    return out


def cmd_hits(core, a):
    """Watch and break hits, repeats of one site folded."""
    prev, n = None, 0
    for line in open(os.path.join(core.dir, 'hits.log')):
        r = json.loads(line)
        k = [core.sym(x) for x in r['chain'][:int((a.args or ['6'])[0])]]
        if k == prev:
            n += 1
            continue
        if n:
            print('         ... %d more' % n)
        prev, n = k, 0
        print('%7.1fs %s\n         %s' % (
            r['t'], ' '.join('->0x%X' % v for v in r['mem']), ' < '.join(k)))
    if n:
        print('         ... %d more' % n)


def cmd_run(a):
    d = os.path.abspath(a.dir)
    os.makedirs(d, exist_ok=True)
    for f in ('ram.bin', 'regs.json', 'serial.log', 'screen.ppm', 'gdb.sock',
              'qmp.sock', 'ser.sock', 'hits.log'):
        p = os.path.join(d, f)
        if os.path.exists(p):
            os.unlink(p)
    iso = a.iso or max(glob.glob(os.path.join(REPO, 'build/YDE-arm64-*.iso')),
                       key=os.path.getmtime)
    shutil.copy(FWVARS, os.path.join(d, 'vars.fd'))
    shutil.copy(KERNEL, os.path.join(d, 'kernel.zxe'))
    j = lambda f: os.path.join(d, f)  # noqa: E731
    if a.junk is not None:
        block = random.Random(a.junk).randbytes(1 << 20)
        with open(j('ram.bin'), 'wb') as f:
            for _ in range(int(a.mem[:-1]) << 10):
                f.write(block)
    q = subprocess.Popen(
        ['qemu-system-aarch64',
         '-machine', 'virt,gic-version=2,memory-backend=ram0',
         '-object', 'memory-backend-file,id=ram0,size=' + a.mem +
         ',share=on,mem-path=' + j('ram.bin'),
         '-cpu', 'cortex-a72', '-m', a.mem, '-smp', str(a.smp),
         '-drive', 'if=pflash,format=raw,unit=0,readonly=on,file=' + FW,
         '-drive', 'if=pflash,format=raw,unit=1,file=' + j('vars.fd'),
         '-cdrom', iso, '-device', 'ramfb', '-display', 'none',
         '-device', 'qemu-xhci', '-device', 'usb-kbd', '-device', 'usb-tablet',
         '-chardev', 'socket,id=s0,server=on,wait=on,path=' + j('ser.sock')
         + ',logfile=' + j('serial.log'), '-serial', 'chardev:s0',
         '-chardev', 'socket,id=g0,server=on,wait=off,path=' + j('gdb.sock'),
         '-gdb', 'chardev:g0', '-S',
         '-qmp', 'unix:' + j('qmp.sock') + ',server=on,wait=off'] + a.qemu,
        stdout=open(j('qemu.log'), 'w'), stderr=subprocess.STDOUT)
    t0 = time.time()
    try:
        for _ in range(100):
            try:
                ser = socket.socket(socket.AF_UNIX)
                ser.connect(j('ser.sock'))
                break
            except OSError:
                if q.poll() is not None:
                    raise SystemExit(open(j('qemu.log')).read())
                time.sleep(0.1)
        ser.setblocking(False)
        g = Stub(j('gdb.sock'))
        g.cmd('qSupported:xmlRegisters=aarch64')
        g.cmd('?')
        ksym = {n: o + DEFAULT_BASE for o, n in symbols(j('kernel.zxe'))}
        vec = ksym['SYS_A64_VECTORS']
        stops = {} if a.nostop else {vec: 'exception', vec + 0x200: 'exception'}
        for b in a.brk:
            v = ksym[b] if b in ksym else int(b, 0)
            stops[v] = 'break'
        for v in stops:
            g.cmd('Z1,%x,4' % v)
        for w in a.watch:
            g.cmd('Z2,%x,8' % int(w, 0))
        hits = open(j('hits.log'), 'w')
        g.send('c')
        nudged, tail, why = 0, b'', 'timeout'
        left = a.hits
        todo = sorted((float(x.split(':', 1)[0]), x.split(':', 1)[1]) for x in a.at)
        entered = None
        while time.time() - t0 < a.timeout:
            r = g.recv(0.1 if todo else 0.5)
            while todo and entered and time.time() - entered >= todo[0][0]:
                act(d, todo.pop(0)[1])
            try:
                tail = (tail + ser.recv(65536))[-4000:]
            except (BlockingIOError, OSError):
                pass
            if entered is None and b'entering kernel' in re.sub(
                    rb'\x1b\[[0-9;?=]*[A-Za-z]', b'', tail):
                entered = time.time()
            # Limine stops on a volume-matching warning until a key arrives. It
            # positions the cursor before every character it prints.
            if time.time() - nudged > 1 and re.sub(
                    rb'\x1b\[[0-9;?=]*[A-Za-z]', b'',
                    tail).rstrip().endswith(b'Press any key to continue...'):
                ser.send(b'\n')
                nudged = time.time()
            if r is None:
                continue
            pc = g.reg('pc')
            why = stops.get(pc, 'watch' if a.watch else 'stop')
            if why in ('watch', 'break'):
                rr = g.all_regs()
                rr['stopped'] = why
                rr['t'] = round(time.time() - t0, 1)
                rr['chain'] = chain(j('ram.bin'), rr)
                # QEMU stops ahead of the instruction, so step over it with the
                # stops lifted. The step also makes a watched store land.
                pts = ['1,%x,4' % v for v in stops] \
                    + ['2,%x,8' % int(w, 0) for w in a.watch]
                for x in pts:
                    g.cmd('z' + x)
                g.cmd('s')
                rr['mem'] = [peek(j('ram.bin'), int(w, 0)) for w in a.watch]
                hits.write(json.dumps(rr) + '\n')
                hits.flush()
                left -= 1
                if left > 0 and not (a.until is not None
                                     and a.until in rr['mem']):
                    for x in pts:
                        g.cmd('Z' + x)
                    g.send('c')
                    continue
            break
        else:
            g.s.sendall(b'\x03')
            g.recv(10)
        regs = g.all_regs()
        regs['stopped'] = why
        regs['seconds'] = round(time.time() - t0, 1)
        regs['iso'] = os.path.basename(iso)
        regs['kernel_at'] = entered and round(entered - t0, 1)
        json.dump(regs, open(j('regs.json'), 'w'), indent=1)
        hmp(j('qmp.sock'), 'screendump ' + j('screen.ppm'))
    finally:
        q.kill()
        q.wait()
    print('stopped: %s after %ss, kernel entered at %ss' % (
        why, regs['seconds'], regs['kernel_at']))
    cmd_bt(Core(d), a)


def cmd_do(a):
    for c in a.args:
        r = act(a.dir, c)
        if r and r.get('return'):
            print(r['return'].rstrip())


def cmd_live(core, a):
    """Backtraces of a guest that is still running, sampled args[0] times."""
    seen = collections.Counter()
    text = {}
    for _ in range(int(a.args[0]) if a.args else 20):
        r = hmp(os.path.join(core.dir, 'qmp.sock'), 'info registers')['return']
        g = {k.lower(): int(v, 16) for k, v in
             re.findall(r'\b(X\d\d|PC|SP)=([0-9a-f]+)', r)}
        g = {re.sub(r'^x0(?=\d)', 'x', k): v for k, v in g.items()}
        core.regs.update(g, stopped='live')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cmd_bt(core, a)
        key = re.sub(r'\+0x[0-9A-F]+', '', '\n'.join(
            ln[15:50] for ln in out.getvalue().split('\n') if ln[:1] == '#'))
        seen[key] += 1
        text[key] = out.getvalue()
        time.sleep(0.02)
    for k, n in seen.most_common(3):
        print('%d samples:\n%s' % (n, text[k]))


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['run', 'bt', 'sym', 'addr', 'dis', 'p', 'x',
                                    'hits', 'live', 'tasks', 'doc', 'do'])
    ap.add_argument('dir')
    ap.add_argument('args', nargs='*')
    ap.add_argument('--iso')
    ap.add_argument('--timeout', type=float, default=900)
    ap.add_argument('--break', dest='brk', action='append', default=[])
    ap.add_argument('--nostop', action='store_true')
    ap.add_argument('--smp', type=int, default=1)
    ap.add_argument('--mem', default='2G')
    ap.add_argument('--junk', type=int, metavar='SEED',
                    help='start with random bytes in RAM instead of zeros')
    ap.add_argument('--watch', action='append', default=[])
    ap.add_argument('--hits', type=int, default=1)
    ap.add_argument('--until', type=lambda x: int(x, 0))
    ap.add_argument('--qemu', action='append', default=[])
    ap.add_argument('--at', action='append', default=[], metavar='T:CMD',
                    help='a "do" command T seconds after kernel entry')
    a = ap.parse_args()
    if a.cmd == 'run':
        cmd_run(a)
    elif a.cmd == 'do':
        cmd_do(a)
    else:
        globals()['cmd_' + a.cmd](Core(a.dir), a)


if __name__ == '__main__':
    main()
