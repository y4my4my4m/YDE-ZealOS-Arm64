//U0 Yield(). Saves the context, lets A64SchedNext pick a task and enters that
//one, which can be the same.
//
//The resume point is Yield's caller, not the instruction after the call of
//TASK_CONTEXT_SAVE: the return address is written over the one saved. x17
//survives the call, which touches x9 to x11.
//
//Under SEMA_SINGLE_USER it returns before the save: the context in CTask is then
//the one a debugger is looking at.
				ADR			X9, @@pool
				LDR			X9, [X9]				//&SYS_SEMAS
				LDRB		W9, [X9, SEMA_SINGLE_USER * DEFAULT_CACHE_LINE_WIDTH]
				TBNZ		W9, 0, @@05
				MOV			X17, X30
				BL			TASK_CONTEXT_SAVE
				MRS			X9, TPIDR_EL1
				STR			X17, [X9, CTask.rip]
				STR			X17, [X9, CTask.a64_x30]
				BL			A64SchedNext
				MSR			TPIDR_EL1, X0
				B			_TASK_CONTEXT_RESTORE
@@05:			RET			X30
				ALIGN		8, OC_NOP
@@pool:			DU64		SYS_SEMAS;
