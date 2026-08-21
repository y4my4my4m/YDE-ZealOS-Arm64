//F64 Log10(F64 d) -- KernelB.HH:104. Returns 0.0 regardless of d.
//
//A placeholder, like _POW10. AArch64 has no logarithm instruction, so a real
//one is a polynomial and its own piece of work. StrPrintJoin uses this only to
//pick the decimal exponent for %f -- n = Floor(Log10(d)) -- so float output
//carries the wrong exponent until it lands. The digit loops are bounded by the
//requested precision, so zero does not spin them.
//
//ZealC carries an F64 in the integer return register as its raw bits, and 0.0
//is all zeroes.
				MOVZ		X0, 0
				ADD			SP, SP, 8
				RET			X30
