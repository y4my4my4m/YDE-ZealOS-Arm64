//CHeapCtrl *MHeapCtrl(U8 *src). Which heap owns a pointer.
//
//Mirrors the x86 in Memory/MAllocFree.ZC. CMemUsed.start is the payload at 48,
//so size sits at src-8 and hc at src-48. A negative size marks an aligned
//chunk, whose header is that many bytes back.
//
//The bring-up allocator in _MALLOC.asm writes zero to hc, so this returns NULL
//for anything it handed out. That matches "no owning heap" rather than naming
//one that does not exist.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X1, [X29, 0x10]
				MOVZ		X0, 0
				CBZ			X1, @@mh_done
				LDUR		X2, [X1, -8]
				TBZ			X2, 63, @@mh_hc
				ADD			X1, X1, X2
@@mh_hc:
				LDUR		X0, [X1, -48]
@@mh_done:
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
