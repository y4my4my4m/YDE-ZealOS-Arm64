#!/bin/bash
# Boot the KStartA64 prototype headless and capture its framebuffer.
#
# QEMU is driven through a monitor unix socket so the whole thing is scriptable:
# boot, wait for the splash to be drawn, `screendump`, kill. Output is shot.ppm
# plus shot.png when Pillow is available.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
MON=/tmp/qmon-yde-a64.$$
WAIT=${WAIT:-22}

[ -f vars.fd ] || cp "$FWVARS" vars.fd
[ -f yde-a64.img ] || { echo "run ./mkdisk.sh kstart.elf first" >&2; exit 1; }
rm -f shot.ppm shot.png serial.txt

qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a72 -smp 2 -m 2G \
    -drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
    -drive if=pflash,format=raw,unit=1,file=vars.fd \
    -drive format=raw,file=yde-a64.img \
    -device ramfb -display none -serial file:serial.txt \
    -monitor "unix:$MON,server,nowait" &
QPID=$!
trap 'kill $QPID 2>/dev/null || true; rm -f "$MON"' EXIT

MON="$MON" WAIT="$WAIT" OUT="$HERE/shot.ppm" python3 - <<'PY'
import os, socket, time
time.sleep(float(os.environ["WAIT"]))
s = socket.socket(socket.AF_UNIX)
s.connect(os.environ["MON"])
time.sleep(0.5)
s.recv(65536)
s.sendall(b"screendump " + os.environ["OUT"].encode() + b"\n")
time.sleep(2.5)
s.close()
PY

sleep 1
kill $QPID 2>/dev/null || true
wait 2>/dev/null || true

python3 -c "from PIL import Image; Image.open('shot.ppm').save('shot.png')" 2>/dev/null \
    && echo "wrote shot.ppm and shot.png" \
    || echo "wrote shot.ppm (install Pillow for png)"
grep -aE "prototype OK|framebuffer" serial.txt | tail -2 || true
