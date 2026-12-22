"""Matched-arrival sensitivity analysis for a completed synthetic replay."""

import argparse
import json
from pathlib import Path
from statistics import median
from desktop.replay import queue, percentile


def capacity(report, seeds=30):
    if report["stage"] != "Complete" or not 1 <= seeds <= 1000:
        raise ValueError("Expected a completed experiment and 1 to 1000 seeds")
    for row in report["rows"]:
        if "auto" not in row:
            raise ValueError("Replay predates scoped reads")
        for staff in [4, 7, 10, 12]:
            for scoped in [False, True]:
                # Conservative sensitivity test. Charge all requests the measured
                # gate p95. This is deliberately different from a single run.
                delays = [c["ms"] + row["ms"] + report["gateP95"] for c in row["cases"]]
                runs = [
                    queue(
                        delays,
                        report["rate"],
                        staff,
                        row["target"],
                        seed,
                        read_only=scoped and row["auto"],
                    )
                    for seed in range(seeds)
                ]
                p = [r["p95"] for r in runs]
                yield dict(
                    profile=row["name"],
                    staff=staff,
                    scoped=scoped,
                    eligible=row["auto"],
                    minutes=row["target"],
                    rate=report["rate"],
                    seeds=seeds,
                    median_p95=round(median(p), 2),
                    p10=percentile(p, 0.1),
                    p90=percentile(p, 0.9),
                    within_target=sum(v <= row["target"] for v in p),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--seeds", type=int, default=30)
    args = parser.parse_args()
    results = capacity(json.loads(args.report.read_text()), args.seeds)
    print(json.dumps(list(results), indent=2))
