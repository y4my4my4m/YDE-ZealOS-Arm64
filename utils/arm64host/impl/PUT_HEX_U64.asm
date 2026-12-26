//IN: X0 = number. The PUT routines preserve X0-X17.
				STP			X17, X30, [SP, -16]!
				MOVZ		X17, 16
				BL			PUT_HEX_DIGITS
				LDP			X17, X30, [SP], 16
				RET			X30
PUT_HEX_DIGITS::
//IN: X0 = number, X17 = digits.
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
				STP			X0, X17, [SP, -16]!
				BL			&PutHex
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
