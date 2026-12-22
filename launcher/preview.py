"""Generate a read-only snapshot and check each concrete gate outcome in AnTT."""

from pathlib import Path
import itertools
import json
import subprocess
import tempfile

from .policy import PROJECT, inspect_setup, NAME


def snapshot(folder, policy):
    if not NAME.fullmatch(folder.name):
        raise ValueError("Invalid setup name")
    info = inspect_setup(folder, include_names=True)
    if info["provider"] != "cloud":
        raise ValueError("Cloud preview requires a cloud setup")
    gate = (PROJECT / "kernel/specs/Gate.antt").read_text()
    terms = ["from std.Path use refl, ◌≡◌\n" + gate]
    verdicts = {}
    with policy.port() as port:
        for cloud, direct in itertools.product(range(2), repeat=2):
            args = (1, cloud, info["direct_servers"], direct, 0, 0, 0)
            result = port.call("admit_setup", *args)
            key = f"{cloud}{direct}"
            if result not in (0, 1):
                raise ValueError("Invalid decision")
            verdicts[key] = result
            expr = " ".join(map(str, args))
            terms.append(
                f"pub case{key} : admit_setup {expr} ≡ {result}\ncase{key} = refl\n"
            )
    lib = PROJECT / "references/rattle/antt/lib"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "src/Lib.antt").write_text("\n".join(terms))
        (root / "antt-project.json").write_text(
            json.dumps(
                {
                    "name": "preview",
                    "mounts": {"std": str(lib), "native": str(lib / "native")},
                    "native-extensions": ["nat"],
                }
            )
        )
        subprocess.run(
            [PROJECT / ".build/cargo/release/antt", "check", "--no-cache", "src"],
            cwd=root,
            check=True,
            timeout=60,
        )
    return dict(
        setup=info,
        decisions=verdicts,
        engine=policy.mode,
        devices=policy.devices(),
        examples=policy.examples(),
    )
