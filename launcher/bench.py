"""Load a running model server and time every token.

Works with anything that speaks the OpenAI chat API with streaming: vLLM, SGLang, llama.cpp, TensorRT-LLM or Ollama.

Closed loop keeps a fixed number of requests in flight. Open loop sends at a fixed average rate with Poisson gaps, and
times each request from when it was due, not from when it was sent. Otherwise a stalled server would hide its own queue
(coordinated omission).
"""

import http.client
import ipaddress
import json
import os
import random
import re
import socket
import threading
import time
from urllib.parse import urlsplit

from .model_queue import models as inference

WORDS = "engine valve orbit panel signal torque vector copper frame bearing sensor launch thermal strut relay array".split()


def number(body, name, least, most, usual):
    value = body.get(name, usual)
    if type(value) not in (int, float) or not least <= value <= most:
        raise ValueError(f"{name} has to be between {least} and {most}.")
    return value


def target(text):
    """The parts of an address. Plain http is only for this computer and private networks."""
    parts = urlsplit(text if isinstance(text, str) else "")
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise ValueError("Write the server's address, such as http://127.0.0.1:8000/v1")
    if parts.scheme == "http":
        try:
            found = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(parts.hostname, parts.port or 80, type=socket.SOCK_STREAM)}
        except OSError:
            raise ValueError("That server's name can't be found.") from None
        if not all(a.is_loopback or a.is_private for a in found):
            raise ValueError("Use https for a server outside your own network.")
    path = parts.path.rstrip("/")
    return parts.scheme, parts.hostname, parts.port, path if path.endswith("/v1") else path + "/v1"


def spread(values):
    """Percentiles by nearest rank, so that each is a time that really happened."""
    if not values:
        return None
    ordered = sorted(values)
    at = lambda p: ordered[max(0, -(-len(ordered) * p // 1000) - 1)] * 1000
    return dict(n=len(ordered), mean=sum(ordered) / len(ordered) * 1000, p50=at(500), p90=at(900), p99=at(990), p999=at(999), max=ordered[-1] * 1000)


class Load:
    """One test. `view` can be read while it runs."""

    def __init__(self, body):
        self.where = target(body.get("url"))
        self.model = body.get("model")
        if not isinstance(self.model, str) or not 0 < len(self.model) < 200:
            raise ValueError("Name the model as the server knows it.")
        key = body.get("key") or ""
        if key and not re.fullmatch(r"[A-Z][A-Z0-9_]{1,60}", key):
            raise ValueError("Give the name of the environment variable that holds the key, not the key itself.")
        if key and not os.environ.get(key):
            raise ValueError(f"{key} isn't set where Mellobell was started.")
        self.key = os.environ.get(key) if key else None
        self.requests, self.prompt, self.output = (int(number(body, *a)) for a in (("requests", 1, 10000, 32), ("prompt", 1, 200000, 256), ("output", 2, 8192, 64)))
        self.mode = body.get("mode", "closed")
        if self.mode not in ("closed", "open"):
            raise ValueError("mode has to be closed or open.")
        self.flying = int(number(body, "concurrency", 1, 512, 4))
        self.rate = number(body, "rate", 0.01, 1000, 1)
        self.lock, self.stopped = threading.Lock(), threading.Event()
        self.done, self.errors, self.state, self.error, self.began, self.took = [], [], "warming", None, 0, 0

    def one(self, due, seed):
        scheme, host, port, path = self.where
        random_words = random.Random(seed)  # A different start each time, so that a prefix cache can't answer.
        text = " ".join([str(random_words.random()), *random_words.choices(WORDS, k=max(1, self.prompt - 8))])
        body = {"model": self.model, "messages": [{"role": "user", "content": text + "\nWrite a long story about this."}], "max_tokens": self.output,
                "temperature": 0, "stream": True, "stream_options": {"include_usage": True}}
        headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + self.key} if self.key else {})}
        connection = (http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection)(host, port, timeout=300)
        try:
            connection.request("POST", path + "/chat/completions", json.dumps(body).encode(), headers)
            answer = connection.getresponse()
            if answer.status != 200:
                raise ValueError(f"status {answer.status}: {answer.read(200).decode(errors='replace')}")
            times, tokens = [], None
            for line in answer:
                now = time.perf_counter()
                if self.stopped.is_set():
                    return None
                if not line.startswith(b"data:") or line[5:].strip() == b"[DONE]":
                    continue
                piece = json.loads(line[5:])
                tokens = (piece.get("usage") or {}).get("completion_tokens") or tokens
                delta = (piece.get("choices") or [{}])[0].get("delta") or {}
                if any(delta.get(k) for k in ("content", "reasoning", "reasoning_content")):
                    times.append(now)
            if not times:
                raise ValueError("the server sent no text")
            return dict(first=times[0] - due, gaps=[b - a for a, b in zip(times, times[1:])], whole=times[-1] - due, tokens=tokens or len(times), chunks=len(times))
        finally:
            connection.close()

    def record(self, due, seed):
        try:
            result = self.one(due, seed)
        except (OSError, ValueError, http.client.HTTPException) as error:
            with self.lock:
                self.errors.append(str(error)[:200] or type(error).__name__)
            return
        if result:
            with self.lock:
                self.done.append(result)

    def run(self):
        try:
            with inference.use("Load test", background=True, cancelled=self.stopped.is_set):
                self.one(time.perf_counter(), -1)  # Not counted: the server may still be loading the model.
                self.state, self.began = "running", time.perf_counter()
                (self.closed if self.mode == "closed" else self.open)()
                self.state = "stopped" if self.stopped.is_set() else "done"
        except Exception as error:  # The page has to say what went wrong.
            self.state, self.error = "failed", str(error)[:300] or type(error).__name__
        self.took = time.perf_counter() - self.began if self.began else 0

    def closed(self):
        left = iter(range(self.requests))

        def work():
            while not self.stopped.is_set():
                with self.lock:
                    seed = next(left, None)
                if seed is None:
                    return
                self.record(time.perf_counter(), seed)

        crew = [threading.Thread(target=work, daemon=True) for _ in range(min(self.flying, self.requests))]
        [t.start() for t in crew], [t.join() for t in crew]

    def open(self):
        chance, due, crew = random.Random(7), time.perf_counter(), []
        for seed in range(self.requests):
            due += chance.expovariate(self.rate)
            if self.stopped.wait(max(0, due - time.perf_counter())):
                break
            if sum(t.is_alive() for t in crew) >= 1024:
                raise RuntimeError("More than 1,024 requests are waiting. The server can't keep up with this rate.")
            crew.append(threading.Thread(target=self.record, args=(due, seed), daemon=True))
            crew[-1].start()
        [t.join() for t in crew]

    def view(self):
        with self.lock:
            done, errors = list(self.done), list(self.errors)
        took = self.took or (time.perf_counter() - self.began if self.began else 0)
        tokens, chunks = sum(d["tokens"] for d in done), sum(d["chunks"] for d in done)
        return dict(
            state=self.state, error=self.error, asked=self.requests, finished=len(done), failed=len(errors), why=errors[:3], seconds=took, mode=self.mode, model=self.model,
            ttft=spread([d["first"] for d in done]), itl=spread([g for d in done for g in d["gaps"]]), e2e=spread([d["whole"] for d in done]),
            tokens=tokens, throughput=tokens / took if took else 0, per_chunk=tokens / chunks if chunks else None, points=sorted(d["first"] * 1000 for d in done)[:2000],
        )
