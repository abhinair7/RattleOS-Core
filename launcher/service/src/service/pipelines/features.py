"""A small feature store. Each value carries the moment from which it was known, and training gets what was known at that time and nothing later. Most
models that shine in the test and fail at work were given the future."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import pandas as pd


class Features:
    """One file for each group of features: a key, the time from which the values were known, and the values."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)

    def put(self, name: str, rows: pd.DataFrame, key: str) -> None:
        """Adds what is new. The past is never changed, so yesterday's training can be repeated."""
        if "known" not in rows or key not in rows or rows["known"].isna().any():
            raise ValueError(f"Each row needs {key}, and in the column known when it was known.")
        file = self.folder / f"{name}.csv"
        old = self._read(name) if file.is_file() else rows.iloc[:0]
        new = pd.concat([old, rows.assign(known=pd.to_datetime(rows["known"]))]) if len(old) else rows.assign(known=pd.to_datetime(rows["known"]))
        new = new.drop_duplicates()
        if new.duplicated([key, "known"]).any():
            raise ValueError("A value of the past would change. Add a new row with today's time.")
        part = file.with_suffix(".part")
        new.sort_values(["known", key]).to_csv(part, index=False)
        part.replace(file)

    def _read(self, name: str) -> pd.DataFrame:
        return pd.read_csv(self.folder / f"{name}.csv", parse_dates=["known"])

    def at(self, name: str, asked: pd.DataFrame, key: str, values: Sequence[str]) -> pd.DataFrame:
        """For each row of `asked`, with its key and the time `at`, the newest values that were known before that moment."""
        left = asked.assign(at=pd.to_datetime(asked["at"]).astype("datetime64[ns]"), row=range(len(asked))).sort_values("at")
        right = self._read(name)[[key, "known", *values]].astype({"known": "datetime64[ns]"}).sort_values("known")
        found = pd.merge_asof(left, right, left_on="at", right_on="known", by=key, allow_exact_matches=False)
        return found.sort_values("row").drop(columns=["row", "known"]).reset_index(drop=True)
