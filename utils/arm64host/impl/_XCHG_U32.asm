//U32 XchgU32(U32 *dst, U32 d) -- KernelB.HH:227. Leaf; see
//_BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//dst
				LDR			W2, [SP, 8]			//d, low word of the slot
				LDR			W0, [X1]
				STR			W2, [X1]
				ADD			SP, SP, 16
				RET			X30
