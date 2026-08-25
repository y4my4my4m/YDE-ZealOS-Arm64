//StrA.ZC:101. Takes the character in AL and returns it there, so on this target
//it is the low byte of x0. Called only from assembly.
				AND			X1, X0, 0xFF
				SUB			X2, X1, 'a'
				CMP			X2, 'z' - 'a'
				SUB			X3, X0, 'a' - 'A'
				CSEL		X0, X3, X0, LS
				RET			X30
