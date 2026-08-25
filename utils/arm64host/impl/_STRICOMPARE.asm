//I64 StrICompare(U8 *st1, U8 *st2) -- StrA.ZC:315.
//
//A tail branch, not a call: ZealC passes on the stack and the callee pops, so
//A64StrICompare's prologue finds this frame's arguments exactly where its own
//caller would have left them, and its return goes to x30, which is still the
//original caller. Same shape for the four below.
				B			A64StrICompare
