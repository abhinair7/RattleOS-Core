"""Is it the words, or only the extra rounds? A strong model drafts a page and improves it three times, once with an expert's words and once without.

    python3 tests/rounds.py FOLDER          sixteen calls to Claude, which cost $3.28 on December 30, 2026
    node tests/words.mjs FOLDER             takes a picture of each page

Both sides start from the same draft. One hears a weakness and its words each time, the other only "Make it better". A third page gets the same words all at once and has no rounds.
The words are the first three of each list in launcher/craft.py. Which page is best is for a person to say, who doesn't know which is which.
"""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from launcher import craft  # noqa: E402

WISHES = {"bakery": "a landing page for a bakery", "machines": "a dashboard for five machines"}
FORM = " Make it as one HTML file with its CSS, scripts and example content inside, and load nothing from elsewhere. At most 200 lines. Answer with the file and nothing else."
CLAUDE = ["claude", "-p", "--model", "claude-opus-5-6", "--effort", "medium", "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
          "--max-budget-usd", "1", "--output-format", "json", "--system-prompt", "You build web pages. Answer with the file and nothing else."]


def made(to, ask):
    if not to.exists():
        with tempfile.TemporaryDirectory() as empty:  # Nothing of this project is around it.
            said = json.loads(subprocess.run(CLAUDE, input=ask, cwd=empty, capture_output=True, text=True, check=True, timeout=400).stdout)["result"]
        page = re.sub(r"(?s)^.*?```(?:html)?\n|\n```.*$", "", said) if "```" in said else said
        if "</html>" not in page:
            raise ValueError(f"{to.name} is cut off")
        to.write_text(page)
        print(to.name, flush=True)
    return to.read_text()


def rounds(folder, name, wish, way):
    page = made(folder / f"{name}-draft.html", f"Build {wish}.{FORM}")
    for i, (weak, terms, done) in enumerate(craft.layers(wish)[:3], 1):
        ask = f"Its weakest point now: {weak}. Improve only that. Use: {terms}. It is done when this holds: {done} Keep the rest as it is." if way == "words" else "Make it better. Keep what is good."
        page = made(folder / f"{name}-{way}{i}.html", f"Here is {wish}:\n\n```html\n{page}\n```\n\n{ask}{FORM}")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda w: made(folder / f"{w[0]}-draft.html", f"Build {w[1]}.{FORM}"), WISHES.items()))
        for job in [pool.submit(rounds, folder, *w, way) for w in WISHES.items() for way in ("words", "better")]:
            job.result()
        for name, wish in WISHES.items():
            checks = "\n".join(f"- {weak}. Use: {terms}. Check: {done}" for weak, terms, done in craft.layers(wish)[:3])
            made(folder / f"{name}-once.html", f"Build {wish}.{FORM}\n\nAvoid these weaknesses, and check each before you answer:\n{checks}")
