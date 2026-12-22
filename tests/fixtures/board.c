/* A small Cortex-M4 program for tests/test_boards.py. board.elf beside it was built from this file with:
   clang --target=thumbv7em-none-eabi -mcpu=cortex-m4 -O1 -g -ffreestanding -fdebug-compilation-dir=. -c board.c -o board.o
   ld.lld -z max-page-size=4 -Ttext=0x08000000 --section-start=.rodata=0x08000100 -Tdata=0x20000000 -e reset board.o -o board.elf */
int table[64] = {1};
int samples[256];
static const char text[] = "speed";

__attribute__((noinline)) int divide(int total, int count) {
    return total / count + table[count & 63] + text[count & 3];
}

void reset(void) {
    samples[1] = divide(samples[0], samples[2]);
    for (;;) {}
}
