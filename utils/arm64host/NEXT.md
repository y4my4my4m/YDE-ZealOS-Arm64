# Where the AArch64 boot stops

The kernel renders its own console and runs its whole init sequence: banner,
TimerInit through BlkDevsInitAll, the RAM distro mounting as drive B:, the
device probes reporting no AHCI/NVMe/xHCI, the drive table, Home Dir "B:/Home",
Core0StartMP, KbdMouseInit, MouseInit, KbdInit, MouseHardDriverInstall, and the
MouseRawWatcher and USB spawns. It loads the AArch64 compiler and stops in ExeCmdLine.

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

## The next defect: IC_SUB_CALL has no AArch64 lowering

    A64 FAULT ESR=0xF2000052  (BRK 0x52)
    bt: ExeCmdLine +0x4F4

The boot now loads the AArch64 compiler module, runs its init, and gets as far
as ExeCmdLine before hitting BRK 0x52, the unlowered IC_SUB_CALL. That opcode
calls a block inside the current function: a switch `start:` block
(ParseStatement.ZC:745,771,846) or a catch block (ParseStatement.ZC:1022).

### Why it is not a one-liner

x86 gets both a function return and a block return out of one instruction. Its
IC_LEAVE is frame teardown only -- pop the register variables, LEAVE or POP RBP
(OptPass789A.ZC:~700) -- and its IC_RET is a bare 0xC3. Either way the stack top
holds the address to go to, so IC_SUB_CALL is just CALL rel32.

AArch64 has no such instruction. A64's IC_LEAVE already emits the whole return
including `ret x30`, and IC_RET repeats the epilogue, so there is no form left
that means "return to my caller's block".

### What was tried and reverted

IC_SUB_CALL pushing a return address (A64EmitAbsAddr, STR pre-index, B) with
IC_RET as LDR post-index + BR, and _CALL pushing one too so a module's top-level
block matched. The emitted sequences are right -- each literal equals the
address 24 on from the start of the instruction, and the branches reach their
labels -- but the boot ran the stack down through 124MB and faulted with
FAR=0x3FFFFFF8, just under the base of RAM. Something reaches IC_RET with
nothing pushed, so the assumption that IC_LEAVE always precedes a live function
return is wrong somewhere.

The link register cannot carry it either: a switch block is ordinary code and
any call inside it overwrites x30.

### What to establish first

Which producers of IC_RET are live function returns and which are block returns.
ParseVar.ZC:85,253 and CMain.ZC:18 end a module's top-level block, ParseExp.ZC
:1293 ends a JIT'd expression, ParseStatement.ZC:743 ends a switch block and
:1022 a catch block. Every Call() in the tree passes COCCompile output, so
those all end in IC_RET rather than IC_LEAVE. Settle that list before choosing a
convention; the two attempts above both failed on a case that was assumed rather
than checked.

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
