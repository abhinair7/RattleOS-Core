"""A column predicted from the others with scikit-learn. It is judged on rows that it never saw, and against the plainest guess there is.

    python -m service.training.table orders.csv late --group customer"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.compose import make_column_transformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OrdinalEncoder


@dataclass(frozen=True)
class Score:
    model: float
    guess: float
    rows: int

    @property
    def worth(self) -> bool:
        return self.model > self.guess


def pipe(x: pd.DataFrame) -> Pipeline:
    words = [c for c in x.columns if not pd.api.types.is_numeric_dtype(x[c])]
    ready = make_column_transformer((OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, encoded_missing_value=-1), words), remainder="passthrough")
    return make_pipeline(ready, HistGradientBoostingClassifier(random_state=0))


def score(rows: pd.DataFrame, column: str, group: Optional[str] = None, folds: int = 5) -> Score:
    """Average precision for a yes or no column. With `group`, all rows of one customer or part are either learned from or judged on, never both."""
    known = rows.dropna(subset=[column])
    y = known[column].astype(int).to_numpy()
    if set(np.unique(y)) != {0, 1}:
        raise ValueError(f"{column} has to hold yes and no, as 1 and 0.")
    x = known.drop(columns=[column, *([group] if group else [])])
    cut = GroupKFold(folds) if group else StratifiedKFold(folds, shuffle=True, random_state=0)
    said = [cross_val_predict(m, x, y, groups=known[group] if group else None, cv=cut, method="predict_proba")[:, 1] for m in (pipe(x), DummyClassifier(strategy="prior"))]
    return Score(float(average_precision_score(y, said[0])), float(average_precision_score(y, said[1])), len(y))


if __name__ == "__main__":
    given = argparse.ArgumentParser()
    given.add_argument("file")
    given.add_argument("column")
    given.add_argument("--group")
    asked = given.parse_args()
    got = score(pd.read_csv(asked.file), asked.column, asked.group)
    print(f"{got.model:.3f} against {got.guess:.3f} for the plainest guess, on {got.rows:,} rows. " + ("It adds something." if got.worth else "Leave it."))
