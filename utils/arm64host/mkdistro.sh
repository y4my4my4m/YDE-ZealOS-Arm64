#!/bin/bash
# Build an AArch64 RAM distro.
#
# Everything KMain reaches after Load("Compiler") is source, compiled on the
# target. /Compiler/Compiler.ZXE is not: it is the module Load pulls in, and the
# stock distro's copy is x86 machine code, so _CALL jumps into it and takes a PC
# alignment fault. This compiles /Compiler/CompilerA64 with TARGET_A64 inside the
# x86 guest, installs it over /Compiler/Compiler.ZXE, and snapshots the tree with
# DoDistroRAM.ZC.
#
# Output: build/RAMDistro.BIN and build/CompilerA64.ZXE.
set -uo pipefail
export MTOOLS_SKIP_CHECK=1

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
# MakeRAMDistro allocates the image and BlkDevInit rounds max_blk up from
# MSize(), so the file comes out at twice the request: this is the 96MB that
# DoDistroRAM.ZC itself defaults to, and it writes 128MB. Asking for 128MB
# writes 256MB, and that FileWrite through the guest's vdisk is most of the run.
BLKS=${BLKS:-0x30000}
WORK="$(mktemp -d)"

BUILD="$REPO/build/.mkdistro-build-iso.sh"
python3 - "$REPO/build/build-iso.sh" "$BUILD" "$WORK" <<'EOF'
import sys
src, dst, work = sys.argv[1:4]
s = open(src).read()
s = s.replace('\trm -rf "$TMPDIR"',
              '\tcp "$TMPDISK" %s/ZealOS.raw 2>/dev/null || true\n\trm -rf "$TMPDIR"' % work, 1)
s = s.replace('"$QEMU_BIN_PATH/qemu-system-x86_64"',
              'setsid timeout ${GUEST_TIMEOUT:-4200} "$QEMU_BIN_PATH/qemu-system-x86_64"')
s = s.replace('-device isa-debug-exit',
              '-device isa-debug-exit -monitor unix:%s/mon,server,nowait' % work, 1)
open(dst, 'w').write(s)
EOF
chmod +x "$BUILD"

(
	for _ in $(seq 1 900); do [ -S "$WORK/mon" ] && break; sleep 1; done
	sleep $(( ${GUEST_TIMEOUT:-4200} - 240 ))
	[ -S "$WORK/mon" ] || exit 0
	printf 'screendump %s/guest-console.ppm\n' "$WORK" \
		| timeout 20 socat - "UNIX-CONNECT:$WORK/mon" >/dev/null 2>&1
) >/dev/null 2>&1 &
SHOT_PID=$!

AF5="$REPO/src/Misc/Auto/AutoFullDistro5.ZC"
git -C "$REPO" checkout -- "$AF5"
cp "$AF5" "$WORK/AF5.orig"
trap 'cp "$WORK/AF5.orig" "$AF5"; rm -f "$BUILD"; kill $SHOT_PID 2>/dev/null;
      [ -n "${KEEP:-}" ] && echo "work=$WORK" || rm -rf "$WORK"' EXIT INT TERM

BLKS="$BLKS" python3 - "$AF5" <<'EOF'
import sys, os
p = sys.argv[1]
# The compile writes its errors to a doc so they survive the guest, the way
# survey.sh does; the guest's console is VGA and its log is not.
body = '''FileWrite("/Tmp/DMARK", "start", 5);
{
	CDoc *_ed = DocNew("/Tmp/DERR.DD");
	CDoc *_op = Fs->put_doc;
	I64 _rc = -1;
	U8 *_s;
	Fs->put_doc = _ed;
	try
		_rc = Comp("/Compiler/CompilerA64", , "/Tmp/CompilerA64.ZXE", , TARGET_A64);
	catch
		PutExcept(OFF);
	Fs->put_doc = _op;
	DocWrite(_ed);
	_s = MStrPrint("errs=%%d", _rc);
	FileWrite("/Tmp/DRC", _s, StrLen(_s));
	Free(_s);
}
Copy("/Tmp/CompilerA64.ZXE", "C:/Compiler/Compiler.ZXE");
FileWrite("/Tmp/DSTEP", "copied", 6);
#define RAMDISTRO_NO_AUTORUN
#include "::/Misc/DoDistroRAM"
MakeRAMDistro(%s);
FileWrite("/Tmp/DSTEP2", "made", 4);
''' % os.environ['BLKS']
s = open(p, encoding='latin1').read()
anchor = 'OutU8(0x501,0x31);'
assert anchor in s, 'no shutdown anchor in AutoFullDistro5.ZC'
open(p, 'w', encoding='latin1').write(s.replace(anchor, body + anchor, 1))
EOF

# The guest's own /Compiler/Compiler.ZXE is replaced with the AArch64 build
# below, so this run's vdisk boots ARM64 code as x86. Mark it: fastcomp.sh
# refuses a cache carrying this file.
touch "$WORK/ZealOS.raw.a64-compiler"
echo "== building guest image =="
"$BUILD" >"$WORK/build.log" 2>&1 || { echo "build failed"; tail -20 "$WORK/build.log"; exit 1; }
[ -f "$WORK/ZealOS.raw" ] || { echo "no vdisk produced"; exit 1; }

OFF=$(od -An -tu4 -j454 -N4 "$WORK/ZealOS.raw" | tr -d ' ')
IMG="$WORK/ZealOS.raw@@$((OFF*512))"
for m in DMARK DRC DSTEP DSTEP2; do
	mcopy -i "$IMG" "::/Tmp/$m" "$WORK/$m" 2>/dev/null && echo "  $m: $(cat "$WORK/$m")"
done
mcopy -i "$IMG" "::/Tmp/DERR.DD" "$WORK/DERR.DD" 2>/dev/null && {
	echo "== compile =="; tr -d '\0' < "$WORK/DERR.DD" | strings \
		| grep -aE 'ERROR:|Errs:|A64WIDE' | head -20; }

mcopy -i "$IMG" "::/Tmp/CompilerA64.ZXE" "$REPO/build/CompilerA64.ZXE" 2>/dev/null \
	&& echo "== CompilerA64.ZXE $(stat -c%s "$REPO/build/CompilerA64.ZXE") bytes =="
mcopy -i "$IMG" "::/Tmp/RAMDistro.BIN" "$WORK/RAMDistro.BIN" 2>/dev/null || {
	echo "no RAMDistro.BIN"; mdir -i "$IMG" ::/Tmp | tail -15; exit 1; }
mv "$WORK/RAMDistro.BIN" "$REPO/build/RAMDistro.BIN"
echo "== RAMDistro.BIN $(stat -c%s "$REPO/build/RAMDistro.BIN") bytes =="
