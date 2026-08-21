//F64 Pow10(F64 d) -- KernelB.HH:107. Returns 1.0 regardless of d.
//
//A placeholder, not an implementation. The F64 group is not lowered at all yet,
//so nothing that reaches here can produce a correct number anyway; returning 1.0
//keeps the caller running instead of trapping. Pow10 is used to scale digits
//when formatting floats, so float output will be wrong until F64 lands. Nothing
//on the boot path depends on the value.
//
//ZealC carries an F64 in the integer return register as its raw bits, so this is
//just the bit pattern of 1.0.
				MOVZ		X0, 0x3FF0, LSL 48
				ADD			SP, SP, 8
				RET			X30
