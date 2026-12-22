"""Inspect a standalone ELF fixture. Never relink the Rattle executable."""

import os
import struct, subprocess, shutil, pathlib

p = pathlib.Path(".build")
p.mkdir(exist_ok=True)
subprocess.run(
    [
        "clang",
        "--target=x86_64-linux-gnu",
        "-c",
        "x86_bindings/elf_probe.S",
        "-o",
        p / "probe.o",
    ],
    check=True,
)
ld = shutil.which("ld.lld")
if not ld:
    sysroot = pathlib.Path(
        subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
    )
    os.environ["DYLD_LIBRARY_PATH"] = str(sysroot / "lib")
    os.environ["LD_LIBRARY_PATH"] = str(sysroot / "lib")
    cmd = [str(next(sysroot.glob("lib/rustlib/*/bin/rust-lld"))), "-flavor", "gnu"]
else:
    cmd = [ld]
subprocess.run(
    cmd
    + [
        "-m",
        "elf_x86_64",
        "-T",
        "linker.ld",
        "-Ttext",
        "0x1000",
        p / "probe.o",
        "-o",
        p / "probe.elf",
    ],
    check=True,
)
b = (p / "probe.elf").read_bytes()
assert b[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", b, 18)[0] == 62
entry, base = struct.unpack_from("<QQ", b, 24)
size, num = struct.unpack_from("<HH", b, 54)
headers = [struct.unpack_from("<IIQQQQQQ", b, base + i * size) for i in range(num)]
assert entry == 4096 and any(h[0] == 1 and h[1] == 5 and h[3] == 4096 for h in headers)
assert all(h[1] & 3 != 3 for h in headers)
print("ELF x86-64 entry 0x1000, no writable executable segment")
