"""Refresh the offline replay using three independent gate runs."""
import importlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    run = importlib.import_module("try").run
    reports = {limit: run(limit) for limit in (5, 10, 20)}
    data = json.dumps(reports, ensure_ascii=False, indent=2)
    (HERE / "receipts.js").write_text("const receipts = " + data + ";\n")
