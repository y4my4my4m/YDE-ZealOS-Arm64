#!/usr/bin/env python3
"""Generate KernelA64.PRJ and the A64 Make* files it needs.

Kernel.PRJ pulls some stubbed sources in through subdirectory Make files rather
than directly, so substituting only at the project level would still compile the
x86 originals. Any file that includes a stubbed source gets an A64 counterpart
too, applied transitively.

Run mkstubs.py first.

Usage: mkkernelprj.py
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '../..'))
KERNEL = os.path.join(ROOT, 'src/Kernel')


def base(inc):
    return inc.strip('/').split('/')[-1]


def main():
    # every source for which mkstubs.py produced an A64 counterpart
    stubbed = set()
    for dp, _, fs in os.walk(KERNEL):
        for f in fs:
            if f.endswith('A64.ZC') and os.path.exists(os.path.join(dp, f[:-6] + '.ZC')):
                stubbed.add(f[:-6])

    # rewrite includers transitively; a Make file that gains an A64 form is
    # itself a substitution its parent has to make
    made, changed = [], True
    subs = dict.fromkeys(stubbed)
    while changed:
        changed = False
        for dp, _, fs in os.walk(KERNEL):
            for f in sorted(fs):
                if not f.endswith('.ZC') or f.endswith('A64.ZC'):
                    continue
                path = os.path.join(dp, f)
                text = open(path, encoding='latin1').read()
                incs = re.findall(r'#include\s+"([^"]+)"', text)
                if not any(base(i) in subs for i in incs):
                    continue
                name = f[:-3]
                if name in subs:
                    continue
                out = text
                for i in incs:
                    if base(i) in subs:
                        out = out.replace('#include "%s"' % i,
                                          '#include "%s"' % (i + 'A64'), 1)
                dst = os.path.join(dp, name + 'A64.ZC')
                open(dst, 'w', encoding='latin1').write(out)
                subs[name] = None
                made.append(os.path.relpath(dst, KERNEL))
                changed = True

    prj = open(os.path.join(KERNEL, 'Kernel.PRJ'), encoding='latin1').read()
    swapped = []
    for i in re.findall(r'#include\s+"([^"]+)"', prj):
        if base(i) in subs:
            prj = prj.replace('#include "%s"' % i, '#include "%s"' % (i + 'A64'), 1)
            swapped.append(i)
    prj = prj.replace('//Compile this by calling',
                      '//AArch64 kernel. Sources carrying hand-written x86 are replaced by\n'
                      '//A64 counterparts whose exports trap; see utils/arm64host/stubmap.txt.\n'
                      '//Compile this by calling', 1)
    open(os.path.join(KERNEL, 'KernelA64.PRJ'), 'w', encoding='latin1').write(prj)

    for m in made:
        print("  make-file rewritten:", m)
    print("KernelA64.PRJ swaps:", ", ".join(swapped))


if __name__ == '__main__':
    main()
