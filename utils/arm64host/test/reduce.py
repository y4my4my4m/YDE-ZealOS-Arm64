"""reduce.py SEED FUN [N]: cut a random function down while x86 and ARM still differ.

N as given to fuzz.py. G names one guest. Each round tries up to 70 smaller versions in one program
and keeps the shortest that still differs: first without statements, then without operands.
"""
import os
import re
import subprocess
import sys

import fuzz
from guest import REPO, dbg

LIMIT = os.path.getsize(REPO + '/src' + dbg.SCRATCH)
HEAD = re.compile(r'\s*(if|for|while|switch|try|do|else|catch)\b')
OPERATOR = re.compile(r'[()\[\]]| (\+|-|\*|&|\||\^|<<|>>|/|%|&&|\|\||\^\^|<|>|<=|>=|==|!=) ')

seed, fun = int(sys.argv[1]), int(sys.argv[2])
n = sys.argv[3] if len(sys.argv) > 3 else '25'
text = subprocess.run([sys.executable, fuzz.HOST + '/a64fuzz.py', str(seed), n],
                      stdout=subprocess.PIPE, check=True).stdout.decode()
prologue = text[:re.search(r'\n(I64|U0|F64) FzF0\(', text).start() + 1].replace('"FZ%d\\n"' % seed, '"FZ0\\n"')
m = re.search(r'\n((?:I64|U0|F64) FzF%d\(.*?\n}\n)\n(U0 FzR%d\(\)\n.*?\n}\n)' % (fun, fun), text, re.S)
lines, runner = m[1].split('\n'), m[2]
a = next(i for i, l in enumerate(lines) if l.strip().startswith('fp = &FzP0')) + 1
b = next(i for i, l in enumerate(lines) if l.strip().startswith('FzMix(l0)'))
before, after = lines[:a], lines[b:]
body = [l for l in lines[a:b] if l.strip() and not l.strip().startswith('no_warn')]


def program(versions):
    out = [prologue]
    for k, v in enumerate(versions):
        idle = [x for x in ('p', 'q') if not re.search(r'\b%s\b' % x, '\n'.join(v + after))]
        f = before + (['\tno_warn %s;' % ', '.join(idle)] if idle else []) + v + after
        out.append('\n'.join(f).replace('FzF%d(' % fun, 'FzF%d(' % k))
        out.append(runner.replace('FzF%d(' % fun, 'FzF%d(' % k).replace('FzR%d(' % fun, 'FzR%d(' % k)
                   .replace('"%d %%X' % fun, '"%d %%X' % k))
        out.append('FzMark(%d);\nFzR%d;\n' % (k % 100, k))
    name = fuzz.WORK + '/out/reduce_%d_%d.ZC' % (seed, fun)
    with open(name, 'w') as f:
        f.write('\n'.join(out + ['"FZ0 done\\n";\n']))
    return name


rounds = 0


def differing(versions):
    """Indices of the versions that differ. One that never returns is taken out and the rest rerun."""
    global rounds
    rounds += 1
    left = list(range(len(versions)))
    while left:
        x, arm, mark, _ = fuzz.on_both(program([versions[k] for k in left]), 0)
        fx, fa = fuzz.by_function(x), fuzz.by_function(arm)
        if 'FZ0 done' in x and 'FZ0 done' in arm:
            return [k for i, k in enumerate(left) if len(fx.get(i, [])) == 3 == len(fa.get(i, [])) and fx[i] != fa[i]]
        if 'FZ0 done' in arm:
            left.pop(mark if 0 <= mark < len(left) else 0)
        else:
            stop = [i for i in range(len(left)) if len(fa.get(i, [])) < 3]
            if not stop:
                sys.exit('the guest did not run the program')
            left.pop(stop[0])
    return []


def closing(v, i):
    """Line of the brace that closes the one at line i."""
    depth = 0
    for j in range(i, len(v)):
        depth += (v[j].strip() == '{') - (v[j].strip() == '}')
        if not depth and v[j].strip() == '}':
            return j
    return len(v) - 1


def extent(v, i):
    """End, exclusive, of the statement at line i, and its blocks."""
    s, blocks = v[i].strip(), []
    if not re.match(r'(if|for|while|switch|try|do)\b', s) or s.startswith('while') and s.endswith(';'):
        return i + 1, blocks
    if i + 1 >= len(v) or v[i + 1].strip() != '{':
        return i + 2, blocks
    j = closing(v, i + 1)
    blocks.append((i + 2, j))
    j += 1
    while j < len(v) and v[j].strip() in ('else', 'catch'):
        e = closing(v, j + 1)
        blocks.append((j + 2, e))
        j = e + 1
    return j + (s == 'do'), blocks


def without_statements(v):
    out = []
    for i, l in enumerate(v):
        s = l.strip()
        prev = v[i - 1].strip() if i else ''
        if s in ('{', '}', 'else', 'catch', 'break;', 'default:') or s.startswith('case ') \
                or HEAD.match(prev) and prev != 'do' and not prev.endswith(';') \
                or s.startswith('while') and s.endswith(';') and prev == '}' \
                or 'except_ch' in s or 'catch_except' in s \
                or re.match(r'i\d?( = |--|\+\+)|if \(i\d', s):    # loop counters stay
            continue
        end, blocks = extent(v, i)
        out.append((end - i, v[:i] + v[end:]))
        if s.startswith('switch') and blocks:
            x, y = blocks[0]
            depth, cases = 0, []
            for k in range(x, y):
                z = v[k].strip()
                if not depth and (z.startswith('case ') or z == 'default:'):
                    cases.append(k)
                depth += (z == '{') - (z == '}')
            if len(cases) > 1:
                for c, e in zip(cases, cases[1:] + [y]):
                    out.append((e - c, v[:c] + v[e:]))
            continue
        for x, y in blocks:
            inner = v[x:y]
            loose = any(z.strip() == 'break;' and not any(
                re.match(r'\s*(for|while|do|switch)\b', w) for w in inner[:k]) for k, z in enumerate(inner))
            if inner and not loose and not re.search('except|throw', '\n'.join(inner)):
                out.append((end - i - len(inner), v[:i] + inner + v[end:]))
    return [w for _, w in sorted(out, key=lambda t: -t[0])]


def brackets(s):
    stack = []
    for i, c in enumerate(s):
        if c == '(':
            stack.append(i)
        elif c == ')' and stack:
            yield stack.pop(), i


def without_operands(v):
    out = []
    for i, l in enumerate(v):
        for x, y in brackets(l):
            if x and re.match(r'[\w\]]', l[x - 1]):
                continue    # a call
            t, depth = l[x + 1:y], 0
            for m in OPERATOR.finditer(t):
                if m[0] in '([':
                    depth += 1
                elif m[0] in ')]':
                    depth -= 1
                elif not depth:
                    for part in (t[:m.start()], t[m.end():]):
                        keep = l[:x].strip() in ('if', 'while', 'switch') or \
                            x and l[x - 1] not in ' (' or not re.match(r'[\w\[\]>.-]*$', part)
                        out.append(v[:i] + [l[:x] + ('(%s)' % part if keep else part) + l[y + 1:]] + v[i + 1:])
                    break
    return out


if not differing([body]):
    sys.exit('no difference with the reduced frame')
steps = [without_statements, without_operands]
while steps and rounds < 40:
    smaller = []
    for w in steps[0](body):
        if w != body and w not in smaller:
            smaller.append(w)
    smaller = smaller[:70]
    while len(smaller) > 1 and os.path.getsize(program(smaller)) > LIMIT:
        smaller.pop()
    bad = differing(smaller) if smaller else []
    if not bad:
        steps.pop(0)
        continue
    body = min((smaller[k] for k in bad), key=lambda w: sum(len(l.strip()) for l in w))
    print('round %d: %d of %d differ, %d lines left' % (rounds, len(bad), len(smaller), len(body)), flush=True)
print('FZ%d F%d after %d rounds' % (seed, fun, rounds))
print('\n'.join([l for l in before if re.search(r'l0 = a|noreg|F64\t|CFz\t', l)] + body +
                [l for l in after if 'return' in l] +
                [l.strip() for l in runner.split('\n') if 'FzF' in l]))
