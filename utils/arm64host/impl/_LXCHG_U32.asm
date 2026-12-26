//U32 LXchgU32(U32 *dst, U32 d). Leaf; see _BIT_FIELD_OR_U32.asm.
//The exclusive pair faults on an unaligned address, where XCHG does not.
				LDR			X1, [SP]			//dst
				LDR			W2, [SP, 8]			//d
@@05:			LDAXR		W0, [X1]
				STLXR		W3, W2, [X1]
				CBNZ		W3, @@05
				DMB			0xB
				ADD			SP, SP, 16
				RET			X30
