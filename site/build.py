"""Put the page together that tries Mello in a browser.

    python3 site/build.py FOLDER            the page, the code it runs, and nothing else
    python3 site/build.py FOLDER --python   also fetches Python for the browser, and refuses a file that isn't exactly the one named in python.json

The question reader of the engine is built before, with cargo for wasm32-unknown-unknown. `.github/workflows/page.yml` does all of it.
"""

import ast
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def reads(file):
    """The files of this project that a file imports, also those that it imports only when they are needed."""
    here, out = file.parent.relative_to(ROOT).parts, set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found = [a.name.split(".") for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = [*here[:len(here) - node.level + 1], *(node.module or "").split(".")] if node.level else node.module.split(".")
            found = [[b for b in base if b], *([*(b for b in base if b), a.name] for a in node.names)]
        else:
            continue
        for parts in found:
            for path in (ROOT.joinpath(*parts).with_suffix(".py"), ROOT.joinpath(*parts) / "__init__.py"):
                if parts and path.is_file():
                    out.add(path)
    return out


sys.path.insert(0, str(ROOT))
from launcher import handed  # noqa: E402


def needed():
    """Everything that company.py can reach, the notes that a file keeps beside it, and what the experts know."""
    done, todo = set(), {HERE / "company.py"}
    while todo:
        file = todo.pop()
        done.add(file)
        todo |= reads(file) - done
    return sorted(done | {n for f in done if (n := f.with_suffix(".json")).is_file()} | {f for p in {f.parent for f in done} if (f := p / "__init__.py").is_file()} | set((ROOT / "experts").glob("*.json")))


def pack(to):
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for file in needed():
            z.writestr(zipfile.ZipInfo(str(file.relative_to(ROOT)), (2026, 1, 1, 0, 0, 0)), file.read_bytes(), zipfile.ZIP_DEFLATED)


def python(to):
    held = json.loads((HERE / "python.json").read_text())
    to.mkdir(exist_ok=True)
    for name, (url, sha) in held["files"].items():
        with urllib.request.urlopen(url, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            sys.exit(f"{name} isn't the file that was checked.")
        (to / name).write_bytes(data)


def build(out, fetch=False):
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "page.js", "session.js", "worker.js", "company.js"):
        shutil.copyfile(HERE / name, out / name)
    apps = [{"name": name, "from": dark, "to": light, "path": path, "rows": [{"name": says, "ask": ask} for says, ask, _ in rows]} for name, dark, light, path, rows in handed.APPS]
    (out / "apps.js").write_text(f"export const APPS = {json.dumps(apps, ensure_ascii=False)};\nexport const STEPS = {json.dumps(list(handed.FLOW))};\n", encoding="utf-8")
    shutil.copyfile(ROOT / "launcher/page/light.js", out / "light.js")  # Mello looks as on the desktop.
    shutil.copyfile(ROOT / "docs/screens/missing.jpg", out / "missing.jpg")
    pack(out / "mellobell.zip")
    if fetch:
        python(out / "python")


if __name__ == "__main__":
    build(Path(sys.argv[1]), "--python" in sys.argv)
