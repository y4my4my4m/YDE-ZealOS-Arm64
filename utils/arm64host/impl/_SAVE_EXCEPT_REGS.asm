//U0 SaveExceptRegs(CExcept *t).
//
//CExcept has eight slots, named for x86's RSI, RDI and R10 to R15. They hold x19
//to x26 in order, the registers of REGGA64_LOCAL_VARS.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				STR			X19, [X0, CExcept.rsi]
				STR			X20, [X0, CExcept.rdi]
				STR			X21, [X0, CExcept.r10]
				STR			X22, [X0, CExcept.r11]
				STR			X23, [X0, CExcept.r12]
				STR			X24, [X0, CExcept.r13]
				STR			X25, [X0, CExcept.r14]
				STR			X26, [X0, CExcept.r15]
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
