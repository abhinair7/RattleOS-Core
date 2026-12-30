"""Point-in-time checks for one numeric series or a binary outcome with numeric inputs."""
import argparse
from calendar import monthrange
import csv
from datetime import date, timedelta
import io
from itertools import groupby
import json
import math
import re
import statistics
import sys


def example(task):
    start = date(2025, 1, 6)
    rows = ["week,demand" if task == "forecast" else "date,order_id,backlog,late"]
    for i in range(61):
        day = start + timedelta(days=7 * i)
        if task == "forecast":
            rows.append(f"{day},{100 + 2*i + (0, 1, -1)[i % 3] if i < 60 else ''}")
        else:
            for j in range(2):
                backlog = (7 * i + 13 * j) % 20
                late = int(backlog >= 12) if i < 60 else ""
                rows.append(f"{day},O{i:02d}{j},{backlog},{late}")
    return "\n".join(rows)


def table(raw):
    if not isinstance(raw, str) or not 0 < len(raw) <= 1_000_000 or "\x00" in raw:
        raise ValueError("Choose a UTF-8 CSV up to one million characters.")
    try:
        reader = csv.reader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
        names = [h.strip() for h in next(reader, [])]
        if not 2 <= len(names) <= 64 or len(set(h.casefold() for h in names)) != len(names) or any(
                not h or len(h) > 80 or not h.isprintable() for h in names):
            raise ValueError("Provide 2–64 distinct column headings.")
        rows = []
        for i, values in enumerate(reader, 2):
            if len(values) != len(names) or i > 5001:
                raise ValueError("Check row lengths and keep to 5,000 records.")
            rows.append(dict(zip(names, (v.strip() for v in values))))
    except csv.Error:
        raise ValueError("Check the CSV format.") from None
    if not rows:
        raise ValueError("Include data below the headings.")
    return names, rows


def inspect(body):
    names, rows = table(body.get("csv"))
    def guess(options):
        return next((h for h in names if h.casefold() in options), "")
    day = guess({"date", "week", "month", "day", "as_of", "timestamp"})
    target = guess({"late", "delayed", "demand", "sales", "units", "volume", "defect", "outcome", "target"})
    if not target:
        blanks = [h for h in names if any(not r[h] for r in rows) and any(r[h] for r in rows)]
        target = blanks[0] if len(blanks) == 1 else ""
    task = "risk" if target and {r[target] for r in rows if r[target]} == {"0", "1"} else "forecast"
    candidates = []
    for key in names:
        if key in (day, target) or private_input(key):
            continue
        try:
            if len({number(row[key], i) for i, row in enumerate(rows)}) >= 2:
                candidates.append(key)
        except ValueError:
            continue
    return dict(columns=names, date=day, target=target, task=task, rows=len(rows), candidates=candidates)


def private_input(key):
    words = re.sub(r"([a-z])([A-Z])", r"\1_\2", key).casefold()
    return bool(set(re.split("[^a-z0-9]+", words)) & {
        "id", "ssn", "phone", "email", "name", "address", "actual", "resolved", "delivered",
        "shipped", "outcome", "label", "result", "received", "completed", "closed", "failuredate"})


def number(text, row):
    try:
        x = float(text)
        if not math.isfinite(x) or abs(x) > 1e12:
            raise ValueError
        return x
    except ValueError:
        raise ValueError(f"Check the numeric values in record {row}.") from None


def limits(body):
    delay = body.get("delay_days", 0)
    capacity = body.get("reviews_per_day")
    tolerance = body.get("tolerance")
    if type(delay) is not int or not 0 <= delay <= 3650 or (delay and body["task"] != "risk"):
        raise ValueError("Use 0–3,650 whole days for the delay before an outcome is known.")
    if capacity is not None and (body["task"] != "risk" or type(capacity) is not int or not 1 <= capacity <= 5000):
        raise ValueError("Use 1–5,000 whole reviews per date.")
    if tolerance is not None and (body["task"] != "forecast" or type(tolerance) not in (int, float)
                                  or not 0 <= tolerance <= 1e12):
        raise ValueError("Use a non-negative forecast tolerance up to one trillion.")
    return delay, capacity, tolerance


def cadence(days):
    if all(b.year * 12 + b.month == a.year * 12 + a.month + 1 for a, b in zip(days, days[1:])):
        if all(d.day == monthrange(d.year, d.month)[1] for d in days):
            return "month-end"
        if len({d.day for d in days}) == 1:
            return "monthly"
    if len(set((b - a).days for a, b in zip(days, days[1:]))) == 1:
        return "fixed"
    raise ValueError("Check the dates for gaps. Use evenly spaced dates or the same day or end of each month.")


def next_date(days):
    last = days[-1]
    kind = cadence(days)
    try:
        if kind == "fixed":
            return last + (last - days[-2])
        year, month = last.year + last.month // 12, last.month % 12 + 1
        day = monthrange(year, month)[1] if kind == "month-end" else last.day
        return date(year, month, day)
    except (OverflowError, ValueError):
        raise ValueError("Cannot infer the next date. Check the calendar and use a consistent period.") from None


def prepare(body):
    names, rows = table(body.get("csv"))
    day, goal, task = (body.get(k) for k in ("date", "target", "task"))
    if day not in names or goal not in names or day == goal or task not in ("risk", "forecast"):
        raise ValueError("Choose a task, a date and a different outcome column.")
    features = body.get("features", [])
    if not isinstance(features, list) or any(f not in names or f in (day, goal) for f in features):
        raise ValueError("Check the chosen columns.")
    if task == "risk" and (not 1 <= len(features) <= 8 or len(set(features)) != len(features)):
        raise ValueError("Choose 1–8 numeric inputs known before the outcome.")
    if task == "forecast" and features:
        raise ValueError("A forecast uses the dated series only.")
    if any(private_input(f) for f in features):
        raise ValueError("Remove identifiers, personal fields and outcome-like inputs.")
    known, unknown = [], []
    for n, r in enumerate(rows, 2):
        try:
            d = date.fromisoformat(r[day])
            if d.isoformat() != r[day]:
                raise ValueError
        except ValueError:
            raise ValueError(f"Record {n} needs a date in YYYY-MM-DD format.") from None
        y = number(r[goal], n) if r[goal] else None
        if task == "risk" and y not in (None, 0, 1):
            raise ValueError("Risk outcomes must be 0, 1 or blank.")
        (unknown if y is None else known).append((d, n, [number(r[f], n) for f in features], y))
    known.sort()
    unknown.sort()
    days = sorted(set(r[0] for r in known))
    if len(days) < 30:
        raise ValueError("Supply outcomes on at least 30 different dates for a time-based test.")
    limits(body)
    for key in names:
        if key.casefold() in ("uom", "unit", "units_of_measure", "unit_of_measure"):
            values = {r[key].casefold() for r in rows}
            if len(values) != 1 or "" in values:
                raise ValueError("Mixed or missing units. Reconcile measurements before comparison.")
        if task == "forecast" and key.casefold() in ("part_id", "sku", "sensor_id", "machine_id", "site_id"):
            if len({r[key] for r in rows}) > 1:
                raise ValueError("Choose one part, sensor or site per forecast.")
    if task == "forecast" and not unknown:
        unknown = [(next_date(days), None, [], None)]
    if not unknown or unknown[0][0] <= days[-1]:
        raise ValueError("Leave outcomes blank only for future rows after the last observed date.")
    if task == "forecast":
        if len(unknown) != 1 or len(days) != len(known) or unknown[0][0] != next_date(days):
            raise ValueError("Use one row per regular period, without gaps, and at most one blank next period.")
    cuts = [days[len(days) * pct // 5] for pct in (3, 4)]
    a, b = [next(i for i, r in enumerate(known) if r[0] == cut) for cut in cuts]
    if task == "risk":
        train = eligible(known[:a], known[a][0], body.get("delay_days", 0))
        if len({r[3] for r in train}) < 2:
            raise ValueError("The training period needs both outcomes.")
        for j in range(len(features)):
            if any(all(r[2][j] == abs(y - r[3]) for r in train) for y in (0, 1)):
                raise ValueError("An input duplicates the outcome or its inverse. Check for leakage.")
    return task, known, unknown, a, b


def eligible(history, at, delay):
    # Conservative day-level timing. Exclude same-day completions.
    records = [r for r in history if (at - r[0]).days > delay]
    if len({r[0] for r in records}) < 10:
        raise ValueError("Too little history after the outcome delay. Add older records covering at least 10 eligible dates.")
    return records


def review(rows, estimates, capacity):
    caught = missed = checked = first = 0
    for _, day in groupby(zip(rows, estimates), key=lambda pair: pair[0][0]):
        batch = list(day)
        ranked = sorted(batch, key=lambda pair: -pair[1])
        first += sum(int(row[3]) for row, _ in batch[:capacity])
        caught += sum(int(row[3]) for row, _ in ranked[:capacity])
        missed += sum(int(row[3]) for row, _ in ranked[capacity:])
        checked += min(capacity, len(batch))
    return dict(reviews_per_day=capacity, reviewed=checked, caught=caught, missed=missed,
                false_alarms=checked-caught, caught_in_file_order=first)


def risk_models(train, inputs):
    rate = statistics.mean(r[3] for r in train)
    # A transparent one-level decision tree, fitted only on older observations.
    best, groups = math.inf, [rate] * len(inputs)
    for j in range(len(inputs[0])):
        ordered = sorted((r[2][j], r[3]) for r in train)
        total = sum(y for _, y in ordered)
        left = 0
        for i, (x, y) in enumerate(ordered[:-1], 1):
            left += y
            right = total - left
            n = len(ordered) - i
            if min(i, n) < 5 or ordered[i][0] == x:
                continue
            loss = total - left * left / i - right * right / n
            if loss < best:
                best = loss
                split = j, x, (left + 1) / (i + 2), (right + 1) / (n + 2)
    if math.isfinite(best):
        j, threshold, lo, hi = split
        groups = [lo if row[j] <= threshold else hi for row in inputs]
    return {"Historical rate": [rate] * len(inputs), "One split": groups}


def forecast_models(contexts):
    return {"Last value": [h[-1] for h in contexts],
            "Recent average": [statistics.mean(h[-4:]) for h in contexts],
            "Recent trend": [h[-1] + (h[-1] - h[-5]) / 4 for h in contexts]}


def run(body, specialist=None):
    result = compare(*prepare(body), specialist, *limits(body))
    return dict(result, target=body["target"], features=body.get("features", []))


def diagnostics(rows, scores, reference, risk):
    """Summarize paired performance across time. These are descriptive, not independent trials."""
    dates = sorted({r[0] for r in rows})
    split = dates[len(dates)//2]
    periods = []
    bins = [[] for _ in range(5)]
    for early in (True, False):
        pairs = [(r, v, ref) for r, v, ref in zip(rows, scores, reference) if (r[0] < split) == early]
        def loss(p, y):
            return (p-y)**2 if risk else abs(p-y)
        periods.append(dict(start=pairs[0][0][0].isoformat(), end=pairs[-1][0][0].isoformat(), count=len(pairs),
                            score=statistics.mean(loss(v, r[3]) for r, v, _ in pairs),
                            baseline=statistics.mean(loss(ref, r[3]) for r, _, ref in pairs)))
        if risk:
            for row, estimate, _ in pairs:
                bins[min(4, int(estimate * 5))].append((estimate, row[3]))
    calibration = [dict(count=len(bucket), mean_score=statistics.mean(x for x, _ in bucket),
                        event_rate=statistics.mean(y for _, y in bucket)) for bucket in bins if bucket]
    return dict(periods=periods, calibration=calibration)


def compare(task, known, future, a, b, specialist, delay=0, capacity=None, tolerance=None):
    risk = task == "risk"
    if specialist and len(known) + len(future) > 512:
        raise ValueError("The optional CPU comparison supports at most 512 rows.")
    fit_counts = []
    def predict(start, rows):
        if risk:
            inputs = [row[2] for row in rows]
            history = eligible(known[:start], rows[0][0], delay)
            fit_counts.append(len(history))
            methods = risk_models(history, inputs)
            if specialist:
                train = [(r[2], r[3]) for r in history]
                methods["TabICL"] = specialist.classify(train, inputs)
                if hasattr(specialist, "controls"):
                    methods.update(specialist.controls(train, inputs))
        else:
            # Every backtest is a separate one-step forecast. Never include its target.
            contexts = [[r[3] for r in known[max(0, i - 128):i]] for i in range(start, start + len(rows))]
            methods = forecast_models(contexts)
            if specialist:
                methods["Chronos-Bolt Tiny"] = specialist.forecast(contexts)
        for outputs in methods.values():
            if len(outputs) != len(rows) or any(not math.isfinite(v) or abs(v) > 1e15 or
                                                (risk and not 0 <= v <= 1) for v in outputs):
                raise ValueError("A model returned invalid predictions.")
        return methods

    def score(start, stop):
        rows = known[start:stop]
        estimates = predict(start, rows)
        return {name: statistics.mean(abs(p - row[3]) ** (2 if risk else 1)
                                      for p, row in zip(values, rows)) for name, values in estimates.items()}, estimates

    # Do not choose a method on outcomes that had not yet arrived at test time.
    end_selection = len(eligible(known[:b], known[b][0], delay)) if risk else b
    end_test = len(eligible(known, future[0][0], delay)) if risk else len(known)
    tested = known[b:end_test]
    if any(len({r[0] for r in section}) < 5 for section in (known[a:end_selection], tested)):
        raise ValueError("Outcome delay leaves fewer than five dates for selection or testing. Add more history.")
    validation, _ = score(a, end_selection)
    baseline = next(iter(validation))
    chosen = min(validation, key=validation.get)
    test, held = score(b, end_test)
    better = test[chosen] < test[baseline]
    # Never select another model by looking at the final test. Show the simple
    # baseline if the choice failed and mark all output as review-only.
    used = chosen if better else baseline
    forecast = predict(len(known), future)[used]
    error = None
    if not risk:
        residuals = sorted(abs(p - r[3]) for p, r in zip(held[used], tested))
        error = residuals[math.ceil(.8 * len(residuals)) - 1]
    checks = diagnostics(tested, held[chosen], held[baseline], risk)
    warnings = []
    if better and any(p["score"] >= p["baseline"] for p in checks["periods"]):
        warnings.append("The advantage did not hold across both halves of the test. Recheck on new dates.")
    if len(set(r[0] for r in tested)) < 20:
        warnings.append("Under 20 test dates. Check the result on more new dates before relying on it.")
    impact = None
    if risk:
        if len({r[3] for r in tested}) < 2:
            warnings.append("Only one outcome occurred in the final test. Both outcomes need evaluation.")
        if capacity is not None:
            impact = review(tested, held[used], capacity)
            if impact["caught"] <= impact["caught_in_file_order"]:
                warnings.append("Ranking did not catch more events than file order at this review capacity.")
        history = known[:fit_counts[-1]]
        ranges = [(min(values), max(values)) for values in zip(*(r[2] for r in history))]
        if any(any(not lo <= x <= hi for (lo, hi), x in zip(ranges, r[2])) for r in future):
            warnings.append("New inputs fall outside the historical range. Check the original records.")
    elif tolerance is not None:
        impact = dict(tolerance=tolerance, outside=sum(v > tolerance for v in residuals),
                      baseline_outside=sum(abs(p-r[3]) > tolerance for p, r in zip(held[baseline], tested)))
    return {"task": task, "diagnostics": checks, "warnings": warnings, "impact": impact, "delay_days": delay,
            "fit_rows": fit_counts if risk else None,
            "metric": "Brier score" if risk else "Mean absolute error",
            "validation_start": known[a][0].isoformat(), "test_start": known[b][0].isoformat(),
            "train_rows": a, "validation_rows": end_selection-a, "test_rows": len(tested),
            "test_end": tested[-1][0].isoformat(), "latest_observed": known[end_test-1][0].isoformat(),
            "excluded_labels": (b-end_selection) + (len(known)-end_test),
            "baseline": baseline, "selected": chosen, "used": used, "beat_baseline": better,
            "requires_review": True, "methods": [{"name": name, "validation": val, "test": test[name]}
                                                 for name, val in validation.items()],
            "predictions": [{"row": r[1], "date": r[0].isoformat(), "estimate": value,
                             "historical_error_band": [value-error, value+error] if error is not None else None}
                            for r, value in zip(future, forecast)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=["forecast", "risk"], required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--feature", action="append", default=[])
    parser.add_argument("--delay-days", type=int, default=0)
    parser.add_argument("--reviews-per-day", type=int)
    parser.add_argument("--tolerance", type=float)
    parser.add_argument("--models", help="folder with operator-provisioned local weights for the optional comparison")
    args = parser.parse_args()
    try:
        body = dict(csv=sys.stdin.read(1_000_001), date=args.date, target=args.target, task=args.task, features=args.feature,
                    delay_days=args.delay_days, reviews_per_day=args.reviews_per_day, tolerance=args.tolerance)
        specialist = None
        if args.models:
            prepare(body)
            from apps.specialists import LocalModels
            specialist = LocalModels(args.models)
        print(json.dumps(run(body, specialist), allow_nan=False))
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
