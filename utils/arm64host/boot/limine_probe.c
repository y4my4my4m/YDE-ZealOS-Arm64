// Limine aarch64 handoff probe.
//
// Answers the questions KStartA64's design depends on and that the Limine
// binary release does not carry documentation for: which exception level does
// Limine enter the kernel at, is the MMU already on, are SP alignment checks
// enabled, and what is in TTBR0/TTBR1. The x86 path re-does all of this from
// real mode, so none of it carries over.
//
// Output goes to the PL011 UARTDR at 0x09000000 (QEMU virt) and to the Limine
// framebuffer, so it is visible whichever one works.

#include <stdint.h>
#include <stddef.h>
#include <limine.h>

__attribute__((used, section(".limine_requests_start")))
static volatile uint64_t reqs_start[] = LIMINE_REQUESTS_START_MARKER;

__attribute__((used, section(".limine_requests_end")))
static volatile uint64_t reqs_end[] = LIMINE_REQUESTS_END_MARKER;

__attribute__((used, section(".limine_requests")))
static volatile struct limine_framebuffer_request fb_request = {
    .id = LIMINE_FRAMEBUFFER_REQUEST_ID, .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_hhdm_request hhdm_request = {
    .id = LIMINE_HHDM_REQUEST_ID, .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_memmap_request memmap_request = {
    .id = LIMINE_MEMMAP_REQUEST_ID, .revision = 0
};

#define PL011_BASE 0x09000000UL

// With the MMU on under Limine's map, MMIO may only be reachable through the
// HHDM alias; with it off, only the identity address works. Write both.
static uint64_t g_hhdm_off = 0;

// Limine leaves the MMU on with a live identity map in TTBR0, so the raw MMIO
// address works; the HHDM alias works too but writing both double-prints.
static void putc_raw(char c)
{
    *(volatile uint32_t *)(PL011_BASE) = (uint32_t)c;
}

static void puts_raw(const char *s)
{
    while (*s)
        putc_raw(*s++);
}

static void puthex(uint64_t v)
{
    static const char d[] = "0123456789abcdef";
    puts_raw("0x");
    for (int i = 60; i >= 0; i -= 4)
        putc_raw(d[(v >> i) & 0xf]);
}

static void line(const char *label, uint64_t v)
{
    puts_raw(label);
    puthex(v);
    puts_raw("\r\n");
}

void _start(void)
{
    uint64_t el, sctlr, ttbr0, ttbr1, tcr, mair, ctr, sp, currentel;

    __asm__ volatile("mrs %0, CurrentEL" : "=r"(currentel));
    el = (currentel >> 2) & 3;

    // Read the SCTLR/TTBR of whichever EL we actually landed in.
    if (el == 2) {
        __asm__ volatile("mrs %0, sctlr_el2" : "=r"(sctlr));
        __asm__ volatile("mrs %0, ttbr0_el2" : "=r"(ttbr0));
        ttbr1 = 0;
        __asm__ volatile("mrs %0, tcr_el2" : "=r"(tcr));
        __asm__ volatile("mrs %0, mair_el2" : "=r"(mair));
    } else {
        __asm__ volatile("mrs %0, sctlr_el1" : "=r"(sctlr));
        __asm__ volatile("mrs %0, ttbr0_el1" : "=r"(ttbr0));
        __asm__ volatile("mrs %0, ttbr1_el1" : "=r"(ttbr1));
        __asm__ volatile("mrs %0, tcr_el1" : "=r"(tcr));
        __asm__ volatile("mrs %0, mair_el1" : "=r"(mair));
    }
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    __asm__ volatile("mov %0, sp" : "=r"(sp));

    if (hhdm_request.response)
        g_hhdm_off = hhdm_request.response->offset;

    puts_raw("\r\n=== YDE aarch64 Limine handoff probe ===\r\n");
    line("CurrentEL   : ", el);
    line("SCTLR       : ", sctlr);
    puts_raw("  MMU(M)    : ");
    putc_raw((sctlr & 1) ? '1' : '0');
    puts_raw("   D-cache(C): ");
    putc_raw((sctlr & (1 << 2)) ? '1' : '0');
    puts_raw("   I-cache(I): ");
    putc_raw((sctlr & (1 << 12)) ? '1' : '0');
    puts_raw("\r\n  SA        : ");
    putc_raw((sctlr & (1 << 3)) ? '1' : '0');
    puts_raw("   SA0       : ");
    putc_raw((sctlr & (1 << 4)) ? '1' : '0');
    puts_raw("\r\n");
    line("TTBR0       : ", ttbr0);
    line("TTBR1       : ", ttbr1);
    line("TCR         : ", tcr);
    line("MAIR        : ", mair);
    line("CTR_EL0     : ", ctr);
    // IminLine/DminLine are log2 words; the JIT icache loop needs both.
    line("  IminLine(w): ", (uint64_t)(1u << (ctr & 0xf)));
    line("  DminLine(w): ", (uint64_t)(1u << ((ctr >> 16) & 0xf)));
    line("SP          : ", sp);
    line("HHDM offset : ", g_hhdm_off);

    if (fb_request.response && fb_request.response->framebuffer_count) {
        struct limine_framebuffer *fb = fb_request.response->framebuffers[0];
        line("FB addr     : ", (uint64_t)fb->address);
        line("FB width    : ", fb->width);
        line("FB height   : ", fb->height);
        line("FB pitch    : ", fb->pitch);
        line("FB bpp      : ", fb->bpp);
        // Paint a visible band so the framebuffer path is proven too.
        volatile uint32_t *p = (volatile uint32_t *)fb->address;
        for (uint64_t y = 0; y < 64 && y < fb->height; y++)
            for (uint64_t x = 0; x < fb->width; x++)
                p[y * (fb->pitch / 4) + x] = 0x0030D5C8;
    } else {
        puts_raw("FB          : none\r\n");
    }

    if (memmap_request.response) {
        line("memmap ents : ", memmap_request.response->entry_count);
        for (uint64_t i = 0; i < memmap_request.response->entry_count && i < 8; i++) {
            struct limine_memmap_entry *e = memmap_request.response->entries[i];
            puts_raw("  base=");
            puthex(e->base);
            puts_raw(" len=");
            puthex(e->length);
            puts_raw(" type=");
            puthex(e->type);
            puts_raw("\r\n");
        }
    }

    puts_raw("=== probe done ===\r\n");
    for (;;)
        __asm__ volatile("wfi");
}
