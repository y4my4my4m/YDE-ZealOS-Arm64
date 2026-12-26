"""prof.py DIR [SECS]: frames a second and the time of each stage of a frame."""
import sys
import time

from guest import dbg, folder

STAGES = 'TextBG TextFG Tasks BlotColor8 WinLayer Overlay FinalUpdate Blit32'.split()
CNTFRQ = 62500000    # QEMU's CNTFRQ_EL0


def snap(d):
    c = dbg.Core(d)
    a = c.by_name['gr_prof_tsc']
    return time.time(), c.u64(c.by_name['gr_prof_frames']), [c.u64(a + 8 * i) for i in range(8)]


d = folder(sys.argv[1])
t0, n0, s0 = snap(d)
time.sleep(float(sys.argv[2]) if len(sys.argv) > 2 else 3)
t1, n1, s1 = snap(d)
n = n1 - n0
print('%.1f fps ' % (n / (t1 - t0)),
      ' '.join('%s %.2fms' % (k, (b - a) * 1000 / CNTFRQ / max(n, 1)) for k, a, b in zip(STAGES, s0, s1)))
