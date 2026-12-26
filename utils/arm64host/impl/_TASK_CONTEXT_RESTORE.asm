//U0 TaskContextRestore(). Resumes the task Fs names. Never returns.
//
//rflags holds DAIF. RFLAGG_NORMAL, the value of a new task, has none of bits 8
//to 6 set, so interrupts are on.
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
