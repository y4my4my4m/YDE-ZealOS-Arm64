//U0 TaskEndNow(). Ends the current task and switches away. Never returns.
				BL			A64TaskEnd
				MSR			TPIDR_EL1, X0
				B			_TASK_CONTEXT_RESTORE
