"""The accounts that a person's own programs are signed in with. They sign in with their makers, and RattleOS sees no password."""

import base64
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile

MAC = sys.platform == "darwin"
MAKERS = {"Claude": "Claude", "GitHub": "GitHub Desktop", "ChatGPT": "ChatGPT", "Codex": "Codex", "Outlook": "Microsoft Outlook",
          "Microsoft Teams": "Microsoft Teams", "Slack": "Slack", "Google Drive": "Google Drive"}
SIGN_IN = {"claude": ("claude", "auth", "login"), "github": ("gh", "auth", "login", "--web")}


def ask(*words, seconds=6):
    """What a command prints, or None if it isn't there or fails."""
    if not shutil.which(words[0]):
        return None
    try:
        done = subprocess.run(words, capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def run(*words):
    if ask(*words, seconds=15) is None:
        raise ValueError("The computer didn't allow that. Use its own settings instead.")


def picture(app):
    """An installed Mac app's own icon as a data address, or None."""
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        inside = folder / f"{app}.app/Contents"
        try:
            name = plistlib.loads((inside / "Info.plist").read_bytes())["CFBundleIconFile"]
            source = inside / "Resources" / (name if name.endswith(".icns") else name + ".icns")
            with tempfile.TemporaryDirectory() as made:
                small = Path(made) / "icon.png"
                if source.is_file() and ask("sips", "-s", "format", "png", "-Z", "128", str(source), "--out", str(small)) is not None:
                    return "data:image/png;base64," + base64.b64encode(small.read_bytes()).decode()
        except (OSError, ValueError, KeyError):
            pass
    return None


@lru_cache(1)
def pictures():
    if not MAC:
        return {}
    with ThreadPoolExecutor(4) as pool:
        return {name: icon for name, icon in zip(MAKERS, pool.map(picture, MAKERS.values())) if icon}


def accounts():
    """Which sign-ins are saved on this computer. The names behind them stay with those programs."""
    def saved(tool, *words):
        return "missing" if not shutil.which(tool) else "in" if ask(tool, *words, seconds=12) is not None else "out"

    with ThreadPoolExecutor(2) as pool:
        claude, github = pool.submit(ask, "claude", "auth", "status", seconds=12), pool.submit(saved, "gh", "auth", "status")
        try:
            signed = json.loads(claude.result() or "{}").get("loggedIn") is True
        except ValueError:
            signed = False
        return {"claude": "missing" if not shutil.which("claude") else "in" if signed else "out", "github": github.result(), "icons": pictures()}


def sign_in(body):
    """Open a terminal where the program itself signs in through its maker's page. RattleOS sees no password."""
    words = SIGN_IN.get(body.get("id"))
    if not words or not shutil.which(words[0]):
        raise ValueError("Install its program first.")
    script = Path(tempfile.mkdtemp(prefix="rattleos-")) / "sign-in.command"
    script.write_text(f"#!/bin/sh\n{' '.join(words)}\nprintf '\\nYou can close this window and go back to Mellobell.\\n'\n")
    script.chmod(0o700)
    if MAC:
        run("open", "-a", "Terminal", str(script))
        return {}
    terminal = next(filter(None, map(shutil.which, ("x-terminal-emulator", "gnome-terminal", "konsole"))), None)
    if not terminal:
        raise ValueError(f"No terminal was found. Run this in one yourself: {' '.join(words)}")
    subprocess.Popen([terminal, "--" if "gnome" in terminal else "-e", str(script)], stdin=subprocess.DEVNULL, start_new_session=True)
    return {}
