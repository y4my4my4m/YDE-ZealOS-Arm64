//Bool BEqual(U8 *bit_field, I64 bit, Bool val) -- KernelB.HH:19. Sets the bit
//to val atomically and returns its previous value.
//
//Unlocked in the interface, but the exclusive pair costs nothing here and is
//harmless, so it shares LBEqual's body.
//
//64-bit granularity, matching x86's BTS U64 [RBX], RCX: bit >> 6 picks the
//doubleword, bit & 63 the bit within it.
//
//LDAXR faults on an address that is not 8-byte aligned, and x86's BTS does not
//care, so the base's low three bits move into the bit index instead: an offset
//of n bytes is 8n bits.
				STP			X29, X30, [SP, -16]!
				MOV			X29, SP
				LDR			X1, [X29, 0x10]
				LDR			X2, [X29, 0x18]
				LDR			X3, [X29, 0x20]
				MOVZ		X4, 7
				AND			X5, X1, X4
				BIC			X1, X1, X4
				LSL			X5, X5, 3
				ADD			X2, X2, X5
				ASR			X4, X2, 6
				LSL			X4, X4, 3
				ADD			X1, X1, X4
				AND			X5, X2, 63
				MOVZ		X6, 1
				LSL			X6, X6, X5
@@lb_lp:
				LDAXR		X7, [X1]
				AND			X0, X7, X6
				ORR			X8, X7, X6
				BIC			X9, X7, X6
				CMP			X3, 0
				CSEL		X7, X9, X8, EQ
				STLXR		W10, X7, [X1]
				CBNZ		W10, @@lb_lp
				LSR			X0, X0, X5
				MOV			SP, X29
				LDP			X29, X30, [SP], 16
				ADD			SP, SP, 24
				RET			X30
