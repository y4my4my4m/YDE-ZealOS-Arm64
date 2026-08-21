#!/bin/bash
# Break on whoever writes a given address, using QEMU's gdbstub.
#
# The boot loop can say what a value is, but not who put it there. gdb can:
# -S -s stops the guest at reset with a stub on :1234, and a watchpoint reports
# the PC of the store. Addresses are runtime ones -- take them from a bootcycle
# dump, not from the ZXE.
#
# Usage: watch.sh <address> [more addresses]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
ISO=$(ls -t "$REPO"/build/YDE-arm64-*.iso | head -1)
VARS=$(mktemp)
cp "$FWVARS" "$VARS"

CMDS=$(mktemp /tmp/watch-XXXX.gdb)
{
	echo "set architecture aarch64"
	echo "set confirm off"
	echo "set pagination off"
	echo "target remote :1234"
	for a in "$@"; do
		echo "watch *(unsigned long long *)$a"
		echo "commands"
		echo "silent"
		echo "printf \"WROTE %p <- 0x%llx\\n\", \$pc, *(unsigned long long *)$a"
		echo "continue"
		echo "end"
	done
	echo "continue"
} > "$CMDS"

(sleep 12; printf '\n'; sleep 600) | setsid timeout 300 \
	qemu-system-aarch64 -machine virt,gic-version=2 -cpu cortex-a72 -m 2G -smp 1 \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	-cdrom "$ISO" -device ramfb -display none -serial stdio \
	-S -s >/tmp/watch_ser.log 2>&1 &
QPID=$!
sleep 3
timeout 280 gdb -batch -x "$CMDS" 2>&1 | tail -40
kill $QPID 2>/dev/null
rm -f "$VARS" "$CMDS"
