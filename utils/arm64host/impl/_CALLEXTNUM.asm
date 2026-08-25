//I64 CallExtNum(I64 num, ...) -- KernelB.HH:39. SF_ARG1 is the ext number
//([X29,0x10]), SF_ARG2 argc ([X29,0x18]), SF_ARG3 onward the varargs
//([X29,0x20]). Copy argc quadwords onto the stack as a ZealC frame, then call
//SYS_EXTERN_TABLE[num]; a null slot returns zero.
//
//The table's address goes through a private literal rather than ADR: ADR spans
//+/-1MB and nothing pins this routine's distance from the KStartA64 data page.
//There is no LDR-literal pseudo-op either, so the pool is hand-built: ADR the
//DU64 after RET and load from it. That yields &SYS_EXTERN_TABLE, so the table
//pointer itself takes a second load, as x86's MOV RAX, U64 [SYS_EXTERN_TABLE]
//does before it indexes (KUtils.ZC:468-469). ALIGN keeps the pool 8-aligned
//rather than relying on the instruction count.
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
