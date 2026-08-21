//MemSetU32(dst, val, count) -- KernelB.HH. Writes count elements of 4 bytes and
//returns dst advanced past them, as the x86 REP_STOS form does.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
@@msU32_lp:
				CBZ			X2, @@msU32_end
				STR			W1, [X0]
				ADD			X0, X0, 4
				SUB			X2, X2, 1
				B			@@msU32_lp
@@msU32_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
