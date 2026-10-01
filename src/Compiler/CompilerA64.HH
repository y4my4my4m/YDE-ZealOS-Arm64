#help_index "Compiler/AArch64"
//AArch64 register model.  Numbers are the architectural register field values
//used by every Rd/Rn/Rm/Rt slot: x0-x30 are 0-30, 31 decodes as SP in
//base+offset positions and XZR everywhere else.  Mirrors reg() in
//utils/arm64host/aarch64.py.

#define REGA64_X0		0
#define REGA64_X1		1
#define REGA64_X2		2
#define REGA64_X3		3
#define REGA64_X4		4
#define REGA64_X5		5
#define REGA64_X6		6
#define REGA64_X7		7
#define REGA64_X8		8
#define REGA64_X9		9
#define REGA64_X10		10
#define REGA64_X11		11
#define REGA64_X12		12
#define REGA64_X13		13
#define REGA64_X14		14
#define REGA64_X15		15
#define REGA64_X16		16
#define REGA64_X17		17
#define REGA64_X18		18
#define REGA64_X19		19
#define REGA64_X20		20
#define REGA64_X21		21
#define REGA64_X22		22
#define REGA64_X23		23
#define REGA64_X24		24
#define REGA64_X25		25
#define REGA64_X26		26
#define REGA64_X27		27
#define REGA64_X28		28
#define REGA64_X29		29
#define REGA64_X30		30
#define REGA64_SP		31
#define REGA64_XZR		31

#define REGA64_REGS_NUM 31 //x0-x30.  31 is SP or XZR by position and is never allocated.

//Roles.  The trailing name is the x86 register whose place in the code
//generator each one takes.
#define REGA64_RES			REGA64_X0	//RAX. Return value, integer and F64 bit pattern.
#define REGA64_RES2			REGA64_X8	//R8. Second IC linkage register.
#define REGA64_TMP			REGA64_X9	//R9. Stack machine temporary.
#define REGA64_LIT			REGA64_X16	//IP0. PC-relative literal pool loads.
#define REGA64_IND			REGA64_X17	//IP1. Indirect and cross-module call target.
#define REGA64_PLATFORM 	REGA64_X18	//AAPCS64 platform register. Unused.
#define REGA64_FP			REGA64_X29	//RBP. SF_RBP/SF_RIP/SF_ARGn are offsets off x29.
#define REGA64_LR			REGA64_X30	//Return address. A64 has no push/pop form for it.
#define REGA64_STACK		REGA64_SP	//RSP.

//Register classes.  Bit n is register xn.  The six masks partition x0-x30.
#define REGGA64_CLOBBERED			0x0003FDCF	//x0-x3, x6-x8, x10-x17
//x4 and x5 are held out: the shared passes build frame-relative operands naming
//REG_RSP and REG_RBP, which are 4 and 5, and A64Reg turns those into SP and x29.
//Allocating them would put two different values in one register.
#define REGGA64_STACK_TMP			0x00000200	//x9
//x27 and x28 are reserved, not allocated: CExcept has eight callee-saved slots
//and _SAVE_EXCEPT_REGS fills them from x19-x26, so anything the allocator put in
//x27 or x28 is lost when an exception unwinds. Widening CExcept would change a
//structure the x86 build shares.
#define REGGA64_RESERVED			0x18040000	//x18, x27, x28
#define REGGA64_LOCAL_VARS			0x07F80000	//x19-x26
#define REGGA64_LOCAL_NON_PTR_VARS	0x00000000
#define REGGA64_SAVED				0x60000000	//x29, x30

//x86 splits register variables in two because R12 needs a SIB byte and R13 a
//disp8 in ModRM.  Every A64 base register encodes identically, so the
//non-pointer class is empty and the eight preservable GPRs take pointers.

//x86 folds REGG_SAVED into REGG_CLOBBERED so the interrupt prologue pushes
//RBP.  A64 keeps them disjoint: the frame setup already does
//STP x29,x30,[sp,#-16]!.

//x9 is bit 9 so Bsf(REGG_STACK_TMP) and the OptPass6 assert hold on both
//targets.
#assert REGGA64_STACK_TMP == REGG_STACK_TMP
#assert (REGGA64_CLOBBERED | REGGA64_STACK_TMP | REGGA64_RESERVED | REGGA64_LOCAL_VARS | REGGA64_LOCAL_NON_PTR_VARS | REGGA64_SAVED) == 0x7FFFFFFF
#assert (REGGA64_CLOBBERED & REGGA64_LOCAL_VARS) == 0
#assert (REGGA64_LOCAL_VARS & REGGA64_SAVED) == 0

//CHashFun.used_reg_mask and .clobbered_reg_mask are U32, and Bt()/Bts() index
//bits from the field address: bit 32 lands in CHashFun.exe_addr.  Every
//allocatable register number must stay below 32.
#assert REGA64_REGS_NUM <= 31
#assert REGA64_REGS_NUM < REG_NONE

//Sizes COptReg reg_offsets[] and the register variable maps for either target.
#define REG_MAX_REGS_NUM	32
#assert REG_REGS_NUM <= REG_MAX_REGS_NUM
#assert REGA64_REGS_NUM <= REG_MAX_REGS_NUM

//SIMD/FP file.  Register number is the index, v0-v31.  These masks are never
//stored in CHashFun.used_reg_mask; bits 0-30 there are the GPRs and the field
//is U32.  v0-v7 are the ZealC F64 stack machine, one slot per x87 ST0-ST7,
//which is what the 3-bit ICf_DONT_PUSH_FLOAT0 and ICf_DONT_POP_FLOAT0 fields
//already encode.  No allocator, so no mask to track.
#define VREGA64_REGS_NUM		32
#define VREGA64_FLT_STACK_NUM	8
#define VREGGA64_FLT_STACK		0x000000FF	//v0-v7
#define VREGGA64_SAVED			0x0000FF00	//v8-v15, low 64 bits only per AAPCS64
#define VREGGA64_CLOBBERED		0xFFFF00FF	//v0-v7, v16-v31
#assert VREGA64_FLT_STACK_NUM == 8
#assert (VREGGA64_FLT_STACK | VREGGA64_SAVED | VREGGA64_CLOBBERED) == 0xFFFFFFFF

//Per compilation unit target description.  #exe blocks JIT on the host during
//an A64 cross compile, so the passes read this through a pointer that
//COCCompile sets from cc->flags & CCF_EXE_BLK, never a global constant.
public class CRegModel
{
	I64  regs_num,
		 clobbered_mask,
		 saved_mask,
		 stack_tmp_mask,
		 reg_vars_mask,
		 non_ptr_vars_mask,
		 num_reg_vars,
		 num_non_ptr_vars,
		 res_reg,		//IC result and return value
		 res_reg2,		//second IC linkage register
		 stack_tmp_reg, //Bsf(stack_tmp_mask)
		 frame_reg, 	//SF_* offsets are relative to this
		 stack_reg;
	U8	*to_reg_vars_map,
		*non_ptr_vars_map,
		*pin_map,		//ST_U64_REGS index -> target register number
		*regs_dname;	//DefineList name for %Z display and native pin names
};


//Condition codes, as encoded in the cond field of B.cond, CSEL, CCMP.
#define A64C_EQ 	0
#define A64C_NE 	1
#define A64C_CS 	2	//unsigned >=, also HS
#define A64C_CC 	3	//unsigned <,  also LO
#define A64C_MI 	4
#define A64C_PL 	5
#define A64C_VS 	6
#define A64C_VC 	7
#define A64C_HI 	8	//unsigned >
#define A64C_LS 	9	//unsigned <=
#define A64C_GE 	10
#define A64C_LT 	11
#define A64C_GT 	12
#define A64C_LE 	13
#define A64C_AL 	14

//Aliases the ARM manual also uses; the arms reference both spellings.
#define A64C_HS 	A64C_CS
#define A64C_LO 	A64C_CC

#help_index ""
