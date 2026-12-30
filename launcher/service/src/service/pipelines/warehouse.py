"""Rows out of Snowflake, a piece at a time, for a role that may only read. Databricks runs clean_spark.py as a job instead, see databricks.yml."""

from __future__ import annotations

import os
from typing import Any, Iterator, Mapping

import pandas as pd


def rows(question: str, given: Mapping[str, Any]) -> Iterator[pd.DataFrame]:
    """`question` holds %(name)s where a value goes. Values never become part of the text, so nobody can slip an order in."""
    import snowflake.connector

    names = ("account", "user", "role", "warehouse", "database", "schema")
    with snowflake.connector.connect(**{n: os.environ[f"SNOWFLAKE_{n.upper()}"] for n in names}, private_key_file=os.environ["SNOWFLAKE_KEY_FILE"], session_parameters={"QUERY_TAG": "service", "STATEMENT_TIMEOUT_IN_SECONDS": 300}) as line:
        with line.cursor() as cursor:
            cursor.execute(question, dict(given))
            yield from cursor.fetch_pandas_batches()
