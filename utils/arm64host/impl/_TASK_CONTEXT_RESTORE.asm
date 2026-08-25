//U0 TaskContextRestore() -- Sched.ZC:105. Resume the task Fs names.
//
//x86 rebuilds an interrupt frame and IRETs, because its context can have been
//taken mid-instruction. Here every saved context came from TASK_CONTEXT_SAVE at
//a call boundary, so the switch is a register reload, an SP reload and a branch.
//
//.rflags carries the DAIF mask. A task that has never run has RFLAGG_NORMAL
//there from TaskInit, whose bit 9 is x86's interrupt-enable and AArch64's debug
//mask: masking to bits 9:6 leaves IRQs unmasked, which is what a new task wants.
//
//Never returns.
				MRS			X9, TPIDR_EL1
				LDR			X19, [X9, CTask.a64_x19]
				LDR			X20, [X9, CTask.a64_x20]
				LDR			X21, [X9, CTask.a64_x21]
				LDR			X22, [X9, CTask.a64_x22]
				LDR			X23, [X9, CTask.a64_x23]
				LDR			X24, [X9, CTask.a64_x24]
				LDR			X25, [X9, CTask.a64_x25]
				LDR			X26, [X9, CTask.a64_x26]
				LDR			X27, [X9, CTask.a64_x27]
				LDR			X28, [X9, CTask.a64_x28]
				LDR			X29, [X9, CTask.a64_x29]
				LDR			X30, [X9, CTask.a64_x30]
				LDR			X11, [X9, CTask.rsp]
				MOV			SP, X11
				LDR			X12, [X9, CTask.rip]
				LDR			X10, [X9, CTask.rflags]
				AND			X10, X10, 0x3C0
				MSR			DAIF, X10
				BR			X12
_A64_TASK_ENTRY::
//KernelC.HH _extern. Spawn currently points CTask.rip at the entry function;
//this label only has to exist so the export resolves. Unreachable from the
//BR above.
				RET			X30
