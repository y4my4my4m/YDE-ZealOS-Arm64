//F64 Round(F64 d) -- KernelB.HH. FRINTN rounds to nearest, ties to even, which is the
//mode the x86 version selects in the x87 control word before FRNDINT.
//
//ZealC carries an F64 in the integer register as its raw bits, so the value
//moves across to the FP side and back.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				FMOV		D0, X0
				FRINTN		D0, D0
				FMOV		X0, D0
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
