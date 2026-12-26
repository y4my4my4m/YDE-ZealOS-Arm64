#!/bin/bash
# disks.sh [DIR]	boot a guest with a FAT32 drive on SATA, NVMe and USB and a CD on SATA, let
#					zc/DK.ZC read, write, create and delete there, and check the drives from here;
#					the guest keeps running
# disks.sh x86		the same on the x86 guest
# SMP (2), MEM (2G), ISO, LIFE (900) set the ARM guest.
. "$(dirname "$0")/env.sh"
T=$(cd "$(dirname "$0")" && pwd)
D=${1:-$W/disks}; [ "$D" = x86 ] && D=$W/disks_x86
mkdir -p "$D/cd/Dir"; cd "$D" || exit 1
[ -S qmp.sock ] && $DBG do "$D" quit >/dev/null 2>&1
rm -f desktop.ppm serial.log ram.bin qmp.sock out.txt
python3 - <<'P'
import random
r = random.Random(1)
open('big.bin', 'wb').write(r.randbytes(3000000))
open('cd/Dir/BIG.BIN', 'wb').write(r.randbytes(30000000))
open('lines.txt', 'w').write(''.join('line %d of the text file\n' % i for i in range(4000)))
P
cp lines.txt cd/Dir/LINES.TXT
xorriso -as mkisofs -quiet -J -o cd.iso cd 2>/dev/null
rm -f sata.img; truncate -s 300M sata.img
echo '2048,,c' | sfdisk -q sata.img
mkfs.vfat -F 32 --offset 2048 sata.img $((299 * 1024)) >/dev/null
mmd -i sata.img@@1M ::/Dir
mcopy -i sata.img@@1M big.bin ::/Dir/BIG.BIN
mcopy -i sata.img@@1M lines.txt ::/Dir/LINES.TXT
cp sata.img nvme.img; cp sata.img usb.img
Q=(-drive if=none,id=n0,format=raw,file=nvme.img -device nvme,serial=z0,drive=n0
	-drive if=none,id=u0,format=raw,file=usb.img -device usb-storage,drive=u0
	-drive if=none,id=h0,format=raw,file=sata.img
	-drive if=none,id=c0,format=raw,media=cdrom,readonly=on,file=cd.iso)
if [ "${1:-}" = x86 ]; then
	SECS=90 "$T/x86run.sh" "$T/zc/DK.ZC" -device qemu-xhci "${Q[@]}" \
		-device ide-hd,drive=h0,bus=ide.2 -device ide-cd,drive=c0,bus=ide.3 >out.txt
else
	iso=${ISO:-$(ls -t "$R"/build/YDE-arm64-*.iso | head -1)}; echo "$iso"
	A=(); for a in -device ich9-ahci,id=ahci "${Q[@]}" -device ide-hd,drive=h0,bus=ahci.0 \
		-device ide-cd,drive=c0,bus=ahci.1; do A+=("--qemu=$a"); done
	setsid timeout ${LIFE:-900} $DBG run "$D" --iso "$iso" --smp ${SMP:-2} --mem ${MEM:-2G} --nostop \
		--timeout $((${LIFE:-900} - 50)) "${A[@]}" >run.txt 2>&1 &
	python3 "$T/desktop.py" "$D" || { cat run.txt; exit 1; }
	$DBG do "$D" "exe $T/zc/DK.ZC"
	for ((i = 0; i < 60; i++)); do
		$DBG doc "$D" Terminal 2>/dev/null | tr -d '\r' >out.txt
		grep -aq '^DK done' out.txt && break; sleep 1
	done
fi
grep -a 'MB/s\|missing\|Except\|done$' out.txt
python3 - <<'P'
import re
import subprocess


def total(name):
    h = 0
    for b in open(name, 'rb').read():
        h = h * 31 + b & (1 << 64) - 1
    return '%X' % h


text = open('out.txt', encoding='latin1').read()
big, lines, cd = total('big.bin'), total('lines.txt'), total('cd/Dir/BIG.BIN')
print('SATA CD:', 'ok' if re.search(r'30000000 %s ' % cd, text) else 'wrong')
want = bytes(b ^ 0x5A for b in open('big.bin', 'rb').read())
for name in ('sata', 'nvme', 'usb'):
    def get(path):
        return subprocess.run(['mcopy', '-i', name + '.img@@1M', path, '-'], capture_output=True).stdout
    bad = []
    if get('::/Dir/XORED.BIN') != want:
        bad.append('XORED.BIN')
    if get('::/New/A long file name.TXT') != b'written by the guest\n':
        bad.append('A long file name.TXT')
    if get('::/Dir/LINES.TXT') or get('::/Dir/BIG.BIN') != open('big.bin', 'rb').read():
        bad.append('Dir')
    subprocess.run(['dd', 'if=' + name + '.img', 'of=part.img', 'bs=1M', 'skip=1', 'status=none', 'conv=sparse'])
    r = subprocess.run(['fsck.vfat', '-n', 'part.img'], capture_output=True)
    if r.returncode:
        bad.append(r.stdout.decode())
    print(name + ':', 'wrong ' + ' '.join(bad) if bad else 'ok')
print('sums read: BIG.BIN', text.count(' 3000000 ' + big + ' '), 'LINES.TXT', text.count(' %s ' % lines))
P
rm -f part.img
