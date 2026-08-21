//I64 MemCompare(U8 *ptr1, U8 *ptr2, I64 count) -- KernelB.HH:134. Returns the
//difference of the first bytes that differ, zero when the runs match.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X1, [X29, 0x10]
				LDR			X2, [X29, 0x18]
				LDR			X3, [X29, 0x20]
				MOVZ		X0, 0
@@mc2_lp:
				CBZ			X3, @@mc2_end
				LDRB		W4, [X1]
				LDRB		W5, [X2]
				SUB			X0, X4, X5
				CBNZ		X0, @@mc2_end
				ADD			X1, X1, 1
				ADD			X2, X2, 1
				SUB			X3, X3, 1
				B			@@mc2_lp
@@mc2_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
