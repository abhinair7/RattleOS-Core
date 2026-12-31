"""Carries Rattle OS, Ollama, models and AI tools to a computer that never gets online, on a USB stick or any other folder.

`make` copies what is on this computer already. Only AI tools have to come from the internet, once, in the versions that Rattle OS was
tested with. SHA256SUMS lists every file. The kit's mark is the start of that list's own SHA-256, so whoever compares the mark on both
computers has compared every byte in between. `take` copies a file and checks the copy, so nothing can change it after the check.

Someone without Rattle OS checks a kit with two commands that every computer has:  shasum -a 256 SHA256SUMS  and  shasum -a 256 -c SHA256SUMS
"""

from datetime import date
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infra import install, export_guard  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CHECKER, SHIP = ".build/cargo/release/antt", ".build/cargo-ship/release/antt"  # The second is built for others, without the paths of this computer.
LIBRARY = "references/rattle"
LIST, ABOUT, START = "SHA256SUMS", "kit.json", "START HERE.txt"
HUB = "registry.ollama.ai"
APP = Path("/Applications/Ollama.app")
MODEL = re.compile(r"[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*){0,2}:[a-z0-9][a-z0-9._-]*", re.I)
BLOB = re.compile(r"sha256-[0-9a-f]{64}")
CHUNK = 1 << 22
SAID = """Rattle OS, on a computer without internet

1. Check the kit. In a terminal, in this folder:
       shasum -a 256 SHA256SUMS
   The first characters have to be the mark that the other computer showed: {mark}
       shasum -a 256 -c SHA256SUMS
   Every line has to end in OK.
2. Copy RattleOS.zip to this computer, open it, and start Rattle OS.
3. In Rattle OS, open Connections, then "Models on this computer", then "Take from a stick".
   Or in a terminal, in the Rattle OS folder:  ./rattleos kit take "PATH OF THIS FOLDER"
"""


class Stopped(Exception):
    pass


def root():
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models").expanduser()


def gb(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e8 else f"{max(size, 1e5) / 1e6:.1f} MB"


INVENTORY = "release-files.json"


def shipped():
    """Only tracked source or the original packaged inventory, never arbitrary neighboring files."""
    if not (ROOT / ".git").exists():
        inventory = ROOT / INVENTORY
        if not inventory.is_file() or inventory.is_symlink() or inventory.stat().st_size > 1000000:
            raise ValueError("Missing release inventory. Use a fresh Rattle OS download to make the kit.")
        names = json.loads(inventory.read_text())
        if (not isinstance(names, list) or not all(isinstance(n, str) for n in names)
                or CHECKER not in names or "launch.py" not in names or INVENTORY in names
                or len(set(names)) != len(names)):
            raise ValueError("Invalid release inventory.")
        return {n: ROOT / n for n in names}
    if subprocess.check_output(["git", "ls-files", "-o", "-z", "--exclude-standard"], cwd=ROOT):
        raise ValueError("Untracked files found. Build from a clean checkout.")
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    names = [os.fsdecode(n) for n in paths.split(b"\0") if n]
    files = {n: ROOT / n for n in names}
    files[CHECKER] = ROOT / (SHIP if (ROOT / SHIP).is_file() else CHECKER)
    files.update({n: ROOT / n for n in (f"{LIBRARY}/LICENSE", f"{LIBRARY}/NOTICE", f"{LIBRARY}/antt/lib/antt-project.json")})
    files.update({p.relative_to(ROOT).as_posix(): p for part in ("src", "native") for p in (ROOT / LIBRARY / "antt/lib" / part).rglob("*") if p.is_file()})
    return files


# Making one

def manifest(name):
    """Where Ollama keeps its description of a model, relative to its folder."""
    if not isinstance(name, str) or not MODEL.fullmatch(name):
        raise ValueError(f"{str(name)[:80]} isn't the name of a model, such as qwen2.5:7b.")
    maker, tag = name.rsplit(":", 1)
    parts = maker.split("/")
    parts = [HUB, "library", *parts] if len(parts) == 1 else [HUB, *parts] if len(parts) == 2 else parts
    return Path("manifests", *parts, tag)


def layers(raw):
    """The files that a model consists of, from its description."""
    held = json.loads(raw)
    out = [str(p["digest"]).replace(":", "-") for p in [held["config"], *held["layers"]]]
    if not all(BLOB.fullmatch(d) for d in out):
        raise ValueError("The description of this model names files that can't be right.")
    return dict.fromkeys(out)


def models():
    """The models that Ollama keeps on this computer, whether or not it is running."""
    out, top = [], root() / "manifests"
    for path in sorted(top.rglob("*")) if top.is_dir() else ():
        host, *maker, model, tag = path.relative_to(top).parts if path.is_file() and len(path.relative_to(top).parts) > 2 else (None, None, None)
        name = f"{model}:{tag}" if [host, *maker] == [HUB, "library"] else "/".join([*([] if host == HUB else [host]), *maker, model]) + f":{tag}" if host else ""
        if not MODEL.fullmatch(name) or name.startswith("rattleos-") or manifest(name) != path.relative_to(root()):
            continue
        try:
            out.append({"name": name, "size": sum(f["size"] for f in json.loads(path.read_bytes())["layers"])})
        except (ValueError, KeyError, TypeError):
            continue
    return out


def model_files(names):
    out = {}
    for name in names:
        place = manifest(name)
        if not (root() / place).is_file():
            raise ValueError(f"{name} isn't on this computer. Download it first, in Connections.")
        for blob in layers((root() / place).read_bytes()):
            out[f"models/blobs/{blob}"] = root() / "blobs" / blob
        out[f"models/{place.as_posix()}"] = root() / place
    missing = [p for p in out.values() if not p.is_file()]
    if missing:
        raise ValueError(f"Parts of a model are missing on this computer ({missing[0].name[:20]}…). Download it again.")
    return out


def copy(source, target, say=lambda n: None, stopped=lambda: False):
    """Copy a file and give the SHA-256 of what was written. The copy only gets its name once it is whole."""
    target.parent.mkdir(parents=True, exist_ok=True)
    draft, seen = target.with_name(target.name + ".part"), hashlib.sha256()
    try:
        with open(source, "rb") as here, open(draft, "wb") as there:
            while part := here.read(CHUNK):
                if stopped():
                    raise Stopped("Stopped. What was copied so far is still there.")
                there.write(part)
                seen.update(part)
                say(len(part))
            there.flush()
            os.fsync(there.fileno())
        os.replace(draft, target)
    except OSError as error:
        if error.errno in (errno.EFBIG, errno.EINVAL):
            raise ValueError("This stick can't hold a file of more than 4 GB, because it is formatted as FAT32. Format it as exFAT, or use another one.") from None
        if error.errno == errno.ENOSPC:
            raise ValueError("The stick is full.") from None
        raise
    finally:
        draft.unlink(missing_ok=True)
    return seen.hexdigest()


def packed(tools, folder, say):
    """One file with the packages of these AI tools. This is the only part that needs the internet."""
    with tempfile.TemporaryDirectory() as room:
        room = Path(room).resolve()  # npm takes a folder that is reached through a link for another package.
        store = room / "store"
        for name in tools:
            say(f"Fetching {name}")
            install.install(room / "try", name, store)
        if any(install.TOOLS[name][0] == "npm" for name in tools):
            say("Fetching Node")
            install.bring_node(store)
        uv = shutil.which("uv")
        if uv and any(install.TOOLS[name][0] == "uv" for name in tools):
            (store / "bin").mkdir(exist_ok=True)
            shutil.copy(os.path.realpath(uv), store / "bin/uv")
        for link in store.rglob("*"):  # A link that names this computer's folders would lead nowhere on another one.
            if link.is_symlink() and os.path.isabs(leads := os.readlink(link)):
                link.unlink()
                if Path(os.path.realpath(leads)).is_relative_to(store.resolve()):
                    link.symlink_to(os.path.relpath(os.path.realpath(leads), link.parent.resolve()))
        with tarfile.open(folder / "tools.tar", "w") as out:
            out.add(store, "store")


def make(folder, models=(), app=True, tools=(), say=lambda text, done=0, total=0: None, stopped=lambda: False):
    """Fill a folder. Gives the kit's mark, which a person compares on the other computer."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise ValueError("That folder isn't there. Plug the stick in, or make the folder first.")
    unknown = set(tools) - set(install.TOOLS)
    if unknown:
        raise ValueError(f"There is no tool called {sorted(unknown)[0]}.")
    folder = folder / "RattleOS kit"
    project = shipped()
    files = model_files(models)
    sums = {}
    size = sum(p.stat().st_size for p in files.values())
    again = sum((folder / n).stat().st_size for n in files if (folder / n).is_file())
    # Ollama itself is about 0.7 GB, half of that when packed, and Rattle OS less than 0.2.
    need = size - again + (900_000_000 if app and APP.is_dir() else 300_000_000)
    room = shutil.disk_usage(folder.parent)
    if room.free < need:
        raise ValueError(f"This needs {gb(need)}, and the stick has {gb(room.free)} free.")
    folder.mkdir(exist_ok=True)
    (folder / LIST).unlink(missing_ok=True)  # An old list would vouch for new files, or for half of them.
    done = 0

    def moved(n):
        nonlocal done
        done += n
        say("Copying models", done, size)

    for name, source in files.items():
        blob, there = Path(name).name, folder / name
        if BLOB.fullmatch(blob) and there.is_file() and there.stat().st_size == source.stat().st_size and summed(there, moved, stopped) == blob[7:]:
            sums[name] = blob[7:]
            continue
        sums[name] = copy(source, there, moved, stopped)
        if BLOB.fullmatch(blob) and sums[name] != blob[7:]:
            there.unlink()
            raise ValueError("A model on this computer is damaged. Remove it and download it again.")
    say("Packing RattleOS")
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        candidate = Path(temp) / "RattleOS.zip"
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as out:
            for name, path in sorted(project.items()):
                export_guard.archive_entry(out, ROOT, name, path)
            out.writestr("RattleOS-Core/" + INVENTORY, json.dumps(sorted(project)))
        candidate.replace(folder / "RattleOS.zip")
    ollama = None
    if app and APP.is_dir():
        say("Packing Ollama")
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(APP), str(folder / "Ollama.zip")], check=True, capture_output=True, timeout=600)
        ollama = version()
    if tools:
        packed(tools, folder, say)
    if stopped():
        raise Stopped("Stopped. What was copied so far is still there.")
    (folder / ABOUT).write_text(json.dumps({"made": date.today().isoformat(), "system": install.system(), "models": sorted(models), "tools": sorted(tools), "ollama": ollama}, indent=2) + "\n")
    for name in (ABOUT, "RattleOS.zip", *(["Ollama.zip"] if ollama else []), *(["tools.tar"] if tools else [])):
        say(f"Checking {name}")
        sums[name] = summed(folder / name, stopped=stopped)
    (folder / LIST).write_text("".join(f"{sums[n]}  {n}\n" for n in sorted(sums)))
    mark = marked(folder)
    (folder / START).write_text(SAID.format(mark=mark))
    return {"mark": mark, "folder": str(folder), "size": sum((folder / n).stat().st_size for n in sums)}


def version():
    try:
        done = subprocess.run([str(APP / "Contents/Resources/ollama"), "--version"], capture_output=True, text=True, timeout=10)
        return (re.findall(r"\d+\.\d+\.\d+", done.stdout + done.stderr) or ["of an unknown version"])[-1]
    except (OSError, subprocess.TimeoutExpired):
        return "of an unknown version"


# Taking it in

def summed(path, say=lambda n: None, stopped=lambda: False):
    seen = hashlib.sha256()
    with open(path, "rb") as f:
        while part := f.read(CHUNK):
            if stopped():
                raise Stopped("Stopped.")
            seen.update(part)
            say(len(part))
    return seen.hexdigest()


def spaced(digest):
    return " ".join(digest[i:i + 4] for i in range(0, 20, 4))


def marked(folder):
    return spaced(hashlib.sha256((folder / LIST).read_bytes()).hexdigest())


def listed(raw):
    """What the list says, and nothing that could land outside of the places a kit has."""
    out = {}
    for line in raw.decode("ascii").splitlines():
        digest, _, name = line.partition("  ")
        parts = PurePosixPath(name).parts
        fits = name in (ABOUT, "RattleOS.zip", "Ollama.zip", "tools.tar") or parts[:2] == ("models", "blobs") and len(parts) == 3 and BLOB.fullmatch(parts[2]) and parts[2][7:] == digest \
            or parts[:2] == ("models", "manifests") and len(parts) == 6 and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", p) for p in parts)
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or not fits or name in out:
            raise ValueError("The kit's list holds something that no kit has. Don't use it.")
        out[name] = digest
    return out


def look(folder):
    """What a kit says it holds. Nothing of it is used before a person has compared the mark."""
    folder = Path(folder).expanduser()
    folder = folder if (folder / LIST).is_file() else folder / "RattleOS kit"
    if not (folder / LIST).is_file():
        raise ValueError("There is no finished kit in that folder.")
    raw = (folder / LIST).read_bytes()
    if len(raw) > 4_000_000:
        raise ValueError("The kit's list is too long to be right.")
    files = listed(raw)
    about = (folder / ABOUT).read_bytes()[:100_000]
    if hashlib.sha256(about).hexdigest() != files.get(ABOUT):
        raise ValueError("The kit was changed after it was made. Don't use it.")
    held = json.loads(about)
    size = sum((folder / n).stat().st_size for n in files if (folder / n).is_file())
    return {**{k: held.get(k) for k in ("made", "system", "models", "tools", "ollama")}, "mark": spaced(hashlib.sha256(raw).hexdigest()), "folder": str(folder), "size": size, "files": files, "fits": held.get("system") == install.system()}


def take(folder, mark, say=lambda text, done=0, total=0: None, stopped=lambda: False, apps=Path("/Applications")):
    """Bring everything in the kit to this computer. `mark` is what a person compared, so a stick that was swapped in between is refused."""
    held = look(folder)
    if "".join(str(mark).split()).lower() != held["mark"].replace(" ", ""):
        raise ValueError("The mark isn't the one from the other computer. Don't use this kit.")
    folder, files, done, out = Path(held["folder"]), held["files"], 0, {"models": [], "tools": [], "ollama": ""}
    total = sum((folder / n).stat().st_size for n in files if n.startswith("models/") and (folder / n).is_file())
    if shutil.disk_usage(Path.home()).free < total + 2_000_000_000:
        raise ValueError(f"This needs {gb(total + 2_000_000_000)} on this computer.")

    def moved(n):
        nonlocal done
        done += n
        say("Copying and checking", done, total)

    def bring(name, target):
        if copy(folder / name, target, moved, stopped) != files[name]:
            target.unlink(missing_ok=True)
            raise ValueError(f"{name} isn't what the list says. It was thrown away. Make the kit again.")

    try:
        blobs = [n for n in files if n.startswith("models/blobs/")]
        for name in blobs:
            target = root() / name[len("models/"):]
            if target.is_file() and target.stat().st_size == (folder / name).stat().st_size and summed(target, moved, stopped) == files[name]:
                continue
            bring(name, target)
        # The descriptions come last, so that Ollama never sees a model before all of it is here.
        for name in sorted(set(files) - set(blobs)):
            if not name.startswith("models/manifests/"):
                continue
            with tempfile.TemporaryDirectory() as room:
                bring(name, Path(room) / "one")
                if not all(f"models/blobs/{b}" in files for b in layers((Path(room) / "one").read_bytes())):
                    raise ValueError("A model in the kit isn't complete. Make the kit again.")
                target = root() / name[len("models/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(Path(room) / "one"), target)
            *_, maker, model, tag = PurePosixPath(name).parts
            out["models"].append(f"{'' if maker == 'library' else maker + '/'}{model}:{tag}")
        if "Ollama.zip" in files and held["fits"]:
            if (apps / "Ollama.app").exists():
                out["ollama"] = "Ollama was here already."
            else:
                say("Unpacking Ollama")
                with tempfile.TemporaryDirectory(dir=apps) as room:
                    bring("Ollama.zip", Path(room) / "Ollama.zip")
                    subprocess.run(["/usr/bin/ditto", "-x", "-k", str(Path(room) / "Ollama.zip"), room], check=True, capture_output=True, timeout=600)
                    os.rename(Path(room) / "Ollama.app", apps / "Ollama.app")
                out["ollama"] = "Open Ollama once, from Applications."
        if "tools.tar" in files and held["fits"]:
            say("Unpacking the tools")
            with tempfile.TemporaryDirectory(dir=install.KIT.parent if install.KIT.parent.is_dir() else None) as room:
                bring("tools.tar", Path(room) / "tools.tar")
                with tarfile.open(Path(room) / "tools.tar") as box:
                    for m in box:
                        leads = PurePosixPath(m.name).parent / m.linkname if m.issym() else PurePosixPath(m.linkname)
                        if m.name.startswith("/") or ".." in PurePosixPath(m.name).parts or not (m.isfile() or m.isdir() or m.issym() or m.islnk()) or (m.issym() or m.islnk()) and (m.linkname.startswith("/") or os.path.normpath(str(leads)).startswith("..")):
                            raise ValueError("The kit's tools hold a file that would land somewhere else. Don't use it.")
                    box.extractall(room)
                # Tools that an earlier kit brought may still run on its Python, so that one stays.
                for old in (install.KIT / "python").iterdir() if (install.KIT / "python").is_dir() else ():
                    new = Path(room) / "store/python" / old.name
                    if not new.exists() and not new.is_symlink():
                        new.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(old), new)
                shutil.rmtree(install.KIT, ignore_errors=True)
                install.KIT.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(Path(room) / "store"), install.KIT)
            out["tools"] = held["tools"] or []
    except FileNotFoundError as error:
        raise ValueError(f"A file of the kit is missing: {Path(str(error.filename)).name[:60]}. Make the kit again.") from None
    return out


class Carrier:
    """Makes or takes a kit for the desktop, one at a time, while a person watches."""

    def __init__(self):
        self.lock, self.state, self.cancel = threading.Lock(), {"busy": False}, threading.Event()

    def do(self, body):
        what = body.get("do")
        if what == "look":
            seen = look(self.folder(body))
            return {**self.state, "seen": {k: v for k, v in seen.items() if k != "files"}}
        if what == "stop":
            self.cancel.set()
        elif what in ("make", "take"):
            self.start(what, body)
        elif what not in ("view", "state"):
            raise ValueError("Unknown request")
        return self.state if what != "view" else {**self.state, "places": places(), "models": models(), "tools": sorted(install.TOOLS), "app": APP.is_dir()}

    @staticmethod
    def folder(body):
        folder = body.get("folder")
        if not isinstance(folder, str) or not folder.startswith("/") or len(folder) > 1000:
            raise ValueError("Pick the stick or folder.")
        return folder

    def start(self, what, body):
        folder = self.folder(body)
        with self.lock:
            if self.state["busy"]:
                raise ValueError("A kit is being worked on. Wait for it or stop it.")
            self.cancel.clear()
            self.state = {"busy": True, "what": what, "said": "Starting", "done": 0, "total": 0}
        now = self.state

        def say(text, done=0, total=0):
            now.update(said=text, done=done, total=total)

        def work():
            try:
                if what == "make":
                    now["out"] = make(folder, [str(m) for m in body.get("models") or []], body.get("app") is not False, [str(t) for t in body.get("tools") or []], say, self.cancel.is_set)
                else:
                    now["out"] = take(folder, body.get("mark"), say, self.cancel.is_set)
                now.update(said="Done", done=1, total=1)
            except (ValueError, Stopped, RuntimeError) as error:
                now.update(failed=True, said=str(error))
            except (OSError, subprocess.SubprocessError, tarfile.TarError) as error:
                now.update(failed=True, said=f"It couldn't be finished: {type(error).__name__}. Check the stick and try again.")
            finally:
                now["busy"] = False

        threading.Thread(target=work, daemon=True).start()


def places():
    """Sticks and other drives that are plugged in now."""
    spots = [Path("/Volumes")] if sys.platform == "darwin" else [Path("/media") / (os.environ.get("USER") or "-"), Path("/run/media") / (os.environ.get("USER") or "-")]
    out = []
    for spot in spots:
        for p in sorted(spot.iterdir()) if spot.is_dir() else ():
            if p.is_dir() and not p.is_symlink() and os.access(p, os.W_OK) and not p.name.startswith("."):
                out.append({"name": p.name, "path": str(p), "free": shutil.disk_usage(p).free, "kit": (p / "RattleOS kit" / LIST).is_file()})
    return out
