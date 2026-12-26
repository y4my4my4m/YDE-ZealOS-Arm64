#!/usr/bin/env python3
"""Run compiled AArch64 kernel functions from a core under qemu-aarch64.

call(core, name, rows) pushes each row of 64-bit arguments the ZealC way, calls
the function and returns what it left in x0. Functions that touch system
registers (Fs, DAIF) trap in user mode.

  a64unit.py DIR            check the F64 routines
"""
import decimal, functools, importlib.util, math, os, random, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('a64dbg', os.path.join(HERE, 'a64dbg.py'))
a64dbg = importlib.util.module_from_spec(_s)
_s.loader.exec_module(a64dbg)

IMAGE, IMAGE_LEN = 0x40000000, 0x400000		# the kernel module
DRIVER, TABLE, STACK = 0x50000000, 0x51000000, 0x60000000
STACK_LEN = 0x100000

# ZealC functions keep x19-x26, so the driver's state lives there. The literals
# are the function, arguments per row, rows, argument table and result table.
DRIVER_SRC = """
	ldr	x19, 9f
	ldr	x20, 9f+8
	ldr	x21, 9f+16
	ldr	x22, 9f+24
	ldr	x23, 9f+32
1:	mov	x24, sp
	mov	x1, x20
2:	cbz	x1, 3f
	sub	x1, x1, #1
	ldr	x0, [x22, x1, lsl #3]
	str	x0, [sp, #-8]!
	b	2b
3:	blr	x19
	mov	x1, sp
	sub	x1, x1, x24
	mov	sp, x24
	stp	x0, x1, [x23], #16
	add	x22, x22, x20, lsl #3
	subs	x21, x21, #1
	b.ne	1b
	mov	x0, #1
	ldr	x1, 9f+32
	sub	x2, x23, x1
	mov	x8, #64		// write
	svc	#0
	mov	x0, #0
	mov	x8, #93		// exit
	svc	#0
	.p2align 3
9:	.quad	0, 0, 0, 0, 0
"""


@functools.cache
def driver():
    with tempfile.TemporaryDirectory() as d:
        o, b = os.path.join(d, 'o'), os.path.join(d, 'b')
        subprocess.run(['clang', '--target=aarch64-linux-gnu', '-x', 'assembler', '-c', '-', '-o', o],
                       input=DRIVER_SRC.encode(), check=True)
        subprocess.run(['llvm-objcopy', '-O', 'binary', o, b], check=True)
        return open(b, 'rb').read()[:-40]


def call(core, name, rows):
    fn = name if isinstance(name, int) else core.resolve(name)
    if not fn:
        raise SystemExit('no symbol ' + str(name))
    n = len(rows[0])
    res = TABLE + 8 * n * len(rows)
    drv = driver() + struct.pack('<5Q', fn, n, len(rows), TABLE, res)
    tab = b''.join(struct.pack('<%dQ' % n, *[a & (1 << 64) - 1 for a in r]) for r in rows)
    segs = [(IMAGE, core.rd(IMAGE, IMAGE_LEN), IMAGE_LEN), (DRIVER, drv, len(drv)),
            (TABLE, tab, len(tab) + 16 * len(rows) + 0x1000),
            (STACK - STACK_LEN, b'', STACK_LEN)]
    hdr = 64 + 56 * len(segs)
    off, ph, body = (hdr + 0xFFF) & ~0xFFF, b'', b''
    for va, data, memsz in segs:
        ph += struct.pack('<IIQQQQQQ', 1, 7, off + len(body), va, va, len(data), memsz, 0x1000)
        body += data + bytes(-len(data) & 0xFFF)
    eh = b'\x7fELF\x02\x01\x01' + bytes(9) + struct.pack(
        '<HHIQQQIHHHHHH', 2, 183, 1, DRIVER, 64, 0, 0, 64, 56, len(segs), 64, 0, 0)
    with tempfile.NamedTemporaryFile(suffix='.elf', delete=False) as f:
        f.write((eh + ph).ljust((hdr + 0xFFF) & ~0xFFF, b'\0') + body)
    try:
        os.chmod(f.name, 0o755)
        p = subprocess.run(['qemu-aarch64', f.name], capture_output=True, timeout=60)
    finally:
        os.unlink(f.name)
    out = struct.unpack('<%dQ' % (len(p.stdout) // 8), p.stdout)
    if len(out) != 2 * len(rows):
        raise SystemExit('%s: driver died, rc %d %s' % (name, p.returncode, p.stderr.decode()[:300]))
    # The driver stands in for the caller, so the callee leaves SP where it was.
    bad = [i for i in range(len(rows)) if out[2 * i + 1]]
    if bad:
        raise SystemExit('%s: SP off by %d' % (name, out[2 * bad[0] + 1]))
    return out[::2]


def d2q(d):
    return struct.unpack('<Q', struct.pack('<d', d))[0]


def q2d(q):
    return struct.unpack('<d', struct.pack('<Q', q))[0]


decimal.getcontext().prec = 60
D = decimal.Decimal
PI = D('3.14159265358979323846264338327950288419716939937510582097494459230781640628621')


def sin(x):
    """sin of a Decimal, by reduction mod 2 pi and Taylor"""
    with decimal.localcontext() as c:
        c.prec = 90
        x = x.remainder_near(2 * PI)
        s = t = x
        k = 1
        while abs(t) > D(10) ** -60:
            t = -t * x * x / ((k + 1) * (k + 2))
            k += 2
            s += t
        return s


def ulps(got, want):
    """Distance in units in the last place. want is a float or a Decimal."""
    w = float(want)
    if got == w and not isinstance(want, D) or got != got and w != w:
        return 0
    if math.isinf(got) or math.isinf(w) or got != got or w != w:
        return 0 if got == w else math.inf
    return float(abs(D(got) - D(want)) / D(math.ulp(w)))


def fmod(a, b):
    return math.nan if math.isinf(a) or not b else math.fmod(a, b)


def main():
    core = a64dbg.Core(sys.argv[1])
    R = random.Random(1)
    u = R.uniform
    n = 600
    wide = [math.ldexp(u(1, 2), R.randrange(-1000, 1000)) for _ in range(n)]
    near = [u(0.5, 2) for _ in range(n)]
    ang = [u(-10, 10) for _ in range(n)] + [u(-1e5, 1e5) for _ in range(n)] + \
        [k * math.pi / 2 for k in range(-40, 40)] + [1e-300, -1e-9]
    big = [u(-1e15, 1e15) for _ in range(n)] + [u(-1e9, 1e9) for _ in range(n)] + \
        [k * math.pi / 2 for k in range(1 << 20, 1 << 45, 0x5555555555)] + [math.ldexp(1, i) for i in range(20, 53)]
    tiny = [math.ldexp(u(1, 2), R.randrange(-1074, -1000)) for _ in range(n)]
    nan, inf = math.nan, math.inf
    ten = [float('1e%d' % i) for i in range(-307, 309)]
    two = [math.ldexp(1, i) for i in range(-1074, 1024)]
    sx = [u(-20, 20) for _ in range(n)] + [u(-708, 709) for _ in range(n)] + [0.0, 1.0]
    ln2 = D(2).ln()
    T = [	# name, arguments, reference, allowed units in the last place
        ('A64Exp', [(a,) for a in sx], lambda a: D(a).exp(), .6),
        ('A64Exp', [(-800.0,), (800.0,)], lambda a: 0.0 if a < 0 else math.inf, 0),
        ('A64Ln', [(a,) for a in wide + near], lambda a: D(a).ln(), .6),
        ('A64Ln', [(0.0,), (-0.0,), (-1.0,), (1.0,)],
         lambda a: -math.inf if a == 0 else math.nan if a < 0 else 0.0, 0),
        ('A64Log2', [(a,) for a in wide + near], lambda a: D(a).ln() / ln2, .6),
        ('A64Log2', [(a,) for a in two], lambda a: float(math.frexp(a)[1] - 1), 0),
        ('A64Log10', [(a,) for a in wide + near], lambda a: D(a).log10(), .6),
        ('A64Log10', [(a,) for a in ten], lambda a: float(round(math.log10(a))), 0),
        ('A64Pow10', [(float(i),) for i in range(-307, 309)], lambda a: D(10) ** int(a), .6),
        ('A64Pow10', [(float(i),) for i in range(23)], lambda a: float(10 ** int(a)), 0),
        ('A64Pow', [(u(0.01, 100), u(-50, 50)) for _ in range(n)], lambda a, b: D(a) ** D(b), .6),
        ('A64Pow', [(float(R.randrange(-30, 30) or 1), float(R.randrange(0, 11))) for _ in range(n)], math.pow, 0),
        ('A64SinQ', [(a, 0) for a in ang], lambda a, q: sin(D(a)), 1),
        ('A64SinQ', [(a, 1) for a in ang], lambda a, q: sin(D(a) + PI / 2), 1),
        ('A64Tan', [(a,) for a in ang], lambda a: sin(D(a)) / sin(D(a) + PI / 2), 2),
        ('A64SinQ', [(a, 0) for a in big], lambda a, q: sin(D(a)), 20),
        ('A64SinQ', [(a, 1) for a in big], lambda a, q: sin(D(a) + PI / 2), 20),
        ('A64Tan', [(a,) for a in big], lambda a: sin(D(a)) / sin(D(a) + PI / 2), 20),
        ('A64ATan', [(a,) for a in ang + wide + near + [inf, -inf, nan]], math.atan, 1.5),
        ('A64Arg', [(u(-5, 5), u(-5, 5)) for _ in range(n)] + [(-1.0, 0.0), (0.0, 1.0), (0.0, -1.0), (nan, 1.0), (1.0, nan)] +
         [(a, b) for a in (0.0, -0.0, inf, -inf) for b in (0.0, -0.0, inf, -inf)],
         lambda x, y: math.atan2(y, x), 2),
        ('A64FMod', [(u(-1e6, 1e6), u(-50, 50)) for _ in range(n)] + [(1e300, 7.0), (5.5, 5.5), (-7.0, 2.0)] +
         list(zip(wide, tiny)) + list(zip(tiny, reversed(tiny))) + list(zip(wide, reversed(wide))) +
         [(a, b) for a in (0.0, -1.5, inf, nan, 5e-324) for b in (0.0, 5e-324, -1.0, inf, nan)], fmod, 0),
        ('A64SinQ', [(a, q) for a in (nan, inf, -inf) for q in (0, 1)], lambda a, q: nan, 0),
        ('A64Tan', [(nan,), (inf,)], lambda a: nan, 0),
        ('A64Exp', [(nan,), (inf,), (-inf,)], lambda a: 0.0 if a < 0 else a, 0),
        ('A64Pow10', [(nan,), (inf,), (-inf,)], lambda a: 0.0 if a < 0 else a, 0),
        ('A64Ln', [(nan,), (inf,), (-inf,)], lambda a: nan if a < 0 else a, 0),
        ('A64Pow', [(nan, 2.0), (2.0, nan), (nan, 0.0), (0.0, nan), (inf, 1.0), (inf, -1.0), (0.0, 3.0)],
         lambda a, b: 1.0 if not b else 0.0 if not a or a == inf and b < 0 else a + b, 0),
        ('Floor', [(u(-1e6, 1e6),) for _ in range(n)] + [(-0.5,), (2.0,)], lambda a: float(math.floor(a)), 0),
        ('Ceil', [(u(-1e6, 1e6),) for _ in range(n)], lambda a: float(math.ceil(a)), 0),
        ('Trunc', [(u(-1e6, 1e6),) for _ in range(n)], lambda a: float(math.trunc(a)), 0),
        ('A64Sign', [(-2.0,), (0.0,), (-0.0,), (3.0,), (5e-324,), (inf,), (-inf,), (nan,)],
         lambda a: float((a > 0) - (a < 0)), 0),
    ]
    rc = 0
    for name, rows, ref, tol in T:
        got = call(core, name, [[d2q(a) if isinstance(a, float) else a for a in r] for r in rows])
        w = []
        for g, r in zip(got, rows):
            g, want = q2d(g), ref(*r)
            w.append((ulps(g, want), r, g, float(want)))
        e, r, g, want = max(w, key=lambda t: t[0])
        nbad = sum(t[0] > tol for t in w)
        rc |= nbad > 0
        print('%-9s %5d  worst %-8.3g %s' % (name, len(rows), e,
              'ok' if not nbad else 'BAD %d: %s gives %r, want %r' % (nbad, r, g, want)))
    return rc


if __name__ == '__main__':
    sys.exit(main())
