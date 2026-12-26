# YDE on AArch64

The full desktop runs on QEMU `virt`: compositor, applications, USB keyboard and
pointer, sound, network, up to four cores. Raspberry Pi 4 and 5 are the next
targets.

YDE compiles itself, so the port is a compiler back end plus an AArch64 kernel.
An x86 guest cross-compiles two modules, `KernelA64.ZXE` and `CompilerA64.ZXE`.
Everything else (`/System`, `/DE`, `/Home`, `/Apps`) is ZealC source that the
target compiles at boot, as on x86.

`utils/arm64host/NEXT.md` covers building, testing, debugging and what is open.

## Files

| Path | Content |
| --- | --- |
| `src/Compiler/BackA64.ZC` | intermediate code to machine code: `OptPass789A64` |
| `src/Compiler/BackA64Lib.ZC` | instruction encoders, checked against `llvm-mc` |
| `src/Compiler/CompilerA64.HH` | register model |
| `src/Compiler/A64Asm.ZC`, `A64Tables.ZC` | inline assembler |
| `src/Compiler/UAsmA64.ZC` | unassembler |
| `src/Compiler/CInitA64.ZC` | register names and pins, `TARGET_HOST_A64` |
| `utils/arm64host/mkkstart.py` | boot entry, exception vectors |
| `utils/arm64host/impl/LABEL.asm` | replaces the x86 routine of that label |
| `utils/arm64host/impl/zcfun/FILE.FUN.ZC` | replaces one ZealC function of the kernel |
| `utils/arm64host/impl/zealc/*.ZC` | larger parts in ZealC: scheduler, heap, faults, math, hashes |
| `zealbooter/` | Limine to kernel hand-over, shared with x86 |

`src/Kernel/**/*A64.ZC` and `KernelA64.PRJ` are generated from the x86 kernel by
`utils/arm64host/regen.sh`. A kernel routine without an AArch64 version traps
with `BRK 0xA000 + n`; `utils/arm64host/stubmap.txt` lists the numbers. What is
left there is x86 only: paging and mode switches, BIOS32, `FarCall32` and the
register-argument entries of the hash routines.

Shared sources select AArch64 parts with `#ifdef TARGET_HOST_A64`. A define does
not survive into a ZXE, so `CInitA64.ZC` defines it again on the target.

## Boot

UEFI, Limine `BOOTAA64.EFI`, ZealBooter, kernel. ZealBooter

- copies the kernel to the base of RAM, its 32-byte header off alignment, so
  that the vector table is 2048-aligned;
- maps ECAM and moves the PCI BARs from UEFI's 64-bit window at `0x8000000000`,
  which Limine does not map, to the 32-bit one;
- passes framebuffer, memory map, RAM disk and wall clock;
- reports Limine's reclaimable memory as reserved. The kernel keeps running on
  Limine's page tables.

Limine enters at EL1 with MMU and caches on and `SPSel` 0. The kernel sets
`SPSel` to 1, clears `SCTLR_EL1.SA`, enables FP and installs `VBAR_EL1`.

Limine uses the first volume with a `limine.conf`, beginning with the one the
loader came from. The ISO therefore holds one inside the EFI image as well.

## Memory map, QEMU `virt`

| Address | Content |
| --- | --- |
| `0x00000000` | one page of zeros. ZealC sources read through NULL |
| `0x08000000`, `0x08010000` | GICv2 distributor, CPU interface |
| `0x09000000` | PL011 |
| `0x10000000`–`0x3EFEFFFF` | PCI memory |
| `0x3EFF0000` | PCI I/O, 64 KiB. Ports below `0x1000` read 0 |
| `0x40000000` | RAM. An export of the kernel is at `0x40000800` plus its offset |
| `0x407FE000` | the page behind address 0 |
| `0x407FF000` | `LAPIC_BASE`: takes the EOI store of x86 handlers |
| `0x40800000` | `SYS_FIXED_AREA`, then the heap |
| `0x4010000000` | ECAM |

`BlkPoolsInit` builds a code pool and a data pool. Data written into a page that
also holds translated code costs QEMU about 70 times a plain store.

## Calls

ZealC's convention is unchanged: arguments on the stack, 8 bytes apart, the
callee pops them; the caller pops variadic ones. The frame record at `[X29]` has
the shape of `SF_RBP`, `SF_RIP`, `SF_ARG1`.

- SP moves in 8-byte steps, which is why stack alignment checking is off.
- An `extern` prototype with another argument count than the definition moves SP
  by 8 on every call. The compiler does not report it, `a64check.py` does.
- Results return in X0, F64 as bits.

## Registers

| AArch64 | Role |
| --- | --- |
| X0, X1, X2, X3 | RAX, RCX, RDX, RBX |
| X6, X7 | RSI, RDI |
| X8 | R8 |
| X9 | R9, temporary of the stack machine |
| X10–X14, X16, X17 | emitter scratch |
| X19–X26 | register variables, saved by the callee |
| X18, X27, X28 | unused. `CExcept` has eight slots for saved registers |
| X29, X30 | RBP, return address |
| V0–V7, V16 | operands of one F64 operation |
| `TPIDR_EL1`, `TPIDR_EL0` | Fs, Gs |
| `SP_EL0` | the core's fault area |

Passes 3 to 6 allocate from the masks in `CompilerA64.HH`. The shared code's
numbers 4 and 5, `REG_RSP` and `REG_RBP`, become SP and X29 in `A64Reg`. On a
variable, `reg RAX` to `reg R9` leave the choice to the allocator, `reg RSI`,
`RDI` and `R10` to `R15` are X19 to X26, and `reg X19` names a register directly.

## Code generation

- Passes 0 to 6 are shared. `COCTarget(cc)` gives the unit's target: `#exe`
  blocks run on the compiling machine.
- Constants use `MOVZ` and `MOVK`. An address in AOT code is `ADR`, or beyond
  1 MiB a 64-bit literal in the code, since the loader patches whole bytes.
- Branches have a short and a long form. A form once shortened stays short, so
  the size converges. The last pass repeats until the label addresses settle.
- Memory operands load and store at their own width. The value of an assignment
  is the stored one, extended as a load does.
- `if` compares and tests bits at the width x86 has for the operand, including
  the wrap of a constant to it.
- F64 to I64 gives `I64_MIN` for NaN and overflow, as `FISTTP` does.
- `lock` is an `LDXR`/`STXR` loop. Both fault on an unaligned address.
- `Carry` after an integer operation is computed from its operands.
- Opcodes and operands without a lowering trap: `BRK 0xC000 | ic_code`,
  `0xD000 | ic_code`, `0xE000 | type`.
- F64 functions without an instruction are ZealC, `A64Math.ZC`.

Code written to memory needs `CodeSync(addr, size)` before it runs. The compiler
and the loader call it.

## Inline assembly

`asm` blocks take AArch64 syntax with immediates without `#` and memory operands
as `[X1, 8]`, `[X1, 8]!`, `[X1], 8`, `[X1, X2, LSL 3]`, `[X1, W2, UXTW 3]`.
`MOV Xn, constant` and `MOV Xn, &symbol` take any value. In JIT code `B` and `BL`
to a symbol outside the block go through X16. System registers have their
architectural names. `MSR SPSel, 1` is the one form without a mnemonic:
`DU32 0xD50041BF`.

Data is packed as on x86. An instruction is aligned to 4 bytes and the labels in
front of it move along.

Local variables are reached as `[X29, &name]` and have to be `noreg`. A routine
for `Call()` ends in `RET`. The `PUT_*` helpers take their argument in X0 and
keep X0–X17, X29 and X30.

## Exceptions and interrupts

The kernel runs at EL1 on `SP_EL1`.

- Synchronous exceptions store all registers in the core's fault area, print one
  `A64 FAULT` line with a call chain on the serial port and enter ZealOS's
  debugger. The report touches no other stack.
- `INT n` is `BRK 0xF000 + n`. From 0x20 on, 0x32 excepted, it calls the handler
  `IntEntrySet` installed; the rest go to the debugger.
- Hardware breakpoints, watchpoints and software step serve the debugger.
- The virtual timer, INTID 27, drives 1000 jiffies a second.
- `MPInt` and `MPIntAll` raise software interrupt 0 with a bit for the vector in
  the target core's mask.
- PCI INTA to INTD are INTID 35 to 38; `PCIIntRoute` binds a pin to a vector.

Handlers installed with `IntEntrySet` are called as functions with interrupts
off. The interrupt is acknowledged and retired around them.

## Tasks and cores

Switching is cooperative, as on x86: `Yield` saves X19 to X30, SP and the
interrupt mask, and `A64SchedFrom` picks the next task. When all runnable tasks
have interrupts masked it opens a window for them.

The timer interrupt handles the Ctrl-Alt keys for a task that has not yielded for
a quarter second, USB polling included.

Other cores start through PSCI `CPU_ON` over HVC, take core 0's translation
registers and enter their executive task.

## Devices

- USB: xHCI with keyboard and tablet. `virt` has no PS/2.
- Sound: HDA, AC97, USB audio.
- Network: virtio-net and E1000.
- Disks: the system runs from the RAM disk `B:`. NVMe namespaces are mounted at
  boot from `K:` on, USB sticks from `V:`. `MountAHCIAuto;` mounts SATA disks from
  `C:` and CDs from `T:`.
- UEFI leaves a PCI function it has no use for without bus mastering, and SATA
  ports without the receive area that reports the disk. The drivers set both.
- Port I/O is memory access in the PCI I/O window.
- The clock is Limine's time plus `CNTVCT_EL0`. `TimeSet` lasts until reboot.
- Reboot is PSCI `SYSTEM_RESET`.

## Results that differ from x86

| Case | x86 | AArch64 |
| --- | --- | --- |
| integer division by zero | trap | 0 |
| F64 expressions | 64-bit mantissas in between | 53-bit throughout |
| decimal literals | last bits off | nearest value |
| `Exp`, `Pow` overflow | garbage | infinity |
| `ATan(NaN)` | never returns | NaN |
| `Tan` from 2^63 up | never returns | the tangent |
| `Carry` after subtracting a constant | carry of the addition it becomes | borrow |
| `(x + 0)(I16)` with `x` in memory | loads the narrow part | casts nothing |
| <code>\|= &= ^=</code> with one bit outside a narrow type | writes past the variable | cut to the type |

## Real hardware

QEMU orders memory accesses more strictly and keeps DMA coherent. A Raspberry Pi
needs in addition:

- `DMB` before the xHCI cycle bit, the virtio and NVMe queue entries and ring
  index updates, `DSB` before doorbells;
- cache maintenance around DMA buffers of non-coherent devices, disks and sound
  included;
- barriers in the TCP receive ring;
- addresses of GIC, UART and PCI from the device tree;
- a framebuffer from the VideoCore mailbox if the firmware offers no UEFI GOP.

Cortex-A72 has no LSE atomics; the port uses none.
