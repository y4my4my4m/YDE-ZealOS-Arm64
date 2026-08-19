// Minimal AArch64 boot probe for QEMU virt.
//
// Reports the entry state YDE's KStartA64 will inherit: exception level,
// SCTLR_ELx.M (MMU), and SCTLR_ELx.SA/SA0 (stack alignment checking). The
// stack-alignment bits decide whether ZealC's 8-byte argument slots can
// misalign SP without trapping.
//
// Deliberately relocation-free: only immediates and register operands, no
// literal pool and no PC-relative label refs, so `llvm-objcopy -O binary` on
// the unlinked object yields a runnable image. No linker exists on the host.
//
// PL011 UARTDR on QEMU virt is 0x09000000.

.text
.globl _start
_start:
    movz    x1, #0x0900, lsl #16        // x1 = PL011 base

    mov     w0, #'Y'
    str     w0, [x1]
    mov     w0, #'D'
    str     w0, [x1]
    mov     w0, #'E'
    str     w0, [x1]
    mov     w0, #' '
    str     w0, [x1]

    // "EL<n>"
    mov     w0, #'E'
    str     w0, [x1]
    mov     w0, #'L'
    str     w0, [x1]
    mrs     x2, CurrentEL
    lsr     x2, x2, #2                  // CurrentEL[3:2] holds the EL
    add     w0, w2, #0x30
    str     w0, [x1]
    mov     w0, #' '
    str     w0, [x1]

    // SCTLR of whatever EL we booted at. cmp/b.eq rather than a jump table,
    // again to stay relocation-free.
    cmp     x2, #2
    b.eq    2f
    mrs     x3, sctlr_el1
    b       3f
2:  mrs     x3, sctlr_el2
3:

    // "M<0|1>" - MMU enable is SCTLR.M, bit 0.
    mov     w0, #'M'
    str     w0, [x1]
    and     x4, x3, #1
    add     w0, w4, #0x30
    str     w0, [x1]
    mov     w0, #' '
    str     w0, [x1]

    // "SA<0|1>" - SCTLR.SA is bit 3, SP alignment check for this EL.
    mov     w0, #'S'
    str     w0, [x1]
    mov     w0, #'A'
    str     w0, [x1]
    ubfx    x4, x3, #3, #1
    add     w0, w4, #0x30
    str     w0, [x1]

    // "/" then SCTLR.SA0, bit 4.
    mov     w0, #'/'
    str     w0, [x1]
    ubfx    x4, x3, #4, #1
    add     w0, w4, #0x30
    str     w0, [x1]

    mov     w0, #'\r'
    str     w0, [x1]
    mov     w0, #'\n'
    str     w0, [x1]

1:  wfi
    b       1b
