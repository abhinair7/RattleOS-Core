"""Prepare a separate MCP profile and exercise it with a real stdio client."""

import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import signal

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from infra.stdio_gate import SERVERS, VERSION, exchange, write, timeout
from infra.core import decode, require
from launcher.__main__ import servers


def cached(pattern):
    matches = list(Path.home().glob(pattern))
    require(len(matches) == 1, "Need exactly one cached executable for " + pattern)
    return str(matches[0].resolve(strict=True))


def prepare(folder, out, projection):
    expected = servers(folder, list(SERVERS), [], True)
    source = decode((folder / ".mcp.json").read_bytes())["mcpServers"]
    require(source == expected, "Server definitions changed. Review before proceeding.")
    config = {}
    profile = {}
    for name, spec in source.items():
        cmd, *rest = spec["args"]
        if spec["command"] == "npx":
            package, *rest = rest
            argv = [
                str(Path(shutil.which("node")).resolve()),
                cached(".npm/_npx/*/node_modules/" + package + "/dist/index.js"),
            ]
        else:
            argv = [cached(".cache/uv/archive-v0/*/bin/" + cmd)]
        config[name] = dict(argv=argv + rest, env=spec.get("env", {}), allow=[])
        profile[name] = dict(
            command=sys.executable,
            args=[str(ROOT / "mcp_gate.py"), str(out / "routes.json"), name]
            + (["--host-projection"] if projection else []),
        )
    config["filesystem"]["allow"] = [
        dict(name="list_allowed_directories", arguments={})
    ]
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for file, data in [("routes.json", config), ("mcp.json", {"mcpServers": profile})]:
        (out / file).write_text(json.dumps(data, indent=2) + "\n")
    print(out / "mcp.json")


def run(out):
    signal.signal(signal.SIGALRM, timeout)
    profile = decode((out / "mcp.json").read_bytes())["mcpServers"]
    require(set(profile) == set(SERVERS))
    for name in SERVERS:
        cfg = profile[name]
        with subprocess.Popen(
            [cfg["command"], *cfg["args"]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=out,
        ) as child:

            def ask(i, method, params):
                return exchange(
                    child, dict(jsonrpc="2.0", method=method, id=i, params=params)
                )

            ready = ask(
                0,
                "initialize",
                dict(
                    protocolVersion=VERSION,
                    capabilities={},
                    clientInfo=dict(name="preview", version="1"),
                ),
            )
            require(ready["result"]["protocolVersion"] == VERSION)
            write(child.stdin, dict(jsonrpc="2.0", method="notifications/initialized"))
            tools = ask(1, "tools/list", {})["result"]["tools"]
            require(tools)
            print(name, len(tools), "tools", flush=True)
            if name == "filesystem":
                require(any(t["name"] == "list_allowed_directories" for t in tools))
                # Valid read-only operation, intentionally missing approval for its argument tuple.
                denied = ask(
                    2,
                    "tools/call",
                    dict(
                        name="list_allowed_directories", arguments={"unexpected": True}
                    ),
                )
                require(denied["error"]["code"] == -32003)
                print("Negative control", denied["error"]["message"])
                answer = ask(
                    3, "tools/call", dict(name="list_allowed_directories", arguments={})
                )
                require("result" in answer and not answer["result"].get("isError"))
                print(
                    "Live list_allowed_directories",
                    answer["result"]["content"],
                    flush=True,
                )
            child.stdin.close()
            require(child.wait(timeout=10) == 0)
    with sqlite3.connect(out / "audit.sqlite") as db:
        print(
            "Audit phases",
            db.execute("SELECT phase FROM audit ORDER BY seq DESC LIMIT 5").fetchall()[
                ::-1
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--host-projection", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare.resolve(), args.out.resolve(), args.host_projection)
    else:
        run(args.out.resolve())
