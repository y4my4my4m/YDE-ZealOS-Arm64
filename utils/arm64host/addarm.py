#!/usr/bin/env python3
"""Insert opcode arms into OptPass789A64's switch at the correct nesting level.

Splicing on a textual match for "default:" silently lands arms inside whichever
nested switch happens to come first, where they compile but are unreachable.
That is how 524 lines of branch and assignment arms ended up dead. This inserts
immediately before the default that sits at the outer switch's brace depth, and
refuses to write anything that would leave an arm stranded or the braces
unbalanced.

Usage: addarm.py <file.ZC> <arms.txt>
       addarm.py <file.ZC> --check
"""
import re
import sys

OUTER_DEPTH = 3


def depths(lines):
    d, out = 0, []
    for l in lines:
        c = re.sub(r'//.*', '', l)
        out.append(d)
        d += c.count('{') - c.count('}')
    return out, d


def swallowed(lines):
    """case labels sharing a line with a // comment are inside it and unreachable.

    audit() strips comments before matching, so it cannot see these: the arm body
    survives as dead code between a break and the next reachable case, and the
    opcode silently falls through to default.
    """
    return [(i + 1, l.strip()[:70]) for i, l in enumerate(lines)
            if re.match(r'\s*//', l) and re.search(r'\bcase IC_[A-Z_0-9]+:', l)]


def audit(lines, label=""):
    D, final = depths(lines)
    reach = stranded = 0
    for i, l in enumerate(lines):
        if re.match(r'\s*case IC_\w+:', re.sub(r'//.*', '', l)):
            if D[i] == OUTER_DEPTH:
                reach += 1
            else:
                stranded += 1
    labs = [m.group(1) for i, l in enumerate(lines)
            if D[i] == OUTER_DEPTH
            for m in [re.match(r'\s*case (IC_\w+):', re.sub(r'//.*', '', l))] if m]
    dups = sorted({x for x in labs if labs.count(x) > 1})
    sw = swallowed(lines)
    print(f"{label}reachable={reach} stranded={stranded} depth={final} "
          f"dups={dups or 'none'} swallowed={len(sw)}")
    for ln, txt in sw:
        print(f"  swallowed by comment at line {ln}: {txt}")
    return reach, stranded, final, dups, sw


def main():
    path = sys.argv[1]
    lines = open(path, encoding='latin1').read().split('\n')

    if sys.argv[2] == '--check':
        r, s, f, d, sw = audit(lines)
        sys.exit(1 if (s or f or d or sw) else 0)

    arms = open(sys.argv[2], encoding='latin1').read().rstrip('\n').split('\n')
    audit(lines, "before: ")

    D, _ = depths(lines)
    target = None
    for i, l in enumerate(lines):
        if re.match(r'\s*default:', re.sub(r'//.*', '', l)) and D[i] == OUTER_DEPTH:
            target = i
            break
    if target is None:
        sys.exit("no default: at the outer switch depth")

    out = lines[:target] + arms + [''] + lines[target:]
    reach, stranded, final, dups, sw = audit(out, "after:  ")
    if stranded or final != 0 or dups or sw:
        sys.exit("refusing to write: arms stranded, braces unbalanced, labels duplicated, "
                 "or a case label swallowed by a comment")
    open(path, 'w', encoding='latin1').write('\n'.join(out))
    print(f"inserted {len(arms)} lines before line {target + 1}")


if __name__ == '__main__':
    main()
