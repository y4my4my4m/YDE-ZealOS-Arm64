//U8 LXchgU8(U8 *dst, U8 d). Leaf; see _BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//dst
				LDRB			W2, [SP, 8]			//d
@@05:			LDAXRB		W0, [X1]
				STLXRB		W3, W2, [X1]
				CBNZ		W3, @@05
				DMB			0xB
				ADD			SP, SP, 16
				RET			X30
