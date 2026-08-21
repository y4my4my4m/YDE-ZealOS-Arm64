//U0 Yield() -- Sched.ZC:289. Returns at once.
//
//The x86 version drops into the scheduler, picks the next task and switches to
//it. Nothing here does: there is one task, no timer arms a heartbeat (see
//impl/zcfun/KInterruptsA64.LapicTimerInit.ZC) and no context switch is written,
//so yielding has nowhere to go.
//
//That makes Sleep and SleepUntil return immediately rather than wait -- they
//set wake_jiffy and Yield once, so nothing spins -- and turns the
//"while (LBts(&sema, 0)) Yield;" spin locks into a busy loop that only
//terminates because a single task never contends for them.
				RET			X30
