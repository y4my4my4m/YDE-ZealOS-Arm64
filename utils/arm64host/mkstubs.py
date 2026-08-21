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
IMPL = os.path.join(HERE, 'impl')   # per-symbol AArch64 replacements

# x86 mnemonics that take operands. The zero-operand ones (CLI, STI, PAUSE, HLT,
# IRET, PUSHFD, POPFD) are aliased in a64_form_table and must not match here.
# Bare x86 statements with a direct AArch64 equivalent. ZealOS keeps the current
# task in FS and the CPU-local struct in GS; TPIDR_EL1 and TPIDR_EL0 hold those
# pointers outright, and both routines take the base in RAX, which is x0.
BARE_SUBST = {
    'CALL SET_GS_BASE': 'MSR\t\t\tTPIDR_EL0, X0',
    'CALL SET_FS_BASE': 'MSR\t\t\tTPIDR_EL1, X0',
}

X86_STMT = (r'(MOV|LEA|PUSH|POP|CALL|JMP|ADD|SUB|XOR|AND|OR|CMP|TEST|SHL|SHR|'
            r'INC|DEC|MUL|DIV|IMUL|IDIV|NOT|NEG|MOVZX|MOVSX|XCHG|OUT|IN|INT|'
            r'RET1|LGDT|LIDT|LTR|LLDT|SGDT|SIDT|WRMSR|RDMSR|LODSB|STOSB|'
            r'REP_MOVSB|INVLPG)')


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
    # a file qualifies on an asm block OR a bare x86 statement; KDebug.ZC has
    # only the latter
    files = []
    for dp, _, fs in sorted(os.walk(KERNEL)):
        for f in sorted(fs):
            if not f.endswith('.ZC') or f.endswith('A64.ZC'):
                continue
            t = open(os.path.join(dp, f), encoding='latin1').read()
            if re.search(r'\basm\s*\{', t) or re.search(
                    r'^[ \t]*' + X86_STMT + r'[ \t]+\S', t, re.M):
                files.append(os.path.join(dp, f))
    idx, mapping, made, ported = 0, [], [], []
    for path in files:
        text = open(path, encoding='latin1').read()
        blocks = asm_blocks(text)
        lines = text.split('\n')
        rel = os.path.relpath(path, KERNEL)
        out, prev, protected = [], 0, set()
        ported_here = []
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
            pad = re.match(r'^[ \t]*', lines[a]).group(0)
            blk_start = len(out)
            if not labels:
                # An inline block inside a function exports nothing; it still has
                # to go, and the statement position has to keep its indentation.
                idx += 1
                mapping.append('%04X %s inline@%d' % (0xA000 + idx, rel, a + 1))
                out.append('%s//AArch64 stub for the x86 block at %s:%d.' % (pad, rel, a + 1))
                out.append('%sasm { BRK 0x%04X }' % (pad, 0xA000 + idx))
                protected.update(range(blk_start, len(out)))
            else:
                out.append('%s//AArch64 stub. The x86 in %s has no counterpart yet;' % (pad, rel))
                out.append('%s//each export traps with its own immediate.' % pad)
                out.append('%sasm {' % pad)
                for lab in labels:
                    # A hand-written AArch64 replacement wins over the stub. This
                    # is how routines get ported one at a time: the boot loop
                    # names the trap, the routine lands here, the next boot names
                    # the next one.
                    impl = os.path.join(IMPL, lab + '.asm')
                    if os.path.exists(impl):
                        out.append('%s::' % lab)
                        out.extend(open(impl, encoding='latin1').read()
                                   .rstrip('\n').split('\n'))
                        ported.append(lab)
                        ported_here.append(lab)
                        continue
                    idx += 1
                    out.append('%s::' % lab)
                    out.append('\t\t\t\tBRK\t\t\t0x%04X' % (0xA000 + idx))
                    mapping.append('%04X %s %s' % (0xA000 + idx, rel, lab))
                out.append('%s}' % pad)
            protected.update(range(blk_start, len(out)))
            prev = b
        out.extend(lines[prev:])

        # Bare x86 statements outside any asm block. ZealC accepts a mnemonic as
        # a statement, so these are not caught by the block pass. The
        # zero-operand ones are aliased in a64_form_table; the rest carry x86
        # registers and addressing and have no alias, so they trap.
        # Only lines OUTSIDE the emitted asm blocks. A ported implementation is
        # AArch64 and legitimately contains MOV, ADD and friends; rewriting those
        # would replace the routine with a trap.
        for k, l in enumerate(out):
            if k in protected:
                continue
            if re.match(r'^[ \t]*' + X86_STMT + r'[ \t]+\S', l):
                idx += 1
                pad = re.match(r'^[ \t]*', l).group(0)
                # BRK is not in the global x86 hash, so ZealC will not take it
                # as a bare statement; it needs an explicit asm block. The
                # original is quoted with its own trailing comment removed, so a
                # brace in that comment cannot end the block.
                was = re.sub(r'//.*', '', l).strip()
                sub = BARE_SUBST.get(re.sub(r'\s+', ' ', was))
                if sub:
                    out[k] = '%sasm { %s }\t//was: %s' % (pad, sub, was)
                    continue
                mapping.append('%04X %s bare:%s' % (0xA000 + idx, rel, was[:40]))
                out[k] = '%sasm { BRK 0x%04X }\t//was: %s' % (pad, 0xA000 + idx, was)

        dst = path[:-3] + 'A64.ZC'
        open(dst, 'w', encoding='latin1').write('\n'.join(out))
        n = sum(1 for m in mapping if m.split()[1] == rel)
        # A file whose every label has an impl/ override still has to be
        # written: dropping it puts the x86 original back in the project, and
        # its assembly does not parse for this target.
        if not n and not ported_here:
            os.remove(dst)                 # nothing actually replaced
            continue
        made.append((rel, len(blocks), n))

    open(os.path.join(HERE, 'stubmap.txt'), 'w').write('\n'.join(mapping) + '\n')
    for rel, nb, ne in made:
        print(f"  {rel:34s} {nb} block(s) {ne:3d} exports")
    print(f"{len(made)} files, {idx} stubbed exports, {len(ported)} ported"
          + (": " + " ".join(ported) if ported else ""))


if __name__ == '__main__':
    main()
