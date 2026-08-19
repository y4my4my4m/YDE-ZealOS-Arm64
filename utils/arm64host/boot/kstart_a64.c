// KStartA64 prototype: MMU takeover and exception vectors under Limine.
//
// Reference artifact for the ZealC KStartA64 that replaces KStart16/32/64.
// It proves the two things the x86 path gets for free and AArch64 does not:
//
//  1. Limine enters at EL1 with the MMU and both caches ALREADY ON (measured:
//     SCTLR_EL1 = 0x30d0199d), so the kernel cannot "enable paging" the way
//     SYS_INIT_PAGE_TABLES / SYS_ENTER_LONG_MODE do. It must build its own
//     translation tables and take over a running MMU.
//  2. The 256-entry IDT becomes a 16-entry vector table at VBAR_EL1.
//
// Limine's TTBR0 is already T0SZ=16 (48-bit VA) with a 4KB granule
// (TCR_EL1 = 0x4a5102510), which is what YDE wants, so TCR is left alone and
// only TTBR0_EL1 is swapped. TTBR1 keeps mapping this code while the switch
// happens.

#include <stdint.h>
#include <stddef.h>
#include <limine.h>

__attribute__((used, section(".limine_requests_start")))
static volatile uint64_t reqs_start[] = LIMINE_REQUESTS_START_MARKER;

__attribute__((used, section(".limine_requests_end")))
static volatile uint64_t reqs_end[] = LIMINE_REQUESTS_END_MARKER;

__attribute__((used, section(".limine_requests")))
static volatile struct limine_memmap_request memmap_request = {
    .id = LIMINE_MEMMAP_REQUEST_ID, .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_hhdm_request hhdm_request = {
    .id = LIMINE_HHDM_REQUEST_ID, .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_framebuffer_request fb_request = {
    .id = LIMINE_FRAMEBUFFER_REQUEST_ID, .revision = 0
};

extern char a64_vectors[];
extern char sec_stub[], sec_stub_end[];

// Struct assignment of the register frame lowers to a memcpy call, and there
// is no libc here.
void *memcpy(void *d, const void *s, size_t n)
{
    uint8_t *dd = d;
    const uint8_t *ss = s;
    while (n--)
        *dd++ = *ss++;
    return d;
}

#define PL011_DR 0x09000000UL

static void putc_raw(char c) { *(volatile uint32_t *)PL011_DR = (uint32_t)c; }
static void puts_raw(const char *s) { while (*s) putc_raw(*s++); }

static void puthex(uint64_t v)
{
    static const char d[] = "0123456789abcdef";
    puts_raw("0x");
    for (int i = 60; i >= 0; i -= 4)
        putc_raw(d[(v >> i) & 0xf]);
}

static void line(const char *l, uint64_t v) { puts_raw(l); puthex(v); puts_raw("\r\n"); }

// --- Framebuffer ------------------------------------------------------------
// Limine hands over a plain linear surface (addr/width/height/pitch/bpp), the
// same shape CKernel carries at KernelA.HH:568-572, so the DE's surface
// contract is already satisfied on this target. Drawing here proves the pixel
// path end to end well before ZealC can emit AArch64.

static uint32_t *fb_base;
static uint64_t fb_w, fb_h, fb_stride;

// 8x8 glyphs, MSB-first per row. Only the characters this splash uses.
static const unsigned char font8x8[][8] = {
    {0,0,0,0,0,0,0,0},                                    /*   */
    {0x18,0x3C,0x66,0x66,0x7E,0x66,0x66,0x00},            /* A */
    {0x3C,0x66,0x60,0x60,0x60,0x66,0x3C,0x00},            /* C */
    {0x78,0x6C,0x66,0x66,0x66,0x6C,0x78,0x00},            /* D */
    {0x7E,0x60,0x60,0x7C,0x60,0x60,0x7E,0x00},            /* E */
    {0x3C,0x66,0x60,0x6E,0x66,0x66,0x3C,0x00},            /* G */
    {0x66,0x66,0x66,0x7E,0x66,0x66,0x66,0x00},            /* H */
    {0x3C,0x18,0x18,0x18,0x18,0x18,0x3C,0x00},            /* I */
    {0x66,0x6C,0x78,0x70,0x78,0x6C,0x66,0x00},            /* K */
    {0x60,0x60,0x60,0x60,0x60,0x60,0x7E,0x00},            /* L */
    {0x63,0x77,0x7F,0x6B,0x63,0x63,0x63,0x00},            /* M */
    {0x3C,0x66,0x66,0x66,0x66,0x66,0x3C,0x00},            /* O */
    {0x7C,0x66,0x66,0x7C,0x60,0x60,0x60,0x00},            /* P */
    {0x7C,0x66,0x66,0x7C,0x78,0x6C,0x66,0x00},            /* R */
    {0x3C,0x66,0x60,0x3C,0x06,0x66,0x3C,0x00},            /* S */
    {0x7E,0x18,0x18,0x18,0x18,0x18,0x18,0x00},            /* T */
    {0x66,0x66,0x66,0x66,0x66,0x66,0x3C,0x00},            /* U */
    {0x66,0x66,0x66,0x3C,0x18,0x18,0x18,0x00},            /* Y */
    {0x18,0x38,0x18,0x18,0x18,0x18,0x3C,0x00},            /* 1 */
    {0x3C,0x66,0x06,0x0C,0x18,0x30,0x7E,0x00},            /* 2 */
    {0x0C,0x1C,0x3C,0x6C,0x7E,0x0C,0x0C,0x00},            /* 4 */
    {0x3C,0x66,0x60,0x7C,0x66,0x66,0x3C,0x00},            /* 6 */
    {0x00,0x18,0x18,0x00,0x00,0x18,0x18,0x00},            /* : */
    {0x00,0x00,0x00,0x7E,0x00,0x00,0x00,0x00},            /* - */
};
static const char font_map[] = " ACDEGHIKLMOPRSTUY1246:-";

static int glyph_index(char c)
{
    for (int i = 0; font_map[i]; i++) {
        if (font_map[i] == c)
            return i;
    }
    return 0;
}

static void fb_init(void)
{
    if (!fb_request.response || !fb_request.response->framebuffer_count)
        return;
    struct limine_framebuffer *fb = fb_request.response->framebuffers[0];
    fb_base = (uint32_t *)fb->address;
    fb_w = fb->width;
    fb_h = fb->height;
    fb_stride = fb->pitch / 4;
}

static void fb_px(uint64_t x, uint64_t y, uint32_t c)
{
    if (fb_base && x < fb_w && y < fb_h)
        fb_base[y * fb_stride + x] = c;
}

static void fb_rect(uint64_t x, uint64_t y, uint64_t w, uint64_t h, uint32_t c)
{
    for (uint64_t j = 0; j < h; j++)
        for (uint64_t i = 0; i < w; i++)
            fb_px(x + i, y + j, c);
}

static void fb_text(uint64_t x, uint64_t y, const char *s, uint32_t c, uint64_t scale)
{
    for (; *s; s++) {
        const unsigned char *g = font8x8[glyph_index(*s)];
        for (uint64_t row = 0; row < 8; row++)
            for (uint64_t col = 0; col < 8; col++)
                if (g[row] & (0x80 >> col))
                    fb_rect(x + col * scale, y + row * scale, scale, scale, c);
        x += 8 * scale;
    }
}

static void fb_splash(void)
{
    if (!fb_base) {
        puts_raw("no framebuffer\r\n");
        return;
    }

    // Vertical gradient background.
    for (uint64_t y = 0; y < fb_h; y++) {
        uint32_t v = (uint32_t)(y * 40 / fb_h);
        uint32_t c = (v << 16) | ((v + 6) << 8) | (v + 16);
        fb_rect(0, y, fb_w, 1, c);
    }

    // Deliberately not branded YDE: no ZealC runs here. This is the C
    // substrate probe, and a splash reading "YDE" invites the reading that the
    // OS booted.
    fb_text(fb_w / 2 - 8 * 4 * 3, 90, "A64", 0x30D5C8, 8);
    fb_text(fb_w / 2 - 8 * 3 * 9, 190, "PROTOTYPE", 0xE0E0F0, 3);

    static const char *rows[] = {
        "EL1 - MMU",
        "GIC - TIMER",
        "SMP - PSCI",
    };
    for (int i = 0; i < 3; i++)
        fb_text(fb_w / 2 - 8 * 2 * 6, 280 + i * 40, rows[i], 0x90A0B0, 2);

    // Milestone bar.
    fb_rect(fb_w / 2 - 200, 430, 400, 6, 0x203040);
    fb_rect(fb_w / 2 - 200, 430, 400, 6, 0x30D5C8);
    fb_text(fb_w / 2 - 8 * 2 * 3, 470, "OK", 0x30D5C8, 2);

    puts_raw("framebuffer splash drawn\r\n");
}

// --- Translation table construction ---------------------------------------
// 4KB granule, 48-bit VA: L0 entries span 512GB, L1 entries span 1GB. Mapping
// the low 512GB with 1GB blocks at L1 needs one L0 table and one L1 table,
// which is the AArch64 analogue of the 2MB/1GB large-page identity map
// SYS_INIT_PAGE_TABLES builds (Memory/PageTables.ZC:5).

#define PTE_VALID   (1UL << 0)
#define PTE_TABLE   (1UL << 1)   // at L0/L1/L2: table rather than block
#define PTE_AF      (1UL << 10)  // access flag; a fault is taken without it
#define PTE_SH_INNER (3UL << 8)
#define PTE_AP_RW_EL1 (0UL << 6)
#define PTE_UXN     (1UL << 54)
#define PTE_PXN     (1UL << 53)
#define ATTRIDX(n)  ((uint64_t)(n) << 2)

// MAIR slots: 0 = Normal write-back, 1 = Device-nGnRnE.
#define MAIR_NORMAL 0
#define MAIR_DEVICE 1
#define MAIR_VALUE  ((0xFFUL << (8 * MAIR_NORMAL)) | (0x00UL << (8 * MAIR_DEVICE)))

#define GB (1UL << 30)

// QEMU virt puts all MMIO below 1GB and RAM at 0x40000000. Mapping MMIO as
// Normal memory would let the caches reorder and merge device accesses, so the
// first block is Device. Real boards differ; this comes from the DTB later.
#define MMIO_LIMIT (1UL * GB)

static uint64_t *l0_table;
static uint64_t *l1_table;

static uint64_t find_free_pages(size_t want_bytes)
{
    struct limine_memmap_response *mm = memmap_request.response;
    if (!mm)
        return 0;
    for (uint64_t i = 0; i < mm->entry_count; i++) {
        struct limine_memmap_entry *e = mm->entries[i];
        if (e->type != LIMINE_MEMMAP_USABLE)
            continue;
        uint64_t base = (e->base + 0xFFF) & ~0xFFFUL;
        if (e->base + e->length >= base + want_bytes)
            return base;
    }
    return 0;
}

static void build_tables(void)
{
    uint64_t phys = find_free_pages(2 * 4096);
    if (!phys) {
        puts_raw("FATAL: no free pages for translation tables\r\n");
        for (;;) __asm__ volatile("wfi");
    }

    // Limine's identity map is still live, so the physical addresses are
    // directly writable right now.
    l0_table = (uint64_t *)phys;
    l1_table = (uint64_t *)(phys + 4096);

    for (int i = 0; i < 512; i++) {
        l0_table[i] = 0;
        l1_table[i] = 0;
    }

    l0_table[0] = (uint64_t)l1_table | PTE_VALID | PTE_TABLE;

    for (uint64_t i = 0; i < 512; i++) {
        uint64_t pa = i * GB;
        uint64_t attr = (pa < MMIO_LIMIT) ? ATTRIDX(MAIR_DEVICE)
                                          : (ATTRIDX(MAIR_NORMAL) | PTE_SH_INNER);
        // Block descriptor: bit[1] clear distinguishes it from a table.
        l1_table[i] = pa | PTE_VALID | PTE_AF | PTE_AP_RW_EL1 | attr;
    }

    line("L0 table at   : ", (uint64_t)l0_table);
    line("L1 table at   : ", (uint64_t)l1_table);
}

static void switch_ttbr0(void)
{
    uint64_t mair = MAIR_VALUE;

    // Order matters: the tables must be visible to the table walker before
    // TTBR0 names them, and the old translations must be gone before the next
    // instruction fetch relies on the new ones.
    __asm__ volatile("dsb ishst" ::: "memory");
    __asm__ volatile("msr mair_el1, %0" :: "r"(mair));
    __asm__ volatile("isb" ::: "memory");
    __asm__ volatile("msr ttbr0_el1, %0" :: "r"((uint64_t)l0_table));
    __asm__ volatile("isb" ::: "memory");
    __asm__ volatile("tlbi vmalle1" ::: "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
}

// AArch64 instruction caches are not coherent with the data side. Code written
// as data -- the secondary stub copied below -- must be cleaned to the point of
// unification and the I-cache invalidated before it is fetched. Line sizes come
// from CTR_EL0, where IminLine and DminLine are log2 words and can differ.
static void sync_icache(uintptr_t addr, size_t len)
{
    uint64_t ctr;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    const size_t dline = 4u << ((ctr >> 16) & 0xf);
    const size_t iline = 4u << (ctr & 0xf);

    for (uintptr_t p = addr & ~(uintptr_t)(dline - 1); p < addr + len; p += dline)
        __asm__ volatile("dc cvau, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");

    for (uintptr_t p = addr & ~(uintptr_t)(iline - 1); p < addr + len; p += iline)
        __asm__ volatile("ic ivau, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    __asm__ volatile("isb" ::: "memory");
}

// --- GICv2 and the generic timer -------------------------------------------
// Replaces the LAPIC/8259 pair (IntPICInit, KInterrupts.ZC) and the PIT/HPET
// timebase. QEMU virt bases; the Pi is GIC-400 at different addresses, so
// these come from the DTB on real hardware.

#define GICD_BASE 0x08000000UL
#define GICC_BASE 0x08010000UL

#define GICD_CTLR        (*(volatile uint32_t *)(GICD_BASE + 0x000))
#define GICD_ISENABLER(n) (*(volatile uint32_t *)(GICD_BASE + 0x100 + 4 * (n)))
#define GICD_IPRIORITYR(n) (*(volatile uint8_t *)(GICD_BASE + 0x400 + (n)))

#define GICC_CTLR (*(volatile uint32_t *)(GICC_BASE + 0x000))
#define GICC_PMR  (*(volatile uint32_t *)(GICC_BASE + 0x004))
#define GICC_IAR  (*(volatile uint32_t *)(GICC_BASE + 0x00C))
#define GICC_EOIR (*(volatile uint32_t *)(GICC_BASE + 0x010))

// Virtual timer is PPI 11, and PPIs start at INTID 16.
#define TIMER_INTID 27

static volatile uint64_t ticks = 0;
static uint64_t timer_interval = 0;

static void gic_init(void)
{
    GICD_CTLR = 1;
    GICC_PMR = 0xF0;   // lowest priority threshold, so nothing is masked out
    GICC_CTLR = 1;
    GICD_IPRIORITYR(TIMER_INTID) = 0x00;
    GICD_ISENABLER(TIMER_INTID / 32) = 1u << (TIMER_INTID % 32);
}

static void timer_init(unsigned hz)
{
    uint64_t freq;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    timer_interval = freq / hz;
    line("CNTFRQ_EL0    : ", freq);
    line("timer interval: ", timer_interval);
    __asm__ volatile("msr cntv_tval_el0, %0" :: "r"(timer_interval));
    __asm__ volatile("msr cntv_ctl_el0, %0" :: "r"(1UL)); // enable, unmasked
    __asm__ volatile("isb" ::: "memory");
}

// --- Spinlock on the exclusive monitor --------------------------------------
// Replaces the LOCK-prefixed ops and XCHG the x86 build uses. LDAXR/STLXR carry
// the acquire/release semantics, so no explicit DMB is needed around the
// critical section.

static volatile uint64_t test_lock = 0;
static volatile uint64_t locked_counter = 0;

static void spin_lock(volatile uint64_t *lock)
{
    uint64_t tmp, got;
    __asm__ volatile(
        "1: ldaxr   %0, [%2]\n"
        "   cbnz    %0, 1b\n"
        "   mov     %0, #1\n"
        "   stlxr   %w1, %0, [%2]\n"
        "   cbnz    %w1, 1b\n"
        : "=&r"(tmp), "=&r"(got)
        : "r"(lock)
        : "memory");
}

static void spin_unlock(volatile uint64_t *lock)
{
    __asm__ volatile("stlr xzr, [%0]" :: "r"(lock) : "memory");
}

// --- Task bodies ------------------------------------------------------------

static volatile uint64_t task_a_runs = 0, task_b_runs = 0;

static void task_b_entry(void)
{
    for (;;) {
        spin_lock(&test_lock);
        task_b_runs++;
        spin_unlock(&test_lock);
        for (volatile int i = 0; i < 200000; i++)
            ;
    }
}

// --- PSCI ------------------------------------------------------------------
// Secondary cores come up through PSCI CPU_ON instead of INIT-SIPI-SIPI
// (MultiProc.ZC). The conduit is SMC or HVC depending on what firmware sits
// above EL1, and the binary Limine release does not say which. Rather than
// guess, both are tried: an unimplemented conduit raises an Unknown-reason
// exception (EC 0), which the handler below steps over, leaving the sentinel
// in place so the caller can tell.

#define PSCI_VERSION_FN 0x84000000U
#define PSCI_CPU_ON_FN  0xC4000003U
#define PSCI_SENTINEL   0xDEADBEEFUL

static volatile int undef_seen = 0;

static uint64_t psci_smc(uint64_t fn, uint64_t a1, uint64_t a2, uint64_t a3)
{
    register uint64_t x0 __asm__("x0") = fn;
    register uint64_t x1 __asm__("x1") = a1;
    register uint64_t x2 __asm__("x2") = a2;
    register uint64_t x3 __asm__("x3") = a3;
    __asm__ volatile("smc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}

static uint64_t psci_hvc(uint64_t fn, uint64_t a1, uint64_t a2, uint64_t a3)
{
    register uint64_t x0 __asm__("x0") = fn;
    register uint64_t x1 __asm__("x1") = a1;
    register uint64_t x2 __asm__("x2") = a2;
    register uint64_t x3 __asm__("x3") = a3;
    __asm__ volatile("hvc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}

// 0 = unknown, 1 = smc, 2 = hvc
static int psci_conduit = 0;

static uint64_t psci_call(uint64_t fn, uint64_t a1, uint64_t a2, uint64_t a3)
{
    if (psci_conduit == 1)
        return psci_smc(fn, a1, a2, a3);
    if (psci_conduit == 2)
        return psci_hvc(fn, a1, a2, a3);
    return PSCI_SENTINEL;
}

static void psci_probe(void)
{
    uint64_t v;

    undef_seen = 0;
    v = psci_smc(PSCI_VERSION_FN, 0, 0, 0);
    if (!undef_seen && v != PSCI_SENTINEL && v != 0xFFFFFFFFFFFFFFFFUL) {
        psci_conduit = 1;
        line("PSCI via SMC, version: ", v);
        return;
    }

    undef_seen = 0;
    v = psci_hvc(PSCI_VERSION_FN, 0, 0, 0);
    if (!undef_seen && v != PSCI_SENTINEL && v != 0xFFFFFFFFFFFFFFFFUL) {
        psci_conduit = 2;
        line("PSCI via HVC, version: ", v);
        return;
    }

    puts_raw("PSCI: no working conduit\r\n");
}

// --- Exception handling ----------------------------------------------------

static volatile int brk_taken = 0;

// Saved register frame, laid out by vectors.S. This is the AArch64 analogue of
// the register fields inlined in CTask (KTask.ZC): x0-x30 plus ELR (the resumed
// PC) and SPSR (the resumed PSTATE), instead of the x86 RIP/RFLAGS/RSP/GPR set
// and its FXSAVE area. SP_EL0 is the task stack and is saved separately, since
// exception entry switches to SP_EL1.
struct a64_frame {
    uint64_t x[31];
    uint64_t pad;
    uint64_t elr, spsr;
    uint64_t esr, far;
};

struct a64_task {
    struct a64_frame f;
    uint64_t sp_el0;
    int started;
};

#define NTASKS 2
static struct a64_task tasks[NTASKS];
static int cur_task = 0;
static int switching = 0;

// Returns the ELR to resume at. Called from vectors.S.
uint64_t a64_exception(uint64_t kind, uint64_t esr, uint64_t far, uint64_t elr,
                       struct a64_frame *frame)
{
    const uint64_t ec = esr >> 26;

    // IRQ vectors are index 1 (SP_EL0 group) and 5 (SP_ELx group). Which one
    // fires depends on SPSel; Limine leaves it 0, so expect 1.
    if (kind == 1 || kind == 5) {
        uint32_t iar = GICC_IAR;
        uint32_t intid = iar & 0x3FF;

        if (intid == TIMER_INTID) {
            ticks++;
            // Re-arm before EOI so the next deadline is already programmed.
            __asm__ volatile("msr cntv_tval_el0, %0" :: "r"(timer_interval));

            // Preemptive round-robin. The whole switch is a frame swap: copy
            // the interrupted context out, copy the next one in, and let the
            // epilogue in vectors.S ERET into it. x86 rebuilds an IRET frame
            // here instead.
            if (switching) {
                int next = (cur_task + 1) % NTASKS;
                uint64_t sp0;

                __asm__ volatile("mrs %0, sp_el0" : "=r"(sp0));
                tasks[cur_task].f = *frame;
                tasks[cur_task].sp_el0 = sp0;

                *frame = tasks[next].f;
                __asm__ volatile("msr sp_el0, %0" :: "r"(tasks[next].sp_el0));
                cur_task = next;

                if (intid < 1020)
                    GICC_EOIR = iar;
                return frame->elr;
            }
        }
        if (intid < 1020)
            GICC_EOIR = iar;
        return elr;
    }

    // EC 0 is "unknown reason", which is what an SMC/HVC to a conduit that
    // does not exist raises. Step over it so psci_probe can try the other one.
    if (ec == 0) {
        undef_seen = 1;
        return elr + 4;
    }

    puts_raw("\r\n--- exception ---\r\n");
    line("  vector index: ", kind);
    line("  ESR_EL1     : ", esr);
    line("  EC          : ", ec);
    line("  FAR_EL1     : ", far);
    line("  ELR_EL1     : ", elr);

    // EC 0x3C is BRK from AArch64. Step over it and continue.
    if (ec == 0x3C) {
        puts_raw("  BRK caught, resuming after the instruction\r\n");
        brk_taken = 1;
        return elr + 4;
    }

    puts_raw("  unhandled, halting\r\n");
    for (;;)
        __asm__ volatile("wfi");
}

void _start(void)
{
    uint64_t sctlr, ttbr0, el, spsel;

    __asm__ volatile("mrs %0, CurrentEL" : "=r"(el));
    el >>= 2;
    __asm__ volatile("mrs %0, sctlr_el1" : "=r"(sctlr));
    __asm__ volatile("mrs %0, ttbr0_el1" : "=r"(ttbr0));
    // SPSel selects SP_EL0 (0) or SP_ELx (1). It decides which half of the
    // vector table exceptions are delivered to, so the kernel must set it
    // deliberately rather than inherit it.
    __asm__ volatile("mrs %0, spsel" : "=r"(spsel));

    puts_raw("\r\n=== KStartA64 prototype ===\r\n");
    line("entry EL      : ", el);
    line("entry SCTLR   : ", sctlr);
    line("entry TTBR0   : ", ttbr0);
    line("entry SPSel   : ", spsel);
    puts_raw(sctlr & 1 ? "MMU was already ON at entry\r\n"
                       : "MMU was OFF at entry\r\n");

    puts_raw("\r\n-- installing vectors --\r\n");
    __asm__ volatile("msr vbar_el1, %0" :: "r"((uint64_t)a64_vectors));
    __asm__ volatile("isb" ::: "memory");
    line("VBAR_EL1      : ", (uint64_t)a64_vectors);

    puts_raw("\r\n-- taking over the MMU --\r\n");
    build_tables();
    switch_ttbr0();

    __asm__ volatile("mrs %0, ttbr0_el1" : "=r"(ttbr0));
    line("TTBR0 now     : ", ttbr0);
    // Reaching this print at all means the switch held: the string is read
    // through TTBR1 but the UART write below goes through the new TTBR0 map.
    puts_raw("MMU takeover survived, UART still reachable\r\n");

    // Prove the new identity map really translates: touch RAM through it.
    {
        volatile uint64_t *probe = (volatile uint64_t *)(0x40000000UL + 0x100000);
        *probe = 0x5A5A5A5A5A5A5A5AUL;
        line("identity RW   : ", *probe);
    }

    puts_raw("\r\n-- testing exception vectors --\r\n");
    __asm__ volatile("brk #0");
    puts_raw(brk_taken ? "returned from BRK handler\r\n"
                       : "BRK did NOT trap\r\n");

    puts_raw("\r\n-- GICv2 and generic timer --\r\n");
    gic_init();
    timer_init(100);
    // DAIFClr bit 1 is I: unmask IRQs. This is the STI equivalent.
    __asm__ volatile("msr daifclr, #2" ::: "memory");
    puts_raw("IRQs unmasked, waiting for timer ticks...\r\n");

    for (int i = 0; i < 5; i++) {
        uint64_t target = ticks + 20;
        while (ticks < target)
            __asm__ volatile("wfi");
        line("ticks         : ", ticks);
    }

    puts_raw("\r\n-- per-CPU pointer and exclusive-monitor lock --\r\n");
    {
        static uint64_t percpu_block[4];
        uint64_t back;
        // TPIDR_EL1 replaces the x86 GS-base MSR that holds the CCPU pointer
        // (SET_GS_BASE, KTask.ZC). TPIDR_EL0 is the CTask equivalent of FS-base.
        percpu_block[0] = 0xC0FFEE;
        __asm__ volatile("msr tpidr_el1, %0" :: "r"((uint64_t)percpu_block));
        __asm__ volatile("isb" ::: "memory");
        __asm__ volatile("mrs %0, tpidr_el1" : "=r"(back));
        line("TPIDR_EL1     : ", back);
        line("  [0]         : ", *(uint64_t *)back);

        spin_lock(&test_lock);
        locked_counter++;
        spin_unlock(&test_lock);
        line("lock/unlock ok: ", locked_counter);
    }

    puts_raw("\r\n-- preemptive task switch --\r\n");
    {
        static uint64_t stack_b[1024];

        // Task 0 is the context already running; it is captured on the first
        // timer tick after switching is enabled.
        tasks[1].f.elr = (uint64_t)task_b_entry;
        // EL1t (M=0b0100) because SPSel is 0, with IRQs left unmasked so the
        // task can itself be preempted.
        tasks[1].f.spsr = 0x4;
        tasks[1].sp_el0 = (uint64_t)&stack_b[1024];
        tasks[1].started = 1;

        switching = 1;
        while (task_a_runs < 3 || task_b_runs < 3) {
            spin_lock(&test_lock);
            task_a_runs++;
            spin_unlock(&test_lock);
            for (volatile int i = 0; i < 200000; i++)
                ;
        }
        switching = 0;

        line("task A ran     : ", task_a_runs);
        line("task B ran     : ", task_b_runs);
    }

    puts_raw("\r\n-- PSCI secondary core bringup --\r\n");
    psci_probe();
    if (psci_conduit) {
        // The stub must run untranslated, so copy it somewhere low and use the
        // physical address. Page after the translation tables is free.
        uint64_t stub_pa = find_free_pages(4 * 4096) + 2 * 4096;
        uint64_t flag_pa = stub_pa + 4096;
        volatile uint64_t *flag = (volatile uint64_t *)flag_pa;
        size_t stub_len = (size_t)(sec_stub_end - sec_stub);

        *flag = 0;
        for (size_t i = 0; i < stub_len; i++)
            ((volatile uint8_t *)stub_pa)[i] = ((const uint8_t *)sec_stub)[i];
        sync_icache(stub_pa, stub_len);

        line("stub copied to: ", stub_pa);
        line("handshake word: ", flag_pa);

        // MPIDR affinity of core 1 on QEMU virt is simply 1.
        uint64_t rc = psci_call(PSCI_CPU_ON_FN, 1, stub_pa, flag_pa);
        line("CPU_ON returned: ", rc);

        for (int spin = 0; spin < 100000000 && *flag == 0; spin++)
            __asm__ volatile("" ::: "memory");

        puts_raw(*flag ? "secondary core signalled in\r\n"
                       : "secondary core did NOT start\r\n");
    }

    puts_raw("\r\n-- framebuffer --\r\n");
    fb_init();
    line("FB base       : ", (uint64_t)fb_base);
    line("FB size       : ", (fb_w << 32) | fb_h);
    fb_splash();

    puts_raw("\r\n=== A64 substrate OK (C prototype, no ZealC) ===\r\n");
    for (;;)
        __asm__ volatile("wfi");
}
