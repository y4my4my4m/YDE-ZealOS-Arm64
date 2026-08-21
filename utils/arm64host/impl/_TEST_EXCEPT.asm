//Restore the frame and register variables saved by SaveExceptRegs, then enter
//the catch handler. Counterpart of _TEST_EXCEPT in KExcept.ZC:4.
//
//No frame: this never returns, it jumps to handler_catch. Fs is TPIDR_EL1.
//x27 and x28 are not restored because CExcept has nowhere to keep them; see
//impl/_SAVE_EXCEPT_REGS.asm.
				MRS			X0, TPIDR_EL1
				LDR			X0, [X0, CTask.last_except]
				LDR			X29, [X0, CExcept.rbp]
				LDR			X19, [X0, CExcept.rsi]
				LDR			X20, [X0, CExcept.rdi]
				LDR			X21, [X0, CExcept.r10]
				LDR			X22, [X0, CExcept.r11]
				LDR			X23, [X0, CExcept.r12]
				LDR			X24, [X0, CExcept.r13]
				LDR			X25, [X0, CExcept.r14]
				LDR			X26, [X0, CExcept.r15]
				LDR			X1, [X0, CExcept.rflags]
				MSR			NZCV, X1
				LDR			X1, [X0, CExcept.handler_catch]
				BR			X1
