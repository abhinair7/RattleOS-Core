"""What each colleague is asked most, answered from the records alone: which orders can go out, which machine stops most, who delivers late,
and what to buy. An answer names where it comes from. Whatever isn't here is looked up by the desktop's other ways, or by a model."""

from collections import Counter
from datetime import datetime, timedelta
import re

from apps import business
from .colleagues import count
from .ontology import near


def ships(desk, read, money):
    ready = next((n for n in business.run(desk.file, "summary", {}).get("needs", []) if n["kind"] == "ship"), None)
    if not ready:
        return "No open order can go out yet. Something is missing for each.", [], "An order can go out once every product on it is in stock."
    orders = {o["id"]: o for o in read("orders")}
    return (f"{count(len(ready['orders']), 'order')} can go out now, worth {money(ready['money'])}.", [(f"Order {i}, {orders[i]['customer']}", money(orders[i]["total"])) for i in ready["orders"]], "Everything on them is in stock.")


def stops(desk, read, money, days=90):
    now = datetime.now()
    since = [s for s in business.run(desk.file, "stops", {}) if s["began"] >= f"{now - timedelta(days):%Y-%m-%d}"]
    if not since:
        return f"No machine stopped in the last {days} days.", [], ""
    hours, why = Counter(), {}
    for s in since:
        hours[s["machine"]] += (datetime.fromisoformat(s["ended"]) if s["ended"] else now).timestamp() - datetime.fromisoformat(s["began"]).timestamp()
        why.setdefault(s["machine"], Counter())[s["reason"]] += 1
    often = Counter(s["machine"] for s in since)
    worst = max(often, key=lambda m: (often[m], hours[m]))
    longest = max(hours, key=lambda m: hours[m])
    more = "" if longest == worst else f" {longest} stood still longest."
    return (f"{worst} stopped most: {count(often[worst], 'time')} in {days} days, mostly for “{why[worst].most_common(1)[0][0]}”.{more}", [(m, f"{count(often[m], 'stop')}, {hours[m] / 3600:.0f} hours") for m in sorted(often, key=lambda m: (-often[m], -hours[m]))[:6]],
            "Counted from the stops that were written down.")


def late(desk, read, money):
    due = sorted(((min(line["due"] for line in p["lines"] if line["due"]), p) for p in read("purchases") if p["status"] == "open" and p["late"] and any(line["due"] for line in p["lines"])), key=lambda x: x[0])
    if not due:
        return "Every open delivery is still on time.", [], ""
    first, p = due[0]
    return f"{p['supplier']} is late: purchase order {p['id']} was due {near(first)}." if len(due) == 1 else f"{len(due)} deliveries are late. {p['supplier']} has kept us waiting longest.", [(f"Purchase order {p['id']}, {p['supplier']}", ", ".join(line["material"] for line in p["lines"])) for _, p in due], ""


def buy(desk, read, money):
    low = [m for m in read("materials") if m["low"]]
    need, coming = [m for m in low if not m["on_order"]], [m for m in low if m["on_order"]]
    if not need:
        return "Nothing has to be ordered now." + (f" {count(len(coming), 'material')} {'runs' if len(coming) == 1 else 'run'} low, and more is on its way." if coming else ""), [], ""
    return (f"{count(len(need), 'material')} {'is' if len(need) == 1 else 'are'} at or below the reorder level, with nothing on its way.", [(m["name"], f"{m['stock']:g} {m['unit']} left, reorder at {m['reorder']:g}") for m in need[:8]],
            f"{count(len(coming), 'more material')} {'runs' if len(coming) == 1 else 'run'} low, but {'is' if len(coming) == 1 else 'are'} already ordered." if coming else "")


# Which drawer the question belongs to, and the words that ask it.
ASKED = (
    ("order", r"(?:which|what|how many)\b.*\b(?:can|could|ready to|able to|may)\b.*\b(?:ship|go out|leave|be sent)|what (?:can|could) (?:we )?ship|(?:orders?|anything) ready to (?:ship|go)", ships),
    ("machine", r"(?:which|what) machine.*\b(?:stop\w*|break\w*|fail\w*|stands? still|down)\b.*\b(?:most|often|longest)|worst machine|(?:most|longest) downtime", stops),
    ("supplier", r"(?:which|what|whose|any) (?:suppliers?|vendors?|deliver\w+|purchase orders?).*\b(?:late|overdue|delayed)|who (?:delivers|is delivering|supplies) late|late (?:deliveries|suppliers?)", late),
    ("purchase", r"what (?:should|do|must) (?:we|i) (?:need to |have to )?(?:order|buy|reorder|purchase)(?: next| now| today| soon)?$|(?:anything|what) to (?:order|reorder|buy)(?: next| now| today)?$", buy),
)


def answer(desk, text, read, money):
    """The answer to one of these questions, or None."""
    said = " ".join(str(text).casefold().replace("’", "'").split()).rstrip("?!. ")
    for drawer, words, how in ASKED:
        if len(said) < 200 and re.search(rf"(?<!\w)(?:{words})(?!\w)" if not words.endswith("$") else rf"(?<!\w)(?:{words})", said):
            say, rows, note = how(desk, read, money)
            return {"drawer": drawer, "say": say, "rows": rows, "how": note}
    return None
