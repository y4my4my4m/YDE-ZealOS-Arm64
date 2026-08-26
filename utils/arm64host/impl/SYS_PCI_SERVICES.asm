//The PCI BIOS entry point, read as a U32 by sys_pci_services. QEMU virt has no
//PCI BIOS and AArch64 has no FarCall32 to reach one, so this stays zero and
//PCI.ZC takes its direct configuration-space scan instead of the PCIBIOS path.
//A trapping stub here reads back as the BRK opcode, which is not zero, and every
//caller then believes a BIOS is present.
			DU32		0;
