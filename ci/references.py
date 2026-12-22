"""Fetch only the revisions specified in the architecture, or verify existing clones."""

import json
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
paths = json.loads((root / "rattle_repo_architecture.json").read_text())[
    "directory_structure"
]
for slug in ("anthropics/rattle", "modelcontextprotocol/servers", "mit-pdos/xv6-riscv"):
    name = "references/" + slug.split("/")[1] + "/"
    expected = "https://github.com/" + slug
    commit = re.search(re.escape(expected) + r"/tree/([0-9a-f]{40})", paths[name])[1]
    target = root / name

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(target), *args], text=True
        ).strip()

    if not target.exists() and "--fetch" in sys.argv:
        target.mkdir(parents=True)
        git("init", "-q")
        git("remote", "add", "origin", expected + ".git")
        git("fetch", "--depth=1", "origin", commit)
        git("checkout", "--detach", commit)
    if (
        git("remote", "get-url", "origin").removesuffix(".git") != expected
        or git("rev-parse", "HEAD") != commit
        or git("status", "--porcelain")
    ):
        raise SystemExit(f"unexpected source tree {target}")
    print(slug, commit)
