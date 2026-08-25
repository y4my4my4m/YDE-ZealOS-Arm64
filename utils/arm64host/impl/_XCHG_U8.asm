//U8 XchgU8(U8 *dst, U8 d) -- KernelB.HH:228. Leaf; see _BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//dst
				LDRB		W2, [SP, 8]			//d, low byte of the slot
				LDRB		W0, [X1]
				STRB		W2, [X1]
				ADD			SP, SP, 16
				RET			X30
