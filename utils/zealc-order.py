#!/usr/bin/env python3
"""Single-pass declaration-order checker for ZealC.

ZealC compiles in one pass: every symbol, macro and type must be declared
before it is used, both within a file and across the include order. The
checker covers what actually gets missed:

  - globals and functions, within a file and across files
  - #define macros
  - class/type names used in signatures and declarations
  - unsupported constructs: continue, ?: ternary

Two passes. A single pass can only catch a use whose declaration it has
already seen, which is the backwards half of the rule - a symbol declared
900 lines below its first use never registered at all.

File scope is brace depth 0. Locals are therefore invisible to the use
check, which is what keeps `I64 i;` in every function from matching.

Usage:  zealc-order.py <run-file>       e.g. src/Apps/QuakePlus/Run.ZC
"""
import re, sys, os

DECL = re.compile(
    r'^(?:public\s+)?'
    r'(?:U0|I0|Bool|I8|U8|I16|U16|I32|U32|I64|U64|F32|F64|CDC|CTask|C[A-Z]\w*)'
    r'\s*\*?\s*(\w+)\s*(?:\[[^\]]*\])?\s*(?:=|;|\()')
DEFINE  = re.compile(r'^\s*#define\s+(\w+)')
CLASS   = re.compile(r'^\s*class\s+(\w+)')
TYPEUSE = re.compile(r'\b(C[A-Z]\w*)\s*\*')
TERNARY = re.compile(r'\?[^"\n]*:')
STRING  = re.compile(r'"(?:[^"\\]|\\.)*"')
WORD    = re.compile(r'\b([A-Za-z_]\w*)\b')

#a ZealC bare string is a print statement, so its words are not identifiers
def strip(line):
    i = line.find('//')
    line = line[:i] if i >= 0 else line
    return STRING.sub('""', line)


#An include with no file on disk is reported, not skipped: dropping it makes a
#broken chain scan clean, and the missing file is exactly the one whose symbols
#would have been undefined.
def files_from_run(run):
    base = os.path.dirname(run)
    out  = []
    missing = []
    for line in open(run):
        m = re.match(r'\s*#include\s+"([^"]+)"', line)
        if m:
            p = os.path.join(base, m.group(1))
            if not p.endswith('.ZC'):
                p += '.ZC'
            if os.path.exists(p):
                out.append(p)
            else:
                missing.append(p)
    return out, missing


def scan(files):
    """[(file_index, line_no, basename, text, depth)] with depth BEFORE the line"""
    out = []
    for fi, path in enumerate(files):
        depth = 0
        for li, raw in enumerate(open(path, errors='replace')):
            line = strip(raw)
            out.append((fi, li + 1, os.path.basename(path), line, depth))
            depth += line.count('{') - line.count('}')
            if depth < 0:
                depth = 0
    return out


def main():
    run = sys.argv[1] if len(sys.argv) > 1 else 'Run.ZC'
    files, missing = files_from_run(run)
    if not files:
        print('no #includes found in', run); return 1

    lines = scan(files)
    decl, problems = {}, []

    for p in missing:
        problems.append(f'{os.path.basename(run)}: #include "'
                        f'{os.path.basename(p)}" has no file on disk')

    #pass 1 - every file-scope declaration and its position
    for fi, li, base, line, depth in lines:
        for pat in (DEFINE, CLASS):
            m = pat.match(line)
            if m and m.group(1) not in decl:
                decl[m.group(1)] = (fi, li, base)
        if depth == 0:
            m = DECL.match(line)
            if m and m.group(1) not in decl:
                decl[m.group(1)] = (fi, li, base)

    #pass 2 - every use against the recorded position
    for fi, li, base, line, depth in lines:
        if re.match(r'^\s*continue\s*;', line):
            problems.append(f'{base}:{li}: `continue` is not supported')
        if TERNARY.search(line) and '#' not in line:
            problems.append(f'{base}:{li}: `?:` ternary is not supported')

        names = set(WORD.findall(line)) | set(TYPEUSE.findall(line))
        for name in names:
            d = decl.get(name)
            if not d:
                continue
            #the declaration line is not a use of itself
            if d[0] == fi and d[1] == li:
                continue
            if d[0] > fi or (d[0] == fi and d[1] > li):
                problems.append(
                    f'{base}:{li}: `{name}` used before its '
                    f'declaration at {d[2]}:{d[1]}')

    seen = set()
    for p in problems:
        if p not in seen:
            seen.add(p); print(p)
    print(f'\n{len(files)} files, {len(decl)} symbols, '
          f'{len(seen)} problems')
    return 1 if seen else 0

sys.exit(main())
