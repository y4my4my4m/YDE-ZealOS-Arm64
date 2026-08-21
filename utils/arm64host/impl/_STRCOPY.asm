//U0 StrCopy(U8 *dst, U8 *src) -- StrA.ZC:320. Copies the NUL as well.
//A null dst does nothing; a null src stores just the terminator, matching the
//x86 which falls through with AL zero.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				CBZ			X0, @@sc_end
				LDR			X1, [X29, 0x18]
				CBZ			X1, @@sc_nul
@@sc_lp:
				LDRB		W2, [X1]
				STRB		W2, [X0]
				ADD			X0, X0, 1
				ADD			X1, X1, 1
				CBNZ		W2, @@sc_lp
				B			@@sc_end
@@sc_nul:
				MOVZ		W2, 0
				STRB		W2, [X0]
@@sc_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 16
				RET			X30
