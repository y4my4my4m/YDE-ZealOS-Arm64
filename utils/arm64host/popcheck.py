#!/usr/bin/env python3
"""Check that every hand-written AArch64 routine pops its arguments.

ZealC is callee-pop: an assembly routine ends `RET1 n` on x86, and the AArch64
counterpart has to `ADD SP, SP, n` before its `RET X30`. Nothing enforces that.
A routine that pops too little leaks n bytes of stack per call, which surfaces
as a stack that walks away thousands of calls later, nowhere near the cause.

So compare each impl/*.asm against the x86 original of the same label and
report the pairs that disagree. Routines that never return (they branch to a
handler) and tail-branch trampolines (the callee they jump to pops) are skipped,
since neither has anything to pop.

Usage: popcheck.py [repo]   exit 1 if any routine disagrees
"""
import glob
import os
import re
import sys

REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '../..')
IMPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'impl')


def x86_sources():
    """The hand-written x86 kernel assembly, minus the generated A64 files."""
    out = {}
    for f in glob.glob(os.path.join(REPO, 'src/Kernel/**/*.ZC'), recursive=True):
        if 'A64' in os.path.basename(f):
            continue
        out[f] = open(f, encoding='latin1').read()
    return out


def x86_pop(label, sources):
    """Bytes the x86 routine of this name pops, or None if it never returns."""
    for f, text in sources.items():
        m = re.search(r'^%s::' % re.escape(label), text, re.M)
        if not m:
            continue
        body = text[m.end():]
        nxt = re.search(r'^\w+::', body, re.M)
        if nxt:
            body = body[:nxt.start()]
        rets = re.findall(r'^\s*(RET1?)[ \t]*([0-9]*)', body, re.M)
        if not rets:
            return f, None
        for kind, n in rets:
            if kind == 'RET1':
                return f, int(n)
        return f, 0
    return None, None


def a64_pop(path):
    """Bytes the AArch64 routine pops, or None if it never returns."""
    text = open(path, encoding='latin1').read()
    code = [l.split('//')[0] for l in text.splitlines()]
    code = '\n'.join(code)
    if not re.search(r'\bRET\b', code):
        return None
    pops = re.findall(r'\bADD\s+SP,\s*SP,\s*(0x[0-9A-Fa-f]+|[0-9]+)', code)
    return int(pops[-1], 0) if pops else 0


def main():
    sources = x86_sources()
    bad = 0
    for path in sorted(glob.glob(os.path.join(IMPL, '*.asm'))):
        label = os.path.basename(path)[:-4]
        src, want = x86_pop(label, sources)
        have = a64_pop(path)
        if src is None or want is None or have is None:
            continue
        if want != have:
            bad += 1
            print('%-22s %-16s x86 pops %d, a64 pops %d'
                  % (label, os.path.basename(src), want, have))
    if bad:
        print('%d routine(s) disagree with the x86 argument-pop convention' % bad)
        return 1
    print('argument pops agree with x86 for every impl/*.asm')
    return 0


if __name__ == '__main__':
    sys.exit(main())
