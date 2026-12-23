"""Which files a skill consists of, and whether they are still the ones that a person agreed to.

`engine/src/skill.rs` reads them and says what they would do. This keeps the fingerprints, outside the folder that an AI works in.
Usage: python3 infra/skills.py FOLDER STAMP, which fails if any file was changed, added or removed since the stamp was made.
"""

import hashlib
import json
import os
from pathlib import Path
import sys

MOST = 4_000_000  # Bytes in one skill.


def files(folder):
    """Every file under a folder, with a link as a link, so that nothing outside is read in its place."""
    folder, out, total = Path(folder), [], 0
    if folder.resolve().name == ".git":
        raise ValueError("That is the history of a repository, not a skill. Pick its own folder.")
    for place, folders, names in os.walk(folder, followlinks=False):
        if ".git" in folders and not (Path(place) / ".git").is_symlink():  # Not read, but any change in it shows.
            out.append({"name": (Path(place) / ".git").relative_to(folder).as_posix(), "binary": True, "sha": whole(Path(place) / ".git")})
            folders.remove(".git")
        folders.sort()
        for name in sorted(names) + [f for f in folders if (Path(place) / f).is_symlink()]:
            path = Path(place) / name
            item = {"name": path.relative_to(folder).as_posix()}
            if path.is_symlink():
                out.append({**item, "link": os.readlink(path)})
                continue
            total += path.stat().st_size
            if total > MOST or len(out) >= 2000:
                raise ValueError("That is too large for a skill. Pick its own folder.")
            raw = path.read_bytes()
            item["sha"] = hashlib.sha256(raw).hexdigest()
            try:
                out.append({**item, "text": raw.decode("utf-8")} if b"\0" not in raw else {**item, "binary": True})
            except UnicodeDecodeError:
                out.append({**item, "binary": True})
    return out


def whole(folder):
    """One fingerprint for everything in a folder: names, contents, and where links lead."""
    said = hashlib.sha256()
    for place, folders, names in os.walk(folder, followlinks=False):
        folders.sort()
        said.update(json.dumps([Path(place).relative_to(folder).as_posix()]).encode())
        for name in sorted(names) + [f for f in folders if (Path(place) / f).is_symlink()]:
            path, inside = Path(place) / name, hashlib.sha256()
            if path.is_symlink():
                inside.update(b"link " + os.fsencode(os.readlink(path)))
            else:
                with path.open("rb") as stream:
                    for part in iter(lambda: stream.read(1 << 20), b""):
                        inside.update(part)
            said.update(json.dumps([path.relative_to(folder).as_posix(), path.is_symlink(), inside.hexdigest()]).encode())
    return said.hexdigest()


def stamp(folder):
    return {f["name"]: f.get("sha") or "link " + f["link"] for f in files(folder)} if Path(folder).is_dir() else {}


def changed(folder, before):
    """The names of files that aren't what they were."""
    now = stamp(folder)
    return sorted(name for name in {*now, *before} if now.get(name) != before.get(name))


if __name__ == "__main__":
    try:
        found = changed(sys.argv[1], json.loads(Path(sys.argv[2]).read_text()))
    except (OSError, ValueError, IndexError) as error:
        sys.exit(f"The skills of this setup can't be checked, so nothing was started. {error}")
    if found:
        sys.exit(f"Skills were changed since you agreed to them, so nothing was started: {', '.join(found[:5])}. Make the setup again to read them.")
