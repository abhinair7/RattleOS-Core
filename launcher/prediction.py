"""A private numeric workspace. Optional checkpoints are operator-installed, never supplied by requests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from apps import predictions
from apps.specialists import TAB, BOLT

BUSY = threading.Lock()


def folder():
    value = os.environ.get("RATTLEOS_PREDICTION_MODELS")
    return Path(value) if value and Path(value).is_absolute() else None


def inspect(body):
    if "example" in body:
        if body["example"] not in ("risk", "forecast"):
            raise ValueError("Choose the order or demand example.")
        raw = predictions.example(body["example"])
        data = dict(predictions.inspect({"csv": raw}), csv=raw)
    else:
        data = predictions.inspect(body)
    root = folder()
    data["installed"] = [k for k, file in (("risk", TAB), ("forecast", BOLT))
                         if root and (root / file).is_file()]
    return data


def run(desk, body):
    if not body.get("specialist"):
        return predictions.run(body)
    root = folder()
    if body["specialist"] is not True or not root:
        raise ValueError("A local model must be provisioned by the operator.")
    task, known, future, a, b = predictions.prepare(body)
    if len(known) + len(future) > 512:
        raise ValueError("Use up to 512 rows for a local foundation model.")
    model = "tabicl-v2" if task == "risk" else "chronos-bolt-tiny"

    def allowed():
        if desk.halted() or desk.bounds.against({"id": model, "remote": False}):
            raise ValueError("Local model use is paused or restricted by company policy.")

    allowed()
    if not BUSY.acquire(blocking=False):
        raise ValueError("Another foundation model comparison is running.")
    try:
        # A separate, bounded process receives dates and numeric values only.
        data = json.dumps([task, known, future, a, b, predictions.limits(body)], default=str).encode()
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "LANG", "TMPDIR") if k in os.environ}
        command = [sys.executable, "-I", str(Path(__file__).with_name("predict_worker.py")), str(root)]
        with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as worker:
            deadline = time.monotonic() + 180
            try:
                while True:
                    allowed()
                    if time.monotonic() >= deadline:
                        raise ValueError("The local comparison exceeded three minutes.")
                    try:
                        output, _ = worker.communicate(input=data, timeout=.5)
                        break
                    except subprocess.TimeoutExpired:
                        data = None
            finally:
                if worker.poll() is None:
                    worker.kill()
            allowed()
            if worker.returncode:
                raise ValueError("The optional local model failed. Check dependencies and weight checksums or run the built-in comparison.")
            return dict(json.loads(output), target=body["target"], features=body.get("features", []))
    finally:
        BUSY.release()
