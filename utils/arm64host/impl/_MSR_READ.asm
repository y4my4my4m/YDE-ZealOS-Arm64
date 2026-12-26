//I64 MSRRead(I64 model_specific_reg). AArch64 system registers have names, not
//numbers: reads zero.
			MOVZ		X0, 0
			ADD			SP, SP, 8
			RET			X30
