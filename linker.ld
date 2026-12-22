OUTPUT_FORMAT(elf64-x86-64)
ENTRY(_start)
PHDRS {
    code PT_LOAD FLAGS(5);
    state PT_LOAD FLAGS(6);
    stack PT_GNU_STACK FLAGS(6);
}
SECTIONS {
    .text 0x1000 : { *(.text*) *(.rodata*) } :code
    . = ALIGN(0x1000);
    .data : { *(.data*) } :state
    .bss (NOLOAD) : { *(.bss*) *(COMMON) } :state
    ASSERT(ADDR(.text) == 0x1000, "wrong text address")
    ASSERT(ADDR(.data) >= ADDR(.text) + SIZEOF(.text), "overlap")
}
