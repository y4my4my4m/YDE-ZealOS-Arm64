//U0 Free(U8 *ptr). The bring-up allocator is a bump pointer and reclaims
//nothing, so this only has to pop its argument.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 8
				RET			X30
