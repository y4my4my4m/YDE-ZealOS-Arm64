#!/usr/bin/env python3
"""Start programs one after another on a live guest and report what each did.

  a64dbg.py run DIR --nostop &      the guest
  sweep.py DIR LIST                 LIST has one "NAME|SECONDS|COMMAND" a line

Each program gets a new terminal, SECONDS to run, and <CTRL-ALT-x>. For each:
frames a second, fault address and callers, compiler errors, and a screenshot
in DIR/sweep/NAME.ppm. Stops when the guest no longer draws frames.
"""
import importlib.util
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('a64dbg', HERE + '/a64dbg.py')
dbg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dbg)

TASKf_CMD_LINE_PROMPT = 4


def keys(sock, text):
    for ch in text:
        dbg.hmp(sock, 'sendkey %s 20' % dbg.key(ch))
        time.sleep(0.045)


class Guest:
    def __init__(self, d):
        self.dir, self.sock = d, os.path.join(d, 'qmp.sock')
        self.log = os.path.join(d, 'serial.log')
        os.makedirs(d + '/sweep', exist_ok=True)

    def core(self):
        return dbg.Core(self.dir)

    def fps(self, secs=1.0):
        c = self.core()
        a = c.by_name['gr_prof_frames']
        n, t = c.u64(a), time.time()
        time.sleep(secs)
        return (self.core().u64(a) - n) / (time.time() - t)

    def terminals(self):
        c = self.core()
        off = {m[0]: m[1] for m in c.members(c.classes['CTask'])}
        return [t for t in c.tasks()
                if c.cstr(t + off['task_name']).startswith('Terminal')]

    def text(self, task):
        c = self.core()
        off = {m[0]: m[1] for m in c.members(c.classes['CTask'])}
        if task not in c.tasks():
            return ''
        doc = c.u64(task + off['put_doc'])
        return dbg.doc_text(c, doc) if c.ok(doc) else ''


def ended(g, task):
    """The terminal is gone or back at its prompt."""
    c = g.core()
    off = {m[0]: m[1] for m in c.members(c.classes['CTask'])}
    return task not in c.tasks() or \
        c.u64(task + off['task_flags']) >> TASKf_CMD_LINE_PROMPT & 1


def faults(core, log):
    out = []
    for m in re.finditer(r'A64 FAULT .*?ELR=(\w+) FAR=(\w+).*?\nbt:([ \w]*)', log, re.S):
        chain = [int(m[1], 16)] + [int(x, 16) for x in m[3].split()]
        out.append('FAULT far=%X %s' % (
            int(m[2], 16), ' < '.join(core.sym(a) for a in chain[:7])))
    return out


def stopped(g):
    """Panic and Debug() reach the debugger without an A64 FAULT line."""
    c = g.core()
    if c.u64(c.by_name['fp_getstr2']) != c.by_name['SysGetStr2']:
        return []
    off = {m[0]: m[1] for m in c.members(c.classes['CDebugGlobals'])}
    d = c.by_name['debug']
    return ['STOPPED in the debugger: %s %X' % (
        c.cstr(c.u64(d + off['message'])), c.u64(d + off['message_num']))]


def leave_debugger(g):
    for _ in range(3):
        keys(g.sock, 'Exit;\n')
        time.sleep(1)
        if g.fps(0.5) > 2:
            return


def free_screen(g):
    """A program killed while it drew by itself leaves the compositor off."""
    c = g.core()
    off = {m[0]: m[1] for m in c.members(c.classes['CTextGlobals'])}
    with open(os.path.join(g.dir, 'ram.bin'), 'r+b') as f:
        f.seek(c.by_name['text'] + off['is_fb_busy'] - dbg.RAM_BASE)
        f.write(b'\0')
    return g.fps(1.0) > 2


def run(g, name, secs, cmd):
    seen = os.path.getsize(g.log)

    def new_faults():
        nonlocal seen
        log = open(g.log, 'rb').read()[seen:].decode('latin1')
        seen += len(log)
        return faults(g.core(), log)

    old = set(g.terminals())
    dbg.hmp(g.sock, 'sendkey ctrl-alt-t')
    for _ in range(40):
        time.sleep(0.1)
        new = [t for t in g.terminals() if t not in old]
        if new:
            break
    else:
        return ['no terminal'] + new_faults()[:3], False
    time.sleep(0.8)
    keys(g.sock, cmd + '\n')
    time.sleep(secs)
    res = []
    fps = g.fps()
    dbg.hmp(g.sock, 'screendump %s/sweep/%s.ppm' % (g.dir, name))
    bad = new_faults() or stopped(g)
    text = g.text(new[0])
    for line in text.split('\n'):
        if re.search(r'ERROR|Except|Undefined|No such|not found', line):
            res.append(re.sub(r'\$[A-Z]+(,[^$]*)?\$', '', line).strip()[:200])
    res = ['%.0f fps' % fps] + bad[:3] + res[:6]
    if bad:
        leave_debugger(g)
    # A program killed while running leaves its global hooks set.
    for k in ('shift-esc', 'esc'):
        dbg.hmp(g.sock, 'sendkey ' + k)
        time.sleep(0.4)
        for _ in range(15):
            if ended(g, new[0]):
                break
            time.sleep(0.1)
        else:
            continue
        break
    dbg.hmp(g.sock, 'sendkey ctrl-alt-x')
    time.sleep(0.4)
    alive = g.fps(0.7) > 2
    late = new_faults() or stopped(g)
    if late:
        res += ['on exit: ' + f for f in late[:3]]
        leave_debugger(g)
        dbg.hmp(g.sock, 'sendkey ctrl-alt-x')
        alive = g.fps(0.7) > 2
    # A program that draws by itself stops the compositor until it ends.
    for _ in range(4):
        if alive:
            break
        dbg.hmp(g.sock, 'sendkey esc')
        time.sleep(0.3)
        dbg.hmp(g.sock, 'sendkey ctrl-alt-x')
        alive = g.fps(1.0) > 2
    return res, alive or free_screen(g)


def main():
    g = Guest(os.path.abspath(sys.argv[1]))
    todo = [l.rstrip('\n').split('|', 2) for l in open(sys.argv[2]) if '|' in l]
    for i, (name, secs, cmd) in enumerate(todo):
        res, alive = run(g, name, float(secs), cmd)
        print('%-20s %s' % (name, '\n                     '.join(res)), flush=True)
        if not alive:
            print('guest stopped after %s; not run: %s' % (
                name, ' '.join(t[0] for t in todo[i + 1:])))
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
