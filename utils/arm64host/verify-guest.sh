#!/bin/bash
# Compile the tree inside x86 YDE and report whether it built.
#
# This is the only real verification for ZealC changes: the compiler is the OS,
# so the source can only be checked by running it. build-iso.sh already drives
# the loop headless (auto-install, mcopy src/ in, recompile, extract
# DVDKernel.ZXE); this wrapper adds failure diagnosis.
#
# Two things make a failing build hard to see:
#  - ZealOS reports compile errors on its VGA console, not the serial port, so
#    there is nothing to capture from a log. The guest console is screendumped
#    through the QEMU monitor instead.
#  - The guest only powers itself off via isa-debug-exit on success, so a
#    compile error hangs forever. Hence the timeout.
#
# About 50s when it passes, once build/limine is cached.
#
# Usage: ./verify-guest.sh [-k]     -k keeps the work dir
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
KEEP=0
[ "${1:-}" = "-k" ] && KEEP=1

TIMEOUT=${TIMEOUT:-300}
WORK="$(mktemp -d)"
MON="$WORK/mon"
SHOT="$WORK/guest-console.ppm"
BUILD="$REPO/build/.verify-build-iso.sh"

cleanup() {
    rm -f "$BUILD"
    if [ $KEEP -eq 1 ]; then echo "work dir kept: $WORK"; else rm -rf "$WORK"; fi
}
trap cleanup EXIT

# Attach a monitor socket to the build boot without touching the tracked script.
# Two edits to the tracked script, neither of them in place: attach a monitor
# socket, and bound the guest. build-iso.sh runs QEMU with no timeout, so a guest
# that never reaches its shutdown port -- a compile error, a prompt with nobody to
# answer it -- runs forever. `timeout` on this script would not reach it either,
# since it signals only its direct child; setsid puts the guest in its own group
# for timeout to kill.
sed -e "s#-device isa-debug-exit#-device isa-debug-exit -monitor unix:$MON,server,nowait#g" \
    -e "s#\"\$QEMU_BIN_PATH/qemu-system-x86_64\"#setsid timeout ${GUEST_TIMEOUT:-600} \"\$QEMU_BIN_PATH/qemu-system-x86_64\"#g" \
    "$REPO/build/build-iso.sh" > "$BUILD"
chmod +x "$BUILD"

echo "== compiling tree inside x86 YDE (headless, timeout ${TIMEOUT}s) =="
START=$(date +%s)
# build-iso.sh spawns QEMU, and `timeout` only signals the shell it started,
# so a timed-out build used to leave its guest running forever. Run the whole
# thing in its own process group and tear the group down.
setsid sh -c "cd '$REPO/build' && ./.verify-build-iso.sh --headless" > "$WORK/build.log" 2>&1 &
BUILD_PID=$!
BUILD_PGID=$(ps -o pgid= "$BUILD_PID" 2>/dev/null | tr -d ' ')
# The watchdog screendumps before killing: the monitor socket dies with QEMU,
# so a capture after teardown would always come back empty.
( sleep "$TIMEOUT"
  touch "$WORK/timed_out"
  if [ -S "$MON" ]; then
      MON="$MON" SHOT="$WORK/shot.ppm" python3 - <<'EOF' 2>/dev/null
import os, socket, time
try:
    s = socket.socket(socket.AF_UNIX); s.connect(os.environ["MON"])
    time.sleep(0.3); s.recv(65536)
    s.sendall(b"screendump " + os.environ["SHOT"].encode() + b"\n")
    time.sleep(2); s.close()
except Exception: pass
EOF
  fi
  kill -TERM "-$BUILD_PGID" 2>/dev/null; sleep 5
  kill -KILL "-$BUILD_PGID" 2>/dev/null ) &
WATCHDOG=$!
wait "$BUILD_PID"
RC=$?
kill "$WATCHDOG" 2>/dev/null
# Nothing this build started may outlive it.
kill -KILL "-$BUILD_PGID" 2>/dev/null
[ -f "$WORK/timed_out" ] && RC=124
END=$(date +%s)
echo "== elapsed $((END-START))s, exit $RC =="

if [ $RC -eq 124 ]; then
    echo "== TIMED OUT: guest stopped, almost certainly on a compile error =="
fi

# On any failure, grab what the guest console is showing. The monitor socket
# only exists while QEMU is alive, so this is best-effort.
if [ $RC -ne 0 ] && [ ! -f "$WORK/shot.ppm" ] && [ -S "$MON" ]; then
    MON="$MON" SHOT="$SHOT" python3 - <<'PY' 2>/dev/null
import os, socket, time
try:
    s = socket.socket(socket.AF_UNIX); s.connect(os.environ["MON"])
    time.sleep(0.3); s.recv(65536)
    s.sendall(b"screendump " + os.environ["SHOT"].encode() + b"\n")
    time.sleep(2); s.close()
except Exception:
    pass
PY
    if [ -f "$SHOT" ]; then
        cp "$SHOT" "$HERE/guest-error.ppm"
        python3 -c "from PIL import Image; Image.open('$HERE/guest-error.ppm').save('$HERE/guest-error.png')" 2>/dev/null
        echo "== guest console captured: $HERE/guest-error.png =="
    fi
fi

if [ $RC -ne 0 ] || grep -q "DVDKernel.ZXE missing" "$WORK/build.log" 2>/dev/null; then
    echo "== FAILED =="
    grep -iE "ERROR|missing" "$WORK/build.log" | tail -5
    exit 1
fi

echo "== OK: guest compiled the tree and produced a kernel =="
exit 0
