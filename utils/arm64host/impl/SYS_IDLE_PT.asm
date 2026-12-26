//An idle core's RIP, for FunSeg and Profiler. A64SchedNext waits on WFI itself,
//so nothing runs this.
@@ip05:			WFI
				B			@@ip05
