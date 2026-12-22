"""Build an x86-64 removable EFI disk using the project's local Rust toolchain."""

from pathlib import Path
from PIL import ImageFont, ImageDraw, Image
import os, re, subprocess, shutil

root = Path(__file__).resolve().parents[1]
os.chdir(root)
out = root / ".build/vm"
out.mkdir(exist_ok=True, parents=True)
os.environ.update(
    RUSTUP_HOME=str(root / ".tools/rustup"), CARGO_HOME=str(root / ".tools/cargo")
)
for module, names in {
    "sys_gate": [
        "sys_mcp_call",
        "approve_call",
        "dispatch_mcp_call",
        "complete_mcp_call",
    ],
    "mmu": [
        "sys_context_page",
        "evict_context_page",
        "finish_page_transfer",
        "read_context_slice",
    ],
}.items():
    text = Path("kernel", module + ".rt").read_text()
    functions = []
    for name in names:
        fn = re.search(r"pub fn " + name + r"\(.*?\n\}", text, re.S)[0]
        functions.append(re.sub(r"(?m)^    (requires|ensures) .*\n", "", fn))
    (out / (module + ".rs")).write_text("\n".join(functions))
# The local image contains a raster subset for the kernel console.
for size, width, height in [(16, 10, 22), (29, 18, 39)]:
    font = ImageFont.truetype(
        os.getenv("VM_FONT", "/System/Library/Fonts/Monaco.ttf"), size
    )
    glyphs = Image.new("L", (width, height * 95))
    draw = ImageDraw.Draw(glyphs)
    for i in range(95):
        draw.text((0, i * height), chr(32 + i), font=font, fill=255)
    (out / f"font{size}").write_bytes(glyphs.tobytes())


def run(*args):
    subprocess.run(args, check=True)


efi = out / "BOOTX64.EFI"
run(
    ".tools/cargo/bin/rustc",
    "--edition=2021",
    "--target",
    "x86_64-unknown-uefi",
    "-C",
    "opt-level=2",
    "-C",
    "overflow-checks=yes",
    "-C",
    "panic=abort",
    "vm/kernel.rs",
    "-o",
    efi,
)
disk = out / "RattleOS.img"
with disk.open("wb") as f:
    f.truncate(32 * 1024 * 1024)
run("mformat", "-i", disk, "-v", "RATTLEOS", "::")
run("mmd", "-i", disk, "::EFI", "::EFI/BOOT")
run("mcopy", "-i", disk, efi, "::EFI/BOOT/BOOTX64.EFI")
Path("dist").mkdir(exist_ok=True)
shutil.copyfile(disk, "dist/RattleOS.img")
