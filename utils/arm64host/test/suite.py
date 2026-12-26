"""suite.py GUEST PART OF [FIRST LAST]: steps PART/OF of Misc/OSTestSuite.ZC on a live guest.

One line a step: name, seconds, lowest frame rate, new faults and the error lines of any terminal.
A step of more than LIMIT seconds ends the run. HOLD=1 leaves the first fault in the debugger.
"""
import os
import re
import sys
import time

from guest import REPO, dbg, folder, sweep

LIMIT = 90
d = folder(sys.argv[1])
part, of = int(sys.argv[2]), int(sys.argv[3])
src = open(REPO + '/src/Misc/OSTestSuite.ZC', 'rb').read()
# A program compiles slower under emulation than the suite waits for its popup.
src = src.replace(b'\tSleep(100);\n\tif (TaskValidate(task->popup_task))',
                  b'\tSleep(4000);\n\tif (TaskValidate(task->popup_task))')
main = src.index(b'U0 OSTestSuite()')
body = src[main:]
first = body.index(b'\tTS("BlackDiamond")')
report = body.index(b'\ttask = User;')    # These steps share one task: all in the last part.
steps = re.findall(rb'^\tTS\(.*?(?=^\t(?://)?\t?TS\(|\Z)', body[first:report] + b'\n', re.S | re.M)
end = body.index(b'\n', body.index(b'\tDeathWait(&task, TRUE);', report)) + 1
if len(sys.argv) > 4:
    steps = steps[int(sys.argv[4]):int(sys.argv[5])]
steps = steps[part * len(steps) // of:(part + 1) * len(steps) // of]
tail = body[report:end] if part == of - 1 and len(sys.argv) < 5 else b''
names = [x.decode() for x in re.findall(rb'^\tTS\("([^"]*)"', b''.join(steps) + tail, re.M)]
with open(d + '/suite.ZC', 'wb') as f:
    f.write(src[:main] + body[:first] + b''.join(steps) + tail + b'\tTS("SUITE_END");\n\tSleep(2000);\n\tProgressBarsReset;\n}\n\nOSTestSuite;\n')
print(len(names), 'steps', flush=True)

g = sweep.Guest(d)
dbg.act(d, 'exe %s/suite.ZC' % d)
seen, start = os.path.getsize(g.log), time.time()
step, slowest, last, errs, told = None, 999, None, [], set()


def finish():
    if step:
        print('%-18s %5.1f s %4.0f fps%s' % (step, time.time() - start, slowest,
                                             ''.join('\n      ' + e for e in errs)), flush=True)


def shot():
    sweep.dbg.hmp(g.sock, 'screendump %s/suite_%s.ppm' % (d, step))


while True:
    try:
        c = g.core()
        off = {m[0]: m[1] for m in c.members(c.classes['CTask'])}
        now = re.sub(r'^\s*\d+\. ', '', c.cstr(c.by_name['progress3_desc'])).strip()
        frames, t = c.u64(c.by_name['gr_prof_frames']), time.time()
        if last and t > last[1]:
            slowest = min(slowest, (frames - last[0]) / (t - last[1]))
        last = frames, t
        if now and now != step and (step or now != 'SUITE_END'):    # left by the last run
            finish()
            step, start, slowest, errs = now, time.time(), 999, []
            if step == 'SUITE_END':
                print('end')
                break
        log = open(g.log, 'rb').read()[seen:].decode('latin1')
        bad = []
        if 'A64 FAULT' in log and log.rstrip().count('\n') > 1:
            seen += len(log)
            bad = sweep.faults(c, log)[:2]
        elif sweep.stopped(g):
            bad = ['debugger ' + ' < '.join(c.sym(a) for a, _ in dbg.frames(c)[:9])]
        if bad:
            errs += bad
            shot()
            if os.environ.get('HOLD'):
                finish()
                print('held')
                break
            sweep.leave_debugger(g)
        for task in g.terminals():
            for l in g.text(task).split('\n'):
                l = re.sub(r'\$[A-Z]+(,[^$]*)?\$', '', l).strip()[:170]
                if re.search(r'ERROR|Except:|Undefined|No such', l) and (task, l) not in told:
                    told.add((task, l))
                    errs.append(l)
    except Exception:
        pass    # A list changed while it was read.
    if time.time() - start > LIMIT:
        finish()
        shot()
        print('stuck in', step)
        break
    time.sleep(0.25)
