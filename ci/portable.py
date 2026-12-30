"""Pack and verify a small, allowlisted, runtime-independent demonstration."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from apps import predictions  # noqa: E402
from infra.export_guard import archive_entry  # noqa: E402

FILES = ("LICENSE", "apps/__init__.py", "apps/predictions.py", "apps/specialists.py",
         "examples/predictions/forecast.csv", "examples/predictions/risk.csv",
         "examples/predictions/README.md", "examples/gate/index.html", "examples/gate/receipts.js")


class DemoArchive(zipfile.ZipFile):
    def writestr(self, info, data, **options):
        # Keep machine-local timestamps and file modes out of the download.
        info.date_time = (1980, 1, 1, 0, 0, 0)
        info.create_system = 3
        info.external_attr = 0o100644 << 16
        return super().writestr(info, data, **options)


def scenarios():
    """Recompute every number in the offline replay from its shipped CSV."""
    data = {}
    for task in ("risk", "forecast"):
        raw = (ROOT / f"examples/predictions/{task}.csv").read_text(encoding="utf-8")
        if raw.strip() != predictions.example(task):
            raise RuntimeError("Package only the synthetic sample.")
        body = dict(predictions.inspect({"csv": raw}), csv=raw)
        data[task] = {}
        for level in (1, 2):
            limits = dict(features=["backlog"], reviews_per_day=level) if task == "risk" else dict(tolerance=level)
            report = predictions.run(dict(body, **limits))
            if not report["requires_review"] or not report["beat_baseline"]:
                raise RuntimeError("Check model selection and review status.")
            data[task][str(level)] = report["impact"]
        data[task].update({k: report[k] for k in ("train_rows", "validation_rows", "test_rows", "test_start",
                                                  "test_end", "used", "baseline", "metric")})
        data[task]["scores"] = {m["name"]: round(m["test"], 6) for m in report["methods"]}
        if task == "risk":
            rows = predictions.table(raw)[1]
            data[task]["orders"] = [rows[p["row"] - 2]["order_id"]
                                    for p in sorted(report["predictions"], key=lambda r: -r["estimate"])]
        else:
            data[task]["next"] = report["predictions"][0]["estimate"]
    return data


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    path = output / "RattleOS-Decision-Demo.zip"
    expected = scenarios()
    with DemoArchive(path, "w") as archive:
        for name in FILES:
            archive_entry(archive, ROOT, name, ROOT / name)
        archive_entry(archive, ROOT, "START-HERE.html", ROOT / "examples/predictions/index.html")
    with tempfile.TemporaryDirectory() as scratch, zipfile.ZipFile(path) as archive:
        if archive.testzip() or len(archive.namelist()) != len(FILES) + 1:
            raise RuntimeError("Check archive contents.")
        archive.extractall(scratch)
        root = Path(scratch) / "RattleOS-Core"
        html = (root / "START-HERE.html").read_text(encoding="utf-8")
        marker = '<script type="application/json" id="replay">'
        if html.count(marker) != 1 or json.loads(html.split(marker)[1].split("</script>")[0]) != expected:
            raise RuntimeError("The replay does not match the current predictions. Check the sample and recorded results.")
        for name in FILES:
            if (root / name).read_bytes() != (ROOT / name).read_bytes():
                raise RuntimeError("Unexpected file in the demonstration.")
        for task, options in (("forecast", ["--date", "week", "--target", "demand"]),
                              ("risk", ["--date", "date", "--target", "late", "--feature", "backlog"])):
            run = subprocess.run([sys.executable, "-S", "-m", "apps.predictions", "--task", task, *options],
                                 input=(root / f"examples/predictions/{task}.csv").read_bytes(), cwd=root,
                                 env={}, capture_output=True, timeout=15, check=True)
            result = json.loads(run.stdout)
            values = [row["estimate"] for row in result["predictions"]]
            if not result["requires_review"] or not result["beat_baseline"]:
                raise RuntimeError("Missing review or failed example.")
            if not (values == [218.5] if task == "forecast" else len(values) == 2 and values[0] < values[1]):
                raise RuntimeError("Unexpected predictions.")
            print(task, result["used"], values)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (output / (path.name + ".sha256")).write_text(f"{digest}  {path.name}\n")
    print(path.name, digest)
    return path


if __name__ == "__main__":
    build(ROOT / "dist")
