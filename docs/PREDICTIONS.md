# Which order should we check first?

On Home, choose **Forecast demand or check order risk**. Choose **Try late orders**. With one review per day, how many delays would you catch? Increase the limit to two. If someone can already check every order, a better ranking saves no reviews.

Use the [portable demo](https://github.com/abhinair7/RattleOS-Core/releases/download/decision-demo-v0.1.0-preview.1/RattleOS-Decision-Demo.zip) for an offline replay. To compute the results yourself, run these from the extracted demo folder or repository root. The built-in methods use Python 3.9+ and the standard library.

```sh
python3 -m apps.predictions --task risk --date date --target late --feature backlog --reviews-per-day 1 < examples/predictions/risk.csv
python3 -m apps.predictions --task forecast --date week --target demand --tolerance 2 < examples/predictions/forecast.csv
```

| Question | Result on the synthetic final test | How to read it |
|---|---|---|
| Can one reviewer spot more late orders? | 10 caught, 1 missed and 2 false alarms in 12 reviews. File order caught 6. | Rank by estimated risk within each date. Ties keep file order. Repeat with `--reviews-per-day 2` and both approaches catch all 11 in 24 reviews. |
| How often is the forecast off by more than two units? | 4 of 12 weeks with the recent trend, 8 with the previous value. | The next estimate is 218.5 units. A planner still needs to check pack size, available stock and lead time. |

These are small constructed examples. A flag means a late order landed in the review queue. It says nothing about whether a person could have prevented the delay. A prediction never places an order, changes a machine setting or sends an email.

## Which records can we trust?

Choose **Check a messy ERP**, open **What needs attention?** and inspect an inventory mismatch. Choose an eligible part and **Use daily sales for this part** to test its history. For your own export, choose **Check my ERP exports**. Select `parts.csv`, `inventory.csv`, `purchase_orders.csv` and `sales.csv` together, up to 1 MB combined. Follow the [required headings](../apps/erpcheck.py) and keep a copy of the original records.

[Messy ERP](https://github.com/abhinair7/messy-erp) plants known problems in synthetic business data. The [four exports](../examples/messy-erp/) use seed 7, 40 original parts, 60 days of history and a problem rate of 0.1. The [export script](../examples/messy-erp/export.py) and [MIT license](../examples/messy-erp/LICENSE) accompany the sample. RattleOS reads CSV records with no database privileges. The separate answer key is for tests only.

The audit checks for possible duplicate parts, missing reorder points, conflicting units, negative stock, open orders with receipts and orders for unknown parts. In this fixture it flags 19 issues across 1,218 records. Both sides of a possible duplicate are held out. Five parts qualify for a forecast. The other 39 include parts without continuous observations. A missing day could be an incomplete export, so provide explicit zeroes for confirmed days without sales.

Run this example from the full repository to see why a simple method can still win.

```sh
python3 - <<'PY'
from apps.erpcheck import audit
from apps.predictions import run

report = audit({"example": True})
print(len(report["issues"]), "findings", len(report["eligible"]), "eligible parts")
item = audit({"example": True, "part_id": "1"})
result = run(dict(csv=item["csv"], task="forecast", date="date", target="demand"))
print(result["used"], result["warnings"])
PY
```

Only active parts measured in individual units with clean checks and daily sales across the entire export span of at least 30 days qualify. The forecast uses recorded quantities sold. Stockouts can hide unmet demand. Verify the source system, date coverage, part identity and counting units before acting.

## Try your own table

Start with a UTF-8 CSV, up to 1 MB in the desktop, with 2–64 distinct headings, at most 5,000 rows and known outcomes on at least 30 distinct dates. Use YYYY-MM-DD dates. Remove personal data, secrets and irrelevant columns before import. The desktop reads the supplied file locally. Treat downloaded predictions and evaluation reports as business data.

- **Order or defect risk.** Enter 1 for the event and 0 for its absence. Leave future outcomes blank and supply 1–8 numeric inputs known at the decision time. The initial training window needs both outcomes. Use `--delay-days 7` if outcomes take seven days to arrive. A label becomes eligible only after those seven days have passed. Choose a conservative delay when timing varies.
- **Demand or equipment readings.** Use one series and one consistent unit. Supply a row at fixed intervals, on the same day of each month, or at each month end. RattleOS infers the next date or accepts one blank next outcome. Check the instrument, calibration, sampling schedule and any maintenance interruptions. Never fill missing measurements with zero by default.

The checks reject some obvious leaks such as identifiers, copied outcomes and mixed units in recognized columns. They cannot tell when an input became available, detect every proxy or verify that the file is complete. For a new site, supplier or machine, run a separate evaluation on that population.

## How do we know?

1. Sort dates and keep observations from each date together. The first 60% of dates supply history, the next 20% select the method and the most recent 20% test it. Boundaries round down. For risk, exclude labels unavailable at each boundary from fitting and evaluation. At least ten training dates and five dates in each evaluation period must remain.
2. For risk, compare the historical event rate with a tree that splits once. Each leaf needs five observations. Its score is `(events + 1) / (observations + 2)`. Compare methods using the **Brier score**, the mean squared difference between each estimate and its 0 or 1 outcome. Treat the scores as uncalibrated.
3. For forecasts, compare the last value, the mean of the last four observations and a trend extending the average change over four intervals. Every estimate predicts one step ahead using only prior observations, up to 128. Compare **mean absolute error**, the average distance from the observed value in its original units.
4. Lower scores win. Keep the method chosen on the selection dates only if it beats the baseline on the later test. Ties and losses use the baseline. The review limit and error tolerance measure operational consequences separately. A lower error can still produce a useless queue.

The displayed forecast band adds and subtracts the observed 80th percentile of absolute test errors. Future coverage is unknown. A short test, a change in the process or repeated tuning on the same dates can mislead. Because fallback uses the final test, collect fresh outcomes before making performance claims about the resulting policy.

## Compare optional CPU models

An operator can add [TabICL v2](https://huggingface.co/jingang/TabICL) for binary outcomes or [Chronos-Bolt Tiny](https://huggingface.co/amazon/chronos-bolt-tiny) for forecasts. Review the publishers’ licenses before downloading. The project ships neither checkpoint. The models use your history as context and leave pretrained weights unchanged.

For a disposable Linux CPU environment with Python 3.12, follow the [integration workflow](../.github/workflows/prediction-models.yml) to install its pinned dependencies. Place the desired files in one trusted folder outside the repository.

| File | Publisher download |
|---|---|
| `tabicl-classifier-v2-20260212.ckpt` | [TabICL classifier](https://huggingface.co/jingang/TabICL/resolve/main/tabicl-classifier-v2-20260212.ckpt) |
| `model.safetensors` | [Chronos-Bolt Tiny](https://huggingface.co/amazon/chronos-bolt-tiny/resolve/main/model.safetensors) |

```sh
export RATTLEOS_PREDICTION_MODELS="$HOME/rattle-models"
python3 ci/prediction_models.py
```

This integration check needs **both** files. For a single desktop comparison, set the variable to the absolute folder path before starting the desktop, then choose the installed model. The loader checks the [pinned SHA-256 digests](../apps/specialists.py) before use. Downloads occur during provisioning. The comparison uses local files only.

The desktop runs one optional comparison at a time with a three-minute deadline, a 512-row limit and checks for company restrictions. The standalone CLI accepts `--models /absolute/path` in a trusted environment and runs in the calling process, outside the desktop policy and timeout. Use synthetic examples first.

## Test outside the selection period

A lower score on a small test can disappear in the next month. Open **How do we know?** to compare the selected method with the baseline on both halves of the test. For a binary outcome, inspect mean predictions against event rates in five equal-width buckets. Empty buckets are omitted. These are diagnostics on observed data. They do not recalibrate predictions or establish a confidence interval. The test is used for the fallback decision, so evaluate that policy separately on untouched future records.

### Real readings, two different questions

Download the [two hourly ETT files](https://github.com/zhouhaoyi/ETDataset/tree/main/ETT-small) from Zhou et al. into a scratch directory. The test checks the file hashes and every timestamp. It averages 24 hourly oil temperatures per day and drops the incomplete last day from both sites. It assumes the previous day's readings have arrived at both sites. Delays would require lagging the inputs further.

Run in a separate Python environment with NumPy and scikit-learn. The optional model check in GitHub Actions also runs this script with the pinned weights and the `--models` flag. No third-party data or weights are bundled.

```sh
python3 ci/field_trial.py /path/to/ETTh1.csv /path/to/ETTh2.csv
```

**How warm tomorrow?** Start with 365 complete days. Re-select the built-in method before each of four non-overlapping 90-day windows, then issue a fresh one-day forecast after each new observation. Each window chose the last value. These are mean absolute errors across 360 predictions per site, in source units.

| Site | Last value | Four-day average | Recent trend |
| --- | ---: | ---: | ---: |
| ETTh1 | 1.332 | 1.783 | 1.563 |
| ETTh2 | 2.295 | 3.150 | 2.716 |

**Will temperature rise?** A separate exploratory comparison fits on 270 days and tests on the final 90 days. The event means the daily average strictly increased. Lower Brier scores are better. Logistic regression uses training-only scaling, fixed regularization and no tuning. The history adds the most recent change and deviation from the seven-day mean. The other site adds its corresponding two changes, joined by date.

| Site | Historical rate | Last reading | Local history | With other site |
| --- | ---: | ---: | ---: | ---: |
| ETTh1 | 0.248 | 0.244 | 0.217 | 0.210 |
| ETTh2 | 0.249 | 0.249 | 0.223 | 0.206 |

The optional CPU risk comparison fits regularized logistic regression and shallow boosted trees alongside TabICL on the same eligible rows. The optional trials replace one handcrafted feature with the change forecast by Chronos-Bolt Tiny, compare TabICL with logistic regression, and compare two three-input logistic students. One learns from hard labels and one from forward-only TabICL scores. The teacher sees only prior dates in each training block. No claim of independent pretraining data is possible. This is a small feasibility study on two related series. It does not reproduce a vendor benchmark, establish statistical significance or test all industrial conditions. Different feature variants share the final dates. Do not pick a deployment winner on them.

### Frozen-model comparison

[CPU run on the two ETT recordings](https://github.com/abhinair7/RattleOS-Core/actions/runs/52614262022/job/162812122529) with the same next-day rise definition. Each column is the Brier score on the same final 90 dates at that site.

| Model and inputs | ETTh1 | ETTh2 |
| --- | ---: | ---: |
| TabICL, local history | 0.21308 | 0.22394 |
| TabICL, one feature replaced with a Chronos-Bolt Tiny forecast change | 0.22227 | 0.25211 |
| TabICL, both sites | 0.21004 | 0.20598 |
| Logistic regression, both sites | 0.21030 | 0.20557 |
| Boosted trees, both sites | 0.22913 | 0.23100 |
| Three-input logistic student, earlier TabICL scores | 0.21880 | 0.22741 |
| Same student trained on hard labels | 0.23320 | 0.29187 |

The two-site models assume both reporting systems are current. The student comparison uses 180 training dates in both arms. The teacher also used the first 90 dates and two additional inputs. The experiment does not isolate an effect of distillation alone. The 270-day full logistic control outperformed both students at both sites. These comparisons use no vendor predictions. They do not establish superiority over a competing product.
