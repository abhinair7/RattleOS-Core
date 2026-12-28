"""Offline, read-only knowledge-readiness evaluation; no model receives test labels."""
from math import ceil
from time import perf_counter

from apps import search

MAX_CASES = 30


def cases_from(body):
    cases = body.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ValueError("Supply 1–30 held-back cases.")
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"question", "expected", "document"}:
            raise ValueError("Each case needs a question, expected quotation and document (or null for no evidence).")
        q, e, d = case["question"], case["expected"], case["document"]
        if not isinstance(q, str) or not q.strip() or len(q) > 1000:
            raise ValueError("Questions must be 1–1000 characters.")
        if not isinstance(e, str) or len(e) > 1200 or (e and not e.strip()):
            raise ValueError("Expected quotations must be at most 1200 characters.")
        if (e and (type(d) is not int or d <= 0)) or (not e and d is not None):
            raise ValueError("An answerable case needs the expected source; a no-evidence case must have neither.")
    return cases


def normalized(value):
    return " ".join(value.casefold().split())


def exact(expected, observed):
    return normalized(expected) in normalized(observed)


def evaluate(db, names, cases):
    """Compare lexical BM25 retrieval and RattleOS retrieval; score conservative extractive answers separately."""
    cases = cases_from({"cases": cases})
    if not names:
        raise ValueError("Select at least one current, authorized document.")
    if any(c["document"] is not None and c["document"] not in names for c in cases):
        raise ValueError("The expected source is outside the selected authorized documents.")
    rows = []
    for case in cases:
        q, want, ident = case["question"], case["expected"], case["document"]
        start = perf_counter()
        baseline = search.search(db, q, list(names), limit=3, method="bm25")
        bm25_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        hits = search.search(db, q, list(names), limit=3)
        retrieval_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        answer = search.answer(db, q, names)
        answer_ms = (perf_counter() - start) * 1000
        match = lambda hit, field: hit["document"] == ident and exact(want, hit[field])
        # A competing quotation is not considered a resolved answer, even if one is correct.
        sources = answer["sources"]
        if want:
            verdict = "supported" if len(sources) == 1 and match(sources[0], "quote") else (
                "no-evidence" if not sources else "review")
        else:
            verdict = "abstained" if not sources else "review"
        rows.append({
            "question": q, "answerable": bool(want), "verdict": verdict,
            "bm25_hit": any(match(h, "text") for h in baseline) if want else None,
            "retrieval_hit": any(match(h, "text") for h in hits) if want else None,
            "answer": answer["text"], "sources": sources,
            "bm25_ms": round(bm25_ms, 3), "retrieval_ms": round(retrieval_ms, 3),
            "answer_ms": round(answer_ms, 3),
        })
    positives = [r for r in rows if r["answerable"]]
    negatives = [r for r in rows if not r["answerable"]]
    p95 = lambda key: sorted(r[key] for r in rows)[ceil(.95 * len(rows)) - 1]
    return {
        "cases": rows, "answerable": len(positives), "unanswerable": len(negatives),
        "bm25_hits": sum(r["bm25_hit"] for r in positives),
        "retrieval_hits": sum(r["retrieval_hit"] for r in positives),
        "supported": sum(r["verdict"] == "supported" for r in positives),
        "abstained": sum(r["verdict"] == "abstained" for r in negatives),
        "review": sum(r["verdict"] == "review" for r in rows),
        "p95_ms": {key: p95(key) for key in ("bm25_ms", "retrieval_ms", "answer_ms")},
        "scope": "Local extractive search only; not a model, telephony, semantic correctness or deployment test."
    }
