//SET_FS_BASE -- see SET_GS_BASE. TPIDR_EL1 carries the task pointer.
			MSR			TPIDR_EL1, X0
			RET			X30
