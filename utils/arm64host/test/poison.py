"""poison.py DIR [BYTE]: every heap allocation from now on is filled with BYTE (0xA5)."""
import sys

from guest import dbg, folder

d = folder(sys.argv[1])
c = dbg.Core(d)
with open(d + '/ram.bin', 'r+b') as f:
    for name, v in (('SYS_HEAP_INIT_VAL', int(sys.argv[2], 0) if len(sys.argv) > 2 else 0xA5),
                    ('SYS_HEAP_INIT_FLAG', 1)):
        f.seek(c.by_name[name] - dbg.RAM_BASE)
        f.write(bytes([v]))
