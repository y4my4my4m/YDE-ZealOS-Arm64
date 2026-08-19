// AArch64 EL1 exception vector table.
//
// Reference shape for the KStartA64 vectors that replace the 256-entry x86 IDT
// (KInterrupts.ZC:290-305). VBAR_EL1 points here. The table is 16 entries of
// 128 bytes each and must be 2KB aligned; the exception class is the table
// offset, so the x86 "push the vector number then jump to a shared stub" idiom
// (IntFaultHandlersNew) has no counterpart -- each entry already knows what it
// is.
//
// Entries, in architectural order:
//   0x000 Current EL, SP_EL0   sync / irq / fiq / serror
//   0x200 Current EL, SP_ELx   sync / irq / fiq / serror   <- the ones that fire
//   0x400 Lower EL, AArch64    sync / irq / fiq / serror
//   0x600 Lower EL, AArch32    sync / irq / fiq / serror
//
// Running ring-0 in a single EL, only the SP_ELx group is reachable.

.equ FRAME, 288

// Each entry only has room to stamp its identity and branch out; the register
// save lives in the common path.
.macro VENTRY kind
    sub     sp, sp, #FRAME
    stp     x0, x1, [sp, #0]
    mov     x0, #\kind
    b       exc_common
.balign 128
.endm

.section .text
.balign 2048
.globl a64_vectors
a64_vectors:

    // Current EL with SP_EL0
    VENTRY 0
    VENTRY 1
    VENTRY 2
    VENTRY 3

    // Current EL with SP_ELx
    VENTRY 4
    VENTRY 5
    VENTRY 6
    VENTRY 7

    // Lower EL, AArch64
    VENTRY 8
    VENTRY 9
    VENTRY 10
    VENTRY 11

    // Lower EL, AArch32
    VENTRY 12
    VENTRY 13
    VENTRY 14
    VENTRY 15

// Secondary-core entry stub, copied to a low physical page and named as the
// PSCI CPU_ON entry point. PSCI starts secondaries with the MMU OFF, so this
// runs untranslated and must be position independent: no literal pool, no
// absolute references, nothing outside these few instructions. x0 arrives as
// the PSCI context_id, used here as the address of a handshake word.
//
// This replaces the x86 INIT-SIPI-SIPI real-mode trampoline.
.globl sec_stub, sec_stub_end
sec_stub:
    mov     x1, #1
    str     x1, [x0]
    dsb     sy
    sev
1:  wfe
    b       1b
sec_stub_end:

exc_common:
    // x0 holds the entry index, x0/x1 are already saved.
    stp     x2, x3,   [sp, #16]
    stp     x4, x5,   [sp, #32]
    stp     x6, x7,   [sp, #48]
    stp     x8, x9,   [sp, #64]
    stp     x10, x11, [sp, #80]
    stp     x12, x13, [sp, #96]
    stp     x14, x15, [sp, #112]
    stp     x16, x17, [sp, #128]
    stp     x18, x19, [sp, #144]
    stp     x20, x21, [sp, #160]
    stp     x22, x23, [sp, #176]
    stp     x24, x25, [sp, #192]
    stp     x26, x27, [sp, #208]
    stp     x28, x29, [sp, #224]
    str     x30,      [sp, #240]

    mrs     x1, elr_el1
    mrs     x2, spsr_el1
    stp     x1, x2,   [sp, #256]
    mrs     x3, esr_el1
    mrs     x4, far_el1
    stp     x3, x4,   [sp, #272]

    // a64_exception(kind, esr, far, elr, frame) -> new ELR.
    // The frame pointer lets the handler rewrite the saved context in place,
    // which is how a task switch is performed.
    mrs     x1, esr_el1
    mrs     x2, far_el1
    mrs     x3, elr_el1
    mov     x4, sp
    bl      a64_exception
    msr     elr_el1, x0

    // SPSR is reloaded from the frame, so a handler that rewrote it (a task
    // switch) takes effect on ERET.
    ldp     x1, x2,   [sp, #256]
    msr     spsr_el1, x2

    ldp     x0, x1,   [sp, #0]
    ldp     x2, x3,   [sp, #16]
    ldp     x4, x5,   [sp, #32]
    ldp     x6, x7,   [sp, #48]
    ldp     x8, x9,   [sp, #64]
    ldp     x10, x11, [sp, #80]
    ldp     x12, x13, [sp, #96]
    ldp     x14, x15, [sp, #112]
    ldp     x16, x17, [sp, #128]
    ldp     x18, x19, [sp, #144]
    ldp     x20, x21, [sp, #160]
    ldp     x22, x23, [sp, #176]
    ldp     x24, x25, [sp, #192]
    ldp     x26, x27, [sp, #208]
    ldp     x28, x29, [sp, #224]
    ldr     x30,      [sp, #240]
    add     sp, sp, #FRAME
    eret
