# Can we cover the next shift?

Open the extracted Rattle-Shift.html in a current browser. Everything runs offline. The included 98 days are fictional. Start with the 21-unit shortfall, simulate an extra 10.5 kWh, then undo and try the stress case. Ask whether the additional output is worth the cost before changing any real plan.

Use the included ledger.csv as a template for one item. Give a daily total of demand in individual items, a single available stock count, the stock unit (EACH or CASE), items per pack, and USD price per individual item. Use consecutive dates, including confirmed zero-demand days. Exclude private columns. Missing days, duplicate dates and unrecognized units stop the run. Check dates for staleness and ensure demand is not censored by stockouts. Use the CSV picker to fit on your own records. Set the shift constraints separately. The starting shift is always an example.

The tool compares yesterday, the same weekday last week, the seven-day mean and a regularized regression on two lags. Earlier dates fit the regression, the next fifth selects a method, and the final fifth can reject it against yesterday. There is no independent performance guarantee after this selection. Prices only measure gross order exposure. The capacity calculation assumes sufficient materials and no scrap or downtime. It cannot authorize a machine or purchase. The JSON export contains the last input record and sensitive business figures. Keep it private.

Build from the repository root with `python3 ci/decision.py`. Run `python3 ci/decision.py --clicks` with Playwright and Chromium to test the extracted ZIP.
