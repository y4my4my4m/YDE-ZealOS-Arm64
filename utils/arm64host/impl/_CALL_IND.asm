//I64 CallInd(fp_addr, ...) -- KernelB.HH:35. SF_ARG1 is the fp ([X29,0x10]),
//SF_ARG2 argc ([X29,0x18]), SF_ARG3 onward the varargs ([X29,0x20]). Copy argc
//quadwords onto the stack as a ZealC frame, call, and unwind.
//
//Register budget: X19 fp, X20 argc, X21 argv cursor, X22 copy cursor -- all four
//saved. The x86 original leaves RSI/RDI clobbered too; ZealC treats everything
//but the saved set as caller-saved, so restoring them is courtesy, not ABI.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				STP			X19, X20, [SP, -16]!
				STP			X21, X22, [SP, -16]!
				LDR			X19, [X29, 0x10]		//fp
				LDR			X20, [X29, 0x18]		//argc
				ADD			X21, X29, 0x20			//argv
				CBZ			X19, @@09
				LSL			X0, X20, 3
				MOV			X1, SP
				SUB			X1, X1, X0
				MOV			SP, X1
				MOV			X22, X1					//copy cursor
				CBZ			X20, @@08
@@05:			LDR			X3, [X21]
				STR			X3, [X22]
				ADD			X21, X21, 8
				ADD			X22, X22, 8
				SUB			X20, X20, 1
				CBNZ		X20, @@05
@@08:			BLR			X19
				B			@@10
@@09:			MOVZ		X0, 0
@@10:			SUB			X1, X29, 32
				MOV			SP, X1
				LDP			X21, X22, [SP], 16
				LDP			X19, X20, [SP], 16
				LDP			X29, X30, [SP], 16
				RET			X30
