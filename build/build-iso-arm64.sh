#!/bin/sh
# Assemble a bootable AArch64 YDE ISO. The counterpart to build-iso.sh.
#
# Chain: UEFI firmware -> Limine BOOTAA64.EFI -> zealbooter (aarch64) ->
# Kernel.ZXE (aarch64). aarch64 has no BIOS path, so the ISO is UEFI only.
#
# The kernel and the RAM disk come from utils/arm64host/build-all.sh, which runs
# this script as its last step.
#
# Env:
#   KERNEL=path   aarch64 Kernel.ZXE (default ./KernelA64.ZXE)
#   RAMIMG=path   RedSea image of drive B: (default ./RAMDistro.BIN)
#   RES=WxH       framebuffer size (default: the firmware's, 800x600 on QEMU)
#   OUT=path      output ISO
set -e

cd "$(dirname "$0")" || exit 1

KERNEL=${KERNEL:-KernelA64.ZXE}
RAMIMG=${RAMIMG:-RAMDistro.BIN}
STAMP=$(date +%Y-%m-%d-%H_%M_%S)
OUT=${OUT:-YDE-arm64-$STAMP.iso}

for tool in xorriso mformat mcopy mmd flock; do
	command -v "$tool" >/dev/null || { echo "ERROR: $tool not in PATH."; exit 1; }
done

LIMINE_EFI=limine/BOOTAA64.EFI
[ -f "$LIMINE_EFI" ] || LIMINE_EFI=../utils/arm64host/boot/BOOTAA64.EFI
[ -f "$LIMINE_EFI" ] || { echo "ERROR: no BOOTAA64.EFI in build/limine/ or utils/arm64host/boot/."; exit 1; }

for f in "$KERNEL" "$RAMIMG"; do
	[ -f "$f" ] || { echo "ERROR: no $f. Run ../utils/arm64host/build-all.sh."; exit 1; }
done

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
ISO="$TMP/iso"
mkdir -p "$ISO/EFI/BOOT" "$ISO/Boot"

echo "Building aarch64 zealbooter ..."
# obj/ does not carry the arch: make takes objects of an x86-64 build as current.
# The lock is for ISOs built at once.
(
	flock 9
	cd ../zealbooter
	make clean >/dev/null 2>&1 || true
	make ARCH=aarch64 CC=clang LD=ld.lld CFLAGS="-O2 -pipe" >/dev/null	# -g stores the build path
	cp bin/kernel "$ISO/Boot/ZealBooter.ELF"
) 9<../zealbooter

cp "$LIMINE_EFI" "$ISO/EFI/BOOT/BOOTAA64.EFI"
cp "$KERNEL"     "$ISO/Boot/Kernel.ZXE"
cp "$RAMIMG"     "$ISO/Boot/RAMDistro.BIN"

cat > "$ISO/limine.conf" <<EOF
timeout: 2
serial: yes

/YDE aarch64
    protocol: limine
    path: boot():/Boot/ZealBooter.ELF
    module_path: boot():/Boot/Kernel.ZXE
    module_path: boot():/Boot/RAMDistro.BIN
EOF
[ -z "${RES:-}" ] || echo "    resolution: $RES" >> "$ISO/limine.conf"

# The El Torito volume holds the loader alone: boot() is the first volume with a
# limine.conf, and the RAM disk is on the ISO.
EFIIMG="$ISO/Boot/EFI.IMG"
mformat -C -f 1440 -v YDEEFI -i "$EFIIMG" ::
mmd -i "$EFIIMG" ::/EFI ::/EFI/BOOT
mcopy -i "$EFIIMG" "$LIMINE_EFI" ::/EFI/BOOT/BOOTAA64.EFI

# Limine matches the volume it was loaded from through its GPT entry. Without
# one it warns and waits for a key.
xorriso -as mkisofs -R -J -V YDEA64 \
	--efi-boot Boot/EFI.IMG -efi-boot-part --efi-boot-image --protective-msdos-label \
	-o "$OUT" "$ISO" 2>/dev/null

echo "Built $OUT"
echo "Run it with: ./launch-arm64.sh"
