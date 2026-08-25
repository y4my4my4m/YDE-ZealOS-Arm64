//U32 LXchgU32(U32 *dst, U32 d) -- KernelB.HH:220. See _LXCHG_I64.asm.
				MRS			X3, DAIF
				DAIFSET		2
				LDR			X1, [SP]			//dst
				LDR			W2, [SP, 8]			//d, low word of the slot
				LDR			W0, [X1]
				STR			W2, [X1]
				MSR			DAIF, X3
				ADD			SP, SP, 16
				RET			X30
