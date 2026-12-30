"""What each run did, how long it took and what it cost. As OpenTelemetry if that is installed, and as one line of JSON for CloudWatch, which makes
its numbers out of that by itself (embedded metric format). Questions and answers don't go in, for logs are read by many.

For New Relic or another place, start the program with opentelemetry-instrument, OTEL_EXPORTER_OTLP_ENDPOINT (https://otlp.nr-data.net there) and
OTEL_EXPORTER_OTLP_HEADERS (api-key=...). Nothing in here changes for that."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sys
import time
from typing import Any, Dict, Iterator, TextIO

try:
    from opentelemetry import trace

    tracer: Any = trace.get_tracer("service")
except ImportError:
    tracer = None


@contextmanager
def run(agent: str, step: str, out: TextIO = sys.stdout, now: Any = time.time) -> Iterator[Dict[str, Any]]:
    """with run("refunds", "look up") as r: r["tokens"] = 812; r["cost"] = 0.0031"""
    held: Dict[str, Any] = {"tokens": 0, "cost": 0.0}
    began, failed = now(), 0
    span = tracer.start_as_current_span(f"{agent} {step}") if tracer else None
    inside = span.__enter__() if span else None
    kind: Any = (None, None, None)
    try:
        yield held
    except BaseException:
        failed, kind = 1, sys.exc_info()
        raise
    finally:
        numbers = {"Seconds": round(now() - began, 3), "Tokens": held["tokens"], "Cost": held["cost"], "Failed": failed}
        if inside is not None:
            for name, value in {"gen_ai.agent.name": agent, "gen_ai.usage.total_tokens": held["tokens"], "cost": held["cost"]}.items():
                inside.set_attribute(name, value)
        if span:
            span.__exit__(*kind)
        metrics = [{"Name": "Seconds", "Unit": "Seconds"}, {"Name": "Tokens", "Unit": "Count"}, {"Name": "Cost", "Unit": "None"}, {"Name": "Failed", "Unit": "Count"}]
        print(json.dumps({"_aws": {"Timestamp": int(now() * 1000), "CloudWatchMetrics": [{"Namespace": "Agents", "Dimensions": [["Agent"], ["Agent", "Step"]], "Metrics": metrics}]}, "Agent": agent, "Step": step, **numbers}), file=out, flush=True)
