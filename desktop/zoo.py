"""Local, file-scoped Zoo MCP access. No hosted geometry requests."""

import json, math, os, select, subprocess, tempfile, time
from pathlib import Path

from infra.stdio_gate import check_antt
from launcher.policy import Policy

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".tools/hardware/bin/python"
TOOL = "calculate_bounding_box_cad"
PROFILE = """(version 1)
(deny default)
(import "dyld-support.sb")
(allow process-exec sysctl-read file-read-metadata file-map-executable)
(allow file-read* (subpath "/System") (subpath "/usr") (subpath "/opt/homebrew")
 (subpath "/Library") (subpath "/private/etc") (subpath "/dev")
 (subpath (param "VENV")) (subpath (param "JOB")))
(allow file-write* (subpath (param "JOB")) (literal "/dev/null"))
(deny network*)
"""


def checked(rule, args, log):
    with Policy(True).port() as port:
        answer = port.call(rule, *args)
    check_antt(args, answer, rule)
    log.append(dict(rule=rule, arguments=args, result=answer))
    return answer


def authorize(tool, doc, log):
    if (
        tool != TOOL
        or doc.name not in ("base.stl", "lid.stl", "plate.stl")
        or doc.is_symlink()
        or doc.resolve() != doc
        or not doc.is_file()
        or not 84 <= doc.stat().st_size <= 4000000
    ):
        raise PermissionError("Only generated STL files are allowed")
    return dict(name=tool, arguments={"input_file": doc.name})


def rpc(proc, method, params, number=None):
    msg = dict(jsonrpc="2.0", method=method, params=params)
    if number is not None:
        msg["id"] = number
    proc.stdin.write((json.dumps(msg) + "\n").encode())
    proc.stdin.flush()
    if number is None:
        return
    end = time.monotonic() + 45
    buf = b""
    while time.monotonic() < end:
        if not select.select([proc.stdout], [], [], max(0, end - time.monotonic()))[0]:
            break
        data = os.read(proc.stdout.fileno(), 65536)
        if not data:
            raise ValueError(f"Zoo MCP stopped before answering {proc.wait(timeout=2)}")
        buf += data
        if len(buf) > 1048576:
            raise ValueError("Oversized MCP response")
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            r = json.loads(line)
            if r.get("jsonrpc") != "2.0" or "method" in r and "id" in r:
                raise ValueError("Unexpected server request")
            if "id" not in r:
                continue
            if r["id"] != number or "error" in r or r["result"].get("isError"):
                raise ValueError("Zoo MCP rejected the request")
            return r["result"]
    raise ValueError("Zoo MCP timed out")


def measure(files, log, sources=None):
    if not PYTHON.is_file():
        raise ValueError("Install the offline hardware environment first")
    if not files:
        raise ValueError("No geometry")
    calls = [authorize(TOOL, path, log) for path in files]
    if not checked("prefer_workflow", (1, 1, 1, 0, 1, 0, 2, 0), log) or not checked(
        "release_data", (1, 0, 0), log
    ):
        raise PermissionError("Rattle blocked local measurement")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        for path in files:
            (work / path.name).write_bytes(path.read_bytes())
        env = dict(
            HOME=str(work),
            TMPDIR=str(work),
            PATH="/usr/bin:/bin",
            PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
            OPENBLAS_NUM_THREADS="1",
        )
        cmd = offline(work, "-m", "zoo_mcp")
        with subprocess.Popen(
            cmd,
            cwd=work,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        ) as proc:
            try:
                init = rpc(
                    proc,
                    "initialize",
                    dict(
                        protocolVersion="2025-06-18",
                        capabilities={},
                        clientInfo={"name": "RattleOS", "version": "1"},
                    ),
                    1,
                )
                rpc(proc, "notifications/initialized", {})
                log.append(
                    dict(server=init["serverInfo"], protocol=init["protocolVersion"])
                )
                tools = {t["name"] for t in rpc(proc, "tools/list", {}, 2)["tools"]}
                if TOOL not in tools or (sources and "format_kcl" not in tools):
                    raise PermissionError("Missing Zoo measurement tool")
                for i, (path, call) in enumerate(zip(files, calls), 3):
                    size = len(json.dumps(call).encode())
                    if not checked(
                        "sys_mcp_call",
                        (3, 71, 71, int(call["name"] == TOOL), 1, 1, size, 512),
                        log,
                    ):
                        raise PermissionError("Rattle denied MCP dispatch")
                    answer = rpc(proc, "tools/call", call, i)
                    record = json.loads(answer["content"][0]["text"])
                    dims = [record["dimensions"][axis] for axis in "xyz"]
                    if not all(
                        type(n) in (float, int)
                        and math.isfinite(n)
                        and abs(n - v) < 0.001
                        for n, v in zip(dims, files[path])
                    ):
                        raise ValueError("Zoo dimensions disagree with design")
                    log.append(dict(tool=TOOL, file=path.name, mm=dims))
                for i, (path, src) in enumerate((sources or {}).items(), 10):
                    if path not in files or not src.startswith("@settings("):
                        raise PermissionError("Only generated parts may be formatted")
                    call = dict(name="format_kcl", arguments={"kcl_code": src})
                    size = len(json.dumps(call).encode())
                    if size > 8192 or not checked(
                        "sys_mcp_call", (3, 71, 71, 1, 1, 1, size, 8192), log
                    ):
                        raise PermissionError("Rattle denied KCL formatting")
                    result = rpc(proc, "tools/call", call, i)["content"][0]["text"]
                    if not result.startswith("@settings(") or "union(" not in result:
                        raise ValueError("Zoo could not format enclosure KCL")
                    out = path.with_suffix(".kcl")
                    with out.open("x") as handle:
                        handle.write(result)
                    log.append(
                        dict(tool="format_kcl", file=out.name, bytes=len(result))
                    )
            finally:
                proc.kill()


def offline(work, *arguments):
    return [
        "/usr/bin/sandbox-exec",
        "-D",
        "JOB=" + str(work),
        "-D",
        "VENV=" + str(PYTHON.parents[1]),
        "-p",
        PROFILE,
        str(PYTHON),
        "-I",
        "-B",
        *arguments,
    ]
