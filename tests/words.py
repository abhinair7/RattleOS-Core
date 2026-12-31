"""Do an expert's words change what a model makes? The same model gets the same wish twice, and a browser measures both pages.

    python3 tests/words.py qwen3.5:4b FOLDER          makes twelve pages: six wishes, plain and with the words of launcher/craft.py
    node tests/words.mjs FOLDER                       opens each in Chrome and counts what holds

Both get the same room and answer in one go. The words are given all at once here, although one at a time is what Rattle OS suggests.
"""

import json
from pathlib import Path
import re
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from launcher import craft  # noqa: E402

WISHES = ("a dashboard for five machines", "a landing page for a bakery", "a price list for a hardware store", "a report of last week's sales", "an online store for plants", "a page that shows which invoices are late")
FORM = " Make it as one HTML file with its CSS and example content inside. Keep it short: at most 120 lines, with only a few examples. Answer with the file and nothing else."


def made(model, ask):
    body = {"model": model, "stream": False, "think": False, "messages": [{"role": "user", "content": ask}], "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": 3400}}
    r = urllib.request.Request("http://127.0.0.1:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    text = json.loads(urllib.request.urlopen(r, timeout=400).read())["message"]["content"]
    return re.sub(r"(?s)^.*?```(?:html)?\n|\n```.*$", "", text) if "```" in text else text


if __name__ == "__main__":
    model, folder = sys.argv[1], Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    for i, wish in enumerate(WISHES):
        checks = "\n".join(f"- {weak}. Use: {terms}. Check: {done}" for weak, terms, done in craft.layers(wish))
        for way, ask in (("plain", f"Build {wish}.{FORM}"), ("words", f"Build {wish}.{FORM}\n\nAvoid these weaknesses, and check each before you answer:\n{checks}")):
            if not (to := folder / f"{i}-{way}.html").exists():
                began = time.time()
                to.write_text(made(model, ask))
                print(to.name, f"{time.time() - began:.0f} s", "" if "</html>" in to.read_text() else "cut off", flush=True)
