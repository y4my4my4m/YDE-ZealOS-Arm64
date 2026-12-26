//U16 Fstsw(). FPSR bits 0 to 4 are the x87's invalid, zero divide, overflow,
//underflow and precision flags, which sit at 0, 2, 3, 4 and 5 there.
				MRS			X1, FPSR
				AND			X0, X1, 1
				AND			X1, X1, 0x1E
				LSL			X1, X1, 1
				ORR			X0, X0, X1
				RET			X30
