# AArch64 boot probes for QEMU virt.
#
#   make probe   - Limine-booted handoff probe (reports EL, SCTLR, TTBRs, FB)
#   make smoke   - linker-free raw -kernel probe (reports EL, MMU, SP align)
#   make kstart  - KStartA64 prototype: MMU takeover, vectors, GIC, timer
#   make run     - build probe.elf, wrap it in a UEFI disk, boot it
#   make runkstart - same for the KStartA64 prototype
#   make runsmoke- boot the raw stub via -kernel
#
# limine.h is taken from the zealbooter tree rather than duplicated.

TRIPLE  := aarch64-unknown-none-elf
CC      := clang
LD      := ld.lld
FW      := /usr/share/edk2/aarch64/QEMU_EFI.fd
FWVARS  := /usr/share/edk2/aarch64/QEMU_VARS.fd

CFLAGS  := -target $(TRIPLE) -ffreestanding -fno-stack-protector \
           -fno-stack-check -fno-PIC -mgeneral-regs-only -std=gnu11 \
           -Wall -Wextra -O2 -I../../../zealbooter/src
LDFLAGS := -m aarch64elf -nostdlib -static -z max-page-size=0x1000 --gc-sections

QEMU    := qemu-system-aarch64
QFLAGS  := -M virt,gic-version=2 -cpu cortex-a72 -m 2G

.PHONY: all probe smoke kstart run runkstart runsmoke clean
all: probe smoke kstart

probe: probe.elf
probe.elf: limine_probe.c probe.ld
	$(CC) $(CFLAGS) -c limine_probe.c -o limine_probe.o
	$(LD) $(LDFLAGS) -T probe.ld limine_probe.o -o $@

smoke: smoke.bin
smoke.bin: smoke.S
	$(CC) -target $(TRIPLE) -c smoke.S -o smoke.o
	llvm-objcopy -O binary --only-section=.text smoke.o $@

kstart: kstart.elf
kstart.elf: kstart_a64.c vectors.S probe.ld
	$(CC) $(CFLAGS) -c kstart_a64.c -o kstart_a64.o
	$(CC) -target $(TRIPLE) -c vectors.S -o vectors.o
	$(LD) $(LDFLAGS) -T probe.ld kstart_a64.o vectors.o -o $@

vars.fd:
	cp $(FWVARS) $@

run: probe.elf vars.fd
	./mkdisk.sh probe.elf
	$(QEMU) $(QFLAGS) \
	  -drive if=pflash,format=raw,unit=0,file=$(FW),readonly=on \
	  -drive if=pflash,format=raw,unit=1,file=vars.fd \
	  -drive format=raw,file=yde-a64.img \
	  -device ramfb -display none -serial stdio

runkstart: kstart.elf vars.fd
	./mkdisk.sh kstart.elf
	$(QEMU) $(QFLAGS) \
	  -drive if=pflash,format=raw,unit=0,file=$(FW),readonly=on \
	  -drive if=pflash,format=raw,unit=1,file=vars.fd \
	  -drive format=raw,file=yde-a64.img \
	  -device ramfb -display none -serial stdio

runsmoke: smoke.bin
	$(QEMU) $(QFLAGS) -display none -serial stdio -kernel smoke.bin

# Boot headless and screendump the framebuffer over the monitor socket.
shot: kstart.elf vars.fd
	./mkdisk.sh kstart.elf
	./screenshot.sh

clean:
	rm -f *.o *.elf *.bin *.img *.iso vars.fd probe_out.txt out.txt limine.h
