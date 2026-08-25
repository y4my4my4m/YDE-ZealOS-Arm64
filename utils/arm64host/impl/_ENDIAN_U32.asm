//U32 EndianU32(U32 val) -- KernelB.HH:216. Leaf; see _BIT_FIELD_OR_U32.asm.
				LDR			W0, [SP]
				REV			W0, W0
				ADD			SP, SP, 8
				RET			X30
