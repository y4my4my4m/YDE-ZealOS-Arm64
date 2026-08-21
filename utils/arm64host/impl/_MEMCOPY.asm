//U8 *MemCopy(U8 *dst, U8 *src, I64 count) -- KernelB.HH:135. Forward only, as
//the x86 form is. Returns dst advanced past the copy.
//
//Eight bytes per iteration while at least eight remain, then the tail a byte at
//a time. The x86 version moves 16 through SSE. A byte loop is too slow to be
//usable: BlkRead copies whole filesystem blocks out of the RAM distro, and
//under TCG that reads as a hang rather than as slow progress.
//
//No alignment handling. SCTLR_EL1.A is clear, so an unaligned LDR or STR to
//normal memory is allowed.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
@@mc_w:
				SUB			X5, X2, 8
				TBNZ		X5, 63, @@mc_b
				LDR			X3, [X1]
				STR			X3, [X0]
				ADD			X0, X0, 8
				ADD			X1, X1, 8
				SUB			X2, X2, 8
				B			@@mc_w
@@mc_b:
				CBZ			X2, @@mc_end
				LDRB		W3, [X1]
				STRB		W3, [X0]
				ADD			X0, X0, 1
				ADD			X1, X1, 1
				SUB			X2, X2, 1
				B			@@mc_b
@@mc_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
