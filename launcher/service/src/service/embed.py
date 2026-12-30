"""Text becomes numbers that lie close together when the meaning does. Two ways that take each other's place: `Words` needs nothing but numpy
and is the mark to beat, and `Meaning` asks a model from Hugging Face through PyTorch."""

from __future__ import annotations

import hashlib
import re
from typing import Any, List, Protocol, Sequence

import numpy as np
import numpy.typing as npt

Rows = npt.NDArray[np.float32]


class Embedder(Protocol):
    def __call__(self, texts: Sequence[str]) -> Rows: ...


def unit(rows: Rows) -> Rows:
    length = np.linalg.norm(rows, axis=1, keepdims=True)
    return np.asarray(rows / np.maximum(length, 1e-12), dtype=np.float32)


class Words:
    """Counts words. The same text gives the same numbers on each computer, so tests can rely on it."""

    def __init__(self, size: int = 4096) -> None:
        self.size = size

    def __call__(self, texts: Sequence[str]) -> Rows:
        rows = np.zeros((len(texts), self.size), dtype=np.float32)
        for row, text in zip(rows, texts):
            for word in re.findall(r"\w+", text.casefold()):
                row[int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "big") % self.size] += 1.0
        return unit(np.sqrt(rows))


class Meaning:
    """The mean of the last layer over the real tokens, without the padding. `prefix` is what some models want in front of a question."""

    def __init__(self, name: str, *, prefix: str = "", batch: int = 32, model: Any = None, tokenizer: Any = None) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch, self.prefix, self.batch = torch, prefix, batch
        self.device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        self.tokenizer = tokenizer or AutoTokenizer.from_pretrained(name)
        self.model = (model or AutoModel.from_pretrained(name)).to(self.device).eval()

    def __call__(self, texts: Sequence[str]) -> Rows:
        torch, out = self.torch, []  # type: Any, List[Rows]
        with torch.inference_mode():
            for start in range(0, len(texts), self.batch):
                some = [self.prefix + t for t in texts[start : start + self.batch]]
                given = self.tokenizer(some, padding=True, truncation=True, return_tensors="pt").to(self.device)
                last, mask = self.model(**given).last_hidden_state, given["attention_mask"].unsqueeze(-1)
                out.append(((last * mask).sum(1) / mask.sum(1).clamp(min=1)).float().cpu().numpy())
        return unit(np.concatenate(out)) if out else np.zeros((0, 1), dtype=np.float32)
