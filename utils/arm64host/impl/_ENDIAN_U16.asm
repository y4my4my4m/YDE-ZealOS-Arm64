//U16 EndianU16(U16 val). REV16 swaps the bytes inside each halfword. Leaf; see
//_BIT_FIELD_OR_U32.asm.
				LDRH		W0, [SP]
				REV16		W0, W0
				ADD			SP, SP, 8
				RET			X30
