#!/usr/bin/env python3
#Report calls with no definition anywhere in an include chain.
#
#  utils/zctest/zcsyms.py --prefix "H264|Vp8|Vp9|MP4|Mkv" chain.ZC... -- caller.ZC...
#
#ZealC resolves a call at compile time, so a missing definition is a compile
#error rather than a link error, and the file that fails is the caller. An
#edit that replaces a span of one file and drops a function with it therefore
#surfaces somewhere else entirely, or as a fault in the guest.
#
#  --order   also require the definition to come EARLIER in the chain
#
#The compiler is single pass: a call resolves only against what it has already
#read. A definition sitting in a later file is still "Undefined identifier",
#which is why headers carry extern declarations for callbacks. Pass the files
#in build order for this to mean anything.
import re, sys

DEF = re.compile(r"^(?:public\s+)?(?:U0|Bool|F64|[UI](?:8|16|32|64)|C\w+)"
                 r"\s*\*?\s*(\w+)\s*\(", re.M)
#An extern declaration makes a name usable before its definition is read.
EXT = re.compile(r"^(?:public\s+)?extern\s+"
                 r"(?:U0|Bool|F64|[UI](?:8|16|32|64)|C\w+)"
                 r"\s*\*?\s*(\w+)\s*\(", re.M)


def defined(paths):
    out = set()
    for p in paths:
        try:
            src = open(p, encoding="latin-1").read()
        except FileNotFoundError:
            continue
        out |= set(DEF.findall(src))
    return out


args = sys.argv[1:]
order = "--order" in args
args = [a for a in args if a != "--order"]
prefix = "H264|Vp8|Vp9|MP4|Mkv"
if args and args[0] == "--prefix":
    prefix = args[1]
    args = args[2:]
chain = args[:args.index("--")] if "--" in args else args
callers = args[args.index("--") + 1:] if "--" in args else []

have = defined(chain)
#A macro invocation looks like a call; the names are upper case.
call = re.compile(r"\b((?:%s)\w*)\s*\(" % prefix)
MACRO = re.compile(r"^[A-Z0-9_]+$")
bad = []
for p in chain + callers:
    try:
        src = open(p, encoding="latin-1").read()
    except FileNotFoundError:
        continue
    for num, line in enumerate(src.split("\n"), 1):
        code = line.split("//")[0]
        for name in call.findall(code):
            if name not in have and not MACRO.match(name):
                bad.append((p, num, name))

for p, num, name in bad:
    print("%s:%d: %s has no definition in the chain" % (p, num, name))

late = []
if order:
    #Walk line by line so a definition earlier in the SAME file counts: ZealC
    #needs define-before-use inside a file too. A definition or an extern
    #declaration is not a call, even though both end in "name(".
    seen = set()
    for p in chain:
        try:
            src = open(p, encoding="latin-1").read()
        except FileNotFoundError:
            continue
        for num, line in enumerate(src.split("\n"), 1):
            code = line.split("//")[0]
            d = DEF.match(code) or EXT.match(code)
            if d:
                seen.add(d.group(1))
                continue
            for name in call.findall(code):
                if name in have and name not in seen and not MACRO.match(name):
                    late.append((p, num, name))
    for p, num, name in late:
        print("%s:%d: %s used before it is defined or extern-declared"
              % (p, num, name))
    print("%d out of order" % len(late))

print("%d missing" % len(bad))
sys.exit(1 if bad or late else 0)
