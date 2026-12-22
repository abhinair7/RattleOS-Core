"""Run our mesh decoder as PID 1 in an offline x86 Linux guest. Supply a trusted kernel."""

from pathlib import Path
import os, sys, tempfile, subprocess, time, selectors, shutil

ROOT = Path(__file__).resolve().parents[1]


def archive(entries):
    data = bytearray()
    for i, (name, mode, contents) in enumerate(entries + [("TRAILER!!!", 0, b"")], 1):
        data.extend(b"070701")
        for v in (
            i,
            mode,
            0,
            0,
            1,
            0,
            len(contents),
            0,
            0,
            5 if name == "dev/console" else 0,
            1 if name == "dev/console" else 0,
            len(name) + 1,
            0,
        ):
            data.extend(f"{v:08x}".encode())
        data.extend(name.encode() + b"\0")
        data.extend(bytes(-len(data) % 4))
        data.extend(contents)
        data.extend(bytes(-len(data) % 4))
    return data


def test(kernel, samples):
    with tempfile.TemporaryDirectory() as tmp:
        src = ROOT / "desktop/mesh.rs"
        exe = Path(tmp) / "checker"
        init = Path(tmp) / "init"
        rustc = shutil.which("rustc") or ROOT / ".tools/cargo/bin/rustc"
        if not shutil.which("rustc"):
            os.environ["RUSTUP_HOME"] = str(ROOT / ".tools/rustup")
        subprocess.run([rustc, "--edition=2021", "-O", src, "-o", exe], check=True)
        subprocess.run(
            [
                rustc,
                "--edition=2021",
                "-O",
                "--target=x86_64-unknown-linux-musl",
                "-C",
                "linker=rust-lld",
                "--cfg",
                "portable_test",
                src,
                "-o",
                init,
            ],
            check=True,
        )
        for sample in samples:
            data = sample.read_bytes()
            expected = (
                subprocess.check_output([exe, "--test"], input=data).strip() + b"\n"
            )
            ram = Path(tmp) / "initrd"
            ram.write_bytes(
                archive(
                    [
                        ("dev", 0o40755, b""),
                        ("dev/console", 0o20600, b""),
                        ("init", 0o100755, init.read_bytes()),
                        ("sample", 0o100400, data),
                    ]
                )
            )
            cmd = [
                "qemu-system-x86_64",
                "-nographic",
                "-no-reboot",
                "-nic",
                "none",
                "-monitor",
                "none",
                "-m",
                "256",
                "-kernel",
                kernel,
                "-initrd",
                ram,
                "-append",
                "console=ttyS0 quiet panic=-1",
            ]
            with subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            ) as child, selectors.DefaultSelector() as sel:
                sel.register(child.stdout, selectors.EVENT_READ)
                log = b""
                deadline = time.monotonic() + 45
                try:
                    while time.monotonic() < deadline:
                        if not sel.select(1):
                            continue
                        chunk = os.read(child.stdout.fileno(), 8192)
                        if not chunk:
                            break
                        log += chunk
                        if expected in log.replace(b"\r", b""):
                            break
                finally:
                    child.kill()
                if expected not in log.replace(b"\r", b""):
                    raise RuntimeError(log[-900:])
                print(sample.name, expected.decode().strip(), flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("Supply Linux kernel and at least one STL")
    test(sys.argv[1], list(map(Path, sys.argv[2:])))
