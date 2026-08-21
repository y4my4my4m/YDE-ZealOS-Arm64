//ClampI64(num, lo, hi) -- KernelB.HH. I64 comparison, so the conditions are LT/GT.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				LDR			X1, [X29, 0x18]
				LDR			X2, [X29, 0x20]
				CMP			X0, X1
				CSEL		X0, X1, X0, LT
				CMP			X0, X2
				CSEL		X0, X2, X0, GT
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
