"""Run a connection's program in a cell of its own, so that one that is taken over reaches nothing but its own job.

The system enforces a cell, not the program in it: Seatbelt on a Mac, and namespaces through bubblewrap on Linux. A cell says
which folders the program may read, which it may write and whether it may use the network. Everything else that a person keeps
here is out of its reach: their home folder, other disks, other programs' temporary files and Rattle OS's own records and rules.
"""

import os
from pathlib import Path
import shutil
import sys

SEATBELT = "/usr/bin/sandbox-exec"
# A program could ask one of these to do outside what it can't do inside.
HELPERS = ("/usr/bin/osascript", "/usr/bin/open", "/bin/launchctl", "/usr/bin/security", "/usr/bin/crontab", "/usr/bin/at", "/usr/bin/ssh")
# What a person's own program never needs, even one that keeps its settings in the home folder.
SECRETS = (".ssh", ".aws", ".azure", ".gnupg", ".kube", ".docker", ".netrc", ".config/gcloud", ".config/gh", ".password-store", ".claude", ".codex", ".mozilla",
           ".config/google-chrome", ".config/chromium", "Library/Keychains", "Library/Cookies", "Library/Mail", "Library/Messages", "Library/Safari",
           "Library/Application Support/Google/Chrome", "Library/Application Support/Firefox", "Library/Application Support/Arc", "Library/Application Support/BraveSoftware")
# A program that writes here is started again later, outside its cell.
STARTS = (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".bashrc", ".bash_profile", ".profile", ".gitconfig", ".config/git", ".config/autostart", ".config/systemd", "Library/LaunchAgents")
PRIVATE = ("/Users", "/home", "/root", "/Volumes", "/media", "/mnt", "/private/tmp", "/private/var/folders", "/private/var/tmp")


def ours(net=False, write=()):
    """The cell of a server that Rattle OS brings along."""
    here = Path(__file__).resolve().parents[1]
    engine = here / ".build/engine/release/rattleos-engine"  # Our servers work things out with it, and Linux shows a cell only what is named.
    return {"net": net, "list": [str(here)], "read": [str(here / "apps"), str(here / "infra"), *([str(engine)] if engine.is_file() else [])], "write": list(write)}


def reach(cell):
    """What a cell may reach: nothing, everything, only other computers ("away"), only this one ("here"), or one of its ports. All else is refused."""
    net = cell.get("net") if cell.get("net") is not None else False
    if type(net) is bool or type(net) is str and net in ("away", "here") or type(net) is int and 0 < net < 65536:
        return net
    raise ValueError("What this cell may reach can't be read, so nothing starts in it.")


def database(file):
    """What SQLite writes for one database, and nothing beside it."""
    return [str(file) + end for end in ("", "-wal", "-shm", "-journal")]


def kind():
    """What can hold a program on this computer, or None."""
    if sys.platform == "darwin":
        return "seatbelt" if os.access(SEATBELT, os.X_OK) else None
    return "bubblewrap" if sys.platform.startswith("linux") and shutil.which("bwrap") else None


def quoted(path):
    if any(ord(c) < 32 for c in str(path)):
        raise ValueError("A folder's name has a character that a cell can't hold.")
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


def real(paths):
    return sorted({str(Path(p).expanduser().resolve()) for p in paths if p})


def runtime(argv):
    """Where the program itself lives. An interpreter in a virtual environment points to one elsewhere."""
    out = {sys.prefix, sys.base_prefix}
    for word in argv[:2]:
        path = Path(word)
        if not path.is_absolute() or not path.exists():
            continue
        out.add(path)
        for file in (path, path.parent / "python"):  # A script starts with the interpreter beside it.
            if not file.exists():
                continue
            home = file.resolve()
            out |= {file.parent.parent if file.parent.name == "bin" else file, home.parent.parent if home.parent.name == "bin" else home}
    # A program right in the home folder's own bin, or in the system's, doesn't open all that is beside it.
    wide = {Path("/"), Path("/usr"), Path.home(), Path.home() / ".local"}
    return {p for p in map(Path, out) if p not in wide and p.resolve() not in wide}


def seatbelt(cell, argv, own):
    home, reads, writes = Path.home().resolve(), real([*cell.get("read", ()), *runtime(argv), own]), real([*cell.get("write", ()), own])
    under = lambda paths: " ".join(f"(subpath {quoted(p)})" for p in paths)
    rules = ["(version 1)", "(allow default)", "(deny appleevent-send)", "(deny signal)", "(allow signal (target same-sandbox))",
             "(deny process-exec* " + " ".join(f"(literal {quoted(p)})" for p in HELPERS) + ")"]
    if cell.get("loose"):
        hidden = real([*(home / s for s in SECRETS), *cell.get("hide", ())])
        rules += [f"(deny file-read* file-write* {under(hidden)})", f"(deny file-write* {under(real(home / s for s in STARTS))})"]
    else:
        # A folder that a person opened may hold keys, or even Rattle OS itself. Those stay closed.
        whole, hidden = real([cell.get("folder")]), real([*(home / s for s in (*SECRETS, *STARTS)), *cell.get("hide", ())])
        folders = {str(p) for path in {*reads, *writes, *whole} for p in Path(path).parents}
        rules += [f"(deny file-read* {under({*PRIVATE, str(home), *real(cell.get('hide', ()))})})", "(deny file-write*)",
                  "(allow file-read-metadata " + " ".join(f"(literal {quoted(p)})" for p in sorted(folders)) + ")",
                  *([f"(allow file-read* file-write* {under(whole)})", f"(deny file-read* file-write* {under(hidden)})"] if whole else []),
                  # Python looks for a module by listing the folder that holds it. That gives names, not what is in them.
                  *[f"(allow file-read* (literal {quoted(p)}))" for p in real(cell.get("list", ()))],
                  f"(allow file-read* {under([*reads, *writes])})", f"(allow file-write* {under(writes)} (literal \"/dev/null\") (literal \"/dev/tty\"))"]
    net = reach(cell)
    if type(net) is int or not net or net == "here":
        rules.append("(deny network*)")  # Also the one that looks up names, since a name can carry something out.
        if net:  # One port of this computer or all of them, and nothing else.
            rules.append(f'(allow network-outbound (remote ip "localhost:{"*" if net == "here" else net}"))')
    elif net == "away":  # It works with another computer, so nothing that listens on this one is its business.
        rules.append('(deny network-outbound (remote ip "localhost:*"))')
        rules.append("(deny network-bind network-inbound)")
    # The allowlist uses real paths. A profile may link to a shared tools
    # directory under a private parent. Launch from the same canonical directory
    # without resolving bin/python itself, which would drop its virtualenv.
    program = Path(argv[0])
    if program.is_absolute():
        argv = [str(program.parent.resolve() / program.name), *argv[1:]]
    return [SEATBELT, "-p", "\n".join(rules), *argv]


def bubblewrap(cell, argv, own):
    home, there = Path.home().resolve(), lambda paths: [p for p in paths if Path(p).exists()]
    words = [shutil.which("bwrap"), "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--cap-drop", "ALL"]
    net = reach(cell)
    if type(net) is int:
        raise ValueError("A cell on Linux has the whole network or none. It can't be held to one port.")
    if net == "away":  # With the whole network it would reach the programs on this computer too, so it doesn't start.
        raise ValueError("A cell on Linux can't be kept off this computer while it reaches another one, so it doesn't start.")
    words += [] if net and net != "here" else ["--unshare-net"]  # Then not even this computer's own programs, which is the safe side.
    # What covers a private folder stands empty, and nobody may list it or write in it, as on a Mac.
    cover = lambda path, perms="0000": ["--perms", perms, "--tmpfs", path] if Path(path).is_dir() else ["--ro-bind", "/dev/null", path]
    secrets, hidden, starts = there(real(home / s for s in SECRETS)), there(real(cell.get("hide", ()))), there(real(home / s for s in STARTS))
    if cell.get("loose"):
        words += ["--bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        for path in sorted({*secrets, *hidden}):
            words += cover(path)
        for path in starts:
            words += ["--ro-bind", path, path]
    else:
        private = there(sorted({"/home", "/root", "/media", "/mnt", "/tmp", "/var/tmp", "/run/user", str(home)}))
        within = lambda path, trees: any(Path(t) == Path(path) or Path(t) in Path(path).parents for t in trees)
        words += ["--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        for path in private:
            words += cover(path, "0111")  # It can be passed through to what is opened inside, and no more.
        for path in hidden:  # What stands elsewhere is covered first, so that a folder opened inside it still shows.
            words += [] if within(path, private) else cover(path)
        folder, read = there(real([cell.get("folder")])), there(real([*cell.get("read", ()), *runtime(argv)]))
        for path in folder:
            words += ["--bind", path, path]
        for path in read:
            words += ["--ro-bind", path, path]
        for path in sorted({*secrets, *hidden, *starts}):  # And nothing hidden shows through what was opened.
            words += cover(path) if within(path, [*folder, *read]) else []
        writes = real(cell.get("write", ()))
        for folder in sorted({str(Path(p).parent) for p in writes}):  # A file can only come and go in a folder that is open. All else in it is read-only.
            words += ["--bind", folder, folder]
            for path in sorted(map(str, Path(folder).iterdir())):
                words += [] if path in writes else cover(path)
    return [*words, "--bind", str(own), str(own), "--chdir", str(own), "--", *argv]


def wrap(cell, argv, own):
    """The command that runs `argv` in its cell. `own` is an empty folder that only this run uses."""
    how = kind()
    if how is None:
        return list(argv)
    return (seatbelt if how == "seatbelt" else bubblewrap)(cell, list(argv), Path(own).resolve())
