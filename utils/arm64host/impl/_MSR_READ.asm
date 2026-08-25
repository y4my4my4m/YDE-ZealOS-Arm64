//I64 MSRRead(I64 model_specific_reg) -- KernelB.HH:222. x86 RDMSR. There is no
//MSR address space on AArch64; system registers are named, not indexed, and
//nothing in the port reads one this way. Return zero like the absent-hardware
//reads elsewhere.
//
//The x86 original ends RET1 8, so the one argument is the callee's to pop.
			MOVZ		X0, 0
			ADD			SP, SP, 8
			RET			X30
