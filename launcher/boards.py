"""Boards: from a project to a running chip, and from a crash to the line that caused it.

It drives the tools a person already has: SEGGER's J-Link and Embedded Studio, or probe-rs. The Rust engine reads the program
file (engine/src/firmware.rs). A flash keeps the program that was on the chip, so it can be put back, and it keeps the exact
program that was flashed, so a crash next month is still read against the right one.

Only a click by the person builds, flashes, or stops a chip. No agent can reach this, and no tool of the gate leads here.
"""

from datetime import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
import threading
import xml.etree.ElementTree as xml

from .bases import ENGINE
from .toolbox import PATH, find, said

CHIP = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+()-]{1,47}")
ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")
SPEEDS = (1000, 4000, 12000)
# Maker, and product where the maker sells other things too.
PROBES = [(0x1366, None, "SEGGER J-Link", "jlink"), (0x0483, {0x3744, 0x3748, 0x374B, 0x374D, 0x374E, 0x374F, 0x3752, 0x3753, 0x3754, 0x3757}, "ST-LINK", "probe-rs"),
          (0x0D28, {0x0204}, "DAPLink", "probe-rs"), (0x2E8A, {0x000C}, "Raspberry Pi Debug Probe", "probe-rs"), (0x303A, {0x1001, 0x1002}, "Espressif USB JTAG", "probe-rs"), (0x1FC9, {0x0090, 0x0143}, "NXP MCU-Link", "probe-rs")]
KINDS = {"Cargo.toml": ("Rust", ("cargo", "build", "--release")), "platformio.ini": ("PlatformIO", ("pio", "run")), "Makefile": ("Make", ("make",))}


def usb():
    """Every USB device as maker, product and serial number."""
    if sys.platform == "darwin":
        try:
            raw = subprocess.run(["ioreg", "-p", "IOUSB", "-l", "-w0", "-a"], capture_output=True, timeout=8).stdout
            stack = [plistlib.loads(raw)] if raw else []
        except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException):
            return []
        out = []
        while stack:
            one = stack.pop()
            stack += one.get("IORegistryEntryChildren", [])
            if "idVendor" in one:
                out.append((one["idVendor"], one.get("idProduct"), str(one.get("USB Serial Number") or one.get("kUSBSerialNumberString") or "")))
        return out
    out = []
    for place in Path("/sys/bus/usb/devices").glob("*/idVendor"):
        read = lambda name: (place.parent / name).read_text().strip() if (place.parent / name).exists() else ""
        out.append((int(read("idVendor"), 16), int(read("idProduct") or "0", 16), read("serial")))
    return out


def probes():
    return [{"name": name, "with": tool, "serial": serial.lstrip("0")} for maker, product, serial in usb() for m, products, name, tool in PROBES if maker == m and (products is None or product in products)]


def studio():
    """SEGGER Embedded Studio's own build command. The newest, if there are several."""
    on_path = find("emBuild")
    if on_path:
        return on_path
    places = [*Path("/Applications/SEGGER").glob("SEGGER Embedded Studio*/bin/emBuild"), *Path("/usr/share").glob("segger_embedded_studio*/bin/emBuild")]
    return str(max(places, key=lambda p: [int(n) for n in re.findall(r"\d+", str(p))])) if places else None


def segger(path):
    """The chip, the configurations and the chip's memory, as the project file names them."""
    text = path.read_text(errors="replace")
    if len(text) > 8_000_000 or "<!ENTITY" in text:
        raise ValueError("This project file can't be read.")
    try:
        top = xml.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", text))
    except xml.ParseError as e:
        raise ValueError(f"This project file can't be read: {e}") from None
    chip, sizes = None, {}
    for part in top.iter("configuration"):
        chip = chip or part.get("arm_target_device_name") or part.get("debug_target_device_name")
        for name, start, size in re.findall(r"(\w+)\s+R\w*\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)", part.get("linker_section_placements_segments") or ""):
            sizes.setdefault("ram" if int(start, 16) >= 0x20000000 else "flash", int(size, 16))
    names = [c.get("Name") for c in top.findall("configuration") if c.get("Name") and c.get("Name") != "Common" and c.get("hidden") != "Yes"]
    return {"chip": chip, "configurations": names or ["Debug", "Release"], "sizes": sizes}


def project(text):
    place = Path(str(text or "")).expanduser()
    if not place.is_absolute() or re.search(r"[\x00-\x1f]", str(place)) or not place.exists():
        raise ValueError(f"There is no project at {text}.")
    if place.is_file() and place.suffix == ".emProject":
        return {"path": str(place), "folder": str(place.parent), "name": place.stem, "kind": "SEGGER Embedded Studio", **segger(place)}
    if place.is_file():
        place = place.parent
    own = sorted(place.glob("*.emProject"))
    if own:
        return project(own[0])
    kind = next((KINDS[k][0] for k in KINDS if (place / k).is_file()), None)
    return {"path": str(place), "folder": str(place), "name": place.name, "kind": kind, "chip": None, "configurations": [], "sizes": {}}


def programs(folder):
    """The newest programs that a build left."""
    out, looked = [], 0
    for place, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in (".git", "node_modules", "deps", "build", "incremental") or f == "build" and "target" not in Path(place).parts]
        for name in files:
            looked += 1
            one = Path(place) / name
            if one.suffix.lower() in (".elf", ".axf") or not one.suffix and "target" in one.parts:
                try:
                    with one.open("rb") as f:
                        if f.read(5) == b"\x7fELF\x01":
                            out.append({"path": str(one), "name": str(one.relative_to(folder)), "at": datetime.fromtimestamp(one.stat().st_mtime).isoformat(timespec="seconds")})
                except OSError:
                    continue
        if looked > 50_000:
            break
    return sorted(out, key=lambda p: p["at"], reverse=True)[:20]


def problems(text):
    """The compiler's own complaints, each with its place."""
    seen = dict.fromkeys(re.findall(r"^(.+?):(\d+)(?::\d+)?: (?:fatal )?(error|warning): (.+)$", text, re.M))
    rows = [{"file": f, "line": int(n), "kind": k, "says": s} for f, n, k, s in seen]
    return sorted(rows, key=lambda r: r["kind"])[:50]


class Boards:
    def __init__(self, home, terminal, run=None):
        self.folder, self.terminal, self.run = Path(home) / "boards", terminal, run or self.really
        self.lock = threading.Lock()

    @staticmethod
    def really(words, folder, seconds):
        try:
            done = subprocess.run([str(w) for w in words], cwd=folder, capture_output=True, text=True, errors="replace", timeout=seconds, stdin=subprocess.DEVNULL, env={**os.environ, "PATH": PATH})
        except subprocess.TimeoutExpired:
            raise ValueError(f"{Path(str(words[0])).name} didn't finish within {seconds // 60} minutes. It was stopped.") from None
        except OSError as e:
            raise ValueError(f"{words[0]} can't be started: {e.strerror}") from None
        return done.returncode, (done.stdout + done.stderr)[-400_000:]

    # What is here

    def flashes(self):
        out = []
        for note in sorted(self.folder.glob("*/note.json"), reverse=True)[:50]:
            try:
                out.append(json.loads(note.read_text()))
            except ValueError:
                continue
        return out

    def view(self):
        found = []
        if sys.platform == "darwin":
            listed = said(("mdfind", "-onlyin", str(Path.home()), "kMDItemFSName == '*.emProject'"), 6) or ""
            found = [p for p in listed.splitlines() if p.endswith(".emProject")][:20]
        return {"probes": probes(), "jlink": bool(find("JLinkExe")), "probe_rs": bool(find("probe-rs")), "studio": bool(studio()), "projects": found, "flashes": self.flashes()}

    def engine(self, given):
        if not ENGINE.is_file():
            raise ValueError("The data engine isn't built here. Run make engine.")
        done = subprocess.run([str(ENGINE), "firmware"], input=json.dumps(given).encode(), capture_output=True, timeout=30)
        answer = json.loads(done.stdout)
        if done.returncode:
            raise ValueError(answer["error"])
        return answer

    def open(self, body):
        p = project(body.get("path"))
        return {**p, "programs": programs(p["folder"])}

    def build(self, body):
        p = project(body.get("path"))
        if p["kind"] == "SEGGER Embedded Studio":
            tool, name = studio(), body.get("configuration")
            if not tool:
                raise ValueError("SEGGER Embedded Studio isn't installed. Get it in Tools.")
            if name not in p["configurations"]:
                raise ValueError("Pick one of the project's configurations.")
            words = [tool, "-config", name, p["path"]]
        elif p["kind"]:
            words = next(w for k, w in KINDS.values() if k == p["kind"])
            if not find(words[0]):
                raise ValueError(f"{words[0]} isn't installed.")
            words = [find(words[0]), *words[1:]]
        else:
            raise ValueError("Mellobell doesn't know how to build this folder. Build it yourself, then pick the .elf file.")
        code, text = self.run(words, p["folder"], 600)
        return {"ok": code == 0, "command": " ".join([Path(words[0]).name, *words[1:]]), "problems": problems(text), "text": text[-20_000:], "programs": programs(p["folder"])}

    # The chip

    def target(self, body):
        chip, speed = str(body.get("chip") or ""), body.get("speed", 4000)
        if not CHIP.fullmatch(chip):
            raise ValueError("Type the chip's name as SEGGER lists it, such as STM32F407VG.")
        if speed not in SPEEDS:
            raise ValueError("Pick one of the speeds.")
        return chip, speed

    def commander(self, folder, chip, speed, lines):
        """Runs J-Link Commander on a script. Its output is the answer, since J-Link says there what went wrong."""
        tool = find("JLinkExe")
        if not tool:
            raise ValueError("J-Link isn't installed. Get it in Tools.")
        (folder / "run.jlink").write_text("\n".join([*lines, "exit"]) + "\n")
        words = [tool, "-NoGui", "1", "-ExitOnError", "1", "-device", chip, "-if", "SWD", "-speed", str(speed), "-autoconnect", "1", "-CommanderScript", "run.jlink"]
        code, text = self.run(words, folder, 180)
        wrong = re.search(r"^.*(?:Cannot connect|FAILED|Error|Could not|Failed to|Unknown command).*$", text, re.M)
        if code or wrong:
            raise ValueError(f"J-Link stopped: {(wrong[0].strip() if wrong else text.strip().splitlines()[-1] if text.strip() else 'no message')[:300]}")
        return text, " ".join(["JLinkExe", *words[1:]])

    def place(self):
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        folder = self.folder / name
        folder.mkdir(parents=True, mode=0o700)
        return name, folder

    def flash(self, body):
        chip, speed = self.target(body)
        source = Path(str(body.get("file") or ""))
        what = self.engine({"file": str(source)})
        spans = self.spans(what)
        with self.lock:
            name, folder = self.place()
            try:
                shutil.copyfile(source, folder / "program.elf")
                saves = [f"savebin before-{i}.bin, 0x{at:X}, 0x{size:X}" for i, (at, size) in enumerate(spans)] if body.get("keep", True) else []
                _, command = self.commander(folder, chip, speed, ["r", "h", *saves, "loadfile program.elf", "r", "g"])
                if any((folder / f"before-{i}.bin").stat().st_size != size for i, (_, size) in enumerate(spans) if saves):
                    raise ValueError("The new program is on the chip, but the old one wasn't kept whole. It can't be put back from here.")
            except (OSError, ValueError):
                # A program that J-Link did save is the only copy, so it stays.
                if not list(folder.glob("before-*.bin")):
                    shutil.rmtree(folder, ignore_errors=True)
                raise
            note = {"id": name, "at": datetime.now().isoformat(timespec="seconds"), "chip": chip, "speed": speed, "program": source.name, "flash": what["flash"], "ram": what["ram"], "before": spans if saves else []}
            (folder / "note.json").write_text(json.dumps(note))
        return {"flash": note, "command": command, "script": (folder / "run.jlink").read_text()}

    @staticmethod
    def spans(what):
        """Where the program goes in flash. Neighbours are joined, so the old program is read in few pieces."""
        out = []
        for at, size in what["loads"]:
            if what["processor"] == "Arm" and 0x20000000 <= at < 0x60000000:
                continue
            if out and at - (out[-1][0] + out[-1][1]) < 4096:
                out[-1][1] = max(out[-1][1], at + size - out[-1][0])
            else:
                out.append([at, size])
        if not out:
            raise ValueError("Nothing in this program goes to flash.")
        return out

    def note(self, body):
        name = str(body.get("id") or "")
        if not ID.fullmatch(name) or not (self.folder / name / "note.json").is_file():
            raise ValueError("That flash isn't kept here.")
        return self.folder / name, json.loads((self.folder / name / "note.json").read_text())

    def back(self, body):
        """Puts back what was on the chip before a flash."""
        folder, note = self.note(body)
        if not note["before"]:
            raise ValueError("The program before this one wasn't kept.")
        with self.lock:
            _, command = self.commander(folder, note["chip"], note["speed"], ["r", "h", *[f"loadbin before-{i}.bin, 0x{at:X}" for i, (at, _) in enumerate(note["before"])], "r", "g"])
        return {"command": command}

    def file(self, body):
        if body.get("id"):
            return str(self.note(body)[0] / "program.elf")
        return str(body.get("file") or "")

    def crash(self, body):
        text = str(body.get("text") or "")
        if not text.strip():
            raise ValueError("Paste the registers first.")
        return self.engine({"file": self.file(body), "crash": text[:200_000]})

    def catch(self, body):
        """Stops the chip and reads why it crashed. It stays stopped until it is reset."""
        chip, speed = self.target(body)
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            text, _ = self.commander(self.folder, chip, speed, ["h", "regs", "mem32 0xE000ED28, 5"])
            pointer = lambda n: (re.search(rf"\b{n}\s*=\s*([0-9A-Fa-f]{{8}})\b", text) or [None, None])[1]
            link = (re.search(r"R14\(LR\)\s*=\s*([0-9A-Fa-f]{8})", text) or [None, "0"])[1]
            # Bit 2 of the return value says which of the two stacks was in use.
            stack = pointer("PSP" if int(link, 16) & 4 else "MSP")
            if int(link, 16) < 0xFFFFFF00:
                raise ValueError("The chip isn't in a fault handler, so it hasn't crashed. It is stopped now. Reset it to go on.")
            if stack:
                more, _ = self.commander(self.folder, chip, speed, ["h", f"mem32 0x{stack}, 40"])
                text += "\nSTACK\n" + more[more.find("mem32"):]
        return {**self.engine({"file": self.file(body), "crash": text}), "text": text[-6000:]}

    def log(self, body):
        """The chip's own messages over SEGGER RTT, in the person's terminal and in a file that the window shows."""
        chip, speed = self.target(body)
        tool = find("JLinkRTTLogger")
        self.folder.mkdir(parents=True, exist_ok=True)
        if tool:
            words = ("JLinkRTTLogger", "-Device", chip, "-If", "SWD", "-Speed", str(speed), "-RTTChannel", "0", "log.txt")
        elif find("probe-rs"):
            words = ("probe-rs", "attach", "--chip", chip, self.file(body))
        else:
            raise ValueError("J-Link isn't installed. Get it in Tools.")
        (self.folder / "log.txt").unlink(missing_ok=True)
        self.terminal(words, self.folder)
        return {"command": " ".join(words), "file": bool(tool)}

    def said(self, _):
        place = self.folder / "log.txt"
        if not place.is_file():
            return {"text": ""}
        with place.open("rb") as f:
            f.seek(max(0, place.stat().st_size - 60_000))
            return {"text": f.read().decode(errors="replace")}

    def do(self, body):
        what = {"open": self.open, "build": self.build, "look": lambda b: self.engine({"file": self.file(b)}), "flash": self.flash, "back": self.back, "crash": self.crash, "catch": self.catch, "log": self.log, "said": self.said}.get(body.get("do"))
        if not what:
            raise ValueError("Unknown action")
        return what(body)
