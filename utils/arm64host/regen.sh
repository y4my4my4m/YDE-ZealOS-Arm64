#!/bin/bash
# Regenerate every generated AArch64 kernel source.
#
# The generated files are derived from their x86 originals, so they are rebuilt
# rather than edited. Order matters: mkkernelprj.py discovers substitutions by
# looking for *A64.ZC next to an original, so the stubs and KConfigA64 have to
# exist first.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

find "$REPO/src/Kernel" -name '*A64.ZC' -delete
rm -f "$REPO"/src/Kernel/KernelA64.PRJ

python3 "$HERE/mkkstart.py"
python3 "$HERE/mkstubs.py" | tail -1

# KStartA64.ZC covers all three boot stages, so their per-file stubs must go or
# the same labels get defined twice.
rm -f "$REPO"/src/Kernel/KStart16A64.ZC "$REPO"/src/Kernel/KStart32A64.ZC \
      "$REPO"/src/Kernel/KStart64A64.ZC

# KConfigA64 is not a stub: KConfigNew prompts at the console, which a headless
# cross-compile cannot answer, so it gets the defaults the prompts offer.
python3 - "$REPO" <<'EOF'
import sys, os
repo = sys.argv[1]
src = open(os.path.join(repo, 'src/Kernel/KConfig.ZC'), encoding='latin1').read()
a = src.find('CKConfig *KConfigNew()')
b = src.find('\n}\n', a) + 3
new = '''CKConfig *KConfigNew()
{//Non-interactive. KConfigNew prompts at the console for the cache size, boot
//drive and options; a cross-compile has no console, so the same defaults the
//prompts offer are supplied directly. Drive letters match KMain.ZC:19-23.\n//The cache is a fixed 512K rather than Scale2Mem(0x80000,0x8000000): that\n//scales with RAM and asks for up to 128M, which the bring-up arena cannot\n//serve, and nothing reads a disk on this target yet.
\tCKConfig *c = CAlloc(sizeof(CKConfig));

\tc->add_dev\t\t\t\t\t= DocNew;
\tc->home_dir \t\t\t\t= StrNew("::/Home");
\tc->disk_cache_size_exp\t\t= StrNew("0x80000");
\tc->boot_drive_let\t\t\t= 'C';
\tc->mount_ide_auto_hd_let\t= 'C';
\tc->mount_ide_auto_cd_let\t= 'T';
\treturn c;
}
'''
open(os.path.join(repo, 'src/Kernel/KConfigA64.ZC'), 'w', encoding='latin1').write(
    '//AArch64 kernel config. Differs from KConfig.ZC only in KConfigNew, which\n'
    '//must not prompt.\n' + src[:a] + new + src[b:])
EOF

# Whole-function replacements for generated A64 sources. A file named
# <A64File>.<FunName>.ZC replaces that function's definition, for routines whose
# x86 body has no AArch64 meaning at all.
python3 - "$REPO" "$HERE" <<'EOF'
import sys, os, glob, re
repo, here = sys.argv[1], sys.argv[2]
for f in sorted(glob.glob(os.path.join(here, 'impl/zcfun/*.ZC'))):
    stem = os.path.basename(f)[:-3]
    a64, fun = stem.split('.', 1)
    hits = glob.glob(os.path.join(repo, 'src/Kernel', a64 + '.ZC')) or \
           glob.glob(os.path.join(repo, 'src/Kernel', '*', a64 + '.ZC'))
    if not hits:
        # No stub file for this one: mkstubs only makes an A64 copy of a source
        # that carries x86 assembly. Start from the original, which
        # mkkernelprj.py then substitutes because the name now exists.
        orig = glob.glob(os.path.join(repo, 'src/Kernel', a64[:-3] + '.ZC')) or \
               glob.glob(os.path.join(repo, 'src/Kernel', '*', a64[:-3] + '.ZC'))
        if not orig:
            raise SystemExit('%s: no %s.ZC under src/Kernel' % (stem, a64))
        hits = [os.path.join(os.path.dirname(orig[0]), a64 + '.ZC')]
        open(hits[0], 'w', encoding='latin1').write(
            open(orig[0], encoding='latin1').read())
    dst = hits[0]
    src = open(dst, encoding='latin1').read()
    m = re.search(r'^[A-Za-z_][A-Za-z0-9_ *]*\b' + re.escape(fun) + r'\s*\(',
                  src, re.M)
    if not m:
        raise SystemExit('%s: %s not found in %s' % (stem, fun, dst))
    end = src.index('\n}\n', m.start()) + 3
    open(dst, 'w', encoding='latin1').write(
        src[:m.start()] + open(f, encoding='latin1').read() + src[end:])
    print('  %s: replaced %s' % (a64, fun))
EOF

# ZealC implementations of stubbed routines, concatenated into one file the
# project includes after KMain so the kernel declarations are all in scope. The
# asm trampolines reference them forward; AsmResolve fixes those up.
IMPLZC="$REPO/src/Kernel/A64Impl.ZC"
{
	echo "//Generated from utils/arm64host/impl/zealc/ by regen.sh."
	echo
	for f in "$HERE"/impl/zealc/*.ZC; do
		[ -e "$f" ] || continue
		cat "$f"
		echo
	done
} > "$IMPLZC"
echo "  A64Impl.ZC: $(ls "$HERE"/impl/zealc/*.ZC 2>/dev/null | wc -l) ZealC implementations"

python3 "$HERE/mkkernelprj.py" | tail -1
