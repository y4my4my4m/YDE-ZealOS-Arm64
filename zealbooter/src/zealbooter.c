#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <limine.h>
#include <lib.h>

#if defined(__x86_64__)
static inline void outl(uint16_t port, uint32_t val) {
    __asm__ volatile ("outl %0, %1" : : "a"(val), "Nd"(port));
}
static inline uint32_t inl(uint16_t port) {
    uint32_t val;
    __asm__ volatile ("inl %1, %0" : "=a"(val) : "Nd"(port));
    return val;
}
#endif

static inline void halt_forever(void) {
    for (;;) {
#if defined(__aarch64__)
        __asm__ volatile ("wfi");
#else
        __asm__ volatile ("hlt");
#endif
    }
}

#if defined(__aarch64__)
// Apply the IET_ABS_ADDR relocations to the kernel image at its final address.
// x86 does this inside the kernel (KStart32.ZC:109-114) after the mode ladder;
// AArch64 has no mode ladder and no assembler for the kernel yet, so it runs
// here instead. Layout written by CMain.ZC:525-529 is packed: a type byte, a
// U32 count at offset 1, a zero byte, then U32 offsets from offset 6.
static void patch_abs_addrs(uint32_t boot_base, uint32_t patch_table_base) {
    const uint8_t *pt = (const uint8_t *)(uintptr_t)patch_table_base;
    uint32_t count;
    memcpy(&count, pt + 1, sizeof(count));
    const uint8_t *list = pt + 6;
    for (uint32_t i = 0; i < count; i++) {
        uint32_t off;
        memcpy(&off, list + i * sizeof(off), sizeof(off));
        uint32_t *target = (uint32_t *)(uintptr_t)(off + boot_base);
        *target += boot_base;
    }
}

// AArch64 instruction caches are not coherent with the data side, and Limine
// hands off with both caches enabled. The kernel image is written here as
// data, so it must be cleaned to the point of unification and the I-cache
// invalidated before the first instruction fetch from it. Line sizes come from
// CTR_EL0: IminLine and DminLine are log2 words and can differ.
// Map the PCI ECAM window as device memory.
//
// Limine identity-maps RAM and the low MMIO the UART and GIC live in, but not
// the configuration space QEMU virt puts at 0x4010000000: that is ~240GB up,
// outside anything it covers, so the kernel's first config read took a level 1
// translation fault. One 1GB block descriptor at L1[256] covers it.
//
// 4KB granule, 48-bit VA: L0 index is VA[47:39], L1 index VA[38:30]. The block
// is identity mapped, so the output address is the block's own base.
static void map_ecam(uint64_t hhdm) {
    const uint64_t ecam_pa   = 0x4010000000ull;
    const uint64_t block_pa  = ecam_pa & ~0x3FFFFFFFull;   // 1GB aligned
    const uint64_t desc_mask = 0x0000FFFFFFFFF000ull;
    uint64_t ttbr0, tcr, mair;
    __asm__ volatile ("mrs %0, ttbr0_el1" : "=r"(ttbr0));
    __asm__ volatile ("mrs %0, tcr_el1"   : "=r"(tcr));
    __asm__ volatile ("mrs %0, mair_el1"  : "=r"(mair));

    // TG0 is TCR_EL1[15:14]; 00 is the 4KB granule this assumes.
    if (((tcr >> 14) & 3) != 0) {
        printf("ecam: TG0 %u not 4KB, not mapping\n", (unsigned)((tcr >> 14) & 3));
        return;
    }

    // Device-nGnRnE is an all-zero MAIR attribute byte. Reuse whichever index
    // already holds it rather than rewriting MAIR, which live mappings index.
    int attr = -1;
    for (int i = 0; i < 8; i++) {
        if (((mair >> (i * 8)) & 0xFF) == 0x00) { attr = i; break; }
    }
    if (attr < 0) {
        printf("ecam: no Device attr in MAIR 0x%X, not mapping\n", mair);
        return;
    }

    uint64_t *l0 = (uint64_t *)(uintptr_t)((ttbr0 & desc_mask) + hhdm);
    uint64_t l0e = l0[(ecam_pa >> 39) & 0x1FF];
    if ((l0e & 3) != 3) {            // must be a table descriptor
        printf("ecam: L0 entry 0x%X is not a table, not mapping\n", l0e);
        return;
    }

    uint64_t *l1 = (uint64_t *)(uintptr_t)((l0e & desc_mask) + hhdm);
    unsigned  i1 = (ecam_pa >> 30) & 0x1FF;
    if (l1[i1] & 1) {
        printf("ecam: L1[%u] already 0x%X, leaving it\n", i1, l1[i1]);
        return;
    }

    // Block: bits[1:0]=01, AttrIndx[4:2], AP[7:6]=00 (EL1 rw), AF bit10,
    // PXN bit53 and UXN bit54 so device space is never executable.
    l1[i1] = block_pa | ((uint64_t)attr << 2) | (1ull << 10)
             | (1ull << 53) | (1ull << 54) | 1ull;

    __asm__ volatile ("dsb ish");
    __asm__ volatile ("tlbi vmalle1is");
    __asm__ volatile ("dsb ish");
    __asm__ volatile ("isb");
    printf("ecam: mapped 0x%X at L1[%u] attr %u\n", block_pa, i1, (unsigned)attr);
}

// Move PCI BARs into the 32-bit MMIO aperture.
//
// UEFI assigns them in virt's 64-bit window at 0x8000000000, which needs an L0
// entry Limine never made, so the first xHCI capability read faulted. The
// 32-bit aperture at 0x10000000 is inside the identity map already, and every
// BAR here is far smaller than the window.
//
// hw/arm/virt.c VIRT_PCIE_MMIO is {0x10000000, 0x2eff0000}. Type 0 headers
// only; I/O BARs are skipped, being unreachable without port I/O.
#define PCI_MMIO_BASE 0x10000000ull
#define PCI_MMIO_END  0x3EFF0000ull

static uint32_t ecam_r32(uint64_t e, int d, int f, int r) {
    return *(volatile uint32_t *)(uintptr_t)(e + ((uint64_t)d << 15)
                                             + ((uint64_t)f << 12) + (r & 0xFC));
}

static void ecam_w32(uint64_t e, int d, int f, int r, uint32_t v) {
    *(volatile uint32_t *)(uintptr_t)(e + ((uint64_t)d << 15)
                                       + ((uint64_t)f << 12) + (r & 0xFC)) = v;
}

static void relocate_bars(void) {
    const uint64_t e = 0x4010000000ull;
    uint64_t next = PCI_MMIO_BASE;

    for (int d = 0; d < 32; d++) {
        uint32_t id = ecam_r32(e, d, 0, 0x00);
        if (id == 0xFFFFFFFFu || id == 0) continue;
        if (((ecam_r32(e, d, 0, 0x0C) >> 16) & 0x7F) != 0) continue;  // type 0 only

        uint32_t cmd = ecam_r32(e, d, 0, 0x04);
        ecam_w32(e, d, 0, 0x04, cmd & ~3u);        // decode off while sizing

        for (int r = 0x10; r <= 0x24; ) {
            uint32_t lo = ecam_r32(e, d, 0, r);
            if (lo & 1) { r += 4; continue; }      // I/O BAR
            int is64 = ((lo >> 1) & 3) == 2;
            uint32_t hi = is64 ? ecam_r32(e, d, 0, r + 4) : 0;

            ecam_w32(e, d, 0, r, 0xFFFFFFFFu);
            if (is64) ecam_w32(e, d, 0, r + 4, 0xFFFFFFFFu);
            uint64_t mask = ecam_r32(e, d, 0, r) & 0xFFFFFFF0u;
            if (is64) mask |= (uint64_t)ecam_r32(e, d, 0, r + 4) << 32;

            if (mask == 0) {                        // BAR not implemented
                ecam_w32(e, d, 0, r, lo);
                if (is64) ecam_w32(e, d, 0, r + 4, hi);
                r += is64 ? 8 : 4;
                continue;
            }

            uint64_t size = (~mask) + 1;
            next = (next + size - 1) & ~(size - 1);  // BARs align to their size
            if (next + size > PCI_MMIO_END) {
                printf("bar: %u:%u out of window, leaving it\n", d, r);
                ecam_w32(e, d, 0, r, lo);
                if (is64) ecam_w32(e, d, 0, r + 4, hi);
                r += is64 ? 8 : 4;
                continue;
            }

            ecam_w32(e, d, 0, r, (uint32_t)(next & 0xFFFFFFF0u) | (lo & 0xF));
            if (is64) ecam_w32(e, d, 0, r + 4, (uint32_t)(next >> 32));
            printf("bar: dev %u reg 0x%X -> 0x%X size 0x%X\n",
                   d, r, (uint32_t)next, (uint32_t)size);
            next += size;
            r += is64 ? 8 : 4;
        }
        ecam_w32(e, d, 0, 0x04, cmd | 0x2);         // memory decode on
    }
}

static void sync_icache(uintptr_t addr, size_t len) {
    uint64_t ctr;
    __asm__ volatile ("mrs %0, ctr_el0" : "=r"(ctr));
    const size_t dline = 4u << ((ctr >> 16) & 0xf);
    const size_t iline = 4u << (ctr & 0xf);

    for (uintptr_t p = addr & ~(uintptr_t)(dline - 1); p < addr + len; p += dline)
        __asm__ volatile ("dc cvau, %0" :: "r"(p) : "memory");
    __asm__ volatile ("dsb ish" ::: "memory");

    for (uintptr_t p = addr & ~(uintptr_t)(iline - 1); p < addr + len; p += iline)
        __asm__ volatile ("ic ivau, %0" :: "r"(p) : "memory");
    __asm__ volatile ("dsb ish" ::: "memory");
    __asm__ volatile ("isb" ::: "memory");
}
#endif

__attribute__((used, section(".limine_requests_start")))
static volatile uint64_t limine_requests_start_marker[] = LIMINE_REQUESTS_START_MARKER;

__attribute__((used, section(".limine_requests_end")))
static volatile uint64_t limine_requests_end_marker[] = LIMINE_REQUESTS_END_MARKER;

__attribute__((used, section(".limine_requests")))
static volatile struct limine_module_request module_request = {
    .id = LIMINE_MODULE_REQUEST_ID,
    .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_hhdm_request hhdm_request = {
    .id = LIMINE_HHDM_REQUEST_ID,
    .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_memmap_request memmap_request = {
    .id = LIMINE_MEMMAP_REQUEST_ID,
    .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_framebuffer_request framebuffer_request = {
    .id = LIMINE_FRAMEBUFFER_REQUEST_ID,
    .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_smbios_request smbios_request = {
    .id = LIMINE_SMBIOS_REQUEST_ID,
    .revision = 0
};

__attribute__((used, section(".limine_requests")))
static volatile struct limine_efi_system_table_request efi_request = {
    .id = LIMINE_EFI_SYSTEM_TABLE_REQUEST_ID,
    .revision = 0
};

struct CZXE {
    uint16_t jmp;
    uint8_t module_align_bits;
    uint8_t reserved;
    uint32_t signature;
    int64_t org;
    int64_t patch_table_offset;
    int64_t file_size;
} __attribute__((packed));

struct CDate {
    uint32_t time;
    int32_t date;
} __attribute__((packed));

#define MEM_E820_ENTRIES_NUM 256

#define MEM_E820T_USABLE 1
#define MEM_E820T_RESERVED 2
#define MEM_E820T_ACPI 3
#define MEM_E820T_ACPI_NVS 4
#define MEM_E820T_BAD_MEM 5
#define MEM_E820T_PERM_MEM 7

struct CMemE820 {
    uint8_t *base;
    int64_t len;
    uint8_t type, pad[3];
} __attribute__((packed));

struct CGDTEntry {
    uint64_t lo, hi;
} __attribute__((packed));

#define MP_PROCESSORS_NUM 128

struct CGDT {
    struct CGDTEntry null;
    struct CGDTEntry boot_ds;
    struct CGDTEntry boot_cs;
    struct CGDTEntry cs32;
    struct CGDTEntry cs64;
    struct CGDTEntry cs64_ring3;
    struct CGDTEntry ds;
    struct CGDTEntry ds_ring3;
    struct CGDTEntry tr[MP_PROCESSORS_NUM];
    struct CGDTEntry tr_ring3[MP_PROCESSORS_NUM];
} __attribute__((packed));

struct CSysLimitBase {
    uint16_t limit;
    uint8_t *base;
} __attribute__((packed));

struct CVideoInfo {
    uint16_t width;
    uint16_t height;
} __attribute__((packed));

#define VBE_MODES_NUM 32

#define ZEALBOOTER_LIMINE_SIGNATURE_1 0xaa23c08ed10bd4d7
#define ZEALBOOTER_LIMINE_SIGNATURE_2 0xf6ceba7d4b74179a

struct CKernel {
    struct CZXE h;
    uint32_t jmp;
    uint32_t boot_src;
    uint32_t boot_blk;
    uint32_t boot_patch_table_base;
    uint32_t sys_run_level;
    struct CDate compile_time;
    // U0 start
    uint32_t boot_base;
    uint16_t mem_E801[2];
    struct CMemE820 mem_E820[MEM_E820_ENTRIES_NUM];
    uint64_t mem_physical_space;
    struct CSysLimitBase sys_gdt_ptr;
    uint16_t sys_pci_buses;
    struct CGDT sys_gdt __attribute__((aligned(16)));
    uint64_t sys_framebuffer_addr;
    uint64_t sys_framebuffer_width;
    uint64_t sys_framebuffer_height;
    uint64_t sys_framebuffer_pitch;
    uint8_t sys_framebuffer_bpp;
    // The kernel side of this block is assembled from DU declarations, and the
    // assembler aligns a DU64 to four bytes. A packed struct does not, so every
    // field after a lone DU8 sits three bytes low and the two RAM-distro fields
    // at the end read as neighbouring data. Padding is explicit here to match.
    uint8_t pad_after_bpp[3];
    uint64_t sys_smbios_entry;
    uint64_t sys_disk_uuid[2];
	uint32_t sys_boot_stack;
	uint8_t sys_is_uefi_booted;
    uint8_t pad_after_uefi[3];
    uint8_t sys_bootloader_id;
    uint8_t pad_after_bootloader[3];
	struct CVideoInfo sys_framebuffer_list[VBE_MODES_NUM];
	uint64_t sys_ram_distro_base;
	uint64_t sys_ram_distro_size;
} __attribute__((packed));

// KStartA64.ZC puts sys_framebuffer_addr at 0x24C0 and sys_ram_distro_base at
// 0x2588 from SYS_KERNEL. Only the distance matters here, and it is what the
// padding above exists to preserve.
_Static_assert(__builtin_offsetof(struct CKernel, sys_ram_distro_base)
             - __builtin_offsetof(struct CKernel, sys_framebuffer_addr) == 0xC8,
               "CKernel drifted from the kernel's own layout");

#define BL_ZEAL    0
#define BL_LIMINE  1

#define BOOT_SRC_RAM 2
#define BOOT_SRC_HDD 3
#define BOOT_SRC_DVD 4

// The kernel runs with a fixed low-memory layout: kernel code below
// SYS_FIXED_AREA (0x100000), and page tables + system heap growing up from
// 0x100000. So the kernel MUST load below 0x100000, exactly like the native
// boot loaders (which use BOOT_RAM_BASE). If loaded at 0x100000, the very
// first thing KStart32's SYS_INIT_PAGE_TABLES does is write page tables over
// the running kernel -> crash. Match native: place small kernels at
// BOOT_RAM_BASE. Kernels too big for low memory fall back to the usable-region
// search (they can't boot this way -- ship the OS image as a separate module).
#define BOOT_RAM_BASE 0x7C00
#define LOW_MEM_LIMIT 0x9F000
#define RLF_16BIT 0b001
#define RLF_VESA  0b010
#define RLF_32BIT 0b100

#if defined(__x86_64__)
extern symbol trampoline, trampoline_end;
#endif

struct E801 {
    size_t lowermem;
    size_t uppermem;
};

static struct E801 get_E801(void) {
    struct E801 E801 = {0};

    for (size_t i = 0; i < memmap_request.response->entry_count; i++) {
        struct limine_memmap_entry *entry = memmap_request.response->entries[i];

        if (entry->type == LIMINE_MEMMAP_USABLE) {
            if (entry->base == 0x100000) {
                if (entry->length > 0xf00000) {
                    E801.lowermem = 0x3c00;
                } else {
                    E801.lowermem = entry->length / 1024;
                }
            }
            if (entry->base <= 0x1000000 && entry->base + entry->length > 0x1000000) {
                E801.uppermem = ((entry->length - (0x1000000 - entry->base)) / 1024) / 64;
            }
        }
    }

    return E801;
}

void kmain(void) {
    printf("ZealBooter prekernel\n");
    printf("____________________\n\n");

    struct limine_file *module_kernel = module_request.response->modules[0];
    struct CKernel *kernel = module_kernel->address;

#if defined(__x86_64__)
    const size_t trampoline_size = (uintptr_t)trampoline_end - (uintptr_t)trampoline;
#else
    // No mode ladder on AArch64, so nothing to relocate a trampoline for.
    const size_t trampoline_size = 0;
#endif
    const size_t boot_stack_size = 32768;
    const size_t final_size = align_up_u64(module_kernel->size + trampoline_size, 16) + boot_stack_size;

    // The ZXE header carries the alignment its own contents need; on AArch64
    // that is the 2048 VBAR_EL1 requires for the vector table.
    const size_t align = (size_t)1 << kernel->h.module_align_bits;

    uintptr_t final_address = (uintptr_t)-1;
#if defined(__x86_64__)
    if (BOOT_RAM_BASE + final_size <= LOW_MEM_LIMIT) {
        // Small kernel: place it low, below SYS_FIXED_AREA, like the native
        // loaders. This low memory is limine's own (bootloader-reclaimable) but
        // free to use now that limine has handed off.
        final_address = BOOT_RAM_BASE;
    } else
#endif
    {
        // AArch64 has no usable low memory: on QEMU virt RAM starts at
        // 0x40000000, so BOOT_RAM_BASE is not RAM and the low path is x86 only.
        for (size_t i = 0; i < memmap_request.response->entry_count; i++) {
            struct limine_memmap_entry *entry = memmap_request.response->entries[i];

            if (entry->type != LIMINE_MEMMAP_USABLE) {
                continue;
            }

            // The alignment the module asks for is the code's, and the code
            // begins sizeof(CZXE) into the image, so the header is what has to
            // be placed off-alignment. VBAR_EL1 ignores the low 11 bits, so a
            // vector table 32 bytes out lands every entry in the previous
            // entry's padding.
            uintptr_t base = align_up_u64(entry->base + sizeof(struct CZXE),
                                          align) - sizeof(struct CZXE);
            if (entry->length >= final_size + (base - entry->base)) {
                final_address = base;
                break;
            }
        }
    }
    if (final_address == (uintptr_t)-1) {
        printf("ERROR: could not find valid final address");
        halt_forever();
    }

	printf("final_address: 0x%X\n", final_address);

    // Limine answers with no framebuffer when the machine has no display
    // device, and the request itself can go unanswered. Dereferencing either
    // faults here, before the kernel is ever entered.
    if (framebuffer_request.response == NULL ||
        framebuffer_request.response->framebuffer_count == 0) {
        printf("ERROR: no framebuffer; boot with a display device\n");
        halt_forever();
    }
    struct limine_framebuffer *fb = framebuffer_request.response->framebuffers[0];
    kernel->sys_framebuffer_pitch = fb->pitch;
    kernel->sys_framebuffer_width = fb->width;
    kernel->sys_framebuffer_height = fb->height;
    kernel->sys_framebuffer_bpp = fb->bpp;
    kernel->sys_framebuffer_addr = (uintptr_t)fb->address - hhdm_request.response->offset;

    // A second limine module is the self-contained OS image (RAM-distro). Pass
    // its physical address + size to the kernel, which mounts it as RAM drive B:.
    // The kernel is loaded low, so a large image module is fine up in high mem.
    kernel->sys_ram_distro_base = 0;
    kernel->sys_ram_distro_size = 0;
    if (module_request.response->module_count >= 2) {
        struct limine_file *img = module_request.response->modules[1];
        kernel->sys_ram_distro_base = (uintptr_t)img->address - hhdm_request.response->offset;
        kernel->sys_ram_distro_size = img->size;
    }

    struct limine_video_mode *mode;
    for (size_t i = 0, j = 0; i < fb->mode_count && i < VBE_MODES_NUM; i++)
    {
        mode = fb->modes[i];
        if (mode->bpp == 32)
        {
            kernel->sys_framebuffer_list[j].height = mode->height;
            kernel->sys_framebuffer_list[j].width = mode->width;
            j++;
        }
    }

    void *entry_point; // to CORE0_32BIT_INIT
    for (uint64_t *p = (uint64_t *)kernel; ; p++) {
        if (*p != ZEALBOOTER_LIMINE_SIGNATURE_1) {
            continue;
        }
        p++;
        if (*p != ZEALBOOTER_LIMINE_SIGNATURE_2) {
            continue;
        }
        p++;
        entry_point = p;
        break;
    }

    entry_point -= (uintptr_t)module_kernel->address;
    entry_point += final_address;

    printf("entry_point: 0x%X\n", entry_point);

    if (module_kernel->media_type == LIMINE_MEDIA_TYPE_OPTICAL)
        kernel->boot_src = BOOT_SRC_DVD;
    else if (module_kernel->media_type == LIMINE_MEDIA_TYPE_GENERIC)
        kernel->boot_src = BOOT_SRC_HDD;
    else
        kernel->boot_src = BOOT_SRC_RAM;
    kernel->boot_blk = 0;
    kernel->boot_patch_table_base = (uintptr_t)kernel + kernel->h.patch_table_offset;
    kernel->boot_patch_table_base -= (uintptr_t)module_kernel->address;
    kernel->boot_patch_table_base += final_address;

    printf("kernel->boot_patch_table_base: 0x%X\n", kernel->boot_patch_table_base);
    printf("modules: %d  ram_distro: 0x%X size 0x%X\n",
           (int)module_request.response->module_count,
           (unsigned)kernel->sys_ram_distro_base,
           (unsigned)kernel->sys_ram_distro_size);

    kernel->sys_run_level = RLF_VESA | RLF_16BIT | RLF_32BIT;

    kernel->boot_base = (uintptr_t)&kernel->jmp - (uintptr_t)module_kernel->address;
    kernel->boot_base += final_address;

    printf("kernel->boot_base: 0x%X\n", kernel->boot_base);

    kernel->sys_gdt_ptr.limit = sizeof(kernel->sys_gdt) - 1;
    kernel->sys_gdt_ptr.base = (void *)&kernel->sys_gdt - (uintptr_t)module_kernel->address;
    kernel->sys_gdt_ptr.base += final_address;

    printf("kernel->sys_gdt_ptr.limit: 0x%X\n", kernel->sys_gdt_ptr.limit);
    printf("kernel->sys_gdt_ptr.base: 0x%X\n", kernel->sys_gdt_ptr.base);

    kernel->sys_pci_buses = 256;

    struct E801 E801 = get_E801();
    kernel->mem_E801[0] = E801.lowermem;
    kernel->mem_E801[1] = E801.uppermem;

    kernel->mem_physical_space = 0;

    printf("memory map:\n");
    size_t mem_count = memmap_request.response->entry_count; // MEM_E820_ENTRIES_NUM now == 256, which is also Limine's memmap entry count max
    for (size_t i = 0; i < mem_count; i++) {
        struct limine_memmap_entry *entry = memmap_request.response->entries[i];
        int zeal_mem_type;

        printf("    ");
        switch (entry->type) {
            case LIMINE_MEMMAP_EXECUTABLE_AND_MODULES:
                // Modules (incl. the RAM-distro image) must NOT be handed to the
                // kernel heap or it would clobber them. The kernel was copied
                // low, so the high kernel-module copy is dead here too.
                zeal_mem_type = MEM_E820T_RESERVED;
                printf("MODULES : ");
                break;
            case LIMINE_MEMMAP_BOOTLOADER_RECLAIMABLE:
            case LIMINE_MEMMAP_USABLE:
                zeal_mem_type = MEM_E820T_USABLE;
                printf("  USABLE: ");
                break;
            case LIMINE_MEMMAP_ACPI_RECLAIMABLE:
                zeal_mem_type = MEM_E820T_ACPI;
                printf("    ACPI: ");
                break;
            case LIMINE_MEMMAP_ACPI_NVS:
                zeal_mem_type = MEM_E820T_ACPI_NVS;
                printf("     NVS: ");
                break;
            case LIMINE_MEMMAP_BAD_MEMORY:
                zeal_mem_type = MEM_E820T_BAD_MEM;
                printf("     BAD: ");
                break;
            case LIMINE_MEMMAP_RESERVED:
            default:
                zeal_mem_type = MEM_E820T_RESERVED;
                printf("RESERVED: ");
                break;
        }

        kernel->mem_E820[i].base = (void *)entry->base;
        kernel->mem_E820[i].len = entry->length;
        kernel->mem_E820[i].type = zeal_mem_type;

        if (kernel->mem_physical_space < entry->base + entry->length) {
            kernel->mem_physical_space = entry->base + entry->length;
        }

        printf("0x%08X-0x%08X", entry->base, entry->base + entry->length - 1);

        if (i % 3 == 0)
        {
            printf("\n");
        }

    }
    printf("\n");

    kernel->mem_E820[mem_count].type = 0;

    // The kernel identity-maps 0..mem_physical_space and draws through it. The
    // memmap omits the GOP framebuffer, which on UEFI can sit above RAM top, so
    // stretch mem_physical_space to cover it or every draw lands unmapped (black).
    {
        uint64_t fb_top = kernel->sys_framebuffer_addr +
                          (uint64_t)fb->pitch * fb->height;
        if (kernel->mem_physical_space < fb_top)
            kernel->mem_physical_space = fb_top;
    }

    // Same problem for xHCI MMIO: UEFI parks its 64-bit BARs far above RAM, so
    // stretch mem_physical_space to cover them (+2GB headroom so the kernel's
    // top-of-space uncached alias doesn't overlap the BAR). The kernel then just
    // flips the BAR's identity page to uncached (see XhciMmioMap). Legacy 0xCF8
    // config access works on UEFI here, so a plain brute scan finds them.
    //
    // AArch64 has no port I/O space; the equivalent scan walks PCIe ECAM, whose
    // base comes from the DTB or UEFI rather than a fixed port pair. Absent
    // that, mem_physical_space covers RAM and the framebuffer only.
#if defined(__x86_64__)
    for (uint32_t bus = 0; bus < 256; bus++)
        for (uint32_t dev = 0; dev < 32; dev++)
            for (uint32_t fun = 0; fun < 8; fun++) {
                uint32_t sel = 0x80000000u | (bus << 16) | (dev << 11) | (fun << 8);
                outl(0xCF8, sel | 0x00);
                if (inl(0xCFC) == 0xFFFFFFFFu)
                    continue;
                outl(0xCF8, sel | 0x08);
                if ((inl(0xCFC) >> 8) != 0x0C0330u) //class/subclass/prog-if != xHCI
                    continue;
                outl(0xCF8, sel | 0x10);
                uint32_t bar_lo = inl(0xCFC);
                if ((bar_lo & 0x6u) != 0x4u) //not a 64-bit BAR
                    continue;
                outl(0xCF8, sel | 0x14);
                uint64_t bar = ((uint64_t)inl(0xCFC) << 32) | (bar_lo & ~0xFu);
                uint64_t top = bar + 0x80000000ull; //BAR + 2GB headroom
                if (kernel->mem_physical_space < top)
                    kernel->mem_physical_space = top;
            }
#endif

    kernel->mem_physical_space = align_up_u64(kernel->mem_physical_space, 0x200000);

#if defined(__x86_64__)
    void *sys_gdt_ptr = (void *)&kernel->sys_gdt_ptr - (uintptr_t)module_kernel->address;
    sys_gdt_ptr += final_address;

    printf("sys_gdt_ptr: 0x%X\n", sys_gdt_ptr);
#endif

    void *sys_smbios_entry = (void *)smbios_request.response->entry_32;
    if (sys_smbios_entry != NULL) {
        kernel->sys_smbios_entry = (uintptr_t)sys_smbios_entry - hhdm_request.response->offset;
    }

    memcpy(kernel->sys_disk_uuid, &module_kernel->gpt_disk_uuid, sizeof(kernel->sys_disk_uuid));

#if defined(__x86_64__)
    void *const trampoline_phys = (void *)final_address + module_kernel->size;

	printf("trampoline_phys: 0x%X\n", trampoline_phys);
#endif

    const uintptr_t boot_stack = final_address + final_size;

	printf("boot_stack: 0x%X\n", boot_stack);

	kernel->sys_boot_stack = boot_stack;

    if (efi_request.response)
    {
        kernel->sys_is_uefi_booted = true;
    }

    kernel->sys_bootloader_id = BL_LIMINE;

#if defined(__x86_64__)
    memcpy(trampoline_phys, trampoline, trampoline_size);
#endif
    memcpy((void *)final_address, kernel, module_kernel->size);

//    printf("\nDEBUG: halting."); for (;;);
#if defined(__x86_64__)
    asm volatile (
        "jmp *%0"
        :
        : "a"(trampoline_phys), "b"(entry_point),
          "c"(sys_gdt_ptr), "d"(boot_stack),
          "S"(kernel->boot_patch_table_base), "D"(kernel->boot_base)
        : "memory");
#else
    // Limine enters at EL1 with the MMU and both caches already on, so there
    // is no mode ladder to walk and no GDT to load: relocate the image, make
    // it visible to the instruction side, then branch to it.
    // boot_base is &kernel->jmp, the field right after the 32-byte CZXE header,
    // so it already is the code start that patch offsets are relative to. The
    // x86 path uses the same base (KStart32.ZC:90,111-113).
    {
        const uint8_t *pt = (const uint8_t *)(uintptr_t)kernel->boot_patch_table_base;
        uint32_t n; memcpy(&n, pt + 1, sizeof(n));
        uint32_t o; memcpy(&o, pt + 6, sizeof(o));
        uint32_t *t = (uint32_t *)(uintptr_t)(o + kernel->boot_base);
        printf("reloc: kind %u count %u base 0x%X first off 0x%X before 0x%X",
               pt[0], n, kernel->boot_base, o, *t);
        patch_abs_addrs(kernel->boot_base, kernel->boot_patch_table_base);
        printf(" after 0x%X\n", *t);
    }
    sync_icache(final_address, module_kernel->size);

    map_ecam(hhdm_request.response->offset);
    relocate_bars();

    printf("entering kernel at 0x%X, sp 0x%X\n", entry_point, boot_stack);

    __asm__ volatile (
        "mov sp, %1\n"
        "br  %0\n"
        :
        : "r"(entry_point), "r"(boot_stack)
        : "memory");
#endif

    __builtin_unreachable();
}
