#!/bin/bash
# One iteration of the AArch64 boot loop: compile, build, run, report.
#
# Compiles KernelA64.PRJ inside x86 YDE, extracts the ZXE, builds the UEFI ISO,
# boots it on QEMU virt, and decodes where it stopped. Trap immediates are
# resolved through stubmap.txt, so the report names the routine rather than an
# address.
#
#   BRK 0xA000-0xAFFF   a stubbed kernel routine    (mkstubs.py)
#   BRK 0xB000-0xB0FF   a float template            (TemplatesA64.ZC)
#   BRK 0xE100-0xE10F   an exception vector entry   (KStartA64.ZC)
#   BRK 0xE200/0xE201   an x86 mode-switch entry
#   BRK < 0x100         an unlowered IC opcode
set -uo pipefail

# Concurrent runs regenerate src/Kernel/*A64.ZC underneath each other.
# fd 9 is closed for children: survey.sh and its screendump watcher would
# otherwise inherit it and hold the lock after this script exits.
exec 9>/tmp/bc.lock
flock -n 9 || { echo "another bootcycle is running"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
RUNSECS=${RUNSECS:-45}

if [ -z "${SKIP_COMPILE:-}" ]; then
	# The A64 kernel sources are generated, so regenerate before compiling or an
	# edit to mkkstart.py / mkstubs.py / impl/ silently does not reach the build.
	echo "== regenerating =="
	"$HERE/regen.sh" | tail -2
	python3 "$HERE/bracecheck.py" "$REPO"/src/Compiler/BackA64*.ZC \
		|| { echo "BRACE CHECK FAILED"; exit 1; }
	echo "== compiling KernelA64 =="
	# Inner guest gets GUEST_TIMEOUT (default 7200; the measured full
	# auto-install plus KernelA64 compile overran 4200 under pure TCG). The
	# outer wrapper must exceed it or the compile leg is killed after the
	# guest already finished.
	W=$(KEEP=1 PROJECTS=${PROJECTS:-/Kernel/KernelA64} \
		GUEST_TIMEOUT=${GUEST_TIMEOUT:-7200} \
		timeout $(( ${GUEST_TIMEOUT:-7200} + 400 )) "$HERE/survey.sh" 9<&- 2>&1 \
		| tee /tmp/bc_compile.log | grep -aoE "work=\S+" | cut -d= -f2)
	grep -aE "Errs:|^modules" /tmp/bc_compile.log
	if ! grep -qa "Errs:0" /tmp/bc_compile.log; then
		echo "COMPILE FAILED"; grep -a "ERROR:" /tmp/bc_compile.log | tail -3; exit 1
	fi
	cp "$W"/zxe/*.ZXE "$REPO/build/KernelA64.ZXE" && rm -rf "$W"
fi
[ -f "$REPO/build/KernelA64.ZXE" ] || { echo "no KernelA64.ZXE"; exit 1; }

echo "== building ISO =="
( cd "$REPO/build" && ./build-iso-arm64.sh ) >/tmp/bc_iso.log 2>&1 \
	|| { echo "ISO BUILD FAILED"; tail -5 /tmp/bc_iso.log; exit 1; }
ISO=$(ls -t "$REPO"/build/YDE-arm64-*.iso | head -1)

echo "== booting ($(basename "$ISO")) =="
VARS=$(mktemp)
cp "$FWVARS" "$VARS"
# The firmware stops on a Limine volume-matching warning until a key arrives;
# the console is serial, so the key goes there after the prompt appears.
(sleep 12; printf '\n'; sleep "$RUNSECS") | setsid timeout $((RUNSECS + 25)) \
	qemu-system-aarch64 -machine virt,gic-version=2 -cpu cortex-a72 -m 2G -smp 1 \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	-cdrom "$ISO" -device ramfb -display none -serial stdio \
	-device qemu-xhci -device usb-kbd -device usb-tablet \
	-monitor unix:/tmp/bc_mon,server,nowait \
	-d int -D /tmp/bc_int.log >/tmp/bc_ser.log 2>&1 &
QPID=$!
# A hang produces no serial output at all, so ask the monitor where the PC is
# before the timeout kills the guest.
(
	for _ in $(seq 1 60); do [ -S /tmp/bc_mon ] && break; sleep 1; done
	sleep $((RUNSECS - 5))
	# One connection: reconnecting races with the guest being torn down.
	# Several samples: one PC cannot tell a tight loop from slow progress.
	[ -S /tmp/bc_mon ] && { printf 'info registers\n'; sleep 2
		printf 'x/4gx 0x4000B2A8\n'; sleep 2
		printf 'x/10gx 0x41042B00\n'; sleep 2
		printf 'screendump /tmp/bc_screen.ppm\n'; sleep 3; } \
		| timeout 30 socat - UNIX-CONNECT:/tmp/bc_mon > /tmp/bc_regs.txt 2>&1
) >/dev/null 2>&1 &
RPID=$!
wait $QPID
kill $RPID 2>/dev/null
rm -f "$VARS"

echo
echo "== serial =="
sed 's/\x1b\[[0-9;]*[A-Za-z]//g' /tmp/bc_ser.log | tr -s ' \n' ' \n' \
	| grep -aE "ZealBooter|final_address|entering kernel|ERROR|PANIC" | tail -6

echo
echo "== where it stopped =="
python3 - <<'PY'
import re, os
smap = {}
p = os.path.join(os.path.dirname(os.path.abspath('.')), '')
try:
    for line in open('/mnt/Hermes/YDE-ZealOS-arm64/utils/arm64host/stubmap.txt'):
        f = line.split(None, 2)
        if len(f) >= 3:
            smap[int(f[0], 16)] = f[1] + ' ' + f[2].strip()
except OSError:
    pass

def name(imm):
    if imm in smap:
        return 'stub ' + smap[imm]
    if 0xE100 <= imm <= 0xE10F:
        kind = ['sync', 'irq', 'fiq', 'serror'][(imm - 0xE100) % 4]
        src = ['EL1t', 'EL1h', 'EL0-64', 'EL0-32'][(imm - 0xE100) // 4]
        return f'vector entry {imm - 0xE100} ({src} {kind})'
    if imm in (0xE200, 0xE201):
        return 'x86 mode-switch entry (should be unreachable)'
    if imm < 0x100:
        return f'unlowered IC opcode {imm}'
    if 0xB000 <= imm <= 0xB0FF:
        return 'float template (F64 not lowered)'
    if imm == 0xA202:
        return 'MAlloc: bring-up arena exhausted'
    if imm == 0xA202:
        return 'MAlloc: MemPagTaskAlloc failed (big allocation)'
    if imm == 0xA203:
        return 'MAlloc: MemPagTaskAlloc failed (heap growth)'
    return 'unknown'

txt = open('/tmp/bc_int.log', errors='ignore').read().split('\n')
# first exception once the kernel is running: ELR or target inside 0x4000xxxx
first, brks = None, []
for i, l in enumerate(txt):
    if 'Taking exception' in l:
        blk = '\n'.join(txt[i:i + 6])
        if '0x400' not in blk:
            continue
        esr = re.search(r'ESR 0x[0-9a-f]+/0x([0-9a-f]+)', blk)
        elr = re.search(r'ELR (0x[0-9a-f]+)', blk)
        far = re.search(r'FAR (0x[0-9a-f]+)', blk)
        e = int(esr.group(1), 16) if esr else 0
        ec = e >> 26
        if ec == 0x3c:                      # BRK
            imm = e & 0xFFFF
            brks.append(imm)
            if first is None:
                first = f'BRK #0x{imm:04X} -> {name(imm)}   at ELR {elr.group(1) if elr else "?"}'
        elif first is None:
            kinds = {0x25: 'data abort', 0x21: 'instruction abort', 0x16: 'HVC'}
            first = (f'{kinds.get(ec, "EC 0x%02X" % ec)}  ESR 0x{e:08X}'
                     f'  ELR {elr.group(1) if elr else "?"}'
                     f'  FAR {far.group(1) if far else "-"}')
print('  first: ' + (first or 'no kernel-range exception seen'))
if brks:
    seen, order = set(), []
    for b in brks:
        if b not in seen:
            seen.add(b); order.append(b)
    print('  traps hit, in order:')
    for b in order[:8]:
        print(f'    BRK #0x{b:04X}  {name(b)}')
PY
