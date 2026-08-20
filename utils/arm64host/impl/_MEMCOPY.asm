//U8 *MemCopy(U8 *dst, U8 *src, I64 count) -- KernelB.HH:135. Forward only, as
//the x86 form is. Returns dst advanced past the copy.
//
//Byte at a time. The x86 version runs 16 bytes per iteration through SSE; the
//equivalent here would be an LDP/STP pair, which can wait until it matters.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
@@mc_lp:
				CBZ			X2, @@mc_end
				LDRB		W3, [X1]
				STRB		W3, [X0]
				ADD			X0, X0, 1
				ADD			X1, X1, 1
				SUB			X2, X2, 1
				B			@@mc_lp
@@mc_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
