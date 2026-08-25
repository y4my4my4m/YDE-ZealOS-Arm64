//U8 LXchgU8(U8 *dst, U8 d) -- KernelB.HH:221. See _LXCHG_I64.asm.
				MRS			X3, DAIF
				DAIFSET		2
				LDR			X1, [SP]			//dst
				LDRB		W2, [SP, 8]			//d, low byte of the slot
				LDRB		W0, [X1]
				STRB		W2, [X1]
				MSR			DAIF, X3
				ADD			SP, SP, 16
				RET			X30
