//I64 MSize(U8 *ptr). The size lives in the CMemUsed header before the payload:
//size at 40, payload at 48, so it is 8 bytes back from the pointer. Returns the
//payload size, header excluded. NULL gives 0.
//
//The x86 form also handles aligned chunks, which carry a negative size pointing
//back at the real header. The bring-up allocator never makes those.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X1, [X29, 0x10]
				MOVZ		X0, 0
				CBZ			X1, @@ms_end
				LDUR		X0, [X1, -8]
				SUB			X0, X0, 48
@@ms_end:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
