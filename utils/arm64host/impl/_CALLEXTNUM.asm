//I64 CallExtNum(I64 num, ...). Copies the arguments and calls
//SYS_EXTERN_TABLE[num]. A null slot returns zero.
//
//The table's address comes from a DU64 after RET: ADR spans +/-1MB, which can be
//too short for the KStartA64 data page. ALIGN keeps the DU64 8-aligned.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				STP			X19, X20, [SP, -16]!
				STP			X21, X22, [SP, -16]!
				LDR			X19, [X29, 0x10]		//ext num
				LDR			X20, [X29, 0x18]		//argc
				ADD			X21, X29, 0x20			//argv
				ADR			X22, @@pool
				LDR			X1, [X22]				//&SYS_EXTERN_TABLE
				LDR			X1, [X1]				//the table it points at
				CBZ			X1, @@09
				TBNZ		X19, 63, @@09			//negative num: absent
				LDR			X0, [X1, X19, LSL 3]
				CBZ			X0, @@09
				LSL			X2, X20, 3
				MOV			X3, SP
				SUB			X3, X3, X2
				MOV			SP, X3
				MOV			X4, X3					//copy cursor
				CBZ			X20, @@08
@@05:			LDR			X5, [X21]
				STR			X5, [X4]
				ADD			X21, X21, 8
				ADD			X4, X4, 8
				SUB			X20, X20, 1
				CBNZ		X20, @@05
@@08:			BLR			X0
				B			@@10
@@09:			MOVZ		X0, 0
@@10:			SUB			X1, X29, 32
				MOV			SP, X1
				LDP			X21, X22, [SP], 16
				LDP			X19, X20, [SP], 16
				LDP			X29, X30, [SP], 16
				RET			X30
				ALIGN		8, OC_NOP
@@pool:			DU64		SYS_EXTERN_TABLE;
