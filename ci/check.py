"""Everything that has to hold before a change goes in, in parallel: python3 ci/check.py [NAME ...]"""

import ast
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
KEYS = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{40}|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}\b|\bsk-(ant-|proj-)[A-Za-z0-9_-]{24,}|\bhf_[A-Za-z0-9]{34}\b|/Users/(?!you\b)[a-z][a-z0-9]+/")


def tests(name):
    done = subprocess.run([sys.executable, "-m", "unittest", name], capture_output=True, text=True, cwd=ROOT)
    count, skipped = re.search(r"Ran (\d+) test", done.stderr), re.search(r"skipped=(\d+)", done.stderr)
    return done.returncode == 0 and count is not None and int(count[1]) > 0, f"{count[1] if count else 0} tests" + (f", {skipped[1]} skipped" if skipped else ""), done.stderr


def page(_):
    """Every script of the desktop shares one page, so a name may be used only once among them."""
    if not shutil.which("node"):
        return True, "skipped, because node isn't installed", ""
    order = re.findall(r'<script src="/([\w/]+\.js)">', (ROOT / "launcher/desk.html").read_text())
    # A second function of the same name replaces the first without a word, so node doesn't mind it.
    seen, again = {}, []
    for file in order:
        for name in re.findall(r"^(?:async )?function (\w+)", (ROOT / "launcher" / file).read_text(), re.M):
            again += [f"{name}: {seen[name]} and {file}"] if name in seen else []
            seen[name] = file
    with tempfile.TemporaryDirectory() as folder:
        whole = Path(folder) / "page.js"
        whole.write_text("\n".join((ROOT / "launcher" / name).read_text() for name in order))
        done = subprocess.run(["node", "--check", str(whole)], capture_output=True, text=True)
    return done.returncode == 0 and not again, f"{len(order)} scripts", "\n".join([*again, done.stderr])


def type(_):
    """The desktop is set in five sizes and two weights, and leaves the spacing of letters to the typeface. Only the front of a window has its giant name and its one sentence."""
    found = []
    for file in (ROOT / "launcher/desk.html", ROOT / "launcher/desk.js", ROOT / "launcher/index.html", ROOT / "launcher/preview.html", *(ROOT / "launcher/page").glob("*.js")):
        for n, line in enumerate(file.read_text().splitlines(), 1):
            for odd in re.findall(r"letter-spacing: ?(?!var\(--tight\))[^;}]*|font-size: ?(?!var\(--(?:small|body|lead|title|hero|voice|giant)\)|inherit)[^;}]*|font-weight: ?(?!400|500|var\(--heavy\)|inherit)[^;}]*|font: ?(?!inherit|(?:500 )?var\()[^;}]*", line):
                found.append(f"{file.relative_to(ROOT)}:{n}: {odd}")
    return not found, "one scale", "\n".join(found)


def twice(_):
    """Python keeps the last of two equal keys, of two functions or values with one name, and of two fields that an object begins with, without a
    word. So a second one takes the place of something that worked."""
    def given(body, kind):
        """What a run of statements gives a new value to: names, or fields of the object itself. One that is worked out from its last value isn't new."""
        for s in body:
            for target in s.targets if isinstance(s, ast.Assign) else []:
                for t in target.elts if isinstance(target, ast.Tuple) else [target]:
                    if isinstance(t, kind) and not any(ast.dump(n) == ast.dump(t).replace("Store()", "Load()") for n in ast.walk(s.value)) and (kind is ast.Name or isinstance(t.value, ast.Name) and t.value.id == "self"):
                        yield (t.id if kind is ast.Name else f"self.{t.attr}", t.lineno)
    found, files = [], [f for folder in ("apps", "infra", "launcher", "desktop", "ci", "tests") for f in sorted((ROOT / folder).rglob("*.py"))] + [ROOT / "rattleos", ROOT / "launch.py", ROOT / "mcp_gate.py"]
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Dict):
                names = [(k.value, k.lineno) for k in node.keys if isinstance(k, ast.Constant)]
            elif isinstance(node, (ast.ClassDef, ast.Module)):
                names = [(d.name, d.lineno) for d in node.body if isinstance(d, (ast.FunctionDef, ast.ClassDef)) and not d.decorator_list]
                names = sorted([*names, *given(node.body, ast.Name)], key=lambda n: n[1]) if isinstance(node, ast.Module) else names
            elif isinstance(node, ast.FunctionDef) and node.name == "__init__":
                names = list(given(node.body, ast.Attribute))
            else:
                continue
            seen = set()
            for name, line in names:
                if name in seen:
                    found.append(f"{file.relative_to(ROOT)}:{line}: {name!r} is there twice")
                seen.add(name)
    # The page has one style sheet. Two windows that call their layout by one name spoil each other.
    page = re.sub(r"/\*.*?\*/", "", "".join(re.findall(r"<style[^>]*>(.*?)</style>", (ROOT / "launcher/desk.html").read_text(), re.S)), flags=re.S)
    depth, last, laid = 0, 0, set()
    for m in re.finditer(r"[{}]", page):
        depth += 1 if m[0] == "{" else -1
        if m[0] == "{" and depth == 1:
            names, start = page[last:m.start()].strip(), m.end()
        elif depth == 0:
            last = m.end()
            if re.fullmatch(r"\.[\w-]+", names) and "display:" in page[start:m.start()]:
                if names in laid:
                    found.append(f"launcher/desk.html: {names} is laid out twice")
                laid.add(names)
    return not found, f"{len(files)} files", "\n".join(found)


ONE = [  # What one place does for all others, so that what it promises holds everywhere: the words, where they may stand, and what to do instead.
    (r"links\.server\(", "meter", "Only the meter knows the address and key of a server."),
    (r"/api/(?:chat|generate|embed)\b|chat/completions|v1/(?:messages|responses|embeddings)", "meter attack bench connections", "Ask a model through the meter. Then the call is allowed, counted and stopped like every other."),
    (r"mode=ro\b", "desk kernel tower activity", "Open it with store.reading, which doesn't disturb who writes. Only the gate's journal is read the other way."),
]


def one(_):
    """Models are asked in one place, and files are read in one way."""
    files = sorted((ROOT / "launcher").glob("*.py"))
    found = [f"launcher/{f.name}:{n}: {why}" for f in files for n, line in enumerate(f.read_text().splitlines(), 1) for words, where, why in ONE if f.stem not in where.split() and re.search(words, line)]
    return not found, f"{len(files)} files", "\n".join(found)


def offline(_):
    """A working day in every department with each way to the internet blocked."""
    done = subprocess.run([sys.executable, "ci/offline.py"], capture_output=True, text=True, cwd=ROOT)
    said = done.stdout.splitlines()
    return done.returncode == 0, f"{sum(line.startswith('ok') for line in said)} kinds of work", done.stdout[-3000:] + done.stderr[-2000:]


def leaks(_):
    """Keys, and paths from someone's own computer, in what Git holds or would add."""
    if (ROOT / ".git").exists():
        names = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], capture_output=True, cwd=ROOT, check=True).stdout.split(b"\0")
    else:  # A download has no history, and holds only what was meant to be in it. What it builds or installs later stays out.
        names = [str(f.relative_to(ROOT)).encode() for f in ROOT.rglob("*") if f.is_file() and not {".build", ".tools", ".local", "node_modules", "__pycache__", "dist"} & set(f.relative_to(ROOT).parts)]
    files = [f for f in (ROOT / os.fsdecode(n) for n in names if n) if f.is_file() and f.suffix not in (".jpg", ".png", ".webp", ".mp4")]
    found = [str(f.relative_to(ROOT)) for f in files if "prebuilt" not in f.parts and KEYS.search(f.read_bytes())]
    return not found, f"{len(files)} files", "\n".join(found)


def main(wanted):
    binary = ROOT / ".build/host/policy-host"
    if not binary.is_file():
        import launch
        launch.install_prebuilt()
    os.environ.setdefault("RATTLEOS_TEST_BINARY", str(binary))
    jobs = [(f"tests.{f.stem}", tests) for f in sorted((ROOT / "tests").glob("test_*.py"))] + [("desktop.test_workspace", tests), ("page", page), ("type", type), ("twice", twice), ("one", one), ("offline", offline), ("leaks", leaks)]
    jobs = [j for j in jobs if not wanted or j[0].split(".")[-1] in wanted]
    began, bad = time.time(), 0
    with ThreadPoolExecutor(min(5, os.cpu_count() or 1)) as pool:
        for (name, _), (ok, said, why) in zip(jobs, pool.map(lambda j: j[1](j[0]), jobs)):
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'}  {name}: {said}" + ("" if ok else f"\n{why}"), flush=True)
    print(f"{len(jobs) - bad} of {len(jobs)} passed in {time.time() - began:.0f} s")
    return bool(bad) or not jobs


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
