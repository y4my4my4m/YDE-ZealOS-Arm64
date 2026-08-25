//I64 Call(U8 *machine_code) -- KernelB.HH:32. Calls the address with no
//arguments and returns what it returns. A null address returns 0.
//
//The target is always a block COCCompile produced, and such a block ends with
//IC_RET, which returns to an address on the stack rather than through X30. x86
//gets that from CALL; here the address is pushed by hand. X30 cannot carry it:
//the block is ordinary code and any call inside it overwrites the link
//register.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				CBZ			X0, @@05
				ADR			X16, @@05
				STR			X16, [SP, -16]!
				BR			X0
@@05:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
