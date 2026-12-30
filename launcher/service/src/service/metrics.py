"""Each number has one meaning. It is agreed once, with its unit and who answers for it, and stands in company/metrics.json. People, reports and agents ask for it by
name, and nobody writes the sum anew. So two of them never get two answers. `turtle` hands the same words to other programs as SKOS."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List

from pydantic import BaseModel

from .fields import only_reads
from .tools import Tool


class Metric(BaseModel):
    name: str
    means: str  # One sentence that says what is counted, and what isn't.
    sql: str  # One SELECT with one number. It may use :since and :until.
    unit: str
    owner: str
    also: List[str] = []


class Asked(BaseModel):
    name: str
    since: str = "0001-01-01"
    until: str = "9999-12-31"


class Metrics:
    def __init__(self, file: Path, database: Path) -> None:
        self.database, self.held = database, [Metric.model_validate(m) for m in json.loads(file.read_text(encoding="utf-8"))]
        self.words: Dict[str, Metric] = {}
        for metric in self.held:
            for word in (metric.name, *metric.also):
                if self.words.setdefault(word.casefold(), metric) is not metric:
                    raise ValueError(f"{word} means two things: {metric.name} and {self.words[word.casefold()].name}.")
            self.run(metric, Asked(name=metric.name))  # One that doesn't work is found now, and not when somebody needs it.

    def run(self, metric: Metric, asked: Asked) -> Any:
        with closing(sqlite3.connect(f"{self.database.resolve().as_uri()}?mode=ro", uri=True)) as db:
            db.set_authorizer(only_reads)
            rows = db.execute(metric.sql, {"since": asked.since, "until": asked.until}).fetchmany(2)
        if len(rows) != 1 or len(rows[0]) != 1:
            raise ValueError(f"{metric.name} has to give one number.")
        return rows[0][0]

    def value(self, asked: Asked) -> Dict[str, Any]:
        metric = self.words.get(asked.name.strip().casefold())
        if metric is None:  # A guess here would be the second meaning.
            raise LookupError(f"Nobody has agreed on that yet. There are: {', '.join(m.name for m in self.held)}.")
        return {"name": metric.name, "value": self.run(metric, asked), "unit": metric.unit, "means": metric.means, "owner": metric.owner}

    def tool(self) -> Tool:
        names = "; ".join(f"{m.name} ({m.means})" for m in self.held)
        return Tool("metric", f"One of the company's agreed numbers. Say its unit and what it means with it. Never work one out yourself. There are: {names}", Asked, self.value)

    def turtle(self, base: str = "urn:company:metric:") -> str:
        word = lambda text: json.dumps(text, ensure_ascii=False)  # noqa: E731
        lines = ["@prefix skos: <http://www.w3.org/2004/02/skos/core#> ."]
        for m in self.held:
            also = "".join(f" ;\n  skos:altLabel {word(a)}" for a in m.also)
            lines.append(f"<{base}{re.sub(r'[^a-z0-9]+', '-', m.name.casefold()).strip('-')}> a skos:Concept ;\n  skos:prefLabel {word(m.name)} ;\n  skos:definition {word(m.means)}{also} .")
        return "\n".join(lines) + "\n"
