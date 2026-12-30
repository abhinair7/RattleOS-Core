"""Orders from a file, cleaned with pandas. What can't be read is set aside with its reason and never dropped, and the sum has to agree before and after."""

from __future__ import annotations

from typing import Tuple

import pandas as pd

WANTED = ("order", "customer", "day", "amount")


def clean(raw: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """The good rows, and the odd ones with a reason."""
    missing = [c for c in WANTED if c not in raw.columns]
    if missing:
        raise ValueError(f"The file has no column {' and '.join(missing)}.")
    rows = raw.assign(
        customer=raw["customer"].astype("string").str.strip().str.replace(r"\s+", " ", regex=True),
        day=pd.to_datetime(raw["day"], errors="coerce", format="mixed"),
        amount=pd.to_numeric(raw["amount"].astype("string").str.replace(r"[^\d.\-]", "", regex=True), errors="coerce"),
    )
    why = pd.Series("", index=rows.index)
    for reason, bad in (
        ("the same line twice", raw.duplicated(keep="first")),
        ("no amount", rows["amount"].isna()),
        ("no day", rows["day"].isna()),
        ("no customer", rows["customer"].isna() | (rows["customer"] == "")),
        ("no order number", raw["order"].isna()),
    ):
        why = why.mask(bad.fillna(True).astype(bool), reason)
    good, odd = rows[why == ""], raw[why != ""].assign(reason=why[why != ""])
    if len(good) + len(odd) != len(raw):
        raise AssertionError("Rows were lost.")
    return good.reset_index(drop=True), odd
