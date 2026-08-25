//I64 LXchgI64(I64 *dst, I64 d) -- KernelB.HH:218. Leaf; see
//_BIT_FIELD_OR_U32.asm.
//
//x86 makes this one bus-locked XCHG. There is no single-instruction swap
//without FEAT_LSE, which cortex-a72 does not have, and the exclusive monitor
//pair would need a retry loop. This port runs one core and its only interrupt
//handler advances jiffies, so masking interrupts across the load and the store
//is enough to make the pair indivisible. It stops being enough the day a second
//core runs, and then LDXR/STXR is the answer. Same for the three below.
				MRS			X3, DAIF
				DAIFSET		2
				LDR			X1, [SP]			//dst
				LDR			X2, [SP, 8]			//d
				LDR			X0, [X1]
				STR			X2, [X1]
				MSR			DAIF, X3
				ADD			SP, SP, 16
				RET			X30
