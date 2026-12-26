//The character is in AL on x86: the low byte of X0, in and out.
				AND			X1, X0, 0xFF
				SUB			X2, X1, 'a'
				CMP			X2, 'z' - 'a'
				SUB			X3, X0, 'a' - 'A'
				CSEL		X0, X3, X0, LS
				RET			X30
