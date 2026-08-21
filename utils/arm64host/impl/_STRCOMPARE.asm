//I64 StrCompare(U8 *st1, U8 *st2) -- StrA.ZC:81. -1, 0 or 1, comparing bytes
//unsigned, with a shorter string ordering first.
//
//The x86 form runs LODSB from st2 against SCASB on st1 and branches on the
//flags; the sign works out to negative when st1 sorts first. Same result here
//from an explicit subtract, with CSEL standing in for the conditional jumps
//since this assembler has no B.cond.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
@@sc_lp:
				LDRB		W3, [X0]
				LDRB		W2, [X1]
				SUB			X4, X3, X2
				CBNZ		X4, @@sc_diff
				CBZ			X2, @@sc_eq
				ADD			X0, X0, 1
				ADD			X1, X1, 1
				B			@@sc_lp
@@sc_diff:
				MOVZ		X5, 1
				MOVZ		X6, 0
				SUB			X6, X6, X5
				CMP			X3, X2
				CSEL		X0, X5, X6, HI
				B			@@sc_end
@@sc_eq:
				MOVZ		X0, 0
@@sc_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 16
				RET			X30
