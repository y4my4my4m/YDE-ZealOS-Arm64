//I64 LXchgI64(I64 *dst, I64 d). Leaf; see _BIT_FIELD_OR_U32.asm.
//The exclusive pair faults on an unaligned address, where XCHG does not.
				LDR			X1, [SP]			//dst
				LDR			X2, [SP, 8]			//d
@@05:			LDAXR		X0, [X1]
				STLXR		W3, X2, [X1]
				CBNZ		W3, @@05
				DMB			0xB
				ADD			SP, SP, 16
				RET			X30
