//U16 EndianU16(U16 val) -- KernelB.HH:215. REV16 swaps the bytes inside each
//halfword; the argument occupies only the low one. Leaf; see
//_BIT_FIELD_OR_U32.asm.
				LDRH		W0, [SP]
				REV16		W0, W0
				ADD			SP, SP, 8
				RET			X30
