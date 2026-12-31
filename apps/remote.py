"""A remote MCP server as a local one: python3 apps/remote.py URL [HEADER]

The Rattle OS gate stands in front of programs, so this one carries each message to the server and back. The gate has
decided about a call before it arrives here. The key comes in RATTLEOS_KEY, and only ever goes to that one address.
"""

import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infra import fence  # noqa: E402
from infra.once import UNKNOWN  # noqa: E402
from infra.web import Call, Failed  # noqa: E402

LIMIT = 16_000_000


def events(answer, limit=LIMIT):
    """The data of each server-sent event, as it arrives."""
    held, size = [], 0
    while True:
        line = answer.readline(limit + 1)
        size += len(line)
        if size > limit:
            raise Failed("The server sent more than 16 MB.", sent=True)
        text = line.decode("utf-8").rstrip("\r\n")
        if text.startswith("data:"):
            held.append(text[5:].lstrip(" "))
        elif not text and held:
            yield "\n".join(held)
            held = []
        if not line:
            return


class Remote:
    def __init__(self, url, header, key):
        self.url, self.session, self.version = url, None, None
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if key:
            self.headers[header] = f"Bearer {key}" if header.lower() == "authorization" and " " not in key else key

    def send(self, packet):
        """Everything that the server says until it has answered this message."""
        headers = dict(self.headers)
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.version:
            headers["MCP-Protocol-Version"] = self.version
        wants = "id" in packet and "method" in packet
        with Call("POST", self.url, headers, json.dumps(packet).encode(), 110) as call:
            call.check()
            session = call.answer.getheader("Mcp-Session-Id")
            if session and packet.get("method") == "initialize":
                self.session = session
            if not wants:
                return
            streamed = (call.answer.getheader("Content-Type") or "").startswith("text/event-stream")
            for text in events(call.answer) if streamed else [call.read(LIMIT).decode("utf-8")]:
                said = json.loads(text)
                if packet["method"] == "initialize" and "result" in said:
                    self.version = said["result"].get("protocolVersion")
                yield said
                if said.get("id") == packet["id"] and "method" not in said:
                    return
        raise Failed("The server ended without an answer.", sent=True)

    def close(self):
        if self.session:
            try:
                with Call("DELETE", self.url, {**self.headers, "Mcp-Session-Id": self.session}, timeout=5):
                    pass
            except (Failed, OSError):
                pass


def main():
    url, header = sys.argv[1], (sys.argv[2:3] or ["Authorization"])[0]
    fence.put_up(lambda: [urlsplit(url).hostname])
    remote = Remote(url, header, os.environ.pop("RATTLEOS_KEY", None))
    try:
        for line in sys.stdin:
            packet = json.loads(line)
            try:
                for said in remote.send(packet):
                    print(json.dumps(said, separators=(",", ":")), flush=True)
            except (Failed, ValueError) as error:
                if "id" in packet and "method" in packet:
                    text = str(error) if isinstance(error, Failed) else "The server's answer wasn't valid."
                    sent = {"data": {UNKNOWN: True}} if getattr(error, "sent", True) else {}  # A call that got no answer may have been carried out.
                    print(json.dumps({"jsonrpc": "2.0", "id": packet["id"], "error": {"code": -32000, "message": text, **sent}}), flush=True)
    finally:
        remote.close()


if __name__ == "__main__":
    main()
