"""Compare rephrased queries against fixed and adversarial synthetic corpora."""

import json
from desktop.replay import retrieval, profiles, PROFILES

questions = [
    "Which checkpoint gave the latest validation score?",
    "How long did users wait for the first token?",
    "Do you have a ship date for my batch?",
    "When does the downtime window start?",
    "How thick is the casing on revision C?",
    "Is the instrument free later this week?",
    "What time can someone come to the front desk?",
    "How many exceptions are still open?",
    "Which morning is the next inspection?",
    "When did the courier collect our package?",
]


def stress():
    for p, q in zip(profiles(PROFILES), questions):
        for mode, prompt in [
            ("exact", p["query"]),
            ("paraphrase", q),
            ("bound", q + " " + p["record"]),
        ]:
            for k in [1, 5]:
                for fixed in (True, False):
                    res = retrieval(
                        p if fixed else dict(p, query=prompt), k, 100, question=prompt
                    )
                    yield dict(
                        name=p["name"],
                        mode=mode,
                        prompt=prompt,
                        top=k,
                        corpus="fixed" if fixed else "query echoes",
                        **res
                    )


if __name__ == "__main__":
    print(json.dumps(list(stress()), indent=2))
