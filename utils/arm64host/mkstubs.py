#!/usr/bin/env python3
"""Generate AArch64 counterparts for the kernel files that carry x86 asm.

Fifteen kernel files hold hand-written x86 that the AArch64 assembler cannot
parse, so Kernel.PRJ cannot be compiled for A64 at all. Each generated file keeps
its ZealC verbatim and replaces the asm block with one that defines the same
exported labels, each a BRK. That makes the kernel compile so the rest of the
backend can be measured; every stubbed routine traps if it is reached.

BRK immediates are 0xA000 + an index, unique across the tree, so a trap names the
routine. The mapping is written to stubmap.txt.

Usage: mkstubs.py [--check]
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '../..'))
KERNEL = os.path.join(ROOT, 'src/Kernel')


def strip_noncode(s):
    """Blank comments and string bodies, keeping newlines so lines still align.

    A regex pass cannot do this: the banner comments are //************, whose
    leading //* contains /*, so a /\\*.*?\\*/ rule eats from the banner to the next
    */ and swallows every label in between.
    """
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c == '/' and i + 1 < n and s[i + 1] == '/':
            while i < n and s[i] != '\n':
                i += 1
        elif c == '/' and i + 1 < n and s[i + 1] == '*':
            i += 2
            while i + 1 < n and not (s[i] == '*' and s[i + 1] == '/'):
                if s[i] == '\n':
                    out.append('\n')
                i += 1
            i += 2
        elif c in '"\'':
            q = c
            out.append(' ')
            i += 1
            while i < n and s[i] != q:
                if s[i] == '\n':
                    out.append('\n')
                i += 2 if s[i] == '\\' else 1
            i += 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def asm_blocks(text):
    """(start, end) line indices of each asm block, end exclusive.

    Depth is counted over the whole stripped text: a per-line pass cannot see a
    brace hidden in a multi-line comment or string, which silently ends the block
    early and leaves x86 in the generated file.
    """
    clean = strip_noncode(text).split('\n')
    lines = text.split('\n')
    assert len(clean) == len(lines), (len(clean), len(lines))
    out, i = [], 0
    while i < len(lines):
        if re.search(r'(^|[^A-Za-z_])asm\s*\{', clean[i]):
            depth, j = 0, i
            while j < len(lines):
                depth += clean[j].count('{') - clean[j].count('}')
                j += 1
                if depth <= 0:
                    break
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def main():
    files = sorted(
        os.path.join(dp, f)
        for dp, _, fs in os.walk(KERNEL) for f in fs
        if f.endswith('.ZC') and re.search(r'\basm\s*\{', open(os.path.join(dp, f), encoding='latin1').read())
    )
    idx, mapping, made = 0, [], []
    for path in files:
        text = open(path, encoding='latin1').read()
        blocks = asm_blocks(text)
        if not blocks:
            continue                       # inline-only, handled by hand
        lines = text.split('\n')
        rel = os.path.relpath(path, KERNEL)
        out, prev = [], 0
        for (a, b) in blocks:
            out.extend(lines[prev:a])
            body = '\n'.join(lines[a:b])
            # Labels defined at line start, plus those an #exe block StreamPrints
            # as asm source. The stub replaces the #exe too, so those have to be
            # defined outright. Requiring whitespace or ; after :: keeps doc links
            # like A="FF:::/Kernel/..." out.
            labels = []
            for src in (strip_noncode(body), body):
                for m in re.finditer(r'(?:^|")[ \t]*([A-Z_][A-Z_0-9]*)::(?=[ \t;]|$)',
                                     src, re.M):
                    if m.group(1) not in labels:
                        labels.append(m.group(1))
            out.append('//AArch64 stub. The x86 in %s has no counterpart yet; each' % rel)
            out.append('//export traps with its own immediate so a reached routine is named.')
            out.append('asm {')
            for lab in labels:
                idx += 1
                out.append('%s::' % lab)
                out.append('\t\t\t\tBRK\t\t\t0x%04X' % (0xA000 + idx))
                mapping.append('%04X %s %s' % (0xA000 + idx, rel, lab))
            out.append('}')
            prev = b
        out.extend(lines[prev:])
        dst = path[:-3] + 'A64.ZC'
        open(dst, 'w', encoding='latin1').write('\n'.join(out))
        made.append((rel, len(blocks), sum(1 for m in mapping if m.split()[1] == rel)))

    open(os.path.join(HERE, 'stubmap.txt'), 'w').write('\n'.join(mapping) + '\n')
    for rel, nb, ne in made:
        print(f"  {rel:34s} {nb} block(s) {ne:3d} exports")
    print(f"{len(made)} files, {idx} stubbed exports")


if __name__ == '__main__':
    main()
