#define STB_SPRINTF_DECORATE(name) name
#define STB_SPRINTF_IMPLEMENTATION 1
#define STB_SPRINTF_NOFLOAT 1
#include <stb_sprintf.h>
#include <limine.h>

//static volatile struct limine_terminal_request terminal_request = {
//    .id = LIMINE_TERMINAL_REQUEST,
//    .revision = 0
//};

#define PRINT_BUFFER_SIZE    8192

// Limine dropped the terminal-write feature, so this is the only ZealBooter
// output. x86 emits to QEMU's debug console on I/O port 0xE9 (view with
// -debugcon stdio). AArch64 has no port space, so it writes the PL011 data
// register instead (view with -serial stdio). The base is the QEMU virt
// mapping; other boards differ and should take it from the DTB.
#if defined(__aarch64__)
#define PL011_DR 0x09000000UL
#endif

static inline void debugcon_putc(char c)
{
#if defined(__aarch64__)
    *(volatile unsigned int *)PL011_DR = (unsigned char)c;
#else
    __asm__ volatile ("outb %0, %1" : : "a"((unsigned char)c), "Nd"((unsigned short)0xE9));
#endif
}

int printf(const char *format, ...)
{
    va_list args;
    char buffer[PRINT_BUFFER_SIZE];
    size_t length, i;

    va_start(args, format);

    length = vsnprintf(buffer, PRINT_BUFFER_SIZE, format, args);
    for (i = 0; i < length; i++)
        debugcon_putc(buffer[i]);

    va_end(args);

    return length;
}

