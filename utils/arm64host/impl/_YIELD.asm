//U0 Yield() -- Sched.ZC:163. Give the core to the next runnable task.
//
//x86 keeps the whole scheduler in the tail of this routine. Here the walk over
//the task queue is A64SchedNext in ZealC (impl/zealc/A64Sched.ZC) and the
//assembly is only the two halves a compiled language cannot write: saving the
//outgoing context and entering the incoming one.
//
//The resume point is Yield's own caller, not the instruction after the call to
//TASK_CONTEXT_SAVE, so the return address is taken before that call and written
//over what the save recorded. x17 survives it: TASK_CONTEXT_SAVE is a leaf and
//touches only x9-x11.
//
//A64SchedNext runs on the outgoing task's stack with interrupts masked and may
//return that same task, in which case this is a save followed by its own
//restore.
				MOV			X17, X30
				BL			TASK_CONTEXT_SAVE
				MRS			X9, TPIDR_EL1
				STR			X17, [X9, CTask.rip]
				STR			X17, [X9, CTask.a64_x30]
				BL			A64SchedNext
				MSR			TPIDR_EL1, X0
				B			_TASK_CONTEXT_RESTORE
