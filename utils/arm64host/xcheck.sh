#!/bin/bash
# Cross-compile a probe with TARGET_A64 inside x86 YDE, then disassemble the
# emitted bytes on the host.
#
# This is the first end-to-end proof that ZealC produces real AArch64 code, and
# it needs no ARM hardware: the guest emits a .ZXE, the host reads its code
# section with llvm-objdump.
#
# ZXE layout (CZXE, KernelA.HH:451-461, 32 bytes):
#   U16 jmp, U8 module_align_bits, U8 reserved, U32 signature,
#   I64 org, I64 patch_table_offset, I64 file_size
# Code runs from the end of the header to patch_table_offset.
set -uo pipefail
export MTOOLS_SKIP_CHECK=1

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TIMEOUT=${TIMEOUT:-400}
WORK="$(mktemp -d)"

BUILD="$REPO/build/.xcheck-build-iso.sh"
# Keep the vdisk after the run so the probe output can be pulled out of it, and
# park it somewhere predictable. build-iso.sh otherwise deletes its work dir.
python3 - "$REPO/build/build-iso.sh" "$BUILD" "$WORK" <<'EOF'
import sys
src, dst, work = sys.argv[1], sys.argv[2], sys.argv[3]
s = open(src).read()
s = s.replace('\trm -rf "$TMPDIR"',
              '\tcp "$TMPDISK" %s/ZealOS.raw 2>/dev/null || true\n\trm -rf "$TMPDIR"' % work, 1)
open(dst, 'w').write(s)
EOF
chmod +x "$BUILD"

# The probe ladder is injected here rather than living in the tree, so the
# normal verify-guest.sh cycle stays fast and AutoFullDistro5.ZC stays pristine.
AF5="$REPO/src/Misc/Auto/AutoFullDistro5.ZC"
cp "$AF5" "$WORK/AutoFullDistro5.ZC.orig"
restore_af5() { cp "$WORK/AutoFullDistro5.ZC.orig" "$AF5"; }
python3 - "$AF5" <<'EOF'
import sys
p = sys.argv[1]
s = open(p, encoding='latin1').read()
probes = ""
for n in (1, 2, 3, 4, 5):
    probes += (
        'try\n{\n'
        '\tComp("/Compiler/A64P%d", , "/Tmp/A64P%d.ZXE", , TARGET_A64);\n'
        '\tFileWrite("/Tmp/P%dOK", "1", 1);\n'
        '}\ncatch\n{\n'
        '\tFileWrite("/Tmp/P%dBAD", "1", 1);\n'
        '\tFs->catch_except = TRUE;\n}\n\n' % (n, n, n, n))
probes += ('try\n{\n'
           '\tComp("/Compiler/A64P3", , "/Tmp/X64P3.ZXE", , TARGET_X64);\n'
           '\tComp("/Compiler/A64P5", , "/Tmp/X64P5.ZXE", , TARGET_X64);\n'
           '}\ncatch\n{\n\tFs->catch_except = TRUE;\n}\n\n')
s = s.replace('OutU8(0x501,0x31);', probes + 'OutU8(0x501,0x31);', 1)
open(p, 'w', encoding='latin1').write(s)
EOF
trap 'restore_af5; echo "work kept: $WORK"' EXIT

echo "== cross-compiling the A64 probe inside x86 YDE =="
MON="$WORK/mon"
python3 - "$BUILD" "$MON" <<'EOF'
import sys
p, mon = sys.argv[1], sys.argv[2]
s = open(p).read()
s = s.replace('-device isa-debug-exit',
              '-device isa-debug-exit -monitor unix:%s,server,nowait' % mon)
open(p, 'w').write(s)
EOF
# build-iso.sh spawns QEMU, and `timeout` only signals the shell it started,
# so a timed-out build used to leave its guest running forever. Run the whole
# thing in its own process group and tear the group down.
setsid sh -c "cd '$REPO/build' && ./.xcheck-build-iso.sh --headless" > "$WORK/build.log" 2>&1 &
BUILD_PID=$!
BUILD_PGID=$(ps -o pgid= "$BUILD_PID" 2>/dev/null | tr -d ' ')
( sleep "$TIMEOUT"; kill -TERM "-$BUILD_PGID" 2>/dev/null; sleep 5;
  kill -KILL "-$BUILD_PGID" 2>/dev/null ) &
WATCHDOG=$!
wait "$BUILD_PID"
RC=$?
kill "$WATCHDOG" 2>/dev/null
# Nothing from this build may outlive it.
kill -KILL "-$BUILD_PGID" 2>/dev/null
if [ -S "$MON" ]; then
    MON="$MON" SHOT="$WORK/console.ppm" python3 - <<'EOF' 2>/dev/null
import os, socket, time
try:
    s = socket.socket(socket.AF_UNIX); s.connect(os.environ["MON"])
    time.sleep(0.3); s.recv(65536)
    s.sendall(b"screendump " + os.environ["SHOT"].encode() + b"\n")
    time.sleep(2); s.close()
except Exception: pass
EOF
    [ -f "$WORK/console.ppm" ] && python3 -c "from PIL import Image; Image.open('$WORK/console.ppm').save('$HERE/xcheck-console.png')" 2>/dev/null && echo "console: $HERE/xcheck-console.png"
fi
rm -f "$BUILD"

grep -a "A64PROBE" "$WORK/build.log" || true

RAW="$WORK/ZealOS.raw"
# ZealOS lives in MBR partition 0; mtools needs the byte offset, exactly as
# build-iso.sh's set_img computes it.
if [ -f "$RAW" ]; then
    PSTART=$(od -An -tu4 -j454 -N4 "$RAW" | tr -d ' ')
    RAW="$RAW@@$((PSTART * 512))"
fi
if [ ! -f "$WORK/ZealOS.raw" ]; then
    echo "no vdisk found; build exit $RC"
    tail -5 "$WORK/build.log"
    exit 1
fi
echo "vdisk: $RAW"

echo "== guest /Tmp =="
mdir -i "$RAW" ::/Tmp 2>/dev/null | head -20
echo "== probe source present? =="
mdir -i "$RAW" ::/Compiler/A64Probe.ZC 2>/dev/null | tail -3 || echo "  NOT in ::/Compiler"
echo "== auto script shipped? =="
mcopy -n -o -i "$RAW" ::/Misc/Auto/AutoFullDistro5.ZC "$WORK/af5.ZC" 2>/dev/null && \
    (grep -ac "A64Probe" "$WORK/af5.ZC" | sed 's/^/  A64Probe mentions: /')

mcopy -n -o -i "$RAW" ::/Tmp/A64Unlowered.LOG "$WORK/unlowered.log" 2>/dev/null && {
    echo "== back end stopped on =="
    cat "$WORK/unlowered.log"
}
mcopy -n -o -i "$RAW" ::/Tmp/A64Probe.LOG "$WORK/probe.log" 2>/dev/null && {
    echo "== guest probe result =="
    cat "$WORK/probe.log"
}

for n in 1 2 3 4 5; do
    mcopy -n -o -i "$RAW" "::/Tmp/A64P$n.ZXE" "$HERE/A64P$n.ZXE" 2>/dev/null \
        && echo "  A64P$n.ZXE: $(stat -c %s "$HERE/A64P$n.ZXE") bytes"
done

if ! mcopy -n -o -i "$RAW" ::/Tmp/A64Probe.ZXE "$HERE/A64Probe.ZXE" 2>/dev/null; then
    echo "FAILED: the cross-compile produced no ZXE (see probe result above)"
    exit 1
fi

mcopy -n -o -i "$RAW" ::/Tmp/X64P5.ZXE "$HERE/X64P5.ZXE" 2>/dev/null && echo "  X64P5.ZXE: $(stat -c %s "$HERE/X64P5.ZXE") bytes"
mcopy -n -o -i "$RAW" ::/Tmp/X64Probe.LOG "$WORK/x64.log" 2>/dev/null && cat "$WORK/x64.log"
mcopy -n -o -i "$RAW" ::/Tmp/X64Probe.ZXE "$HERE/X64Probe.ZXE" 2>/dev/null && \
    echo "== x86 control ZXE: $(stat -c %s "$HERE/X64Probe.ZXE") bytes =="
echo "== extracted $(stat -c %s "$HERE/A64Probe.ZXE") byte ZXE =="
python3 - "$HERE/A64Probe.ZXE" "$HERE/A64Probe.bin" <<'PY'
import struct, sys
data = open(sys.argv[1], 'rb').read()
jmp, align_bits, reserved, sig = struct.unpack_from('<HBBI', data, 0)
org, patch_off, file_size = struct.unpack_from('<qqq', data, 8)
print(f"  signature        0x{sig:08X} ({bytes([sig&0xff,(sig>>8)&0xff,(sig>>16)&0xff]).decode('latin1','replace')})")
print(f"  module_align_bits {align_bits}")
print(f"  org              0x{org:X}")
print(f"  patch_table_off  {patch_off}")
print(f"  file_size        {file_size}")
code = data[32:patch_off]
print(f"  code bytes       {len(code)}")
open(sys.argv[2], 'wb').write(code)
PY

echo
echo "== disassembly of the emitted code =="
llvm-objdump -D --triple=aarch64 -b binary "$HERE/A64Probe.bin" 2>/dev/null \
    | sed -n '/<.data>:/,$p' | head -40
