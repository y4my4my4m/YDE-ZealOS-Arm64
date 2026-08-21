#!/bin/bash
# Print registers each time a given address executes, using QEMU's gdbstub.
#
# Usage: probe.sh <address> [hits] [expr ...]
#   BRK=break   software breakpoint instead of the default hbreak
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
ISO=$(ls -t "$REPO"/build/YDE-arm64-*.iso | head -1)
VARS=$(mktemp); cp "$FWVARS" "$VARS"
ADDR=$1; HITS=${2:-6}; shift 2 || shift 1
CMDS=$(mktemp /tmp/probe-XXXX.gdb)
{
	echo "set architecture aarch64"
	echo "set confirm off"
	echo "set pagination off"
	echo "target remote :1234"
	# A software breakpoint is a write, and an address inside a module the loader
	# has not copied yet loses it. hbreak survives that.
	echo "${BRK:-hbreak} *$ADDR"
	echo "commands"
	echo "silent"
	echo "printf \"HIT x0=%llx x1=%llx x2=%llx lr=%llx\\n\", \$x0, \$x1, \$x2, \$x30"
	for e in "$@"; do echo "printf \"  $e = %llx\\n\", $e"; done
	echo "continue"
	echo "end"
	echo "continue"
} > "$CMDS"

(sleep 12; printf '\n'; sleep 600) | setsid timeout 180 \
	qemu-system-aarch64 -machine virt,gic-version=2 -cpu cortex-a72 -m 2G -smp 1 \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	-cdrom "$ISO" -device ramfb -display none -serial stdio \
	-S -s > /tmp/probe_ser.log 2>&1 &
QPID=$!
sleep 3
timeout 170 gdb -q -batch -x "$CMDS" 2>&1 > /tmp/probe_raw.txt 2>&1
grep -aE "HIT|= " /tmp/probe_raw.txt | head -$((HITS * 4))
kill -9 $QPID 2>/dev/null
pkill -9 -f "qemu-system-aarch64.*probe" 2>/dev/null
