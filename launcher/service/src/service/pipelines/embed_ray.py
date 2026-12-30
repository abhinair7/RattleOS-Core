"""Many passages on many cards at once, with Ray: python -m service.pipelines.embed_ray papers.jsonl OUT MODEL. Each worker loads the model once."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Dict

import numpy as np
import ray

from .. import chunks
from ..embed import Meaning


class Embed:
    def __init__(self, name: str) -> None:
        self.meaning = Meaning(name)

    def __call__(self, batch: Dict[str, Any]) -> Dict[str, Any]:
        batch["vector"] = np.asarray(self.meaning(list(batch["text"])))
        return batch


def main(pages: str, out: str, name: str, workers: int = 2, cards: float = 0) -> None:
    ray.init()
    passages = [p.model_dump() for p in chunks.cut(chunks.load(Path(pages)))]
    done = ray.data.from_items(passages).map_batches(Embed, fn_constructor_args=(name,), batch_size=64, num_gpus=cards, compute=ray.data.ActorPoolStrategy(size=workers))
    done.write_parquet(out)


if __name__ == "__main__":
    main(*sys.argv[1:4])
