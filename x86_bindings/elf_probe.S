.section .text
.global _start
_start:
    mov $60, %eax
    xor %edi, %edi
    syscall
.section .data
.balign 8
.quad 0x31534f52
.section .note.GNU-stack,"",@progbits
