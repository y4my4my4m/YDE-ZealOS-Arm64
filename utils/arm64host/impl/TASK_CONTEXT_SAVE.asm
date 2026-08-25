//Save the current task's context so _TASK_CONTEXT_RESTORE can bring it back.
//Counterpart of TASK_CONTEXT_SAVE in Sched.ZC:60.
//
//The x86 version saves all sixteen general registers, RFLAGS and the x87 state,
//because its switch can be taken from the timer interrupt at any instruction.
//This one is only ever reached from Yield, so it saves what a call is allowed
//to keep: x19-x28, the frame pointer, the link register, SP, and the DAIF
//interrupt mask. v0-v7 are the F64 stack, empty between statements, and nothing
//allocates v8-v15.
//
//The resume address is this routine's own return address, so a task brought
//back by _TASK_CONTEXT_RESTORE continues at the instruction after its call to
//TASK_CONTEXT_SAVE. Interrupts are masked here and unmasked by the restore.
//
//Leaf: no frame, so SP is the caller's and is saved as such.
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
				STR			X30, [X9, CTask.a64_x30]
				RET			X30
