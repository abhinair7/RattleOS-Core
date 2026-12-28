"""The company on a stick: its files are split between this computer and a USB stick, and neither says anything by itself.

`rattleos-engine split` does the splitting. See engine/src/split.rs for how, and kernel/proofs/Split.antt for why one place says nothing.
Here is the rest. The files are only ever whole in memory. When the stick goes, the memory is given back, and RattleOS starts again and
waits for it. A change that a person made counts once it is on both places. What programs write by themselves follows within two seconds.
"""

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from infra import kit
from . import gateway, guard
from .bases import ENGINE
from .policy import PROJECT

FOLDER, BEFORE = "RattleOS stick", "before the stick"
COMPANY, LOOKS = "company", "desktop.json"
NAMES = {"ab": "this computer", "bc": "the stick", "ca": "the spare"}
SPARE = 60  # Seconds between two rounds of bringing a spare up to date that stays plugged in.


def part(folder):
    """What a place holds, from the names and the first bytes of its lists. None if it holds nothing of RattleOS."""
    folder, out = Path(folder), None
    try:
        for held in sorted(p for p in folder.iterdir() if len(p.name) == 32 and p.is_dir()):
            for file in sorted(held.glob("*.parts")):
                with open(file, "rb") as source:
                    head = source.read(7)
                if head[:4] == b"RSp1" and head[5:].decode("ascii", "replace") in NAMES:
                    out = {"set": held.name, "holds": head[5:].decode(), "at": file.stat().st_mtime}
    except OSError:
        return None
    return out


def size(folders, leave=()):
    return sum(f.stat().st_size for top in folders for f in Path(top).rglob("*") if f.is_file() and not f.is_symlink() and not any(Path(x) in f.parents for x in leave))


def memory():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def swap():
    """Whether memory may reach a disk that isn't encrypted. A Mac encrypts what it swaps."""
    if sys.platform == "darwin":
        return False
    try:
        return any("/dev/dm-" not in line and "/dev/zram" not in line for line in Path("/proc/swaps").read_text().splitlines()[1:])
    except OSError:
        return False


def room(base, name):
    """Where the open files are."""
    return Path(base) / "open" if guard.MAC else Path("/dev/shm") / f"rattleos-{os.getuid()}-{name}"


def unseen(base, profiles, sticks):
    """While the files are open in memory, the folders they came from stay closed to every tool: this computer's own, with the parts and what
    was there before, all its profiles, and the sticks. A tool still reads its own program there, because that is named to it."""
    return [str(p) for p in (base, profiles, *sticks)]


def private(folder):
    """Close a folder, and every folder in it, to everyone else."""
    for one in (folder, *(p for p in Path(folder).rglob("*") if p.is_dir() and not p.is_symlink())):
        os.chmod(one, 0o700)


def opened(base, name):
    """The folder with this company's files, for another program than the desktop. On a stick, they are only there while the desktop has them open."""
    base = Path(base).expanduser().resolve()
    if part(base / "parts") is None:
        return base
    files = room(base, name)
    if not guard.mine(files) or not (files / "RattleOS" / COMPANY / "company.sqlite").is_file():
        raise ValueError("Your records are on a stick. Plug it in with RattleOS running, and try again.")
    gateway.PROFILES, gateway.HIDE = files / "profile", unseen(base, gateway.PROFILES, [Path(s["path"]) / FOLDER for s in kit.places()])
    tempfile.tempdir = os.environ["TMPDIR"] = os.environ["SQLITE_TMPDIR"] = str(files / "tmp")
    return files / "RattleOS"


class Stick:
    """`opened(home)` starts the desktop on open files, and `closed()` ends it. `again(said)` starts RattleOS anew."""

    def __init__(self, base, name, opened, closed, again, places=kit.places, engine=ENGINE):
        self.base, self.name, self.places, self.engine = Path(base).resolve(), name, places, engine
        self.opened, self.closed, self.anew, self.over = opened, closed, again, False
        self.here, self.profile = self.base / "parts", gateway.PROFILES / name
        self.room = room(self.base, name)
        self.child, self.guard, self.talk, self.turn = None, None, threading.Lock(), threading.RLock()
        self.state, self.pair, self.said, self.trouble, self.old, self.tried = "closed", None, "", None, None, None
        self.last, self.count, self.spared, self.waits, self.ending, self.disk = None, 0, 0, False, False, None
        self.usual = {name: os.environ.get(name) for name in ("TMPDIR", "SQLITE_TMPDIR")}

    def split(self):
        """Whether the company is on two places. If the power went while it was moved there or back, both kinds are here, and the whole files count."""
        return part(self.here) is not None and not (self.base / COMPANY / "company.sqlite").is_file()

    def again(self, given):
        if not self.over:
            self.anew(given)

    def finish(self):
        """RattleOS was asked to end, and nothing may start it again."""
        self.over = self.ending = True
        with self.turn:
            if self.state == "open":
                self.closed()
                self.shut()

    # The engine

    def ask(self, **given):
        with self.talk:
            if not self.child or self.child.poll() is not None:
                self.child = subprocess.Popen([str(self.engine), "split"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True)
            try:
                self.child.stdin.write(json.dumps(given, default=str) + "\n")
                self.child.stdin.flush()
                said = json.loads(self.child.stdout.readline() or '{"error": "The part of RattleOS that splits files stopped."}')
            except (OSError, ValueError):
                said = {"error": "The part of RattleOS that splits files stopped."}
        if "error" in said:
            raise ValueError(said["error"])
        return said

    def end(self):
        if self.child:
            self.child.stdin.close()
            self.child.wait(20)
            self.child.stdout.close()
            self.child = None

    def take(self, inside=True):
        home, gate = (self.room / "RattleOS", self.room / "profile" / self.name) if inside else (self.base, self.profile)
        return {"take": {"records": str(home), "gate": str(gate)}, "only": [f"records/{COMPANY}", f"records/{LOOKS}"], "leave": ["gate/tools", f"gate/{BEFORE}"]}

    # Which places there are

    def sticks(self):
        """What is plugged in, with what each one holds."""
        mine, out = part(self.here), []
        for spot in self.places():
            held = part(Path(spot["path"]) / FOLDER)
            out.append({**spot, "holds": held and held["holds"], "set": held and held["set"], "ours": bool(held and mine and (Path(spot["path"]) / FOLDER / mine["set"]).is_dir())})
        return out

    def find(self):
        return next(iter(self.pairs()), None)

    def pairs(self):
        """Every two places that belong together: this computer and a stick, or two sticks on a computer that knows nothing yet."""
        mine, sticks = part(self.here), [s for s in self.sticks() if s["holds"]]
        folder = lambda s: Path(s["path"]) / FOLDER
        if mine:
            fits = sorted((s for s in sticks if s["ours"] and s["holds"] != mine["holds"]), key=lambda s: s["holds"] != "bc")
            return [(self.here, folder(s)) for s in fits]
        return [(folder(one), folder(two)) for one in sticks for two in sticks if one["holds"] < two["holds"] and (folder(two) / one["set"]).is_dir()]

    def come(self):
        """Open the company with what is plugged in. An older copy only counts if there is nothing newer beside it."""
        found = None
        for pair in self.pairs():
            self.enter(pair)
            if self.state == "open":
                return
            found = found or (self.old, self.trouble)
        self.old, self.trouble = found or (None, None)

    # Opening

    def furnish(self):
        """The disk in memory, with the folders that RattleOS works in."""
        kept = sum(f.stat().st_size for f in Path(self.pair[0]).rglob("*.parts")) / 2 if self.pair else size([self.base / COMPANY, self.profile], [self.profile / "tools"])
        if kept > memory() / 4:
            raise ValueError(f"The records take {kit.gb(kept)}, which is too much to hold in this computer's memory.")
        guard.wipe(self.room)
        guard.make(self.room, int(max(1 << 30, 4 * kept)))
        take = self.take()["take"]
        for folder in (*take.values(), self.room / "tmp"):
            Path(folder).mkdir(mode=0o700, parents=True)

    def enter(self, pair, accept=None):
        """Open the files from two places and start the desktop on them."""
        with self.turn:
            self.pair, self.old, self.trouble = pair, None, None
            try:
                self.furnish()
                said = self.ask(do="open", places=[str(p) for p in pair], accept=accept, **self.take())
                if "old" in said:
                    self.old = {**said["old"], "with": part(pair[1])["holds"], "here": part(pair[0])["holds"]}
                elif not self.split():  # A computer that is new to this company gets the part that the two sticks don't have.
                    self.ask(do="spare", path=str(self.here))
                    said = self.ask(do="open", places=[str(self.here), str(pair[0])], **self.take())
                    self.pair = self.here, pair[0]
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                self.trouble = str(error)
            if self.old or self.trouble:
                self.end()
                guard.wipe(self.room)
                self.pair = None
                return
            self.guard = subprocess.Popen([sys.executable, "-I", guard.__file__, str(self.room), str(self.pair[1])], stdin=subprocess.PIPE, start_new_session=True)
            tools, gate = self.profile / "tools", self.room / "profile" / self.name
            tools.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.aside()
            (gate / "tools").symlink_to(tools)  # Programs, which can be had again. They would only fill the memory.
            gateway.PROFILES, gateway.HIDE = self.room / "profile", unseen(self.base, self.profile.parent, [self.pair[1]])
            tempfile.tempdir = os.environ["TMPDIR"] = os.environ["SQLITE_TMPDIR"] = str(self.room / "tmp")
            self.disk, self.last, self.count = os.stat(self.pair[1]).st_dev, time.time(), said["save"]
            if said.get("cut"):
                self.said = "RattleOS was stopped during its last save, so the very last change isn't here."
            self.opened(self.room / "RattleOS")
            self.state = "open"

    @staticmethod
    def mark(place):
        try:
            return str(place), os.stat(place).st_dev, max((f.stat().st_mtime for f in Path(place).rglob("*.parts")), default=0)
        except OSError:
            return str(place), None, 0

    # While it is open

    def there(self):
        return self.pair is not None and self.pair[1].is_dir() and os.stat(self.pair[1]).st_dev == self.disk

    def save(self):
        """After something changed. Raises if it isn't on both places now."""
        if self.state != "open":
            return
        with self.turn:
            try:
                said = self.ask(do="save")
            except ValueError as error:
                self.trouble = f"The last change isn't on the stick yet. {error}"
                raise ValueError(f"It was done, but it isn't on the stick yet. {error}") from None
            self.trouble, self.count = None, said["save"]
            if not said.get("same"):
                self.last = said["at"]

    def spare(self, folder=None):
        """Bring a spare up to date, or make one."""
        if folder is None:
            found = [s for s in self.sticks() if s["ours"] and s["holds"] not in {part(p)["holds"] for p in self.pair}]
            if not found:
                return
            folder = found[0]["path"]
        self.ask(do="spare", path=str(Path(folder) / FOLDER))
        self.spared = time.monotonic()

    def noted(self):
        """When the spare was last brought up to date, and whether it is now."""
        try:
            said = json.loads((self.here / "spare.json").read_text())
            return {"at": said["at"], "same": said["save"] == self.count} if said["set"] == part(self.here)["set"] else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def watch(self):
        """Opens when the stick comes, saves while it is there, and closes when it goes."""
        seen, saved, away = None, 0, False
        while not self.ending:
            time.sleep(.5)
            if self.ending:
                break
            try:
                if self.state == "closed":
                    marks = [[self.mark(p) for p in pair] for pair in self.pairs()]
                    if not marks:
                        self.waits, self.tried, self.old, away = False, None, None, True
                    elif self.split() and not self.waits and marks != self.tried:  # What was tried before is only tried again once it changed.
                        self.said = "" if away else self.said  # Why it closed is old news once the stick is back.
                        self.tried = marks
                        self.come()
                elif self.state == "open":
                    if not self.there():
                        self.leave("The stick was pulled out, so everything was closed.")
                    elif time.monotonic() - saved > 2:
                        saved = time.monotonic()
                        self.save()
                        plugged = {s["path"] for s in self.sticks()}
                        if plugged != seen or time.monotonic() - self.spared > SPARE and not (self.noted() or {}).get("same"):
                            seen = plugged
                            self.spare()
            except (ValueError, OSError) as error:
                self.trouble = self.trouble or str(error)

    def leave(self, said, waits=False):
        """End everything that has a file open, give the memory back and start again."""
        with self.turn:
            if self.over:
                return
            self.state, self.said = "closing", said
            self.closed()
            if self.there():
                try:
                    self.ask(do="save")
                except ValueError as error:
                    self.said = f"{said} The last change isn't on the stick. {error}"
            self.shut()
            self.again({"said": self.said, "waits": waits})

    def shut(self):
        """Before RattleOS ends."""
        self.ending = True
        for name, value in self.usual.items():  # The RattleOS that comes next finds this computer's own folder again.
            os.environ.pop(name, None) if value is None else os.environ.update({name: value})
        if self.pair is None:
            return
        try:
            self.end()
        except (OSError, subprocess.SubprocessError):
            self.child.kill()
        self.pair = None
        guard.wipe(self.room)
        if self.guard:
            self.guard.stdin.close()
            self.guard.wait(30)

    def noise(self, most=1 << 15):
        """The first bytes of this computer's part, as they are."""
        files = sorted(self.here.rglob("*.parts"))
        if not files:
            return None
        with open(files[-1], "rb") as source:
            source.seek(32)
            return base64.b64encode(source.read(most)).decode()

    # What a person decides

    def chosen(self, body):
        folder = body.get("stick")
        spots = {s["path"]: s for s in self.sticks()}
        if folder not in spots:
            raise ValueError("Plug the stick in, and pick it.")
        return spots[folder]

    def fits(self, spot, need):
        if spot["free"] < 4 * need + (1 << 26):
            raise ValueError(f"{spot['name']} has {kit.gb(spot['free'])} free. This needs {kit.gb(4 * need + (1 << 26))}.")

    def move(self, spot):
        """Split the company's folder for the first time. The folder stays as it was, under another name, until a person removes it."""
        target, before = Path(spot["path"]) / FOLDER, self.base / f"{COMPANY} {BEFORE}"
        if before.exists():  # From the first time, if the company went back to whole files since then.
            before = self.base / f"{before.name} {time.strftime('%Y-%m-%d %H.%M.%S')}"
        moved = []
        try:
            self.closed()
            shutil.rmtree(self.here, ignore_errors=True)  # Left from an earlier try that the power ended.
            self.said = "Splitting your records"
            plain = self.take(False)
            self.ask(do="begin", places=[{"path": str(self.here), "holds": "ab"}, {"path": str(target), "holds": "bc"}], **plain)
            for _ in range(10):  # Until nothing writes to them any more.
                if self.ask(do="save").get("same"):
                    break
            else:
                raise ValueError("Another program keeps writing to your records. Close it and try again.")
            self.said = "Opening them again, to compare every byte"
            self.pair = self.here, target
            self.furnish()
            self.ask(do="open", places=[str(self.here), str(target)], **self.take())
            self.compare(self.take(False), self.take())
            os.rename(self.base / COMPANY, before)  # From here on, the two places count.
            moved.append((before, self.base / COMPANY))
            self.aside(moved)
            said = "Your records are on two places now. Neither of them says anything by itself."
        except Exception as error:  # Whatever went wrong, the company is where it was before.
            for now, was in reversed(moved):
                os.rename(now, was)
            self.end()
            shutil.rmtree(self.here, ignore_errors=True)
            shutil.rmtree(target, ignore_errors=True)
            said = f"Nothing was changed. {error}"
        self.shut()
        self.again({"said": said, "waits": False})

    def olds(self):
        """The company's folders from before it was moved."""
        return sorted(p for p in self.base.glob(f"{COMPANY} {BEFORE}*") if p.is_dir())

    def aside(self, moved=None):
        """What the profile still has in whole files goes to the folder that a person can remove."""
        old = self.profile / BEFORE
        for held in list(self.profile.iterdir()) if self.profile.is_dir() else ():
            if held.name not in ("tools", BEFORE):
                old.mkdir(mode=0o700, exist_ok=True)
                to = old / held.name
                if to.exists():
                    to = old / f"{held.name} {time.time():.0f}"
                os.rename(held, to)
                if moved is not None:
                    moved.append((to, held))

    @staticmethod
    def compare(one, two):
        """Every file of the first is in the second, with the same bytes, and there is nothing else."""
        under = lambda full, tops: any(full == x or full.startswith(x + "/") for x in tops)

        def files(take):
            out = {}
            for name, top in take["take"].items():
                few = [x for x in take["only"] if x.startswith(f"{name}/")]
                for f in Path(top).rglob("*") if Path(top).is_dir() else ():
                    full = f"{name}/{f.relative_to(top).as_posix()}"
                    if f.is_file() and not f.is_symlink() and not under(full, take["leave"]) and (not few or under(full, few)) and f.name != ".DS_Store" and not f.name.endswith(("-shm", "-journal")):
                        out[full] = f
            return out
        first, second = files(one), files(two)
        if set(first) != set(second):
            raise ValueError(f"{len(set(first) ^ set(second))} files didn't come back.")
        for name, file in first.items():
            with open(file, "rb") as x, open(second[name], "rb") as y:
                while True:
                    a, b = x.read(1 << 20), y.read(1 << 20)
                    if a != b:
                        raise ValueError(f"{name.split('/', 1)[1]} didn't come back the same.")
                    if not a:
                        break

    def back(self):
        """Put the whole files on this computer's own disk again."""
        try:
            self.state, self.said = "closing", "Putting your records back"
            self.closed()
            self.ask(do="save")
            home, fresh = self.base / COMPANY, self.base / f"{COMPANY}.new"
            if home.exists():
                raise ValueError(f"There is a folder {home} already.")
            shutil.rmtree(fresh, ignore_errors=True)
            shutil.copytree(self.room / "RattleOS" / COMPANY, fresh)
            private(fresh)
            if (self.room / "RattleOS" / LOOKS).is_file():
                shutil.copy2(self.room / "RattleOS" / LOOKS, self.base / LOOKS)
            for held in (self.room / "profile" / self.name).iterdir():
                if not held.is_symlink():
                    (shutil.copytree if held.is_dir() else shutil.copy2)(held, self.profile / held.name)
                    if held.is_dir():
                        private(self.profile / held.name)
            os.sync()
            os.rename(fresh, home)
            self.compare(self.take(), self.take(False))
            self.end()
            shutil.rmtree(self.here)
            said = "Your records are whole files on this computer again. What is on the stick can't be opened any more."
        except (OSError, ValueError, shutil.Error) as error:
            said = f"Your records are still on two places. {error}"
        self.shut()
        self.again({"said": said, "waits": False})

    def renew(self, spot):
        """New random parts everywhere, on another stick. What was on a lost one can't be opened with anything any more."""
        self.fits(spot, size(self.take()["take"].values()))
        with self.turn:
            target = Path(spot["path"]) / FOLDER
            self.ask(do="begin", places=[{"path": str(self.here), "holds": "ab"}, {"path": str(target), "holds": "bc"}], **self.take())
            self.pair, self.disk, self.trouble = (self.here, target), os.stat(target).st_dev, None
            gateway.HIDE = [*gateway.HIDE, str(target)]
            self.count = self.ask(do="view")["save"]

    # What the desktop shows and asks

    def view(self):
        olds = self.olds()
        return {"state": "whole" if self.state == "closed" and not self.split() else self.state, "said": self.said, "trouble": self.trouble, "old": self.old, "sticks": self.sticks(),
                "with": self.pair and part(self.pair[1]) and part(self.pair[1])["holds"], "stick": self.pair and self.pair[1].parent.name, "last": self.last, "saves": self.count,
                "spare": self.noted() if self.split() else None, "before": {"folder": " and ".join(map(str, olds)), "size": size(olds)} if olds else None,
                "size": size([self.base / COMPANY]) if (self.base / COMPANY).is_dir() else None, "swap": swap(), "two": not self.split() and self.state == "closed" and not (self.base / COMPANY).exists() and self.find() is not None}

    def do(self, body):
        what, yes = body.get("do"), body.get("yes") is True
        if what == "view":
            return self.view()
        if what == "make" and self.state == "closed" and not self.split():
            spot = self.chosen(body)
            if spot["holds"] and not spot["ours"]:
                raise ValueError(f"{spot['name']} already holds part of a company's records. Pick another stick.")
            if not (self.base / COMPANY).is_dir():
                raise ValueError("Set up the company first.")
            self.fits(spot, size([self.base / COMPANY]))
            self.state, self.said = "moving", "Closing what runs"
            threading.Thread(target=self.move, args=(spot,), daemon=True).start()
        elif what in ("open", "adopt") and self.state == "closed":
            pair = self.find()
            if not pair:
                raise ValueError("Plug the stick in first." if self.split() else "Plug both sticks in first.")
            if what == "adopt" and self.split() or what == "open" and not self.split() and not self.old:
                raise ValueError("Unknown request")
            accept = body.get("older")
            if accept is not None and (type(accept) is not int or not self.old or accept != self.old["save"]):
                raise ValueError("That isn't what these two hold any more.")
            if what == "adopt" and (self.base / COMPANY).exists():
                raise ValueError(f"This computer has a company of its own, in {self.base / COMPANY}. Move that folder first.")
            self.waits = False
            if what == "adopt":
                self.closed()  # The desktop that waited for a new company.
            if accept is None:
                self.come()
            else:
                self.enter(next((p for p in self.pairs() if part(p[1])["holds"] == self.old["with"]), pair), accept)
        elif self.state != "open":
            raise ValueError("Unknown request")
        elif what == "spare":
            spot = self.chosen(body)
            if spot["holds"] and not spot["ours"] or Path(spot["path"]) / FOLDER in self.pair:
                raise ValueError(f"{spot['name']} is the stick itself, or holds part of another company's records. Pick another one.")
            self.fits(spot, size(self.take()["take"].values()))
            self.save()
            self.spare(spot["path"])
        elif what == "renew":
            spot = self.chosen(body)
            if spot["holds"] and not spot["ours"]:
                raise ValueError(f"{spot['name']} holds part of another company's records. Pick another one.")
            self.renew(spot)
        elif what == "lock":
            threading.Thread(target=self.leave, args=("Everything is closed. You can pull the stick out.", True), daemon=True).start()
        elif what == "clean" and yes:
            if not self.noted():
                raise ValueError("Make a spare first. Without it, a stick that breaks takes the records with it.")
            for folder in (*self.olds(), self.profile / BEFORE):
                shutil.rmtree(folder, ignore_errors=True)
        elif what == "back" and yes:
            threading.Thread(target=self.back, daemon=True).start()
        else:
            raise ValueError("Unknown request")
        return self.view()

    def get(self, path):
        if path == "/api/desk/stick":
            return self.view()
        if path == "/api/desk/stick/there":
            return {"state": self.state}
        if path == "/api/desk/stick/noise":
            return {"noise": self.noise()}
        if path == "/api/desk/stick/peek" and self.state == "open":
            return self.ask(do="peek")
        # In place of the desktop, while there is none.
        if path == "/api/desk/look":
            return {"theme": "dark", "density": "compact", "wallpaper": "plain", "overview": []}
        if path == "/api/desk":
            return {"company": None, "locked": self.view(), "old": self.old}
        raise LookupError(path)

    def post(self, path, body):
        if path == "/api/desk/stick":
            return self.do(body)
        raise ValueError("Your records are closed. Plug the stick in.")

    def knocked(self, _):
        pass
