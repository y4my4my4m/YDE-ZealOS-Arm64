#!/bin/bash
# Compile the tree inside x86 YDE and report whether it built.
#
# This is the only real verification for ZealC changes: the compiler is the OS,
# so the source can only be checked by running it. build-iso.sh already drives
# the whole loop headless (auto-install, mcopy src/ in, recompile, extract
# DVDKernel.ZXE); this wrapper adds serial capture so a guest compile error
# shows its message instead of only surfacing as a missing kernel, and exits
# non-zero on failure so it can gate a change.
#
# Takes about 4 minutes with KVM.
#
# Usage: ./verify-guest.sh [-k]     -k keeps the work dir on failure
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
KEEP=0
[ "${1:-}" = "-k" ] && KEEP=1

WORK="$(mktemp -d)"
SERIAL="$WORK/guest-serial.log"
BUILD="$WORK/build-iso.sh"

# Inject serial capture into the QEMU invocations without touching the tracked
# script. Both boots append to the same log.
sed "s#-device isa-debug-exit#-device isa-debug-exit -serial file:$SERIAL#g" \
    "$REPO/build/build-iso.sh" > "$BUILD"
chmod +x "$BUILD"
cp "$BUILD" "$REPO/build/.verify-build-iso.sh"

echo "== compiling tree inside x86 YDE (headless) =="
START=$(date +%s)
( cd "$REPO/build" && ./.verify-build-iso.sh --headless ) > "$WORK/build.log" 2>&1
RC=$?
END=$(date +%s)
rm -f "$REPO/build/.verify-build-iso.sh"

echo "== elapsed $((END-START))s, exit $RC =="

# ZealC reports compile failures on the guest console. Surface them.
if [ -f "$SERIAL" ]; then
    if grep -aiE "error|exception|Undefined|Invalid lval|Duplicate|throw" "$SERIAL" \
         | grep -avE "ERROR\"$|no error" | head -30 > "$WORK/errs.txt"; then
        if [ -s "$WORK/errs.txt" ]; then
            echo "== guest compile diagnostics =="
            cat "$WORK/errs.txt"
        fi
    fi
fi

if [ $RC -ne 0 ] || grep -q "DVDKernel.ZXE missing" "$WORK/build.log" 2>/dev/null; then
    echo "== FAILED =="
    tail -20 "$WORK/build.log"
    [ $KEEP -eq 1 ] && echo "work dir kept: $WORK" || rm -rf "$WORK"
    exit 1
fi

echo "== OK: guest compiled the tree and produced a kernel =="
grep -E "ISOs built" -A3 "$WORK/build.log" 2>/dev/null | head -5
rm -rf "$WORK"
exit 0
