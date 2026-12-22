"""Boot a disposable guest without a graphical session or access to host network."""

from pathlib import Path
import json
import socket
import os
import signal
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    log = Path(tmp) / "boot.log"
    control = str(Path(tmp) / "qmp")
    proc = subprocess.Popen(
        [
            "bash",
            "vm/boot.sh",
            "-display",
            "none",
            "-qmp",
            f"unix:{control},server=on,wait=off",
        ],
        cwd=root,
        env=dict(os.environ, RATTLE_BOOT_LOG=str(log)),
        start_new_session=True,
    )
    try:
        until = time.monotonic() + 60
        while time.monotonic() < until and proc.poll() is None:
            text = log.read_text() if log.exists() else ""
            if "PANIC" in text:
                raise RuntimeError(text)
            if "DESKTOP READY" in text:
                assert "EXIT_BOOT_SERVICES OK" in text
                assert "SELFTEST PASS gate=deny,allow,deny frames=16" in text
                assert text.count("PAGE RESTORE OK") == 16
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(5)
                    sock.connect(control)
                    stream = sock.makefile("rb")
                    assert "QMP" in json.loads(stream.readline())

                    def command(name, **args):
                        sock.sendall(
                            json.dumps({"execute": name, "arguments": args}).encode()
                            + b"\n"
                        )
                        while True:
                            event = json.loads(stream.readline())
                            if "event" not in event:
                                assert "return" in event, event
                                return

                    command("qmp_capabilities")
                    for key, expected in [
                        ("ret", "GATE DENY"),
                        ("p", ""),
                        ("ret", "GATE ALLOW"),
                        ("ret", "GATE DENY"),
                        ("2", ""),
                        ("right", ""),
                        ("spc", "PAGE EVICT"),
                        ("spc", "PAGE RESTORE OK"),
                        ("3", ""),
                    ]:
                        offset = log.stat().st_size
                        command(
                            "send-key",
                            keys=[{"type": "qcode", "data": key}],
                            **{"hold-time": 40},
                        )
                        end = time.monotonic() + 5
                        while time.monotonic() < end:
                            time.sleep(0.12)
                            tail = log.read_text()[offset:]
                            if "FRAME" in tail and expected in tail:
                                break
                        else:
                            raise RuntimeError((key, expected, tail))
                print(
                    "UEFI exit, 16 page round trips, PS/2 controls and deny-allow-deny passed"
                )
                break
            time.sleep(0.2)
        else:
            raise RuntimeError("Guest did not reach desktop")
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
