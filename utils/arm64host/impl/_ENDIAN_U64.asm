//U64 EndianU64(U64 val) -- KernelB.HH:217. Leaf; see _BIT_FIELD_OR_U32.asm.
				LDR			X0, [SP]
				REV			X0, X0
				ADD			SP, SP, 8
				RET			X30
