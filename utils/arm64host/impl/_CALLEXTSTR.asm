//CallExtStr(str, argc, ...). SF_ARG3 onward is the varargs block; it is copied
//onto the stack so the target sees an ordinary ZealC frame, then the symbol is
//looked up by name and called.
//
//The lookup is HashFind(str, Fs->hash_table, HTT_FUN | HTT_EXPORT_SYS_SYM, 1)
//through the stack ABI, where x86 uses SYS_HASH_FIND's register ABI. HashFind
//pops its own arguments, leaving SP back on the copied varargs block.
//
//SP arithmetic goes through a general register: the assembler has no
//SUB SP, SP, Xm form, only the immediate one.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				STP			X19, X20, [SP, -16]!
				LDR			X19, [X29, 0x18]
				ADD			X20, X29, 0x20
				LSL			X0, X19, 3
				MOV			X1, SP
				SUB			X1, X1, X0
				MOV			SP, X1
				CBZ			X19, @@10
				MOV			X2, X19
@@05:			LDR			X3, [X20]
				STR			X3, [X1]
				ADD			X20, X20, 8
				ADD			X1, X1, 8
				SUB			X2, X2, 1
				CBNZ		X2, @@05
@@10:			SUB			SP, SP, 32
				LDR			X6, [X29, 0x10]
				STR			X6, [SP, 0]
				MRS			X5, TPIDR_EL1
				LDR			X5, [X5, CTask.hash_table]
				STR			X5, [SP, 8]
				MOVZ		X4, 0x41
				STR			X4, [SP, 16]
				MOVZ		X4, 1
				STR			X4, [SP, 24]
				BL			A64HashFind
				CBZ			X0, @@20
				LDR			W1, [X0, CHash.type]
				TBZ			X1, 6, @@15
				LDR			X0, [X0, CHashFun.exe_addr]
				B			@@18
@@15:			LDR			X0, [X0, CHashExport.val]
@@18:			CBZ			X0, @@20
				BLR			X0
@@20:			SUB			X1, X29, 16
				MOV			SP, X1
				LDP			X19, X20, [SP], 16
				LDP			X29, X30, [SP], 16
				RET			X30
