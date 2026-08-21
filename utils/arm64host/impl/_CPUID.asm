//U0 CPUId(U32 rax, CRAXRBXRCXRDX *res) -- KernelB.HH:214.
//
//AArch64 has no CPUID. Feature discovery is MIDR_EL1 and the ID_AA64* registers,
//which do not map onto the leaf/EAX-EBX-ECX-EDX shape at all, so the result is
//zeroed: every feature bit clear, which is what the callers treat as absent.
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
