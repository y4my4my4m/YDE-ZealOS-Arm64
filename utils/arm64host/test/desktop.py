"""desktop.py DIR: wait for the splash of a starting guest, dismiss it, shoot desktop.ppm. Exit
status 1 without a desktop."""
import re
import subprocess
import sys
import time

import guest
from guest import dbg

d = sys.argv[1]


def reaches(name, value, secs):
    end = time.time() + secs
    while time.time() < end:
        try:
            c = dbg.Core(d)
            if c.rd(c.by_name[name], 1)[0] == value:
                return True
        except Exception:
            pass    # RAM is not a core yet.
        time.sleep(0.5)
    return False


if reaches('yde_wire_ready', 1, 150):
    for _ in range(5):
        dbg.act(d, 'sendkey shift 200')
        if reaches('yde_wire_up', 0, 3):
            break
    time.sleep(0.5)
    dbg.act(d, 'shot desktop')
    fps = subprocess.run([sys.executable, guest.TEST + '/prof.py', d, '1'],
                         stdout=subprocess.PIPE).stdout.decode().split('  ')[0]
else:
    fps = 'no desktop'
log = open(d + '/serial.log', 'rb').read().decode('latin1').replace('\033', '')
print(d, fps, ''.join('\n  ' + x for x in re.findall(r'.*A64 FAULT.*', log)), flush=True)
sys.exit(fps == 'no desktop')
