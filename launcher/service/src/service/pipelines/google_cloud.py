"""Google Cloud: questions to BigQuery, and news over Pub/Sub. cloudrun.yaml runs the service itself. Sign-in comes from the account that it runs
under, or on your own computer from: gcloud auth application-default login. No key file is needed, and none should be made."""

from __future__ import annotations

import json
from typing import Any, Mapping

import pandas as pd

KINDS = {bool: "BOOL", int: "INT64", float: "FLOAT64", str: "STRING"}


def rows(question: str, given: Mapping[str, Any], most_gb: float = 10) -> pd.DataFrame:
    """`question` holds @name where a value goes. It fails instead of reading more than `most_gb`, because what is read is what is paid for."""
    from google.cloud import bigquery

    config = bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter(n, KINDS[type(v)], v) for n, v in given.items()], maximum_bytes_billed=int(most_gb * 10**9), labels={"asked_by": "service"})
    return bigquery.Client().query(question, job_config=config).to_dataframe()


def tell(topic: str, news: Mapping[str, Any], key: str) -> str:
    """Pub/Sub may deliver it twice, so whoever gets it looks at `key` first, as api.py does with its webhooks."""
    from google.cloud import pubsub_v1

    return str(pubsub_v1.PublisherClient().publish(topic, json.dumps(news).encode(), key=key).result(timeout=30))
