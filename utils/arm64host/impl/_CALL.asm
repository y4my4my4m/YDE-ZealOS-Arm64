//I64 Call(U8 *machine_code). Calls the address with no arguments and returns
//what it returns. A null address returns 0.
//
//A block COCCompile produced ends with IC_RET, which returns to an address on
//the stack; an assembly routine returns through X30. Both get the address.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X0, [X29, 0x10]
				CBZ			X0, @@05
				ADR			X16, @@05
				STR			X16, [SP, -16]!
				BLR			X0
@@05:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
