"""A person's read-only pilot, limited to the local agent's current document permissions."""
from contextlib import closing, contextmanager
import json

from apps import search
from apps.pilot import cases_from, evaluate


@contextmanager
def scope(documents, body, *, export=False):
    selected = body.get("documents")
    if (not isinstance(selected, list) or not 1 <= len(selected) <= 40
            or any(type(i) is not int or not 0 < i < 2**63 for i in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("Select 1–40 distinct documents.")
    allowed = set(documents.readable("agents", export))
    if not set(selected) <= allowed:
        raise ValueError("A selected document is not available for this lookup.")
    with closing(documents.open()) as db:
        db.execute("BEGIN")
        names = {row["id"]: row["name"] for row in db.execute(
            "SELECT id,name,apps FROM documents WHERE id IN (SELECT value FROM json_each(?)) "
            "AND id NOT IN (SELECT old FROM versions) AND (?=0 OR stays=0)", (json.dumps(selected), int(export)))
            if row["id"] in allowed and row["id"] in selected and "agents" in json.loads(row["apps"])}
        if set(names) != set(selected):
            raise ValueError("A selected document has changed, been replaced or is no longer authorized.")
        yield db, names


def run(documents, body):
    cases = cases_from(body)
    with scope(documents, body) as (db, names):
        return evaluate(db, names, cases)


MARGIN = 320


def nearby(db, sources, request):
    """Only expand an exact match from this new, authorized lookup on its own page."""
    keys = ("document", "passage", "start", "end")
    if not isinstance(request, dict) or set(request) != set(keys) or any(type(request[k]) is not int for k in keys):
        raise ValueError("Choose a current passage first.")
    hit = next((s for s in sources if all(s[k] == request[k] for k in keys)), None)
    if not hit:
        raise ValueError("The evidence changed. Look up the question again.")
    start, end = hit["start"], hit["end"]
    left = max(0, start - MARGIN)
    # One extra character identifies a clipped right edge without reading the whole page.
    text = db.execute("SELECT substr(text,?,?) FROM pages WHERE document=? AND page=?",
                      (left + 1, end - left + MARGIN + 1, hit["document"], hit["page"])).fetchone()[0]
    if text[start-left:end-left] != hit["quote"]:
        raise ValueError("The passage could not be confirmed. Check the document directly.")
    hit["nearby"] = {"before": text[:start-left], "after": text[end-left:end-left+MARGIN],
                     "more_before": left > 0, "more_after": len(text) > end - left + MARGIN}


def suggest(documents, body, *, export=False):
    """Typed assistance for a live conversation: only source excerpts, not inferred advice."""
    question = body.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 1000 or "\x00" in question:
        raise ValueError("Enter a question of 1–1000 characters.")
    drafts = body.get("drafts", [])
    if "drafts" in body and (not isinstance(drafts, list) or not 1 <= len(drafts) <= 4 or
                             any(not isinstance(d, str) or not d.strip() or len(d) > 1200 or
                                 len(d.splitlines()) != 1 or "\x00" in d for d in drafts)):
        raise ValueError("Supply one to four single-line drafts of up to 1,200 characters each.")
    with scope(documents, body, export=export) as (db, names):
        answer = search.answer(db, question, names)
        sources = answer["sources"]
        if "nearby" in body:
            nearby(db, sources, body["nearby"])
        if not sources:
            message = "No exact supporting passage found. Escalate or search with other words."
        elif len(sources) != 1:
            message = "Several passages match. Review them before answering; do not assume they agree."
        else:
            message = "One supporting passage found. Confirm it applies to this customer before answering."
        outcome = "no_match" if not sources else "excerpt" if len(sources) == 1 else "review"
        result = {"outcome": outcome, "message": message, "sources": sources, "requires_review": True}
        if drafts:
            # Literal equality to a freshly retrieved passage. No votes, model scores or generated rationales.
            quotes = set()
            for hit in sources:
                row = db.execute("SELECT substr(text,?,?) FROM pages WHERE document=? AND page=?",
                                 (hit["start"] + 1, hit["end"] - hit["start"], hit["document"], hit["page"])).fetchone()
                if row and row[0] == hit["quote"]:
                    quotes.add(hit["quote"])
            checks = ["exact" if d.strip() in quotes else "unconfirmed" for d in drafts]
            disagree = len({d.strip() for d in drafts}) > 1
            if disagree:
                message = "Drafts differ. Compare the sources before replying."
            elif len(sources) > 1:
                message = "Several passages match. Check for conflicting conditions before replying."
            elif "unconfirmed" in checks:
                message = "No exact quote found. Review the draft or escalate."
            else:
                message = "Exact quote found. Check exceptions and applicability before replying."
            result.update(draft_checks=checks, drafts_differ=disagree, message=message)
            if sources and (disagree or "unconfirmed" in checks):
                result["outcome"] = "review"
        return result
