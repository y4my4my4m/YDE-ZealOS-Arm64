# Where the AArch64 boot stops

The kernel renders its own console and runs its whole init sequence: banner,
TimerInit through BlkDevsInitAll, the RAM distro mounting as drive B:, the
device probes reporting no AHCI/NVMe/xHCI, the drive table, Home Dir "B:/Home",
Core0StartMP, KbdMouseInit, MouseInit, KbdInit, MouseHardDriverInstall, and the
MouseRawWatcher and USB spawns. It loads the AArch64 compiler, which parses and compiles ZealC natively and
executes the code it generates.

## Getting there

`_CALL` runs a loaded module's top-level code, and the stock distro's
`/Compiler/Compiler.ZXE` is x86 machine code, so that used to be a PC alignment
fault on an address that was not even 4-aligned.

`utils/arm64host/mkdistro.sh` builds an AArch64 one. It compiles
`src/Compiler/CompilerA64.PRJ` (Compiler.PRJ plus `#define TARGET_HOST_A64`, and
TemplatesA64/CMiscA64 in place of the two compiler sources carrying x86 assembly)
with TARGET_A64 inside the x86 guest, installs the result over
`/Compiler/Compiler.ZXE`, and snapshots the tree with DoDistroRAM.ZC. Everything
KMain reaches after `Load("Compiler")` -- StartOS and the whole desktop -- is
source compiled on the target, so this was the last binary blocker.

## Reproducing

    ./utils/arm64host/bootcycle.sh                  # regen, compile, ISO, boot
    SKIP_COMPILE=1 ./utils/arm64host/bootcycle.sh   # boot the existing image
    ./utils/arm64host/mkdistro.sh                   # rebuild build/RAMDistro.BIN

The boot screendumps to /tmp/bc_screen.ppm through the QEMU monitor. Trap
immediates resolve through stubmap.txt; whereis.py turns an ELR into
symbol+offset; dis.py disassembles a symbol out of the ZXE.

## Tools that name a cause rather than a symptom

Six wrong theories preceded each of the last few fixes, and in every case what
ended it was reading the machine rather than the source.

- `watch.sh <addr>` breaks on whoever writes an address, over QEMU's gdbstub.
  This is what found the narrow-store bug: three writes to a queue head showed
  QueueInit, the correct QueueInsert, then KbdMouseInit clobbering it.
- `probe.sh <addr> [hits]` prints registers each time an address executes. This
  is what proved SysTimerRead advanced while `tS` did not, which moved the search
  off the timer and onto the float conversions.
- `dis.py <symbol>` disassembles emitted code. Comparing `tS` against the same
  function in the x86 Kernel.ZXE showed `fildll` on one side and a bit-copying
  `fmov` on the other, which named the missing flags outright.

## Where it is now

The kernel boots clean: no fault, no traps. It reaches PCI, enumerates devices
over ECAM, brings up the xHCI controller ("XHCI #0 at 00:02:0: 8 ports, 64
slots"), loads the compiler and starts compiling /System on the target.

It stops there. Under `YDE_BOOT_VERBOSE 2` the last line is
`B:/System/Gr/GrFont.ZC,0171`, every run. A frame walk puts the spin in
target-compiled code running under ExeCmdLine, not in the compiler:

    CORE0_A64_INIT -> KStartA64 -> KMain+0xBC4 -> module -> ExeCmdLine+0x380
      -> arena 0x548c6e14 -> arena 0x548c51cc -> spin

The loop is an atomic bit-clear on sys_semas, re-entered from an outer loop.
See task #31 for what has been ruled out by measurement.

Two things are parked to get this far: UsbBootInit returns early on A64 (the
controller enumerates, device enumeration then never completes), and the splash
is off via YDE_BOOT_VERBOSE, since it only comes down on input this target
cannot deliver.

## Measuring this machine

Symbol lookup and file offsets use different bases and mixing them wastes hours.
whereis.py resolves a VA with `0x40000800 + export_offset`, because export-table
offsets are module relative and already past the 0x20 CZXE header. A raw file
offset into the ZXE is `VA - 0x400007E0`. Validate any base change against a
global whose value you control -- sys_pci_buses is 1.

The QEMU monitor reads guest memory with `xp` (physical; VA==PA here) and that
is the fastest way to check kernel state: counts.jiffies for the timer,
sys_semas for locks, 0x08000000/0x08010000 for the GIC. Read GICC_HPPIR rather
than GICC_IAR; IAR acknowledges.

## Known limits

- SysTimerRead reads CNTVCT_EL0 at an assumed 62.5MHz rather than reading
  CNTFRQ_EL0.
- No input. QEMU virt has no PS/2, so KbdInit and MouseInit have nothing to
  drive; USB HID is the only path and it is behind the unmapped PCI ECAM below.
- fastcomp.sh compiles with the *cache's* installed compiler, so an edit to
  src/Compiler changes the output's size but not the code it emits. A back-end
  fix only takes effect after bootcycle.sh or mkdistro.sh rebuilds the guest's
  own compiler. FORCE=1 skips the fingerprint guard that says so.
- Never save a vdisk from a distro run as fastcomp's cache: that run replaces
  the guest's own /Compiler/Compiler.ZXE with the AArch64 build, so the vdisk
  boots ARM64 code as x86 and spins in the debugger. Both scripts now mark such
  a vdisk and fastcomp refuses it.
- CExcept has eight callee-saved slots against AArch64's ten register variables,
  so x27 and x28 are not preserved across a throw.
- PCI is ECAM at 0x4010000000 and nothing maps it, so AHCI, NVMe and xHCI find
  no hardware.
