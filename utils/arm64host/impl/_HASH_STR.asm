//Trampoline: ZealC passes on the stack, so the arguments are read out of
//this frame and pushed again for A64HashStr in A64Impl.ZC.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 16]
				SUB			SP, SP, 8
				STR			X0, [SP, 0]
				BL			A64HashStr
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
