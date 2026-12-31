"""An accountant's daily work, worked out: depreciation, stock at cost, which accounts an event touches, and what money, bonds and capital are worth.

It follows US GAAP, and says so where the rest of the world does it differently. Every figure is worked out from what was said, and what is
missing is asked for. tests/test_books.py checks that both sides of every entry agree and that no cost gets lost.
"""

import re

from .chance import plain

ENTRIES = (  # What happened, which accounts it touches, and one line why. The more special event stands first.
    (r"writ\w* off.*(?:bad debt|invoice|receivable|customer)|bad debt.*writ\w* off", "Allowance for credit losses", "Accounts receivable", "The loss was booked when it was expected, so writing it off touches no profit."),
    (r"(?:allowance|bad debts?|credit loss|doubtful|expected loss)", "Credit loss expense", "Allowance for credit losses", "Under CECL the loss is booked when it is expected, not when it happens."),
    (r"accumulated|depreciat", "Depreciation expense", "Accumulated depreciation", "The asset keeps its cost, and the wear is collected beside it."),
    (r"amorti[sz]", "Amortization expense", "Accumulated amortization", "Like depreciation, for what can’t be touched."),
    (r"goodwill.*impair|impair.*goodwill|impairment", "Impairment loss", "Goodwill or the asset", "Under US GAAP it is never written up again."),
    (r"(?:deposit|advance|prepay\w*|pays? (?:up front|in advance|before)|unearned|deferred revenue).*(?:customer|client|from)|(?:customer|client).*(?:deposit|advance|up front|before (?:we|delivery))", "Cash", "Contract liability", "It isn’t revenue until control of the goods passes."),
    (r"(?:earn|deliver|recogni[sz]e).*(?:deferred|unearned|deposit|contract liability)", "Contract liability", "Revenue", "What was owed to the customer has been delivered."),
    (r"(?:prepa\w+|in advance|up front).*(?:insurance|rent|subscription)|(?:insurance|rent|subscription).*(?:in advance|prepa|up front|for (?:a|the) (?:next )?(?:year|\d+ months))", "Prepaid expense", "Cash", "It becomes an expense month by month."),
    (r"(?:accru|owe|unpaid|not yet paid).*(?:wages?|salar|payroll)|(?:wages?|salar\w+|payroll).*(?:accru|owed|not (?:yet )?paid|unpaid|next (?:week|month))", "Wages expense", "Wages payable", "The work was done in this period, so its cost belongs here."),
    (r"loan.*(?:receiv|got|took)", "Cash", "Notes payable", "Borrowed money is no income."),
    (r"wages?|salar|payroll", "Wages expense", "Cash", "What is held back for taxes goes to payroll liabilities instead."),
    (r"(?:accru\w*|owe).*interest|interest.*(?:accru|owed|not (?:yet )?paid)", "Interest expense", "Interest payable", "Interest grows with time, whether it is paid or not."),
    (r"(?:repay|pay (?:back|off)|instal?lment).*(?:loan|note|principal)|(?:loan|note) (?:payment|repayment)", "Notes payable, and interest expense for its part", "Cash", "Only the interest is a cost. The rest makes the debt smaller."),
    (r"(?:take|took|get|got|receiv\w*|borrow\w*).*(?:loan|note|credit line)|borrow", "Cash", "Notes payable", "Borrowed money is no income."),
    (r"declar\w*.*dividend|dividend.*declar", "Retained earnings", "Dividends payable", "It is owed from the day it is declared."),
    (r"dividend", "Dividends payable", "Cash", "It lowered equity on the day it was declared."),
    (r"(?:buy|bought|repurchas)\w*.*(?:own|back).*(?:shares?|stock)|treasury", "Treasury stock", "Cash", "It lowers equity and is no asset."),
    (r"(?:issu|sell|sold)\w*.*(?:shares|common stock|equity)", "Cash", "Common stock, and paid-in capital for what is above par", "Money from owners is no income."),
    (r"(?:customer|client|debtor)s? (?:pays?|paid|settles?)|(?:receiv|collect)\w*.*(?:payment|cash|money).*(?:customer|client|invoice)|(?:payment|cash) from (?:a |the )?(?:customer|client)", "Cash", "Accounts receivable", "The revenue was booked with the invoice, so it isn’t booked again."),
    (r"(?:pay|paid|settle)\w*.*(?:supplier|vendor|bill|payable)", "Accounts payable", "Cash", "The cost was booked with the bill."),
    (r"(?:buy|bought|purchas\w+|receiv\w*).*(?:inventory|goods|raw material|materials?|stock|merchandise).*(?:credit|account|on terms|invoice|bill|later)", "Inventory", "Accounts payable", "It becomes a cost when it is sold."),
    (r"(?:buy|bought|purchas\w+).*(?:inventory|goods|raw material|materials?|merchandise)", "Inventory", "Cash", "It becomes a cost when it is sold."),
    (r"(?:buy|bought|purchas\w+).*(?:equipment|machine|vehicle|truck|computer|furniture|building|property)", "Equipment", "Cash, or notes payable", "It becomes a cost over the years it is used."),
    (r"(?:sell|sold|sale|invoice|bill)\w*.*(?:credit|account|on terms|invoice|customer|days)|send\w* (?:an |out )?(?:the )?invoice", "Accounts receivable", "Revenue", "Add the other half: cost of goods sold against inventory."),
    (r"(?:sell|sold|sale)\w*.*cash|cash sale", "Cash", "Revenue", "Add the other half: cost of goods sold against inventory."),
    (r"\brent\b|utilit|electric|insurance|advertis|repair", "The expense by its name", "Cash", "It belongs to the period in which it was used."),
)
BOOK = re.compile(r"\bjournal entr|\bdebits?\b.*\bcredits?\b|\b(?:how|where) (?:do|should|would) (?:i|we|you) (?:book|record|post)\b|\bentry (?:for|when|to|do|is)\b|\bbook (?:a|an|the)\b.*\?")


def money(x):
    return f"{x:,.2f}".replace(".00", "")


def rate(t, words):
    m = re.search(rf"(?:{words})(?: cost)?(?: rate)?(?: is| of| at|=|:)? ?(\d+(?:\.\d+)?) ?(?:%|percent)|(\d+(?:\.\d+)?) ?(?:%|percent)(?: a year| annual)? ?(?:{words})", t)
    return float(m[1] or m[2]) / 100 if m else None


def sum_(t, words):
    m = re.search(rf"(?:{words})(?: value| price| cost)?(?: is| of| at| for|=|:)? ?\$?(\d+(?:\.\d+)?)|\$?(\d+(?:\.\d+)?)(?: in| of| for)? ?(?:{words})", t)
    return float(m[1] or m[2]) if m else None


def lacking(got):
    names = [n for n, x in got if x is None]
    return names and f"I can work that out. I still need {', '.join(names[:-1])}{' and ' if len(names) > 1 else ''}{names[-1]}."


def wear(cost, rest, years, way="straight"):
    """What is written off in each year."""
    if way == "double":
        out, left = [], cost
        for _ in range(years):
            out.append(min(left * 2 / years, max(left - rest, 0)))
            left -= out[-1]
        return out
    if way == "digits":
        return [(cost - rest) * (years - i) * 2 / (years * (years + 1)) for i in range(years)]
    return [(cost - rest) / years] * years


def depreciation(t):
    if not re.search(r"depreciat|declining|sum.of.(?:the.)?years|straight.line", t) or BOOK.search(t):
        return None
    m = re.search(r"(\d+)[- ]years?\b", t)
    years, rest = int(m[1]) if m else None, sum_(t, "salvage|residual|scrap") or 0.0
    amounts = [float(x) for x in re.findall(r"\$(\d+(?:\.\d+)?)", t)] or [float(x) for x in re.findall(r"\b(\d{3,}(?:\.\d+)?)\b", t)]
    cost = sum_(t, "cost|costs|costing|price|bought") or next((x for x in amounts if x != rest), None)
    if say := lacking((("what it cost", cost), ("how many years it is used", years))):
        return "wear", say, [], ""
    if not 1 <= years <= 100 or rest >= cost:
        return "wear", "These numbers don’t fit together. The rest value has to be below the cost.", [], ""
    way = "double" if re.search(r"double|declining|ddb", t) else "digits" if "digit" in t or re.search(r"sum.of", t) else "straight"
    each = wear(cost, rest, years, way)
    rows = [(f"Year {i + 1}", money(x)) for i, x in enumerate(each[:10])] if way != "straight" else [("Written off in all", money(cost - rest)), ("Book value after a year", money(cost - each[0]))]
    how = {"straight": "Cost less what is left at the end, divided by the years.", "double": "Twice the straight rate on what is still in the books, until only the rest value is left.", "digits": "The years count down, each as a share of their sum."}[way]
    return "wear", f"{money(each[0])} {'a year' if way == 'straight' else 'in the first year'}.", rows, how + " For US tax, MACRS has tables of its own."


def layers(bought, sold, way):
    """What the sold pieces cost, and what the rest is worth."""
    whole, all_ = sum(n * p for n, p in bought), sum(n for n, _ in bought)
    if way == "average":
        return sold * whole / all_, (all_ - sold) * whole / all_
    cost, left = 0.0, sold
    for n, p in bought if way == "fifo" else reversed(bought):
        take = min(n, left)
        cost, left = cost + take * p, left - take
    return cost, whole - cost


def stock(t):
    if not re.search(r"\bfifo\b|\blifo\b|weighted average|average cost|cost of goods|cogs", t):
        return None
    m = re.search(r"(?<!goods )\b(?:sell|sold|sells|sale of|issued)\D{0,12}(\d+)", t)
    bought = [(int(n), float(p)) for n, p in re.findall(r"(\d+)(?: units?| pieces?| items?)? (?:at|for|@) \$?(\d+(?:\.\d+)?)", t[:m.start()] + t[m.end():] if m else t)]
    if not bought or not m:
        return None
    sold = int(m[1])
    if sold > sum(n for n, _ in bought):
        return "stock", "You can’t have sold more than you bought. Check the numbers once more.", [], ""
    ways = {"FIFO": "fifo", "LIFO": "lifo", "Average": "average"}
    asked = next((k for k, w in ways.items() if w in t), "FIFO")
    cost, left = layers(bought, sold, ways[asked])
    return "stock", f"{asked}: {money(cost)} was the cost of what you sold, and {money(left)} is left in stock.", [(k, f"cost {money(layers(bought, sold, w)[0])}, left {money(layers(bought, sold, w)[1])}") for k, w in ways.items() if k != asked], \
        "Both add up to what was paid. When prices rise, LIFO shows the higher cost and the lower profit. IFRS doesn’t allow it."


def entry(t):
    if not BOOK.search(t):
        return None
    for words, debit, credit, why in ENTRIES:
        if re.search(words, t):
            m = re.search(r"\$(\d+(?:\.\d+)?)|\b(\d{3,}(?:\.\d+)?)\b", t)
            much = f", {money(float(m[1] or m[2]))}" if m else ""
            return "entry", f"Debit {debit[0].lower()}{debit[1:]}, credit {credit[0].lower()}{credit[1:]}.", [("Debit", debit + much), ("Credit", credit + much)], why
    return None


def yearly(flows, goal=0.0):
    """The rate at which all payments together are worth `goal` today, by halving."""
    at = lambda r: sum(f / (1 + r) ** i for i, f in enumerate(flows)) - goal  # noqa: E731
    low, high = -.99, 10.0
    if at(low) * at(high) > 0:
        return None
    for _ in range(200):
        half = (low + high) / 2
        low, high = (half, high) if at(half) * at(low) > 0 else (low, half)
    return low


def bond(face, coupon, market, years, times=2):
    """Price and how it moves: (price, Macaulay duration, modified duration). `times` is how often a year it pays."""
    pay, r, n = face * coupon / times, market / times, round(years * times)
    flows = [(i, (pay + (face if i == n else 0)) / (1 + r) ** i) for i in range(1, n + 1)]
    price = sum(x for _, x in flows)
    lasts = sum(i / times * x for i, x in flows) / price
    return price, lasts, lasts / (1 + r)


def worth(t):
    if re.search(r"\bwacc\b|weighted average cost of capital", t):
        shares = [(float(a) / 100, float(b) / 100, k) for a, k, b in re.findall(r"(\d+(?:\.\d+)?)% (equity|debt)(?: at| costing| that costs| with a cost of|,)? ?(\d+(?:\.\d+)?)%", t)]
        tax = rate(t, "tax")
        if len(shares) != 2 or tax is None:
            return "wacc", "I can work that out. Tell me the shares of equity and debt, what each costs, and the tax rate. Such as: 60% equity at 10%, 40% debt at 5%, 25% tax.", [], ""
        if abs(sum(a for a, *_ in shares) - 1) > .001:
            return "wacc", "Equity and debt have to add up to 100%.", [], ""
        parts = [(k, a * b * (1 - tax if k == "debt" else 1)) for a, b, k in shares]
        return "wacc", f"{sum(x for _, x in parts) * 100:.2f}%.", [(k.capitalize(), f"{x * 100:.2f}%") for k, x in parts], "Each part of the capital counts by its share. Interest lowers the tax, so debt counts after tax. The shares are meant at market value."
    if re.search(r"\bcapm\b|cost of equity", t) and (beta := re.search(r"beta(?: is| of|=|:)? ?(\d+(?:\.\d+)?)", t)):
        free, market, more = rate(t, "risk-free|risk free|treasury"), rate(t, "market(?: return)?"), rate(t, "(?:equity |market )?(?:risk )?premium")
        if say := lacking((("the risk-free rate", free), ("the market’s return or its premium", more if more is not None else market))):
            return "capm", say, [], ""
        more = more if more is not None else market - free
        return "capm", f"{(free + float(beta[1]) * more) * 100:.2f}%.", [("Premium", f"{more * 100:.2f}%")], "The risk-free rate, plus beta times what the market pays on top of it."
    if "cagr" in t or re.search(r"compound (?:annual )?growth|(?:annual|yearly) growth|growth (?:a|per) year", t):
        m, y = re.search(r"\$?(\d+(?:\.\d+)?)(?: million| m| k)? (?:to|and) \$?(\d+(?:\.\d+)?)", t), re.search(r"(\d+(?:\.\d+)?) years?", t)
        if m and y and float(m[1]) > 0:
            return "cagr", f"{((float(m[2]) / float(m[1])) ** (1 / float(y[1])) - 1) * 100:.2f}% a year.", [], "The steady growth that leads from the first number to the last."
    if re.search(r"\birr\b|internal rate of return", t):
        flows = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"\$", "", t))]
        if len(flows) >= 2 and flows[0] < 0 and (r := yearly(flows)) is not None:
            signs = sum(a * b < 0 for a, b in zip(flows, flows[1:]))
            return "irr", f"{r * 100:.2f}%.", [("Back in all, without interest", money(sum(flows)))], "The rate at which the project is worth exactly nothing today." + (" The flows change sign more than once, so there can be several such rates. Go by the net present value." if signs > 1 else "")
    if re.search(r"\bbonds?\b", t) and (coupon := rate(t, "coupon")) is not None:
        market, m = rate(t, "yield(?: to maturity)?|ytm|market(?: rate)?|market interest"), re.search(r"(\d+(?:\.\d+)?)[- ]years?", t)
        face, price = sum_(t, "face|par|principal") or 1000.0, sum_(t, "trades at|trading at|priced at|sells for|costs")
        times = 1 if re.search(r"annual(?:ly)?\b(?<!semiannually)(?<!semi-annually)|once a year|1 time a year", t) and "semi" not in t else 2
        if m and market is None and price:
            n, pay = round(float(m[1]) * times), face * coupon / times
            market = yearly([-price] + [pay] * (n - 1) + [pay + face]) * times
            return "bond", f"{market * 100:.3f}% yield to maturity.", [("Duration", f"{bond(face, coupon, market, float(m[1]), times)[1]:.2f} years")], f"The rate at which all its payments are worth the price. It pays {'once' if times == 1 else 'twice'} a year."
        if say := lacking((("the yield of the market", market), ("the years until it is paid back", m))):
            return "bond", say, [], ""
        price, lasts, moves = bond(face, coupon, market, float(m[1]), times)
        return "bond", f"It is worth {money(round(price, 2))}.", [("Duration", f"{lasts:.2f} years"), ("If yields rise by 1 point", f"about {moves:.2f}% less")], f"Every payment is divided by the yield for its time. It pays {'once' if times == 1 else 'twice'} a year. Above the coupon the yield pushes the price below its face value of {money(face)}."
    if re.search(r"perpetuity|gordon|dividend (?:discount|growth) model", t):
        pay, r, g = sum_(t, "dividend|pays|payment|perpetuity"), rate(t, "discount|required return|return|rate|at"), rate(t, "grow\\w*|growth") or 0.0
        if pay and r and r > g:
            return "forever", f"{money(round(pay / (r - g), 2))}.", [], "The next payment, divided by the rate less the growth. A small change of either moves it a lot."
    return None


def answer(text):
    if len(str(text)) > 1000:
        return None
    t = plain(text)
    for f in (entry, depreciation, stock, worth):
        if got := f(t):
            id_, say, rows, how = got
            return {"id": id_, "room": "finance", "say": say, "rows": rows, "how": how}
    return None
