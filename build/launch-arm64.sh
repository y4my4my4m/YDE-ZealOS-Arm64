#!/bin/sh
# Launch the AArch64 build under QEMU. The counterpart to launchvm.sh.
#
# aarch64 has no BIOS path, so this is UEFI only: edk2 firmware in pflash,
# Limine's BOOTAA64.EFI on the boot medium. gic-version is pinned to 2 because
# 'max' selects GICv3 while the Pi is GIC-400, and the kernel targets v2.
#
# Boot medium, in order of preference:
#   1. an aarch64 distro ISO built by build-iso-arm64.sh
#   2. utils/arm64host/boot/yde-a64.img, the prototype UEFI disk
# The prototype path exists so the runtime substrate stays launchable while the
# compiler back end is still being written.
#
# Env:
#   ISO=path      boot this ISO instead of searching
#   IMG=path      boot this raw disk image instead of searching
#   MEM=2G        guest memory
#   SMP=n         cores (default 2, enough to exercise PSCI secondary bringup)
#   CPU=cortex-a72
#   SERIAL=stdio  or 'file:NAME' to capture
#   DISPLAY_=gtk  or 'none' for headless
#   KVM=1         use host virtualisation, only valid on an aarch64 host

cd "$(dirname "$0")" || exit 1

MEM=${MEM:-2G}
SMP=${SMP:-2}
CPU=${CPU:-cortex-a72}
SERIAL=${SERIAL:-stdio}
DISPLAY_=${DISPLAY_:-none}

FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
VARS=vars-arm64.fd

command -v qemu-system-aarch64 >/dev/null || {
	echo "ERROR: qemu-system-aarch64 not in PATH."
	exit 1
}
[ -f "$FW" ] || {
	echo "ERROR: no aarch64 UEFI firmware at $FW."
	echo "Install edk2-armvirt (Arch) or qemu-efi-aarch64 (Debian), or set FW=."
	exit 1
}

# Firmware needs a writable variable store; keep a private copy.
[ -f "$VARS" ] || cp "$FWVARS" "$VARS" 2>/dev/null || {
	echo "ERROR: could not create $VARS from $FWVARS."
	exit 1
}

# An aarch64 distro ISO wins; otherwise fall back to the prototype disk.
BOOT_ARGS=""
if [ -n "${ISO:-}" ]; then
	BOOT_ARGS="-cdrom $ISO"
elif [ -n "${IMG:-}" ]; then
	BOOT_ARGS="-drive format=raw,file=$IMG"
else
	FOUND_ISO=$(ls -1t YDE-arm64-*.iso 2>/dev/null | head -1)
	if [ -n "$FOUND_ISO" ]; then
		BOOT_ARGS="-cdrom $FOUND_ISO"
		echo "Booting $FOUND_ISO"
	elif [ -f ../utils/arm64host/boot/yde-a64.img ]; then
		BOOT_ARGS="-drive format=raw,file=../utils/arm64host/boot/yde-a64.img"
		echo "No aarch64 distro ISO yet; booting the prototype disk."
		echo "Build it with: make -C ../utils/arm64host/boot kstart && \\"
		echo "               ../utils/arm64host/boot/mkdisk.sh kstart.elf"
	else
		echo "Nothing to boot."
		echo "  prototype: make -C ../utils/arm64host/boot kstart"
		echo "             ../utils/arm64host/boot/mkdisk.sh kstart.elf"
		echo "  or set ISO= / IMG= explicitly."
		exit 1
	fi
fi

# NET=0 drops the NIC. Nothing maps PCI ECAM at 0x4010000000 yet, so the guest
# finds no hardware either way.
# QEMU virt has no PS/2, so USB HID is the only input path. USB=0 drops it.
USB_ARGS=""
if [ "${USB:-1}" = "1" ]; then
	USB_ARGS="-device qemu-xhci -device usb-kbd -device usb-tablet"
fi

NET_ARGS=""
if [ "${NET:-1}" = "1" ]; then
	NET_ARGS="-device virtio-net-pci,netdev=n0 -netdev user,id=n0"
fi

ACCEL=""
if [ "${KVM:-0}" = "1" ]; then
	# Only meaningful when the host is itself aarch64; on x86 this is TCG.
	ACCEL=",accel=kvm"
fi

# ramfb gives a plain linear framebuffer, which is exactly the surface the DE
# expects (CKernel sys_framebuffer_*), so no graphics driver is needed here.
exec qemu-system-aarch64 \
	-machine virt,gic-version=2$ACCEL \
	-cpu "$CPU" \
	-m "$MEM" -smp "$SMP" \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	$BOOT_ARGS \
	-device ramfb \
	$NET_ARGS \
	$USB_ARGS \
	-display "$DISPLAY_" \
	-serial "$SERIAL"
