"""How fast a model answers when many ask at once: python -m service.load http://127.0.0.1:8000/v1 MODEL 16

Start the server first. With NVIDIA cards that is vLLM:   vllm serve MODEL --tensor-parallel-size 2 --max-model-len 8192
Without them, Ollama is there already, on port 11434. Change one thing, measure again, and keep it only if the number that your users feel got better."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sys
import time
from typing import Dict, List, Tuple
from urllib.request import Request, urlopen


def once(address: str, name: str, text: str, words: int = 128) -> Tuple[float, float, int]:
    """Seconds until the first piece, seconds in all, and how many pieces came."""
    body = {"model": name, "stream": True, "max_tokens": words, "temperature": 0, "messages": [{"role": "user", "content": text}]}
    began, first, pieces = time.perf_counter(), 0.0, 0
    with urlopen(Request(f"{address.rstrip('/')}/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=300) as answer:
        for line in answer:
            if not line.startswith(b"data: {"):
                continue
            choices = json.loads(line[6:]).get("choices") or [{}]
            if (choices[0].get("delta") or {}).get("content"):
                first = first or time.perf_counter() - began
                pieces += 1
    return first, time.perf_counter() - began, pieces


def high(values: List[float], share: float) -> float:
    return sorted(values)[min(len(values) - 1, int(share * len(values)))]


def load(address: str, name: str, together: int, rounds: int = 4) -> Dict[str, float]:
    # Each question differs from its first word on, or a cache would answer and make it look faster than it is.
    texts = [f"{i}. Explain in a few sentences why part {i} of a machine wears out." for i in range(together * rounds)]
    began = time.perf_counter()
    with ThreadPoolExecutor(together) as pool:
        got = list(pool.map(lambda t: once(address, name, t), texts))
    whole = time.perf_counter() - began
    if not all(p for _, _, p in got):
        raise RuntimeError("Some answers were empty, so these times would say nothing.")
    return {"first, half": high([f for f, _, _ in got], 0.5), "first, 95 of 100": high([f for f, _, _ in got], 0.95), "pieces a second, each": high([(p - 1) / max(w - f, 1e-9) for f, w, p in got], 0.5), "pieces a second, all": sum(p for _, _, p in got) / whole}


if __name__ == "__main__":
    for what, n in load(sys.argv[1], sys.argv[2], int(sys.argv[3]) if sys.argv[3:] else 8).items():
        print(f"{what:24} {n:8.2f}")
