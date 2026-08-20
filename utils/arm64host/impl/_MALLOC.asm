//Trampoline into A64MAlloc. Arguments are pushed in reverse, so the last one
//pushed is SF_ARG1 to the callee.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x18]
				SUB			SP, SP, 8
				STR			X0, [SP]
				LDR			X0, [X29, 0x10]
				SUB			SP, SP, 8
				STR			X0, [SP]
				BL			A64MAlloc
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 16
				RET			X30
