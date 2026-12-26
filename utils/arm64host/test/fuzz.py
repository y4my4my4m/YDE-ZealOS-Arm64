"""fuzz.py FIRST LAST [N]: a64fuzz.py's random programs FIRST..LAST, N functions each (25), on x86
and on the live ARM guests.

One line a program. The first two functions that differ are traced on both, and the first values
that differ are shown as [run] x86 | ARM. G=f1,f2 names the guests, X86=3 the x86 guests at once.
"""
import os
import queue
import re
import subprocess
import sys
import threading
import time

from guest import HOST, TEST, WORK

GUESTS = queue.Queue()
for g in os.environ.get('G', 'f1,f2,f3,f4').split(','):
    GUESTS.put(g)
X86 = threading.Semaphore(int(os.environ.get('X86', '3')))
KEEP = re.compile(r'^(v\d+ |\d+ [0-9A-F]+ [0-9A-F]+$|FZ\d)')
DBG = [sys.executable, HOST + '/a64dbg.py']


def lines(b):
    return [l for l in b.decode('latin1').replace('\r', '').split('\n') if KEEP.match(l)]


def generate(seed, n, fun=None):
    name = '%s/out/FZ%d%s.ZC' % (WORK, seed, '' if fun is None else '_%d' % fun)
    with open(name, 'wb') as f:
        subprocess.run([sys.executable, HOST + '/a64fuzz.py', str(seed), str(n)] +
                       ([] if fun is None else [str(fun)]), stdout=f, check=True)
    return name


def on_x86(name):
    """Its lines, and the function it was in at the end."""
    with X86:
        r = subprocess.run([TEST + '/x86run.sh', name], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, env=dict(os.environ, SECS='50', E9='1')).stdout
    m = re.search(rb'last mark +(\d+)', r)
    return lines(r), int(m[1]) if m else -1


def on_arm(name, seed):
    g = GUESTS.get()
    d = os.path.join(WORK, g)

    def doc():
        return subprocess.run(DBG + ['doc', d, 'Terminal'], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL).stdout

    try:
        mark = re.compile(rb'(?:^|\n)FZ%d done' % seed)
        old, end, r = len(mark.findall(doc())), time.time() + 30, b''
        subprocess.run(DBG + ['do', d, 'exe ' + name], stdout=subprocess.DEVNULL, check=True)
        while time.time() < end:
            time.sleep(0.5)
            r = doc()
            if len(mark.findall(r)) > old:
                break
        else:    # Out of an endless loop.
            subprocess.run(DBG + ['do', d, 'sendkey ctrl-alt-c 200'], stdout=subprocess.DEVNULL)
        l = lines(r)
        return l[max([i for i, x in enumerate(l) if x == 'FZ%d' % seed] or [0]):], g
    finally:
        GUESTS.put(g)


def on_both(name, seed):
    out = {}
    t = threading.Thread(target=lambda: out.update(x=on_x86(name)))
    t.start()
    arm, g = on_arm(name, seed)
    t.join()
    return out['x'][0], arm, out['x'][1], g


def by_function(l):
    d = {}
    for x in l:
        if x[0].isdigit():
            d.setdefault(int(x.split()[0]), []).append(x)
    return d


PRINT = threading.Lock()


def one(seed, n):
    t0 = time.time()
    x, a, mark, g = on_both(generate(seed, n), seed)
    fx, fa = by_function(x), by_function(a)
    whole = [f for f in fx if len(fx[f]) == len(fa.get(f, [])) == 3]
    bad = [f for f in whole if fx[f] != fa[f]]
    msg = 'FZ%d on %s: %d functions compared, differ: %s%s%s (%.0f s)' % (
        seed, g, len(whole), bad or 'none',
        '' if 'FZ%d done' % seed in x else ', x86 stops in %d' % mark,
        '' if 'FZ%d done' % seed in a else ', ARM stops after %d' % max(fa, default=-1), time.time() - t0)
    for f in bad[:2]:
        x, a, _, _ = on_both(generate(seed, n, f), seed)
        run, diffs = 0, []
        for p, q in zip(x, a):
            run += p[0].isdigit()
            if p != q:
                diffs.append('[%d] %s | %s' % (run, p, q))
        msg += '\n  F%d: %s' % (f, '; '.join(diffs[:5]) or 'same when traced alone')
    with PRINT:
        print(msg, flush=True)


def work(seeds, n):
    while True:
        try:
            seed = seeds.get_nowait()
        except queue.Empty:
            return
        try:
            one(seed, n)
        except Exception as e:
            with PRINT:
                print('FZ%d: %r' % (seed, e), flush=True)


if __name__ == '__main__':
    seeds = queue.Queue()
    for s in range(int(sys.argv[1]), int(sys.argv[2]) + 1):
        seeds.put(s)
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 25
    for _ in range(GUESTS.qsize()):
        threading.Thread(target=work, args=(seeds, n)).start()
