import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zcparen
#!/usr/bin/env python3
#Static checks for ZealC constructs the compiler rejects only at the point of
#use, where the reported file and line are often not the offending ones.
#
#Run before pushing sources into the guest. Each check exists because the
#failure it catches is expensive to read backwards from the compiler output:
#
#  continue   lexes as an undefined identifier; the error names the NEXT
#             statement's line, not the continue.
#  ternary    "Missing ')'" pointing at the '?', easiest to miss inside a
#             printf-style argument list where it reads as formatting.
#  odd $      an unpaired dollar opens a DolDoc command and swallows text to
#             '$'. A literal dollar must be doubled. When this truncates a
#             file the symbols it defined go missing and the error surfaces in
#             whichever LATER file first uses them, which looks like a stale
#             build or a missing include.
#
#Usage: zclint.py [--chain] FILE...   Exit 1 if anything is flagged.
#--chain adds the use-before-defined check and requires the COMPLETE include
#chain, in include order.
import re, sys

#TempleOS names ZealOS renamed, from src/System/Utils/ConversionScript.ZC.
#Writing HolyC from memory reaches for the old ones, and a host shim that
##defines the old name hides it until the guest compiles.
RENAMED = {
    "AMAlloc": "SysMAlloc", "AdamErr": "SysErr", "AdamLog": "SysLog",
    "CBGR48": "CBGR24", "CDbgInfo": "CDebugInfo", "CFreeLst": "CFreeList",
    "CHashGlblVar": "CHashGlobalVar", "DCColorChg": "DCColorChange", "DRV_SIGNATURE_VAL": "DRIVE_SIGNATURE_VAL",
    "DefineLstLoad": "DefineListLoad", "DirMk": "DirMake", "DrawStdMs": "DrawStdMouse",
    "Drv2Let": "Drive2Letter", "DrvChk": "DriveCheck", "DrvIsWritable": "DriveIsWritable",
    "DrvLock": "DriveLock", "DrvRep": "DriveRep", "DrvTextAttrGet": "DriveTextAttrGet",
    "DrvUnlock": "DriveUnlock", "ExtChg": "ExtChange", "ExtDft": "ExtDefault",
    "FifoI64Cnt": "FifoI64Count", "FifoI64Rem": "FifoI64Remove", "FifoU8Cnt": "FifoU8Count",
    "FifoU8Rem": "FifoU8Remove", "FileExtRem": "FileExtRemove", "FlushMsgs": "FlushMessages",
    "GetChar": "CharGet", "GetF64": "F64Get", "GetI64": "I64Get",
    "GetKey": "KeyGet", "GetMsg": "MessageGet", "GetStr": "StrGet",
    "GodBitsIns": "GodBitsInsert", "HTT_GLBL_VAR": "HTT_GLOBAL_VAR", "JobQue": "JobQueue",
    "KbdMsHndlr": "KbdMouseHandler", "LBEqu": "LBEqual", "Let2BlkDev": "Letter2BlkDev",
    "Let2Drv": "Letter2Drive", "Let2Let": "Letter2Letter", "LstMatch": "ListMatch",
    "LstSub": "ListSub", "MemCmp": "MemCompare", "MemCpy": "MemCopy",
    "MsSet": "MouseSet", "MsUpdate": "MouseUpdate", "MusicSettingsRst": "MusicSettingsReset",
    "PostMsg": "MessagePost", "PostMsgWait": "MessagePostWait", "QSort": "QuickSort",
    "QSortI64": "QuickSortI64", "QueDel": "QueueDel", "QueInit": "QueueInit",
    "QueIns": "QueueInsert", "QueRem": "QueueRemove", "RWF_IN_DOLLAR": "RAWF_IN_DOLLAR",
    "RWF_LAST_DOLLAR": "RAWF_LAST_DOLLAR", "RWF_SCROLL": "RAWF_SCROLL", "RWF_SHOW_DOLLAR": "RAWF_SHOW_DOLLAR",
    "RawDr": "RawDumpRegs", "RegDft": "RegDefault", "STD_DISTRO_DVD_CFG": "STD_DISTRO_DVD_CONFIG",
    "ScanChar": "CharScan", "ScanKey": "KeyScan", "ScanMsg": "MessageScan",
    "SndTaskEndCB": "SoundTaskEndCB", "StrCmp": "StrCompare", "StrCpy": "StrCopy",
    "StrFirstRem": "StrFirstRemove", "StrICmp": "StrICompare", "StrLastRem": "StrLastRemove",
    "StrNCmp": "StrNCompare", "StrNICmp": "StrNICompare", "UnusedStk": "UnusedStack",
    "WIG_TASK_DFT": "WIG_TASK_DEFAULT", "WinMsUpdate": "WinMouseUpdate",
}

def strip(line):
    #Drop line comments and string literals so their contents do not trip the
    #keyword checks. Dollar signs are checked on the raw line instead, since
    #the compiler acts on them inside comments too.
    out, i, n, instr = [], 0, len(line), False
    while i < n:
        c = line[i]
        if instr:
            if c == "\\": i += 2; continue
            if c == '"': instr = False
            i += 1; continue
        if c == '"': instr = True; i += 1; continue
        if c == "'":
            j = line.find("'", i + 1)
            i = n if j < 0 else j + 1
            continue
        if line.startswith("//", i): break
        out.append(c); i += 1
    return "".join(out)

def indent(s):
    n = 0
    for c in s:
        if c == "\t": n += 4
        elif c == " ": n += 1
        else: break
    return n

def check_dangling(lines):
    #A brace-less if/else/for/while whose body is more than one statement. The
    #second statement runs unconditionally, and when an else follows the
    #compiler reports "Missing expression at else" on a line that looks fine.
    #Costs a guest boot to diagnose, so it is caught here.
    out = []
    heads = re.compile(r"^\s*(\}?\s*else\s+if\s*\(.*\)|\}?\s*else|if\s*\(.*\)|"
                       r"for\s*\(.*\)|while\s*\(.*\))\s*$")
    for i, raw in enumerate(lines):
        code = strip(raw)
        if not heads.match(code): continue
        body = []
        for j in range(i + 1, min(i + 4, len(lines))):
            c = strip(lines[j])
            if not c.strip(): continue
            body.append((j, c))
            if len(body) == 2: break
        if len(body) < 2: continue
        (j1, c1), (j2, c2) = body
        if c1.strip().startswith("{") or c1.strip().startswith("//"): continue
        if indent(c1) <= indent(code): continue
        #Two consecutive statements at the same deeper indent, neither braced.
        if indent(c2) == indent(c1) and c1.rstrip().endswith(";") and \
           c2.rstrip().endswith(";"):
            out.append((j1 + 1, "dangling body",
                        "two statements under a brace-less %s; the second runs "
                        "unconditionally" % code.strip().split("(")[0].strip()))
    return out

#The ZealC compiler warns on a declared-and-never-read local or parameter, and
#that warning only surfaces at compile time. Deleting the code that used a
#variable while leaving its declaration behind is the usual way in.
TYPES = (r"U0|I64|Bool|F64|U8|I8|U16|I16|U32|I32|CTr\w+|CDC|CTask|CDoc")
DECL  = re.compile(r"^\s*(?:%s)\s+([^;]+);\s*$" % TYPES)
FNDEF = re.compile(r"^(?:%s)\s*\*?\s*(\w+)\s*\(" % TYPES)

def declarators(text):
    #Split on top-level commas only: a comma inside [] or () belongs to an
    #initialiser or a subscript, not to the declarator list.
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [d for d in out if d.strip()]

def declared_name(d, is_param):
    #A parameter carries its own type ("CDC *dc"); a body declarator does not
    #("i", "buf[16]", "n = 0"). So the name is the LAST word of a parameter
    #and the FIRST of a body declarator.
    d = d.split("=")[0].strip()
    words = re.findall(r"\w+", d)
    if not words:
        return None
    #An unnamed parameter is a type alone: "U0 F(CCtrl *, I64, I64, Bool down)".
    if is_param and len(words) == 1 and (re.fullmatch(TYPES, words[0]) or
                                         re.match(r"C[A-Z]", words[0])):
        return None
    name = words[-1] if is_param else words[0]
    if re.fullmatch(TYPES, name) or name.isdigit():
        return None
    return name

def check_unused(path):
    src = open(path, encoding="latin1").read().split("\n")
    bad, i = [], 0
    while i < len(src):
        m = FNDEF.match(src[i])
        if not m or src[i].rstrip().endswith(";"):
            i += 1
            continue
        j = i + 1
        while j < len(src) and not src[j].startswith("}"):
            j += 1
        head, body = src[i], src[i:j]
        names = []
        params = head[head.find("(") + 1:head.rfind(")")]
        for d in declarators(params):
            n = declared_name(d, True)
            if n:
                names.append(n)
        #Only the declaration block at the top of the body counts; a type name
        #further down is a cast or a call, not a declaration.
        for line in body[1:]:
            code = strip(line)
            dm = DECL.match(code)
            if dm:
                for d in declarators(dm.group(1)):
                    n = declared_name(d, False)
                    if n:
                        names.append(n)
            elif code.strip() and code.strip() != "{":
                break
        text = "\n".join(strip(l) for l in body)
        for n in names:
            if len(re.findall(r"\b%s\b" % re.escape(n), text)) < 2:
                bad.append((i + 1, "unused variable",
                            "'%s' is declared and never read; ZealC warns" % n))
        i = j + 1
    for num, kind, why in bad:
        print("%s:%d: %s: %s" % (path, num, kind, why))
    return len(bad)

def check_order(paths, prefix=None, macro=None):
    #ZealC is single pass: a function must be DEFINED before it is called. The
    #files are given in include order, so a call earlier in that order than its
    #definition is an error, and a call with no definition at all means the
    #definition was lost. Scoped to names with the app's own prefix so kernel
    #calls are not flagged.
    #Functions carry the TrX prefix; file-scope tables carry tr_x. Both go
    #missing the same way when an edit replaces a range of the file.
    PREFIX = re.compile(prefix or r"^(Tr[A-Z]|tr_[a-z])")
    MACRO  = re.compile(macro or r"^TR[A-Z0-9]*_[A-Z0-9_]+$")
    defn, calls = {}, []
    for fi, path in enumerate(paths):
        for num, raw in enumerate(open(path, encoding="latin1"), 1):
            code = strip(raw)
            #A definition: a type, then the name, then '(' for a function or
            #'[' or '=' or ';' for a file-scope variable.
            #"extern U0 Foo();" is the tree's forward-declaration idiom (see
            #DEStop in src/DE/DE.ZC). It satisfies the single-pass compiler,
            #so it counts as the definition point for ordering.
            m = re.match(r"\s*(?:public\s+)?(?:extern\s+)?"
                         r"(?:U0|I0|I64|U64|Bool|F32|F64|U8|I8|U16|I16"
                         r"|U32|I32|C\w+)"
                         r"\s*\*?\s*(\w+)\s*[\(\[=;,]",
                         code)
            if m and PREFIX.match(m.group(1)) and m.group(1) not in defn:
                defn[m.group(1)] = (fi, num)
            d = re.match(r"\s*#define\s+(\w+)", code)
            if d and MACRO.match(d.group(1)) and d.group(1) not in defn:
                defn[d.group(1)] = (fi, num)
            for c in re.finditer(r"\b(\w+)\s*[\(\[]", code):
                if PREFIX.match(c.group(1)):
                    calls.append((c.group(1), fi, num, path))
            #HolyC calls a no-argument function by naming it: "TrMenuSync;"
            #with no parens. Without this the commonest call form in this tree
            #is invisible to the check.
            b = re.match(r"\s*(\w+)\s*;\s*$", code)
            if b and PREFIX.match(b.group(1)):
                calls.append((b.group(1), fi, num, path))
            if not code.lstrip().startswith("#define"):
                for c in re.finditer(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]+)\b", code):
                  if MACRO.match(c.group(1)):
                    calls.append((c.group(1), fi, num, path))
    out = []
    for name, fi, num, path in calls:
        if name not in defn:
            out.append((path, num, "undefined",
                        "%s is called but never defined in the include chain"
                        % name))
        elif (fi, num) < defn[name]:
            out.append((path, num, "used before defined",
                        "%s is defined later; ZealC compiles in one pass"
                        % name))
    return out

def check_precedence(path):
    #ZealC binds the shifts tighter than * and +, and & ^ | tighter than + and
    #the comparisons. An expression that mixes those classes without
    #parentheses means one thing here and another in the C transliteration the
    #host harness tests, so it passes on the host and fails in the guest.
    return [(num, "precedence", "parenthesise: %s reads differently in C "
             "(utils/zctest/zcparen.py --write fixes it)" % text.strip()[:60])
            for num, text in zcparen.suspects(path)]


CLASS_DECL = re.compile(r'^\s*(C[A-Za-z0-9_]+)(\s*\*)?\s+(\*?)\s*'
                        r'([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*[;,)=]')
CLASS_PARAM = re.compile(r'(C[A-Za-z0-9_]+)\s*(\*)?\s*([A-Za-z_]\w*)')
CLASS_ASSIGN = re.compile(r'^\s*(\*?\s*[A-Za-z_][\w\.\[\]>\-+*/ ()]*?)'
                          r'\s*=\s*([^=].*?);\s*$')


def class_members(paths):
    #member -> (type, is_pointer, is_array). A pointer member and an array
    #member index differently, and an array OF pointers indexes to a pointer,
    #so all three have to be tracked separately or the check invents hits.
    out, cur = {}, None
    for path in paths:
        for raw in open(path, encoding="latin1"):
            line = strip(raw)
            m = re.match(r"\s*class\s+(C\w+)", line)
            if m:
                cur = m.group(1)
                out[cur] = {}
                continue
            if cur is None:
                continue
            if line.startswith("}"):
                cur = None
                continue
            mm = re.match(r"\s*(C?[A-Za-z0-9_]+)\s*(\*)?\s*(\*)?\s*(\w+)"
                          r"\s*(\[[^\]]*\])?\s*;", line)
            if mm:
                out[cur][mm.group(4)] = (mm.group(1),
                                         bool(mm.group(2) or mm.group(3)),
                                         bool(mm.group(5)))
    return out


def check_class_assign(path, classes):
    #ZealC has no whole-class assignment. "tmp = m->step[i];" with a class
    #local reports "Invalid lval" against the wrong token, so the reported
    #line is rarely the one to edit. Copy with MemCopy(&dst, &src, sizeof(C)).
    lines = open(path, encoding="latin1").readlines()
    bad, glob, depth = [], {}, 0

    for raw in lines:
        line = strip(raw)
        if depth == 0:
            m = CLASS_DECL.match(line)
            if m and m.group(1) in classes:
                glob[m.group(4)] = (m.group(1),
                                    bool(m.group(2) or m.group(3)),
                                    bool(m.group(5)))
        depth += line.count("{") - line.count("}")

    def denote(sym, expr):
        e = expr.strip()
        b = re.fullmatch(r"\*\s*([A-Za-z_]\w*)", e)
        if b:
            v = sym.get(b.group(1))
            return v[0] if v and v[1] and not v[2] else None
        b = re.fullmatch(r"([A-Za-z_]\w*)", e)
        if b:
            v = sym.get(b.group(1))
            return v[0] if v and not v[1] and not v[2] else None
        b = re.fullmatch(r"([A-Za-z_]\w*)\s*\[[^\]]*\]", e)
        if b:
            v = sym.get(b.group(1))
            if v and (v[1] or v[2]) and not (v[1] and v[2]):
                return v[0]
            return None
        #member chains of any depth: p->a[i].b.c . each step resolves to a
        #class or the chain is not a class instance.
        b = re.match(r"^([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*(?=(?:->|\.))", e)
        if not b:
            return None
        base = sym.get(b.group(1))
        if not base:
            return None
        ty, ptr, arr = base
        if b.group(2):
            if ptr and arr:
                return None
            if not (ptr or arr):
                return None
        rest = e[b.end():]
        while rest:
            step = re.match(r"^\s*(?:->|\.)\s*(\w+)\s*(\[[^\]]*\])?", rest)
            if not step:
                return None
            mem = classes.get(ty, {}).get(step.group(1))
            if not mem:
                return None
            ty, ptr, arr = mem
            if step.group(2):
                if ptr and arr:
                    return None
                if not (ptr or arr):
                    return None
            elif ptr or arr:
                return None
            rest = rest[step.end():]
        return ty if ty in classes else None

    sym, depth = dict(glob), 0
    for num, raw in enumerate(lines, 1):
        line = strip(raw)
        if depth == 0:
            fn = re.match(r"^\s*(?:public\s+)?[A-Za-z_]\w*\s*\*?\s*"
                          r"[A-Za-z_]\w*\s*\((.*)\)\s*$", line)
            if fn:
                #locals are function scoped; carrying them across functions
                #leaks a type onto a same-named local and invents hits
                sym = dict(glob)
                for p in fn.group(1).split(","):
                    pm = CLASS_PARAM.search(p)
                    if pm and pm.group(1) in classes:
                        sym[pm.group(3)] = (pm.group(1), bool(pm.group(2)),
                                            False)
        else:
            m = CLASS_DECL.match(line)
            if m and m.group(1) in classes:
                sym[m.group(4)] = (m.group(1),
                                   bool(m.group(2) or m.group(3)),
                                   bool(m.group(5)))
            m = CLASS_ASSIGN.match(line)
            if m and not any(o in line for o in ("==", "!=", "<=", ">=")):
                ty = denote(sym, m.group(1))
                if ty and denote(sym, m.group(2)) == ty:
                    bad.append((num, "class assignment",
                                "ZealC cannot assign a whole class; use "
                                "MemCopy(&dst, &src, sizeof(%s))" % ty))
        depth += line.count("{") - line.count("}")
        if depth < 0:
            depth = 0
    return bad


def check(path, classes=None):
    bad = []
    lines = open(path, encoding="latin1").readlines()
    bad += check_dangling(lines)
    if classes:
        bad += check_class_assign(path, classes)
    for num, raw in enumerate(lines, 1):
        code = strip(raw)
        if re.search(r"\bcontinue\w*", code):
            bad.append((num, "continue", "ZealC has no continue; guard the body or goto a label at the loop end"))
        #sizeof takes a type or a named object. Through a pointer it panics the
        #compiler rather than reporting an error.
        if re.search(r"\bsizeof\s*\(\s*\w+\s*->", code):
            bad.append((num, "sizeof through pointer",
                        "ZealC panics on sizeof(p->m); name the extent as a "
                        "macro and multiply by the element size"))
        for name in re.findall(r"\b[A-Z]\w{4,}\b", code):
            if name in RENAMED:
                bad.append((num, "TempleOS name",
                            "%s is %s in ZealOS" % (name, RENAMED[name])))
        if "?" in code:
            bad.append((num, "ternary", "ZealC has no ?: ; use if/else"))
        #DolDoc commands come in pairs, $CMD...$, and $$ is an escaped literal.
        #What breaks a file is an ODD number of unescaped '$' on the line: the
        #last one opens a command that swallows everything after it. Counting
        #runs instead flags every legitimate $LK,"..."$ link.
        if raw.replace("$$", "").count("$") % 2:
            bad.append((num, "unbalanced $",
                        "odd number of '$' opens a DolDoc command; "
                        "a literal dollar must be written $$"))
        #A single '$' before a hex digit is a hardware register written the
        #NESdev way. The odd-run rule above misses the common case, because a
        #line naming two registers has an even count and still opens and
        #closes a DolDoc command around everything between them.
        if re.search(r"(?<!\$)\$[0-9A-Fa-f]{2,4}\b(?!\$)", raw):
            bad.append((num, "register literal",
                        "$ before hex opens a DolDoc command; write 0x1234"))
    for num, kind, why in bad:
        print("%s:%d: %s: %s" % (path, num, kind, why))
    return len(bad)

#The cross-file check needs the WHOLE include chain in order; run against a
#subset it reports every symbol defined elsewhere as undefined. --chain says
#the caller passed the complete list.
#--prefix picks which symbols the order check owns. Default is YTracker's; the
#desktop passes its own. Kernel and System names must stay out of it or every
#call is reported undefined.
args   = sys.argv[1:]
chain  = "--chain" in args
prefix = None
macro  = None
if "--prefix" in args:
    i = args.index("--prefix")
    prefix = args[i + 1]
    del args[i:i + 2]
if "--macro" in args:
    i = args.index("--macro")
    macro = args[i + 1]
    del args[i:i + 2]
files = [a for a in args if a not in ("--chain", "--prec")]

n = 0
#--prec is for the codecs only. Native ZealC code writes `a << 4 + a >> 4` and
#means it: the check would report an idiom that is correct here and wrong only
#in a C transliteration.
prec = "--prec" in args
#the class map is built over every file given, so a class declared in one file
#is still known when its instances are assigned in another
class_map = class_members(files)
for f in files:
    n += check(f, class_map)
    n += check_unused(f)
    if prec:
        for num, kind, why in check_precedence(f):
            print("%s:%d: %s: %s" % (f, num, kind, why))
            n += 1
if chain:
    for path, num, kind, why in check_order(files, prefix, macro):
        print("%s:%d: %s: %s" % (path, num, kind, why))
        n += 1
if n:
    print("%d issue(s)" % n)
sys.exit(1 if n else 0)
