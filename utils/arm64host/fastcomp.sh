#!/bin/bash
# Run a compile inside a cached x86 guest, without rebuilding the guest.
#
# survey.sh and mkdistro.sh spend nearly their whole runtime before the work
# they exist for: AUTO.ISO installs a system, that system recompiles itself and
# builds a distro ISO, and only then does the injected block compile for A64.
# Under TCG that is over an hour per source edit and none of it depends on the
# edit.
#
# So keep the finished vdisk. A cycle here copies the cache, writes the changed
# sources over the installed tree, replaces /Home/Once.ZC with the work, and
# boots. The guest shuts itself down through the debug-exit port when done.
#
#   MODE=kernel   compile /Kernel/KernelA64 -> build/KernelA64.ZXE   (default)
#   MODE=startos  compile /StartOS for A64 and report its errors only
#   MODE=distro   compile /Compiler/CompilerA64, install it over
#                 /Compiler/Compiler.ZXE and snapshot the RAM distro
#                 -> build/CompilerA64.ZXE, build/RAMDistro.BIN
#
# The cache comes from bootcycle.sh or mkdistro.sh; both keep a vdisk that has
# finished AutoFullDistro. Point CACHE at it, default build/.cache-ZealOS.raw.
set -uo pipefail
export MTOOLS_SKIP_CHECK=1
# Cursor's command wrapper rewrites argv[0] to the appimage name; mtools
# dispatches on argv[0], so mcopy/mdir then die with "Unknown mtools command".
mcopy() { bash -c 'exec -a mcopy /usr/bin/mtools "$@"' _ "$@"; }
mmd()   { bash -c 'exec -a mmd   /usr/bin/mtools "$@"' _ "$@"; }
mdir()  { bash -c 'exec -a mdir  /usr/bin/mtools "$@"' _ "$@"; }

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CACHE=${CACHE:-$REPO/build/.cache-ZealOS.raw}
MODE=${MODE:-kernel}
BLKS=${BLKS:-0x30000}
GUEST_TIMEOUT=${GUEST_TIMEOUT:-3600}

[ -f "$CACHE" ] || { echo "no cache at $CACHE -- bootcycle.sh builds one"; exit 1; }

# A distro run replaces the guest's own C:/Compiler/Compiler.ZXE with the
# AArch64 build before snapshotting, so its vdisk boots ARM64 code as x86 and
# page-faults forever with nothing on the serial port. Never cache that one: a
# cache has to come from a kernel-mode guest, whose compiler is untouched.
if [ -f "$CACHE.a64-compiler" ]
then
	echo "== $CACHE was taken after a distro run, so its /Compiler/Compiler.ZXE"
	echo "   is an AArch64 binary and the guest cannot boot. Rebuild the cache"
	echo "   from a kernel-mode guest:"
	echo "     KEEP=1 PROJECTS=/Kernel/KernelA64 ./utils/arm64host/survey.sh"
	echo "   then copy that run's ZealOS.raw over $CACHE."
	exit 1
fi

# The cache carries an installed compiler, and that compiler is what compiles
# whatever this script stages. Editing src/Compiler therefore changes nothing
# here: the emitted code came out byte-identical after a real back-end fix,
# which reads as "the fix did nothing" rather than "the fix was never applied".
# Only a full bootcycle.sh/mkdistro.sh rebuilds the guest's own compiler.
COMPILER_FP=$(cat "$REPO"/src/Compiler/*.ZC "$REPO"/src/Compiler/*.HH 2>/dev/null \
	| sha256sum | cut -c1-16)
FPFILE="$CACHE.compiler-fp"
if [ ! -f "$FPFILE" ]
then
	echo "== warning: $FPFILE missing, cannot tell whether the cached compiler"
	echo "   matches src/Compiler. Write it after a full bootcycle.sh:"
	echo "   cat src/Compiler/*.ZC src/Compiler/*.HH | sha256sum | cut -c1-16 > $FPFILE"
elif [ "$(cat "$FPFILE")" != "$COMPILER_FP" ]
then
	echo "== src/Compiler has changed since the cache was built."
	echo "   The cached guest's compiler would emit code from the OLD sources."
	echo "   Run ./utils/arm64host/bootcycle.sh (full) instead, or FORCE=1 to"
	echo "   compile anyway when the edit is only to Kernel or distro sources."
	[ -z "${FORCE:-}" ] && exit 1
fi

# The kernel project reads only these two trees; the distro snapshots the whole
# source tree, since everything past Load("Compiler") is compiled on the target.
if [ "$MODE" = distro ]
then
	DIRS=${DIRS:-"Apps Compiler DE Demo Doc Home Kernel Misc System"}
else
	DIRS=${DIRS:-"Kernel Compiler"}
fi

WORK="$(mktemp -d)"
trap '[ -n "${KEEP:-}" ] && echo "work=$WORK" || rm -rf "$WORK"' EXIT

echo "== staging ($MODE) =="
cp --reflink=auto "$CACHE" "$WORK/ZealOS.raw"
OFF=$(od -An -tu4 -j454 -N4 "$WORK/ZealOS.raw" | tr -d ' ')
IMG="$WORK/ZealOS.raw@@$((OFF * 512))"

# git ls-files so ignored blobs under src/ stay out, as build-iso.sh does.
mkdir -p "$WORK/src" "$WORK/root"
WANT=""
for d in $DIRS; do [ -d "$REPO/src/$d" ] && WANT="$WANT src/$d"; done
( cd "$REPO" && git ls-files -co --exclude-standard -z -- $WANT | \
	tar --null -T - --ignore-failed-read -cf - ) | tar -xf - -C "$WORK/src"
rm -f "$WORK/src/src/Home/Registry.ZC" "$WORK/src/src/Home/MakeHome.ZC" \
	  "$WORK/src/src/Boot/Kernel.ZXE"
# Overlaying C:/Kernel kills the x86 guest: StartOS parses KernelC.HH and
# _externs A64-only labels that the running x86 kernel does not export.
# Compile from /Tmp/A64Src instead; C:/ stays a bootable x86 tree.
mmd -i "$IMG" ::/Tmp/A64Src 2>/dev/null || true
for d in $DIRS; do
	[ -d "$WORK/src/src/$d" ] || continue
	mcopy -s -Q -n -o -i "$IMG" "$WORK/src/src/$d" ::/Tmp/A64Src/ < /dev/null || exit 1
done
# StartOS includes C:/Kernel/KernelC.HH. A cache that once had A64 sources
# overlaid still carries `_extern _A64_TASK_ENTRY` there; x86 StartOS panics
# on it before Once.ZC runs. Host file guards that _extern with TARGET_HOST_A64.
mcopy -Q -n -o -i "$IMG" "$REPO/src/Kernel/KernelC.HH" ::/Kernel/KernelC.HH < /dev/null || exit 1
if [ "$MODE" = distro ]
then
	# StartOS.ZC and the Home templates sit at the top of src/. For the RAM
	# snapshot they still have to land on C:, after the guest has booted.
	( cd "$REPO" && git ls-files -co --exclude-standard -z -- 'src/*.ZC' 'src/*.DD' | \
		tar --null -T - --ignore-failed-read -cf - ) | tar -xf - -C "$WORK/root"
	mcopy -Q -n -o -i "$IMG" "$WORK/root/src"/* ::/Tmp/A64Src/ < /dev/null || exit 1
	# DoDistroRAM snapshots C:, and its `Copy("::/*", "A:/")` is what puts the
	# root files in the image, so they have to land on C: as well. Staging them
	# under /Tmp/A64Src alone leaves the cache's StartOS.ZC in the distro and an
	# edit to it silently does nothing. Once.ZC goes down here too and is
	# overwritten by this script's own further down, which is the one that runs.
	mcopy -Q -n -o -i "$IMG" "$WORK/root/src"/* ::/ < /dev/null || exit 1
fi

if [ "$MODE" = distro ]
then
	cat > "$WORK/body.ZC" <<PY
	try
	{
		// CompilerA64.PRJ includes /Kernel/KernelA.HH. Those headers must
		// match the A64 CTask layout; the running x86 kernel does not use
		// them after StartOS has already compiled.
		Copy("/Tmp/A64Src/Kernel/KernelA.HH", "/Kernel/KernelA.HH");
		Copy("/Tmp/A64Src/Kernel/KernelB.HH", "/Kernel/KernelB.HH");
		Copy("/Tmp/A64Src/Kernel/KernelC.HH", "/Kernel/KernelC.HH");
		_rc = Comp("/Tmp/A64Src/Compiler/CompilerA64", , "/Tmp/CompilerA64.ZXE", , TARGET_A64);
	}
	catch
	{
		PutExcept(OFF);
	}
	Fs->put_doc = _op;
	DocWrite(_ed);
	_s = MStrPrint("errs=%d", _rc);
	FileWrite("/Tmp/RC00", _s, StrLen(_s));
	Free(_s);
}
Copy("/Tmp/CompilerA64.ZXE", "C:/Compiler/Compiler.ZXE");
#define RAMDISTRO_NO_AUTORUN
#include "::/Misc/DoDistroRAM"
MakeRAMDistro($BLKS);
PY
	PULL="CompilerA64.ZXE:$REPO/build/CompilerA64.ZXE RAMDistro.BIN:$REPO/build/RAMDistro.BIN"
elif [ "$MODE" = startos ]
then
	# StartOS is what the target runs after Load("Compiler"), and it is where the
	# on-target compile error lives. Compiling it here puts the error in a doc
	# instead of on the target framebuffer, which nothing reads back. Its includes
	# are absolute, so /System and ~/MakeHome come from the cache's installed tree
	# rather than the staged sources.
	cat > "$WORK/body.ZC" <<PY
	try
	{
		Copy("/Tmp/A64Src/Kernel/KernelA.HH", "/Kernel/KernelA.HH");
		Copy("/Tmp/A64Src/Kernel/KernelB.HH", "/Kernel/KernelB.HH");
		Copy("/Tmp/A64Src/Kernel/KernelC.HH", "/Kernel/KernelC.HH");
		_rc = Comp("/StartOS.ZC", , "/Tmp/SO00.ZXE", , TARGET_A64);
	}
	catch
	{
		PutExcept(OFF);
	}
	Fs->put_doc = _op;
	DocWrite(_ed);
	_s = MStrPrint("errs=%d", _rc);
	FileWrite("/Tmp/RC00", _s, StrLen(_s));
	Free(_s);
}
PY
	PULL=""
else
	cat > "$WORK/body.ZC" <<PY
	try
	{
		_rc = Comp("/Tmp/A64Src/Kernel/KernelA64", , "/Tmp/SV00.ZXE", , TARGET_A64);
	}
	catch
	{
		PutExcept(OFF);
	}
	Fs->put_doc = _op;
	DocWrite(_ed);
	_s = MStrPrint("errs=%d", _rc);
	FileWrite("/Tmp/RC00", _s, StrLen(_s));
	Free(_s);
}
PY
	PULL="SV00.ZXE:$REPO/build/KernelA64.ZXE"
fi

# /Home/Once.ZC is what the first terminal includes at boot (HomeSys.ZC's
# StartUpTasks XTalks it). Replacing it turns the boot into the compile.
{
	echo '// Written by utils/arm64host/fastcomp.sh. Compile for A64 and shut down.'
	echo '{'
	echo '	CDoc *_ed = DocNew("/Tmp/ERR00.DD");'
	echo '	CDoc *_op = Fs->put_doc;'
	echo '	I64  _rc  = -1;'
	echo '	U8	*_s;'
	echo ''
	echo '	FileWrite("/Tmp/SVMARK", "start", 5);'
	echo '	Fs->put_doc = _ed;'
	cat "$WORK/body.ZC"
	echo 'OutU8(0x501, 0x31);'
} > "$WORK/Once.ZC"
# Both places: `Cd; #include "Once"` resolves /Home/Once.ZC when the install made
# one and the root copy otherwise, and which exists depends on the install path
# the cache came from.
mcopy -Q -n -o -i "$IMG" "$WORK/Once.ZC" ::/Home/Once.ZC < /dev/null || exit 1
mcopy -Q -n -o -i "$IMG" "$WORK/Once.ZC" ::/Once.ZC < /dev/null || exit 1

[ "$MODE" = distro ] && touch "$WORK/ZealOS.raw.a64-compiler"
echo "== running guest =="
# ZealOS reports compile errors on its VGA console, not the serial port, so a
# guest that hangs instead of reaching the debug-exit port leaves nothing in the
# log. Screendump it shortly before the timeout would kill it.
(
	for _ in $(seq 1 600); do [ -S "$WORK/mon" ] && break; sleep 1; done
	sleep $((GUEST_TIMEOUT - 60))
	[ -S "$WORK/mon" ] || exit 0
	printf 'screendump /tmp/fastcomp-console.ppm\n' \
		| timeout 20 socat - "UNIX-CONNECT:$WORK/mon" >/dev/null 2>&1
) >/dev/null 2>&1 &
SHOT=$!
trap 'kill $SHOT 2>/dev/null; [ -n "${KEEP:-}" ] && echo "work=$WORK" || rm -rf "$WORK"' EXIT

# setsid: a guest that never reaches the debug-exit port outlives a kill of this
# script otherwise, exactly as survey.sh found.
KVM=''
[ -w /dev/kvm ] && KVM='-accel kvm'
setsid timeout "$GUEST_TIMEOUT" qemu-system-x86_64 -machine q35 $KVM \
	-drive format=raw,file="$WORK/ZealOS.raw" -m 1G -rtc base=localtime -smp 4 \
	-device isa-debug-exit -display none \
	-monitor "unix:$WORK/mon,server,nowait" >"$WORK/qemu.log" 2>&1

for m in SVMARK RC00; do
	mcopy -i "$IMG" "::/Tmp/$m" "$WORK/$m" 2>/dev/null && echo "  $m: $(cat "$WORK/$m")"
done
mcopy -i "$IMG" ::/Tmp/ERR00.DD "$WORK/ERR00.DD" 2>/dev/null && \
	tr -d '\0' < "$WORK/ERR00.DD" | strings | grep -aE 'ERROR:|Errs:|A64WIDE' | head -60
grep -q "errs=0" "$WORK/RC00" 2>/dev/null || { echo "COMPILE FAILED"; exit 1; }

for p in $PULL
do
	src=${p%%:*}; dst=${p#*:}
	mcopy -i "$IMG" "::/Tmp/$src" "$dst" 2>/dev/null \
		|| { echo "MISSING ::/Tmp/$src"; mdir -i "$IMG" ::/Tmp | tail -15; exit 1; }
	echo "  wrote $dst ($(stat -c%s "$dst") bytes)"
done

[ "$MODE" = distro ] || python3 "$HERE/brkscan.py" "$REPO/build/KernelA64.ZXE" \
	> "$HERE/missing.txt" && tail -4 "$HERE/missing.txt"
