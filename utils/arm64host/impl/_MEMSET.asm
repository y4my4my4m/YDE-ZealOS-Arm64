//U8 *MemSet(U8 *dst, I64 val, I64 count) -- KernelB.HH:136.
//Returns dst advanced past the fill, as the x86 REP_STOSB form does.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
//Eight bytes at a time while at least eight remain: the same reason MemCopy
//does, a byte loop is too slow under emulation to look like progress.
				AND			X1, X1, 255
				MOVZ		X4, 0x0101
				MOVK		X4, 0x0101, LSL 16
				MOVK		X4, 0x0101, LSL 32
				MOVK		X4, 0x0101, LSL 48
				MUL			X3, X1, X4
@@ms_w:
				SUB			X5, X2, 8
				TBNZ		X5, 63, @@ms_lp
				STR			X3, [X0]
				ADD			X0, X0, 8
				SUB			X2, X2, 8
				B			@@ms_w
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
