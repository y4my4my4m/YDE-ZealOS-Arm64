//U0 BFieldOrU32(U8 *bit_field, I64 bit, U32 pattern).
//
//A leaf: the arguments are at SP on entry, and the routine pops them.
//
//The pattern can straddle eight bytes at an unaligned address, which is allowed
//with SCTLR_EL1.A clear.
				LDR			X1, [SP]			//bit_field
				LDR			X2, [SP, 8]			//bit
				LDR			X3, [SP, 16]		//pattern
				LSR			X4, X2, 3
				ADD			X1, X1, X4
				AND			X2, X2, 7
				LSL			X3, X3, X2
				LDR			X5, [X1]
				ORR			X5, X5, X3
				STR			X5, [X1]
				ADD			SP, SP, 24
				RET			X30
