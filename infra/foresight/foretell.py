"""Says how much will be needed, from what was used in past weeks. It runs in a cell without a network, and keeps nothing.

    python foretell.py FOLDER_OF_THE_MODEL

On its input: a line {"size": bytes} and then that many bytes of JSON, a list of {"weeks": [...], "of": [[known, ahead, many], ...]}.
Each asks for the use in the next `ahead` weeks together, seen from the first `known` weeks, as `many` guesses of which each is as
likely as the next. On its output: {"ready": true} once, and then {"said": [[...], ...]} for each, in the same order.
"""

import json
import os
import sys

out, sys.stdout = sys.stdout, sys.stderr  # Nothing that a library prints gets between the answers.

import numpy  # noqa: E402
import torch  # noqa: E402
from chronos import Chronos3Pipeline  # noqa: E402

torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))  # The rest of the computer stays with whoever works on it.
model = Chronos3Pipeline.from_pretrained(sys.argv[1], device_map="cpu")
levels = list(model.quantiles)


def foretold(asks):
    rows = [(one["weeks"][:known], ahead, many) for one in asks for known, ahead, many in one["of"]]
    said = [None] * len(rows)
    for ahead in {r[1] for r in rows}:
        which = [i for i, r in enumerate(rows) if r[1] == ahead]
        # Each on its own. Otherwise a stretch of the past would see what came after it, in another row.
        found, _ = model.predict_quantiles([torch.tensor(rows[i][0], dtype=torch.float32) for i in which], prediction_length=ahead, quantile_levels=levels,
                                           aggregation="sum", cross_learning=False, batch_size=256)
        for i, q in zip(which, found):
            many = rows[i][2]
            said[i] = numpy.interp((numpy.arange(many) + 0.5) / many, levels, numpy.maximum(q[0, 0].numpy(), 0)).round(3).tolist()
    return said


def say(**row):
    print(json.dumps(row), file=out, flush=True)


say(ready=True)
while line := sys.stdin.buffer.readline(200):
    size = json.loads(line)["size"]
    raw = sys.stdin.buffer.read(size)
    if len(raw) != size:
        break
    say(said=foretold(json.loads(raw)))
