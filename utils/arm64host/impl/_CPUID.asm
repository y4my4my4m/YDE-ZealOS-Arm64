//U0 CPUId(U32 rax, CRAXRBXRCXRDX *res). AArch64 has no CPUID: every feature bit
//reads as absent.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X1, [X29, 0x18]
				CBZ			X1, @@cp_end
				MOVZ		X2, 0
				STR			X2, [X1]
				STR			X2, [X1, 8]
				STR			X2, [X1, 16]
				STR			X2, [X1, 24]
@@cp_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 16
				RET			X30
