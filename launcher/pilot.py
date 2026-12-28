"""A person's read-only pilot, limited to the local agent's current document permissions."""
from contextlib import closing, contextmanager
import json

from apps import search
from apps.pilot import cases_from, evaluate


@contextmanager
def scope(documents, body):
    selected = body.get("documents")
    if (not isinstance(selected, list) or not 1 <= len(selected) <= 40
            or any(type(i) is not int or i <= 0 for i in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("Select 1–40 distinct documents.")
    allowed = set(documents.readable("agents", False))
    if not set(selected) <= allowed:
        raise ValueError("A selected document is not available to the local agent.")
    with closing(documents.open()) as db:
        db.execute("BEGIN")
        names = {row["id"]: row["name"] for row in db.execute(
            "SELECT id,name,apps FROM documents WHERE id NOT IN (SELECT old FROM versions)")
            if row["id"] in allowed and row["id"] in selected and "agents" in json.loads(row["apps"])}
        if set(names) != set(selected):
            raise ValueError("A selected document has changed, been replaced or is no longer authorized.")
        yield db, names


def run(documents, body):
    cases = cases_from(body)
    with scope(documents, body) as (db, names):
        return evaluate(db, names, cases)


def suggest(documents, body):
    """Typed assistance for a live conversation: only source excerpts, not inferred advice."""
    question = body.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 1000:
        raise ValueError("Enter a question of 1–1000 characters.")
    with scope(documents, body) as (db, names):
        answer = search.answer(db, question, names)
        sources = answer["sources"]
        if not sources:
            message = "No exact supporting passage found. Escalate or search with other words."
        elif len(sources) != 1:
            message = "Several passages match. Review them before answering; do not assume they agree."
        else:
            message = "One supporting passage found. Confirm it applies to this customer before answering."
        return {"message": message, "sources": sources}
