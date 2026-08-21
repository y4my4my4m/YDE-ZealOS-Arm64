//MemSetI64(dst, val, count) -- KernelB.HH. Writes count elements of 8 bytes and
//returns dst advanced past them, as the x86 REP_STOS form does.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
@@msI64_lp:
				CBZ			X2, @@msI64_end
				STR			X1, [X0]
				ADD			X0, X0, 8
				SUB			X2, X2, 1
				B			@@msI64_lp
@@msI64_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
