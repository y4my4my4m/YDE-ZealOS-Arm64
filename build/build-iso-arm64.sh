#!/bin/sh
# Assemble a bootable AArch64 YDE ISO. The counterpart to build-iso.sh.
#
# Chain: UEFI firmware -> Limine BOOTAA64.EFI -> zealbooter (aarch64) ->
# Kernel.ZXE (aarch64). aarch64 has no BIOS path, so the ISO is UEFI only.
#
# Unlike build-iso.sh this does NOT compile the OS. The kernel is produced by
# cross-compiling from an x86 YDE guest, because ZealC only runs inside the OS:
#
#     Comp("/Kernel/Kernel", "Kernel", "B:/KernelA64.ZXE", ':', TARGET_A64);
#
# Copy the result here as KernelA64.ZXE and run this. Until the AArch64 back end
# emits code that ZXE is not producible, so this script stops with a clear
# message rather than building something that cannot boot.
#
# Env:
#   KERNEL=path   aarch64 Kernel.ZXE (default ./KernelA64.ZXE)
#   OUT=path      output ISO
set -e

cd "$(dirname "$0")" || exit 1

KERNEL=${KERNEL:-KernelA64.ZXE}
STAMP=$(date +%Y-%m-%d-%H_%M_%S)
OUT=${OUT:-YDE-arm64-$STAMP.iso}

for tool in xorriso mcopy mmd; do
	command -v "$tool" >/dev/null || { echo "ERROR: $tool not in PATH."; exit 1; }
done

LIMINE_EFI=limine/BOOTAA64.EFI
[ -f "$LIMINE_EFI" ] || LIMINE_EFI=../utils/arm64host/boot/BOOTAA64.EFI
[ -f "$LIMINE_EFI" ] || { echo "ERROR: no BOOTAA64.EFI in build/limine/ or utils/arm64host/boot/."; exit 1; }

if [ ! -f "$KERNEL" ]; then
	echo "ERROR: no $KERNEL."
	echo
	echo "It is cross-compiled from an x86 YDE guest, since ZealC only runs"
	echo "inside the OS. Boot x86 YDE and run:"
	echo
	echo "    Comp(\"/Kernel/Kernel\", \"Kernel\", \"B:/KernelA64.ZXE\", ':', TARGET_A64);"
	echo
	echo "then copy the result to build/$KERNEL."
	echo "This needs the AArch64 back end to emit code; see docs/ARM64_PORT.md."
	exit 1
fi

echo "Building aarch64 zealbooter ..."
# obj/ paths do not carry the arch, so a previous x86_64 build leaves objects
# make considers current and the link silently produces an x86 binary. Limine
# then panics with "Not an aarch64 ELF file".
( cd ../zealbooter && make clean >/dev/null 2>&1; make ARCH=aarch64 CC=clang LD=ld.lld >/dev/null )
BOOTER=../zealbooter/bin/kernel
[ -f "$BOOTER" ] || { echo "ERROR: zealbooter did not build."; exit 1; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
ISO="$TMP/iso"
mkdir -p "$ISO/EFI/BOOT" "$ISO/Boot"

cp "$LIMINE_EFI" "$ISO/EFI/BOOT/BOOTAA64.EFI"
cp "$BOOTER"     "$ISO/Boot/ZealBooter.ELF"
cp "$KERNEL"     "$ISO/Boot/Kernel.ZXE"
# Second module: the self-contained RedSea image ZealBooter passes as
# sys_ram_distro_base, which BlkDevsInitAll mounts as drive B:. Without it the
# kernel finds no boot device -- there is no PCI here -- and reboots.
#
# It lives on the ISO filesystem only. Putting it on the El Torito FAT volume
# grows that past what the firmware will boot from, and boot() resolves to the
# ISO for the module either way.
RAMIMG="${RAMIMG:-$(dirname "$0")/RAMDistro.BIN}"
[ -f "$RAMIMG" ] && cp "$RAMIMG" "$ISO/Boot/RAMDistro.BIN"

cat > "$ISO/limine.conf" <<EOF
timeout: 2
serial: yes

/YDE aarch64
    protocol: limine
    path: boot():/Boot/ZealBooter.ELF
    module_path: boot():/Boot/Kernel.ZXE
$([ -f "$ISO/Boot/RAMDistro.BIN" ] && echo "    module_path: boot():/Boot/RAMDistro.BIN")
EOF
cp "$ISO/limine.conf" "$ISO/EFI/BOOT/limine.conf"

# El Torito EFI boot image. Everything the firmware needs lives on this FAT
# volume; Limine fails to match its boot device if the config is only on the
# ISO filesystem.
EFIIMG="$ISO/efi.img"
dd if=/dev/zero of="$EFIIMG" bs=1M count=32 status=none
mkfs.fat -F 16 -s 1 -n YDEEFI "$EFIIMG" >/dev/null
mmd -i "$EFIIMG" ::/EFI ::/EFI/BOOT ::/Boot
mcopy -i "$EFIIMG" "$LIMINE_EFI"        ::/EFI/BOOT/BOOTAA64.EFI
mcopy -i "$EFIIMG" "$ISO/limine.conf"   ::/EFI/BOOT/limine.conf
mcopy -i "$EFIIMG" "$ISO/limine.conf"   ::/limine.conf
mcopy -i "$EFIIMG" "$BOOTER"            ::/Boot/ZealBooter.ELF
mcopy -i "$EFIIMG" "$KERNEL"            ::/Boot/Kernel.ZXE

xorriso -as mkisofs -R -J -V YDEA64 \
	-e efi.img -no-emul-boot \
	-o "$OUT" "$ISO" 2>/dev/null

echo "Built $OUT"
echo "Run it with: ./launch-arm64.sh"
