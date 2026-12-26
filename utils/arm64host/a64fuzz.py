#!/usr/bin/env python3
"""Write a random ZealC program whose output is the same on every target.

  a64fuzz.py SEED [FUNCTIONS [TRACE]] > FZ<SEED>.ZC

TRACE names one function to run alone, with every hashed value printed.

Run the file on x86 and on AArch64 and compare. Each function prints its number,
its result and a hash of all globals.

Left out, because x86 traps there or its result depends on operand placement:
  divisors of zero;
  F64 values not rounded by FzB(), since x87 keeps 64 bits of mantissa;
  narrow locals in registers, which keep 64 bits;
  a cast of x op identity, which cuts only an operand still in memory;
  & | ^ of a narrow variable with one bit outside its type, done as BT on memory;
  |= &= ^= of one bit under 1 << 32, which clears the rest of a register;
  LOCK on a local, through a pointer or with a large constant;
  a second use of a variable the statement also steps;
  a constant in the middle of a chained comparison that decides a branch.
"""
import random
import re
import sys

INTS = ['U8', 'I8', 'U16', 'I16', 'U32', 'I32', 'I64', 'U64']
SUBS = {'u8': 8, 'i8': 8, 'u16': 4, 'i16': 4, 'u32': 2, 'i32': 2}

HEAD = '''class CFz
{
	I64	 a;
	U8	 b;
	I16	 c;
	U32	 d;
	F64	 f;
	I32	 e[4];
	I8	 g;
	U64	 h;
	CFz	*next;
	I64	(*fn)(I64 a, I64 b);
};

class CFzIn
{
	U8	 o;
	I32	 z[3];
	U16	 s;
};

class CFzOut
{
	I16		 t;
	CFzIn	 in[2];
	I64		 u;
};

I64	 fz_g[4], fz_ga[8];
U8	 fz_u8, fz_u8a[8];
I8	 fz_i8, fz_i8a[8];
U16	 fz_u16, fz_u16a[8];
I16	 fz_i16, fz_i16a[8];
U32	 fz_u32, fz_u32a[8];
I32	 fz_i32, fz_i32a[8];
U64	 fz_u64, fz_u64a[8];
F64	 fz_f[4];
CFz	 fz_c[3];
CFzOut fz_o[2];
I32	 fz_m[3][4];
U8	 fz_m3[2][3][5], fz_buf[512];
I64	 fz_sum, fz_n, fz_zero;
Bool fz_trace;

I64 FzP0(I64 a, I64 b)
{
	return a * 3 - b;
}

U0 FzFill(U8 *b, I64 n, I64 s)
{
	while (n--)
	{
		s = s * 6364136223846793005 + 1442695040888963407;
		*b++ = s >> 40;
	}
}

U0 FzInit(I64 s)
{
	I64 i;

	for (i = 0; i < 4; i++)
	{
		s = s * 6364136223846793005 + 1442695040888963407;
		fz_g[i] = s >> 16 * (i & 3);
		fz_f[i] = ToF64(s >> 48) / 64.0;
	}
	for (i = 0; i < 8; i++)
	{
		s = s * 6364136223846793005 + 1442695040888963407;
		fz_ga[i]	= s;
		fz_u8a[i]	= s >> 8;
		fz_i8a[i]	= s >> 16;
		fz_u16a[i]	= s >> 20;
		fz_i16a[i]	= s >> 24;
		fz_u32a[i]	= s >> 28;
		fz_i32a[i]	= s >> 30;
		fz_u64a[i]	= s << 3;
	}
	fz_u8  = s >> 40; fz_i8  = s >> 33;
	fz_u16 = s >> 31; fz_i16 = s >> 29;
	fz_u32 = s >> 27; fz_i32 = s >> 25;
	fz_u64 = s;
	MemSet(fz_c, 0, sizeof(CFz) * 3);
	for (i = 0; i < 3; i++)
	{
		s = s * 6364136223846793005 + 1442695040888963407;
		fz_c[i].a	 = s;
		fz_c[i].b	 = s >> 9;
		fz_c[i].c	 = s >> 17;
		fz_c[i].d	 = s >> 21;
		fz_c[i].f	 = ToF64(s >> 50);
		fz_c[i].e[0] = s >> 5;
		fz_c[i].e[1] = s >> 15;
		fz_c[i].e[2] = s >> 25;
		fz_c[i].e[3] = s >> 32;
		fz_c[i].g	 = s >> 44;
		fz_c[i].h	 = s >> 1;
		fz_c[i].next = &fz_c[(i + 1) % 3];
		fz_c[i].fn	 = &FzP0;
	}
	FzFill(fz_o, sizeof(CFzOut) * 2, s);
	FzFill(fz_m, sizeof(I32) * 12, s + 1);
	FzFill(fz_m3, 30, s + 2);
}

U0 FzMix(I64 v)
{
	if (fz_trace)
		"v%d %X\n", fz_n++, v;
	fz_sum = (fz_sum ^ v) * 0x100000001B3;
	fz_sum ^= fz_sum >> 29;
}

U0 FzMem(U8 *b, I64 n)
{
	while (n--)
		FzMix(*b++);
}

I64 FzStr()
{
	I64	 n = 0;
	U8	*s = fz_buf;

	while (*s)
		n = n * 31 + *s++;

	return n;
}

U0 FzHash()
{
	I64 i;

	for (i = 0; i < 4; i++)
	{
		FzMix(fz_g[i]);
		FzMix(fz_f[i](I64));
	}
	for (i = 0; i < 8; i++)
	{
		FzMix(fz_ga[i]);
		FzMix(fz_u8a[i]);
		FzMix(fz_i8a[i]);
		FzMix(fz_u16a[i]);
		FzMix(fz_i16a[i]);
		FzMix(fz_u32a[i]);
		FzMix(fz_i32a[i]);
		FzMix(fz_u64a[i]);
	}
	FzMix(fz_u8); FzMix(fz_i8); FzMix(fz_u16); FzMix(fz_i16);
	FzMix(fz_u32); FzMix(fz_i32); FzMix(fz_u64);
	for (i = 0; i < 3; i++)
	{
		FzMix(fz_c[i].a);
		FzMix(fz_c[i].b);
		FzMix(fz_c[i].c);
		FzMix(fz_c[i].d);
		FzMix(fz_c[i].f(I64));
		FzMix(fz_c[i].e[0]);
		FzMix(fz_c[i].e[1]);
		FzMix(fz_c[i].e[2]);
		FzMix(fz_c[i].e[3]);
		FzMix(fz_c[i].g);
		FzMix(fz_c[i].h);
	}
	FzMem(fz_o, sizeof(CFzOut) * 2);
	FzMem(fz_m, sizeof(I32) * 12);
	FzMem(fz_m3, 30);
}

U0 FzMark(I64 n)
{//Names the function a hung x86 guest is in: qemu -debugcon file:F.
#ifndef TARGET_HOST_A64
	OutU8(0xE9, n);
#endif
	no_warn n;
}

F64 FzB(F64 x)
{//Into +/-1000 and to a multiple of 1/256. x87 keeps 64 bits of mantissa inside
//an expression and rounds decimal literals, so the low bits of x depend on the
//CPU. 0.3 keeps the rounding boundary off the short binary fractions.
	while (x > 1000.0 || x < -1000.0)
		x *= 0.0009765625;

	return Floor(x * 256.0 + 0.3) / 256.0;
}

I64 FzP1(U8 a, I16 b, I32 c)
{
	return a + b * 256 ^ c;
}

I64 FzP2(I64 a, F64 x, I64 b=7)
{
	if (x < 0.5)
		return a - b;

	return a + b * 2;
}

F64 FzP3(F64 x, I64 a, F64 y)
{
	if (a & 1)
		return x - y;

	return x * 0.5 + y;
}

I64 FzP4(I64 n)
{
	if (n <= 1)
		return 1;

	return FzP4(n - 1) + FzP4(n - 2) * 2;
}

I64 FzP5(I64 a, ...)
{
	I64 i;

	for (i = 0; i < argc; i++)
		a = a * 31 + argv[i];

	return a;
}

I64 FzP6(I64 a, I64 b, I64 c, I64 d, I64 e, I64 f)
{
	I64 r = a - b * 2 + c * 3, s = d ^ e, t = f + a;

	while (t & 7)
	{
		r += s;
		s = s * 5 + t;
		t--;
	}

	return r + s * t;
}

I64 FzP7(I64 *v, I64 a)
{
	*v += a;
	a ^= *v;

	return a;
}

I32 *FzP8(I32 *v, I64 i)
{
	return v + (i & 7);
}

I64 FzP9(I64 a=3, I64 b=-5, I64 c=1)
{
	return a * 7 + b * c;
}

Bool FzP10(I64 a, U8 b)
{
	return a > b;
}

I16 FzP11(I64 a)
{
	return a >> 3;
}

CFz *FzP12(CFz *c, I64 n)
{
	while (n--)
		c = c->next;

	return c;
}
'''


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.used, self.stepped, self.types = set(), set(), {}

    def pick(self, *a):
        return self.r.choice(a)

    # --- leaves -----------------------------------------------------------
    def lit(self):
        k = self.r.random()
        if k < .4:
            v = self.r.randrange(-20, 300)
        elif k < .6:
            v = 1 << self.r.randrange(0, 63)
        elif k < .75:
            v = self.r.choice([0xFF, 0xFFFF, 0x7FFFFFFF, 0xFFFFFFFF, 0x80000000, 0x100000000, 0xFFF, 0x1000,
                               0xFFFFFF, 0x7FFFFFFFFFFFFFFF, -0x80000000, -0x80000001, -4096, -4097])
        else:
            v = self.r.getrandbits(self.r.choice([12, 16, 24, 32, 48, 63]))
        return '(%d)' % v if v < 0 else self.pick('%d', '0x%X') % v

    def ints(self):
        """(name, key, size class) of every readable integer lvalue."""
        i, j = self.r.randrange(4), self.r.randrange(3)
        out = [('l%d' % k, 'l%d' % k, 'I64') for k in range(5)]
        out += [('a', 'a', 'I64'), ('b', 'b', 'I64')]
        out += [('n0', 'n0', 'U8'), ('n1', 'n1', 'I16'), ('n2', 'n2', 'I32'), ('n3', 'n3', 'U32')]
        out += [('st', 'st', 'I64'), ('fz_g[%d]' % i, 'fz_g', 'I64')]
        out += [('fz_%s' % t.lower(), 'fz_%s' % t.lower(), t) for t in INTS if t != 'I64']
        for m, t in (('a', 'I64'), ('b', 'U8'), ('c', 'I16'), ('d', 'U32'), ('g', 'I8'), ('h', 'U64')):
            out.append(('fz_c[%d].%s' % (j, m), 'fz_c.' + m, t))
            out.append(('c->%s' % m, 'fz_c.' + m, t))
        m = self.pick('a', 'b', 'c', 'd')
        out.append(('c->next->%s' % m, None, {'a': 'I64', 'b': 'U8', 'c': 'I16', 'd': 'U32'}[m]))
        return out

    def index(self, n, d=1):
        if self.r.random() < .4:
            return str(self.r.randrange(n))
        return '(%s) & %d' % (self.int(d), n - 1)

    def lval(self, step=False):
        """An integer lvalue. step: claim it, no other use in the statement."""
        for _ in range(40):
            k = self.r.random()
            if k < .72:
                e, key, t = self.r.choice(self.ints())
                if key is None:
                    key = 'fz_c.' + e[-1]
            elif k < .86:
                t = self.r.choice(INTS)
                key = 'fz_ga' if t == 'I64' else 'fz_%sa' % t.lower()
                e = '%s[%s]' % (key, self.index(8, 0) if not step else str(self.r.randrange(8)))
            elif k < .88:
                key, t = 'la', 'I64'
                e = 'la[%d]' % self.r.randrange(4)
            elif k < .91:
                key, t = self.pick(('lb', 'U8'), ('li', 'I32'), ('lw', 'I16'))
                i = str(self.r.randrange(8)) if step else self.index(8, 0)
                e = 'lw[%s][%d]' % (i, self.r.randrange(3)) if key == 'lw' else '%s[%s]' % (key, i)
            elif k < .93:
                key, t = 'fz_c.e', 'I32'
                e = self.pick('c->e[%d]', 'fz_c[1].e[%d]') % self.r.randrange(4)
            elif k < .965:
                r = self.r
                i = lambda n: str(r.randrange(n)) if step or r.random() < .5 else '(((%s) & 0xFFF) %% %d)' % (self.int(0), n)
                e, key, t = r.choice([
                    ('fz_m[%s][%s]' % (i(3), i(4)), 'fz_m', 'I32'),
                    ('fz_m3[%s][%s][%s]' % (i(2), i(3), i(5)), 'fz_m3', 'U8'),
                    ('fz_o[%s].in[%s].z[%s]' % (i(2), i(2), i(3)), 'fz_o', 'I32'),
                    ('fz_o[%s].in[%s].s' % (i(2), i(2)), 'fz_o', 'U16'),
                    ('fz_o[%s].in[%s].o' % (i(2), i(2)), 'fz_o', 'U8'),
                    ('fz_o[%s].t' % i(2), 'fz_o', 'I16'), ('fz_o[%s].u' % i(2), 'fz_o', 'I64'),
                    ('big[%d]' % r.randrange(700), 'big', 'I64'), ('m0', 'm0', 'I64'), ('m1', 'm1', 'I64')])
            else:
                v = self.pick('l0', 'l1', 'fz_g[1]', 'fz_u64', 'st')
                s = self.r.choice(list(SUBS))
                key, t = v.split('[')[0], s.upper()
                e = '%s.%s[%d]' % (v, s, self.r.randrange(SUBS[s]))
            if key in self.stepped or step and key in self.used:
                continue
            (self.stepped if step else self.used).add(key)
            self.types[e] = t
            return e, t
        return None, None

    def byte(self):
        e = self.int(1)
        return str(self.r.randrange(128)) if self.const(e) else e

    def const(self, e):
        return not re.search(r'\b(?!0x)(?!(To|Abs|Sqr|Sign|Min|Max|Clamp|Endian|Bs|U|I)\w*\b)[A-Za-z_]\w*', e)

    def pair(self, d):
        """Two operands of an & that decides a branch."""
        def side(e):
            if not self.const(e):
                return e
            r = self.r
            return str(1 << r.randrange(31) | 1 << r.randrange(31, 63) if r.random() < .3 else r.randrange(128))
        return side(self.int(d)), side(self.int(d))

    # --- expressions ------------------------------------------------------
    def int(self, d):
        r = self.r
        k = r.random()
        if d <= 0 or k < .22:
            if r.random() < .35:
                return self.lit()
            e, _ = self.lval()
            return e or self.lit()
        if k < .62:
            op = r.choice(['+', '-', '*', '&', '|', '^', '+', '-'])
            return '(%s %s %s)' % (self.int(d - 1), op, self.int(d - 1))
        if k < .69:
            sh = str(r.randrange(64)) if r.random() < .6 else '((%s) & 63)' % self.int(d - 2)
            return '(%s %s %s)' % (self.int(d - 1), self.pick('<<', '>>'), sh)
        if k < .74:
            dv = str(r.choice([1, 2, 3, 5, 7, 8, 10, 16, 60, 64, 100, 255, 256, 1000, 1 << 20, 12345678901])) \
                if r.random() < .6 else '(((%s) & 0xFFFF) | 1)' % self.int(d - 2)
            return '(%s %s %s)' % (self.int(d - 1), self.pick('/', '%'), dv)
        if k < .78:
            e = self.int(d - 1)
            return '(%s%s)' % ('!' if 'FzB(' in e else self.pick('-', '~', '!'), e)
        if k < .82:
            return '(%s)' % self.cond(d - 1)
        if k < .86:
            e, _ = self.lval(True)
            return e and '(%s)' % self.pick('%s++', '%s--', '++%s', '--%s') % e or self.lit()
        if k < .93:
            return self.intrin(d - 1)
        if k < .95:
            return 'ToI64(FzB(%s))' % self.flt(d - 1)
        return self.call(d - 1)

    def intrin(self, d):
        k = self.r.randrange(12)
        i = lambda: self.int(d)
        if k == 0:
            return 'AbsI64(%s)' % i()
        if k == 1:
            return '%s(%s, %s)' % (self.pick('MinI64', 'MaxI64', 'MinU64', 'MaxU64'), i(), i())
        if k == 2:
            return 'ClampI64(%s, %d, %d)' % (i(), self.r.randrange(-500, 0), self.r.randrange(0, 5000))
        if k == 3:
            return 'SqrI64(%s)' % i()
        if k == 4:
            return 'SignI64(%s)' % i()
        if k == 5:
            return '%s(%s)' % (self.pick('Bsf', 'Bsr'), i())
        if k == 6:
            return '%s(%s)' % (self.pick('EndianU16', 'EndianU32', 'EndianU64'), i())
        if k == 7:
            v = self.bitvar(False)
            return 'Bt(&%s, %s)' % (v, self.bitnum())
        if k == 8:
            return 'ToBool(%s)' % i()
        if k == 9:
            return 'ModU64(&la[3], %d)' % self.r.randrange(1, 1000) if self.claim('la') else self.lit()
        if k == 10:
            return '((%s ^ fz_zero) - 1)(%s)' % (i(), self.pick('U8', 'I8', 'U16', 'I16', 'U32', 'I32', 'I64')) \
                if self.r.random() < .5 else 'SqrU64(%s)' % i()
        return '(%s)(I64)' % self.fvar()

    def claim(self, key):
        if key in self.used or key in self.stepped:
            return False
        self.stepped.add(key)
        return True

    def bitvar(self, step):
        for v, key in self.r.sample([('l2', 'l2'), ('l3', 'l3'), ('fz_g[2]', 'fz_g'), ('fz_u64', 'fz_u64'),
                                     ('c->a', 'fz_c.a'), ('fz_u32', 'fz_u32'), ('st', 'st')], 7):
            if key in self.stepped or step and key in self.used:
                continue
            (self.stepped if step else self.used).add(key)
            self.bits = 32 if v == 'fz_u32' else 64
            return v
        self.bits = 64
        return 'fz_dummy'

    def bitop(self):
        v = self.bitvar(True)
        ops = ['Bts', 'Btr', 'Btc']
        if v not in ('l2', 'l3', 'c->a'):
            ops += ['LBts', 'LBtr', 'LBtc']
        return '%s(&%s, %s)' % (self.r.choice(ops), v, self.bitnum())

    def bitnum(self):
        if self.r.random() < .6:
            return str(self.r.randrange(self.bits))
        return '(%s) & %d' % (self.int(0), self.bits - 1)

    def call(self, d):
        k = self.r.randrange(17)
        i = lambda: self.int(d)
        if k == 8:
            v = self.pick('l0', 'l1', 'l3', 'm1', 'st')
            if self.claim(v):
                return 'FzP7(&%s, %s)' % (v, i())
        if k == 9 and 'fz_i32a' not in self.stepped:
            self.used.add('fz_i32a')
            return '(*FzP8(fz_i32a, %s))' % i()
        if k == 10:
            return self.pick('FzP9', 'FzP9()', 'FzP9(%s)' % i(), 'FzP9(, %s)' % i(), 'FzP9(%s,, %s)' % (i(), i()),
                             'FzP9(,, %s)' % i())
        if k == 11:
            return 'FzP10(%s, %s)' % (i(), i())
        if k == 12:
            return 'FzP11(%s)' % i()
        if k == 13 and 'fz_c.a' not in self.stepped:
            self.used.add('fz_c.a')
            return 'FzP12(c, (%s) & 3)->a' % i()
        if k == 14:
            return '(*c->fn)(%s, %s)' % (i(), i())
        if k == 15:
            return '(c - fz_c)'
        if k == 16:
            v = self.pick('l2', 'l3', 'm0')
            if self.claim(v):
                return '(%s = %s)' % (v, i())
        if k in (0, 8, 9, 13, 16):
            return 'FzP0(%s, %s)' % (i(), i())
        if k == 1:
            return 'FzP1(%s, %s, %s)' % (i(), i(), i())
        if k == 2:
            return 'FzP2(%s, %s)' % (i(), self.flt(d))
        if k == 3:
            return 'FzP2(%s, %s, %s)' % (i(), self.flt(d), i())
        if k == 4:
            return 'FzP4((%s) & 7)' % i()
        if k == 5:
            return 'FzP5(%s)' % ', '.join(self.int(d - 1) for _ in range(self.r.randrange(1, 6)))
        if k == 6:
            return 'FzP6(%s)' % ', '.join(self.int(d - 1) for _ in range(6))
        return '(*fp)(%s, %s)' % (i(), i())

    def fleaf(self):
        if self.r.random() < .3:
            return self.pick('0.5', '1.0', '2.0', '3.25', '-7.5', '0.0', '1e3', '123.456', '0.001')
        return self.fvar()

    def fvar(self):
        for e, key in self.r.sample([('d0', 'd0'), ('d1', 'd1'), ('x', 'x'), ('fz_f[%d]' % self.r.randrange(4), 'fz_f'),
                                     ('c->f', 'fz_c.f'), ('fz_c[2].f', 'fz_c.f')], 6):
            if key not in self.stepped:
                self.used.add(key)
                return e
        return 'fz_dummy'

    def flt(self, d):
        k = self.r.random()
        if d <= 0 or k < .3:
            return self.fleaf()
        if k < .7:
            return '(%s %s %s)' % (self.flt(d - 1), self.pick('+', '-', '*'), self.flt(d - 1))
        if k < .76:
            return '(%s / (Abs(%s) + 0.75))' % (self.flt(d - 1), self.flt(d - 1))
        if k < .82:
            return 'Sqrt(Abs(%s))' % self.flt(d - 1)
        if k < .86:
            return '(-%s)' % self.flt(d - 1)
        if k < .9:
            return 'FzP3(%s, %s, %s)' % (self.flt(d - 1), self.int(d - 1), self.flt(d - 1))
        if k < .95:
            return '(%s %s ((%s) & 0xFFF))' % (self.flt(d - 1), self.pick('+', '-', '*'), self.int(d - 1))
        return 'ToF64((%s) & 0xFFFFF)' % self.int(d - 1)

    def cond(self, d):
        k = self.r.random()

        i = lambda: self.int(d - 1)
        if k < .3:
            return '%s %s %s' % (i(), self.pick('<', '<=', '>', '>=', '==', '!='), i())
        if k < .34:
            o = lambda: self.pick('<', '<=', '>', '>=')
            if self.r.random() < .3:
                return 'FzB(%s) %s FzB(%s) %s FzB(%s)' % (self.flt(d - 1), o(), self.flt(d - 1), o(), self.flt(d - 1))
            m = i()
            if self.const(m):
                m = 'fz_n'
            return '%s %s %s %s %s' % (i(), o(), m, o(), i())
        if k < .38:
            return '%d <= %s < %d' % (self.r.randrange(-50, 50), i(), self.r.randrange(50, 9999))
        if k < .43:
            return 'FzB(%s) %s FzB(%s)' % (self.flt(d - 1), self.pick('<', '<=', '>', '>=', '==', '!='), self.flt(d - 1))
        if k < .46:
            f = self.flt(d - 1)
            return self.pick('FzB(@)', '!FzB(@)', 'FzB(@) < ((%s) & 0xFF)' % self.int(0),
                             '((%s) & 0xFF) >= FzB(@)' % self.int(0), '-7 < FzB(@) <= 80.5').replace('@', f)
        if k < .6 and d > 0:
            return '(%s) %s (%s)' % (self.cond(d - 1), self.pick('&&', '||', '^^'), self.cond(d - 1))
        if k < .68:
            return '!(%s)' % self.cond(d - 1) if d > 0 else '!%s' % i()
        if k < .76:
            return '%s & %s' % self.pair(d - 1)
        if k < .86:
            e, _ = self.lval(True)
            if e:
                return self.pick('!--%s', '--%s', '!%s--', '%s++', '!++%s', '++%s & 1', '--%s < 0') % e
        if k < .96:
            return self.pick('', '!') + self.bitop()
        return i()

    # --- statements -------------------------------------------------------
    def new(self):
        self.used, self.stepped = set(), set()

    def simple(self):
        self.new()
        r = self.r
        k = r.random()
        if k < .26:
            e, _ = self.lval(True)
            return '%s = %s;' % (e, self.int(3))
        if k < .28:
            e, _ = self.lval(True)
            return '%s %s FzB(%s);' % (e, self.pick('=', '=', '+=', '-=', '*='), self.flt(2))
        if k < .3:
            e = self.pick('d0', 'd1', 'fz_f[%d]' % r.randrange(4))
            self.stepped.add('fz_f' if e[0] == 'f' else e)
            return '%s = (%s) & 0xFFFFF;' % (e, self.int(2))
        if k < .55:
            e, t = self.lval(True)
            op = r.choice(['+=', '-=', '*=', '&=', '|=', '^='])
            v = self.int(2)
            if self.const(v):
                if t not in ('I64', 'U64'):
                    v = r.randrange(128)
                elif op in ('&=', '|=', '^='):
                    v = r.randrange(1 << 20) * 5 + 3
            return '%s %s %s;' % (e, op, v)
        if k < .6:
            e, _ = self.lval(True)
            return '%s %s %s;' % (e, self.pick('<<=', '>>='), self.pick(str(r.randrange(32)), '(%s) & 15' % self.int(1)))
        if k < .64:
            e, _ = self.lval(True)
            return '%s %s %s;' % (e, self.pick('/=', '%='), self.pick(str(r.randrange(1, 300)),
                                                                     '((%s) & 0xFF) | 1' % self.int(1)))
        if k < .7:
            e, _ = self.lval(True)
            return self.pick('%s++;', '%s--;', '++%s;', '--%s;') % e
        if k < .8:
            e = self.pick('d0', 'd1', 'fz_f[%d]' % r.randrange(4), 'c->f')
            self.stepped.add({'c': 'fz_c.f', 'f': 'fz_f'}.get(e[0], e))
            return '%s = FzB(%s);' % (e, self.flt(3))
        if k < .83:
            e = self.pick('d0', 'd1', 'fz_f[%d]' % r.randrange(4))
            self.stepped.add('fz_f' if e[0] == 'f' else e)
            return '%s %s %s;' % (e, self.pick('+=', '-=', '*='), self.pick('FzB(0.5)', 'FzB(1.25)', 'FzB(-0.75)', '((%s) & 7)' % self.int(1)))
        if k < .86:
            return 'c = &fz_c[%s];' % self.pick('0', '1', '2', '((%s) & 0xFF) %% 3' % self.int(1))
        if k < .89:
            return self.bitop() + ';'
        if k < .905:
            return self.pointers()
        if k < .92:
            self.stepped |= {'fz_ga', 'p'}
            return self.pick(
                'p = &fz_ga[%d]; *p++ = %s; *p-- ^= %s; *p += 3;' % (r.randrange(7), self.int(1), self.int(1)),
                'p = &fz_ga[%d]; *--p = %s; l4 = *p++ + *p;' % (r.randrange(1, 8), self.int(1)),
                'p = fz_ga + %d; p[%d] -= %s; l4 ^= *(p + 1);' % (r.randrange(4), r.randrange(4), self.int(1)))
        if k < .95:
            self.stepped |= {'fz_u8a', 'q'}
            return self.pick(
                'q = &fz_u8a[%d]; *q++ = %s; *q ^= %s; l4 = *q--; *q |= 1;' % (r.randrange(7), self.int(1), self.byte()),
                'q = fz_u8a; for (i = 0; i < 8; i++) l4 = l4 * 7 + *q++;',
                'MemCopy(fz_u8a, fz_ga, 8); q = fz_u8a; while (q < &fz_u8a[8]) l4 += *q++;')
        if k < .97:
            e = self.pick('fz_g[3]', 'fz_u8', 'fz_i16', 'fz_u32', 'fz_u64', 'fz_c[2].g')
            return 'lock %s %s %d;' % (e, self.pick('+=', '-=', '|=', '&=', '^='), r.randrange(128))
        v, w = r.sample(['fz_g[0]', 'l0', 'l1', 'st'], 2)
        self.stepped |= {'fz_g', 'l0', 'l1', 'st'}
        return 'SwapI64(&%s, &%s);' % (v, w)

    def pointers(self):
        r = self.r
        k = r.randrange(9)
        i = lambda: self.int(1)
        if k == 0:
            self.stepped |= {'fz_i32a', 'l4'}
            return 'pz = &fz_i32a[%d]; *pz++ = %s; l4 += *pz--; *pz ^= %s; l4 -= pz - fz_i32a;' % (r.randrange(7), i(), self.byte())
        if k == 1:
            self.stepped |= {'l4', 'fz_c.a', 'fz_c.b'}
            return 'for (cp = fz_c; cp < &fz_c[3]; cp++) { cp->b += %s; l4 = l4 * 3 + cp->a; }' % i()
        if k == 2:
            self.stepped |= {'l4', 'fz_c.a', 'fz_c.d'}
            return 'cp = &fz_c[2]; l4 ^= cp->d; cp--; cp->d = %s; cp -= 1; l4 += cp->a + (cp - fz_c);' % i()
        if k == 3:
            self.stepped |= {'fz_ga', 'p'}
            return 'p = &fz_ga[%d]; pp = &p; **pp += %s; (*pp)++; **pp ^= %s; *(*pp)++ = 5;' % (r.randrange(6), i(), i())
        if k == 4:
            self.stepped |= {'fz_f', 'd0'}
            return 'pf = &fz_f[%d]; *pf++ = FzB(%s); *pf = FzB(*pf + 1.5); d0 = *pf--; *pf -= 2; d1++;' % (r.randrange(3), self.flt(1))
        if k == 5:
            self.stepped |= {'fz_i32a'}
            return '*FzP8(fz_i32a, %s) %s %s;' % (i(), self.pick('=', '+=', '-=', '*='), i())
        if k == 6:
            self.stepped |= {'l4'}
            f = [self.pick('%d', '%X', '%u', '%08X', '%-12d', '%12d', '%,d', '%016X', '%b', '%5d') for _ in range(r.randrange(1, 4))]
            return 'StrPrint(fz_buf, "%s", %s); l4 ^= FzStr;' % (' '.join(f), ', '.join(i() for _ in f))
        if k == 7:
            self.stepped |= {'fz_u16a', 'l4'}
            return 'pw = fz_u16a + %d; *--pw = %s; l4 += *pw++ - *pw; pw[-1]++; pw += 2; l4 ^= pw - fz_u16a;' % (r.randrange(1, 6), i())
        self.stepped |= {'big', 'l4'}
        return 'big[((%s) & 511) + 188] = %s; l4 += big[((%s) & 511) + 100];' % (i(), i(), i())

    def cnd(self, d=2):
        self.new()
        return self.cond(d)

    def block(self, d, n, loop=False):
        out = []
        for _ in range(n):
            out += self.stmt(d, loop)
        return ['\t' + s for s in out]

    def stmt(self, d, loop=False):
        r = self.r
        k = r.random()
        if d <= 0 or k < .62:
            return [self.simple()]
        if k < .8:
            s = ['if (%s)' % self.cnd(), '{'] + self.block(d - 1, r.randrange(1, 3), loop) + ['}']
            if r.random() < .5:
                s += ['else', '{'] + self.block(d - 1, r.randrange(1, 3), loop) + ['}']
            return s
        if k < .88 and not loop:
            v = 'i%d' % d
            h, t = r.choice([('for (%s = 0; %s < %d; %s++)', ''), ('for (%s = %d; %s; %s--)', 'c')])[0], None
            n = r.randrange(1, 9)
            h = 'for (%s = 0; %s < %d; %s++)' % (v, v, n, v) if h.endswith('++)') else \
                'for (%s = %d; %s; %s--)' % (v, n, v, v)
            b = self.block(d - 1, r.randrange(1, 4), True)
            if r.random() < .3:
                b += ['\tif (%s)' % self.cnd(1), '\t\tbreak;']
            return [h, '{'] + b + ['}']
        if k < .92 and not loop:
            v = 'i%d' % d
            b = self.block(d - 1, r.randrange(1, 3), True)
            if r.random() < .5:
                return ['%s = %d;' % (v, r.randrange(1, 7)), 'while (%s%s)' % (self.pick('--', ''), v), '{'] + b + \
                    ['\tif (%s <= 0)' % v, '\t\tbreak;', '\t%s--;' % v, '}']
            return ['%s = %d;' % (v, r.randrange(1, 7)), 'do', '{'] + b + ['}', 'while (--%s > 0);' % v]
        if k < .97:
            self.new()
            m = self.pick(7, 15)
            if r.random() < .25:
                s = ['switch [(%s) & 7]' % self.int(2), '{']
            else:
                s = ['switch (%s)' % self.pick('(%s) & %d' % (self.int(2), m), self.int(1)), '{']
            c = 0
            sub = r.randrange(8) if r.random() < .3 else 99
            while c < 8:
                if c >= sub:
                    s += ['\tstart:'] + self.block(0, 1)
                    for _ in range(2):
                        s += ['\t\tcase %d:' % c] + ['\t' + b for b in self.block(0, 1)] + ['\t\t\tbreak;']
                        c += 1
                    s += ['\tend:'] + self.block(0, 1) + ['\t\tbreak;']
                    sub, e = 99, c - 1
                    continue
                e = c + r.randrange(0, 3)
                s += ['\tcase %s:' % (c if e == c else '%d...%d' % (c, e))] + self.block(d - 1, 1, loop)
                s = s[:-1] + ['\t' + s[-1]]
                if r.random() < .8:
                    s.append('\t\tbreak;')
                c = e + r.randrange(1, 3)
            if s[0].startswith('switch [') and e < 7:	# No bounds check: 7 needs a case.
                s += ['\tcase 7:'] + ['\t' + b for b in self.block(0, 1)] + ['\t\tbreak;']
            if r.random() < .6:
                s += ['\tdefault:'] + self.block(d - 1, 1, loop)
            return s + ['}']
        return ['try', '{'] + self.block(0, 1) + ['\tif (%s)' % self.cnd(1), '\t\tthrow(%d, TRUE);' % r.randrange(1, 999)] + \
            self.block(0, 1) + ['}', 'catch', '{', '\tl0 ^= Fs->except_ch;', '\tFs->catch_except = TRUE;', '}']

    def function(self, n):
        r = self.r
        ret = self.pick('I64', 'I64', 'I64', 'F64', 'U0')
        regs = 'I64	 l0 = a, l1 = b, l2 = %s, l3 = %s, l4 = 0' % (self.lit(), self.lit())
        out = ['%s FzF%d(I64 a, I64 b, F64 x)' % (ret, n), '{',
               '\t%s;' % regs,
               '\tU8 noreg n0 = %s;' % self.lit(), '\tI16 noreg n1 = %s;' % self.lit(),
               '\tI32 noreg n2 = %s;' % self.lit(), '\tU32 noreg n3 = %s;' % self.lit(),
               '\tF64	 d0 = x, d1 = %s;' % self.pick('0.0', 'FzB(2.5)', 'FzB(-100.0)'),
               '\tI64	 la[4], i, i1, i2, i3, *p = fz_ga;', '\tU8	 lb[8];', '\tI32	 li[8];', '\tI16	 lw[8][3];', '\tU8	*q = fz_u8a;', '\tCFz	*c = &fz_c[%d];' % r.randrange(3),
               '\tI64	(*fp)(I64 a, I64 b);', '\tstatic I64 st = %d;' % r.randrange(100), '',
               '\tfor (i = 0; i < 4; i++)', '\t\tla[i] = a * i - b;', '\tfor (i = 0; i < 8; i++)', '\t{', '\t\tlb[i] = fz_u8a[i] + i;', '\t\tli[i] = fz_i32a[i] - i;',
               '\t\tlw[i][0] = fz_ga[i];', '\t\tlw[i][1] = a + i;', '\t\tlw[i][2] = b - i;', '\t}',
               '\ti = i1 = i2 = i3 = 0;', '\tfp = &FzP0;', '']
        at = len(out) - 1
        b = [self.stmt(3) for _ in range(r.randrange(4, 11))]
        if r.random() < .3:
            i, j = sorted(r.sample(range(len(b)), 2))
            b.insert(i, ['if (%s)' % self.cnd(1), '\tgoto fz_out;'])
            b.insert(j + 1, ['fz_out:'])
        out += ['\t' + s for x in b for s in x]
        out += ['\tFzMix(l0); FzMix(l1); FzMix(l2); FzMix(l3); FzMix(l4);',
                '\tFzMix(n0); FzMix(n1); FzMix(n2); FzMix(n3);', '\tFzMix(d0(I64)); FzMix(d1(I64)); FzMix(st);',
                '\tFzMix(la[0]); FzMix(la[1]); FzMix(la[2]); FzMix(la[3]);',
                '\tfor (i = 0; i < 8; i++)', '\t{', '\t\tFzMix(lb[i]); FzMix(li[i]);',
                '\t\tFzMix(lw[i][0]); FzMix(lw[i][1]); FzMix(lw[i][2]);', '\t}']
        self.new()
        if ret == 'I64':
            out += ['', '\treturn %s;' % self.int(2)]
        elif ret == 'F64':
            out += ['', '\treturn FzB(%s);' % self.flt(2)]
        out += ['}', '']
        body = '\n'.join(out[at:])
        for v, decl, init in (('pz', 'I32	*pz;', ''), ('pw', 'U16	*pw;', ''), ('pf', 'F64	*pf;', ''), ('cp', 'CFz	*cp;', ''),
                              ('pp', 'I64	**pp;', ''), ('m0', 'I64	 reg m0 = a;', ''), ('m1', 'I64	 noreg m1 = b;', ''),
                              ('big', 'I64	 big[700];', '\tfor (i = 0; i < 700; i++)\n\t\tbig[i] = a + i;')):
            if re.search(r'\b%s\b' % v, body):
                out.insert(3, '\t' + decl)
                at += 1
                if init:
                    out.insert(at, init)
                    at += 1
                if v in ('m0', 'm1', 'big'):
                    out.insert(at + 1, {'big': '\tl4 ^= big[1];'}.get(v, '\tl4 ^= %s;' % v))
        idle = [v for v in ('p', 'q') if not re.search(r'\b%s\b' % v, body)]
        if idle:
            out[at] = '\tno_warn %s;' % ', '.join(idle)
        a = ['%s, %s, FzB(%s)' % (self.lit(), self.lit(), self.pick('0.25', '-3.5', '700.0', '0.0')) for _ in range(3)]
        out += ['U0 FzR%d()' % n, '{', '\tI64 r;'] + ['\tF64 y;'] * (ret == 'F64') + ['']
        for i in a:
            out += ['\tfz_sum = %d;' % n, '\tFzInit(%d);' % r.getrandbits(40)]
            if ret == 'I64':
                out += ['\tr = FzF%d(%s);' % (n, i)]
            elif ret == 'F64':
                out += ['\ty = FzF%d(%s);' % (n, i), '\tr = y(I64);']
            else:
                out += ['\tFzF%d(%s);' % (n, i), '\tr = 0;']
            out += ['\tFzHash;', '\t"%d %%X %%X\\n", r, fz_sum;' % n]
        run = 'FzR%d;' % n
        if self.trace is not None:
            run = 'fz_trace = TRUE; %s' % run if n == self.trace else ''
        return out + ['}', '', 'FzMark(%d);' % n, run, '']


def main():
    seed = int(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    g = Gen(seed)
    g.trace = int(sys.argv[3]) if len(sys.argv) > 3 else None
    print(HEAD)
    print('I64 fz_dummy;\nfz_trace = FALSE; fz_n = fz_zero = 0;\n"FZ%d\\n";' % seed)
    for i in range(n):
        print('\n'.join(g.function(i)))
    print('"FZ%d done\\n";' % seed)


main()
