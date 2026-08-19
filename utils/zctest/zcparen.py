#!/usr/bin/env python3
#Parenthesise expressions that ZealC and C parse differently.
#
#  utils/zctest/zcparen.py file.ZC...        report
#  utils/zctest/zcparen.py --write file.ZC...  rewrite in place
#
#ZealC's table (src/Compiler/CompilerA.HH) binds, tightest first:
#
#  << >>  |  * / %  |  &  |  ^  |  |  |  + -  |  < > <= >=  |  == !=
#
#C binds * / % tighter than + -, then the shifts, then the comparisons, then
#& ^ |. So `a + b >> c` is `(a + b) >> c` in C and `a + (b >> c)` in ZealC, and
#`a & b == c` is `a & (b == c)` in C and `(a & b) == c` in ZealC. Source that
#is transliterated to C for testing must be written so both agree, which means
#parentheses around the operand wherever the classes mix.
#
#The rewrite adds parentheses matching the C reading, so the transliterated C
#is unchanged and its output still proves the ZealC.
#
#Only for source that goes through zc2c.py. Native ZealC writes
#`a << 4 + a >> 4` for a nibble swap and means it; rewriting that to the C
#reading breaks it.
import re, sys

TOK = re.compile(r"->|<<=|>>=|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&^|<>()\[\],;?:]"
                 r"|\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[\w.]+|\s+|.")

SHIFT = ("<<", ">>")
BITS  = ("&", "^", "|")
MUL   = ("*", "/", "%")
ADD   = ("+", "-")
CMP   = ("<", ">", "<=", ">=", "==", "!=")

#Operators whose left operand must be parenthesised when it contains one of
#these, because C groups it and ZealC does not.
NEEDS = {"<<": MUL + ADD, ">>": MUL + ADD,
         "&": ADD + CMP, "^": ADD + CMP, "|": ADD + CMP}
#The same flip runs the other way: `1 << r - 1` is (1 << r) - 1 in ZealC and
#1 << (r - 1) in C, so the RIGHT operand needs the parentheses there. Missing
#this hid every `1 << n - 1` and `1 << 7 + bd` in the tree.
RNEEDS = NEEDS
BREAK = ("&&", "||", ",", ";", "?", ":")
#A statement keyword ends the operand: without this the left scan walks past
#`return` and wraps it, and --write then emits `(return a + 1) << n`.
WORDS = ("return", "case", "goto", "else", "do", "while", "if", "for",
         "switch", "break", "continue")


def tokens(line):
    return [m.group(0) for m in TOK.finditer(line)]


def wrapped(seg):
    #Whether one pair of parentheses already encloses the whole segment.
    #`(a) * (b)` starts with ( and ends with ) and is not wrapped.
    if not seg.startswith("(") or not seg.endswith(")"):
        return False
    d = 0
    for k, c in enumerate(seg):
        if c == "(":
            d += 1
        elif c == ")":
            d -= 1
            if not d:
                return k == len(seg) - 1
    return False


def unary(toks, i):
    #A sign or an address-of rather than a binary operator.
    j = i - 1
    while j >= 0 and toks[j].isspace():
        j -= 1
    if j < 0:
        return True
    p = toks[j]
    return not (p.isalnum() or p[0] in "_.\"'" or p in (")", "]"))


def fix_line(line):
    toks = tokens(line)
    out = list(toks)
    changed = False
    #Walk right to left so inserted parentheses do not disturb earlier indices.
    i = len(out) - 1
    while i >= 0:
        if i >= len(out):
            i = len(out) - 1
        t = out[i]
        if t not in NEEDS or unary(out, i):
            i -= 1
            continue
        #Scan the left operand back to the start of this depth.
        d = 0
        j = i - 1
        start = None
        risky = False
        while j >= 0:
            u = out[j]
            if u in ")]":
                d += 1
            elif u in "([":
                if d == 0:
                    start = j + 1
                    break
                d -= 1
            elif d == 0:
                if u in BREAK or u == "=" or u in WORDS or \
                   u in SHIFT and u != t:
                    start = j + 1
                    break
                if u in NEEDS[t]and not unary(out, j):
                    risky = True
            j -= 1
        if start is None:
            start = 0
        #The right operand first: it sits at higher indices, so wrapping it
        #leaves everything to the left of i where it was.
        d = 0
        j = i + 1
        end = None
        rrisky = False
        while j < len(out):
            u = out[j]
            if u in "([":
                d += 1
            elif u in ")]":
                if d == 0:
                    end = j
                    break
                d -= 1
            elif d == 0:
                if u in BREAK or u == "=" or u in WORDS or u in CMP or \
                   u in BITS or u in SHIFT:
                    end = j
                    break
                if u in RNEEDS[t] and not unary(out, j):
                    rrisky = True
            j += 1
        if end is None:
            end = len(out)
        if rrisky:
            rstart = i + 1
            while rstart < end and out[rstart].isspace():
                rstart += 1
            rseg = "".join(out[rstart:end]).strip()
            if rseg and not wrapped(rseg):
                while end > rstart and out[end - 1].isspace():
                    end -= 1
                out.insert(end, ")")
                out.insert(rstart, "(")
                changed = True
        if not risky:
            i -= 1
            continue
        seg = "".join(out[start:i]).strip()
        if not seg or wrapped(seg):
            i -= 1
            continue
        #Inserted, not replaced: the operand keeps its own line breaks.
        while start < i and out[start].isspace():
            start += 1
        out.insert(i, ") ")
        out.insert(start, "(")
        changed = True
        i = start
    if not changed:
        return line, 0
    return "".join(out), 1


def unused_wrap(text, indent):
    #Re-wrap a rewritten statement at the project's width, continuations
    #indented two tabs past the statement.
    out, line = [], indent + text.strip()
    cont = indent + "\t\t"
    while len(line.expandtabs(4)) > 78:
        cut = line.rfind(" ", 0, len(line) - (len(line.expandtabs(4)) - 78))
        if cut <= len(indent):
            break
        out.append(line[:cut])
        line = cont + line[cut + 1:].strip()
    out.append(line)
    return out


def run(path, write):
    src = open(path, encoding="latin-1").read().split("\n")
    hits, out, buf, first = 0, [], [], 0
    for num, line in enumerate(src, 1):
        code = line.split("//")[0]
        if not buf and not code.strip():
            out.append(line)
            continue
        if not buf:
            first = num
        buf.append(line)
        joined = " ".join(l.split("//")[0].strip() for l in buf)
        #A statement ends at a semicolon or a brace; a comment only line does
        #not start one.
        #A control header is its own statement, or the body would be folded
        #into it.
        head = re.match(r"(if|while|for|else if|switch)\s*\(", joined)
        done = joined.endswith((";", "{", "}", ":"))
        if head and joined.endswith(")") and \
           joined.count("(") == joined.count(")"):
            done = True
        if not done:
            continue
        #Fix the statement with its line breaks in place, so only the
        #parentheses change.
        body = "\n".join(l.split("//")[0] for l in buf)
        tails = [l[len(l.split("//")[0]):] for l in buf]
        fixed, n = fix_line(body)
        if n:
            hits += 1
            new = fixed.split("\n")
            if len(new) == len(buf):
                new = [a + b for a, b in zip(new, tails)]
            if write:
                out.extend(new)
            else:
                out.extend(buf)
                print("%s:%d: %s" % (path, first, joined[:96]))
                print("%s  -> %s" % (" " * len(path),
                                     " ".join(l.strip() for l in new)[:96]))
        else:
            out.extend(buf)
        buf = []
    out.extend(buf)
    if write and hits:
        open(path, "w", encoding="latin-1").write("\n".join(out))
    return hits


def suspects(path):
    #Line numbers whose statement is parsed differently by the two languages.
    src = open(path, encoding="latin-1").read().split("\n")
    out, buf, first = [], [], 0
    for num, line in enumerate(src, 1):
        code = line.split("//")[0]
        if not buf and not code.strip():
            continue
        if not buf:
            first = num
        buf.append(line)
        joined = " ".join(l.split("//")[0].strip() for l in buf)
        head = re.match(r"(if|while|for|else if|switch)\s*\(", joined)
        done = joined.endswith((";", "{", "}", ":"))
        if head and joined.endswith(")") and \
           joined.count("(") == joined.count(")"):
            done = True
        if not done:
            continue
        if fix_line("\n".join(l.split("//")[0] for l in buf))[1]:
            out.append((first, joined))
        buf = []

    return out


def main():
    args = sys.argv[1:]
    write = "--write" in args
    total = 0
    for f in [a for a in args if a != "--write"]:
        total += run(f, write)
    print("%d lines" % total)


if __name__ == "__main__":
    main()
