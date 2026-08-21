# Where the AArch64 boot stops

The kernel renders its own console and runs its whole init sequence: banner,
TimerInit through BlkDevsInitAll, the RAM distro mounting as drive B:, the
device probes reporting no AHCI/NVMe/xHCI, the drive table, Home Dir "B:/Home",
Core0StartMP, KbdMouseInit, MouseInit, KbdInit, MouseHardDriverInstall, and the
MouseRawWatcher and USB spawns. It stops in `Load("Compiler")`.

## The stop

    A64 FAULT ESR=0x8A000000 ELR=0x4152917F  (PC alignment fault)
    bt: LoadPass2 +0xC0   Load +0x434   KMain +0xAC8

`_CALL` runs the loaded module's top-level code. The module is the stock
distro's `/Compiler/Compiler.ZXE`, which is x86 machine code, so the address is
not even 4-aligned. This is the last binary blocker: everything KMain reaches
after `Load("Compiler")` -- StartOS and the whole desktop -- is source, compiled
on the target.

`utils/arm64host/mkdistro.sh` addresses it. It compiles
`src/Compiler/CompilerA64.PRJ` (Compiler.PRJ plus `#define TARGET_HOST_A64`, and
TemplatesA64/CMiscA64 in place of the two compiler sources carrying x86 assembly)
with TARGET_A64 inside the x86 guest, installs the result over
`/Compiler/Compiler.ZXE`, and snapshots the tree with DoDistroRAM.ZC. That
project compiles with Errs:0.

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

## The next defect: branches into inline literals

`litcheck.py` reports 11 in CompilerA64.ZXE and 8 in KernelA64.ZXE. A64EmitLit64
emits `LDR <lit>,#8 / B #12 / 8 bytes`; those 8 bytes are data, and a branch that
lands on them faults with EC 0. This is what stops the boot now: LexCharGet's
`goto lgc_here` is `b #60` at module +0x8484 and reaches +0x84C0, the second word
of a jump table's base literal.

Four of the eleven branches share one target, so the label is wrong rather than
the branches. The targets split evenly between the first and second word of a
literal, so there is no single off-by-N.

Ruled out: pass-to-pass layout drift. COCCompileA64's fixed point stops when the
total size stops changing, and equal size does not mean equal layout, so
iterating until a position-weighted sum of every label address also stops
changing looked like the cause. It is not: with that loop the count went from 11
to 11 (the two additions were large backward "branches" in data, which litcheck
cannot tell from code). The change was reverted.

Also ruled out: the missing CMT_ASM_LABEL rebase. A64's IC_LABEL records
`lb->addr = rip` and, unlike OptPass789A.ZC:318-328, never adds `lb->rip` for an
assembly label. Adding it took the kernel from 8 sites to 12, so it is wrong
here: IC_ASM copies bytes ParseA64Blk already assembled, and those labels are
already placed. Reverted.

Naming the label is the next step, and that needs the compiler's own view rather
than the emitted bytes: ICF_PASS_TRACE and ICPut dump the IC stream with its
labels, and PassTrace selects which passes report. Run it in the guest over
Lex.ZC alone and compare the label address the trace gives for lgc_here against
the branch litcheck reports.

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
