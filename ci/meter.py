"""Does the meter count what the maker of a model bills? A stand-in for the makers answers 600 calls in the forms of OpenAI, Anthropic and
Ollama, and writes its own bill. The same calls are counted twice, here and the usual way, and both are held against that bill.

The usual way is what tutorials for such a dashboard build: a wrapper inside the program that multiplies the answer's `usage` by a price.
Where a stream brings no `usage`, it takes a number of letters for a token. It is given the number that is right for these texts.

    python3 ci/meter.py        the same calls each time
    python3 ci/meter.py 7      another mix of them
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import statistics
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORDS = "the order for valve seals was late again because our supplier in Dayton changed the packing list without telling anybody so please check every delivery against the drawing".split()
PRICE = {"read": 2.0, "written": 10.0, "again": 0.2}  # Dollars for a million tokens.
KEY = "maker-key"


def tokens(text):
    return len(re.findall(r"\w{1,4}|[^\w\s]", text))


class Maker(BaseHTTPRequestHandler):
    """Every maker's form at one address. What happens to a call is written down before, under its number."""

    protocol_version = "HTTP/1.1"
    bill, wants = [], {}

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.whole({"data": [{"id": "large"}]} if self.path == "/v1/models" else {"models": []})

    def whole(self, said, status=200):
        raw = json.dumps(said).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def piece(self, said, kind=None):
        raw = json.dumps(said).encode() + b"\n" if self.path.startswith("/api/") else (f"event: {kind}\n" if kind else "").encode() + b"data: " + (said.encode() if isinstance(said, str) else json.dumps(said).encode()) + b"\n\n"
        self.wfile.write(b"%x\r\n%s\r\n" % (len(raw), raw))
        self.wfile.flush()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "messages" not in body:  # Rattle OS knocks once before it takes a server.
            return self.whole({"error": {"message": "Say something."}}, 400)
        want, claude, ollama = Maker.wants[body.get("user")], self.path == "/v1/messages", self.path.startswith("/api/")
        read, words = sum(tokens(m["content"]) for m in body["messages"]), want["words"].split(" ")
        cached = int(read * want.get("cached", 0))
        row = {"model": body["model"], "read": read, "cached": cached, "wrote": 0, "key": self.headers.get("Authorization")}
        if want.get("status"):
            return self.whole({"error": {"message": "Try again later."}}, want["status"])
        Maker.bill.append(row)
        streams, usage = body.get("stream", ollama), lambda n: {"input_tokens": read - cached, "cache_read_input_tokens": cached, "output_tokens": n} if claude else \
            {"prompt_eval_count": read, "eval_count": n} if ollama else {"prompt_tokens": read, "completion_tokens": n, "prompt_tokens_details": {"cached_tokens": cached}}
        if not streams:
            row["wrote"] = sum(map(tokens, words))
            text = " ".join(words)
            return self.whole({"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "usage": usage(row["wrote"])} if claude else {"message": {"content": text}, "done": True, **usage(row["wrote"])} if ollama else
                              {"choices": [{"message": {"content": text}, "finish_reason": "stop"}], "usage": usage(row["wrote"])})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson" if ollama else "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            if claude:
                self.piece({"type": "message_start", "message": {"usage": usage(1)}}, "message_start")
            for n, one in enumerate(p for w in words for p in re.findall(r"\w{1,4}|[^\w\s]", w)):
                if want.get("breaks") == n:
                    return self.connection.close()
                time.sleep(want.get("pace", 0))
                row["wrote"] += 1
                self.piece({"type": "content_block_delta", "delta": {"type": "text_delta", "text": one}} if claude else {"message": {"content": one}, "done": False} if ollama else {"choices": [{"delta": {"content": one}}]}, claude and "content_block_delta")
            if claude:
                self.piece({"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": row["wrote"]}}, "message_delta")
                self.piece({"type": "message_stop"}, "message_stop")
            elif ollama:
                self.piece({"message": {"content": ""}, "done": True, "done_reason": "stop", **usage(row["wrote"])})
            else:
                self.piece({"choices": [{"delta": {}, "finish_reason": "stop"}]})
                if (body.get("stream_options") or {}).get("include_usage"):
                    self.piece({"choices": [], "usage": usage(row["wrote"])})
                self.piece("[DONE]")
            self.wfile.write(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # The program hung up. What was written until then is on the bill.


class Program:
    """Any program that asks a model, with the usual wrapper that counts inside it."""

    def __init__(self, address, key, letters):
        self.address, self.key, self.letters, self.seen = address.removeprefix("http://"), key, letters, []

    def ask(self, path, body, leaves=None):
        """Ask, and count the usual way. `leaves` is the number of pieces after which it hangs up."""
        line, usage, text, pieces = http.client.HTTPConnection(self.address, timeout=30), {}, "", 0
        line.request("POST", f"/{path}", json.dumps(body), {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        answer, streams = line.getresponse(), body.get("stream", path.startswith("api/"))
        try:
            if answer.status != 200:
                return answer.status
            for raw in answer if streams else [answer.read()]:
                raw = raw.strip().removeprefix(b"data: ")
                if not raw.startswith(b"{"):
                    continue
                said = json.loads(raw)
                usage.update(said.get("usage") or (said.get("message") or {}).get("usage") or {k: said[k] for k in ("prompt_eval_count", "eval_count") if k in said})
                choice = (said.get("choices") or [{}])[0]
                message = said.get("message") or choice.get("message") or choice.get("delta") or said.get("delta") or {}
                new = message.get("content") if isinstance(message.get("content"), str) else message.get("text") or ""
                text, pieces = text + new, pieces + bool(new)
                if leaves and pieces >= leaves:
                    break
        except (http.client.HTTPException, ConnectionError):
            pass
        finally:
            line.close()
        of = lambda *names: next((usage[n] for n in names if n in usage), None)
        read, wrote = of("prompt_tokens", "input_tokens", "prompt_eval_count"), of("completion_tokens", "output_tokens", "eval_count")
        guess = lambda t: round(len(t) / self.letters)
        self.seen.append((body["model"], guess("".join(m["content"] for m in body["messages"])) if read is None else read, 0, guess(text) if wrote is None else wrote))
        return 200


def calls(dice, models):
    """600 calls as programs make them: short and long, whole and streamed, some answered from a cache, some left, some that break."""
    said = lambda low, high: " ".join(dice.choice(WORDS) for _ in range(dice.randint(low, high)))
    out = []
    for n in range(600):
        kind = dice.choices(["whole", "stream", "asks", "claude", "ollama", "leaves", "breaks", "refused"], [24, 30, 8, 14, 8, 8, 4, 4])[0]
        words, body = said(20, 120), {"model": models["here" if kind == "ollama" else "server"], "messages": [{"role": "user", "content": said(40, 900)}]}
        Maker.wants[str(n)] = {"words": words, "cached": 0 if kind == "ollama" else dice.choice([0, 0, 0, .5, .9]), **({"breaks": dice.randint(3, 15)} if kind == "breaks" else {}), **({"pace": .001} if kind == "leaves" else {}), **({"status": 429} if kind == "refused" else {})}
        streams = kind in ("stream", "asks", "leaves", "breaks") or kind in ("claude", "ollama") and dice.random() < .7
        out.append(("v1/messages" if kind == "claude" else "api/chat" if kind == "ollama" else "v1/chat/completions",
                    {**body, "stream": streams, "user": str(n), **({"stream_options": {"include_usage": True}} if kind == "asks" else {})}, dice.randint(5, 18) if kind == "leaves" else None))
    return out


def set_up(folder, url):
    """Rattle OS in a folder of its own, with the stand-in as its Ollama and as a server that charges."""
    from launcher.desk import Desk
    from launcher.policy import Policy
    desk = Desk(Path(folder), Policy(True), lambda: [{"id": "small", "label": "Small", "cloud": False}], lambda *_: None)
    desk.agents.ollama, desk.meter.outer.port = url, 0
    desk.start({"name": "Orion"})
    os.environ["RATTLEOS_METER_KEY"] = KEY
    desk.links.serve({"name": "Maker", "url": f"{url}/v1", "key": "env:RATTLEOS_METER_KEY"})
    server = next(m["id"] for m in desk.links.models())
    desk.meter.do({"do": "price", "model": server, **PRICE})
    key = desk.meter.do({"do": "add", "name": "Report writer", "models": ["small", server]})["key"]
    return desk, key, {"here": "small", "server": server}


def cost(rows, plain=False):
    """Dollars. The usual way has one price for whatever was read."""
    return sum(0 if m in ("small",) else ((r - c) * PRICE["read"] + c * PRICE["read" if plain else "again"] + w * PRICE["written"]) / 1e6 for m, r, c, w in rows)


def measure(seed):
    os.environ.setdefault("RATTLEOS_TEST_BINARY", str(ROOT / "prebuilt/darwin-arm64/policy-host"))
    maker = ThreadingHTTPServer(("127.0.0.1", 0), Maker)
    maker.daemon_threads, maker.handle_error = True, lambda *_: None  # Programs that hang up are part of the test.
    threading.Thread(target=maker.serve_forever, daemon=True).start()
    url, dice = f"http://127.0.0.1:{maker.server_port}", random.Random(seed)
    with tempfile.TemporaryDirectory(prefix="rattleos-meter-") as folder:
        desk, key, models = set_up(folder, url)
        try:
            text = " ".join(WORDS)
            program, wanted = Program(desk.meter.outer.address(), key, len(text) / tokens(text)), calls(dice, models)
            with ThreadPoolExecutor(8) as many:
                codes = Counter(many.map(lambda c: program.ask(*c), wanted))
            time.sleep(.5)  # Until the door has noticed the last one that hung up.
            desk.meter.rows.join()
            with closing(sqlite3.connect(desk.meter.place())) as db:
                rows = db.execute('SELECT "Model", "Tokens read", "From cache", "Tokens written", "Result", "Counted by", "Cost" FROM "AI calls"').fetchall()
            bill = [(r["model"], r["read"], r["cached"], r["wrote"]) for r in Maker.bill]
            label = {"Small": "small"}
            ours = [(label.get(m, "large"), r, c or 0, w or 0) for m, r, c, w, *_ in rows if r is not None]
            usual = [("small" if m == "small" else "large", *more) for m, *more in program.seen]
            ended = Counter(b for b in bill)
            exact = lambda found: sum((ended & Counter(found)).values())
            left = sum(why is not None or "breaks" in Maker.wants[body["user"]] for _, body, why in wanted)
            real, here, there = cost(bill), sum(r[6] or 0 for r in rows), cost(usual, True)
            # What the way through the door adds to a call, with the decision about it.
            Maker.wants["quick"] = {"words": "ok"}
            quick = {"model": models["server"], "messages": [{"role": "user", "content": "hi"}], "user": "quick"}
            straight, times = Program(url, KEY, 4), {"straight": [], "door": []}
            for n in range(300):
                for name, who in (("straight", straight), ("door", program)):
                    began = time.perf_counter()
                    who.ask("v1/chat/completions", quick)
                    times[name].append((time.perf_counter() - began) * 1000)
            adds = [d - s for d, s in zip(times["door"], times["straight"])]
            return {"calls": len(wanted), "billed": len(bill), "refused": codes[429], "keys": {b["key"] for b in Maker.bill} - {None}, "kept": len(rows), "exact": exact(ours), "usual_exact": exact(usual), "bill": real, "ours": here, "usual": there, "left": left, "adds": statistics.median(adds), "most": statistics.quantiles(adds, n=20)[18]}
        finally:
            desk.close()
            maker.shutdown()
            maker.server_close()


def main():
    m = measure(int(sys.argv[1]) if len(sys.argv) > 1 else 24)
    off = lambda dollars: f"{(dollars / m['bill'] - 1) * 100:+.2f}%"
    print(f"{m['calls']} calls, 8 at a time, in the forms of OpenAI, Anthropic and Ollama. {m['refused']} were refused by the maker, and {m['billed']} are on its bill.")
    print(f"{'':24}{'on the bill':>14}{'this meter':>14}{'the usual way':>16}")
    print(f"{'Counted to the token':24}{m['billed']:>14}{m['exact']:>14}{m['usual_exact']:>16}")
    print(f"{'Cost':24}{'$%.4f' % m['bill']:>14}{'$%.4f' % m['ours']:>14}{'$%.4f' % m['usual']:>16}")
    print(f"{'Off by':24}{'':>14}{off(m['ours']):>14}{off(m['usual']):>16}")
    print(f"{m['left']} calls were left by the program or broke off, and the maker tells nobody what those took. The meter takes them to be like the calls before them.")
    print(f"The way through the door adds {m['adds']:.1f} ms to a call, and at most {m['most']:.1f} ms in 95 of 100. That includes the decision whether the call may go.")
    wrong = [why for bad, why in (
        (m["kept"] != m["calls"], "not every call is in the table"), (m["exact"] < m["billed"] - m["left"], "a call that came to its end isn't counted to the token"), (abs(m["ours"] / m["bill"] - 1) > .02, "the cost is off by more than 2%"),
        (m["exact"] <= m["usual_exact"], "the usual way counts better"), (m["adds"] > 10, "the door is slow"), (m["keys"] - {f"Bearer {KEY}"} != set(), "a program's key reached the maker")) if bad]
    if wrong:
        sys.exit("Not right: " + "; ".join(wrong) + ".")


if __name__ == "__main__":
    main()
