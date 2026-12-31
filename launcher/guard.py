"""Makes and removes the disk in memory that holds a company's open files, and removes it when Rattle OS ends without doing so itself.

Runs beside Rattle OS as a program of its own:  python3 -I launcher/guard.py ROOM STICK
It waits for the end of its input, which comes when Rattle OS ends for whatever reason, or for the stick to be gone.
"""

import os
from pathlib import Path
import re
import select
import shutil
import stat
import subprocess
import sys
import time

MAC = sys.platform == "darwin"


def run(*words):
    return subprocess.run(words, capture_output=True, text=True, timeout=60)


def mine(room):
    """Whether this folder is a real one, belongs to this person and is closed to everyone else. In shared memory, others can make folders too."""
    try:
        seen = os.lstat(room)
    except OSError:
        return False
    return stat.S_ISDIR(seen.st_mode) and seen.st_uid == os.getuid() and not seen.st_mode & 0o077


def device(room):
    """The disk that is open at this folder."""
    for line in run("/sbin/mount").stdout.splitlines():
        found = re.match(r"(/dev/disk\d+) on (.*) \(", line)
        if found and found[2] == str(room):
            return found[1]


def make(room, size):
    """A disk in memory. Memory is only used for what is on it."""
    room = Path(room)
    if not MAC:  # On Linux /dev/shm is in memory. A folder of ours there is closed to everyone else.
        room.mkdir(mode=0o700)
        return
    room.mkdir(mode=0o700, exist_ok=True)
    for tries in range(8):  # Right after another disk had the same number, macOS may still know that one.
        try:
            attach(room, size)
            break
        except OSError:
            if tries == 7:
                raise
            time.sleep(.2)
    os.chmod(room, 0o700)
    (room / ".metadata_never_index").touch()  # Spotlight writes what it reads to another disk.


def attach(room, size):
    made = run("/usr/bin/hdiutil", "attach", "-nomount", f"ram://{size // 512}")
    disk = made.stdout.split()[0] if made.stdout.split() else ""
    if made.returncode or not re.fullmatch(r"/dev/disk\d+", disk):
        raise OSError(f"This computer gave no disk in memory. {made.stderr.strip()[:200]}")
    for words in (("/sbin/newfs_hfs", "-v", "RattleOS", disk.replace("/dev/", "/dev/r")), ("/sbin/mount", "-t", "hfs", "-o", "nobrowse,nodev,nosuid", disk, str(room))):
        done = run(*words)
        if done.returncode:
            run("/usr/bin/hdiutil", "detach", disk, "-force")
            raise OSError(f"The disk in memory couldn't be opened. {done.stderr.strip()[:200]}")


def wipe(room):
    """Remove the disk with everything on it, also while programs still have files open there. Says whether nothing is left."""
    room = Path(room)
    if MAC:
        for _ in range(5):
            disk = device(room)
            if not disk:
                break
            run("/sbin/umount", "-f", str(room))
            run("/usr/bin/hdiutil", "detach", disk, "-force")
        if device(room):
            return False
    elif room.is_symlink() or room.is_dir():
        shutil.rmtree(room, ignore_errors=True)
    try:
        room.rmdir()
    except OSError:
        pass
    return not room.exists() or not any(room.iterdir())


def main(room, stick):
    gone = None
    while True:
        ended = select.select([sys.stdin], [], [], 1)[0]
        gone = None if os.path.isdir(stick) else gone or time.monotonic()
        # Rattle OS removes the room itself when the stick goes. This is for when it doesn't.
        if ended or gone and time.monotonic() - gone > 10:
            return wipe(room)


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1], sys.argv[2]) else 1)
