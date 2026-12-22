"""Run the pinned executable AnTT grammar on raw sources and individual bodies."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MOUNT = ROOT / "references/rattle/rattle/reference/mounts/syntax"
CHECKER = os.environ.get("ANTT", ROOT / ".build/cargo/release/antt")
start = """from Rattle.syntax.specs.Grammar use file, body
from Rattle.syntax.specs.Input use from_source
from RattleLemmas.Text use codes
from std.Option use Option, some, none
from std.List use List, [], ◌∷◌, ◌++◌
from Prim.Native.Nat use ℕ

abbrev status : {A : Type 0} → Option A → ℕ
status (some _) = 1
status none = 0

pub value : List ℕ
value = [
"""


def encoded(source):
    chunks = re.findall(r"[ -~\n]+|[^ -~\n]+", source)
    return " ++ ".join(
        (
            "codes " + json.dumps(s)
            if re.fullmatch(r"[ -~\n]+", s)
            else "[ " + ", ".join(map(str, s.encode("utf-8"))) + " ]"
        )
        for s in chunks
    )


def bodies(source):
    # The file grammar leaves bodies as spans. Mask strings and line comments
    # when locating those spans, but submit the exact original text to AnTT.
    clean = re.sub(r'//[^\n]*|"(?:\\.|[^"\\])*"', lambda m: " " * len(m[0]), source)
    headers = list(re.finditer(r"(?m)^[ \t]*(?:pub )?fn (\w+)\(", clean))
    if len(headers) != len(re.findall(r"\bfn\s", clean)) or "/*" in clean:
        raise ValueError("Unsupported syntax in body extractor")

    def end(left):
        level = 1
        for i in range(left + 1, len(clean)):
            level += (clean[i] == "{") - (clean[i] == "}")
            if level == 0:
                return i + 1
        raise ValueError("Unclosed brace")

    for m in headers:
        cursor = m.end()
        while True:
            left = clean.index("{", cursor)
            right = end(left)
            if not clean[cursor:left].rstrip().endswith(("requires", "ensures")):
                break
            cursor = right
        yield m[1], source[left:right]


def main():
    cases = {}

    def add(name, kind, text, expected=1):
        expr = "(" + encoded(text) + ")"
        if kind == "body":
            expr = "(from_source " + expr + ")"
        if name in cases:
            raise ValueError("Duplicate grammar case " + name)
        cases[name] = ("status (" + kind + " " + expr + ")", expected)

    add("good file", "file", "pub fn ok(a: u32) -> u32 { a }")
    add("bad file", "file", "pub fn broken( ; ", 0)
    add("bad body", "body", " a }", 0)
    add("good body", "body", "{ a }")
    files = sorted((ROOT / "kernel").glob("*.rt")) + sorted(
        (ROOT / "runtime/src").glob("*.rt")
    )
    if not files:
        raise ValueError("Missing sources")
    for path in files:
        text = path.read_bytes().decode()
        name = str(path.relative_to(ROOT))
        add(name, "file", text)
        for fn, body in bodies(text):
            add(name + "::" + fn, "body", body)

    project = json.loads((MOUNT / "antt-project.json").read_text())
    project["name"] = "SyntaxCheck"
    project["mounts"] = {
        k: str((MOUNT / x).resolve()) for k, x in project["mounts"].items()
    }
    project["mounts"]["text"] = str(ROOT / "references/rattle/antt/lib/native-text")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "antt-project.json").write_text(json.dumps(project))
        lib = root / "src/Lib.antt"
        lib.write_text(
            start + "  " + ",\n  ".join(case for case, _ in cases.values()) + " ]\n"
        )
        output = subprocess.check_output(
            [
                CHECKER,
                "nf",
                "--whole",
                "--no-cache",
                "--step-limit",
                "20000000000",
                lib,
                "value",
            ],
            text=True,
        )
    results = [s.strip() for s in output.split("∷")]
    if len(results) != len(cases) + 1 or results.pop() != "[]":
        raise ValueError("Incomplete AnTT grammar results")
    errors = [n for n, actual in zip(cases, results) if actual != str(cases[n][1])]
    if errors:
        raise ValueError("Grammar mismatch " + ", ".join(errors))
    print(
        f"Rattle grammar accepted {len(files)} files and {len(cases)-len(files)-4} bodies. Four controls passed."
    )


if __name__ == "__main__":
    main()
