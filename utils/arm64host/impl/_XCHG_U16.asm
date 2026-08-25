//U16 XchgU16(U16 *dst, U16 d) -- KernelB.HH:226. Leaf; see
//_BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//dst
				LDRH		W2, [SP, 8]			//d, low halfword of the slot
				LDRH		W0, [X1]
				STRH		W2, [X1]
				ADD			SP, SP, 16
				RET			X30
