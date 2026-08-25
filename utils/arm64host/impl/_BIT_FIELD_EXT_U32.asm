//U32 BFieldExtU32(U8 *bit_field, I64 bit, I64 size) -- KernelB.HH:21. The low
//size bits starting at bit. Leaf; see _BIT_FIELD_OR_U32.asm.
				LDR			X1, [SP]			//bit_field
				LDR			X2, [SP, 8]			//bit
				LDR			X3, [SP, 16]		//size
				LSR			X4, X2, 3
				ADD			X1, X1, X4
				LDR			X5, [X1]
				AND			X2, X2, 7
				LSR			X5, X5, X2
				MOVZ		X6, 1
				LSL			X6, X6, X3
				SUB			X6, X6, 1
				AND			X0, X5, X6
				ADD			SP, SP, 24
				RET			X30
