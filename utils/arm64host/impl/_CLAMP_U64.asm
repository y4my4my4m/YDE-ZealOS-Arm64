//ClampU64(num, lo, hi) -- KernelB.HH. U64 comparison, so the conditions are LO/HI.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
				CMP			X0, X1
				CSEL		X0, X1, X0, LO
				CMP			X0, X2
				CSEL		X0, X2, X0, HI
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
