#!/bin/bash
# Build a UEFI-bootable aarch64 ISO around Limine and run it under QEMU virt.
#
# aarch64 has no BIOS path, so this is UEFI-only: an El Torito EFI boot image
# holding EFI/BOOT/BOOTAA64.EFI, plus the payload ELF and limine.conf on the
# ISO filesystem. Limine's BOOTAA64.EFI comes from build/limine/, already
# vendored in the tree.
#
# Usage: ./mkiso.sh <payload.elf> [out.iso]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
PAYLOAD="${1:?usage: mkiso.sh <payload.elf> [out.iso]}"
OUT="${2:-$HERE/yde-a64.iso}"

LIMINE_EFI="$REPO/build/limine/BOOTAA64.EFI"
[ -f "$LIMINE_EFI" ] || { echo "missing $LIMINE_EFI"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
ISO="$WORK/iso"
mkdir -p "$ISO/EFI/BOOT" "$ISO/Boot" "$ISO/boot/limine"

cp "$LIMINE_EFI" "$ISO/EFI/BOOT/BOOTAA64.EFI"
cp "$PAYLOAD" "$ISO/Boot/$(basename "$PAYLOAD")"

cat > "$WORK/limine.conf" <<EOF
timeout: 0
serial: yes

/YDE aarch64
    protocol: limine
    path: boot():/Boot/$(basename "$PAYLOAD")
EOF
# Limine searches several locations; cover the common ones.
cp "$WORK/limine.conf" "$ISO/limine.conf"
cp "$WORK/limine.conf" "$ISO/boot/limine/limine.conf"
cp "$WORK/limine.conf" "$ISO/EFI/BOOT/limine.conf"

# El Torito EFI boot image: a FAT filesystem the firmware can read directly.
EFIIMG="$ISO/efi.img"
dd if=/dev/zero of="$EFIIMG" bs=1M count=32 status=none
mkfs.fat -F 16 -s 1 -n YDEEFI "$EFIIMG" >/dev/null
mmd -i "$EFIIMG" ::/EFI ::/EFI/BOOT
mcopy -i "$EFIIMG" "$LIMINE_EFI" ::/EFI/BOOT/BOOTAA64.EFI
mcopy -i "$EFIIMG" "$WORK/limine.conf" ::/EFI/BOOT/limine.conf

xorriso -as mkisofs -R -J -V YDEA64 \
    -e efi.img -no-emul-boot \
    -o "$OUT" "$ISO" 2>/dev/null

echo "built $OUT"
