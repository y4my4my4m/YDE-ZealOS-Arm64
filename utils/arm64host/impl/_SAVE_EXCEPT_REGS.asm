//U0 SaveExceptRegs(CExcept *t) -- KExcept.ZC:44.
//
//CExcept has eight slots for callee-saved registers, named for x86's RSI, RDI
//and R10-R15. REGGA64_LOCAL_VARS is x19-x26 to match, and x27/x28 are reserved:
//widening CExcept would change a structure the x86 build shares.
//
//The slots are used in order rather than by name; _TEST_EXCEPT reads them back
//the same way.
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
