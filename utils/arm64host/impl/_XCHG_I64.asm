//I64 XchgI64(I64 *dst, I64 d) -- KernelB.HH:225. Leaf; see
//_BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//dst
				LDR			X2, [SP, 8]			//d
				LDR			X0, [X1]
				STR			X2, [X1]
				ADD			SP, SP, 16
				RET			X30
