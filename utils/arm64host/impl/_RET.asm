//x86's _RET is a bare RET used as a marker address (KDebug compares a task's
//rip against it to spot a task sitting at a bare return). AArch64 keeps the
//marker: return through the link register.
			RET			X30
