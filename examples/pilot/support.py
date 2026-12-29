"""A disposable help desk, four scripted replies and a live read-only MCP process."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from launcher.documents import Documents  # noqa: E402
from launcher.policy import HOST, Policy  # noqa: E402


def run():
    if not HOST.is_file():
        import launch
        if not launch.install_prebuilt():
            raise RuntimeError("Build the local policy host with make host first.")
    with tempfile.TemporaryDirectory() as home:
        docs = Documents(Path(home) / "company", Policy(True), lambda _: None)
        policy = "Refund requests need a receipt."
        wrong = "Refund requests do not need a receipt."
        with closing(docs.open()) as db:
            key = Documents.enter(db, "Sample handbook", ".txt", "example", len(policy), 0, '["agents"]', 0)
            Documents.fill(db, key, [(1, policy, "")], {})
        hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "sample", "version": "1"}}
        args = {"question": "Refund requests?", "drafts": [wrong] * 3 + [policy]}
        tool = {"name": "check_support_evidence", "arguments": args}
        packets = [
            {"id": 1, "method": "initialize", "params": hello},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/call", "params": tool},
            {"id": 3, "method": "tools/call", "params": dict(tool, arguments=dict(args, documents=[key + 1]))},
        ]
        process = subprocess.run([sys.executable, str(ROOT / "rattleos"), "--home", home,
                                  "evidence", "--mcp", "--document", str(key)],
                                 input="".join(json.dumps(dict(p, jsonrpc="2.0")) + "\n" for p in packets),
                                 text=True, capture_output=True, check=True, timeout=30)
        results = {r["id"]: r["result"] for r in map(json.loads, process.stdout.splitlines())}
        data = results[2]["structuredContent"]
        if (data["outcome"] != "review" or data["requires_review"] is not True or
                data["draft_checks"] != ["unconfirmed"] * 3 + ["exact"] or
                data["sources"][0]["quote"] != policy or results[3].get("isError") is not True):
            raise RuntimeError("The evidence check or the scope restriction failed.")
        return args, data


if __name__ == "__main__":
    request, answer = run()
    print("Four scripted drafts · Temporary company · No model calls")
    for i, (draft, verdict) in enumerate(zip(request["drafts"], answer["draft_checks"]), 1):
        print(f"{i}. {draft}  [{verdict}]")
    print("Sample handbook, page 1 —", answer["sources"][0]["quote"])
    print(answer["message"])
    print("The caller tried to select another document. Access denied. No reply sent.")
