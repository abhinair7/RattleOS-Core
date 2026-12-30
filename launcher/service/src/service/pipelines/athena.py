"""A question to the files in S3 over Athena. It pays by what it reads, so it names the days and the columns, and stops when it takes too long."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Sequence


def ask(client: Any, sql: str, given: Sequence[str], database: str, group: str, seconds: float = 120, wait: Callable[[float], None] = time.sleep) -> List[Dict[str, str]]:
    """`client` is boto3.client("athena"). What people typed goes into `given`, for the ? in the text, and never into the text itself."""
    ident = client.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": database}, WorkGroup=group, **({"ExecutionParameters": list(given)} if given else {}))["QueryExecutionId"]
    pause, spent = 0.5, 0.0
    while (state := client.get_query_execution(QueryExecutionId=ident)["QueryExecution"]["Status"])["State"] in ("QUEUED", "RUNNING"):
        if spent >= seconds:
            client.stop_query_execution(QueryExecutionId=ident)
            raise TimeoutError(f"It took longer than {seconds:g} seconds, so it was stopped.")
        wait(pause)
        spent, pause = spent + pause, min(pause * 1.5, 5)
    if state["State"] != "SUCCEEDED":
        raise RuntimeError(state.get("StateChangeReason", state["State"]))
    rows = [[c.get("VarCharValue", "") for c in r["Data"]] for page in client.get_paginator("get_query_results").paginate(QueryExecutionId=ident) for r in page["ResultSet"]["Rows"]]
    return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []
