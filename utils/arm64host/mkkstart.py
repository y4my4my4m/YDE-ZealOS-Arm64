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


# CA64Regs in impl/zealc/A64Fault.ZC: a frame record, x0-x30, sp, pc, spsr, esr,
# far, the vector index, then d0-d31.
REGS_SIZE = 0x240
# A core's fault area, A64_FAULT_AREA there: CA64Regs, the entry count, a stack.
AREA_BUSY = REGS_SIZE
AREA_STACK = REGS_SIZE + 0x10
AREA_SIZE = 0x4000


def regs(op):
    """Every register but X16, X17 and SP, to or from [X16]."""
    pair = lambda a, b, off: '\t\t%s\t\t\t%s, %s, [X16, 0x%X]\n' % (op, a, b, off)  # noqa: E731
    x = ''.join(pair('X%d' % n, 'X%d' % (n + 1), 0x10 + 8 * n)
                for n in [*range(0, 16, 2), *range(18, 30, 2)])
    d = '\t\tADD\t\t\tX0, X16, 0x140\n' + ''.join(
        pair('D%d' % n, 'D%d' % (n + 1), 8 * n).replace('X16', 'X0') for n in range(0, 32, 2))
    if op == 'LDP':
        return d + x
    return (x + '\t\tSTR\t\t\tX30, [X16, 0x100]\n'
            '\t\tMRS\t\t\tX0, ELR_EL1\n'
            '\t\tMRS\t\t\tX1, SPSR_EL1\n'
            '\t\tSTP\t\t\tX0, X1, [X16, 0x110]\n'
            '\t\tSTP\t\t\tX29, X0, [X16]\n' + d)


# Fault report fields: text and CA64Regs offset.
FIELDS = [('vec=', 0x130), ('ESR=', 0x120), ('ELR=', 0x110), ('FAR=', 0x128),
          ('SPSR=', 0x118), ('LR=', 0x100), ('X0=', 0x10), ('X1=', 0x18),
          ('FP=', 0xF8), ('SP=', 0x108)]


def fields():
    code = ''.join('\t\tADR\t\t\tX21, @@fr_%d\n\t\tBL\t\t\t@@fr_puts\n'
                   '\t\tLDR\t\t\tX0, [X28, 0x%X]\n\t\tBL\t\t\t@@fr_hex\n' % (i, off)
                   for i, (_, off) in enumerate(FIELDS))
    text = ''.join('@@fr_%d:\tDU8\t\t\t%s"%s", 0;\n'
                   % (i, ' ' if i else '13, 10, ', (' ' if i else 'A64 FAULT ') + t)
                   for i, (t, _) in enumerate(FIELDS))
    return code, text


HEAD = """//AArch64 boot entry, replacing KStart16.ZC, KStart32.ZC and KStart64.ZC.
//
//Limine hands off at EL1 with the MMU and the caches on, TTBR0 and TTBR1 live and
//SPSel=0. The data comes from the x86 files unchanged.

asm {
USE64
SYS_KERNEL:: //This must match CKernel. The ZXE header jumps here.
\t\tB\t\t\tCORE0_A64_INIT

"""

TAIL = """
//AArch64 exception vectors. VBAR_EL1 needs 2048-byte alignment and the table is
//16 entries of 128 bytes: 4 kinds (synchronous, IRQ, FIQ, SError) for each of 4
//sources (EL1t, EL1h, EL0 64-bit, EL0 32-bit). IRQ entries go to A64Irq through
//SYS_A64_IRQ, the rest to A64FaultTask through SYS_A64_FAULT.
\t\tALIGN\t\t2048, OC_NOP
SYS_A64_VECTORS::
%(vectors)s
//x10 = IC code x12 applied to x10 and x11. Passes 3-6 do not see these opcodes
//as calls, so every register outside x10-x17 is preserved.
\t\tALIGN\t\t16, OC_NOP
SYS_A64_FLT::
\t\tSTP\t\t\tX29, X30, [SP, -96]!
\t\tMOV\t\t\tX29, SP
\t\tSTP\t\t\tX0, X1, [X29, 16]
\t\tSTP\t\t\tX2, X3, [X29, 32]
\t\tSTP\t\t\tX4, X5, [X29, 48]
\t\tSTP\t\t\tX6, X7, [X29, 64]
\t\tSTP\t\t\tX8, X9, [X29, 80]
\t\tSUB\t\t\tSP, SP, 24
\t\tSTR\t\t\tX12, [SP]
\t\tSTP\t\t\tX10, X11, [SP, 8]
\t\tBL\t\t\tA64FltOp
\t\tMOV\t\t\tX10, X0
\t\tLDP\t\t\tX0, X1, [X29, 16]
\t\tLDP\t\t\tX2, X3, [X29, 32]
\t\tLDP\t\t\tX4, X5, [X29, 48]
\t\tLDP\t\t\tX6, X7, [X29, 64]
\t\tLDP\t\t\tX8, X9, [X29, 80]
\t\tMOV\t\t\tSP, X29
\t\tLDP\t\t\tX29, X30, [SP], 96
\t\tRET\t\t\tX30

//SP_EL0 holds the core's fault area. Vector stubs leave X0, X1 and the vector
//index there with X16 pointing at it and the interrupted X16 in TPIDRRO_EL0. No
//stack is touched before the report, so a fault taken on a bad SP still prints.
		ALIGN		16, OC_NOP
SYS_A64_FAULT::
		STR			X17, [X16, 0x98]
		MRS			X17, TPIDRRO_EL0
		STR			X17, [X16, 0x90]
		MOV			X17, SP
		STR			X17, [X16, 0x108]
%(regs_save)s		MRS			X0, ESR_EL1
		MRS			X1, FAR_EL1
		STP			X0, X1, [X16, 0x120]
		MOV			X28, X16
//X27 counts entries: 2 is a fault in the code below, reported before the halt,
//3 a fault in that report.
		LDR			X27, [X28, 0x%(busy)X]
		ADD			X27, X27, 1
		STR			X27, [X28, 0x%(busy)X]
		CMP			X27, 3
		BHS			@@fr_halt
		MOVZ		X26, 0					//X26 = reported
		CMP			X27, 2
		BEQ			@@fr_report
//BRK and software step are the debugger's own, unreported when it takes them.
		LDR			X0, [X28, 0x120]
		LSR			X0, X0, 26
		CMP			X0, 0x3C
		BEQ			@@fr_task
		CMP			X0, 0x33
		BEQ			@@fr_task
@@fr_report:
		MOVZ		X26, 1
		MOVZ		X20, 0x0900, LSL 16		//PL011
%(fr_fields)s		ADR			X21, @@fr_bt
		BL			@@fr_puts
//Frame chain: the caller's x29 at +0, the return address at +8. AT asks the
//MMU about each frame before it is read.
		LDR			X25, [X28, 0xF8]
		MOVZ		X24, 8
@@fr_bt_loop:
		AND			X1, X25, 7
		CBNZ		X1, @@fr_bt_end
		AT			S1E1R, X25
		ISB
		MRS			X1, PAR_EL1
		TBNZ		X1, 0, @@fr_bt_end
		LDR			X0, [X25, 8]
		BL			@@fr_hex
		MOVZ		W1, 32
		STR			W1, [X20]
		LDR			X25, [X25]
		SUB			X24, X24, 1
		CBNZ		X24, @@fr_bt_loop
@@fr_bt_end:
		ADR			X21, @@fr_eol
		BL			@@fr_puts
		CMP			X27, 2
		BEQ			@@fr_halt
@@fr_task:
		ADD			X0, X28, 0x%(area_size)X
		MOV			SP, X0
		SUB			SP, SP, 16
		STR			X28, [SP]
		BL			A64FaultFrame			//The frame on the task's stack, or 0
		CBNZ		X0, @@fr_debug
		CBNZ		X26, @@fr_halt
		MOVZ		X27, 2
		B			@@fr_report
@@fr_debug:
		STR			XZR, [X28, 0x%(busy)X]
		MOV			SP, X0
		MOV			X29, X0
		SUB			SP, SP, 16
		STR			X0, [SP]
		BL			A64FaultTask
		MOV			X16, X29
		B			SYS_A64_REGS_LOAD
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
		ADD			X1, X3, 48				//'0'
		ADD			X4, X3, 87				//'a' - 10
		CMP			X3, 10
		CSEL		X1, X4, X1, HS
		STR			W1, [X20]
		CBNZ		X2, @@fr_hex_loop
		RET			X30

%(fr_strings)s@@fr_bt:	DU8			13, 10, "bt: ", 0;
@@fr_eol:	DU8			13, 10, 0;
		ALIGN		4, OC_NOP

//X16 = CA64Regs to resume from.
		ALIGN		16, OC_NOP
SYS_A64_REGS_LOAD::
		DAIFSET		15
		LDP			X0, X1, [X16, 0x110]
		MSR			ELR_EL1, X0
		MSR			SPSR_EL1, X1
%(regs_load)s		LDP			X30, X17, [X16, 0x100]
		MOV			SP, X17
		LDP			X16, X17, [X16, 0x90]
		ERET

//Core 0's fault area. Its stack is the boot stack until KMain runs on the system
//task's.
\t\tALIGN\t\t16, OC_NOP
SYS_A64_FAULT_AREA::
\t\tDU8\t\t\t0x%(area_stack)X DUP (0);
SYS_A64_STACK_BOTTOM::
\t\tDU8\t\t\t0x%(area_size)X - 0x%(area_stack)X DUP (0);
SYS_A64_STACK::

SYS_A64_SYS_TASK::\tDU64\tSYS_FIXED_AREA + CSysFixedArea.system;
SYS_A64_BOOT_CPU::\tDU64\tSYS_FIXED_AREA + CSysFixedArea.boot_cpu;

//Core 0's MAIR, TCR, TTBR0, TTBR1, SCTLR and CPACR, for the cores after it.
\t\tALIGN\t\t64, OC_NOP
A64_CPU_REGS:\tDU64\t0, 0, 0, 0, 0, 0;

//PSCI CPU_ON enters here with X0 the core's CCPU, the MMU and the caches off.
\t\tALIGN\t\t64, OC_NOP
_A64_CPU_INIT::
\t\tDU32\t\t0xD50041BF;\t\t\t\t//MSR SPSel, 1
\t\tLDR\t\t\tX1, [X0, CCPU.tss]
\t\tLDR\t\t\tX1, [X1, CTSS.st0]
\t\tMSR\t\t\tSP_EL0, X1
\t\tADR\t\t\tX1, A64_CPU_REGS
\t\tLDP\t\t\tX2, X3, [X1]
\t\tMSR\t\t\tMAIR_EL1, X2
\t\tMSR\t\t\tTCR_EL1, X3
\t\tLDP\t\t\tX2, X3, [X1, 0x10]
\t\tMSR\t\t\tTTBR0_EL1, X2
\t\tMSR\t\t\tTTBR1_EL1, X3
\t\tLDP\t\t\tX2, X3, [X1, 0x20]
\t\tMSR\t\t\tCPACR_EL1, X3
\t\tISB
\t\tTLBI\t\tVMALLE1
\t\tDSB\t\t\t0xF
\t\tISB
\t\tMSR\t\t\tSCTLR_EL1, X2
\t\tISB
\t\tADR\t\t\tX1, SYS_A64_VECTORS
\t\tMSR\t\t\tVBAR_EL1, X1
\t\tISB
\t\tMSR\t\t\tTPIDR_EL0, X0
\t\tLDR\t\t\tX1, [X0, CCPU.executive_task]
\t\tMSR\t\t\tTPIDR_EL1, X1
\t\tBL\t\t\t_TASK_CONTEXT_RESTORE

_A64_CPU_REGS_SAVE::
\t\tADR\t\t\tX0, A64_CPU_REGS
\t\tMRS\t\t\tX1, MAIR_EL1
\t\tMRS\t\t\tX2, TCR_EL1
\t\tSTP\t\t\tX1, X2, [X0]
\t\tMRS\t\t\tX1, TTBR0_EL1
\t\tMRS\t\t\tX2, TTBR1_EL1
\t\tSTP\t\t\tX1, X2, [X0, 0x10]
\t\tMRS\t\t\tX1, SCTLR_EL1
\t\tMRS\t\t\tX2, CPACR_EL1
\t\tSTP\t\t\tX1, X2, [X0, 0x20]
//A core reads these and the entry above past the caches.
\t\tMOVZ\t\tX1, 3
@@05:\tDC\t\t\tCVAC, X0
\t\tADD\t\t\tX0, X0, 64
\t\tSUBS\t\tX1, X1, 1
\t\tBNE\t\t\t@@05
\t\tDSB\t\t\t0xF
\t\tRET\t\t\tX30

//ZealBooter scans the image for these two markers. The entry follows them.
\t\tALIGN\t\t16, OC_NOP
\t\tDU64\t\tZEALBOOTER_LIMINE_SIGNATURE_1;
\t\tDU64\t\tZEALBOOTER_LIMINE_SIGNATURE_2;
CORE0_A64_INIT::
//Exception entry selects SP_EL1, so the kernel runs on it and SP_EL0 is free.
\t\tDU32\t\t0xD50041BF;\t\t\t\t//MSR SPSel, 1
\t\tADR\t\t\tX0, SYS_A64_FAULT_AREA
\t\tMSR\t\t\tSP_EL0, X0
\t\tADR\t\t\tX0, SYS_A64_STACK
\t\tMOV\t\t\tSP, X0
//CPACR_EL1.FPEN: FP and SIMD do not trap.
\t\tMRS\t\t\tX0, CPACR_EL1
\t\tMOVZ\t\tX1, 0x30, LSL 16
\t\tORR\t\t\tX0, X0, X1
\t\tMSR\t\t\tCPACR_EL1, X0
\t\tISB
//SCTLR_EL1.SA off: arguments are 8 bytes apart, so SP is not kept 16-aligned.
\t\tMRS\t\t\tX0, SCTLR_EL1
\t\tAND\t\t\tX0, X0, -9
\t\tMSR\t\t\tSCTLR_EL1, X0
\t\tISB
\t\tADR\t\t\tX0, SYS_A64_VECTORS
\t\tMSR\t\t\tVBAR_EL1, X0
\t\tISB
//TPIDR_EL1 is Fs, TPIDR_EL0 is Gs.
\t\tADR\t\t\tX1, SYS_A64_SYS_TASK
\t\tLDR\t\t\tX0, [X1]
\t\tMSR\t\t\tTPIDR_EL1, X0
\t\tADR\t\t\tX1, SYS_A64_BOOT_CPU
\t\tLDR\t\t\tX0, [X1]
\t\tMSR\t\t\tTPIDR_EL0, X0
\t\tBL\t\t\tKStartA64
//KMain runs on the stack TaskInit allocated, as in KStart64.ZC.
\t\tMRS\t\t\tX0, TPIDR_EL1
\t\tLDR\t\t\tX1, [X0, CTask.rsp]
\t\tMOV\t\t\tSP, X1
\t\tBL\t\t\tKMain
@@hang:\tWFI
\t\tB\t\t\t@@hang

//x86 mode switches. Nothing reaches these.
CORE0_16BIT_INIT::
\t\tBRK\t\t\t0xE200
CORE0_32BIT_INIT::
\t\tBRK\t\t\t0xE201
}

"""

INIT = """U0 KStartA64()
{//CORE0_A64_INIT enters KMain when this returns. The heap comes before
//CPUStructInit, which allocates; x86 has them the other way round.
\tCTask *sys = SYS_FIXED_AREA + CSysFixedArea.system;

//Firmware leaves its own data in RAM.
\tMemSet(SYS_FIXED_AREA, 0, sizeof(CSysFixedArea));
\tA64NullPageMap;

\tsys_code_bp\t   = SYS_FIXED_AREA + CSysFixedArea.sys_code_bp;
\tmem_heap_base  = SYS_FIXED_AREA + sizeof(CSysFixedArea);
\tsys->code_heap = HeapCtrlInit(SYS_FIXED_AREA + CSysFixedArea.system_hc, sys, sys_code_bp);
\tBlkPoolsInit;
\tsys->task_signature = TASK_SIGNATURE_VAL;
//SYS_PCI_BUSES is a BIOS answer on x86. virt has one bus.
\tsys_pci_buses = 1;
\tCPUStructInit(0, SYS_FIXED_AREA + CSysFixedArea.boot_cpu,
\t\t\t\t  SYS_FIXED_AREA + CSysFixedArea.system);
\tLBts(&sys_run_level, RLf_16MEG_SYS_CODE_BP);
\tLBts(&sys_run_level, RLf_16MEG_SYSTEM_HEAP_CTRL);
//4K is the granule Limine maps with.
\tmem_page_size = 0x1000;
\tTaskInit(SYS_FIXED_AREA + CSysFixedArea.system, MEM_SYSTEM_STACK);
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
    # Entry to EL1 always lands on SP_EL1, which the interrupted code uses too, so
    # the frame goes on its stack. ZealC pops its own argument.
    irq = ('\t\tALIGN\t\t128, OC_NOP\n'
           '\t\tB\t\t\tSYS_A64_IRQ\n')
    irq_body = ('''		ALIGN		16, OC_NOP
SYS_A64_IRQ::
		SUB			SP, SP, 0x%X
		STP			X16, X17, [SP, 0x90]
		MOV			X16, SP
		ADD			X17, X16, 0x%X
		STR			X17, [X16, 0x108]
''' % (REGS_SIZE, REGS_SIZE) + regs('STP') + '''		MOV			X29, X16
		SUB			SP, SP, 16
		STR			X16, [SP]
		BL			A64Irq
		MOV			X16, X29
		B			SYS_A64_REGS_LOAD
''')
    fault = ('\t\tALIGN\t\t128, OC_NOP\n'
             '\t\tMSR\t\t\tTPIDRRO_EL0, X16\n'
             '\t\tMRS\t\t\tX16, SP_EL0\n'
             '\t\tSTP\t\t\tX0, X1, [X16, 0x10]\n'
             '\t\tMOVZ\t\tX0, %d\n'
             '\t\tSTR\t\t\tX0, [X16, 0x130]\n'
             '\t\tLDR\t\t\tX0, [X16, 0x10]\n'
             '\t\tB\t\t\tSYS_A64_FAULT\n')
    code, text = fields()
    vec = ''
    for i in range(16):
        if i in (1, 5):
            vec += irq
        else:
            vec += fault % i
    out = HEAD + '\n'.join(body) + (TAIL % {
        'vectors': vec + irq_body, 'busy': AREA_BUSY,
        'area_stack': AREA_STACK, 'area_size': AREA_SIZE,
        'regs_save': regs('STP'), 'regs_load': regs('LDP'),
        'fr_fields': code, 'fr_strings': text})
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
