#!/usr/bin/env python3
"""Extract the boot data definitions from KStart16.ZC and KStart32.ZC.

Most of what those files export is data the kernel reads and writes -- the
progress counters, the framebuffer fields, the memory map, the heap bases. The
generic stub turns every export into a BRK, which would leave the kernel storing
into instructions. The data is target-independent, so it is carried across
verbatim and only the x86 code is replaced.

Emits the asm body for KStartA64.ZC on stdout.

Usage: mkkstart.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KERNEL = os.path.normpath(os.path.join(HERE, '../..', 'src/Kernel'))

DATA = re.compile(r'^\s*(DU8|DU16|DU32|DU64|ALIGN)\b')
LABEL = re.compile(r'^([A-Z_][A-Z_0-9]*)::\s*(.*)$')


def scan(name):
    """(lines, code_labels) -- data lines kept verbatim, code labels named."""
    text = open(os.path.join(KERNEL, name + '.ZC'), encoding='latin1').read()
    lines = text.split('\n')
    out, code, i = [], [], 0
    while i < len(lines):
        raw = lines[i]
        s = re.sub(r'//.*', '', raw).rstrip()

        # Everything from the mode-switch entry on is code. It contains DU lines
        # too -- the x86 far jump is encoded as data -- and they reference local
        # labels in that code, which is not carried across.
        if re.match(r'^CORE0_\w+::', s):
            code.append(re.match(r'^(CORE0_\w+)::', s).group(1))
            break

        # #exe blocks emit data declarations through StreamPrint; keep whole
        if re.match(r'^\s*#exe\b', s):
            start, depth, seen = i, 0, False
            while i < len(lines):
                c = re.sub(r'//.*', '', lines[i])
                if '{' in c:
                    seen = True
                depth += c.count('{') - c.count('}')
                i += 1
                if seen and depth <= 0:
                    break
            out.extend(lines[start:i])
            continue

        if re.match(r'^\s*#assert\b', s):
            out.append(raw)
            i += 1
            continue

        m = re.match(r'^([A-Z_][A-Z_0-9]*)(::?)\s*(.*)$', s)
        if m:
            rest = m.group(3).strip()
            if rest and DATA.match(' ' + rest):
                out.append(raw)
            elif rest:
                if m.group(2) == '::':
                    code.append(m.group(1))
            else:
                # skip blanks and further labels; SYS_GDT and SYS_PROGRESSES are
                # data whose bytes are supplied by the labels beneath them
                j = i + 1
                nxt = ''
                while j < len(lines):
                    c = re.sub(r'//.*', '', lines[j]).rstrip()
                    if not c.strip():
                        j += 1
                        continue
                    mm = re.match(r'^([A-Z_][A-Z_0-9]*)(::?)\s*(.*)$', c)
                    if mm and not mm.group(3).strip():
                        j += 1
                        continue
                    if mm:
                        c = ' ' + mm.group(3)
                    nxt = c
                    break
                if DATA.match(nxt):
                    out.append(raw)
                elif m.group(2) == '::':
                    code.append(m.group(1))
            i += 1
            continue

        if DATA.match(s) or (s.strip() and s.strip()[0] in '0123456789' and 'DU' in s):
            out.append(raw)
            i += 1
            continue

        i += 1                            # an instruction; dropped
    return out, code


HEAD = """//AArch64 boot entry, replacing KStart16.ZC, KStart32.ZC and KStart64.ZC.
//
//Those three walk x86 from real mode to long mode: GDT, page tables, CR0/CR4, a
//far jump per mode. None of it applies here. Limine hands off at EL1 with the MMU
//and caches already on, TTBR0/TTBR1 live and SPSel=0, so the entry only has to
//point VBAR_EL1 at a vector table, set the task pointers and call KMain.
//
//The data those files define is target-independent and the kernel reads and
//writes it, so it is carried across verbatim rather than stubbed; only the x86
//code is replaced. Everything from CORE0_*_INIT on is code, including DU lines --
//the x86 far jump is encoded as data -- so the scan stops there.
//
//x86 SSE and x87 setup has no counterpart: AArch64 FP is enabled through
//CPACR_EL1, which belongs with the vector table's own setup.

asm {
USE64
SYS_KERNEL:: //This must match CKernel. The ZXE header jumps here.
\t\tB\t\t\tCORE0_A64_INIT

"""

TAIL = """
//AArch64 exception vectors. VBAR_EL1 needs 2048-byte alignment and the table is
//16 entries of 128 bytes: 4 kinds (synchronous, IRQ, FIQ, SError) for each of 4
//sources (EL1t, EL1h, EL0 64-bit, EL0 32-bit). Every entry traps, carrying
//0xE100 + its index, so a fault names which one it took -- except vector 5,
//the IRQ taken at EL1h: that is the generic timer's heartbeat. The stub stacks
//the caller-saved registers and LR, calls IntCore0TimerHandler in KMiscA64 to
//advance counts.jiffies, retires the interrupt through the GICv2 CPU interface
//EOI at 0x08010010 and ERETs.
\t\tALIGN\t\t2048, OC_NOP
SYS_A64_VECTORS::
%(vectors)s
//Common fault reporter. Vector stubs stash the interrupted X0/X1/X29 here
//before putting the vector index in X0. SP is never read, so a fault taken on
//a bad SP still reports.
		ALIGN		16, OC_NOP
SYS_A64_FAULT_REGS::
		DU64		0, 0, 0;
		ALIGN		128, OC_NOP
SYS_A64_FAULT::
		DAIFSET		15
		MOVZ		X20, 0x0900, LSL 16
		ADR			X22, @@fr_busy
		LDR			W23, [X22]
		CBNZ		W23, @@fr_halt
		MOV			W23, 1
		STR			W23, [X22]
		MOV			X19, X0
		MOV			X24, X30
		ADR			X21, @@fr_head
		BL			@@fr_puts
		MOV			X0, X19
		BL			@@fr_hex
		ADR			X21, @@fr_esr
		BL			@@fr_puts
		MRS			X0, ESR_EL1
		BL			@@fr_hex
		ADR			X21, @@fr_elr
		BL			@@fr_puts
		MRS			X0, ELR_EL1
		BL			@@fr_hex
		ADR			X21, @@fr_far
		BL			@@fr_puts
		MRS			X0, FAR_EL1
		BL			@@fr_hex
		ADR			X21, @@fr_spsr
		BL			@@fr_puts
		MRS			X0, SPSR_EL1
		BL			@@fr_hex
		ADR			X21, @@fr_lr
		BL			@@fr_puts
		MOV			X0, X24
		BL			@@fr_hex
		ADR			X21, @@fr_x0
		BL			@@fr_puts
		ADR			X0, SYS_A64_FAULT_REGS
		LDR			X0, [X0]
		BL			@@fr_hex
		ADR			X21, @@fr_x1
		BL			@@fr_puts
		ADR			X0, SYS_A64_FAULT_REGS
		LDR			X0, [X0, 8]
		BL			@@fr_hex
		ADR			X21, @@fr_fp
		BL			@@fr_puts
		ADR			X0, SYS_A64_FAULT_REGS
		LDR			X0, [X0, 16]
		BL			@@fr_hex
		ADR			X21, @@fr_bt
		BL			@@fr_puts
//Walk the frame chain: each frame holds the caller's x29 at +0 and its return
//address at +8, so four hops name the call path into the fault.
		MOV			X25, X29
		MOV			X26, 4
@@fr_bt_loop:
		CBZ			X25, @@fr_bt_end
		LDR			X0, [X25, 8]
		BL			@@fr_hex
		MOV			W1, 32
		STR			W1, [X20]
		LDR			X25, [X25]
		SUB			X26, X26, 1
		CBNZ		X26, @@fr_bt_loop
@@fr_bt_end:
		ADR			X21, @@fr_eol
		BL			@@fr_puts
@@fr_halt:
		WFI
		B			@@fr_halt

//X21 is the string, NUL terminated.
@@fr_puts:
		LDRB		W1, [X21]
		CBZ			W1, @@fr_puts_end
		STR			W1, [X20]
		ADD			X21, X21, 1
		B			@@fr_puts
@@fr_puts_end:
		RET			X30

//X0 as 16 hex digits, high nibble first.
@@fr_hex:
		MOV			X2, 64
@@fr_hex_loop:
		SUB			X2, X2, 4
		LSR			X3, X0, X2
		AND			X3, X3, 15
		ADD			X1, X3, 48			//'0'
		ADD			X4, X3, 87			//'a' - 10
		CMP			X3, 10
		CSEL		X1, X4, X1, HS
		STR			W1, [X20]
		CBNZ		X2, @@fr_hex_loop
		RET			X30

@@fr_head:	DU8			13, 10, "A64 FAULT vec=", 0;
@@fr_esr:	DU8			" ESR=", 0;
@@fr_elr:	DU8			" ELR=", 0;
@@fr_far:	DU8			" FAR=", 0;
@@fr_spsr:	DU8			" SPSR=", 0;
@@fr_lr:	DU8			" LR=", 0;
@@fr_x0:	DU8			" X0=", 0;
@@fr_x1:	DU8			" X1=", 0;
@@fr_fp:	DU8			" FP=", 0;
@@fr_eol:	DU8			13, 10, 0;
@@fr_bt:	DU8			13, 10, "bt: ", 0;
@@fr_busy:	DU32		0;

//Boot stack. SCTLR_EL1.SA faults on a misaligned SP, so it is 16-byte aligned.
//
//KMain never leaves this stack: it loads and runs the compiler here rather than
//on a task stack of MEM_SYSTEM_STACK. AsmHashLoad parsing OpCodes.DD was 34KB
//deep, and the stack grows down into the kernel image it sits in, so 16KB of it
//overran SYS_A64_VECTORS at 0x40004000 -- every later fault then vectored
//through overwritten entries and the guest sat spinning instead of reporting.
//
//ADR reaches +/-1MB and the code after this block addresses SYS_A64_VECTORS
//before it, so the stack cannot grow past that. Needing more than this means
//moving it out of the image rather than enlarging it here.
\t\tALIGN\t\t16, OC_NOP
SYS_A64_STACK_BOTTOM::
\t\tDU8\t\t\t0x40000 DUP (0);
SYS_A64_STACK::

//MOV takes a 16-bit immediate and these are above it, so they are loaded from
//here rather than built with a MOVZ/MOVK chain.
SYS_A64_SYS_TASK::\tDU64\tSYS_FIXED_AREA + CSysFixedArea.system;
SYS_A64_BOOT_CPU::\tDU64\tSYS_FIXED_AREA + CSysFixedArea.boot_cpu;

//ZealBooter finds the entry by scanning the image for these two markers and
//taking the word after them (zealbooter.c:342-353), so they must sit
//immediately before the first instruction. On x86 they precede the far jump in
//KStart32.ZC, which is in the code region this file replaces.
\t\tALIGN\t\t16, OC_NOP
\t\tDU64\t\tZEALBOOTER_LIMINE_SIGNATURE_1;
\t\tDU64\t\tZEALBOOTER_LIMINE_SIGNATURE_2;
CORE0_A64_INIT::
//Firmware hands off with SPSel=0, but exception entry to EL1 always selects
//SP_EL1. Run on it so the IRQ body stacks below the interrupted frame
//instead of on an SP nothing ever set. MSR SPSel,#1 has no assembler form.
\t\tDU32\t\t0xD50041BF;
\t\tADR\t\t\tX0, SYS_A64_STACK
\t\tMOV\t\t\tSP, X0
//Enable FP and SIMD. CPACR_EL1.FPEN is 0 out of reset, so the first FMOV traps
//as an undefined instruction. The F64 arithmetic the backend emits needs this.
\t\tMRS\t\t\tX0, CPACR_EL1
\t\tMOVZ\t\tX1, 0x30, LSL 16
\t\tORR\t\t\tX0, X0, X1
\t\tMSR\t\t\tCPACR_EL1, X0
\t\tISB
//ZealC packs arguments 8 bytes apart (SF_ARG1/2/3), so SP is not kept
//16-aligned. Clear SCTLR_EL1.SA, which would otherwise fault every SP-relative
//access made on an odd number of pushes.
\t\tMRS\t\t\tX0, SCTLR_EL1
\t\tAND\t\t\tX0, X0, -9
\t\tMSR\t\t\tSCTLR_EL1, X0
\t\tISB
\t\tADR\t\t\tX0, SYS_A64_VECTORS
\t\tMSR\t\t\tVBAR_EL1, X0
\t\tISB
//FS is the current task and GS the CPU-local struct. TPIDR holds each outright,
//where x86 needs a segment base.
\t\tADR\t\t\tX1, SYS_A64_SYS_TASK
\t\tLDR\t\t\tX0, [X1]
\t\tMSR\t\t\tTPIDR_EL1, X0
\t\tADR\t\t\tX1, SYS_A64_BOOT_CPU
\t\tLDR\t\t\tX0, [X1]
\t\tMSR\t\t\tTPIDR_EL0, X0
\t\tBL\t\t\tKStartA64
@@hang:\tWFI
\t\tB\t\t\t@@hang

//The x86 mode-switch entries have no counterpart. Reaching either means
//something still jumps through the old boot path.
CORE0_16BIT_INIT::
\t\tBRK\t\t\t0xE200
CORE0_32BIT_INIT::
\t\tBRK\t\t\t0xE201
}

"""

INIT = """U0 KStartA64()
{//Counterpart of KStart64.ZC's long-mode entry, in ZealC rather than asm.
//
//The heap is built before CPUStructInit, not after as x86 does. Anything that
//allocates during CPU setup reaches MAlloc, and a CHeapCtrl whose signature is
//still zero fails its check there.
//
//Nothing is held in a local across a call: the allocator leaves values in
//caller-saved registers over one, so each address is formed again where used.
\t{
\t\tCTask\t\t*sys = SYS_FIXED_AREA + CSysFixedArea.system;
\t\tCHeapCtrl\t*hc  = SYS_FIXED_AREA + CSysFixedArea.system_hc;

\t\thc->hc_signature = HEAP_CTRL_SIGNATURE_VAL;
\t\thc->bp\t\t\t = sys_code_bp;
//An empty used list points at the CMemUsed the CHeapCtrl overlaps.
\t\thc->next_um\t\t = (&hc->next_um)(U8 *) - offset(CMemUsed.next);
\t\thc->last_um\t\t = hc->next_um;
\t\thc->mem_task\t = sys;

\t\tsys->code_heap\t\t= hc;
\t\tsys->data_heap\t\t= hc;
\t\tsys->task_signature = TASK_SIGNATURE_VAL;
\t}
//x86 builds the code block pool in SYS_INIT_16MEG_SYS_CODE_BP, which lived in
//KStart32.ZC and went with the rest of the mode ladder. BlkPoolInit wants the
//chunk itself, so the pool gets its own region past the bring-up allocator's
//arena rather than the CBlkPool slot in SYS_FIXED_AREA.
\tBlkPoolInit(0xA0000000, 0x4000);
//sys_code_bp is what BlkPoolsInit hands to BlkPoolAdd for every usable region
//the memory map reports. x86 sets it in SYS_INIT_16MEG_SYS_CODE_BP, which lived
//in KStart32.ZC and went with the mode ladder, so nothing set it here and every
//pool came out null.
\tsys_code_bp = 0xA0000000;
//x86 fills SYS_PCI_BUSES in from the BIOS in KStart16.ZC; nothing does here,
//so PCIClassFind scanned zero buses and found no device. virt has one bus.
\tsys_pci_buses = 1;
\tCPUStructInit(0, SYS_FIXED_AREA + CSysFixedArea.boot_cpu,
\t\t\t\t  SYS_FIXED_AREA + CSysFixedArea.system);
//Set through the global rather than Bts(&sys_run_level, ...): the address of an
//asm-defined global arrives as an MDF_IMM holding a module offset, which
//A64EmitImm64 bakes into MOVZ/MOVK where no whole-byte relocation reaches it.
//Spelled out rather than |= because the compound-assignment arm reads a direct
//lvalue as a value and dereferences it again.
\tsys_run_level = sys_run_level | (1 << RLf_16MEG_SYSTEM_HEAP_CTRL);
//x86 sets this from its own paging setup. MEM_PAGE_SIZE is DU64 0 here, and a
//zero page size makes every "a += mem_page_size" page walk spin forever.
//4K is the granule Limine maps with.
\tmem_page_size = 0x1000;
//Proof of life on the display, before the kernel's own graphics exist. Also a
//layout check: zealbooter writes these fields into the module at fixed offsets
//in its struct CKernel, past mem_E820, so a correct picture means the data
//KStartA64 carries still lines up with what the booter expects.
\t{
\t\tU8	*fb = sys_framebuffer_addr;
\t\tI64	 x, y, w = sys_framebuffer_width, h = sys_framebuffer_height;
\t\tI64	 pitch = sys_framebuffer_pitch;

\t\tif (fb && w && h && pitch)
\t\t{
\t\t\ty = 0;
\t\t\twhile (y < h)
\t\t\t{
\t\t\t\tx = 0;
\t\t\t\twhile (x < w)
\t\t\t\t{
//Bands: blue, then a lighter stripe every 64 rows, so a torn or wrongly pitched
//buffer is obvious rather than a flat colour that could be anything.
\t\t\t\t\tif (y & 64)
\t\t\t\t\t{
\t\t\t\t\t\t(fb + y * pitch)(U32 *)[x] = 0x2244AA;
\t\t\t\t\t}
\t\t\t\t\telse
\t\t\t\t\t{
\t\t\t\t\t\t(fb + y * pitch)(U32 *)[x] = 0x112255;
\t\t\t\t\t}
\t\t\t\t\tx++;
\t\t\t\t}
\t\t\t\ty++;
\t\t\t}
\t\t}
\t}
\tTaskInit(SYS_FIXED_AREA + CSysFixedArea.system, MEM_SYSTEM_STACK);
//DEBUG: the RAM distro's address, size and first word. RedSeaValidate rejects
//the image; this separates a bad pointer from a bad read. The first word should
//be 0x88000000: three bytes of jump_and_nop then MBR_PT_REDSEA.
\tA64Say('R', sys_ram_distro_base);
\tA64Say('K', 0);
\tKMain;
\tA64Say('Z', 0);
}
"""


def main():
    body, codes = [], []
    for name in ('KStart16', 'KStart32'):
        lines, code = scan(name)
        body.append('//---- data carried from %s.ZC ----' % name)
        body.extend(lines)
        body.append('')
        codes += code
    # Vector 5 is the EL1h IRQ entry: the generic timer heartbeat arrives here.
    # It must preserve everything the interrupted kernel code had live, so it
    # stacks the caller-saved registers plus LR and calls the ZealC tick
    # handler; x19-x29 are callee-saved and the handler's own prologue spills
    # whichever of those it uses. The GICv2 CPU interface EOI at 0x08010010
    # retires the interrupt before the ERET.
    #
    # ZealC passes arguments on the stack and the callee pops them
    # (A64EmitEpilogue), so the one argument is pushed here and the eight bytes
    # of padding that keeps the push a whole 16 are dropped on return.
    #
    # The interrupt id from GICC_IAR waits out the call in the frame's spare
    # tail rather than in a register: every register the call leaves alone is
    # one of x19-x28, which hold the interrupted code's variables.
    # A vector slot is exactly 128 bytes. The stub is 34 instructions, so it ran
    # 8 bytes into the next slot and the ALIGN that follows then rounded forward
    # a whole entry, shifting every vector from index 2 on. The slot holds a
    # branch and the body sits after the table, which takes the size limit away.
    irq_stub = '''//IRQ. Firmware leaves SPSel=0, so the tick arrives at the EL1t
//slot (vector 1), not EL1h (vector 5). Both branch to the one body.
		ALIGN		128, OC_NOP
		B			SYS_A64_IRQ
'''

    irq_body = '''//IRQ body, out of line: it does not fit in a 128-byte vector slot.
		ALIGN		16, OC_NOP
SYS_A64_IRQ::
		SUB			SP, SP, 256
		STP			X0, X1, [SP, 16 * 0]
		STP			X2, X3, [SP, 16 * 1]
		STP			X4, X5, [SP, 16 * 2]
		STP			X6, X7, [SP, 16 * 3]
		STP			X8, X9, [SP, 16 * 4]
		STP			X10, X11, [SP, 16 * 5]
		STP			X12, X13, [SP, 16 * 6]
		STP			X14, X15, [SP, 16 * 7]
		STP			X16, X17, [SP, 16 * 8]
		STP			X18, X30, [SP, 16 * 9]
		MOVZ		X1, 0x0801, LSL 16		//X1 = GICC at 0x08010000
		LDR			W2, [X1, 0xC]			//GICC_IAR: acknowledge
		STR			W2, [SP, 160]
		SUB			SP, SP, 16
		MOV			X0, XZR
		STR			X0, [SP]				//IntCore0TimerHandler's argument
		BL			IntCore0TimerHandler
		ADD			SP, SP, 8				//the callee popped the other eight
		MOVZ		X1, 0x0801, LSL 16
		LDR			W2, [SP, 160]
		STR			W2, [X1, 0x10]			//GICC_EOIR: retire what IAR gave
		LDP			X0, X1, [SP, 16 * 0]
		LDP			X2, X3, [SP, 16 * 1]
		LDP			X4, X5, [SP, 16 * 2]
		LDP			X6, X7, [SP, 16 * 3]
		LDP			X8, X9, [SP, 16 * 4]
		LDP			X10, X11, [SP, 16 * 5]
		LDP			X12, X13, [SP, 16 * 6]
		LDP			X14, X15, [SP, 16 * 7]
		LDP			X16, X17, [SP, 16 * 8]
		LDP			X18, X30, [SP, 16 * 9]
		ADD			SP, SP, 256
		ERET
'''
    fault = ('\t\tALIGN\t\t128, OC_NOP\n'
             '\t\tADR\t\t\tX16, SYS_A64_FAULT_REGS\n'
             '\t\tSTP\t\t\tX0, X1, [X16]\n'
             '\t\tSTR\t\t\tX29, [X16, 16]\n'
             '\t\tMOV\t\t\tX0, %d\n'
             '\t\tB\t\t\tSYS_A64_FAULT\n')
    vec = ''
    for i in range(16):
        if i in (1, 5):
            vec += irq_stub
        else:
            vec += fault % i
    out = HEAD + '\n'.join(body) + (TAIL % {'vectors': vec + irq_body})
    open(os.path.join(KERNEL, 'KStartA64.ZC'), 'w', encoding='latin1').write(out)

    # KStartA64.ZC is included where KStart16 was, second in the project, before
    # KernelB.HH and KernelC.HH declare anything. The asm entry can forward
    # reference through the linker; ZealC cannot, so the init half is a separate
    # file included late. BL KStartA64 resolves across the gap.
    open(os.path.join(KERNEL, 'KStartA64B.ZC'), 'w', encoding='latin1').write(
        '//Init half of the AArch64 boot entry, called by CORE0_A64_INIT in\n'
        '//KStartA64.ZC. Separate because that file is included before the kernel\n'
        '//headers, and ZealC is single-pass.\n\n' + INIT)
    print("KStartA64.ZC: %d data labels, code replaced (%s)"
          % (sum(1 for l in body if '::' in l), ' '.join(codes)))


if __name__ == '__main__':
    main()
