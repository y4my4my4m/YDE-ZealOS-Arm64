# Working on the AArch64 port

`docs/ARM64_PORT.md` describes the design. This file covers building, running,
debugging, testing and what is open.

## State

The desktop, the applications, the games, sound, network and disks run on QEMU
`virt` at 60 frames a second at 800x600, with one to four cores and 1 to 6 GB.
Nothing has run on real hardware.

## Build

    utils/arm64host/build-all.sh [kernel|compiler|distro|iso]...

Without arguments it builds everything: about 10 s, about a minute from a clean
clone, which installs an x86 guest first. Output is in `build/`: `KernelA64.ZXE`,
`CompilerA64.ZXE`, `RAMDistro.BIN` and `YDE-arm64-DATE.iso`. Compiler messages are
in `build/guest-NAME.log`.

- `FRESH=1` reinstalls the cached x86 guest, `build/.cache-guest.raw`.
- `RES=1024x768 build/build-iso-arm64.sh` packs the same build for another
  screen size.

Needs qemu for x86_64 (KVM) and aarch64, edk2 firmware for aarch64, xorriso,
mtools, clang, lld, python3, git. The debugging tools need llvm and Pillow.

## Run

    build/launch-arm64.sh

boots the newest ISO in a window. `ISO`, `MEM`, `SMP`, `DISK`, `AUDIO`, `NET` and
the rest are described at the top of the script. The system runs from a RAM disk;
`DISK=file` adds an NVMe drive `K:` that keeps its content.

## Where to edit

| To change | Edit |
| --- | --- |
| generated code | `src/Compiler/BackA64.ZC` |
| assembler syntax or forms | `src/Compiler/A64Asm.ZC`, `A64Tables.ZC` |
| an assembly routine of the kernel | `impl/LABEL.asm` |
| a ZealC function of one kernel file | `impl/zcfun/FILEA64.FUN.ZC` |
| scheduler, heap, faults, math | `impl/zealc/*.ZC` |
| boot entry, vectors | `mkkstart.py` |
| kernel configuration | the text of `KConfigNew` in `regen.sh` |

`regen.sh` deletes and rewrites every `src/Kernel/**/*A64.ZC`; `build-all.sh` calls
it. Changes to those files are lost. The A64 files of `src/Compiler` and
`src/System` are hand-written.

A few source files hold bytes above 127 or binary data after the text. Editors
that convert them break them.

## Debug

A guest keeps its RAM in the file `DIR/ram.bin`. `a64dbg.py` reads the hash tables
in it, so names, lines and classes of code compiled on the target resolve too.

    cd utils/arm64host
    ./a64dbg.py run DIR --nostop --timeout 600 &
    ./a64dbg.py do DIR "type Dir;\n" "wait 1" "shot one"
    ./a64dbg.py do DIR "exe FILE.ZC"
    ./a64dbg.py tasks DIR
    ./a64dbg.py live DIR
    ./a64dbg.py dis DIR NAME

- Without `--nostop` the guest stops at the first exception, before the handler
  runs; `bt DIR` then shows the call chain with arguments.
- `--watch ADDR` and `--break NAME` log who writes or arrives.
- `--junk SEED` starts with random RAM.
- The serial log has one `A64 FAULT` line for each exception, with callers.
- `BRK 0xA000 + n` is a kernel routine without AArch64 version, see `stubmap.txt`;
  `0xC000`, `0xD000` and `0xE000` are gaps of the back end.

## Test

Static, on a folder `DIR` with a guest's memory:

    ./a64check.py DIR       stack balance, saved registers, code bounds
    ./a64unit.py DIR        F64 routines under qemu-aarch64

The rest is in `test/`. `A64TEST` names the work folder.

| Script | Does |
| --- | --- |
| `guests.sh up 4 3` | boots four guests with three cores, `quit` ends them |
| `cmp.sh f1 T1 T2 ...` | runs `zc/T1.ZC` on ARM and x86 and compares the output |
| `fuzz.py 1 100` | random programs on x86 and guests f1 to f4 or those in `G`, traces a difference to the value |
| `reduce.py SEED FUN` | cuts such a function down |
| `suite.py f1 0 4` | the first quarter of `Misc/OSTestSuite.ZC`, with frame rates |
| `disks.sh DIR`, `disks.sh x86` | SATA, NVMe, USB and CD, checked from the host |
| `uasm.py f1` | unassembler against `llvm-mc` |
| `prof.py f1` | frame rate and the time of each compositor stage |
| `poison.py f1` | fills every heap allocation from then on |
| `gameiso.sh OUT.iso UT99/data` | ISO with git-ignored game data |
| `serve.py` | web server on the host for `zc/N3.ZC` and `zc/ZV.ZC` |
| `x86run.sh`, `x86shot.sh` | one program on the x86 guest: its text, its screen |

Expected differences to x86 are in `docs/ARM64_PORT.md`. T1, T2, C2, C4 and K1 show
some of them. M1 and MC3 print the number of cores, and the x86 guest has four. C7
never ends on x86, A1 is AArch64 only. The others are equal on both.

`cmp.sh` needs a test that prints its name first and `NAME done` last. MC1 and MC2
crash a core, B1, NS and ZV load something to use by hand.

`zc/`: T and C language, P pixels and packed data, A assembler, M and MC several
cores, K1 `Carry`, F1 and B1 exceptions and breakpoints, NS and N3 network, ZV the
browser, JS its script tests, V1 video and audio decoders, DK disks, GQ GP GO GD
GH GU the self-checks of the games.

## Open

- Real hardware. `docs/ARM64_PORT.md` lists what a Raspberry Pi needs beyond QEMU.
- Installation to a disk. `OSInstall` writes x86 boot loaders.
- Optional: `STR X, [SP, -8]!` for pushes, division by constants through `SMULH`.

## Fixed here, present in the x86 tree

- Class `F32` has no storage, so its heap objects overlap: `Math/Types.ZC`.
- USB storage waits a frame for every transfer, 0.4 MB/s instead of 90:
  `KXhci.ZC`. Keys pressed in quick succession are lost: `KXhci.ZC`,
  `KUsbHid.ZC`. Ctrl-Alt keys do nothing on USB keyboards, and Ctrl-Alt-T in the
  debugger hangs: `KeyDev.ZC`.
- Files over 4 MB read wrong from CD, over 100 KB with a small disk cache. SATA
  ports the firmware has not started show no disk: `DiskAHCI.ZC`.
- The receive ring of TCP and the queues of the network drivers are shared with
  an interrupt without a guard, a lost SYN is never sent again, a resent segment
  takes its data from the wrong place: `Home/Net`. The E1000 driver is unfinished
  and receives nothing.
- A game that used the raw mouse frees the queue entry twice: `Mouse.ZC`.
- Seven prototypes in `KernelC.HH` and `CompilerB.HH` have another argument count
  than the function. `MouseRawReset` loses 8 bytes of stack a call.
- Sound, ZealAmp and yTracker tasks ask for cores 1 and 2, which may not exist.
- UT99 draws decals from uninitialised memory: `UTDecal.ZC`.
- `TLS.ZC` uses a class before its definition.
- Compiler: `extern` after the definition of a global gives it address 0:
  `ParseStatement.ZC`. The value of an assignment to a narrow variable is stored
  onwards as 8 bytes: `OptPass4.ZC`.
- A comment in `KernelA.HH` holds a DolDoc command, which puts two errors into the
  log of every kernel and compiler build.

## Open in both

- Compiler, x86 only: `lock` through a pointer or with a large constant is an
  invalid opcode; `|=`, `&=` and `^=` with one bit below 2^32 clear the upper half
  of a 64-bit register variable; the same with a bit outside a narrow type writes
  past it; a constant in the middle of a chained comparison is compared wrongly
  in `if`.
- Compiler: `i = t[i]++` steps the wrong element.
- Vorbis scales a block by `277.0 / n` instead of 1.
- UT99: `p += StrPrint(...)` overruns its buffer, pull-down menus stay invisible.
- yTracker fails 12 of its own checks, OpenEmpire 2.

## Tasks 32 and 33

- 32, crash in `DocRecalc` while compiling `/System`: an asm block in JIT code
  took its bytes from the output buffer, which the second pass had overwritten.
  The bytes are kept with the block.
- 33, debugging aids: `a64dbg.py`, `a64check.py`, `a64unit.py`, `a64fuzz.py`,
  `sweep.py` and `test/`.

## Superseded files

Nothing uses these:

- `fastcomp.sh`, `mkdistro.sh`, `bootcycle.sh`: `build-all.sh`
- `probe.sh`, `watch.sh`, `faultdump.sh`, `dis.py`: `a64dbg.py`. `dis.py` also
  hides Python's module of that name from scripts in this folder.
- `stackleak.sh`, `popcheck.py`, `litcheck.py`: `a64check.py`
- `verify-guest.sh`, `xcheck.sh`, `mkbisect.py`, `addarm.py`,
  `src/Compiler/A64P1.PRJ` to `A64P6.PRJ`, `A64Survey.PRJ`
- `boot/` except `BOOTAA64.EFI`
- `build/arm64-*.png`; `build/.cache-ZealOS.raw.compiler-fp` is tracked by accident
