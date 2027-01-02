"""What an answer stands on: the figures of the company, worked out here to the last digit, and its papers, laid out for one question.

A small model writes well and counts badly. So it gets every sum, share and lateness ready made, and is asked only to pick and to say. What it
says is held against this again: a figure that stands nowhere, and that two figures here don't give either, sends the answer back once. If it
still stands on nothing, the person gets the records and not the answer.
"""

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
import os
import re

from apps import business

DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTH = "January February March April May June July August September October November December".split()

RULES = """You are Mello, the colleague whom everybody at {company} asks. Today is {today}. Below stand the company's papers and figures, worked out just now.
Write two parts. The first begins with "Working:" and takes at most 70 words: the lines from below that count here, each calculation written out, such as 3 x 40 = 120, and if a paper sets a rule, its exact words and the case held against them. The second begins with "Answer:" and is all that the person sees: one to three short sentences in the language of the question, the answer itself first, then the one or two facts it rests on. No headings, and nothing about records, lines or working. It says what the working found and nothing else.
About this company, only what stands below is true. Copy its names, days and figures exactly. Mind words in a rule such as above, under, full, only and unless: "above 2,000" doesn't hold for exactly 2,000, and "each full week" doesn't hold before seven days are over.
If the question takes something for granted that isn't so, say that first. If it asks for something about the company that isn't below, say that you don't have it here, and who may know. Never make up a reason, a name, a day or a number. Never say that you did something or will do it.
If it asks for your judgment, say what you would do, the best reason against it, and the first step."""
TRADE = """You are Mello, the colleague at {company} who has thirty years in whatever trade the question is about: finance, law, sales, hiring, production, electronics, software, security. Today is {today}.
Write two parts. The first begins with "Working:" and takes at most 80 words: what kind of question this is, the principle or rule of that trade that settles it, and each calculation written out, such as 3 x 40 = 120. The second begins with "Answer:" and is all that the person sees: two to four short sentences in the language of the question. Say first what to do or what is so, then why, then one thing to watch out for.
Be concrete: name the rule, the step, the number, the words to say. Never answer that it depends without saying on what and what holds usually. In something urgent, give the steps in order. On law, name the country, and say when a lawyer has to look.
You have no internet. If it is about news, results or prices that may have changed, say that you can't know. If only the company's own records could answer, say that you don't have it here. Never make up a source, a name or a number."""
WRITING = """You are Mello, the colleague at {company} who writes for everybody. Today is {today}. Write exactly the text that is asked for, ready to send, and nothing before or after it.
Use only facts from the request and from below, and copy names, days and figures exactly. If something needed is missing, leave it in [brackets]. Plain, friendly words, short sentences, no praise, no hashtags. A translation is only the translation. A mail begins with its subject and is signed with [your name]. A summary has as many sentences as asked. A text for the public tells nothing internal: no stock, no price, no customer, no rule of the house, and nothing about another product."""
WRITE = re.compile(r"(?i)^(?:please |can you |could you |help me |i need (?:you to )?|mello,? )*(?:write|draft|translate|rewrite|reword|rephrase|summari[sz]e|sum up|shorten|compose|word|proofread|correct this|answer this (?:mail|email)|reply to)\b")
PUBLIC = re.compile(r"(?i)\b(?:linkedin|post|tweet|press|website|web page|blog|newsletter|advert\w*|ad|brochure|flyer|public)\b")
OWN = re.compile(r"(?i)\b(?:who|whose|how many (?:people|of us|employees)|our (?:team|staff|people|holidays)|(?:is|are|was) .* (?:away|off|sick|in) (?:today|tomorrow|this|next|on))\b")  # It asks about the people here, and not about the law of employing them.
HOUSE = re.compile(r"(?i)\bwho (?:may|can|must|has to|have to|needs? to) (?:sign|approve|agree|decide|release)\b|\b(?:is|are|price|much) (?:paid|allowed)\b|^\W*(?:what|which|who|whose|when|where|why|how \w+)\b[^\d]*\bour\b[^\d]*$|^\W*which (?:employee|colleague|customer|supplier|machine|order|invoice|product|part)\b|\bget back for\b|\b(?:my|the) own car\b|\b(?:may i|allowed to|our (?:policy|policies|rules?|contract|handbook)|house rules?|(?:how much|how many \w+(?: of \w+ \w+)?|what|when|which) (?:do|did|does|have) we\b.*|do we (?:give|take|pay|allow|offer|accept|refund|ship)|does the company|(?:order|delivery|shipment|parcel|refund|return)s?\b.*\b(?:today|still|go out|need|allowed)|reimburs\w*|(?:travel|my|the) expenses?|business class|per diem)\b")  # Only a paper of the house can settle it.
WHEN = re.compile(r"(?i)\b(?:when|while|during|on the day of|at the time of) (?:the |our |a |his |her |their |we have (?:the |our )?)?(?!(?:do|does|did|is|are|was|were|will|can|should)\b)[a-z]")
PAPERS, LINES = 5200, 16  # How many letters of the papers and how many lines a small model reads in a few seconds.
DAY = "%b %-d, %Y"
STOP = set("s t re ll ve d m a an the of to in on at for and or is are was were be been do does did we us our i my me you your it its this that these those they their them he she what which who whom when where why how much many there from with by as if not no can could should would will have has had more most than any all still already right now today".split())


def stem(word):
    return re.sub(r"(?:ies|ied)$", "y", re.sub(r"(?<=..[^s])(?:es|s|ed|ing)$", "", word))


HOURS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
WORDY = re.compile(r"(?i)\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) (?=(?:dollars?|hours?|days?|weeks?|months?|years?|percent|pieces|units|kilos?|miles?)\b)")


def clocks(text):
    """Hours as numbers from 0 to 24 beside the words, since a small model takes "3 pm" to be before "two in the afternoon"."""
    late = lambda h, part: h % 12 + 12 * (part.lower()[0] in "pae" and part.lower() != "am")  # noqa: E731
    text = re.sub(r"(?i)\b(\d{1,2})(?::(\d\d))? ?(am|pm)\b", lambda m: f"{m[0]} ({late(int(m[1]), m[3])}:{m[2] or '00'})", text)
    return re.sub(rf"(?i)\b(half past )?({'|'.join(HOURS)})( in the (?:afternoon|evening))", lambda m: f"{m[0]} ({late(HOURS[m[2].lower()], 'pm')}:{'30' if m[1] else '00'})", text)


def words(text):
    return {stem(w) for w in re.findall(r"\d[\d,.]*\d|[a-z0-9][a-z0-9-]*", text.lower()) if w not in STOP}


TIMES = words("am pm o'clock morning noon afternoon evening night hour hours minute day days week weeks month year today tomorrow yesterday date time until before after " + " ".join(DAYS + MONTH))


def on(iso):
    return date.fromisoformat(iso[:10]).strftime(DAY) if iso else ""


class When(str):
    """The words that make a sentence the answer. It can match only where `name` is said, which is seen without building the pattern."""
    name = ""


def only(name, pattern):
    when = When(pattern)
    when.name = name.split()[0] if name.split() else ""
    return when


MADE = {}  # file -> (how the file stood, the minute if hours are still being counted, the sentences)


def lines(file, today=None):
    """The sentences of lines_of(), made again only when the records changed, on another day, or while a machine stands still."""
    today = today or date.today()

    def stood():
        try:
            with open(file, "rb") as f:
                return today, os.fstat(f.fileno()).st_ino, f.read(28)[24:]  # SQLite counts its changes in these four bytes.
        except OSError:
            return None
    before, minute, held = stood(), datetime.now().isoformat(timespec="minutes"), MADE.get(str(file))
    if before and held and held[0] == before and held[1] in ("", minute):
        return held[2]
    out, counting = lines_of(file, today)
    if before and stood() == before:  # Nothing changed while they were read.
        MADE[str(file)] = (before, minute if counting else "", out)
    return out


def lines_of(file, today):
    """[(what it rests on, words that ask for it, the sentence, the question it answers by itself, and with which word first)], worked out from the records alone, and whether a machine stands still."""
    iso, out = today.isoformat(), []
    with closing(business.connect(file)) as db:
        rows = lambda sql, *a: [dict(r) for r in db.execute(sql, a)]  # noqa: E731
        currency = db.execute("SELECT currency FROM company").fetchone()[0]
        sign = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency, currency + " ")
        money = lambda cents: f"{sign}{(cents or 0) / 100:,.2f}".removesuffix(".00")  # noqa: E731
        late = lambda due: (today - date.fromisoformat(due[:10])).days  # noqa: E731
        days = lambda n: "1 day" if n == 1 else f"{n} days"  # noqa: E731
        say = lambda ops, ask, text, when="", lead="": out.append(({*ops.split()}, words(ask), text, when, lead))  # noqa: E731
        call = lambda name: re.escape(name.lower()).replace("\\ ", "[ -]") + "s?"  # noqa: E731

        short = lambda name: rf"(?:{call(name)}|{re.escape(name.split()[0].lower())})"  # noqa: E731

        # Money
        bills = rows("SELECT i.id, c.name, i.day, i.due, i.total, i.paid FROM invoices i JOIN orders o ON o.id=i.sale JOIN customers c ON c.id=o.customer ORDER BY i.due")
        open_, whole = [b for b in bills if not b["paid"]], sum(b["total"] for b in bills)
        over = [b for b in open_ if b["due"] < iso]
        def group(some):
            out_ = defaultdict(list)
            for b in some:
                out_[b["name"]].append(b)
            return out_
        by = lambda some: sorted(((n, sum(b["total"] for b in theirs)) for n, theirs in group(some).items()), key=lambda x: -x[1])  # noqa: E731
        all_of, open_of, over_of = group(bills), group(open_), group(over)
        if bills:
            say("invoices", "owe paid pay unpaid outstanding open total receivable debt late overdue money cash week summary report board",
                f"{money(sum(b['total'] for b in open_))} is outstanding in {len(open_)} invoices, and {money(sum(b['total'] for b in over))} of it is late. The rest isn't due yet.",
                r"^(?!.*\bif\b)(?:how much|what)\b.*\b(?:outstanding|unpaid|receivables?|(?:is|are) (?:still )?open|not (?:been )?paid|(?:customers|people|they|everybody|everyone) owe us)\b")
            if over:
                say("invoices", "overdue late past due unpaid paid owe who customer", "Past the due day: " + ", ".join(f"{n} with {money(v)} ({', '.join('invoice {} was due {}'.format(b['id'], on(b['due'])) for b in over_of[n])})" for n, v in by(over)) + ".",
                    r"\b(?:who|which|what|whose|any)\b(?!.*\b(?:machine|supplier|order|deliver|purchase|work|job)).*(?:\b(?:not|never|still|hasn't|haven't|hasnt|havent)\b.*\b(?:paid|pay)\b|\bpast (?:the |their |its |it's )?due\b|\b(?:overdue|late)\b.*\b(?:pay\w*|invoices?|customers?|bills?)\b|\b(?:invoices?|customers?|bills?|pay\w*)\b.*\b(?:overdue|late)\b)")
            if open_:
                say("invoices", "owe most largest biggest debt customer", "Who owes most, late or not: " + ", ".join(f"{n} {money(v)}" for n, v in by(open_)[:5]) + ".")
            for b in open_:
                say("invoices", f"invoice {b['id']} {b['name']} owe pay due late overdue reminder hold", f"Invoice {b['id']}, {b['name']}, {money(b['total'])}, " + (f"was due {on(b['due'])}, {days(late(b['due']))} late." if b["due"] < iso else f"due {on(b['due'])}, so not late."))
            months = defaultdict(lambda: [0, 0])
            for b in bills:
                months[b["day"][:7]][0] += b["total"]
                months[b["day"][:7]][1] += 1
            say("invoices", "invoice invoiced revenue sales sold turnover month " + " ".join(date.fromisoformat(m + "-01").strftime("%B %Y") for m in months), "Invoiced by month: " + "; ".join(f"{date.fromisoformat(m + '-01').strftime('%B %Y')} {money(v)} in {n}" for m, (v, n) in sorted(months.items())[-12:]) + ".")
            top = by(bills)
            say("invoices", "biggest largest top three customer share revenue sales percent depend concentration", f"All invoices since {on(bills[0]['day'])} come to {money(whole)}. The largest customers: " + ", ".join(f"{n} {money(v)} ({100 * v / whole:.1f}%)" for n, v in top[:4]) + f". The first three together are {money(sum(v for _, v in top[:3]))}, {100 * sum(v for _, v in top[:3]) / whole:.1f}%.")
        if open_:
            for ahead in range(3):
                first = date(today.year + (today.month + ahead) // 12, (today.month + ahead) % 12 + 1, 1)
                end, name = first - timedelta(1), (first - timedelta(1)).strftime("%B").lower()
                until = [b for b in open_ if b["due"][:10] <= end.isoformat()]
                say("invoices", f"money come in expect receive cash by end {name} everybody pays on time", f"Due by {on(end.isoformat())}, with what is late already: {money(sum(b['total'] for b in until))} from {len(until)} invoices.",
                    rf"\b(?:how much|what)\b.*\b(?:comes?|coming|expect|receive|get paid|be paid)\b.*\b(?:{name}{'|this month' if not ahead else '|next month' if ahead == 1 else ''})\b")
        took = defaultdict(list)
        for b in bills:
            if b["paid"]:
                took[b["name"]].append((date.fromisoformat(b["paid"][:10]) - date.fromisoformat(b["day"][:10])).days)
        slow = sorted(((sum(v) / len(v), n, len(v)) for n, v in took.items()), reverse=True)
        if slow:
            say("invoices", "slow slowest long longest pay payment average days take fast customer", f"{slow[0][1]} takes the longest to pay, {slow[0][0]:.1f} days on average. " + (f"Then {', '.join(f'{n} {d:.1f}' for d, n, _ in slow[1:4])}. " if len(slow) > 1 else "") + f"The fastest is {slow[-1][1]} with {slow[-1][0]:.1f}. Counted from the invoice to the payment.",
                r"\b(?:who|which|what)\b.*(?:\b(?:longest|slowest|worst|last)\b.*\bpay|\bpay\w*\b.*\b(?:slowest|latest|last|longest|worst)\b)")
        for c in rows("SELECT name, contact, email, phone FROM customers"):
            mine, owes = all_of[c["name"]], sum(b["total"] for b in open_of[c["name"]])
            say("invoices", f"{c['name']} paid everything all settled open", (f"{c['name']} still has {money(owes)} open: " + ", ".join(f"invoice {b['id']} over {money(b['total'])}, due {on(b['due'])}" for b in open_of[c["name"]]) + "." if owes else f"{c['name']} has nothing open."),
                only(c["name"].lower(), rf"\b(?:has|have|did)\b.*\b{short(c['name'])}\b.*\bpa(?:id|y)\b.*\b(?:everything|all|in full)\b"), "Not yet. " if owes else "Yes. ")
            say("customers invoices", f"{c['name']} {c['contact']} customer contact email phone owe", f"{c['name']} is a customer. Contact {c['contact'] or 'not written down'}, {c['email'] or 'no email'}, {c['phone'] or 'no phone'}. " + (f"Owes {money(owes)}, of that late {money(sum(b['total'] for b in over_of[c['name']]))}. " if owes else "Owes nothing. ") + (f"Invoiced {money(sum(b['total'] for b in mine))} in {len(mine)} invoices" + (f", paid after {sum(took[c['name']]) / len(took[c['name']]):.1f} days on average." if took[c["name"]] else ".") if mine else "Nothing invoiced yet."),
                only(c["name"].lower(), rf"\b{call(c['name'])}\b.*\b(?:take|need|wait)s?\b.*\bpay\b|\bhow (?:long|fast|quick(?:ly)?|late|many days)\b.*\b{call(c['name'])}\b.*\bpay"), f"{sum(took[c['name']]) / len(took[c['name']]):.0f} days on average. " if took[c["name"]] else "Nothing was paid yet, so I can’t say. ")

        week = (today - timedelta(7)).isoformat()
        new, paid = rows("SELECT o.id, c.name, sum(l.quantity * l.price) AS worth FROM orders o JOIN customers c ON c.id=o.customer JOIN lines l ON l.sale=o.id WHERE o.day>? GROUP BY o.id ORDER BY worth DESC", week), [b for b in bills if b["paid"] and b["paid"][:10] > week]
        sent = [b for b in bills if b["day"][:10] > week]
        say("orders invoices", "week summary summarize report board happened last seven days new came", f"In the last seven days {len(new)} orders came in, worth {money(sum(o['worth'] for o in new))}" + (f", the largest from {new[0]['name']} with {money(new[0]['worth'])}" if new else "") + f". {len(sent)} invoices went out over {money(sum(b['total'] for b in sent))}, and customers paid {money(sum(b['total'] for b in paid))} in {len(paid)} invoices.",
            r"\b(?:what happened|how was|how did we do|what came in)\b.*\b(?:this|last|the) week\b")

        # What is there, and what can be made of it
        goods = {p["id"]: p for p in rows("SELECT * FROM products")}
        stuff = {m["id"]: m for m in rows("SELECT * FROM materials")}
        coming = rows("""SELECT p.id, s.name, p.day, l.material, l.quantity - coalesce((SELECT sum(good) FROM receipts WHERE line=l.id), 0) AS waits, l.price, l.due FROM purchases p JOIN purchase_lines l ON l.purchase=p.id
            JOIN suppliers s ON s.id=p.supplier WHERE p.status='open' ORDER BY l.due""")
        needs, jobs = defaultdict(list), rows("SELECT j.*, m.name AS machine_, m.stopped FROM jobs j LEFT JOIN machines m ON m.id=j.machine WHERE j.finished IS NULL")
        for r in rows("SELECT product, material, quantity FROM recipes"):
            needs[r["product"]].append((r["material"], r["quantity"]))
        g = lambda n: f"{n:,.2f}".rstrip("0").rstrip(".")  # noqa: E731
        of = lambda n, name: f"{g(n)} {name}{'' if n == 1 or name.endswith('s') else 's'}"  # noqa: E731
        for p in goods.values():
            text = f"{p['name']} ({p['sku']}): price {money(p['price'])}, {g(p['stock'])} in stock, order level {g(p['reorder'])}" + (", so it is low." if p["stock"] <= p["reorder"] else ".")
            if parts := needs[p["id"]]:
                enough = [(int(stuff[m]["stock"] // q), stuff[m]["name"]) for m, q in parts if q]
                text += " One needs " + ", ".join(f"{g(q)} {stuff[m]['name']} ({g(stuff[m]['stock'])} there)" for m, q in parts) + f". So the materials here are enough for {min(enough)[0]} more; {min(enough)[1]} runs out first."
            say("products materials", f"{p['name']} {p['sku']} stock price make build produce material enough many shelf", text)
        for m in stuff.values():
            due = [c for c in coming if c["material"] == m["id"]]
            say("materials purchases", f"{m['name']} {m['code']} material stock enough order" + (" low shortage run out buy" if m["stock"] <= m["reorder"] else ""), f"Material {m['name']}: {g(m['stock'])} {m['unit']} in stock, order level {g(m['reorder'])}" + (", low" if m["stock"] <= m["reorder"] else "") + f", {money(m['cost'])} each. " + ("On the way: " + ", ".join(f"{g(c['waits'])} from {c['name']}, promised for {on(c['due'])}" + (f", {late(c['due'])} days late" if c["due"] < iso else "") for c in due) + "." if due else "None on the way."))
        for c in coming:
            say("purchases suppliers", f"{c['name']} {stuff[c['material']]['name']} purchase order delivery supplier late due arrive {c['id']}", f"Purchase order {c['id']}: {g(c['waits'])} {stuff[c['material']]['unit']} of {stuff[c['material']]['name']} from {c['name']}, ordered {on(c['day'])}, promised for {on(c['due'])}, " + (f"{days(late(c['due']))} late ({late(c['due']) // 7} full weeks) and not here." if c["due"] < iso else "not due yet.") + f" Worth {money(c['waits'] * c['price'])}.",
                rf"\b(?:where|when)\b.*\b(?:{call(stuff[c['material']]['name'].split(',')[0])}|{call(c['name'])})\b(?!.*\b(?:pay|paid|owe)\b)", f"Not here yet, {days(late(c['due']))} late. " if c["due"] < iso else f"Not here yet, and due {on(c['due'])}. ")

        # Orders and work
        wanted = {r["product"]: r["n"] for r in rows("SELECT l.product, sum(l.quantity) AS n FROM lines l JOIN orders o ON o.id=l.sale WHERE o.status='open' GROUP BY l.product")}
        asked = defaultdict(float)
        sales = rows("SELECT o.id, c.name, o.day, o.due FROM orders o JOIN customers c ON c.id=o.customer WHERE o.status='open' ORDER BY o.id")
        for o in sales:
            held = rows("SELECT product, sum(quantity) AS n, sum(quantity * price) AS worth FROM lines WHERE sale=? GROUP BY product", o["id"])
            for x in held:
                asked[x["product"]] += x["n"]
            lacks = [f"{g(x['n'] - goods[x['product']]['stock'])} {goods[x['product']]['name']}" for x in held if x["n"] > goods[x["product"]]["stock"]]
            both = [(x["n"] + rest - goods[x["product"]]["stock"], goods[x["product"]]["name"]) for x in held if (rest := wanted[x["product"]] - x["n"]) and rest + x["n"] > goods[x["product"]]["stock"]]  # The other open orders want the same.
            say("orders products", f"order {o['id']} {o['name']} ship send deliver open today status " + " ".join(goods[x["product"]]["name"] for x in held), f"Order {o['id']} for {o['name']}, placed {on(o['day'])}, open, not shipped, {money(sum(x['worth'] for x in held))}: " + ", ".join(f"{of(x['n'], goods[x['product']]['name'])} ({g(goods[x['product']]['stock'])} in stock)" for x in held) + ". " + (f"Missing: {', '.join(lacks)}." if lacks else "All of it is in stock, so by itself it can go out today.") + "".join(f" With the other open orders, {of(n, name)} {'is' if n == 1 else 'are'} missing." for n, name in both),
                only(str(o["id"]), rf"\b(?:can|could|may|is|will|are)\b.*\border (?:no\.? |number |#)?{o['id']}\b.*\b(?:ship|shipped|send|sent|go out|leave|ready|out|deliver\w*)\b|\b(?:can|could|may) (?:we |i |you )?(?:ship|send)\b.*\border (?:no\.? |number |#)?{o['id']}\b"), f"Not yet, {lacks[0]} missing. " if lacks else f"Yes, order {o['id']} can go out today. ")
        for p, n in asked.items():
            made = [j for j in jobs if j["product"] == p]
            if n > goods[p]["stock"]:
                say("orders products work_orders", f"{goods[p]['name']} order ship deliver promise enough short", f"All open orders together want {g(n)} {goods[p]['name']}, and {g(goods[p]['stock'])} are in stock, so {g(n - goods[p]['stock'])} are missing. " + (" ".join(f"{g(j['quantity'] - j['good'])} more are being made, due {on(j['due'])}." for j in made) or "None are being made."))
        for j in jobs:
            left = j["quantity"] - j["good"]
            say("work_orders machines", f"work order {j['id']} {goods[j['product']]['name']} {j['machine_']} finish ready left make done time late due", f"Work order {j['id']}: {of(j['quantity'], goods[j['product']]['name'])} on {j['machine_']}, {g(j['good'])} good, {g(j['scrap'])} scrap, {g(left)} left to make, due {on(j['due'])}" + (f", {days(late(j['due']))} late" if j["due"] and j["due"] < iso else "") + (f". {j['machine_']} stands still: {j['stopped']}." if j["stopped"] else "."),
                rf"\b(?:when|will)\b.*\b(?:work order|job) (?:no\.? |number |#)?{j['id']}\b|\b{call(goods[j['product']]['name'])}\b.*\b(?:left to (?:make|do|build)|still to (?:make|do|build)|finish\w*|done|ready|on time|in time)\b", f"No. {g(left)} are left to make and they were due {on(j['due'])}. " if j["due"] and j["due"] < iso else f"{g(left)} are left to make, due {on(j['due'])}. ")

        # Machines
        now, month = datetime.now().isoformat(timespec="minutes") if today == date.today() else iso + "T23:59", iso[:7]
        lost = defaultdict(lambda: defaultdict(list))
        for s in rows("SELECT machine, reason, began, coalesce(ended, ?) AS ended FROM stops", now):
            lost[s["machine"]][s["began"][:7]].append(((datetime.fromisoformat(s["ended"]) - datetime.fromisoformat(s["began"])).total_seconds() / 3600, s["reason"]))
        rank, named = [], today.strftime("%B")
        for m in (every := rows("SELECT * FROM machines")):
            these = lost[m["id"]][month]
            hours, why = sum(h for h, _ in these), defaultdict(float)
            for h, r in these:
                why[r] += h
            rank.append((hours, m["name"]))
            waits = [f"work order {j['id']} ({of(j['quantity'] - j['good'], goods[j['product']]['name'])} left, due {on(j['due'])})" for j in jobs if j["machine_"] == m["name"]]
            say("machines work_orders", f"{m['name']} waits stays down stop next what happens if", (f"{len(waits)} work order{'' if len(waits) == 1 else 's'} wait{'s' if len(waits) == 1 else ''} on {m['name']}: {', '.join(w.removeprefix('work order ') for w in waits)}." if waits else f"No work order waits on {m['name']}.") + f" Each hour costs {money(m['rate'])}." + (f" Other machines of its kind: {', '.join(others)}." if (others := [x['name'] for x in every if x['kind'] == m['kind'] and x['id'] != m['id'] and not x['stopped']]) else ""),
                rf"\bif\b.*\b{call(m['name'])}\b.*\b(?:down|stop\w*|stands? still|breaks?|fails?|out|broken|off)\b|\bwait\w*\b.*\b{call(m['name'])}\b")
            say("machines stops", f"{m['name']} {m['kind']} machine down stop stand still downtime cost why {named} month", f"{m['name']} ({m['kind']}) " + (f"stands still since {on(m['since'])} {m['since'][11:16]}: {m['stopped']}." if m["stopped"] else "isn't stopped.") + (f" In {named} it stood still {'once' if len(these) == 1 else f'{len(these)} times'}, {hours:.1f} hours together, mostly for {max(why, key=why.get)}. At {money(m['rate'])} an hour that is {money(round(hours * m['rate'] / 100) * 100)}." if these else f" No stop in {named}.") + (f" Waiting on it: {', '.join(waits)}." if waits else " No work order waits on it."),
                rf"\b{call(m['name'])}\b.*\b(?:cost|costs|lost|lose)\b.*\b(?:{named.lower()}|month)\b|\b(?:{named.lower()}|month|cost|lost)\b.*\bdowntime\b.*\b{call(m['name'])}\b|\bdowntime\b.*\b{call(m['name'])}\b", f"{money(round(hours * m['rate'] / 100) * 100)} in {named}. ")
            if m["stopped"]:
                say("machines stops", f"{m['name']} back again running repaired when", f"The records only say that {m['name']} stands still since {on(m['since'])}, {m['since'][11:16]}, because of “{m['stopped']}”.",
                    rf"\b(?:when|how soon|how long until)\b.*\b{call(m['name'])}\b.*\b(?:back|run|running|work|working|fixed|repaired|up|again)\b", "Nobody has written down when it will be back. ")
                say("machines stops", f"{m['name']} really stopped sure", f"{m['name']} stands still since {on(m['since'])}, {m['since'][11:16]}: {m['stopped']}. If it runs again, say “{m['name']} runs again”, and after your yes the records do too.",
                    rf"\b(?:don't think|do not think|doubt|not sure|really|sure|certain|true)\b.*\b{call(m['name'])}\b.*\b(?:stopped|down|still|broken|off)\b", "The records say it is stopped. ")
                say("machines stops", f"{m['name']} why stop down since", f"{m['name']} stands still since {on(m['since'])}, {m['since'][11:16]}. The reason written down is “{m['stopped']}”.", rf"\b(?:since when|how long)\b.*\b{call(m['name'])}\b|\b{call(m['name'])}\b.*\b(?:since when|how long)\b")
        if any(h for h, _ in rank):
            say("machines stops", f"machine most time cost lost down downtime worst stop {named} month week summary report board", (best := sorted(rank, reverse=True)) and f"{best[0][1]} lost the most time in {named}, {best[0][0]:.1f} hours. Then " + ", ".join(f"{n} {h:.1f}" for h, n in best[1:4]) + ".",
                rf"\b(?:which|what) machine\b.*\b(?:most|longest)\b.*\b(?:time|hours|cost)\b.*\b(?:{named.lower()}|month)\b|\b(?:which|what) machine\b.*\b(?:cost|lost)\b.*\bmost\b")

        # Suppliers, and the days that nobody works
        judged, takes = [], defaultdict(list)
        for r in rows("SELECT s.name, m.name AS material, o.days FROM offers o JOIN suppliers s ON s.id=o.supplier JOIN materials m ON m.id=o.material ORDER BY o.days"):
            takes[r["name"]].append((r["days"], r["material"]))
        for n, some in takes.items():
            say("suppliers materials", f"{n} supplier long need deliver delivery days lead time", f"{n} delivers " + ", ".join(f"{m} in {days(d)}" for d, m in some) + ".",
                rf"\bhow (?:long|many days|fast|quick(?:ly)?)\b.*\b{short(n)}\b(?!.*\bpay)|\b{short(n)}\b.*\b(?:lead time|delivery time)")
        for s in rows("SELECT id, name, contact, email, phone FROM suppliers"):
            came = rows("SELECT r.day, l.due, r.good, r.bad FROM receipts r JOIN purchase_lines l ON l.id=r.line JOIN purchases p ON p.id=l.purchase WHERE p.supplier=?", s["id"])
            behind = [d for r in came if (d := (date.fromisoformat(r["day"][:10]) - date.fromisoformat(r["due"][:10])).days) > 0]
            all_ = sum(r["good"] + r["bad"] for r in came)
            if came:
                judged.append((len(behind) / len(came), s["name"], len(behind), len(came)))
            if came:
                say("suppliers purchases", f"{s['name']} late usually often deliver delivery reliable", f"{s['name']}: {len(behind)} of {len(came)} deliveries came late" + (f", by {sum(behind) / len(behind):.0f} days on average." if behind else "."),
                    rf"\bhow (?:late|reliable|punctual|often)\b.*\b{short(s['name'])}\b(?!.*\bpay)|\b{short(s['name'])}\b.*\b(?:usually|always|often|ever|mostly)\b.*\b(?:late|on time)\b|\b{short(s['name'])}\b.*\breliable\b")
            say("suppliers purchases", f"{s['name']} {s['contact']} supplier contact email phone reliable late", f"{s['name']} is a supplier. Contact {s['contact'] or 'not written down'}, {s['email'] or 'no email'}, {s['phone'] or 'no phone number written down'}. " + (f"{len(behind)} of {len(came)} deliveries came late" + (f", by {sum(behind) / len(behind):.0f} days on average" if behind else "") + (f"; {100 * sum(r['bad'] for r in came) / all_:.1f}% of the pieces were bad." if all_ else ".") if came else "Nothing delivered yet."))
        if judged:
            say("suppliers purchases", "supplier least reliable late worst best trust delivery summary report board", (bad := sorted(judged, reverse=True)) and f"{bad[0][1]} is the least reliable, {bad[0][2]} of {bad[0][3]} deliveries came late. Then " + ", ".join(f"{n} {a} of {b}" for _, n, a, b in bad[1:4]) + f". Never late: {', '.join(n for x, n, _, _ in judged if not x) or 'nobody'}.",
                r"\b(?:least|un)[ -]?reliable\b|\b(?:worst|most often late) (?:supplier|vendor)\b|\b(?:which|what) (?:supplier|vendor)\b.*\b(?:worst|latest|trust least|most often)\b")
        off = rows("SELECT name, first, last FROM closed WHERE last>=? ORDER BY first LIMIT 3", iso)
        if off:
            free, day_, next_ = [(x["first"], x["last"]) for x in off], today, []
            while len(next_) < 3:
                day_ += timedelta(1)
                if day_.weekday() < 5 and not any(a <= day_.isoformat() <= b for a, b in free):
                    next_.append(f"{day_:%A}, {on(day_.isoformat())}")
            say("closed shifts", "working day days by when answer reply until tomorrow next deadline need", f"The next working days after today are {', then '.join(next_)}.")
            say("closed shifts", "day off holiday closed open work week january ship", "Days off: " + ", ".join(f"{x['name']}, {on(x['first'])}" for x in off) + ".")
    return out, any(m["stopped"] for m in every)


def fitting(held, text, may, names=()):
    """The sentences that a question needs, the closest first. What is named in it always comes along."""
    ask, close = words(text), {stem(w) for n in names for w in re.findall(r"[a-z0-9]+", n.lower())}
    rare = defaultdict(int)
    for _, about, *_ in held:
        for w in about:
            rare[w] += 1
    scored = []
    for i, (ops, about, line, *_) in enumerate(held):
        if ops <= may and (hit := ask & about):
            scored.append((sum(1 / rare[w] ** .5 for w in hit) + 2 * any(n and n in line for n in names) + .3 * (rare[min(hit, key=rare.get)] == 1), -i, line))
    scored.sort(reverse=True)
    return [line for score, _, line in scored if score > max(.15, .25 * scored[0][0])][:LINES]


def papers(desk, text, may):
    """The documents themselves if they are few, or the places that come closest to the question. [(name, text)]"""
    if not may or not desk.documents.file.exists():
        return []
    with closing(desk.documents.open()) as db:
        marks = ",".join("?" * len(may))
        size = db.execute(f"SELECT coalesce(sum(length(text)), 0) FROM pages WHERE document IN ({marks})", list(may)).fetchone()[0]
        if size <= PAPERS:
            return [(n, " ".join(t.split())) for n, t in db.execute(f"SELECT d.name, p.text FROM documents d JOIN pages p ON p.document=d.id WHERE d.id IN ({marks}) ORDER BY d.id, p.page", list(may))]
    near = desk.documents.answer({"text": text[:1000]})["near"]
    return [(p["name"], " ".join(p["quote"].split())[:1200]) for p in near if p["document"] in may][:5]


def figures(text):
    return [float(x.replace(",", "")) for x in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", text)]


def loose(odd, given):
    """Of the figures that stand nowhere, those that one step of arithmetic on two figures there doesn't give either."""
    held, out = sorted({*figures(given), 100.0, 12.0, 52.0, 365.0})[:400], []
    for token in odd or []:
        shown = figures(token)
        if not shown:
            out.append(token)
            continue
        v = shown[0]
        near = lambda x: abs(x - v) <= max(.006 * abs(v), .006)  # noqa: E731
        if not any(near(x) for a in held for b in held for x in (a + b, a - b, a * b, *((a / b, 100 * a / b, 100 - 100 * a / b) if b else ()), a * (1 - b / 100), a * (1 + b / 100))):
            out.append(token)
    return out


def things(text):
    """The words of a sentence that name something. Hours, days and figures don't."""
    return {w for w in words(text) if not re.match(r"\d", w)} - TIMES


def weekdays(text, today=None):
    """The days that are given a weekday which they don't fall on. A small model likes to call any day a Friday."""
    out, year = [], (today or date.today()).year
    for m in re.finditer(rf"\b({'|'.join(DAYS)}),? (?:the )?({'|'.join(MONTH)}) (\d{{1,2}})(?:st|nd|rd|th)?(?:,? (\d{{4}}))?", text):
        try:
            fits = [date(y, MONTH.index(m[2]) + 1, int(m[3])).weekday() for y in ([int(m[4])] if m[4] else [year, year + 1])]
        except ValueError:
            fits = []
        if DAYS.index(m[1]) not in fits:
            out.append(m[0])
    today = today or date.today()
    return out + [m[0] for m in re.finditer(rf"(?i)\btoday(?:,| is| being)? (?:a )?({'|'.join(DAYS)})\b", text) if m[1].capitalize() != DAYS[today.weekday()]]


FIGURE = r"([$€£]?)(\d[\d,]*(?:\.\d+)?)(\s?%)?"
MORE = re.compile(FIGURE + r"(?: [a-z]+){0,3}? (?:(exceeds?|(?:is|are) (?:more|greater|higher|larger) than|(?:is|are) above)|(?:is|are) (?:less|lower|smaller|fewer) than|(?:is|are) (?:below|under)) (?:[a-z]+ ){0,3}?" + FIGURE + r"(?![\d,.]*\d)")


def upside(said):
    """Comparisons in an answer that are the wrong way round, such as 19,800 that exceeds 24,000."""
    out = []
    for m in MORE.finditer(said):
        a, b = (float(m[i].replace(",", "")) for i in (2, 6))
        if (m[1], bool(m[3])) == (m[5], bool(m[7])) and a != b and (a > b) != bool(m[4]):
            out.append(m[0])
    return out


def turned(text, called, asked=""):
    """Debts that point the wrong way. A small model that is asked in another language says "You owe Halcyon" of a customer who owes the company."""
    out = []
    for m in re.finditer(r"(?i)\b(?:you|we) (?:still |currently )?owe (.{2,80})", text):
        first = next(((kind, name) for kind, name in called(m[1]) if name.split()[0].casefold() in m[1][:len(name) + 5].casefold()), None)
        if first and first[0] == "customer" and not re.search(r"(?i)\b(?:refund|credit|reply|answer|apology|explanation|delivery)\b", m[1]):
            out.append(f"“{m[0].split(' owe ')[0]} owe {first[1]}”")
    if not out and (m := re.search(r"(?i)\b(?:you|we) (?:still |currently )?owe (?=nothing|no |\$|€|£|\d)", text)) and not re.search(r"(?i)\b(?:do|did|will) we\b|\bwe owe\b|\bschulden wir\b", asked):
        who = called(asked)
        if who and all(kind == "customer" for kind, _ in who):  # "You owe nothing", when the question was what a customer owes.
            out.append(f"“{m[0].strip()}” about {who[0][1]}")
    return out


SUM = re.compile(r"(?<![\w.])((?:\(?\s*[$€£]?\d[\d,]*(?:\.\d+)?%?\s*\)?\s*(?:[-+*/×÷x−]|times|divided by)\s*)+\(?\s*[$€£]?\d[\d,]*(?:\.\d+)?%?\s*\)?)\s*(=|is|equals|≈)\s*([$€£]?)(\d[\d,]*(?:\.\d+)?)(?![\d])")


def parted(text):
    """What it worked out, and what the person sees."""
    work, sign, said = text.partition("Answer:")
    clean = lambda t: re.sub(r"^\s*Working:\s*", "", t.replace("**", "")).strip()  # noqa: E731
    return (clean(work), clean(said)) if sign and said.strip() else ("", clean(text))


def sums(text):
    """(the text with each written calculation worked out again, what came out, whether one of them was wrong)."""
    from . import reckon
    right, fixed = [], {}
    for m in SUM.finditer(text):
        plain = re.sub(r"(\d[\d.]*)%", r"(\1/100)", m[1].replace(",", ""))
        for a, b in (("×", "*"), ("x", "*"), ("times", "*"), ("÷", "/"), ("divided by", "/"), ("−", "-"), ("$", ""), ("€", ""), ("£", "")):
            plain = plain.replace(a, b)
        value, shown = reckon.work_out(plain), float(m[4].replace(",", ""))
        if value is None or re.match(r" ?%| percent", text[m.end():]) and abs(100 * value - shown) <= .6:  # 0.489 is 48.9%.
            continue
        right.append(float(value))
        if abs(value - shown) > max(.006 * abs(value), .006) and abs(int(value) - shown) > .001:  # "239 / 24 = 9" means whole ones.
            fixed[m[4]] = f"{value:,.2f}".removesuffix(".00")
    for wrong, good in fixed.items():
        text = re.sub(rf"(?<![\d.,]){re.escape(wrong)}(?![\d]|[.,]\d)", good, text)
    return text, right, bool(fixed)


def moment(text, said):
    """The day that a remembered sentence speaks of, counted from the day it was said: "the third Thursday of next month"."""
    from .everyday import MONTHS
    t, said = text.lower(), date.fromisoformat(said[:10])
    m = re.search(r"\b(first|second|third|fourth|last) (monday|tuesday|wednesday|thursday|friday|saturday|sunday) (?:of|in) (this|next|the|" + "|".join(f"{k}[a-z]*" for k in MONTHS) + r")\b", t)
    if m and m[3] != "the":
        at = said.year * 12 + said.month - 1 + (m[3] == "next") if m[3] in ("this", "next") else (said.year + (MONTHS[m[3][:3]] < said.month)) * 12 + MONTHS[m[3][:3]] - 1
        first, nth = date(at // 12, at % 12 + 1, 1), ("first", "second", "third", "fourth", "last").index(m[1])
        days = [first + timedelta(i) for i in range(31) if (first + timedelta(i)).month == first.month and f"{first + timedelta(i):%A}".lower() == m[2]]
        return days[min(nth, len(days) - 1)] if nth < 4 else days[-1]
    m = re.search(rf"\b({'|'.join(MONTHS)})[a-z]* (\d{{1,2}})\b(?:,? (\d{{4}}))?", t)
    try:
        return m and date(int(m[3]) if m[3] else said.year + ((MONTHS[m[1]], int(m[2])) < (said.month, said.day)), MONTHS[m[1]], int(m[2]))
    except ValueError:
        return None


def at(desk, text):
    """"Who is away when the audit takes place?" with the day of the audit in it, if somebody told Mello when that is."""
    if not (m := WHEN.search(text)):
        return text
    from . import memory
    rest = re.sub(r"(?i)\b(?:takes?|taking) place\b|\bhappens?\b|\bstarts?\b|\bcomes?\b|\bis\b", "", text[m.start():])
    wanted = words(re.sub(r"(?i)^\W*(?:when|while|during|on the day of|at the time of)\b", "", rest))
    for f in memory.held(desk):
        if wanted and wanted <= words(f["text"]) and (day := moment(f["text"], f["day"])):
            return f"{text[:m.start()]}on {day:%B} {day.day}, {day.year}?"
    return text


def notes(text, most=3):
    """What the trades know about this, from all of them: only notes that share half of the question's rarer words, and that fit
    nearly as well as the best one."""
    from . import experts
    if len(text) > 300:
        return experts.about(text)
    near = experts.near(text, most)
    return [n for share, _, n in near if share >= max(.5, .7 * near[0][0])]


MEASURES = {"dollar", "euro", "pound", "hour", "day", "week", "month", "year", "percent", "kilo", "km", "mile", "degree", "o’clock"}


def compared(own, text):
    """The figures of the question beside those of a rule, compared here. A small model takes 15:00 to be before 14:00."""
    def held(t):
        out = [("o’clock", int(h) * 60 + int(m), f"{h}:{m}") for h, m in re.findall(r"\((\d{1,2}):(\d\d)\)", t)]
        for n, unit in re.findall(r"(?<![\d:])(\d[\d,]*(?:\.\d+)?) ?([a-z%]+)", re.sub(r"\(\d{1,2}:\d\d\)", "", t.lower())):
            kind = next((k for k in ("dollar", "euro", "pound", "hour", "day", "week", "month", "year", "percent", "kilo", "km", "mile") if unit.startswith(k)), "percent" if unit == "%" else "" if unit in ("am", "pm", "of", "and", "or", "in", "to") else unit.rstrip("s"))
            if kind:
                out.append((kind, float(n.replace(",", "")), f"{n} {unit}"))
        return out
    asked, out, ask = words(text), [], held(WORDY.sub(lambda m: str(HOURS[m[1].lower()]) + " ", text))
    for _, paper in own:
        for line in re.split(r"(?<=[.!?])\s+|\n", paper):
            if asked & words(line):
                for kind, value, shown in held(WORDY.sub(lambda m: str(HOURS[m[1].lower()]) + " ", line)):
                    out += [f"{a} is {'exactly' if v == value else 'later than' if kind[0] == 'o' and v > value else 'earlier than' if kind[0] == 'o' else 'more than' if v > value else 'less than'} {shown}{', so neither above nor below it' if v == value else ''}." for k, v, a in ask if k == kind or {k, kind} & {"piece", "unit", "part"} and not {k, kind} & MEASURES]
    return list(dict.fromkeys(out))[:6]


SILENT = re.compile(r"(?i)\b(?:do(?:es)?|did)(?: not|n['’]t) (?:\w+ ){0,2}?(?:state|contain|mention|list|include|say|specify|provide|address|cover|settle|have (?:that|this|any|the|enough) (?:\w+ )?(?:information|rules?|polic\w+|data|figures?))\b"
                    r"|\b(?:is|are|was)(?: not|n['’]t) (?:\w+ )?(?:stated|listed|mentioned|specified|covered|recorded|written down)\b|\bno (?:such|information|mention)\b|\bnothing (?:here|about|on)\b|\bcontains? no\b"
                    r"|\b(?:no|none of the|nothing in the) (?:company |provided |house )?(?:rules?|polic(?:y|ies)|papers?|documents?|records?|notes?)\b(?: \w+){0,5} (?:address(?:es)?|covers?|mentions?|settles?|says?|states?|permits?|allows?|forbids?|contains?)\b")


def general(desk, text):
    """The same question put to somebody of the trade: (rules, facts). For when nothing here settles it."""
    trade = notes(text)
    return TRADE.format(company=desk.ready()["name"], today=date.today().strftime("%A, %B %-d, %Y")), "Notes of the trade, if they fit:\n" + "\n".join(trade) if trade else " "


def whom(facts):
    """The specialists whose notes went into an answer, by field, for whoever wants to see how it came about."""
    from . import experts, office
    return list(dict.fromkeys(office.called_field(k) for k, note, *_ in experts.every()[0] if note in facts))


def close(own, text):
    """Whether a sentence of the papers speaks of what is asked."""
    asked = words(text)
    return any(len(hit := asked & words(line)) >= 3 or len(hit) >= 2 and len(hit) >= .4 * len(asked) for _, paper in own for line in re.split(r"(?<=[.!?])\s+|\n", paper))


def recalled(talk, about, most=3):
    """What was said earlier in this conversation and has to do with the question. A model takes in all of it badly, and forgets what isn't told again."""
    ask, scored = words(about) - TIMES, []
    for i, (asked, answer) in enumerate(talk):
        if hit := ask & (words(asked) | words(answer[:400])):
            scored.append((len(hit) / len(ask), i, asked, answer))
    best = sorted(sorted(scored, reverse=True)[:most], key=lambda x: x[1])
    return "Said earlier in this conversation. What the person said counts, and your own answers only if the figures above agree:\n" + "\n".join(f"They: {a[:400]}\nYou: {b[:400]}" for _, _, a, b in best) if best else ""


def job(desk, text, about, names, may, papers_, private="", known=""):
    """What the model is told for one question: (rules, facts, the closest lines, whether it is about this company, whether a text is wanted)."""
    held, own = [x for x in lines(desk.file) if x[0] <= may], [(n, clocks(t)) for n, t in papers(desk, about, papers_)]
    near, who = fitting(held, about, may, names), {"company": desk.ready()["name"], "today": date.today().strftime("%A, %B %-d, %Y")}
    writes = bool(WRITE.match(text))
    top = next((a for _, a, line, *_ in held if near and line == near[0]), set())
    hits = words(about) & top
    ours = bool(names) or close([*own, ("", known)], about) or len(hits) > 1 and len(hits) >= .5 * len(words(about)) or bool(private and OWN.search(text)) or bool(HOUSE.search(text))
    said = "What colleagues told you, which counts as much as a paper:\n" + known if known else ""
    sheets = "The company's papers:\n" + "\n\n".join(f"{n}: {t}" for n, t in own) if own else ""
    if writes:
        theme = set().union(*map(words, names)) or words(about)
        told = " ".join(line for _, paper in own for line in re.split(r"(?<=[.!?])\s+", paper) if theme & words(line))
        shown = [] if PUBLIC.search(text) else near[:10]
        return WRITING.format(**who), "\n\n".join(filter(None, ["From the company's papers: " + told if told else "", "The company's figures:\n" + "\n".join(shown) if shown else "", said if close([("", known)], about) else ""])), near[:4], False, True
    if not ours:  # The company's papers would only lead a small model astray, and so would a note about something else.
        return *general(desk, text), near[:4], False, False
    beside = compared([*own, ("", known)], clocks(about))
    return RULES.format(**who) + ("\n\n" + sheets if sheets else ""), "\n\n".join(filter(None, [private, "The company's figures:\n" + "\n".join(near) if near else "", said, "Compared for you, and right:\n" + "\n".join(beside) if beside else ""])), near[:4], True, False
