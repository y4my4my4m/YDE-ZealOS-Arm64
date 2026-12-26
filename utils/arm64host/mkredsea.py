#!/usr/bin/env python3
"""Write the RAM distro: a RedSea volume holding src/, what MakeRAMDistro
(src/Misc/DoDistroRAM.ZC) builds inside a guest.

  mkredsea.py OUT [/PATH=HOSTFILE]...		HOSTFILE overrides or adds PATH
"""
import os, re, struct, subprocess, sys, time

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
BLK = 512
APP_MAX = 8 << 20			# RAMDISTRO_APP_MAX_MB
BLKS = 0x40000				# 128MB
FREE_MIN = 16 << 20
ATTR_DIR, ATTR_CONTIGUOUS = 0x10, 0x400
NAME_LEN = 38


def dos_case(name):
    """mtools stores an 8.3 name of uniform case without a long name, and FAT32
    in ZealOS reads that back in upper case. The x86 distro ships those names."""
    m = re.fullmatch(r'([^.]{1,8})(?:\.([^.]{1,3}))?', name)
    if m and re.fullmatch(r"[\w$%'@~`!(){}^#&-]+", m[1] + (m[2] or '')) and \
            all(p in (p.lower(), p.upper()) for p in m.groups() if p):
        return name.upper()
    return name


def source_tree():
    out = subprocess.run(['git', '-C', REPO, 'ls-files', '-co', '--exclude-standard', '-z', '--', 'src'],
                         capture_output=True, check=True).stdout.decode().split('\0')
    t = {}
    for f in out:
        p = os.path.join(REPO, f)
        if f and os.path.isfile(p):
            t['/' + '/'.join(dos_case(c) if i else c for i, c in enumerate(f.split('/')[1:]))] = p
    for app in {p.split('/')[2] for p in t if p.startswith('/Apps/') and p.count('/') > 2}:
        pre = '/Apps/%s/' % app
        sz = sum((os.path.getsize(h) + BLK - 1) // BLK * BLK for p, h in t.items() if p.startswith(pre))
        if sz > APP_MAX:
            print('  skipping %s, %d MB' % (app, sz >> 20))
            t = {p: h for p, h in t.items() if not p.startswith(pre)}
    t['/Home/MakeHome.ZC'] = t['/MakeHome.ZC']
    t.pop('/Home/Registry.ZC', None)
    return t


def main():
    out = sys.argv[1]
    tree = source_tree()
    for a in sys.argv[2:]:
        p, h = a.split('=', 1)
        tree[p] = h
    dirs = {'/': []}				# path: child names

    def add_dir(d):
        if d not in dirs:
            up, name = d.rstrip('/').rsplit('/', 1)
            add_dir(up + '/')
            dirs[up + '/'].append(name)
            dirs[d] = []
    add_dir('/Tmp/ScreenShots/')
    for p in tree:
        d, name = p.rsplit('/', 1)
        if len(name) >= NAME_LEN:
            raise SystemExit('name too long: ' + p)
        add_dir(d + '/')
        dirs[d + '/'].append(name)
    data = {p: open(h, 'rb').read() for p, h in tree.items()}

    need = sum((len(b) + BLK - 1) // BLK for b in data.values()) + \
        sum((len(c) + 3) * 64 // BLK + 1 for c in dirs.values())
    blks = BLKS
    while blks * BLK < need * BLK + FREE_MIN:
        blks *= 2
    bitmap = blks // (BLK * 8)
    img = bytearray(blks * BLK)
    pos = bitmap + 1			# block 0 boot, then the bitmap
    where = {}
    for d, c in dirs.items():
        n = ((len(c) + 3) * 64 + BLK - 1) // BLK		# ., .., a null entry
        where[d] = pos, n * BLK
        pos += n
    for p, b in data.items():
        where[p] = (pos if b else -1), len(b)
        img[pos * BLK:pos * BLK + len(b)] = b
        pos += (len(b) + BLK - 1) // BLK

    # CDate: YearStartDate() plus the day of the year, over a 32-bit fraction
    # of a day.
    lt = time.localtime()
    y = lt.tm_year - 1
    days = (y + 1) * 365 + y // 4 - y // 100 + y // 400 + lt.tm_yday - 1
    now = days << 32 | (lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec) * (1 << 32) // 86400

    def entry(name, attr, clus, size):
        return struct.pack('<H38sqqQ', attr, name.encode('latin1'), clus, size, now)
    for d, c in dirs.items():
        clus, size = where[d]
        up = d if d == '/' else d.rstrip('/').rsplit('/', 1)[0] + '/'
        b = entry('.', ATTR_DIR | ATTR_CONTIGUOUS, clus, size)
        b += entry('..', ATTR_DIR | ATTR_CONTIGUOUS, where[up][0], 0)
        for name in sorted(c):
            sub = d + name + '/'
            if sub in dirs:
                b += entry(name, ATTR_DIR | ATTR_CONTIGUOUS, *where[sub])
            else:
                b += entry(name, ATTR_CONTIGUOUS, *where[d + name])
        img[clus * BLK:clus * BLK + len(b)] = b

    # Bit 0 is block `bitmap`, the last one before the data.
    used = pos - bitmap
    img[BLK:BLK + used // 8] = b'\xFF' * (used // 8)
    img[BLK + used // 8] |= (1 << used % 8) - 1
    struct.pack_into('<3sB4x5q', img, 0, b'', 0x88, 0, blks, where['/'][0], bitmap, now)
    struct.pack_into('<H', img, 510, 0xAA55)
    open(out, 'wb').write(img)
    print('%s: %d files, %d of %d MB' % (os.path.basename(out), len(tree), pos * BLK >> 20, blks * BLK >> 20))


if __name__ == '__main__':
    main()
