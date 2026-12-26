"""uasm.py GUEST [SEED]: check the unassembler against llvm-mc.

A live guest unassembles random words of every form in A64Tables.ZC, random words, and its own
kernel and compiler. Every line is assembled by llvm-mc and must give the word back. Prints how many
words differ by mnemonic. Aliases llvm-mc encodes another way are among them.
"""
import collections
import random
import re
import struct
import subprocess
import sys
import time

from guest import REPO, WORK, dbg, folder, text

FIELDS = {    # low bit, width; as A64V_* in A64Tables.ZC
    'RD': (0, 5), 'RN': (5, 5), 'RM': (16, 5), 'RA': (10, 5), 'RT2': (10, 5), 'IMM12': (10, 12),
    'IMM16': (5, 16), 'IMM9': (12, 9), 'IMM7': (15, 7), 'IMM6': (10, 6), 'IMM19': (5, 19),
    'IMM26': (0, 26), 'IMM14': (5, 14), 'IMM4': (8, 4), 'COND': (12, 4), 'SHTYPE': (22, 2),
    'OPTION': (13, 3), 'S': (12, 1), 'HW': (21, 2), 'N': (22, 1), 'IMMR': (16, 6), 'IMMS': (10, 6),
    'SYSREG': (5, 15), 'ADRLO': (29, 2), 'ADRHI': (5, 19), 'B5': (31, 1), 'B40': (19, 5),
    'SH12': (22, 1), 'IMM3': (10, 3), 'NZCV': (0, 4), 'IMM5': (16, 5)}
KINDS = {k: v.split() for k, v in (x.split(':') for x in '''
0:|XA:RA|WA:RA|DA:RA|XT2:RT2|WT2:RT2|DT2:RT2|XS:RM|WS:RM|XDSP:RD|WDSP:RD|XNSP:RN|WNSP:RN|
IMM12:IMM12 SH12|IMM16:IMM16|IMM6:IMM6|IMM4:IMM4|IMM5:IMM5|IMM16SH:HW|LIMM:N IMMR IMMS|IMMR:IMMR|
IMMS:IMMS|LSLIMM:IMMR IMMS|LSRIMM:IMMR IMMS|ASRIMM:IMMR IMMS|SHIFT:SHTYPE IMM6|BITNUM:B5 B40|
COND:COND|NZCV:NZCV|SYSREG:SYSREG|SYSOP:SYSREG|REL26:IMM26|REL19:IMM19|REL14:IMM14|LIT19:IMM19|
ADR:ADRLO ADRHI|ADRP:ADRLO ADRHI|EXTX:OPTION IMM3|EXTW:OPTION IMM3|MEMU:RN IMM12|MEMS:RN IMM9|
MEMPRE:RN IMM9|MEMPOST:RN IMM9|MEMR:RN RM OPTION S|MEMP:RN IMM7|MEMPPRE:RN IMM7|MEMPPOST:RN IMM7|
MEMB:RN'''.replace('\n', '').split('|'))}
for reg, field in (('D', 'RD'), ('N', 'RN'), ('M', 'RM')):
    for width in 'XWDS':
        KINDS[width + reg] = [field]


def forms():
    """(base, mask of the operand bits) of every table row."""
    t = open(REPO + '/src/Compiler/A64Tables.ZC', encoding='latin1').read()
    rows = re.findall(r'\{\s*(?:"\w+"|NULL),\s*(0x[0-9A-F]+),\s*[\w |]+,\s*\d+,\s*\d+,'
                      r'\s*(\w+),\s*(\w+),\s*(\w+),\s*(\w+),\s*\w+\s*\}',
                      t[t.index('CA64Form a64_form_table'):])
    assert len(rows) == int(re.search(r'A64_FORMS_NUM\s+(\d+)', t)[1])
    for base, *args in rows:
        mask = 0
        for f in [f for a in args for f in KINDS[a.replace('A64T_', '')]]:
            low, width = FIELDS[f]
            mask |= (1 << width) - 1 << low
        yield int(base, 16), mask & ~int(base, 16)


PROGRAM = '''"UA\\n";
U8 *ua_hex = "%s", *ua_buf = MAlloc(12 * 1024 * 1024);
I64 ua_len = 0, ua_n = 0;
I64 UACmp(I64 a, I64 b)
{
	return a - b;
}
U0 UA()
{
	I64	 i, n = 0, *a = MAlloc(sizeof(I64) * 400000);
	U32	*p, w;
	U8	 buf[1024], num[16], *ptr;

	num[0] = '0'; num[1] = 'x'; num[10] = 0;
	for (i = 0; ua_hex[i]; i += 8)
	{
		MemCopy(num + 2, ua_hex + i, 8);
		a[n++] = Str2I64(num);
	}
	for (i = 0; i < 20000; i++)
		a[n++] = RandU32;
	p = 0x40000800;
	for (i = 0; i < 0x69000 / 4; i++)
		a[n++] = p[i];
	p = &U(U8 *) - 0x40000;
	for (i = 0; i < 0x90000 / 4; i++)
		a[n++] = p[i];
	QuickSortI64(a, n, &UACmp);
	for (i = 0; i < n; i++)
		if (!i || a[i] != a[i - 1])
		{
			w = a[i];
			ptr = &w;
			Ui(buf, &ptr,,, TRUE);
			ua_len += StrLen(StrPrint(ua_buf + ua_len, "%%08X %%s", w, buf));
			ua_n++;
		}
	"%%d words %%d bytes at %%X\\n", ua_n, ua_len, ua_buf;
}
UA;
"UA done\\n";
'''


def llvm(args, inp):
    return subprocess.run(['llvm-mc', '--triple=aarch64', '-mattr=+v8a'] + args, input=inp,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)


def signed(v, width):
    v &= (1 << width) - 1
    return v - (v >> width - 1 << width)


def for_llvm(w, x):
    """One unassembled line in llvm-mc's syntax: # before numbers, displacements for addresses."""
    x = re.sub(r'\$LK,[^$]*\$', 'TARGET', x)
    op, _, args = x.partition(' ')
    args = args.strip()
    cond = re.match(r'B(?!LR|IC|FM|RK)[A-Z]{2}$', op)
    if op in ('B', 'BL'):
        args = str(signed(w, 26) * 4)
    elif cond:
        op, args = 'b.' + op[1:], str(signed(w >> 5, 19) * 4)
    elif re.match(r'CBN?Z$|TBN?Z$|ADRP?$', op) or op == 'LDR' and '[' not in args:
        rel = signed(w >> 5, 14) * 4 if op[0] == 'T' else signed(w >> 5, 19) * 4
        if op[:2] == 'AD':
            rel = signed((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21) * (4096 if op == 'ADRP' else 1)
        args = ','.join(args.split(',')[:-1] + [str(rel)])
    elif op in ('DAIFSET', 'DAIFCLR'):
        op, args = 'msr', op + ',' + args
    args = re.sub(r'(?<![A-Za-z0-9_#])(-?(?:0x[0-9A-Fa-f]+|\d+))', r'#\1', args)
    return (op + ' ' + args).lower()


d = folder(sys.argv[1])
random.seed(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
words = {b | random.getrandbits(32) & m for b, m in forms() for _ in range(20)} | {b for b, _ in forms()}
name = WORK + '/out/UA.ZC'
open(name, 'w').write(PROGRAM % ''.join('%08X' % w for w in sorted(words)))
dbg.act(d, 'exe ' + name)
for _ in range(90):
    time.sleep(1)
    m = re.findall(r'(\d+) words (\d+) bytes at ([0-9A-F]+)\s+UA done', text(d))
    if m:
        break
size, at = int(m[-1][1]), int(m[-1][2], 16)
known, unknown = [], 0
for l in dbg.Core(d).rd(at, size).decode('latin1').split('\n')[:-1]:
    if l[9:].strip().startswith('DU32'):
        unknown += 1
    else:
        known.append((int(l[:8], 16), for_llvm(int(l[:8], 16), l[9:].strip())))
r = llvm(['--show-encoding'], ''.join('L%d:\n%s\n' % (i, s) for i, (_, s) in enumerate(known)))
back, cur = {}, None
for l in r.stdout.split('\n'):
    m = re.match(r'L(\d+):', l)
    if m:
        cur = int(m[1])
    m = re.search(r'encoding: \[([^\]]+)\]', l)
    if m:
        back[cur] = struct.unpack('<I', bytes(int(x, 0) for x in m[1].split(',')))[0]
print(len(known), 'words unassembled,', unknown, 'shown as DU32')
bad = collections.OrderedDict()
for i, (w, s) in enumerate(known):
    if back.get(i) != w:
        bad.setdefault(s.split()[0] + ('' if i in back else ' refused'), []).append(
            '%08X "%s" -> %s' % (w, s, '%08X' % back[i] if i in back else 'error'))
print(sum(map(len, bad.values())), 'differ')
for k, v in bad.items():
    print('%5d %-14s %s' % (len(v), k, v[0]))
