//Unwind to the try frame and enter handler_untry. Counterpart of _TAKE_EXCEPT
//in KExcept.ZC:20. Never returns, so no frame of its own.
				MRS			X0, TPIDR_EL1
				LDR			X0, [X0, CTask.last_except]
				LDR			X1, [X0, CExcept.rsp]
				MOV			SP, X1
				LDR			X1, [X0, CExcept.handler_untry]
				BR			X1
