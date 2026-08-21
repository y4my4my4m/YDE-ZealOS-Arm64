//Trampoline: ZealC passes on the stack, so the arguments are read out of
//this frame and pushed again for A64HashRemDel in A64Impl.ZC.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 16]
				LDR			X1, [X29, 24]
				LDR			X2, [X29, 32]
				SUB			SP, SP, 24
				STR			X0, [SP, 0]
				STR			X1, [SP, 8]
				STR			X2, [SP, 16]
				BL			A64HashRemDel
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
