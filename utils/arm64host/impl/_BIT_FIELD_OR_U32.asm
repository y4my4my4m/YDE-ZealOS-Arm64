//U0 BFieldOrU32(U8 *bit_field, I64 bit, U32 pattern) -- KernelB.HH:22.
//
//A leaf: ZealC leaves the arguments at SP on entry, so no frame is built and
//the three of them are popped before the return, which is what the callee-pop
//convention (A64EmitEpilogue) expects. Same shape for every routine below.
//
//The x86 form reads and writes eight bytes at a byte address, which the pattern
//can straddle; AArch64 allows the unaligned access with SCTLR_EL1.A clear.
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
