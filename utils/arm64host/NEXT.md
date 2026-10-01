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

Kernel boot is clean. PCI enumerates over ECAM, the xHCI controller comes up
("XHCI #0 at 00:02:0: 8 ports, 64 slots"), the compiler loads, and StartOS
compiles /System on the target.

MakeSystem now gets through Math, Gr, Sound, Audio, Media, ZBlkDev, Menu, Win,
WinMgr, Debug, GodExterns and DolDoc. It stops in Ctrls reading a CDocEntry
through null, under Lex -> LexAttachDoc -> LexDocRead -> DocLoad -> DocRecalc.
FAR is 0x58, which is the first field of the derived CDocEntry (attr/left_cb/
left_exp); CDocEntryBase is exactly 0x58 bytes. Task #32 has the frame walk.

The faulting ELR moves between boots because the code heap shifts, so dump it
with faultdump.sh's @ELR substitution rather than a hardcoded address.

Progress is tracked with YDEBootMark calls after every include in
MakeSystem.ZC, Gr/MakeGr.ZC and DolDoc/MakeDoc.ZC. The last mark printed names
the stage; the next one is where it died. Remove them once this is over.

Parked to get this far, each behind #ifdef TARGET_HOST_A64 with a reason in
place:
- UsbBootInit (KUsbBoot.ZC) -- controller enumerates, device enumeration hangs
- MusicSettingsReset (Sound.ZC) -- Sound.ZC's only top-level statement, hung
- AudioDevInit (AudioDev.ZC) -- probes AC97/HDA, absent on virt; the throw that
  follows unwinds into an undefined instruction. Only the probe is parked, since
  Media needs the Ogg/Vorbis codecs MakeAudio compiles.
- the splash, via YDE_BOOT_VERBOSE, which only comes down on input

Fixed here rather than parked:
- IC_CALL_INDIRECT2 read arg1, which that opcode never sets. ic_data is the
  address of a function pointer; x86 is MOV RBX,<ic_data> then CALL U64 [RBX].
- _MHEAP_CTRL was a trapping stub; implemented against the bump allocator's
  header layout.
- The bump arena filled twice. It is 0x41000000-0xA0000000 now, with the code
  block pool and sys_code_bp moved to 0xA0000000 to stay above it.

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
