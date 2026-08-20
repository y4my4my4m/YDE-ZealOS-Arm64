#!/usr/bin/env python3
"""Generate a Kernel.PRJ prefix so a compile hang can be binary-searched.

Kernel.PRJ hangs under TARGET_A64 with no exception and no output, so the file
responsible has to be found by bisection. Emits the project up to and including
the Nth #include, keeping every #exe block, since they set the options the later
includes are parsed under.

Usage: mkbisect.py <n>            first n includes
       mkbisect.py --list         numbered include list
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '../..', os.environ.get('PRJ', 'src/Kernel/Kernel.PRJ'))
DST = os.path.join(HERE, '../..', 'src/Kernel/KBisect.PRJ')


def main():
    lines = open(SRC, encoding='latin1').read().split('\n')
    # only top-level includes; those inside an #exe block are part of it
    inc, depth = [], 0
    for i, l in enumerate(lines):
        stripped = re.sub(r'//.*', '', l)
        if depth == 0 and re.match(r'#include "', l.strip()):
            inc.append(i)
        depth += stripped.count('{') - stripped.count('}')

    if sys.argv[1] == '--list':
        for k, i in enumerate(inc, 1):
            print(f"{k:3d}  {lines[i].strip()}")
        return

    n = int(sys.argv[1])
    if not 1 <= n <= len(inc):
        sys.exit(f"n must be 1..{len(inc)}")
    cut = inc[n - 1]
    # keep the trailing #exe so kernel_config is released
    out = lines[:cut + 1] + ['', '#exe {KConfigDel(kernel_config);};', '']
    open(DST, 'w', encoding='latin1').write('\n'.join(out))
    print(f"KBisect.PRJ: {n}/{len(inc)} includes, through {lines[cut].strip()}")


if __name__ == '__main__':
    main()
