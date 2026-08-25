//U0 TaskEndNow() -- Sched.ZC:157. Terminate the current task and switch away.
//
//TaskEnd() tears Fs down and returns the task to run in its place, exactly as
//the x86 path uses it. Never returns.
				BL			TaskEnd
				MSR			TPIDR_EL1, X0
				B			_TASK_CONTEXT_RESTORE
