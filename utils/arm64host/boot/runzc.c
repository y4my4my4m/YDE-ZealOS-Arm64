// Execute ZealC-compiled AArch64 code on the machine.
//
// The blob in zcblob.h is the code section of a .ZXE that x86 YDE produced with
// TARGET_A64: ZealC compiled by ZealC, for AArch64. It is position independent
// by construction -- the probe touches no globals, makes no calls and
// references no constants -- so it runs without the AOT relocations that are
// not registered yet.
//
// A64ProbeSum() sums 1..10, so a correct result is 55.

#include <stdint.h>
#include <stddef.h>
#include <limine.h>
#include "zcblob.h"

__attribute__((used, section(".limine_requests_start")))
static volatile uint64_t reqs_start[] = LIMINE_REQUESTS_START_MARKER;

__attribute__((used, section(".limine_requests_end")))
static volatile uint64_t reqs_end[] = LIMINE_REQUESTS_END_MARKER;

__attribute__((used, section(".limine_requests")))
static volatile struct limine_memmap_request memmap_request = {
    .id = LIMINE_MEMMAP_REQUEST_ID, .revision = 0
};

#define PL011_DR 0x09000000UL

static void putc_raw(char c) { *(volatile uint32_t *)PL011_DR = (uint32_t)c; }
static void puts_raw(const char *s) { while (*s) putc_raw(*s++); }

static void putdec(uint64_t v)
{
    char b[24];
    int n = 0;
    if (!v) { putc_raw('0'); return; }
    while (v) { b[n++] = '0' + v % 10; v /= 10; }
    while (n--) putc_raw(b[n]);
}

static void puthex(uint64_t v)
{
    static const char d[] = "0123456789abcdef";
    puts_raw("0x");
    for (int i = 60; i >= 0; i -= 4)
        putc_raw(d[(v >> i) & 0xf]);
}

// AArch64 instruction caches are not coherent with the data side, so code
// written as data has to be cleaned to the point of unification and the
// I-cache invalidated before it is fetched. Line sizes come from CTR_EL0.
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

// 4KB aligned so the blob lands on its own cache lines.
__attribute__((aligned(4096)))
static uint8_t code_page[8192];

typedef int64_t (*zcfun)(void);

void _start(void)
{
    uint64_t i, result;

    puts_raw("\r\n=== running ZealC-compiled AArch64 code ===\r\n");
    puts_raw("blob bytes  : ");
    putdec(zcblob_len);
    puts_raw("\r\ninstructions: ");
    putdec(zcblob_len / 4);
    puts_raw("\r\n");

    for (i = 0; i < zcblob_len; i++)
        code_page[i] = zcblob[i];
    sync_icache((uintptr_t)code_page, zcblob_len);

    puts_raw("first word  : ");
    puthex(*(uint32_t *)code_page);
    puts_raw("\r\ncalling...\r\n");

    result = ((zcfun)code_page)();

    puts_raw("returned    : ");
    putdec(result);
    puts_raw("\r\nexpected    : 55\r\n");
    puts_raw(result == 55 ? "RESULT: PASS\r\n" : "RESULT: FAIL\r\n");

    for (;;)
        __asm__ volatile("wfi");
}
