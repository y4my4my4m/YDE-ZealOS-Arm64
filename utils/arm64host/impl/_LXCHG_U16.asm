//U16 LXchgU16(U16 *dst, U16 d). Leaf; see _BIT_FIELD_OR_U32.asm.
//The exclusive pair faults on an unaligned address, where XCHG does not.
				LDR			X1, [SP]			//dst
				LDRH			W2, [SP, 8]			//d
@@05:			LDAXRH		W0, [X1]
				STLXRH		W3, W2, [X1]
				CBNZ		W3, @@05
				DMB			0xB
				ADD			SP, SP, 16
				RET			X30
