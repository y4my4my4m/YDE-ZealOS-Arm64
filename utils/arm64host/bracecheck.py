#!/usr/bin/env python3
"""Brace balance over the AArch64 compiler sources.

ZealC reports an unbalanced file as an unresolved symbol somewhere else
entirely, and the guest build dies before writing any marker, so a stray brace
costs a full compile cycle to discover.
"""
import sys

for path in sys.argv[1:]:
    depth = 0
    first_neg = None
    line = 1
    in_line_comment = False
    for ch in open(path, encoding='latin1').read():
        if ch == '\n':
            line += 1
            in_line_comment = False
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth < 0 and first_neg is None:
                first_neg = line
    if depth or first_neg:
        print('%s: depth %d, first negative line %s' % (path, depth, first_neg))
        sys.exit(1)
print('brace balance ok')
