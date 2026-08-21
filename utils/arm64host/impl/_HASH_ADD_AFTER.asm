//Trampoline: ZealC passes on the stack, so the arguments are read out of
//this frame and pushed again for A64HashAddAfter in A64Impl.ZC.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 16]
				LDR			X1, [X29, 24]
				SUB			SP, SP, 16
				STR			X0, [SP, 0]
				STR			X1, [SP, 8]
				BL			A64HashAddAfter
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
