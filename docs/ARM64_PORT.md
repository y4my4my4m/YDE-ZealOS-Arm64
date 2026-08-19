# YDE on AArch64

Port of YDE (ZealOS/TempleOS lineage) to AArch64. First target QEMU `virt`,
then Raspberry Pi 4/5. Goal is the full desktop, not a headless kernel.

## Why this is a compiler port

YDE has no external toolchain. The OS contains its own compiler and compiles
itself: `build/Kernel.ZXE` is a precompiled seed, and that seed compiles
System, DE and Apps on every boot. ZealC emits x86-64 machine bytes directly.

So the code generator is the port. Paging, interrupts, task switch and drivers
are all downstream of ZealC emitting valid A64.

## The target seam

`Lex -> ParseExp/ParseStatement -> IC -> OptPass* -> bytes`. The IC layer is a
target-independent stack machine of ~186 opcodes.

| Point | Location |
| --- | --- |
| IC opcode set | `src/Compiler/CompilerA.HH:20-238` |
| IC metadata table | `src/Compiler/CInit.ZC:26` |
| Last target-independent pass | `src/Compiler/OptPass012.ZC:23` |
| x86 dependence begins | `src/Compiler/OptPass3.ZC:1-55` (regalloc over `REG_RAX..R15`) |
| x86 byte emitter | `src/Compiler/OptPass789A.ZC:103-130` |
| Pass-order driver, the fork point | `src/Compiler/ParseLib.ZC:289-353` |

Front end, IC and passes 0-2 are reusable. Passes 3 onward, all `Back*.ZC`, and
the inline assembler are x86-specific.

A bounded set of IC opcodes name x86 instructions (`CompilerA.HH:139-176`):
`IC_IN/OUT_U*`, `IC_RDTSC`, `IC_RFLAGS_GET/SET`, `IC_CARRY`, `IC_CLFLUSH`,
`IC_INVLPG`, `IC_BT/BTS/BTR/BTC/BSF/BSR`, `IC_FS/GS`, `IC_ASM`. Each needs a
lowering, not a redesign.

## Measured entry state

Limine `BOOTAA64.EFI` (v10.8.5, vendored at `build/limine/`) on QEMU `virt`,
read by `utils/arm64host/boot/limine_probe.c`:

| Register | Value | Consequence |
| --- | --- | --- |
| `CurrentEL` | 1 | Entry is at EL1. No EL2->EL1 drop on this path. |
| `SCTLR_EL1` | `0x30d0199d` | M=1, C=1, I=1. MMU and both caches already on. |
| `SCTLR_EL1.SA/.SA0` | 1/1 | SP alignment checking enabled. |
| `TTBR0_EL1`/`TTBR1_EL1` | both live | Identity map low, HHDM high. |
| `MAIR_EL1` | `0xff` | |
| `CTR_EL0` | `0x8444c004` | IminLine and DminLine 64 bytes here. Read, never assume. |
| `SPSel` | **0** | Entry runs on SP_EL0, so exceptions deliver to vector entries 0-3, not 4-7. |
| HHDM offset | `0xffff000000000000` | |
| Framebuffer | 800x600, pitch 3200, 32bpp | Linear. Matches `KernelA.HH:568-572`. |

`SPSel = 0` is the trap here. A single-EL ring-0 design invites the assumption
that only the Current-EL-SP_ELx vector group can fire, but with `SPSel` left at
0 the CPU dispatches to the Current-EL-SP_EL0 group instead. Verified by taking
a `BRK`: it arrived at vector index 0. Either set `SPSel = 1` explicitly during
bring-up or populate both groups; implementing only the SP_ELx half produces
faults into unwritten vectors.

## Validated runtime substrate

`utils/arm64host/boot/kstart_a64.c` + `vectors.S` is a working C/asm reference
for everything `KStartA64` must do, run under QEMU virt (`make runkstart`).
Measured, not assumed:

| Step | Result |
| --- | --- |
| MMU takeover | `TTBR0_EL1` swapped from Limine's tables to a self-built 1GB-block identity map. `TCR_EL1` left alone -- Limine already sets T0SZ=16, 4KB granule. UART and a fresh identity RW both survive the switch. |
| Memory attributes | MAIR slot 0 Normal WB, slot 1 Device-nGnRnE. Below 1GB is Device (all QEMU virt MMIO), above is Normal inner-shareable. |
| Vectors | `VBAR_EL1` installed; `BRK` trapped with `EC = 0x3C`, `ELR` advanced by 4, `ERET` resumed. |
| Interrupts | GICv2 distributor + CPU interface, `CNTV` virtual timer on PPI 11 (INTID 27), `MSR DAIFClr, #2` to unmask. 100Hz ticks counted exactly through the IAR/EOIR cycle. |
| Task switch | Preemptive round-robin between two tasks, driven by the timer IRQ. The switch is a frame swap plus an `SP_EL0` swap; the vector epilogue `ERET`s into the new context. No IRET frame to rebuild. |
| Per-CPU pointer | `TPIDR_EL1` holds it, replacing the x86 GS-base MSR (`SET_GS_BASE`). `TPIDR_EL0` is the FS-base/CTask equivalent. |
| Atomics | `LDAXR`/`STLXR` spinlock, replacing `LOCK`-prefixed ops and `XCHG`. Acquire/release semantics make a separate `DMB` unnecessary. |
| SMP | PSCI `CPU_ON` starts core 1, which runs a position-independent stub with the MMU off and signals back. |
| PSCI conduit | **HVC**, not SMC. Version `0x10001` (PSCI 1.1). |

The task-switch shape matters for `CTask`: the saved context is x0-x30 plus
`ELR` (resumed PC) and `SPSR` (resumed PSTATE), with `SP_EL0` held separately
because exception entry switches to `SP_EL1`. That replaces the x86
RIP/RFLAGS/RSP/GPR set and its FXSAVE area. Since `SPSel = 0`, task PSTATE is
EL1t (`M = 0b0100`).

The conduit is worth calling out: it cannot be assumed. The prototype probes by
issuing `SMC` and then `HVC`, recovering from the Unknown-reason exception
(`EC = 0`) that an absent conduit raises. On this firmware only `HVC` answers.

Secondary cores start with the MMU **off**, so the `CPU_ON` entry point must be
a physical address holding position-independent code -- no literal pool, no
absolute references. That code is written as data and then executed, so it also
needs `DC CVAU`/`IC IVAU` maintenance first.

The x86 path re-derives all of this from real mode, so none of it carries over.
`KStartA64` inherits a running MMU rather than a bare machine.

QEMU `virt` MMIO: PL011 `0x09000000`, GICv2 dist `0x08000000`, GICv2 CPU
interface `0x08010000`, PCIe ECAM `0x40100000`, RAM base `0x40000000`. Pin
`-M virt,gic-version=2`; `gic-version=max` selects GICv3, and the Pi is GIC-400
(v2). Read these from DTB/UEFI past bring-up; the Pi map differs.

## Calling convention

Keep ZealC's stack-argument ABI. It maps over exactly:
`STP x29,x30,[sp,#-16]!` / `MOV x29,sp` stores the old frame pointer at +0x00
and the link register at +0x08, reproducing `SF_RBP`/`SF_RIP`/`SF_ARG1`
(`KernelA.HH:729-738`) verbatim. All 353 `SF_ARGn` references keep their
offsets with x29 as RBP. Return value stays in the x0 slot; ZealC already
returns F64 as a bit pattern in the integer return register.

`RET1` has no A64 analogue. x86 emits `0xC2 imm16` (`OptPass789A.ZC:466-471`);
`RET` cannot pop. The epilogue becomes `LDP x29,x30,[sp],#16` +
`ADD sp,sp,#n` + `RET`. Note the range change: x86 takes imm16, `ADD` takes
imm12, so argument areas over 4095 bytes need a scratch register.
`KHashA.ZC:144-254` exercises `RET1 32`/`RET1 24`.

SP must be 16-byte aligned while `SCTLR.SA` is set, but ZealC pushes 8-byte
argument slots, so an odd argument count misaligns it. Round the pushed
argument area up to 16 in the caller and match the callee's pop.

Register pinning is 14 sites in 6 files: `Kernel/PCI.ZC:130-152`,
`System/Math/{Vec3,Vec4,Mat4}.ZC`, `Home/SSE.ZC:36,294,345`,
`Demo/Asm/AsmAndC2.ZC:59`.

## Addresses and relocations

Materialise 64-bit addresses through a **PC-relative literal pool**
(`LDR x0, lit` plus an 8-byte pool word), not `MOVZ`+3x`MOVK`. Route
cross-module calls as `LDR x16, lit; BLR x16`.

This is the difference between a small change and a large one. Every existing
relocation kind (`IET_*`, `KernelA.HH:472-495`, applied by `LoadPass1()`
`KLoad.ZC:75-173`) patches whole bytes. A pooled 64-bit word is a whole-byte
patch, so `IET_ABS_ADDR`, `IET_DATA_HEAP` and `IET_IMM_I64` keep working
unchanged. Splitting an address across `MOVK` fields would instead require
bitfield-inserting relocation kinds taught to four separate fixup engines:
`CompFixUpJITAsm` (`CMain.ZC:205-352`), `CompFixUpAOTAsm` (`CMain.ZC:354+`),
`LoadPass1`, and `AsmResolve.ZC:37-45,194`.

Pool machinery already exists: `CMT_FLOAT_CONSTS`, `CMT_STR_CONST` and
`CMT_JMP_TABLE` are emitted after the function body at
`OptPass789A.ZC:1280-1330`. Add `CMT_ADDR_CONSTS` alongside them. `LDR`
literal reach is +/-1MB, which bounds pool placement.

### Constraints the x86 path does not have

- **Instruction cache is not coherent.** Every JIT write must be followed by
  `DC CVAU` / `DSB ISH` / `IC IVAU` / `DSB ISH` / `ISB` over the written range.
  This applies to `CompFixUpJITAsm`, to `LoadPass1` after relocation, and to
  the boot-time patch walk. Line sizes come from `CTR_EL0`. Omitting this
  yields sporadic, load-dependent failures.
- **Pass 9 is a shrink-only fixed point.** `ParseLib.ZC:334-348` raises
  `"Pass:9 Code Size"` if code grows between passes. A64 branch relaxation
  grows code: `B.cond` reaches +/-1MB, `CBZ`/`TBZ` only +/-32KB. Emit the
  pessimistic long form first and only ever shrink.
- **4-byte alignment is mandatory.** `ParseStatement.ZC:192` sets
  `exe_addr = aotc->rip` with no rounding; AOT globals interleave into the code
  stream at 1/2/8-byte alignment (`ParseStatement.ZC:408-416`); `CMT_STR_CONST`
  advances `rip` by `st_len` unpadded (`OptPass789A.ZC:1284-1287`). Every
  function entry, label and pool must be 4-aligned.
- **`ALIGN n, OC_NOP` fills with one byte** (`Asm.ZC:1225-1243`, `OC_NOP`
  = 0x90). A64 padding is the word `0xD503201F`.
- **`module_align_bits` is 0** for a module with no `ALIGN` directive
  (`Asm.ZC:1235`), and `KLoad.ZC:235` derives load misalignment from it. Force
  it to at least 2 on A64 in `CompJoin` (`CMain.ZC:68`).
- **`CZXE.jmp` is an x86 instruction.** `CMain.ZC:631` writes
  `0xEB + 256*(sizeof(CZXE)-2)`, a short jump skipping the 32-byte header
  (`KernelA.HH:451-461`). The entry point is found by signature scan
  (`zealbooter.c:272-289`), not by executing this field, so on A64 it can hold
  padding or a 4-byte `B`. Assert the entry offset is 4-aligned.
- **`IC_BODY_SIZE` is 131 bytes** (`KernelA.HH:1791`), enforced at
  `OptPass789A.ZC:1271` -- about 32 A64 instructions per IC node. `ic_body` is
  unioned with `CICTreeLinks` (`KernelA.HH:1830-1843`), so raising it grows
  every IC node. Instrument max `ic_count` per opcode before deciding.

### `#exe` blocks must stay on the host

`ParseStatement.ZC:934` clears `CCF_AOT_COMPILE` and JIT-executes the block on
the machine doing the compiling. There are 46 such sites, including
`KernelA.HH`, `KStart16.ZC`, `KMain.ZC:260-266`, `KTask.ZC`, `KConfig.ZC` and
every `Make*.ZC`. During an A64 cross-compile these must still emit and run
x86. The target selector is therefore per compilation unit, keyed off
`cc->flags & CCF_EXE_BLK`, not a global.

## Bootstrap

Cross-compile from x86 YDE. The vehicle exists: `Comp()`
(`src/Compiler/CMain.ZC:494-659`) is the AOT path that writes a `.ZXE`, and
`MakeAll()` (`src/System/Boot/BootDVDIns.ZC:14-20`) already calls it for both
Compiler and Kernel. `build/build-iso.sh:91` already runs an x86 YDE instance
in QEMU to do this. Add a target argument, emit `KernelA64.ZXE` beside the x86
one, and boot it. The A64 kernel contains the A64 backend, so it self-hosts
once running.

## Phases

Two tracks, independently verifiable, converging at phase 7.

### Track A - compiler

- **A0. Host encoder reference.** `utils/arm64host/aarch64.py`, validated
  against `llvm-mc` by `difftest.py` (forms) and `exhaustive.py` (operand
  spaces, including all 5334 64-bit and 1302 32-bit logical immediates). This
  is the specification the ZealC assembler mirrors. *Done.*
- **A1. Target seam.** Add `TARGET_X64`/`TARGET_A64` per compilation unit,
  split `COCCompile`, parameterise `REG_*`/`REGG_*` (`KernelA.HH:1944-1965`)
  and `MDF_*` (`KernelA.HH:1747-1757`). Exit: x86 still self-compiles **and**
  `#exe` blocks still run on x86 during an A64 build.
- **A2. A64 assembler in ZealC.** `OpCodes.DD` encodes opcode-byte
  concatenation and cannot express A64. Table format becomes base 32-bit word
  plus (offset, width, source) bitfield inserts. Replaces the REX/ModRM/SIB
  synthesis at `Asm.ZC:511-1056`. Exit: bytes diff-clean against `llvm-mc`.
- **A3. A64 backend.** Passes 3'-789A' and `Back*.ZC`. Addressing over
  `[Xn,#imm]`, `[Xn,Xm,LSL#s]`, `ADRP`+`ADD` -- no SIB, no RIP-relative.
  Floats on the flat NEON file; the x87 register *stack* (`BackFA.ZC:1`) does
  not survive. Lower the x86-named ICs: `RDTSC`->`CNTVCT_EL0`,
  `BSF/BSR`->`RBIT`+`CLZ`, `RFLAGS/CARRY`->`NZCV`, `INVLPG`->`TLBI`,
  `CLFLUSH`->`DC`, `FS/GS`->`TPIDR_EL1`/`TPIDR_EL0`, `IN/OUT`->MMIO.
  The literal-pool decision above lands here, not later.

### Track B - kernel

- **B1. Boot substrate.** Rebuild `zealbooter` for `aarch64-unknown-none-elf`.
  Measured: exactly three inline-asm sites fail to compile -- `outl`/`inl`
  (`zealbooter.c:8,12`) and the SMP trampoline constraints
  (`zealbooter.c:459`). GDT structures (`zealbooter.c:88-104,311`) become
  inert; `asm("hlt")` (line 237) becomes `WFI`. `KStart16.ZC` and
  `trampoline.S` have no analogue: no real mode, no A20, no GDT, no BIOS INT.

  Do the abs-addr patch walk (`KStart32.ZC:107-114`) **in C inside
  zealbooter**, where `boot_patch_table_base` and `boot_base` are already in
  hand. That removes B1's dependency on the A64 assembler.

  `KStartA64` inherits a live MMU. Either build new tables in the current
  address space and switch `TTBR0_EL1`/`TCR_EL1`/`MAIR_EL1` with
  `DSB ISH` / `TLBI VMALLE1IS` / `DSB ISH` / `ISB`, or clear `SCTLR_EL1.M`
  after `DC CIVAC` over the kernel image. Preserve the design invariant from
  `Memory/PageTables.ZC:5`: one static VA==PA identity map shared by all cores,
  built from L1 1GiB / L2 2MiB block descriptors (valid|AF|SH|AP|AttrIdx)
  rather than x86 PTE bits `0x87`/`0x7`.
- **B2. Exceptions, interrupts, time.** 16-entry vector table at `VBAR_EL1`
  (128 bytes per vector; the class is the table offset, so the x86 "push vector
  number" trampoline disappears) replaces the 256-entry IDT
  (`KInterrupts.ZC:290-305`). Mind `SPSel` above when choosing which vector
  group to populate. Decode `ESR_EL1`/`FAR_EL1` into the existing `Fault2`.
  GICv2 replaces LAPIC/8259; `CNTV` replaces PIT/HPET.
  `CLI`/`STI` (137 sites) -> `MSR DAIFSet/DAIFClr`; `PUSHFD`/`POPFD`
  (279 sites, 42 files) -> `MRS`/`MSR DAIF`.
- **B3. Tasks, SMP, atomics.** `CTask` holds x0-x30, SP, PC, SPSR and
  v0-v31 + FPCR/FPSR instead of the x86 field order and FXSAVE area. Restore
  ends in `ERET` off `ELR_EL1`/`SPSR_EL1`. `TPIDR_EL1`/`TPIDR_EL0` replace the
  FS/GS base MSRs. `LDXR`/`STXR` or LSE plus `DMB` replace `LOCK`/`XCHG`.
  Secondary cores via PSCI `CPU_ON`.

Write B2 and B3 logic once, in ZealC, after A2. Only their asm cores (vector
skeleton, DAIF masking, `ERET` frame, `LDXR`/`STXR` sequences) are worth
prototyping in clang first, as reference artifacts to diff against.

### Convergence

- **7. First self-hosted A64 boot.** Cross-compile the tree to
  `KernelA64.ZXE`, boot under QEMU virt, then compile on-target. Exit:
  the A64 kernel compiles the tree and produces its own `Kernel.ZXE`.
- **8. Desktop.** `src/DE/` contains no `asm{}` blocks; its only
  architecture-specific code is two `PUSHFD`/`CLI`/`POPFD` critical sections at
  `src/DE/DE.ZC:281-292`, already covered by the B2 sweep.
  `src/System/Graphics` is likewise clean. The framebuffer arrives from Limine
  as a linear surface, so there is no graphics driver to write on QEMU.
  Remaining work is virtio-input.
- **9. SIMD.** Hand-written SSE is concentrated in `src/System/Math/`
  (Vec4 x53, Vec3 x29 SIMD mnemonics) and `src/Apps/QuakePlus/QDraw.ZC:3498`,
  serving the game ports. Not a desktop gate. `KMathA.ZC:1-40` x87 -> scalar
  FP is needed earlier, since the kernel math library is used everywhere.
- **10. Drivers and hardware.** 144 `InU*`/`OutU*` sites across 13 driver files
  become MMIO; ARM has no port space. Then PCIe ECAM, virtio-blk, virtio-net,
  and the Pi.

## Scope

In scope from the start: kernel, compiler, `src/System/` core, `src/DE/`.

Excluded until the desktop is up: `src/Demo/Asm/*` and the Lecture material,
and the large ports (Quake, Diablo, HL1, UT99, OpenEmpire). `QDraw.ZC` goes
with them; the DE does not share its SIMD blit paths.

## Riskiest assumption, and how to test it cheaply

That passes 0-2 and the `CICArg`/`MDF_*` operand model are genuinely
target-neutral. `MDF_SIB` and `MDF_RIP_DISP32` are x86 addressing modes. If
their semantics reach back into pass 0-2 tree shapes, "split `COCCompile`" is a
fork of the whole middle end -- and A1's exit criterion would pass while hiding
it.

Test before writing any A64 backend code: instrument `OptPass789A` to dump, per
IC opcode, every `arg1.type`/`arg2.type`/`res.type` `MDF_*` combination
produced across a full self-compile. The count of distinct (opcode, mode-triple)
pairs is the real A3 work estimate, and any `MDF_SIB`/`MDF_RIP_DISP32`
combination a load/store architecture cannot express tells you the seam must
move to pass 2. Instrument max `ic_count` per opcode in the same run to size
`IC_BODY_SIZE`.

## ZealC traps this port hit

Beyond the documented ones in `.cursor/rules/zealc-gotchas.mdc`:

- **`reg` cannot be an identifier.** It is the register-pinning keyword
  (`I64 reg RAX x;`). A parameter named `reg` breaks the compile. This is
  vicious in compiler source, because `BackA64.ZC` is compiled *into*
  `Compiler.ZXE`: the file itself appears to build, and the damage only shows
  up later as the newly built compiler failing on an unrelated line
  (`KernelB.HH:262`, an `_extern` that needs `OPTf_EXTERNS_TO_IMPORTS`, set by
  an `#exe` block the broken compiler no longer honours). Bisecting the file is
  the only way to find it.
- **`CICType` is a `U16 class`.** `arg->type.mode` is the high *byte*, so it
  never equals an `MDF_*` mask (`MDF_REG` is 0x400 and shows up as 4).
  Dispatch the way `BackLib.ZC` `ICModr1` does: `switch (Bsr(arg->type))` over
  the `MDf_*` bit positions. Switching on the mask also generates an
  8000-entry jump table.
- **Shifts bind tighter than `*` and `/`, and `&` tighter than comparisons.**
  `val >> 16 & 0xFFFF` and `x + 15 & -16` do not mean what C says. Parenthesise.

## Verification

ZealC can only be verified by running it, because the compiler is the OS.
`utils/arm64host/verify-guest.sh` drives the whole loop headless -- boot x86 YDE
from `build/AUTO.ISO`, mcopy `src/` in, recompile the tree inside the guest,
extract `DVDKernel.ZXE` -- and exits non-zero if the guest failed to build. It
wraps `build/build-iso.sh` with serial capture so a compile error shows its
diagnostic rather than only surfacing as a missing kernel. About 4 minutes with
KVM. Run the host-side linters first; they catch the common language and
declaration-order traps in seconds.

```
python3 utils/zctest/zclint.py <file.ZC>  # ZealC language traps
python3 utils/zealc-order.py              # single-pass declaration order
./utils/arm64host/verify-guest.sh         # compile the tree inside x86 YDE

python3 utils/arm64host/difftest.py      # instruction forms vs llvm-mc
python3 utils/arm64host/exhaustive.py    # operand spaces vs llvm-mc

cd utils/arm64host/boot
./mkdisk.sh probe.elf                    # bootable UEFI FAT image
qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a72 -m 2G \
  -drive if=pflash,format=raw,unit=0,file=/usr/share/edk2/aarch64/QEMU_EFI.fd,readonly=on \
  -drive if=pflash,format=raw,unit=1,file=./vars.fd \
  -drive format=raw,file=yde-a64.img -device ramfb -display none -serial stdio
```

Host tools required: `clang`/`lld` targeting `aarch64-unknown-none-elf`,
`llvm-mc`, `llvm-objdump`, `qemu-system-aarch64`, AAVMF firmware
(`/usr/share/edk2/aarch64/QEMU_EFI.fd`), `mtools`.
