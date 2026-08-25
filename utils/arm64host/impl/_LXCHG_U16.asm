//U16 LXchgU16(U16 *dst, U16 d) -- KernelB.HH:219. See _LXCHG_I64.asm.
				MRS			X3, DAIF
				DAIFSET		2
				LDR			X1, [SP]			//dst
				LDRH		W2, [SP, 8]			//d, low halfword of the slot
				LDRH		W0, [X1]
				STRH		W2, [X1]
				MSR			DAIF, X3
				ADD			SP, SP, 16
				RET			X30
