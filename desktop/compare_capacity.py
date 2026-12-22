"""Paired burst trials with common arrivals, service draws and classifier delays."""

import json
from pathlib import Path
from statistics import median
from desktop.replay import queue


def measure(report, seeds=100):
    if report["stage"] != "Complete" or not 1 <= seeds <= 1000:
        raise ValueError("Expected completed report and 1-1000 seeds")
    for row in report["rows"]:
        delays = [c["ms"] + row["ms"] + report["gateP95"] for c in row["cases"]]
        prior = bool(
            row["checks"] and row["quote"] and row["cases"][0]["previous"] == "Read"
        )
        for rate in (2, 4):
            for mode, auto, extra in [
                ("prior", prior, 0),
                ("scoped", row["auto"], 0),
                ("reserve", row["auto"], 3),
            ]:
                runs = [
                    queue(
                        delays,
                        rate,
                        report["staff"],
                        row["target"],
                        seed,
                        read_only=auto,
                        reserve=extra,
                    )
                    for seed in range(seeds)
                ]
                yield dict(
                    profile=row["name"],
                    mode=mode,
                    rate=rate,
                    seeds=seeds,
                    staff=report["staff"],
                    reserve=extra,
                    target=row["target"],
                    median_p95=round(median(r["p95"] for r in runs), 2),
                    met=sum(r["p95"] <= row["target"] for r in runs),
                    median_diverted=median(r["diverted"] for r in runs),
                )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--seeds", type=int, default=100)
    args = parser.parse_args()
    print(
        json.dumps(
            list(measure(json.loads(args.report.read_text()), args.seeds)), indent=2
        )
    )
