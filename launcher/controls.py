"""Wi-Fi, Bluetooth, sound and battery, as the computer's own system reports them, and the accounts that people sign in to.

Nothing here involves a model. Each action is one fixed command, and nothing from the page becomes part of a command
except a volume from 0 to 100. What the system doesn't let a program switch opens the right page of its settings.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
import os
import plistlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
SETTINGS = {
    "wifi": ("x-apple.systempreferences:com.apple.wifi-settings-extension", "ms-settings:network-wifi", "wifi"),
    "bluetooth": ("x-apple.systempreferences:com.apple.BluetoothSettings", "ms-settings:bluetooth", "bluetooth"),
    "sound": ("x-apple.systempreferences:com.apple.Sound-Settings.extension", "ms-settings:sound", "sound"),
    "display": ("x-apple.systempreferences:com.apple.Displays-Settings.extension", "ms-settings:display", "display"),
    "battery": ("x-apple.systempreferences:com.apple.Battery-Settings.extension", "ms-settings:batterysaver", "power"),
    "printers": ("x-apple.systempreferences:com.apple.Print-Scan-Settings.extension", "ms-settings:printers", "printers"),
}
# A maker's icon is only ever the one inside that maker's own app on this computer.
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


def wifi_port():
    found = re.search(r"Hardware Port: Wi-Fi\nDevice: (\w+)", ask("networksetup", "-listallhardwareports") or "")
    return found and found[1]


def wifi():
    if MAC:
        port = wifi_port()
        said = port and ask("networksetup", "-getairportpower", port)
        return {"on": said.strip().endswith("On"), "switch": True} if said else None
    said = ask("nmcli", "radio", "wifi")
    return {"on": said.strip() == "enabled", "switch": True} if said else None


def bluetooth():
    if MAC:
        try:
            found = json.loads(ask("system_profiler", "SPBluetoothDataType", "-json") or "")["SPBluetoothDataType"][0]
            return {"on": found["controller_properties"]["controller_state"] == "attrib_on", "count": len(found.get("device_connected", [])), "switch": False}
        except (ValueError, KeyError, IndexError):
            return None
    said = ask("bluetoothctl", "show")
    return {"on": "Powered: yes" in said, "count": None, "switch": True} if said else None


def sound():
    if MAC:
        said = re.search(r"output volume:(\d+).*output muted:(\w+)", ask("osascript", "-e", "get volume settings") or "")
        return {"volume": int(said[1]), "muted": said[2] == "true"} if said else None
    said = re.search(r"Volume: ([\d.]+)( \[MUTED\])?", ask("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@") or "")
    return {"volume": min(100, round(float(said[1]) * 100)), "muted": bool(said[2])} if said else None


def battery():
    if MAC:
        said = re.search(r"(\d+)%; ([\w ]+)", ask("pmset", "-g", "batt") or "")
        return {"percent": int(said[1]), "charging": said[2] != "discharging"} if said else None
    for folder in Path("/sys/class/power_supply").glob("BAT*"):
        try:
            return {"percent": int((folder / "capacity").read_text()), "charging": (folder / "status").read_text().strip() != "Discharging"}
        except (OSError, ValueError):
            pass
    return None


def read():
    with ThreadPoolExecutor(4) as pool:
        jobs = {name: pool.submit(work) for name, work in (("wifi", wifi), ("bluetooth", bluetooth), ("sound", sound), ("battery", battery))}
        return {name: job.result() for name, job in jobs.items()}


def run(*words):
    if ask(*words, seconds=15) is None:
        raise ValueError("The computer didn't allow that. Use its own settings instead.")


def change(body):
    what, value = body.get("what"), body.get("value")
    if what == "volume" and type(value) is int and 0 <= value <= 100:
        if MAC:
            run("osascript", "-e", f"set volume output volume {value}", "-e", "set volume output muted false")
        else:
            run("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value}%")
    elif what == "wifi" and type(value) is bool:
        if MAC:
            run("networksetup", "-setairportpower", wifi_port() or "", "on" if value else "off")
        else:
            run("nmcli", "radio", "wifi", "on" if value else "off")
    elif what == "bluetooth" and type(value) is bool and not MAC and not WINDOWS:
        run("bluetoothctl", "power", "on" if value else "off")
    elif what == "settings" and value in SETTINGS:
        mac, windows, linux = SETTINGS[value]
        if MAC:
            run("open", mac)
        elif WINDOWS:
            os.startfile(windows)
        else:
            subprocess.Popen(["gnome-control-center", linux], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {}
    else:
        raise ValueError("There is no such control.")
    return read()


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
    script.write_text(f"#!/bin/sh\n{' '.join(words)}\nprintf '\\nYou can close this window and go back to RattleOS.\\n'\n")
    script.chmod(0o700)
    if MAC:
        run("open", "-a", "Terminal", str(script))
        return {}
    terminal = next(filter(None, map(shutil.which, ("x-terminal-emulator", "gnome-terminal", "konsole"))), None)
    if not terminal:
        raise ValueError(f"No terminal was found. Run this in one yourself: {' '.join(words)}")
    subprocess.Popen([terminal, "--" if "gnome" in terminal else "-e", str(script)], stdin=subprocess.DEVNULL, start_new_session=True)
    return {}
