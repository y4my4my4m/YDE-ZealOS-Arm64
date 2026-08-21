# Where the AArch64 boot stops

The kernel renders its own console (build/arm64-first-console.png): banner, init
sequence, the RAM distro mounting as drive B:, the device probes reporting no
AHCI/NVMe/xHCI, the drive table, Home Dir "B:/Home". It stops in KbdMouseInit.

## The fault

    A64 FAULT ESR=0x02000000 ELR=0x40000000 LR=<PutS+0x184>

PutS walks the key-device chain and calls `(*tmpk->put_key)(ch, 0)`. The value
it calls is 0x40000000, which is the *priority* KeyDevAdd was passed, not a code
address.

## What the memory says

One run, addresses from the same build:

    head 0x4000B2A8:  next = 0x41042B00   last = 0x41042B90
    node 0x41042B10:  next = 0x41042B90   last = 0x4000B2A8
                      priority = 0x40000000  flags = 0
                      put_key  = 0x40026B20  put_s = 0x40026BB0

The node is correct in every field, and its `last` points back at the head. Only
`head.next` is wrong: 0x41042B00 is sixteen bytes below the node, inside the
bring-up allocator's 48-byte block header (0x41042B08 holds the rounded size
0x80). Reading a CKeyDevEntry from there puts `priority` where `put_key` belongs,
which is the 0x40000000 that gets called.

## What has been ruled out

- The call site. KeyDevInit pushes four arguments in reverse, so SF_ARG1 is
  put_key. Verified in the disassembly.
- KeyDevAdd's stores. put_key lands at +0x20 from SF_ARG1, put_s at +0x28 from
  SF_ARG2, priority at +0x10 from SF_ARG3. Verified.
- The IC_QUEUE_INSERT lowering. Its five stores match ICQueueInsert
  (BackC.ZC:428-452) exactly, and the inlined copy in KeyDevAdd reads entry from
  [x29-0x10] and pred from [x29-8] -- the same slot the field writes use.
  Operand materialisation order was wrong (x86 does arg2 first) and is fixed,
  but that did not move the boot.

## The allocator rules out the other reading

_MALLOC rounds a request to `(size + 111) & ~31` and returns `block + 48`, so a
0x30-byte CKeyDevEntry occupies 0x80 and payloads are 0x80 apart. 0x41042B00 and
0x41042B10 cannot both be allocations. The 0x80 at 0x41042B08 is the size field
of a block at 0x41042AE0, whose payload is 0x41042B10 -- the node. 0x41042B00 is
not a payload at all, it is that block's header.

## What that leaves

The inlined QueueInsert loads entry into x11 once and does not reload it:

    ldur x11, [x29, -0x10]      entry
    ldur x10, [x29, -0x8]       pred
    ldr  x12, [x10]             old = pred->next
    str  x11, [x10]             pred->next = entry
    str  x12, [x11]             entry->next = old
    str  x10, [x11, #8]         entry->last = pred
    str  x11, [x12, #8]         old->last = entry

so `pred->next` and `entry->last` cannot disagree. Since they do, `head.next` is being written
by something other than that store -- a later KeyDevAdd, or KbdMouseInit's own
registration. Three entries go into this chain: KDInputFilterPutKey (priority
0x40000000), KDRawPutKey (0x60000000), and whatever KbdMouseInit adds. Dump the
chain after each insert rather than only at the fault.

The screen shows "KbdMouseInit;" printed before the fault, so the damage happens
inside it.

Its first statement, `MemSet(&kbd, 0, sizeof(CKbdStateGlobals))`, is not the
culprit: kbd is at module offset 0xAA20 and keydev at 0xAAA8, exactly 0x88
apart, and CKbdStateGlobals is exactly 0x88 (five I64, fifo, fifo2,
scan_code_fifo, two U32[8], two Bool padded). The MemSet fills kbd and stops.

## Reproducing

    ./utils/arm64host/bootcycle.sh              # regen, compile, ISO, boot
    SKIP_COMPILE=1 ./utils/arm64host/bootcycle.sh   # boot the existing image

The boot screendumps to /tmp/bc_screen.ppm through the QEMU monitor, and the
watcher in bootcycle.sh takes `info registers` plus whatever `x/` commands are
listed there. Trap immediates resolve through stubmap.txt; whereis.py turns an
ELR into symbol+offset.

## Known limits, unrelated to this fault

- The RAM distro is an x86 build, so any .ZXE in it is x86 machine code.
  KMain's Load("Compiler") will hit that. A real ARM distro means
  cross-compiling those modules.
- Nothing arms a heartbeat (LapicTimerInit is a no-op and there is no GIC), so
  the scheduler does not preempt and Yield returns at once.
- CExcept has eight callee-saved slots against AArch64's ten register
  variables, so x27 and x28 are not preserved across a throw.
