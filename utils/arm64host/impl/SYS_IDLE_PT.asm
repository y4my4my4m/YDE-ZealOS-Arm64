//Sched.ZC:208. On x86 this is the address the idle task resumes at once its
//HLT takes an interrupt, and FunSeg.ZC:143 and Profiler.ZC:19 compare a task's
//RIP against it to name a core as idle.
//
//A64SchedNext never picks a task flagged TASKf_IDLE and waits on WFI itself, so
//nothing branches here. The label still has to exist for those two comparisons,
//and a stray arrival waits rather than running off the end of the block.
@@ip05:			WFI
				B			@@ip05
