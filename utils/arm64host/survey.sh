#!/bin/bash
# Rank the unlowered opcodes by how often real code hits them.
#
# Compiles every .ZC under a set of guest directories with TARGET_A64 and dumps
# the backend's a64_missing histogram. Compilation only emits a module, so
# targeting A64 from an x86 guest is safe; files that fail to compile are
# skipped and the histogram still accumulates over the rest.
set -uo pipefail
export MTOOLS_SKIP_CHECK=1

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TIMEOUT=${TIMEOUT:-900}
DIRS=${DIRS:-"/Kernel /Compiler"}
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

BUILD="$REPO/build/.survey-build-iso.sh"
python3 - "$REPO/build/build-iso.sh" "$BUILD" "$WORK" <<'EOF'
import sys
src, dst, work = sys.argv[1:4]
s = open(src).read()
s = s.replace('\trm -rf "$TMPDIR"',
              '\tcp "$TMPDISK" %s/ZealOS.raw 2>/dev/null || true\n\trm -rf "$TMPDIR"' % work, 1)
# build-iso.sh runs QEMU unbounded; a guest that never reaches its shutdown port
# runs forever, and killing this script does not reach it. setsid gives the guest
# its own process group so timeout can kill the whole thing.
s = s.replace('"$QEMU_BIN_PATH/qemu-system-x86_64"',
              'setsid timeout ${GUEST_TIMEOUT:-1000} "$QEMU_BIN_PATH/qemu-system-x86_64"')
open(dst, 'w').write(s)
EOF
chmod +x "$BUILD"

AF5="$REPO/src/Misc/Auto/AutoFullDistro5.ZC"
# A run killed before its trap fires leaves the injected compile block behind.
# Saving that as the original appends a second copy every run, so the checked-in
# file is the baseline, not the working tree's.
git -C "$REPO" checkout -- "$AF5"
cp "$AF5" "$WORK/AF5.orig"
restore() { cp "$WORK/AF5.orig" "$AF5"; rm -f "$BUILD"; }
trap 'restore; [ -n "${KEEP:-}" ] && echo "work=$WORK" || rm -rf "$WORK"' EXIT

PROJECTS="${PROJECTS:-/Kernel/Kernel /Compiler/Compiler}" python3 - "$AF5" <<'EOF'
import sys, os
p = sys.argv[1]
projects = os.environ['PROJECTS'].split()
body = 'FileWrite("/Tmp/SVMARK", "start", 5);\n'
for i, pr in enumerate(projects):
    body += (
        'FileWrite("/Tmp/M1", "1", 1);\n'
        '{\n'
        '\tCDoc *_ed%02d = DocNew("/Tmp/ERR%02d.DD");\n'
        '\tCDoc *_op%02d = Fs->put_doc;\n'
        '\tI64 _rc%02d = -1;\n'
        '\tU8 *_s%02d;\n'
        '\tFileWrite("/Tmp/M2", "2", 1);\n'
        '\tFs->put_doc = _ed%02d;\n'
        '\ttry\n\t{\n'
        '\t\t_rc%02d = Comp("%s", , "/Tmp/SV%02d.ZXE", , TARGET_A64);\n'
        '\t}\n\tcatch\n\t{\n\t\tPutExcept(OFF);\n\t}\n'
        '\tFs->put_doc = _op%02d;\n'
        '\tFileWrite("/Tmp/M3", "3", 1);\n'
        '\tDocWrite(_ed%02d);\n'
        '\tFileWrite("/Tmp/M4", "4", 1);\n'
        '\t_s%02d = MStrPrint("errs=%%d", _rc%02d);\n'
        '\tFileWrite("/Tmp/RC%02d", _s%02d, StrLen(_s%02d));\n'
        '\tFree(_s%02d);\n'
        '}\n'
        % (i, i, i, i, i, i, i, pr, i, i, i, i, i, i, i, i, i))
s = open(p, encoding='latin1').read()
anchor = 'OutU8(0x501,0x31);'
assert anchor in s, 'no shutdown anchor in AutoFullDistro5.ZC'
s = s.replace(anchor, body + anchor, 1)
open(p, 'w', encoding='latin1').write(s)
print("[survey] projects: %s" % " ".join(projects), file=sys.stderr)
EOF

echo "== building survey image =="
"$BUILD" >"$WORK/build.log" 2>&1 || { echo "build failed"; tail -20 "$WORK/build.log"; exit 1; }
[ -f "$WORK/ZealOS.raw" ] || { echo "no vdisk produced"; exit 1; }

OFF=$(od -An -tu4 -j454 -N4 "$WORK/ZealOS.raw" | tr -d ' ')
IMG="$WORK/ZealOS.raw@@$((OFF*512))"
mkdir -p "$WORK/zxe"
mcopy -i "$IMG" "::/Tmp/SV*.ZXE" "$WORK/zxe/" 2>/dev/null
echo "== per-project result =="
for m in SVMARK M1 M2 M3 M4 RC00 RC01 RC02; do
  mcopy -i "$IMG" "::/Tmp/$m" "$WORK/$m" 2>/dev/null && echo "  $m: $(cat "$WORK/$m")"
done
for e in ERR00.DD ERR01.DD; do
  mcopy -i "$IMG" "::/Tmp/$e" "$WORK/$e" 2>/dev/null && {
    echo "== $e =="; tr -d '\0' < "$WORK/$e" | strings | grep -E 'ERROR:|Errs:' | head -25; }
done
N=$(ls "$WORK/zxe" 2>/dev/null | wc -l)
echo "== extracted $N modules =="
[ "$N" -gt 0 ] || { echo "no modules produced"; mdir -i "$IMG" ::/Tmp | tail -12; exit 1; }
python3 "$HERE/brkscan.py" "$WORK"/zxe/*.ZXE | tee "$HERE/missing.txt"
