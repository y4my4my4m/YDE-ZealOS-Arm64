//Bring-up allocator: a bump pointer over a fixed arena, in assembly.
//
//Not the x86 _MALLOC, which threads a CHeapCtrl through a size-indexed hash, a
//first-fit free list and the page allocator. None of that is up yet during
//AArch64 boot and none of it is needed to reach a running system. Memory is
//never reclaimed.
//
//In assembly rather than ZealC because a store through a pointer is currently
//dropped when the destination's base register is loaded after the value: the
//same bug that loses hc->bp in KStartA64.
//
//CMemUsed is hc at 0, caller1 8, caller2 16, next 24, last 32, size 40, and the
//payload starts at 48. The arena and its bump pointer sit past SYS_FIXED_AREA
//inside the region Limine reports usable from 0x40000000. The arena is
//0x41000000 to 0xA0000000; the code block pool starts where it ends.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
//48 for the header, 32 of slack, then rounded to 32. The slack is not padding
//for its own sake: SysGlobalsInit fills pow10_I64[1..617] out of a 617-element
//CAlloc, and x86 survives that because its MAlloc rounds sizes up. Exact-fit
//blocks turn the same overrun into corruption of the next allocation.
				LDR			X0, [X29, 0x10]
				ADD			X0, X0, 111
				AND			X0, X0, -32
				MOVZ		X1, 0xFFF0
				MOVK		X1, 0x40FF, LSL 16
				MOVZ		X3, 0x4100, LSL 16
				MOVZ		X4, 0xA000, LSL 16
				LDR			X2, [X1]
//A bump pointer outside the arena means it has never been set: the image holds
//whatever was there, since ZealC ignores initialisers on globals.
				CMP			X2, X3
				CSEL		X2, X3, X2, LO
//Running off the end used to wrap back to the arena base, which hands out
//memory that is already in use: the overlap showed up as a CHashTable whose
//mask and body were a neighbouring queue's self-pointers. Exhaustion traps.
				ADD			X5, X2, X0
				SUB			X6, X4, X5
				TBZ			X6, 63, @@ma_ok
				BRK			0xA1F0
@@ma_ok:
				STR			X5, [X1]
				STR			X0, [X2, 40]
				MOVZ		X6, 0
				STR			X6, [X2]
				ADD			X0, X2, 48
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 16
				RET			X30
