"""The language model behind one small door. `Compatible` speaks to whatever offers /v1/chat/completions: Ollama and vLLM in the house, or OpenAI
and Gemini outside. `Claude` speaks to Anthropic. Where it is asked comes from the environment, and without any it stays on this computer."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


class Model(Protocol):
    def __call__(self, system: str, text: str) -> str: ...


class Silent(RuntimeError):
    """No answer came. The caller says so, instead of making one up."""


class Compatible:
    def __init__(self, address: str, name: str, key: str = "", seconds: float = 60, tries: int = 3) -> None:
        self.address, self.name, self.key, self.seconds, self.tries = address.rstrip("/"), name, key, seconds, tries

    def __call__(self, system: str, text: str) -> str:
        body = {"model": self.name, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})}
        request = Request(f"{self.address}/chat/completions", json.dumps(body).encode(), headers)
        for n in range(self.tries):
            try:
                with urlopen(request, timeout=self.seconds) as answer:
                    return str(json.load(answer)["choices"][0]["message"]["content"] or "")
            except HTTPError as error:
                if error.code not in (408, 429) and error.code < 500:  # Asking again wouldn't change it.
                    raise Silent(f"The model refused the question ({error.code}).") from error
            except (URLError, TimeoutError, OSError, ValueError, LookupError):
                pass
            if n + 1 < self.tries:
                time.sleep(2**n / 2)
        raise Silent(f"The model at {self.address} didn't answer {self.tries} times.")


class Claude:
    def __init__(self, name: str, seconds: float = 60) -> None:
        import anthropic

        self.name, self.errors = name, anthropic.APIError
        self.client: Any = anthropic.Anthropic(timeout=seconds, max_retries=2)  # The key stands in ANTHROPIC_API_KEY.

    def __call__(self, system: str, text: str) -> str:
        try:
            answer = self.client.messages.create(model=self.name, max_tokens=1024, system=system, messages=[{"role": "user", "content": text}])
        except self.errors as error:
            raise Silent("Claude didn't answer.") from error
        return "".join(part.text for part in answer.content if part.type == "text")


def chosen() -> Model:
    from .guard import Hidden

    name = os.environ.get("MODEL", "")
    if name.startswith("claude"):
        return Hidden(Claude(name))
    address = os.environ.get("MODEL_ADDRESS", "http://127.0.0.1:11434/v1")
    model = Compatible(address, name or "granite4:3b", os.environ.get("MODEL_KEY", ""))
    # One label without a dot is a service beside this one, as in a cluster. Whatever has a real name on the internet doesn't see personal data.
    host = urlsplit(address).hostname or ""
    return model if host in ("127.0.0.1", "localhost", "::1") or "." not in host and ":" not in host else Hidden(model)
