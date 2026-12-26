//IN: X0 = string, where x86 takes RSI.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				STP			X0, X1, [SP, -16]!
				STP			X2, X3, [SP, -16]!
				STP			X4, X5, [SP, -16]!
				STP			X6, X7, [SP, -16]!
				STP			X8, X9, [SP, -16]!
				STP			X10, X11, [SP, -16]!
				STP			X12, X13, [SP, -16]!
				STP			X14, X15, [SP, -16]!
				STP			X16, X17, [SP, -16]!
				STR			X0, [SP, -8]!
				BL			&PutS
				LDP			X16, X17, [SP], 16
				LDP			X14, X15, [SP], 16
				LDP			X12, X13, [SP], 16
				LDP			X10, X11, [SP], 16
				LDP			X8, X9, [SP], 16
				LDP			X6, X7, [SP], 16
				LDP			X4, X5, [SP], 16
				LDP			X2, X3, [SP], 16
				LDP			X0, X1, [SP], 16
				LDP			X29, X30, [SP], 16
				RET			X30
