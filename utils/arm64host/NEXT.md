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

The AArch64 compiler loads, parses, runs passes 0-9, emits AArch64 code into the
code heap and jumps into it. It stops inside that generated code.

    A64 FAULT ESR=0x02000000 (undefined instruction) ELR=0x4204b1b4
    bt: ... ExeCmdLine ... ParseFun ... COCCompile

The block's own code ends at 0x4204b198 with `mov sp,x29 / ldp x29,x30 / ret`,
and 0x4204b19c onward is its string pool -- the bytes at the fault read
"::/Home/Config/YDE.CFG". A `b` at 0x4204b030 targets 0x4204b1b4, which is 36
bytes past that epilogue, inside the strings. It is the block's return.

So either the label is stale by 36 bytes, or pass 10 emitted 36 bytes less than
the sizing pass that fixed it and the pool then started 36 bytes early. The
emitted prologue shows string constants reached through relocated 8-byte
literals (`ldr x10,#8 / b #12 / <addr>`), which is the fixed-size form, so the
usual size-instability suspects are not obviously it.

This is JIT-only. The same compiler cross-compiled by the x86 host is clean: a
scan for branches whose target lands in printable ASCII reports 0 in
CompilerA64.ZXE, and the kernel's 7 are all inside data blobs (SysDefinesLoad,
the KStartA64 blob). litcheck.py likewise reports only false positives now.

What differs under JIT is that CCF_AOT_COMPILE is clear, so rip2 is rip+buf
rather than rip+aotc->rip and A64EmitAbsAddr registers no relocation. Both are
value differences, not size differences, which is why the obvious explanation
does not hold up yet. Instrumenting this needs the compiler to report from
inside the guest, since the failing emitter is the AArch64 one running on the
target rather than the cross-compiler on the host.

## Known limits

- Interrupts are armed but never unmasked. LapicTimerInit programs GICv2 and
  CNTV_TVAL_EL0, and a vector entry acks through GICC_IAR and writes GICC_EOIR,
  but RFlagsSet lowers to MSR NZCV rather than DAIF, so KMain's
  RFlagsSet(RFLAGG_NORMAL) -- the only global enable on the boot path -- does
  not unmask anything and the timer cannot fire. SysTimerRead reads CNTVCT_EL0
  at an assumed 62.5MHz rather than reading CNTFRQ_EL0.
- SP_EL1 is never initialised, and an exception entry to EL1 always selects it.
  The IRQ body pushes 256 bytes onto it. Dormant only while IRQs stay masked;
  fix it before unmasking them. Setting it needs an MSR SPSel,#imm form the
  assembler does not have.
- Never save a vdisk from a distro run as fastcomp's cache: that run replaces
  the guest's own /Compiler/Compiler.ZXE with the AArch64 build, so the vdisk
  boots ARM64 code as x86 and spins in the debugger. Both scripts now mark such
  a vdisk and fastcomp refuses it.
- CExcept has eight callee-saved slots against AArch64's ten register variables,
  so x27 and x28 are not preserved across a throw.
- PCI is ECAM at 0x4010000000 and nothing maps it, so AHCI, NVMe and xHCI find
  no hardware.
