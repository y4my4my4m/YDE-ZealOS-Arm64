#!/bin/bash
# Build KernelA64.ZXE, CompilerA64.ZXE, the RAM distro and the ISO.
#
# ZealC compiles only inside ZealOS, so x86 guests run the compiles. Each boots
# a copy of one installed vdisk, build/.cache-guest.raw, whose own compiler is
# rebuilt whenever src/Compiler changes. The distro image is written on the
# host by mkredsea.py.
#
# Usage: build-all.sh [kernel|compiler|distro|iso]...	default: all
#   FRESH=1		reinstall the cached guest from source first
set -uo pipefail
export MTOOLS_SKIP_CHECK=1
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CACHE="$REPO/build/.cache-guest.raw"
WHAT=${*:-kernel compiler distro iso}
GUEST_TIMEOUT=${GUEST_TIMEOUT:-120}
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# StartOS in the guest compiles these against the running x86 kernel and
# compiler. The current ones wait in /Tmp until it is up.
HEADERS="Kernel/KernelA.HH Kernel/KernelB.HH Kernel/KernelC.HH
	Compiler/CompilerA.HH Compiler/CompilerB.HH"

want() { [[ " $WHAT " == *" $1 "* ]]; }

img() { echo "$1@@$(($(od -An -tu4 -j454 -N4 "$1") * 512))"; }

put() { mcopy -s -Q -n -o -i "$@" </dev/null; }

fingerprint() {
	( cd "$REPO/src" && cat Compiler/*.ZC Compiler/*.HH Compiler/*.PRJ Kernel/Kernel?.HH ) \
		| sha256sum | cut -c1-16
}

install_guest() {	# AUTO.ISO install, which also compiles everything once.
	git clone -q --shared --no-checkout "$REPO" "$WORK/t" && git -C "$WORK/t" reset -q
	rsync -a --exclude=/.git --exclude='build/*.iso' --exclude='build/*.BIN' \
		--exclude='build/.*' "$REPO/" "$WORK/t/"
	mkdir -p "$WORK/t/tmp"
	local w
	w=$(cd "$WORK/t" && TMPDIR="$WORK/t/tmp" KEEP=1 PROJECTS=/Kernel/KernelA64 GUEST_TIMEOUT=600 \
		utils/arm64host/survey.sh 2>&1 | tee "$WORK/install.log" | grep -aoE "work=\S+" | cut -d= -f2)
	[ -f "$w/ZealOS.raw" ] || { tail -5 "$WORK/install.log"; return 1; }
	cp --sparse=always "$w/ZealOS.raw" "$CACHE" && fingerprint >"$CACHE.fp"
}

guest() {	# NAME PROJECT OUT TARGET: Comp() in a guest, OUT.ZXE and OUT.MAP to $WORK
	local name=$1 disk="$WORK/$1.raw" t=$SECONDS pid i h
	cp --sparse=always "$CACHE" "$disk"
	i=$(img "$disk")
	mmd -i "$i" ::/Tmp/HH 2>/dev/null
	for h in $HEADERS; do put "$i" "$REPO/src/$h" ::/Tmp/HH/ || return 1; done
	put "$i" "$WORK/src/Kernel" "$WORK/src/Compiler" ::/ || return 1
	{
		echo '{'
		echo '	CDoc *_ed = DocNew("/Tmp/ERR.DD"), *_op = Fs->put_doc;'
		echo '	I64 _rc = -1;'
		echo '	U8 *_s;'
		for h in $HEADERS; do echo "	Copy(\"/Tmp/HH/${h#*/}\", \"/$h\");"; done
		echo '	Fs->put_doc = _ed;'
		echo '	try'
		echo "		_rc = Comp(\"$2\", \"/Tmp/$3\", \"/Tmp/$3.ZXE\", ':', $4);"
		echo '	catch'
		echo '		PutExcept(OFF);'
		echo '	Fs->put_doc = _op;'
		echo '	DocWrite(_ed);'
		echo '	_s = MStrPrint("errs=%d", _rc);'
		echo '	FileWrite("/Tmp/RC", _s, StrLen(_s));'
		echo '}'
		echo 'OutU8(0x501, 0x31);'
	} >"$WORK/$name.once"
	mcopy -Q -n -o -i "$i" "$WORK/$name.once" ::/Home/Once.ZC </dev/null || return 1
	qemu-system-x86_64 -machine q35 -accel kvm -accel tcg -m 1G -smp 4 -rtc base=localtime \
		-drive format=raw,file="$disk" -device isa-debug-exit -display none \
		-monitor "unix:$WORK/$name.mon,server,nowait" >"$WORK/$name.qemu" 2>&1 &
	pid=$!
	while kill -0 $pid 2>/dev/null; do
		if [ $((SECONDS - t)) -ge "$GUEST_TIMEOUT" ]; then
			# Errors past the compile land on the VGA console.
			echo "screendump $REPO/build/guest-$name.ppm" \
				| timeout 5 socat - "UNIX-CONNECT:$WORK/$name.mon" >/dev/null 2>&1
			kill $pid
			echo "$name: guest hung, console in build/guest-$name.ppm"
			return 1
		fi
		sleep .1
	done
	for h in RC ERR.DD "$3.ZXE" "$3.MAP"; do
		mcopy -n -i "$i" "::/Tmp/$h" "$WORK/$name.${h##*.}" 2>/dev/null
	done
	tr -d '\0' <"$WORK/$name.DD" 2>/dev/null | strings >"$REPO/build/guest-$name.log"
	grep -aE 'ERROR:|A64WIDE|^Errs:' "$REPO/build/guest-$name.log" | sed "s/^/$name: /" | head -20
	grep -qx "errs=0" "$WORK/$name.RC" 2>/dev/null && [ -s "$WORK/$name.ZXE" ] \
		|| { echo "$name: COMPILE FAILED"; return 1; }
	echo "$name: $((SECONDS - t))s, $(stat -c%s "$WORK/$name.ZXE") bytes"
}

kernel() {
	guest kernel /Kernel/KernelA64 KernelA64 TARGET_A64 || return 1
	cp "$WORK/kernel.ZXE" "$REPO/build/KernelA64.ZXE"
	cp "$WORK/kernel.MAP" "$REPO/build/KernelA64.MAP"
	python3 "$HERE/brkscan.py" "$REPO/build/KernelA64.ZXE" >"$HERE/missing.txt"
}

compiler() {
	guest compiler /Compiler/CompilerA64 CompilerA64 TARGET_A64 || return 1
	cp "$WORK/compiler.ZXE" "$REPO/build/CompilerA64.ZXE"
	cp "$WORK/compiler.MAP" "$REPO/build/CompilerA64.MAP"
}

python3 "$HERE/bracecheck.py" "$REPO"/src/Compiler/BackA64*.ZC || exit 1
"$HERE/regen.sh" | tail -1

if want kernel || want compiler; then
	# git ls-files leaves out ignored blobs, as build-iso.sh does.
	( cd "$REPO" && git ls-files -co --exclude-standard -z -- src/Kernel src/Compiler \
		| rsync -a --from0 --files-from=- --ignore-missing-args ./ "$WORK/" ) || exit 1
	for h in $HEADERS; do rm -f "$WORK/src/$h"; done
	if [ -n "${FRESH:-}" ] || [ ! -f "$CACHE" ]; then
		echo "installing guest"; install_guest || exit 1
	fi
	if [ "$(fingerprint)" != "$(cat "$CACHE.fp" 2>/dev/null)" ]; then
		guest hostcc /Compiler/Compiler Compiler TARGET_X64 || exit 1
		cp --sparse=always "$CACHE" "$WORK/new.raw"
		i=$(img "$WORK/new.raw")
		mcopy -Q -n -o -i "$i" "$WORK/hostcc.ZXE" ::/Compiler/Compiler.ZXE </dev/null &&
			put "$i" "$REPO"/src/Compiler/Compiler?.HH ::/Compiler/ || exit 1
		cp --sparse=always "$WORK/new.raw" "$CACHE" && fingerprint >"$CACHE.fp"
		rm -f "$WORK/new.raw" "$WORK/hostcc.raw"
	fi
fi

rc=0; pids=()
for w in kernel compiler; do want $w && { $w & pids+=($!); }; done
for p in ${pids[@]+"${pids[@]}"}; do wait "$p" || rc=1; done
[ $rc -eq 0 ] || exit 1
if want distro; then
	B="$REPO/build"
	python3 "$HERE/mkredsea.py" "$B/RAMDistro.BIN" /Compiler/Compiler.ZXE="$B/CompilerA64.ZXE" \
		/Compiler/Compiler.MAP="$B/CompilerA64.MAP" /Kernel/Kernel.MAP="$B/KernelA64.MAP" || exit 1
fi
if want iso; then
	( cd "$REPO/build" && ./build-iso-arm64.sh ) >"$WORK/iso.log" 2>&1 \
		|| { echo "ISO BUILD FAILED"; tail -5 "$WORK/iso.log"; exit 1; }
	ls -t "$REPO"/build/YDE-arm64-*.iso | sed -n 1p
fi
