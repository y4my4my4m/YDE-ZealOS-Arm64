# Where the AArch64 boot stops

The kernel renders its own console and runs its whole init sequence: banner,
TimerInit through BlkDevsInitAll, the RAM distro mounting as drive B:, the
device probes reporting no AHCI/NVMe/xHCI, the drive table, Home Dir "B:/Home",
Core0StartMP, KbdMouseInit, MouseInit, KbdInit, MouseHardDriverInstall, and the
MouseRawWatcher and USB spawns. It loads the AArch64 compiler, runs its init, and gets through ExeCmdLine into
Lex before the stack runs away.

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

## The next defect: the stack runs away inside Lex

    data abort, ESR=0x96000050 (write, external abort)
    ELR = Lex +0x1B44   on `str x20, [sp, #-8]!`
    FAR = 0x3FFFFFF8

SP walks from the task stack down to 0x40000000 and faults on the first push
past the base of RAM. The faulting instruction is one of A64PushRegs' spills, so
it is only where SP finally ran out, not where it went wrong.

Not a sub-call leak. IC_SUB_CALL pushes a tagged return address and IC_RET
checks the tag, and the trap never fires: the module's 29 call sites reach its 8
blocks' returns and the pops match the pushes. IC_CALL_START/IC_CALL_END spill
and restore the same mask, as x86 does.

That leaves runaway recursion, or a loop in the lexer that never advances its
input -- the same family as the narrow-load bug already fixed in LexCharGet,
where an eight-byte read of a U8 field made a loop bound enormous.

Worth doing first: make the vector table report. Entry +0x000 is
`mov x0,#0; b <handler>` and the handler never reaches serial for this fault, so
the guest just sits at +0x200 with PSTATE already bad and the run looks like a
hang rather than a fault. Every failure in this area would name itself if the
handler printed ESR/ELR/FAR before halting.

Both facts above came from breaking on the vector entry under gdb and reading
ELR_EL1/ESR_EL1/FAR_EL1; probe.sh's gdbstub setup does the same for a module
address once the loader has copied it.

## Known limits

- Nothing dispatches interrupts. IntInit1 allocates dev.idt and IntEntrySet
  fills it, but the AArch64 vector table reports to serial and halts,
  LapicTimerInit is a no-op and there is no GIC. counts.jiffies never advances,
  so the scheduler does not preempt and Yield returns at once. SysTimerRead
  reads CNTVCT_EL0 instead, at an assumed 62.5MHz rather than a CNTFRQ_EL0 read.
- CExcept has eight callee-saved slots against AArch64's ten register variables,
  so x27 and x28 are not preserved across a throw.
- PCI is ECAM at 0x4010000000 and nothing maps it, so AHCI, NVMe and xHCI find
  no hardware.
