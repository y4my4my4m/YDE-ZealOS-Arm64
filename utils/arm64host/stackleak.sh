#!/bin/bash
# Name the instruction that walks SP off the bottom of the task stack.
#
# The Lex defect shows up as a data abort on a push at 0x3FFFFFF8, one word
# below the base of RAM. That address is only where SP ran out, so the faulting
# instruction says nothing about which push never had a matching pop.
#
# A watchpoint just above the base of RAM catches the same runaway a few hundred
# pushes earlier and prints the PC of each store. A PC that repeats is the leak.
# Feed it to whereis.py for symbol+offset.
#
# Usage: stackleak.sh [address] [hits]
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
ISO=$(ls -t "$REPO"/build/YDE-arm64-*.iso | head -1)
ADDR=${1:-0x40000800}
HITS=${2:-24}
RUNSECS=${RUNSECS:-240}
VARS=$(mktemp); cp "$FWVARS" "$VARS"

CMDS=$(mktemp /tmp/stackleak-XXXX.gdb)
{
	echo "set architecture aarch64"
	echo "set confirm off"
	echo "set pagination off"
	echo "target remote :1234"
	echo "watch *(unsigned long long *)$ADDR"
	echo "commands"
	echo "silent"
	echo "printf \"PUSH pc=%llx lr=%llx sp=%llx x29=%llx val=%llx\\n\", \$pc, \$x30, \$sp, \$x29, *(unsigned long long *)$ADDR"
	echo "continue"
	echo "end"
	echo "continue"
} > "$CMDS"

(sleep 12; printf '\n'; sleep "$RUNSECS") | setsid timeout $((RUNSECS + 30)) \
	qemu-system-aarch64 -machine virt,gic-version=2 -cpu cortex-a72 -m 2G -smp 1 \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	-cdrom "$ISO" -device ramfb -display none -serial stdio \
	-S -s >/tmp/stackleak_ser.log 2>&1 &
QPID=$!
sleep 3
timeout $((RUNSECS + 10)) gdb -q -batch -x "$CMDS" >/tmp/stackleak_raw.txt 2>&1
kill -9 $QPID 2>/dev/null
rm -f "$VARS" "$CMDS"

grep -a "^PUSH" /tmp/stackleak_raw.txt | head -"$HITS"
echo "== distinct PCs =="
grep -ao "pc=[0-9a-f]*" /tmp/stackleak_raw.txt | sort | uniq -c | sort -rn | head -10
