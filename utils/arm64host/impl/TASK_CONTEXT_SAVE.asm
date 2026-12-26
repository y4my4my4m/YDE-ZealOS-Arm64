//Saves what a call preserves: x19 to x28, x29, x30, SP and DAIF. x86 saves every
//register because its timer interrupt switches tasks; only Yield does here. v0
//to v7, the F64 stack, are empty between statements, and v8 to v15 are never
//allocated.
//
//The task resumes after its call of TASK_CONTEXT_SAVE. Interrupts are off on
//return.
				MRS			X10, DAIF
				DAIFSET		2
				MRS			X9, TPIDR_EL1
				STR			X10, [X9, CTask.rflags]
				STR			X30, [X9, CTask.rip]
				MOV			X11, SP
				STR			X11, [X9, CTask.rsp]
				STR			X19, [X9, CTask.a64_x19]
				STR			X20, [X9, CTask.a64_x20]
				STR			X21, [X9, CTask.a64_x21]
				STR			X22, [X9, CTask.a64_x22]
				STR			X23, [X9, CTask.a64_x23]
				STR			X24, [X9, CTask.a64_x24]
				STR			X25, [X9, CTask.a64_x25]
				STR			X26, [X9, CTask.a64_x26]
				STR			X27, [X9, CTask.a64_x27]
				STR			X28, [X9, CTask.a64_x28]
				STR			X29, [X9, CTask.a64_x29]
				STR			X29, [X9, CTask.rbp]		//TaskCaller and StackRep walk from here.
				STR			X30, [X9, CTask.a64_x30]
				RET			X30
