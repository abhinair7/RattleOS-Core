# Rattle Companion

For a single-file trial, download **Rattle-Companion.html** and open it in your browser.

For the extension, open **index.html** from the extracted ZIP in your browser. No account or desktop installation is needed. For a persistent sidebar in Chrome or Edge, open the browser's extension manager, enable Developer mode, choose **Load unpacked** and select the extracted folder containing manifest.json. Pin Rattle and click its icon. Use only on devices that permit development extensions. This preview is not a store listing. To remove it, use the extension manager.

From a source checkout, run `python3 ci/companion.py` to generate the ZIP including icons. Run `python3 ci/companion.py --clicks` with Playwright and Chromium installed to exercise both modes.

Try the sample, then clear it. Copy five spreadsheet columns with one row per invoice. Paste plain tab-separated values, without quotes, embedded line breaks or thousands separators. Dates must be YYYY-MM-DD. USD only. Enter the remaining balance after partial payments.

| Invoice | Customer | Due | Balance | Status |
|---|---|---|---:|---|
| A1 | Example Co | 2026-05-01 | 625.25 | open |

Statuses are open, disputed and paid. Paid requires zero balance. Only positive open balances due before the review date enter the queue. Sort order is largest balance then oldest due date. This measures money outstanding. It cannot estimate collection probability or verify payments.

The panel only needs the sidePanel permission. No page access, saved records, tracking or network calls. Copying a draft puts it on the system clipboard, where other software may read it. Verify details before sending. Clearing or closing the panel discards the session but does not erase the system clipboard. Review edits before changing source rows or date, which clears generated results.
