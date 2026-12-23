# Ten desktop tasks

These are predictions for practiced users, not times taken from people.
Run `python3 ci/keystrokes.py` with the local policy host built.
Old uses the ordinary record buttons and forms. New right-clicks the same visible
record and picks an offer. Both paths exist in this version. Start with a hand
on the mouse, the record in view and contact fields initially empty.

Card, Moran and Newell's Keystroke-Level Model with these assumed seconds per
operator: M prepare 1.35, C point and click 1.10 + 0.20, H switch hands 0.40,
K type a character or Enter 0.20. One M per goal, value and final approval.
Forms assume focus on the first field and Enter to submit. Contact edits click
the field. Stock uses two keys to select the previous count. Machine rows already have action buttons. The invoice needs a yes.
Both totals include R, the median of seven local service runs per path, alternating
which went first. Each run uses a fresh synthetic company. R covers preparation
(including offers and any follow-up), confirmation and state refresh, without
HTTP, rendering, incidental typing previews or network time.

| Task | Old actions | New actions | Old R ms | New R ms | Old predicted s | New predicted s |
|---|---|---|---:|---:|---:|---:|
| Ship order | MCC | MCC | 14.33 | 14.57 | 3.96 | 3.96 |
| Cancel order | MCC | MCC | 13.98 | 14.56 | 3.96 | 3.96 |
| Issue invoice | MCCMC | MCCMC | 14.27 | 14.61 | 6.61 | 6.61 |
| Record payment | MCC | MCC | 14.19 | 14.53 | 3.96 | 3.96 |
| Keep customer local | MCC | MCC | 32.16 | 31.93 | 3.98 | 3.98 |
| Change phone | MCCCHMKKKKKKKK | MCCHMKKKKKKKK | 14.38 | 15.78 | 8.61 | 7.32 |
| Change email | MCCCHMKKKKKKKKKKKKKK | MCCHMKKKKKKKKKKKKKK | 14.00 | 15.57 | 9.81 | 8.52 |
| Count stock | MCCHMKKKKK | MCCHMKKK | 14.53 | 14.91 | 6.71 | 6.31 |
| Log machine stop | MCHMKKKKK | MCCHMKKKKK | 14.61 | 15.94 | 5.41 | 6.72 |
| Log restart | MC | MCC | 14.71 | 15.53 | 2.66 | 3.97 |

The script checks the requested operation and saved values. It cannot measure
human mistakes or establish a usability win. Keep both routes available pending
a user test. Small differences in service time can change sign between runs.
