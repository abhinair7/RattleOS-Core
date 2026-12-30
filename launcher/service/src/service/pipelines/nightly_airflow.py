"""Each night with Airflow 3: read, check, and only then put the new search in place. Tasks pass addresses and not data, and one failed night can run
again alone, since everything it writes carries its date."""

from __future__ import annotations

from datetime import datetime, timedelta
import os
from pathlib import Path

from airflow.sdk import dag, task

HOME = Path(os.environ.get("COMPANY", "/srv/company"))


@dag(schedule="0 3 * * *", start_date=datetime(2027, 1, 1), catchup=False, max_active_runs=1, default_args={"retries": 2, "retry_delay": timedelta(minutes=5)}, tags=["papers"])
def nightly_papers():
    @task
    def read(ds: str = "") -> str:
        from service import chunks

        out = HOME / "nights" / ds / "passages.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(p.model_dump_json() + "\n" for p in chunks.cut(chunks.load(HOME / "papers.jsonl"))), encoding="utf-8")
        return str(out)

    @task
    def check(passages: str) -> str:
        from service import evaluate, rag
        from service.shapes import Case, Passage

        papers = rag.Papers(Passage.model_validate_json(line) for line in Path(passages).read_text(encoding="utf-8").splitlines())
        cases = [Case.model_validate_json(line) for line in (HOME / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
        marks = [evaluate.mark(papers, None, c) for c in cases if c.kind == "papers"]
        right = sum(m.right for m in marks)
        if marks and right < 0.9 * len(marks):
            raise ValueError(f"Only {right} of {len(marks)} are found. Yesterday's search stays in place.")
        return passages

    @task
    def put(passages: str) -> None:
        new = HOME / "passages.new"
        new.unlink(missing_ok=True)
        new.symlink_to(passages)
        new.replace(HOME / "passages.jsonl")  # In one step, so nobody ever reads half of it.

    put(check(read()))


nightly_papers()
