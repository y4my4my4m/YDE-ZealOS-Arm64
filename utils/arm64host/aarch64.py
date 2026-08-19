"""AArch64 instruction encoder.

Host-side reference for the ZealC AArch64 backend. Every form here is
validated against llvm-mc by difftest.py. The ZealC assembler (the AArch64
analogue of src/Compiler/Asm.ZC) mirrors this encoding, so this file is the
source of truth for the opcode words.

Registers: X0-X30 general 64-bit, W0-W30 32-bit views, SP/WSP (encodes 31 in
base+offset positions), XZR/WZR (encodes 31 elsewhere). AArch64 is fixed-width:
every instruction is one little-endian 32-bit word.
"""

XZR = 31
SP = 31


def reg(name):
    """X0..X30 -> 0..30, XZR/WZR -> 31, SP/WSP -> 31. Width ignored (caller picks sf)."""
    n = name.lower()
    if n in ("xzr", "wzr"):
        return 31
    if n in ("sp", "wsp"):
        return 31
    if n[0] in "xw" and n[1:].isdigit():
        v = int(n[1:])
        if 0 <= v <= 30:
            return v
    raise ValueError(f"bad register {name!r}")


def is64(name):
    n = name.lower()
    if n in ("sp", "xzr"):
        return True
    if n in ("wsp", "wzr"):
        return False
    return n[0] == "x"


def _w(x):
    return x & 0xFFFFFFFF


# --- Move wide immediate: sf|opc|100101|hw|imm16|Rd ------------------------
def _movw(base, rd, imm16, shift, sf):
    assert 0 <= imm16 <= 0xFFFF and shift in (0, 16, 32, 48)
    hw = shift // 16
    return _w(base | (sf << 31) | (hw << 21) | (imm16 << 5) | rd)


def movz(rd, imm16, shift=0, sf=1):
    return _movw(0x52800000, rd, imm16, shift, sf)


def movk(rd, imm16, shift=0, sf=1):
    return _movw(0x72800000, rd, imm16, shift, sf)


def movn(rd, imm16, shift=0, sf=1):
    return _movw(0x12800000, rd, imm16, shift, sf)


# --- Add/sub immediate: sf|op|S|100010|sh|imm12|Rn|Rd ----------------------
def _addsub_imm(op, S, rd, rn, imm12, sf, sh=0):
    assert 0 <= imm12 <= 0xFFF and sh in (0, 1)
    return _w((sf << 31) | (op << 30) | (S << 29) | 0x11000000 |
              (sh << 22) | (imm12 << 10) | (rn << 5) | rd)


def add_imm(rd, rn, imm12, sf=1, sh=0):
    return _addsub_imm(0, 0, rd, rn, imm12, sf, sh)


def adds_imm(rd, rn, imm12, sf=1, sh=0):
    return _addsub_imm(0, 1, rd, rn, imm12, sf, sh)


def sub_imm(rd, rn, imm12, sf=1, sh=0):
    return _addsub_imm(1, 0, rd, rn, imm12, sf, sh)


def subs_imm(rd, rn, imm12, sf=1, sh=0):
    return _addsub_imm(1, 1, rd, rn, imm12, sf, sh)


def cmp_imm(rn, imm12, sf=1, sh=0):
    return subs_imm(XZR, rn, imm12, sf, sh)


# --- Add/sub shifted register: sf|op|S|01011|shift|0|Rm|imm6|Rn|Rd ---------
def _addsub_reg(op, S, rd, rn, rm, sf, shift=0, imm6=0):
    return _w((sf << 31) | (op << 30) | (S << 29) | 0x0B000000 |
              (shift << 22) | (rm << 16) | (imm6 << 10) | (rn << 5) | rd)


def add_reg(rd, rn, rm, sf=1, shift=0, imm6=0):
    return _addsub_reg(0, 0, rd, rn, rm, sf, shift, imm6)


def adds_reg(rd, rn, rm, sf=1, shift=0, imm6=0):
    return _addsub_reg(0, 1, rd, rn, rm, sf, shift, imm6)


def sub_reg(rd, rn, rm, sf=1, shift=0, imm6=0):
    return _addsub_reg(1, 0, rd, rn, rm, sf, shift, imm6)


def subs_reg(rd, rn, rm, sf=1, shift=0, imm6=0):
    return _addsub_reg(1, 1, rd, rn, rm, sf, shift, imm6)


def cmp_reg(rn, rm, sf=1):
    return subs_reg(XZR, rn, rm, sf)


def neg(rd, rm, sf=1):
    return sub_reg(rd, XZR, rm, sf)


# --- Logical shifted register: sf|opc|01010|shift|N|Rm|imm6|Rn|Rd ----------
def _logic_reg(opc, N, rd, rn, rm, sf, shift=0, imm6=0):
    return _w((sf << 31) | (opc << 29) | 0x0A000000 | (shift << 22) |
              (N << 21) | (rm << 16) | (imm6 << 10) | (rn << 5) | rd)


def and_reg(rd, rn, rm, sf=1):
    return _logic_reg(0, 0, rd, rn, rm, sf)


def orr_reg(rd, rn, rm, sf=1):
    return _logic_reg(1, 0, rd, rn, rm, sf)


def eor_reg(rd, rn, rm, sf=1):
    return _logic_reg(2, 0, rd, rn, rm, sf)


def ands_reg(rd, rn, rm, sf=1):
    return _logic_reg(3, 0, rd, rn, rm, sf)


def mov_reg(rd, rm, sf=1):
    return orr_reg(rd, XZR, rm, sf)


def mvn(rd, rm, sf=1):
    return _logic_reg(1, 1, rd, XZR, rm, sf)


# --- Data processing (2/3 source) -----------------------------------------
def madd(rd, rn, rm, ra, sf=1):
    return _w((sf << 31) | 0x1B000000 | (rm << 16) | (ra << 10) | (rn << 5) | rd)


def msub(rd, rn, rm, ra, sf=1):
    return _w((sf << 31) | 0x1B008000 | (rm << 16) | (ra << 10) | (rn << 5) | rd)


def mul(rd, rn, rm, sf=1):
    return madd(rd, rn, rm, XZR, sf)


def sdiv(rd, rn, rm, sf=1):
    return _w((sf << 31) | 0x1AC00C00 | (rm << 16) | (rn << 5) | rd)


def udiv(rd, rn, rm, sf=1):
    return _w((sf << 31) | 0x1AC00800 | (rm << 16) | (rn << 5) | rd)


# --- Variable shift: sf|0|0|11010110|Rm|0010|op2|Rn|Rd --------------------
def _shift_reg(op2, rd, rn, rm, sf):
    return _w((sf << 31) | 0x1AC02000 | (rm << 16) | (op2 << 10) | (rn << 5) | rd)


def lslv(rd, rn, rm, sf=1):
    return _shift_reg(0, rd, rn, rm, sf)


def lsrv(rd, rn, rm, sf=1):
    return _shift_reg(1, rd, rn, rm, sf)


def asrv(rd, rn, rm, sf=1):
    return _shift_reg(2, rd, rn, rm, sf)


# --- Bitfield (immediate shifts via UBFM/SBFM): sf|opc|100110|N|immr|imms|Rn|Rd
def _bfm(opc, rd, rn, immr, imms, sf):
    N = sf
    return _w((sf << 31) | (opc << 29) | 0x13000000 | (N << 22) |
              (immr << 16) | (imms << 10) | (rn << 5) | rd)


def lsl_imm(rd, rn, sh, sf=1):
    w = 64 if sf else 32
    return _bfm(2, rd, rn, (-sh) % w, (w - 1 - sh), sf)  # UBFM


def lsr_imm(rd, rn, sh, sf=1):
    w = 64 if sf else 32
    return _bfm(2, rd, rn, sh, w - 1, sf)  # UBFM


def asr_imm(rd, rn, sh, sf=1):
    w = 64 if sf else 32
    return _bfm(0, rd, rn, sh, w - 1, sf)  # SBFM


# --- Conditional select / set ---------------------------------------------
_COND = {"eq": 0, "ne": 1, "cs": 2, "hs": 2, "cc": 3, "lo": 3, "mi": 4,
         "pl": 5, "vs": 6, "vc": 7, "hi": 8, "ls": 9, "ge": 10, "lt": 11,
         "gt": 12, "le": 13, "al": 14}


def csel(rd, rn, rm, cond, sf=1):
    c = _COND[cond]
    return _w((sf << 31) | 0x1A800000 | (rm << 16) | (c << 12) | (rn << 5) | rd)


def cset(rd, cond, sf=1):
    # CSINC Rd, XZR, XZR, invert(cond)
    c = _COND[cond] ^ 1
    return _w((sf << 31) | 0x1A800400 | (XZR << 16) | (c << 12) | (XZR << 5) | rd)


# --- Load/store unsigned-offset: size|111|V|01|opc|imm12|Rn|Rt -------------
_LS_SIZE = {1: 0, 2: 1, 4: 2, 8: 3}  # bytes -> size field


def _ldst_uimm(size_bytes, opc, rt, rn, off):
    sz = _LS_SIZE[size_bytes]
    imm12 = off // size_bytes
    assert off % size_bytes == 0 and 0 <= imm12 <= 0xFFF
    return _w((sz << 30) | 0x39000000 | (opc << 22) | (imm12 << 10) | (rn << 5) | rt)


def str_(rt, rn, off=0, sz=8):
    return _ldst_uimm(sz, 0, rt, rn, off)


def ldr(rt, rn, off=0, sz=8):
    return _ldst_uimm(sz, 1, rt, rn, off)


def ldrsw(rt, rn, off=0):
    return _ldst_uimm(4, 2, rt, rn, off)


# --- Load/store unscaled signed offset: size|111|V|00|opc|0|imm9|00|Rn|Rt ---
# ZealC locals sit at negative displacements from the frame pointer, which the
# scaled unsigned form cannot encode.

def _ldst_unscaled(size_bytes, opc, rt, rn, imm9, v=0):
    sz = _LS_SIZE[size_bytes]
    base = 0x3C000000 if v else 0x38000000
    assert -256 <= imm9 <= 255
    return _w((sz << 30) | base | (opc << 22) | ((imm9 & 0x1FF) << 12) |
              (rn << 5) | rt)


def ldur(rt, rn, imm9, sz=8):
    return _ldst_unscaled(sz, 1, rt, rn, imm9)


def stur(rt, rn, imm9, sz=8):
    return _ldst_unscaled(sz, 0, rt, rn, imm9)


def ldurs(rt, rn, imm9, sz=1):
    return _ldst_unscaled(sz, 2, rt, rn, imm9)


def ldur_fp(vt, rn, imm9, sz=8):
    return _ldst_unscaled(sz, 1, vt, rn, imm9, v=1)


def stur_fp(vt, rn, imm9, sz=8):
    return _ldst_unscaled(sz, 0, vt, rn, imm9, v=1)


# --- Load/store pair signed offset: opc|101|V|010|L|imm7|Rt2|Rn|Rt ---------
def _ldstp(L, rt, rt2, rn, off):
    imm7 = (off // 8) & 0x7F
    return _w(0xA8000000 | (0x2 << 23) | (L << 22) | (imm7 << 15) |
              (rt2 << 10) | (rn << 5) | rt)


def stp(rt, rt2, rn, off=0):
    return _ldstp(0, rt, rt2, rn, off)


def ldp(rt, rt2, rn, off=0):
    return _ldstp(1, rt, rt2, rn, off)


# --- Branches --------------------------------------------------------------
def b(off):
    imm26 = (off >> 2) & 0x3FFFFFF
    return _w(0x14000000 | imm26)


def bl(off):
    imm26 = (off >> 2) & 0x3FFFFFF
    return _w(0x94000000 | imm26)


def b_cond(cond, off):
    imm19 = (off >> 2) & 0x7FFFF
    return _w(0x54000000 | (imm19 << 5) | _COND[cond])


def cbz(rt, off, sf=1):
    imm19 = (off >> 2) & 0x7FFFF
    return _w((sf << 31) | 0x34000000 | (imm19 << 5) | rt)


def cbnz(rt, off, sf=1):
    imm19 = (off >> 2) & 0x7FFFF
    return _w((sf << 31) | 0x35000000 | (imm19 << 5) | rt)


def ret(rn=30):
    return _w(0xD65F0000 | (rn << 5))


def br(rn):
    return _w(0xD61F0000 | (rn << 5))


def blr(rn):
    return _w(0xD63F0000 | (rn << 5))


# --- PC-relative address: op|immlo|10000|immhi|Rd --------------------------
def adr(rd, off):
    lo = off & 3
    hi = (off >> 2) & 0x7FFFF
    return _w(0x10000000 | (lo << 29) | (hi << 5) | rd)


def adrp(rd, page_off):
    v = page_off >> 12
    lo = v & 3
    hi = (v >> 2) & 0x7FFFF
    return _w(0x90000000 | (lo << 29) | (hi << 5) | rd)


# --- System register move + barriers --------------------------------------
def _sysreg(o0, op1, crn, crm, op2):
    return (o0 << 14) | (op1 << 11) | (crn << 7) | (crm << 3) | op2


# op0 in encoding is o0+2; MRS/MSR take (o0=op0-2).
SYSREGS = {
    "tpidr_el1": _sysreg(1, 0, 13, 0, 4),
    "tpidr_el0": _sysreg(1, 3, 13, 0, 2),
    "cntvct_el0": _sysreg(1, 3, 14, 0, 2),
    "vbar_el1": _sysreg(1, 0, 12, 0, 0),
    "ttbr0_el1": _sysreg(1, 0, 2, 0, 0),
    "ttbr1_el1": _sysreg(1, 0, 2, 0, 1),
    "sctlr_el1": _sysreg(1, 0, 1, 0, 0),
    "tcr_el1": _sysreg(1, 0, 2, 0, 2),
    "mair_el1": _sysreg(1, 0, 10, 2, 0),
    "daif": _sysreg(1, 3, 4, 2, 1),
    "esr_el1": _sysreg(1, 0, 5, 2, 0),
    "far_el1": _sysreg(1, 0, 6, 0, 0),
    "elr_el1": _sysreg(1, 0, 4, 0, 1),
    "spsr_el1": _sysreg(1, 0, 4, 0, 0),
    "sp_el0": _sysreg(1, 0, 4, 1, 0),
    "currentel": _sysreg(1, 0, 4, 2, 2),
    "mpidr_el1": _sysreg(1, 0, 0, 0, 5),
    "contextidr_el1": _sysreg(1, 0, 13, 0, 1),
    # Cache line widths for the JIT icache maintenance loop come from CTR_EL0;
    # IminLine and DminLine can differ, so both are read rather than assumed.
    "ctr_el0": _sysreg(1, 3, 0, 0, 1),
    "cntfrq_el0": _sysreg(1, 3, 14, 0, 0),
    "cntv_ctl_el0": _sysreg(1, 3, 14, 3, 1),
    "cntv_cval_el0": _sysreg(1, 3, 14, 3, 2),
    "cntv_tval_el0": _sysreg(1, 3, 14, 3, 0),
    "id_aa64isar0_el1": _sysreg(1, 0, 0, 6, 0),
    "hcr_el2": _sysreg(1, 4, 1, 1, 0),
    "sctlr_el2": _sysreg(1, 4, 1, 0, 0),
    "vbar_el2": _sysreg(1, 4, 12, 0, 0),
    "esr_el2": _sysreg(1, 4, 5, 2, 0),
    "elr_el2": _sysreg(1, 4, 4, 0, 1),
    "spsr_el2": _sysreg(1, 4, 4, 0, 0),
}


def mrs(rt, sysname):
    s = SYSREGS[sysname.lower()]
    return _w(0xD5300000 | (s << 5) | rt)


def msr(sysname, rt):
    s = SYSREGS[sysname.lower()]
    return _w(0xD5100000 | (s << 5) | rt)


def nop():
    return 0xD503201F


def _barrier(op, crm):
    return _w(0xD503309F | (op << 5) | (crm << 8))


def dmb(crm=0xF):
    return _barrier(1, crm)  # DMB, opc2=1


def dsb(crm=0xF):
    return _barrier(0, crm)


def isb():
    return 0xD5033FDF


# --- Byte reverse: sf|1|0|11010110|00000|0000|opc|Rn|Rd -------------------
def rev(rd, rn, sf=1):
    return _w((sf << 31) | 0x5AC00800 | (sf << 10) | (rn << 5) | rd)


def rev16(rd, rn, sf=1):
    return _w((sf << 31) | 0x5AC00400 | (rn << 5) | rd)


def clz(rd, rn, sf=1):
    return _w((sf << 31) | 0x5AC01000 | (rn << 5) | rd)


def rbit(rd, rn, sf=1):
    return _w((sf << 31) | 0x5AC00000 | (rn << 5) | rd)


# --- Logical immediate ----------------------------------------------------
# The N:immr:imms encoding names a rotated run of ones replicated across the
# register. Rather than reimplement the forward search, decode all 2*64*64
# encodings once and invert the map; the decode direction is short and matches
# the ARM pseudocode (DecodeBitMasks) directly.

def _decode_logical(N, immr, imms, width):
    x = (N << 6) | (~imms & 0x3F)
    if x == 0:
        return None
    ln = x.bit_length() - 1
    if ln < 1:
        return None
    size = 1 << ln
    if size > width:
        return None
    R = immr
    S = imms & (size - 1)
    if R >= size or S == size - 1:
        return None
    pattern = (1 << (S + 1)) - 1
    if R:
        pattern = ((pattern >> R) | (pattern << (size - R))) & ((1 << size) - 1)
    val = 0
    for i in range(0, width, size):
        val |= pattern << i
    return val & ((1 << width) - 1)


def _build_logical_table(width):
    t = {}
    for N in (0, 1):
        if N and width == 32:
            continue
        for imms in range(64):
            for immr in range(64):
                v = _decode_logical(N, immr, imms, width)
                if v is None or v == 0 or v == (1 << width) - 1:
                    continue
                t.setdefault(v, (N, immr, imms))
    return t


_LOGICAL64 = _build_logical_table(64)
_LOGICAL32 = _build_logical_table(32)


def logical_imm(value, sf=1):
    """(N, immr, imms) for a logical immediate, or None if not encodable."""
    width = 64 if sf else 32
    t = _LOGICAL64 if sf else _LOGICAL32
    return t.get(value & ((1 << width) - 1))


def _logic_imm(opc, rd, rn, value, sf):
    enc = logical_imm(value, sf)
    if enc is None:
        raise ValueError(f"0x{value:x} is not a valid logical immediate")
    N, immr, imms = enc
    return _w((sf << 31) | (opc << 29) | 0x12000000 |
              (N << 22) | (immr << 16) | (imms << 10) | (rn << 5) | rd)


def and_imm(rd, rn, value, sf=1):
    return _logic_imm(0, rd, rn, value, sf)


def orr_imm(rd, rn, value, sf=1):
    return _logic_imm(1, rd, rn, value, sf)


def eor_imm(rd, rn, value, sf=1):
    return _logic_imm(2, rd, rn, value, sf)


def ands_imm(rd, rn, value, sf=1):
    return _logic_imm(3, rd, rn, value, sf)


# --- Load/store register offset: size|111|V|00|opc|1|Rm|option|S|10|Rn|Rt --
_EXT_OPTION = {"uxtw": 2, "lsl": 3, "sxtw": 6, "sxtx": 7}


def _ldst_reg(size_bytes, opc, rt, rn, rm, option="lsl", shift=0):
    sz = _LS_SIZE[size_bytes]
    S = 1 if shift else 0
    opt = _EXT_OPTION[option]
    return _w((sz << 30) | 0x38200800 | (opc << 22) | (rm << 16) |
              (opt << 13) | (S << 12) | (rn << 5) | rt)


def ldr_reg(rt, rn, rm, sz=8, option="lsl", shift=0):
    return _ldst_reg(sz, 1, rt, rn, rm, option, shift)


def str_reg(rt, rn, rm, sz=8, option="lsl", shift=0):
    return _ldst_reg(sz, 0, rt, rn, rm, option, shift)


# --- Load/store pre/post-index: size|111|V|00|opc|0|imm9|idx|Rn|Rt ---------
def _ldst_idx(size_bytes, opc, rt, rn, imm9, post):
    sz = _LS_SIZE[size_bytes]
    idx = 1 if post else 3
    return _w((sz << 30) | 0x38000000 | (opc << 22) | ((imm9 & 0x1FF) << 12) |
              (idx << 10) | (rn << 5) | rt)


def ldr_pre(rt, rn, imm9, sz=8):
    return _ldst_idx(sz, 1, rt, rn, imm9, False)


def ldr_post(rt, rn, imm9, sz=8):
    return _ldst_idx(sz, 1, rt, rn, imm9, True)


def str_pre(rt, rn, imm9, sz=8):
    return _ldst_idx(sz, 0, rt, rn, imm9, False)


def str_post(rt, rn, imm9, sz=8):
    return _ldst_idx(sz, 0, rt, rn, imm9, True)


# --- Load/store pair pre/post-index ---------------------------------------
def _ldstp_idx(L, rt, rt2, rn, off, post):
    imm7 = (off // 8) & 0x7F
    base = 0xA8800000 if post else 0xA9800000
    return _w(base | (L << 22) | (imm7 << 15) | (rt2 << 10) | (rn << 5) | rt)


def stp_pre(rt, rt2, rn, off):
    return _ldstp_idx(0, rt, rt2, rn, off, False)


def ldp_post(rt, rt2, rn, off):
    return _ldstp_idx(1, rt, rt2, rn, off, True)


# --- PC-relative literal load: opc|011|V|00|imm19|Rt -----------------------
# The backend materialises 64-bit addresses through a literal pool so the
# existing byte-patching relocations keep working; this is that load.

def ldr_lit(rt, off, sf=1):
    imm19 = (off >> 2) & 0x7FFFF
    return _w((sf << 30) | 0x18000000 | (imm19 << 5) | rt)


# --- Exclusives and LSE atomics -------------------------------------------
def ldxr(rt, rn, sz=8):
    sz_f = _LS_SIZE[sz]
    return _w((sz_f << 30) | 0x085F7C00 | (rn << 5) | rt)


def stxr(rs, rt, rn, sz=8):
    sz_f = _LS_SIZE[sz]
    return _w((sz_f << 30) | 0x08007C00 | (rs << 16) | (rn << 5) | rt)


def ldaxr(rt, rn, sz=8):
    sz_f = _LS_SIZE[sz]
    return _w((sz_f << 30) | 0x085FFC00 | (rn << 5) | rt)


def stlxr(rs, rt, rn, sz=8):
    sz_f = _LS_SIZE[sz]
    return _w((sz_f << 30) | 0x0800FC00 | (rs << 16) | (rn << 5) | rt)


# --- BIC, CCMP, NEON popcount helpers, LSE atomics ------------------------

def bic(rd, rn, rm, sf=1):
    """AND with the inverted Rm: logical shifted register with N=1."""
    return _logic_reg(0, 1, rd, rn, rm, sf)


def ccmp_reg(rn, rm, nzcv, cond, sf=1):
    return _w((sf << 31) | 0x7A400000 | (rm << 16) | (_COND[cond] << 12) |
              (rn << 5) | (nzcv & 0xF))


def ccmp_imm(rn, imm5, nzcv, cond, sf=1):
    return _w((sf << 31) | 0x7A400800 | ((imm5 & 0x1F) << 16) |
              (_COND[cond] << 12) | (rn << 5) | (nzcv & 0xF))


def cnt_8b(vd, vn):
    """CNT Vd.8B, Vn.8B. A64 has no scalar popcount."""
    return _w(0x0E205800 | (vn << 5) | vd)


def addv_b(vd, vn):
    """ADDV Bd, Vn.8B, the horizontal sum that completes a popcount."""
    return _w(0x0E31B800 | (vn << 5) | vd)


# LSE read-modify-write, acquire-release. Replaces the LOCK-prefixed BTS/BTR/BTC.
def _lse(opc, rs, rt, rn, sz):
    sz_f = _LS_SIZE[sz]
    return _w((sz_f << 30) | 0x38E00000 | (opc << 12) | (rs << 16) |
              (rn << 5) | rt)


def ldsetal(rs, rt, rn, sz=8):
    return _lse(3, rs, rt, rn, sz)


def ldclral(rs, rt, rn, sz=8):
    return _lse(1, rs, rt, rn, sz)


def ldeoral(rs, rt, rn, sz=8):
    return _lse(2, rs, rt, rn, sz)


# --- Conditional select variants ------------------------------------------
def csinc(rd, rn, rm, cond, sf=1):
    return _w((sf << 31) | 0x1A800400 | (rm << 16) | (_COND[cond] << 12) |
              (rn << 5) | rd)


def csinv(rd, rn, rm, cond, sf=1):
    return _w((sf << 31) | 0x5A800000 | (rm << 16) | (_COND[cond] << 12) |
              (rn << 5) | rd)


def csneg(rd, rn, rm, cond, sf=1):
    return _w((sf << 31) | 0x5A800400 | (rm << 16) | (_COND[cond] << 12) |
              (rn << 5) | rd)


# --- Test-bit branches: b5|011011|op|b40|imm14|Rt --------------------------
def tbz(rt, bit, off):
    b5 = (bit >> 5) & 1
    b40 = bit & 0x1F
    imm14 = (off >> 2) & 0x3FFF
    return _w((b5 << 31) | 0x36000000 | (b40 << 19) | (imm14 << 5) | rt)


def tbnz(rt, bit, off):
    b5 = (bit >> 5) & 1
    b40 = bit & 0x1F
    imm14 = (off >> 2) & 0x3FFF
    return _w((b5 << 31) | 0x37000000 | (b40 << 19) | (imm14 << 5) | rt)


# --- Hints, barriers, cache and TLB maintenance ---------------------------
def wfi():
    return 0xD503207F


def wfe():
    return 0xD503205F


def sev():
    return 0xD503209F


def brk(imm16):
    return _w(0xD4200000 | ((imm16 & 0xFFFF) << 5))


def _sys(op1, crn, crm, op2, rt=31):
    return _w(0xD5080000 | (op1 << 16) | (crn << 12) | (crm << 8) |
              (op2 << 5) | rt)


# Cache maintenance. The JIT path needs DC CVAU + IC IVAU around emitted code
# because AArch64 instruction caches are not coherent with the data side.
def dc_cvau(rt):
    return _sys(3, 7, 11, 1, rt)


def dc_civac(rt):
    return _sys(3, 7, 14, 1, rt)


def dc_ivac(rt):
    return _sys(0, 7, 6, 1, rt)


def ic_ivau(rt):
    return _sys(3, 7, 5, 1, rt)


def ic_iallu():
    return _sys(0, 7, 5, 0)


def tlbi_vmalle1():
    return _sys(0, 8, 7, 0)


def tlbi_vmalle1is():
    return _sys(0, 8, 3, 0)


def tlbi_vaae1is(rt):
    return _sys(0, 8, 3, 3, rt)


# --- DAIF immediate mask set/clear ----------------------------------------
# Replaces x86 CLI/STI. DAIFSet uses op1=3, CRm=imm4, op2=6; DAIFClr op2=7.
def msr_daifset(imm4):
    return _w(0xD503401F | ((imm4 & 0xF) << 8) | (6 << 5))


def msr_daifclr(imm4):
    return _w(0xD503401F | ((imm4 & 0xF) << 8) | (7 << 5))


# --- Scalar floating point -------------------------------------------------
# ftype: 0 = single, 1 = double.
def _fp_ds(base, rd, rn, rm, ftype):
    return _w(base | (ftype << 22) | (rm << 16) | (rn << 5) | rd)


def fadd(rd, rn, rm, ftype=1):
    return _fp_ds(0x1E202800, rd, rn, rm, ftype)


def fsub(rd, rn, rm, ftype=1):
    return _fp_ds(0x1E203800, rd, rn, rm, ftype)


def fmul(rd, rn, rm, ftype=1):
    return _fp_ds(0x1E200800, rd, rn, rm, ftype)


def fdiv(rd, rn, rm, ftype=1):
    return _fp_ds(0x1E201800, rd, rn, rm, ftype)


def fcmp(rn, rm, ftype=1):
    return _w(0x1E202000 | (ftype << 22) | (rm << 16) | (rn << 5))


def fneg(rd, rn, ftype=1):
    return _w(0x1E214000 | (ftype << 22) | (rn << 5) | rd)


def fsqrt(rd, rn, ftype=1):
    return _w(0x1E21C000 | (ftype << 22) | (rn << 5) | rd)


def fmov_reg(rd, rn, ftype=1):
    return _w(0x1E204000 | (ftype << 22) | (rn << 5) | rd)


def fmov_to_gpr(rd, vn, ftype=1):
    # FMOV Xd, Dn
    return _w(0x9E660000 | (vn << 5) | rd)


def fmov_from_gpr(vd, rn, ftype=1):
    # FMOV Dd, Xn
    return _w(0x9E670000 | (rn << 5) | vd)


def scvtf(vd, rn, ftype=1, sf=1):
    return _w((sf << 31) | 0x1E220000 | (ftype << 22) | (rn << 5) | vd)


def fcvtzs(rd, vn, ftype=1, sf=1):
    return _w((sf << 31) | 0x1E380000 | (ftype << 22) | (vn << 5) | rd)


def ldr_fp(vt, rn, off=0, sz=8):
    sz_f = _LS_SIZE[sz]
    imm12 = off // sz
    return _w((sz_f << 30) | 0x3D400000 | (imm12 << 10) | (rn << 5) | vt)


def str_fp(vt, rn, off=0, sz=8):
    sz_f = _LS_SIZE[sz]
    imm12 = off // sz
    return _w((sz_f << 30) | 0x3D000000 | (imm12 << 10) | (rn << 5) | vt)
