# Two decisions in one minute

Extract the ZIP, then double-click **START-HERE.html**. In a source checkout, open **examples/predictions/index.html**. The recorded examples work offline in a browser with JavaScript. You need no account, model weights or Python to view them.

Start with one review each Monday. Try two and watch how the extra attention changes the number of missed orders and false alarms. Switch to **Weekly demand** and change the tolerance. Open **How do we know?** to inspect the test and its source data.

## Reproduce the calculations

From the RattleOS-Core folder, use Python 3.9 or newer for the two calculations. Both use only the standard library.

1. For a separate example, open `examples/gate/index.html` in a browser. Set the shop's daily limit to 10%. The second proposed increase would move a $120 item to $142. Inspect the replay to see what the shop actually accepted. This page replays recorded calls.
2. From the extracted RattleOS-Core folder, run `python3 -m apps.predictions --task forecast --date week --target demand --tolerance 2 < examples/predictions/forecast.csv`. Set the tolerance to 1 to repeat the other demand scenario.
3. Run `python3 -m apps.predictions --task risk --date date --target late --feature backlog --reviews-per-day 1 < examples/predictions/risk.csv`. Compare the two unknown orders at the end of the file. Try changing their backlog values or increasing the reviews to 2. The HTML replay stays fixed when you edit the CSV. An estimate never sends a message or updates an order.

## Read the result

The first 60% of dates supply training history. The next 20% select a method. The final 20% check it against a baseline. A tie or loss uses the baseline. Lower error is better. Forecasts use the most recent 128 observations at most and predict one period at a time. The observed error band is descriptive and can understate future errors.

For binary outcomes, a one-split tree competes with the historical event rate. Scores are uncalibrated. Check which inputs and prior outcomes really were available at prediction time. Avoid future information and personal fields. Automatic checks cannot detect every leak. Use one regular series or dated binary outcomes on at least 30 distinct dates. Use YYYY-MM-DD dates. Blank outcomes belong only at the end of the timeline.

The portable demo contains a replay and the standard-library prediction tools. The full [project](https://github.com/abhinair7/RattleOS-Core) adds the desktop, optional CPU models, MCP gate and business workflows. The demo makes no claim of production verification.
