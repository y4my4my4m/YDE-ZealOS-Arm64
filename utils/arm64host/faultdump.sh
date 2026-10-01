#!/bin/bash
# Boot the current ISO, let it fault, then dump memory through the QEMU monitor.
#
# The fault reporter halts the guest, so the monitor still answers afterwards and
# `info registers` plus `x/` read the machine as it stopped. That is steadier
# than the gdbstub for this: breakpoints inside a loaded module need the base,
# which moves, and gdb segfaults on detach here.
#
# Usage: faultdump.sh 'x/4gx 0x40044848' 'x/8gx 0x41685000' ...
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
RUNSECS=${RUNSECS:-100}
ISO=$(ls -t "$REPO"/build/YDE-arm64-*.iso | head -1)
VARS=$(mktemp); cp "$FWVARS" "$VARS"
MON=$(mktemp -u /tmp/fd_mon.XXXX)

(sleep 12; printf '\n'; sleep "$RUNSECS") | setsid timeout $((RUNSECS + 40)) \
	qemu-system-aarch64 -machine virt,gic-version=2 -cpu cortex-a72 -m 2G -smp 1 \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	-cdrom "$ISO" -device ramfb -display none -serial stdio \
	-monitor "unix:$MON,server,nowait" >/tmp/fd_ser.log 2>&1 &
QPID=$!

for _ in $(seq 1 60); do [ -S "$MON" ] && break; sleep 1; done
sleep $((RUNSECS - 15))
# The code heap moves between boots, so a hardcoded ELR from an earlier run
# reads zeros. @ELR in a command is replaced with the ELR this run reported.
ELR=$(sed 's/\x1b\[[0-9;]*[A-Za-z]//g' /tmp/fd_ser.log | tr '\r' '\n' \
	| grep -ao 'ELR=[0-9a-f]*' | tail -1 | cut -d= -f2)
[ -n "$ELR" ] && echo "fault ELR 0x$ELR"
{
	printf 'info registers\n'; sleep 2
	for c in "$@"; do
		printf '%s\n' "${c//@ELR/0x$ELR}"; sleep 1
	done
} | timeout 40 socat - "UNIX-CONNECT:$MON" > /tmp/fd_regs.txt 2>&1

sed 's/\x1b\[[0-9;]*[A-Za-z]//g' /tmp/fd_ser.log | tr '\r' '\n' | grep -a "FAULT" | tail -1
sed 's/\x1b\[[0-9;]*[A-Za-z]//g' /tmp/fd_regs.txt | tr '\r' '\n' | grep -avE "^\(qemu\)|^$" | tail -400
kill -9 $QPID 2>/dev/null; rm -f "$VARS" "$MON"
