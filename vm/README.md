# Booting the x86-64 guest

From the project root, use the local Rust installation, Pillow, mtools, QEMU and UTM's x86-64 firmware on macOS.

```sh
RUSTUP_HOME="$PWD/.tools/rustup" CARGO_HOME="$PWD/.tools/cargo" .tools/cargo/bin/rustup target add x86_64-unknown-uefi
python3 vm/build.py
python3 vm/test_boot.py
bash vm/boot.sh -display cocoa
```

Set VM_FONT to a local monospace TrueType font when Monaco is unavailable. The disk includes a raster subset for local use. Use a redistributable font before sharing images. QEMU_FW can point to a directory with edk2-x86_64-code.fd and edk2-i386-vars.fd. Each boot uses disposable NVRAM and a disk snapshot with networking disabled. Close QEMU to exit.

The firmware loads EFI/BOOT/BOOTX64.EFI from dist/RattleOS.img. The kernel obtains the framebuffer and memory map, exits boot services, runs self-tests and polls the PS/2 keyboard. Tab cycles panels.

| Key | Action |
| --- | --- |
| 1 | Gate. R toggles the right, A the active bit, P one approval. Enter evaluates and consumes approval. |
| 2 | Pager. Left and right select one of 16 frames. Space transfers 4096 bytes between frame and backing RAM and clears the source. |
| 3 | Machine. Inspect CPU features. |

The disposable test checks the debug port, exercises the virtual keyboard through a private QMP socket and verifies one-shot approval and page restoration. The guest executes a freestanding Rust projection of selected Rattle bodies. Its build strips contract syntax and supplies no proof of equivalence. Linux compiler checks cover separate targets. This single-address-space prototype has no user processes, hardware privilege separation, persistent storage service, remote paging or live MCP execution. The host gateway remains separate.
