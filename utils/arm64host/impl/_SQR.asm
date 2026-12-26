				LDR			X0, [SP], 8
				FMOV		D0, X0
				FMUL		D0, D0, D0
				FMOV		X0, D0
				RET			X30
