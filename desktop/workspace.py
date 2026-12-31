"""Starts Rattle OS for the Mac app: the same one that RattleOS.command starts, with the Assistant and everything else.

If it already runs, the window opens that one. It ends when the app closes this program's input."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launch  # noqa: E402

if __name__ == "__main__":
    # An app that is opened with a click isn't told where a person's own tools are.
    places = ["/opt/homebrew/bin", "/usr/local/bin", Path.home() / ".local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys([*filter(None, os.environ.get("PATH", "").split(os.pathsep)), *map(str, places)]))
    sys.argv[1:] = ["--app"]
    launch.main()
