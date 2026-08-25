//SET_GS_BASE / SET_FS_BASE -- Core0Init's asm calls them with the base in X0.
//ZealOS keeps the current task in FS and the CPU struct in GS; on AArch64
//TPIDR_EL1 holds the task (Fs) and TPIDR_EL0 the CPU struct (Gs).
			MSR			TPIDR_EL0, X0
			RET			X30
