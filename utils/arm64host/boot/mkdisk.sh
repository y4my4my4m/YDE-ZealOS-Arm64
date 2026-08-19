#!/bin/bash
# Build a bootable aarch64 UEFI disk image (a bare FAT ESP) and leave it ready
# for QEMU virt.
#
# Everything lives on one FAT volume: Limine's BOOTAA64.EFI, limine.conf and
# the payload ELF. A single volume matters -- booting Limine from an El Torito
# EFI image while the config sits on the ISO filesystem makes Limine fail to
# match the boot device to a volume and stop for a keypress.
#
# Usage: ./mkdisk.sh <payload.elf> [out.img]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
PAYLOAD="${1:?usage: mkdisk.sh <payload.elf> [out.img]}"
OUT="${2:-$HERE/yde-a64.img}"
NAME="$(basename "$PAYLOAD")"

# build/limine/ is a nested git clone fetched by build-iso.sh, so its contents
# cannot be tracked from this repo. A copy is vendored here to keep the AArch64
# boot tooling self-contained; the fetched clone wins if present.
LIMINE_EFI="$REPO/build/limine/BOOTAA64.EFI"
[ -f "$LIMINE_EFI" ] || LIMINE_EFI="$HERE/BOOTAA64.EFI"
[ -f "$LIMINE_EFI" ] || { echo "no BOOTAA64.EFI in build/limine/ or $HERE" >&2; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

cat > "$WORK/limine.conf" <<EOF
timeout: 0
serial: yes
verbose: yes

/YDE aarch64
    protocol: limine
    path: boot():/Boot/$NAME
EOF

rm -f "$OUT"
dd if=/dev/zero of="$OUT" bs=1M count=64 status=none
mkfs.fat -F 32 -n YDEBOOT "$OUT" >/dev/null

mmd -i "$OUT" ::/EFI ::/EFI/BOOT ::/Boot
mcopy -i "$OUT" "$LIMINE_EFI"      ::/EFI/BOOT/BOOTAA64.EFI
mcopy -i "$OUT" "$WORK/limine.conf" ::/limine.conf
mcopy -i "$OUT" "$WORK/limine.conf" ::/EFI/BOOT/limine.conf
mcopy -i "$OUT" "$PAYLOAD"          "::/Boot/$NAME"

echo "built $OUT (payload: $NAME)"
