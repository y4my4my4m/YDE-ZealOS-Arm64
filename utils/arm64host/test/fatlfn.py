#!/usr/bin/env python3
"""fatlfn.py DISK DIR...: give every lower-case 8.3 name below DIR a long-name entry.
mtools marks such names with case bits only, which ZealOS ignores."""
import array, mmap, struct, sys
f = open(sys.argv[1], 'r+b'); m = mmap.mmap(f.fileno(), 0)
P = struct.unpack_from('<I', m, 454)[0] * 512
bps, spc, rsv, nf = struct.unpack_from('<HBHB', m, P + 11)
fsz, = struct.unpack_from('<I', m, P + 36); root, = struct.unpack_from('<I', m, P + 44)
F = P + rsv * bps; D = F + nf * fsz * bps; CS = bps * spc
fat = array.array('I', m[F:F + fsz * bps])
total = (struct.unpack_from('<I', m, P + 32)[0] - rsv - nf * fsz) // spc
nxt = 2
def alloc():
    global nxt
    while fat[nxt] & 0xFFFFFFF: nxt += 1
    assert nxt < total + 2
    fat[nxt] = 0xFFFFFFF
    return nxt
def chain(c):
    o = []
    while 2 <= c < 0xFFFFFF8: o.append(c); c = fat[c] & 0xFFFFFFF
    return o
def pos(c): return D + (c - 2) * CS
def csum(s):
    v = 0
    for b in s: v = ((v >> 1) | (v & 1) << 7) + b & 0xFF
    return v
def lfn(name, short):
    u = [ord(c) for c in name]
    if len(u) < 13: u += [0] + [0xFFFF] * (12 - len(u))
    return struct.pack('<B10sBBB12sH4s', 0x41, struct.pack('<5H', *u[:5]), 0x0F, 0, csum(short),
                       struct.pack('<6H', *u[5:11]), 0, struct.pack('<2H', *u[11:13]))
n = 0
def walk(c, fix):
    global n
    ch = chain(c); data = b''.join(m[pos(x):pos(x) + CS] for x in ch)
    out, subs, long, hit = [], [], False, False
    for i in range(0, len(data), 32):
        e = data[i:i + 32]
        if e[0] == 0: break
        if e[0] == 0xE5: long = False; continue
        if e[11] == 0x0F: out.append(e); long = True; continue
        b, x = e[:8].decode('latin1').rstrip(), e[8:11].decode('latin1').rstrip()
        if fix and not long and e[12] & 0x18:
            b2 = b.lower() if e[12] & 8 else b; x2 = x.lower() if e[12] & 16 else x
            out.append(lfn(b2 + ('.' + x2 if x2 else ''), e[:11])); e = e[:12] + bytes([e[12] & ~0x18]) + e[13:]
            hit = True; n += 1
        out.append(e); long = False
        if e[11] & 0x10 and e[0] != 0x2E:
            subs.append((b.upper(), struct.unpack_from('<H', e, 20)[0] << 16 | struct.unpack_from('<H', e, 26)[0]))
    if hit:
        new = b''.join(out) + bytes(32)
        while len(new) > len(ch) * CS:
            k = alloc(); fat[ch[-1]] = k; ch.append(k)
        new = new.ljust(len(ch) * CS, b'\0')
        for i, x in enumerate(ch): m[pos(x):pos(x) + CS] = new[i * CS:(i + 1) * CS]
    return subs
def rec(c, fix):
    for _, k in walk(c, fix): rec(k, True)
for d in sys.argv[2:]:
    c = root
    for part in d.strip('/').split('/'):
        k = dict(walk(c, False)); u = part.upper()
        c = k.get(u) or k[u[:6] + '~1']
    rec(c, True)
b = fat.tobytes()
for i in range(nf): m[F + i * fsz * bps:F + (i + 1) * fsz * bps] = b
m.flush(); print(n, 'names')
