"""One part, looked up in every source at once: who has it, what it costs, whether it is still made, what could replace it, and which one to take.

The company's own shelf comes first. Outside, only the part number goes out, and only to the sources that somebody has given a key for. A source says which
parts are similar, but nobody here has compared the data sheets, so a replacement is always a proposal to check.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import re
import time
from urllib.parse import quote, urlencode, urlsplit

from apps import business
from infra import fence, vault
from infra.web import Call, Failed

from .workbench import replace

NUMBER = r"(?=[\w./#+-]*\d)(?=[\w./#+-]*[A-Za-z])[A-Za-z0-9][\w./#+-]{3,39}"
WORDS = re.compile(r"(?i)\b(?:alternatives?|replacements?|second source|substitutes?|instead of|equivalents?|cross|who (?:has|stocks|sells)|where can (?:i|we) (?:get|buy)|in stock anywhere|discontinued|obsolete|end of life|eol|still made|look up|availability|lead time)\b")
MANY = re.compile(r"(?i)\b(\d[\d,.]*)\s*(k\b)?\s*(?:pcs|pieces|units|of\b|x\b|parts)|\b(?:need|get|buy|order)\s+(\d[\d,.]*)\s*(k\b)?")
OVER = re.compile(r"(?i)obsolete|discontinued|end of life|\beol\b|last time buy|inactive|not recommended|nrnd|factory special")
KEEP, SIMILAR = 3600, 8
SOURCES = {
    "octopart": {"name": "Octopart", "keys": "Client ID and client secret, with a colon between them", "where": "At nexar.com, make an app with the Supply scope. It shows both."},
    "mouser": {"name": "Mouser", "keys": "Search API key", "where": "At mouser.com, open My Mouser, then APIs, then Search API."},
}
NEXAR = """query($all: [SupPartMatchQuery!]!, $money: String!) { supMultiMatch(queries: $all, currency: $money) { parts { mpn manufacturer { name } specs { attribute { shortname } displayValue }
 similarParts { mpn } sellers(authorizedOnly: true) { company { name } offers { inventoryLevel moq factoryLeadDays prices { quantity convertedPrice convertedCurrency } } } } } }"""


def number(v):
    m = re.search(r"\d+(?:\.\d+)?", str(v if v is not None else "").replace(",", ""))
    return float(m[0]) if m else None


def send(method, url, head, body):
    with fence.way(urlsplit(url).hostname), Call(method, url, {"Accept": "application/json", **head}, body, 12) as call:
        if call.status in (401, 403):
            raise ValueError("it didn’t take the key")
        try:
            return json.loads(call.check().read(8_000_000))
        except ValueError:
            raise ValueError("it gave an answer that I can’t read") from None


def octopart(key, wanted, money):
    client, _, secret = key.partition(":")
    held = octopart.passes.get(client)
    if not held or held[1] < time.time():
        said = send("POST", "https://identity.nexar.com/connect/token", {"Content-Type": "application/x-www-form-urlencoded"}, urlencode({"grant_type": "client_credentials", "client_id": client, "client_secret": secret, "scope": "supply.domain"}).encode())
        held = octopart.passes[client] = said["access_token"], time.time() + min(float(said.get("expires_in") or 3600), 86400) - 300
    said = send("POST", "https://api.nexar.com/graphql", {"Content-Type": "application/json", "Authorization": f"Bearer {held[0]}"}, json.dumps({"query": NEXAR, "variables": {"all": [{"mpn": w, "limit": 1} for w in wanted], "money": money}}).encode())
    if said.get("errors"):
        raise ValueError(str(said["errors"][0].get("message"))[:120])
    out = []
    for p in (p for match in said["data"]["supMultiMatch"] for p in match["parts"]):
        life = next((s["displayValue"] for s in p.get("specs") or [] if s["attribute"]["shortname"] == "lifecyclestatus"), "")
        offers = [{"who": s["company"]["name"], "stock": max(o.get("inventoryLevel") or 0, 0), "least": o.get("moq") or 1, "days": o.get("factoryLeadDays"),
                   "prices": sorted((b["quantity"], b["convertedPrice"]) for b in o.get("prices") or [] if b.get("convertedCurrency") == money and b.get("convertedPrice"))} for s in p.get("sellers") or [] for o in s["offers"]]
        out.append({"part": p["mpn"], "maker": p["manufacturer"]["name"], "life": life or "", "like": [s["mpn"] for s in p.get("similarParts") or []], "offers": offers})
    return out


octopart.passes = {}


def mouser(key, wanted, money):
    said = send("POST", f"https://api.mouser.com/api/v1/search/partnumber?apiKey={quote(key)}", {"Content-Type": "application/json"}, json.dumps({"SearchByPartRequest": {"mouserPartNumber": "|".join(wanted[:10]), "partSearchOptions": "string"}}).encode())
    if said.get("Errors"):
        raise ValueError(str(said["Errors"][0].get("Message"))[:120])
    return [{"part": p["ManufacturerPartNumber"], "maker": p.get("Manufacturer") or "", "life": p.get("LifecycleStatus") or "", "like": [p["SuggestedReplacement"]] if p.get("SuggestedReplacement") else [],
             "offers": [{"who": "Mouser", "stock": number(p.get("AvailabilityInStock")) or 0, "least": number(p.get("Min")) or 1, "days": number(p.get("LeadTime")),
                         "prices": sorted((b["Quantity"], number(b["Price"])) for b in p.get("PriceBreaks") or [] if b.get("Currency") == money and number(b.get("Price")))}]} for p in (said.get("SearchResults") or {}).get("Parts") or []]


ASK = {"octopart": octopart, "mouser": mouser}
plain = lambda n: re.sub(r"[^a-z0-9]", "", str(n).lower())  # noqa: E731


def best(part, many):
    """The offer to take for so many: enough on the shelf, then the lowest price. (offer, price of one), or None."""
    fits = [(price, -o["stock"], n) for n, o in enumerate(part["offers"]) if o["stock"] >= max(many, 1) >= o["least"] and (price := next((p for q, p in reversed(o["prices"]) if q <= many), None)) is not None]
    return (part["offers"][min(fits)[2]], min(fits)[0]) if fits else None


def joined(lists):
    """The same part from several sources is one part. If one of them says that it isn't made any more, that counts."""
    out = {}
    for p in (p for found in lists for p in found):
        one = out.setdefault(plain(p["part"]), {"part": p["part"], "maker": p["maker"], "life": "", "like": [], "offers": []})
        one["life"] = p["life"] if OVER.search(p["life"]) or not one["life"] else one["life"]
        one["like"] += [x for x in p["like"] if plain(x) not in map(plain, one["like"])]
        one["offers"] += p["offers"]
    return out


SHELF = (("materials", "code", "material"), ("products", "sku", "product"))  # Our own stock, and whose drawer it is in.


class Parts:
    def __init__(self, desk):
        self.desk, self.file, self.kept = desk, desk.home / "parts.json", {}

    def load(self):
        try:
            return {k: v for k, v in json.loads(self.file.read_text()).items() if k in SOURCES and isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            return {}

    def do(self, body):
        what, held = body.get("do", "view"), self.load()
        if what == "connect":
            source, key = body.get("source"), str(body.get("key") or "").strip()
            if source not in SOURCES:
                raise ValueError("I don’t know this source.")
            if not key or source == "octopart" and key.count(":") != 1:
                raise ValueError(f"I need the {SOURCES[source]['keys'][0].lower()}{SOURCES[source]['keys'][1:]}.")
            try:
                ASK[source](key, ["LM358"], "USD")  # A part that every source has.
            except (Failed, ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{SOURCES[source]['name']} didn’t let me in: {error}.") from None
            reference = f"{self.desk.links.tag}/parts/{source}"
            vault.put(reference, key)
            replace(self.file, {**held, source: reference})
        elif what == "forget" and body.get("source") in held:
            vault.drop(held.pop(body["source"]))
            replace(self.file, held)
        elif what != "view":
            raise ValueError("Unknown action")
        held = self.load()
        return {"sources": [{"id": k, **v, "in": k in held} for k, v in SOURCES.items()]}

    def ours(self, wanted, may=None):
        """What lies on our own shelf, by the number or a name that holds it. Somebody who isn't the owner learns only of the drawers that are theirs."""
        with closing(business.connect(self.desk.file)) as db:
            return [r for table, code, drawer in SHELF if may is None or drawer in may for r in db.execute(f"SELECT {code}, name, stock FROM main.{table}").fetchall() if plain(wanted) in (plain(r[0]), *map(plain, str(r[1]).split()))]

    def search(self, wanted, money):
        """(parts by number, what went wrong by source). All sources are asked at the same time."""
        held = self.load()

        def one(source):
            key = source, money, tuple(wanted)
            if (was := self.kept.get(key)) and was[0] > time.monotonic():
                return was[1]
            found = ASK[source](vault.get(held[source]), wanted, money)
            self.kept = {**{k: v for k, v in self.kept.items() if v[0] > time.monotonic()}, key: (time.monotonic() + KEEP, found)}
            return found
        wrong, found = {}, []
        with ThreadPoolExecutor(len(held) or 1) as pool:
            for source, job in {s: pool.submit(one, s) for s in held}.items():
                try:
                    found.append(job.result())
                except (Failed, ValueError, OSError, KeyError, TypeError) as error:
                    wrong[SOURCES[source]["name"]] = str(error) if isinstance(error, (Failed, ValueError)) else "it gave an answer that I can’t read"
        return joined(found), wrong

    def answer(self, text, may=None):
        if len(text) > 400 or not WORDS.search(text) or not (m := re.search(rf"(?<![\w./#+-]){NUMBER}", text)):
            return None
        wanted, base = m[0].rstrip("./-+#"), {"id": "part", "drawer": None, "asks": []}
        said = MANY.search(text.replace(m[0], " "))
        many = max(1, int((number(said[1] or said[3]) or 1) * (1000 if said[2] or said[4] else 1))) if said else 1
        shelf, held, began = self.ours(wanted, may), self.load(), time.monotonic()
        blind = may is not None and not may.issuperset(s[2] for s in SHELF)  # Said the same whether we have some or not.
        hidden = "What lies on our own shelf isn’t something I can share with you." if blind else ""
        own = f"We have {shelf[0][2]:g} of it ourselves. " if shelf and shelf[0][2] else ""
        if not held:
            return {**base, "say": f"{own or ('' if blind else 'It isn’t on our own shelf. ')}To look outside, I need a key for one source.".strip(), "more": f"{hidden} Octopart shows what many authorized sellers have. Mouser shows its own stock. Only the part number goes there.".strip(), "rows": [], "how": "", "source": True}
        money = self.desk.ready()["currency"]
        price = lambda p: (f"${p:,.4f}" if money == "USD" else f"{p:,.4f} {money}") if p < 1 else (f"${p:,.2f}" if money == "USD" else f"{p:,.2f} {money}")  # noqa: E731
        found, wrong = self.search([wanted], money)
        it = found.get(plain(wanted)) or next(iter(found.values()), None)
        like = [x for x in (it["like"] if it else []) if re.fullmatch(NUMBER, x) and plain(x) != plain(it["part"])][:SIMILAR]
        others = [p for p in self.search(like, money)[0].values() if plain(p["part"]) in map(plain, like)] if like else []
        failed = " ".join(f"{n} didn’t answer: {w}." for n, w in wrong.items())
        if not it:
            return {**base, "say": f"{own}None of my sources knows {wanted}.", "more": f"{failed or 'Check the number. A letter at the end often stands for the package.'} {hidden}".strip(), "rows": [], "how": f"I asked {' and '.join(SOURCES[s]['name'] for s in held)}."}
        over, take = bool(OVER.search(it["life"])), best(it, many)
        good = sorted(((b[1], p, b[0]) for p in others if not OVER.search(p["life"]) and (b := best(p, many))), key=lambda x: x[0])
        state = lambda p: "not made any more" if OVER.search(p["life"]) else p["life"].lower() or "not said"  # noqa: E731
        amount = f"{many:,} pieces" if many > 1 else "one"
        if shelf and shelf[0][2] >= many > 1:
            say, more = f"Take them from our own shelf. We have {shelf[0][2]:g}.", f"Outside, {take[0]['who']} asks {price(take[1])} for one." if take else ""
        elif take and not over:
            say, more = f"Stay with {it['part']} and buy at {take[0]['who']}, {price(take[1])} each.", f"{take[0]['who']} has {take[0]['stock']:,.0f}, and that is the lowest price for {amount} from stock."
        elif good:
            cost, p, o = good[0]
            say = f"I would take {p['part']} from {p['maker']}, {price(cost)} each at {o['who']}."
            more = f"{it['part']} {'isn’t made any more' if over else f'isn’t in stock for {amount}'}. {o['who']} has {o['stock']:,.0f} of this one. The source calls it similar, and I haven’t compared the data sheets, so let an engineer check pins, voltage and temperature before you order."
            if mine := next(((p["part"], r[0][2]) for p in others if (r := self.ours(p["part"], may)) and r[0][2] >= many), None):
                more += f" We have {mine[1]:g} of {mine[0]} on our own shelf."
        elif take:
            say, more = f"{it['part']} isn’t made any more. {take[0]['who']} still has {take[0]['stock']:,.0f}, {price(take[1])} each.", "I found no replacement in stock. Buy what you need for the last time, and have an engineer look for another part."
        else:
            days = min((o["days"] for o in it["offers"] if o["days"]), default=None)
            say, more = f"Nobody has {amount} of {it['part']} in stock.", (f"The shortest wait is {days:.0f} days from the factory. " if days and not over else "") + "My sources name no replacement in stock."
        row = lambda p, b: [p["part"], p["maker"], state(p), f"{b[0]['stock']:,.0f} at {b[0]['who']}" if b else "not in stock", price(b[1]) if b else ""]  # noqa: E731
        return {**base, "say": say, "more": " ".join(filter(None, [own if own and not say.startswith("Take them") else "", more, failed, hidden])), "columns": ["Part", "Maker", "Is it made", "Stock", "One costs"],
                "rows": [row(it, take), *(row(p, (o, c)) for c, p, o in good), *(row(p, None) for p in others if not any(p is g[1] for g in good))][:9],
                "how": f"I asked {' and '.join(SOURCES[s]['name'] for s in held if SOURCES[s]['name'] not in wrong) or 'nobody'} just now, in {time.monotonic() - began:.1f} seconds. Only the part number went out."}
