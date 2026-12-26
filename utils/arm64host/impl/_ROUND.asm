//F64 Round(F64 d). FRINTN rounds to nearest, ties to even. An F64 is raw bits in
//the integer registers.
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
