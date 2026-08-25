//U0 MSRWrite(I64 model_specific_reg, I64 val) -- KernelB.HH:223. x86 WRMSR.
//No indexed MSR space on AArch64; discard like the port-I/O stores do.
//
//The x86 original ends RET1 16, so the two arguments are the callee's to pop.
			ADD			SP, SP, 16
			RET			X30
