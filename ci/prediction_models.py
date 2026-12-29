"""Verify both CPU models through the same supervised worker used by the desktop."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps import predictions  # noqa: E402
from apps.specialists import LocalModels  # noqa: E402
from launcher import prediction  # noqa: E402
from launcher.bounds import Bounds  # noqa: E402


def main():
    with tempfile.TemporaryDirectory() as home:
        desk = SimpleNamespace(halted=lambda: False, bounds=Bounds(home))
        for task, name in (("forecast", "Chronos-Bolt Tiny"), ("risk", "TabICL")):
            body = prediction.inspect({"example": task})
            if task not in body["installed"]:
                raise RuntimeError(f"Missing {name} weights. Set RATTLEOS_PREDICTION_MODELS to their absolute directory.")
            example = dict(body, specialist=True, features=["backlog"] if task == "risk" else [])
            # On synthetic data only, exercise loaders directly for actionable CI diagnostics.
            direct = predictions.run(example, LocalModels(os.environ["RATTLEOS_PREDICTION_MODELS"]))
            result = prediction.run(desk, example)
            if result["used"] != direct["used"]:
                raise RuntimeError("The worker and the local API disagree on the example.")
            expected = {name}
            if task == "risk":
                expected.update({"Logistic regression", "Boosted trees"})
            if not expected.issubset({r["name"] for r in result["methods"]}) or not result["requires_review"]:
                raise RuntimeError("Specialist comparison incomplete.")
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
