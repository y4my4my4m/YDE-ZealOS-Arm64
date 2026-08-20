//U8 *MemSet(U8 *dst, I64 val, I64 count) -- KernelB.HH:136.
//Returns dst advanced past the fill, as the x86 REP_STOSB form does.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
@@ms_lp:
				CBZ			X2, @@ms_end
				STRB		W1, [X0]
				ADD			X0, X0, 1
				SUB			X2, X2, 1
				B			@@ms_lp
@@ms_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
