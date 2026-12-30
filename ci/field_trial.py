"""Forward-only checks on public ETTh recordings. Read local files, never send data."""
import argparse
import csv
from datetime import datetime, timedelta
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps import predictions  # noqa: E402

HASHES = ("f18de3ad269cef59bb07b5438d79bb3042d3be49bdeecf01c1cd6d29695ee066",
          "a3dc2c597b9218c7ce1cd55eb77b283fd459a1d09d753063f944967dd6b9218b")
CUTS = (365, 455, 545, 635)


def daily(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Expected the original hourly ETT file. Check the source and order.")
    rows = list(csv.DictReader(io.StringIO(raw.decode())))
    start = datetime(2016, 7, 1)
    if len(rows) != 17420 or any(r["date"] != str(start + timedelta(hours=i)) for i, r in enumerate(rows)):
        raise ValueError("Inconsistent hourly timeline.")
    # The final day has only 20 hours. Do not score or impute it.
    return [(rows[i]["date"][:10], statistics.mean(float(r["OT"]) for r in rows[i:i+24]))
            for i in range(0, len(rows)-23, 24)]


def forward(series):
    for cut in CUTS:
        raw = "date,temperature\n" + "\n".join(f"{d},{y}" for d, y in series[:cut])
        choice = predictions.run(dict(csv=raw, task="forecast", date="date", target="temperature"))
        contexts = [[y for _, y in series[i-128:i]] for i in range(cut, cut+90)]
        observed = [y for _, y in series[cut:cut+90]]
        errors = {name: statistics.mean(abs(p-y) for p, y in zip(values, observed))
                  for name, values in predictions.forecast_models(contexts).items()}
        yield dict(start=series[cut][0], end=series[cut+89][0], selected=choice["used"], mae=errors)


def features(series, other, i):
    # The prediction for day i is made after both sites report day i-1.
    y = [v for _, v in series[i-7:i]]
    z = [v for _, v in other[i-7:i]]
    return [y[-1], y[-1]-y[-2], y[-1]-statistics.mean(y), z[-1]-z[-2], z[-1]-statistics.mean(z)]


def trial(series, other, models=None):
    """Exploratory rise/no-rise task, distinct from the numerical forecast."""
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    def equation(history, labels, query):
        scaler = StandardScaler().fit(history)
        x = scaler.transform(history)
        w = np.asarray(labels, dtype=float)
        # Fractional labels using a pair of complementary sample weights per record.
        model = LogisticRegression(C=1.0, solver="liblinear", random_state=0, max_iter=500)
        model.fit(np.vstack([x, x]), np.r_[np.ones(len(x)), np.zeros(len(x))], sample_weight=np.r_[w, 1-w])
        return model.predict_proba(scaler.transform(query))[:, 1]

    if [r[0] for r in series] != [r[0] for r in other]:
        raise ValueError("The two sites must share an observation calendar.")
    rows = [features(series, other, i) for i in range(7, len(series))]
    labels = [int(series[i][1] > series[i-1][1]) for i in range(7, len(series))]
    # Freeze one independent, last 90-day evaluation for every variant.
    train, query = rows[-360:-90], rows[-90:]
    target, actual = labels[-360:-90], labels[-90:]
    guesses = {"historical_rate": [statistics.mean(target)] * 90}
    for n in (1, 3, 5):
        guesses[f"logistic_{n}"] = equation([r[:n] for r in train], target, [r[:n] for r in query])
    if models:
        context = [[v for _, v in series[i-32:i]] for i in range(len(series)-360, len(series))]
        frozen = models.forecast(context)
        encoded = [[x[0], x[1], y-x[0]] for x, y in zip(rows[-360:], frozen)]
        guesses["logistic_frozen"] = equation(encoded[:270], target, encoded[270:])
        for name, inputs in (("history", [r[:3] for r in rows[-360:]]), ("frozen", encoded),
                             ("both_sites", rows[-360:])):
            guesses["tabicl_" + name] = models.classify(list(zip(inputs[:270], target)), inputs[270:])
        guesses.update(models.controls(list(zip(train, target)), query))
        soft = []
        for k in (90, 150, 210):
            soft.extend(models.classify(list(zip(train[:k], target[:k])), train[k:k+60]))
        for name, values in (("teacher", soft), ("labels", target[90:])):
            guesses["student_" + name] = equation([r[:3] for r in train[90:]], values, [r[:3] for r in query])
    if any(len(scores) != 90 or not all(math.isfinite(p) and 0 <= p <= 1 for p in scores)
           for scores in guesses.values()):
        raise ValueError("Incomplete or invalid scores.")
    return {key: float(statistics.mean((p-y)**2 for p, y in zip(scores, actual))) for key, scores in guesses.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs=2, type=Path)
    parser.add_argument("--models", type=Path)
    args = parser.parse_args()
    models = None
    if args.models:
        from apps.specialists import LocalModels
        models = LocalModels(args.models)
    series = [daily(file, digest) for file, digest in zip(args.files, HASHES)]
    for i in (0, 1):
        result = dict(site=i+1, windows=list(forward(series[i])), brier=trial(series[i], series[1-i], models))
        print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
