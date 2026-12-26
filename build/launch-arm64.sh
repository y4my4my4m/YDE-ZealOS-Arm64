#!/bin/sh
# Launch the AArch64 build under QEMU. The counterpart to launchvm.sh.
#
# aarch64 has no BIOS path, so this is UEFI only: edk2 firmware in pflash and
# Limine's BOOTAA64.EFI on the ISO. gic-version is 2, as in the Pi 4's GIC-400;
# 'max' selects GICv3.
#
# Env:
#   ISO=path        ISO to boot (default: newest YDE-arm64-*.iso here)
#   IMG=path        raw disk image to boot instead of an ISO
#   DISK=path       raw image attached as NVMe drive K:, made (4G, sparse) if missing.
#                   DiskPart('K',1.0); partitions and formats it, once
#   MEM=2G          guest memory
#   SMP=2           cores
#   CPU=cortex-a72
#   DISPLAY_=gtk    QEMU display, 'none' for headless
#   SERIAL=stdio    or 'file:NAME' to capture
#   AUDIO=pipewire  QEMU audio backend, 'none' for no sound card
#   USB=0           no USB keyboard and tablet; virt has no other input
#   NET=0           no network card
#   KVM=1           host virtualisation, on an aarch64 host

abs() { case "$1" in '' | /*) echo "$1" ;; *) echo "$PWD/$1" ;; esac; }
ISO=$(abs "${ISO:-}")
IMG=$(abs "${IMG:-}")
DISK=$(abs "${DISK:-}")
cd "$(dirname "$0")" || exit 1

QEMU=qemu-system-aarch64
MEM=${MEM:-2G}
SMP=${SMP:-2}
CPU=${CPU:-cortex-a72}
SERIAL=${SERIAL:-stdio}

FW=${FW:-/usr/share/edk2/aarch64/QEMU_EFI.fd}
FWVARS=${FWVARS:-/usr/share/edk2/aarch64/QEMU_VARS.fd}
VARS=vars-arm64.fd

command -v $QEMU >/dev/null || {
	echo "ERROR: $QEMU not in PATH."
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

if [ -n "${IMG:-}" ]; then
	BOOT_ARGS="-drive format=raw,file=$IMG"
else
	ISO=${ISO:-$(ls -1t YDE-arm64-*.iso 2>/dev/null | head -1)}
	[ -n "$ISO" ] || {
		echo "No YDE-arm64-*.iso here. Run ../utils/arm64host/build-all.sh first."
		exit 1
	}
	echo "Booting $ISO"
	BOOT_ARGS="-cdrom $ISO"
fi

DISK_ARGS=""
if [ -n "${DISK:-}" ]; then
	[ -e "$DISK" ] || truncate -s 4G "$DISK" || exit 1
	DISK_ARGS="-drive if=none,id=disk0,format=raw,file=$DISK -device nvme,serial=yde0,drive=disk0"
fi

if [ -z "${DISPLAY_:-}" ]; then
	DISPLAY_=none
	if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
		for d in sdl gtk; do
			$QEMU -display help | grep -qx $d && DISPLAY_=$d
		done
	fi
fi

if [ -z "${AUDIO:-}" ]; then
	AUDIO=none
	for a in sdl pa pipewire; do
		$QEMU -audiodev help | grep -qx $a && AUDIO=$a
	done
fi
# The mixer runs at 48kHz stereo s16. The same format on the host side keeps
# QEMU's resampler out of the path.
AUDIO_ARGS=""
if [ "$AUDIO" != "none" ]; then
	AUDIO_ARGS="-audiodev $AUDIO,id=snd0,out.frequency=48000,out.channels=2,out.format=s16 -device AC97,audiodev=snd0"
fi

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
	ACCEL=",accel=kvm"
fi

# ramfb is the linear framebuffer the desktop draws to.
exec $QEMU \
	-machine virt,gic-version=2$ACCEL \
	-cpu "$CPU" \
	-m "$MEM" -smp "$SMP" -rtc base=localtime \
	-drive if=pflash,format=raw,unit=0,file="$FW",readonly=on \
	-drive if=pflash,format=raw,unit=1,file="$VARS" \
	$BOOT_ARGS \
	$DISK_ARGS \
	-device ramfb \
	$AUDIO_ARGS \
	$NET_ARGS \
	$USB_ARGS \
	-display "$DISPLAY_" \
	-serial "$SERIAL"
