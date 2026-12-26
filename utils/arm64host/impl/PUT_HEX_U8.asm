//IN: X0 = number.
				STP			X17, X30, [SP, -16]!
				MOVZ		X17, 2
				BL			PUT_HEX_DIGITS
				LDP			X17, X30, [SP], 16
				RET			X30
