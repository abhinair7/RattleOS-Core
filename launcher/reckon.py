"""The arithmetic that professionals are examined in, worked out exactly. A model never does it.

Every calculation says its formula and what it takes for granted, and asks for a number that is missing instead of assuming one. Decisions that
are made in steps use the algorithm that is proven to find the best plan. tests/test_reckon.py checks each one against a second method.
"""

import ast
from collections import namedtuple
from fractions import Fraction
from functools import lru_cache
import json
from math import comb, erfc, exp, lgamma, log, pi, sqrt
import operator
import re
from statistics import NormalDist, mean

from . import books, chance, circuits, everyday

NORMAL = NormalDist()
Sum = namedtuple("Sum", "id room asks fields work")
Field = namedtuple("Field", "key name words kind")  # `kind`: number, share, or a "?" behind it if it can be left out.


class Missing(ValueError):
    pass


def above(z):
    """The share of a normal distribution above z. It stays exact far out, where one minus the rest would not."""
    return erfc(z / sqrt(2)) / 2


def num(x, digits=2):
    if x and abs(x) < 0.01:
        return f"{x:.2g}"
    return f"{x:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{x:,.0f}"


def share(x):
    return f"{num(100 * x, 2)}%"


def need(ok, say):
    if not ok:
        raise ValueError(say)


# One number or several from few inputs

def capability(mean, sd, low, high, n=None):
    need(sd > 0 and high > low, "The spread has to be above zero, and the upper limit above the lower one.")
    cp, cpk = (high - low) / (6 * sd), min(high - mean, mean - low) / (3 * sd)
    out = above((mean - low) / sd) + above((high - mean) / sd)
    rows = [("Cp, if it were centered", num(cp)), ("Cpk, as it runs", num(cpk)), ("Outside the limits", f"{num(out * 1e6, 1)} in a million")]
    if n:
        need(n >= 2, "The sample needs at least two pieces.")
        half = 1.96 * sqrt(1 / (9 * n) + cpk ** 2 / (2 * (n - 1)))
        rows.append(("Cpk with 95% confidence", f"{num(cpk - half)} to {num(cpk + half)}"))
    say = f"Cpk is {num(cpk)}. " + ("It meets 1.33, the usual minimum." if cpk >= 1.33 else "It misses 1.33, the usual minimum. " + ("Centering it alone would do." if cp >= 1.33 else "Centering isn’t enough, so the spread has to come down."))
    return say, rows, "Cpk is the distance from the mean to the nearer limit, divided by three standard deviations. It takes a stable process and a normal distribution for granted, so look at the control chart first." + ("" if n else " Tell me the sample size, and I’ll say how sure this is.")


def defects(defects, units, chances=1):
    need(units > 0 and chances >= 1 and 0 <= defects <= units * chances, "There can’t be more defects than chances for one.")
    rate = defects / (units * chances)
    if not defects:
        return f"No defect in {num(units * chances, 0)} chances. With 95% confidence the true rate is below {num(-log(0.05) / (units * chances) * 1e6, 0)} in a million.", [], "With no defect seen, the upper limit is three divided by the number of chances. It isn’t proof of zero."
    long = NORMAL.inv_cdf(1 - rate) if rate < 1 else -9
    return f"{num(rate * 1e6, 0)} defects per million chances, or {num(long + 1.5, 1)} sigma.", [("Yield", share(1 - rate)), ("Without the usual shift", f"{num(long, 2)} sigma")], "The sigma level includes the customary shift of 1.5, which is a convention and not a law."


def oee(ready, speed, good):
    out, worst = ready * speed * good, min((ready, "availability"), (speed, "speed"), (good, "quality"))
    return f"OEE is {share(out)}. {worst[1].capitalize()} costs the most.", [("Availability", share(ready)), ("Speed", share(speed)), ("Quality", share(good))], "The three are multiplied. Fix the constraint first: a machine that waits for work anyway gains nothing."


def lot(demand, order, holding):
    need(min(demand, order, holding) > 0, "All three have to be above zero.")
    q = sqrt(2 * demand * order / holding)
    return f"Order {num(q, 0)} at a time, {num(demand / q, 1)} times a year.", [("Ordering and holding cost a year", num(sqrt(2 * demand * order * holding), 0)), ("If you order half as much", "costs 25% more"), ("If you order a fifth more", f"costs {num(100 * ((1.2 + 1 / 1.2) / 2 - 1), 1)}% more")], "The square root of 2 × yearly demand × cost of an order ÷ cost of holding one for a year. It takes steady demand and no volume discount for granted. Around the best amount the cost is flat, so round it to full packs."


def reorder(daily, lead, sd=None, late=0, service=0.95):
    need(daily > 0 and lead > 0 and 0.5 <= service < 1 and late >= 0, "Demand and delivery time have to be above zero, and the service level between 50% and 100%.")
    if sd is None:
        raise Missing("how much daily demand varies, as a standard deviation")
    spread = sqrt(lead * sd ** 2 + daily ** 2 * late ** 2)
    safe = NORMAL.inv_cdf(service) * spread
    return f"Order again at {num(daily * lead + safe, 0)}, of which {num(safe, 0)} are safety stock.", [("Used while you wait", num(daily * lead, 0)), ("Safety stock", num(safe, 0)), ("Of it because delivery varies", num(safe - NORMAL.inv_cdf(service) * sqrt(lead) * sd, 0))], f"Safety stock is {num(NORMAL.inv_cdf(service))} standard deviations of demand during delivery, for a service level of {share(service)}. That is the share of cycles without a shortage, and not the share of pieces delivered."


def newsboy(price, cost, average, sd, salvage=0):
    need(price > cost > salvage and sd > 0, "The price has to be above the cost, and the cost above what a leftover brings.")
    ratio = (price - cost) / (price - salvage)
    return f"Buy {num(average + NORMAL.inv_cdf(ratio) * sd, 0)}.", [("Best chance to have enough", share(ratio)), ("One too few costs", num(price - cost)), ("One too many costs", num(cost - salvage))], "One order, one season. The best amount covers demand with the chance: lost margin ÷ (lost margin + loss on a leftover)."


def margin(cost, price):
    need(price > 0 and cost > 0, "Cost and price have to be above zero.")
    return f"The margin is {share((price - cost) / price)}, and the markup {share((price - cost) / cost)}.", [("Profit on each", num(price - cost)), ("A 10% discount leaves", share((0.9 * price - cost) / (0.9 * price)))] + ([("To make up for that discount", f"sell {num(100 * ((price - cost) / (0.9 * price - cost) - 1), 0)}% more")] if 0.9 * price > cost else [("With that discount", "each sale loses money")]), "Margin is profit divided by price, markup is profit divided by cost."


def breakeven(fixed, price, cost):
    need(price > cost, "Each one sells for no more than it costs, so there is no break-even.")
    n = fixed / (price - cost)
    whole = int(n) + (n > int(n))
    return f"You break even at {num(whole, 0)}.", [("Each one brings", num(price - cost)), ("Revenue at that point", num(whole * price, 0))], "Fixed cost ÷ (price − variable cost), rounded up. It holds as long as neither price nor fixed cost changes with volume."


def dso(owed, sales, days=365):
    need(sales > 0 and owed >= 0 and days > 0, "Sales have to be above zero.")
    return f"Customers take {num(owed / sales * days, 0)} days to pay on average.", [("One day less frees", num(sales / days, 0))], f"What is owed ÷ credit sales × {num(days, 0)} days. With strong seasons, count back month by month instead."


def worth(rate, flows):
    """`flows` begins with what is paid today, as a negative number."""
    need(len(flows) >= 2 and flows[0] < 0 and rate > -1, "Begin with what you pay today, and then what comes back each year.")
    at = lambda r: sum(f / (1 + r) ** i for i, f in enumerate(flows))  # noqa: E731
    value, low, high = at(rate), -0.99, 10.0
    changes = sum(a * b < 0 for a, b in zip([f for f in flows if f], [f for f in flows if f][1:]))
    rows = [("Paid today", num(-flows[0], 0)), ("Worth today of what comes back", num(value - flows[0], 0))]
    if changes == 1 and at(low) * at(high) < 0:
        for _ in range(200):
            half = (low + high) / 2
            low, high = (half, high) if at(half) > 0 else (low, half)
        rows.append(("Internal rate of return", share(round(low, 6))))
    return f"It is {'worth it' if value > 0 else 'not worth it'}: {num(value, 0)} in today’s money.", rows, f"Each year’s money is divided by {num(1 + rate)} once for every year of waiting." + (" The flows change sign more than once, so there is no single rate of return." if changes > 1 else "")


def loan(amount, rate, months):
    need(amount > 0 and rate >= 0 and months >= 1, "Give an amount, a yearly rate and a number of months.")
    r = rate / 12
    each = amount * r / (1 - (1 + r) ** -months) if r else amount / months
    return f"{num(each)} a month.", [("Paid in all", num(each * months)), ("Of it interest", num(each * months - amount))], "Equal monthly payments at the end of each month, with a twelfth of the yearly rate."


def loss(value, hit, often, cost=None, left=0.0):
    need(value > 0 and often >= 0, "The value has to be above zero.")
    yearly = value * hit * often
    rows = [("One incident costs", num(value * hit, 0)), ("Expected in a year", num(yearly, 0))]
    if cost is not None:
        saved = yearly * (1 - left) - cost
        rows.append(("The protection saves in a year", num(saved, 0)))
    return f"Expect to lose {num(yearly, 0)} a year." + ("" if cost is None else f" The protection {'pays' if saved > 0 else 'costs more than it saves'}."), rows, "Value × share lost × times a year. An average hides the rare case that ends the company, so look at the worst one separately."


def ready(between, repair):
    need(between > 0 and repair >= 0, "Both times have to be above zero.")
    a = between / (between + repair)
    return f"It is ready {share(a)} of the time.", [("Down in a year", f"{num((1 - a) * 8760, 1)} hours"), ("Half the repair time gives", share(between / (between + repair / 2)))], "Time between failures ÷ (time between failures + time to repair). Halving repairs helps as much as doubling the time between failures."


def test(common, finds, clears):
    need(0 < common < 1, "How common it is has to lie between 0% and 100%.")
    hit, false = common * finds, (1 - common) * (1 - clears)
    need(hit + false > 0, "With these numbers nothing is ever flagged.")
    return f"When it says yes, it is right {share(hit / (hit + false))} of the time.", [("Real ones among 10,000", num(common * 1e4, 0)), ("Of them found", num(hit * 1e4, 0)), ("False alarms", num(false * 1e4, 0))], "Bayes’ rule. When something is rare, even a good test gives mostly false alarms."


def scores(hits, false, missed):
    need(hits > 0, "Without one hit, precision and recall are zero.")
    p, r = hits / (hits + false), hits / (hits + missed)
    return f"Precision is {share(p)}, recall {share(r)}, and F1 {share(2 * p * r / (p + r))}.", [], "Precision: how many of those it flagged were right. Recall: how many of the real ones it found. Which matters more depends on what a miss and a false alarm cost."


def wilson(k, n, z=1.959964):
    mid, half = (k + z * z / 2) / (n + z * z), z * sqrt(k * (n - k) / n + z * z / 4) / (n + z * z)
    return max(0.0, mid - half), min(1.0, mid + half)


def fisher(a, n, b, m):
    """The exact chance of a split at least as uneven, if both were the same."""
    k, all_ = a + b, comb(n + m, a + b)
    ways = [comb(n, i) * comb(m, k - i) for i in range(max(0, k - m), min(n, k) + 1)]
    here = comb(n, a) * comb(m, b)
    return sum(w for w in ways if w <= here) / all_


def compare(a, n, b, m):
    need(0 <= a <= n and 0 <= b <= m and n and m, "The first number of each pair can’t be larger than the second.")
    need(n + m <= 200_000, "That is more than I count exactly. Use at most 200,000 in all.")
    p, q = a / n, b / m
    (l1, u1), (l2, u2) = wilson(a, n), wilson(b, m)
    low, high = q - p - sqrt((q - l2) ** 2 + (u1 - p) ** 2), q - p + sqrt((u2 - q) ** 2 + (p - l1) ** 2)
    chance = fisher(a, n, b, m)
    return (f"The second is {'better' if q > p else 'worse'}, and luck is an unlikely reason." if chance < 0.05 else "You can’t tell yet. Luck alone explains it well enough."), [("First", share(p)), ("Second", share(q)), ("Difference with 95% confidence", f"{num(100 * low)} to {num(100 * high)} points"), ("Chance of this by luck alone", share(chance))], "Fisher’s exact test, and Newcombe’s interval. It is valid if you decided on the number of cases before you began. If you look again and again, ask me for a sequential test."


def sample(base, lift, sure=0.8):
    p, q = base, base + lift
    need(0 < p < 1 and 0 < q < 1 and lift, "The rate and the rate you hope for have to lie between 0% and 100%.")
    z, w = NORMAL.inv_cdf(0.975), NORMAL.inv_cdf(sure)
    mid = (p + q) / 2
    n = ((z * sqrt(2 * mid * (1 - mid)) + w * sqrt(p * (1 - p) + q * (1 - q))) / lift) ** 2
    return f"You need {num(int(n) + 1, 0)} in each group.", [("To see half that difference", f"about {num(4 * n, 0)} each")], f"For 5% false alarms and an {share(sure)} chance to see a change from {share(p)} to {share(q)}. Half the difference takes four times as many."


def chart(values):
    need(len(values) >= 8, "Give at least eight values in the order in which they were measured.")
    mid, move = mean(values), mean(abs(b - a) for a, b in zip(values, values[1:]))
    low, high = mid - 2.659574 * move, mid + 2.659574 * move
    out = [i + 1 for i, v in enumerate(values) if not low <= v <= high]
    run = next((i + 1 for i in range(7, len(values)) if len({v > mid for v in values[i - 7:i + 1]}) == 1 and mid not in values[i - 7:i + 1]), None)
    say = f"Value {', '.join(map(str, out))} {'is' if len(out) == 1 else 'are'} outside. Look for what was different then." if out else f"Eight in a row lie on one side by value {run}, so the level has moved." if run else "It is stable. What you see is its normal spread, so don’t adjust it."
    return say, [("Lower limit", num(low, 3)), ("Mean", num(mid, 3)), ("Upper limit", num(high, 3))], "Limits for single values: mean ± 2.66 × the average step from one value to the next. They come from the process, and aren’t the customer’s limits."


def dies(density, area, wafer=None):
    need(area > 0 and density >= 0, "The area has to be above zero.")
    x = density * area
    poisson, murphy = exp(-x), ((1 - exp(-x)) / x) ** 2 if x else 1.0
    rows = [("Poisson, defects spread evenly", share(poisson)), ("Murphy, defects in clusters", share(murphy))]
    if wafer:
        side = area * 100  # In square millimetres.
        gross = pi * wafer ** 2 / (4 * side) - pi * wafer / sqrt(2 * side)
        need(gross >= 1, "Such a die doesn’t fit on that wafer.")
        rows += [("Dies on a wafer", num(int(gross), 0)), ("Good ones, by Murphy", num(int(gross * murphy), 0))]
    return f"Expect a yield of {share(poisson)} to {share(murphy)}.", rows, "Yield falls with defect density × die area. Real defects cluster, so Poisson is the cautious end. Test and packaging losses come on top."


# Rockets, wings and orbits. Units are metric, and speeds are in meters a second.

G0, EARTH, RADIUS = 9.80665, 3.986004418e14, 6378.137e3


def air(height):
    """The standard atmosphere of 1976 up to 47 km: temperature, pressure, density and the speed of sound."""
    need(0 <= height <= 47000, "The standard atmosphere is worked out from 0 to 47 km here.")
    t, p, base = 288.15, 101325.0, 0.0
    for top, lapse in ((11000, -0.0065), (20000, 0.0), (32000, 0.001), (47000, 0.0028)):
        step = min(height, top) - base
        p *= exp(-G0 * step / (287.053 * t)) if not lapse else (t / (t + lapse * step)) ** (G0 / (287.053 * lapse))
        t, base = t + lapse * step, top
        if height <= top:
            break
    return t, p, p / (287.053 * t), sqrt(1.4 * 287.053 * t)


def rocket(isp, full, empty):
    need(full > empty > 0 and isp > 0, "The full mass has to be above the empty one.")
    dv = isp * G0 * log(full / empty)
    return f"It gains {num(dv, 0)} m/s.", [("Mass ratio", num(full / empty)), ("Share that is propellant", share(1 - empty / full)), ("Of the 9,400 m/s to low orbit", share(dv / 9400)), ("Each 1% more empty mass costs", f"{num(isp * G0 * log(1.01), 0)} m/s")], "Tsiolkovsky’s equation: specific impulse × 9.81 × the natural logarithm of full mass ÷ empty mass. Losses to gravity and drag aren’t in it."


def stages(dv, isp, frame, payload):
    """The split over one, two and three equal stages, and the liftoff mass of each."""
    need(dv > 0 and isp > 0 and 0 < frame < 0.5 and payload > 0, "The structure has to be a share below 50%, and the payload above zero.")
    rows, best = [], None
    for n in (1, 2, 3):
        ratio = exp(dv / n / (isp * G0))
        part = (1 / ratio - frame) / (1 - frame)  # The share of a stage's start mass that is left for what it carries.
        if part <= 0:
            rows.append((f"{n} stage{'s' * (n > 1)}", "can’t carry anything"))
            continue
        mass = payload / part ** n
        rows.append((f"{n} stage{'s' * (n > 1)}", f"{num(mass, 0)} kg at liftoff, {num(100 * payload / mass, 2)}% of it payload"))
        if best is None or mass < 0.8 * best[1]:
            best = n, mass
    if not best:
        return "Three stages of this kind don’t reach it. The structure is too heavy or the engine too weak.", rows, "Equal stages, each with its share of the speed."
    return f"Take {best[0]} stage{'s' * (best[0] > 1)}: {num(best[1], 0)} kg at liftoff.", rows, "Equal stages with the same engine and structure share, where splitting the speed evenly is best. One more stage is only taken if it saves over 20%, since each adds an engine, a separation and a way to fail. For first sizing, with 10 to 20% of margin on top."


def thrust(flow, isp, mass=None):
    need(flow > 0 and isp > 0, "Mass flow and specific impulse have to be above zero.")
    f = flow * isp * G0
    rows = [("Exhaust speed", f"{num(isp * G0, 0)} m/s")]
    if mass:
        rows += [("Thrust to weight", num(f / (mass * G0))), ("Leaves the pad with", f"{num(f / mass - G0, 2)} m/s²")]
    return f"{num(f / 1000, 1)} kN of thrust." + ("" if not mass else " It doesn’t lift off." if f <= mass * G0 else " That is in the usual range of 1.2 to 1.5 times its weight." if 1.2 <= f / (mass * G0) <= 1.5 else " It is outside the usual range of 1.2 to 1.5 times its weight."), rows, "Mass flow × specific impulse × 9.81."


def orbit(height, target=None):
    need(height > 0 and (target is None or target > 0), "The height has to be above zero.")
    r = RADIUS + height * 1000
    v = sqrt(EARTH / r)
    rows = [("One round", f"{num(2 * pi * sqrt(r ** 3 / EARTH) / 60, 1)} minutes"), ("Turning the plane by 10 degrees costs", f"{num(2 * v * 0.08715574, 0)} m/s")]
    if target:
        s = RADIUS + target * 1000
        one, two = abs(v * (sqrt(2 * s / (r + s)) - 1)), abs(sqrt(EARTH / s) * (1 - sqrt(2 * r / (r + s))))
        rows += [(f"To {num(target, 0)} km, first burn", f"{num(one, 0)} m/s"), ("Second burn", f"{num(two, 0)} m/s"), ("Both", f"{num(one + two, 0)} m/s")]
    return f"{num(v, 0)} m/s keeps it in a circle at {num(height, 0)} km.", rows, "Two bodies and circular orbits, with Hohmann’s transfer between them. Below about 300 km the air brings it down within days or weeks."


def flight(speed, height):
    t, p, rho, sound = air(height)
    mach = speed / sound
    return f"Mach {num(mach)} with {num(rho * speed ** 2 / 2000, 1)} kPa of dynamic pressure.", [("Air density", f"{num(rho, 4)} kg/m³"), ("Outside", f"{num(t - 273.15, 1)} °C and {num(p / 1000, 2)} kPa"), ("Air stopped at the nose", f"{num(t * (1 + 0.2 * mach ** 2) - 273.15, 0)} °C")], "Standard atmosphere of 1976, ideal air." + (" Above Mach 5 the air takes up heat in other ways, so the real temperature is lower." if mach > 5 else "")


def wing(mass, speed, height, area, span, drag=0.02):
    t, p, rho, sound = air(height)
    q, weight, aspect = rho * speed ** 2 / 2, mass * G0, span ** 2 / area
    cl, k = weight / (q * area), 1 / (pi * 0.8 * aspect)
    total = drag + k * cl ** 2
    best = sqrt(2 * weight / (rho * area) * sqrt(k / drag))
    return f"It needs a lift coefficient of {num(cl)}, " + ("which is more than a plain wing gives. It would stall." if cl > 1.5 else f"and {num(total * q * area / 1000, 2)} kN of thrust."), [("Aspect ratio", num(aspect)), ("Lift to drag now", num(cl / total, 1)), ("At best", f"{num(1 / (2 * sqrt(k * drag)), 1)} at {num(best, 0)} m/s"), ("Mach", num(speed / sound))], f"Level flight with a parabolic drag curve, {num(drag, 3)} of drag without lift and a span efficiency of 0.8. " + ("Above Mach 0.7 wave drag comes on top, so this is too good." if speed / sound > 0.7 else "A wind tunnel or a simulation has to confirm the drag.")


def structure(allowed, stress, factor=1.4):
    need(allowed > 0 and stress > 0 and factor >= 1, "Both stresses have to be above zero, and the factor at least 1.")
    m = allowed / (factor * stress) - 1
    return f"The margin of safety is {num(m)}. " + ("It holds on paper." if m >= 0 else "It fails."), [("It holds up to", num(allowed / factor)), ("It sees", num(stress))], f"What the material allows ÷ (factor {num(factor)} × the stress) − 1. Thin walls buckle before they yield, and that is another calculation."


def solar(size, sun, price, cost=None, ratio=0.8):
    """`size` in kilowatts, `sun` in full hours a day, `price` of a kilowatt hour, `cost` of the whole system."""
    need(size > 0 and 0 < sun < 12 and price >= 0 and 0 < ratio <= 1, "Size and sun hours have to be above zero, and no place has twelve full sun hours a day.")
    energy = size * sun * 365 * ratio
    rows = [("Worth a year", num(energy * price, 0)), ("Of all hours at full power", share(energy / (size * 8760))), ("The same without any loss", f"{num(energy / ratio, 0)} kWh")]
    if cost:
        left, years = cost, 0
        while left > 0 and years < 40:
            years += 1
            left -= energy * 0.995 ** (years - 1) * price
        rows.append(("Paid back", f"in year {years}" if left <= 0 else "not within 40 years"))
    return f"About {num(energy, 0)} kWh a year.", rows, f"Size × sun hours × 365 × {num(ratio)} for heat, wiring, dirt and the inverter. Panels lose 0.5% a year. Prices of power are held still, and tax credits aren’t in it."


# Which products to make when machines are the limit

def simplex(gain, rows):
    """The most that can be earned under limits that are all at least zero. Exact fractions and Bland's rule, so it neither rounds nor circles."""
    n, m = len(gain), len(rows)
    grid = [[Fraction(str(x)) for x in row[:-1]] + [Fraction(int(i == j)) for j in range(m)] + [Fraction(str(row[-1]))] for i, row in enumerate(rows)]
    top, held = [-Fraction(str(g)) for g in gain] + [Fraction(0)] * (m + 1), [n + i for i in range(m)]
    while True:
        col = next((j for j in range(n + m) if top[j] < 0), None)
        if col is None:
            break
        at = min((i for i in range(m) if grid[i][col] > 0), key=lambda i: (grid[i][-1] / grid[i][col], held[i]), default=None)
        need(at is not None, "Nothing limits one of the products, so there is no best plan.")
        pivot = grid[at][col]
        grid[at] = [x / pivot for x in grid[at]]
        for i in range(m):
            if i != at and grid[i][col]:
                f = grid[i][col]
                grid[i] = [a - f * b for a, b in zip(grid[i], grid[at])]
        f = top[col]
        top = [a - f * b for a, b in zip(top, grid[at])]
        held[at] = col
    made = [Fraction(0)] * n
    for i, j in enumerate(held):
        if j < n:
            made[j] = grid[i][-1]
    return top[-1], made, top[n:n + m]


def mix(products, limits):
    """`products`: [(name, what one earns, {limit: use of one}, most that can be sold or None)]; `limits`: {name: what there is}."""
    need(1 <= len(products) <= 40 and 1 <= len(limits) <= 40, "Between 1 and 40 products and limits, please.")
    need(all(g >= 0 and all(u >= 0 for u in use.values()) for _, g, use, _ in products) and all(v >= 0 for v in limits.values()), "Earnings, uses and limits can’t be negative.")
    sold = [(i, p[3]) for i, p in enumerate(products) if p[3] is not None]
    rows = [[p[2].get(name, 0) for p in products] + [there] for name, there in limits.items()] + [[int(i == j) for j in range(len(products))] + [most] for i, most in sold]
    value, made, worth_ = simplex([p[1] for p in products], rows)
    tight = sorted(((w, name) for w, name in zip(worth_, limits) if w > 0), reverse=True)
    say = f"Make {', '.join(f'{num(float(x), 1)} {p[0]}' for p, x in zip(products, made) if x) or 'nothing'}. That earns {num(float(value), 0)}."
    return say, [(f"One more of {name}", f"earns {num(float(w))}") for w, name in tight] + [(name, "has room left") for w, name in zip(worth_, limits) if not w], "Linear programming in exact fractions, so no other plan earns more under these limits. What one more unit of a limit earns holds for small changes. Round to whole pieces by hand."


# Decisions that are made in steps

def plan(demand, order, holding):
    """Wagner and Whitin: when to order how much, over periods with different demand. It looks at every sensible plan and finds the cheapest."""
    need(2 <= len(demand) <= 120 and min(demand) >= 0 and order >= 0 and holding >= 0, "Give the demand of 2 to 120 periods, and costs that aren’t negative.")

    @lru_cache(None)
    def best(t):
        """The least that everything from period t on can cost."""
        if t == len(demand):
            return 0.0
        return min([cost for _, cost in ways(t)] + ([best(t + 1)] if not demand[t] else []))

    def ways(t):
        """Each last period that an order in period t can cover, with what that costs together with everything after it."""
        kept = 0.0
        for end in range(t, len(demand)):
            kept += (end - t) * holding * demand[end]
            yield end, order + kept + best(end + 1)

    t, orders = 0, []
    while t < len(demand):
        if not demand[t] and best(t) == best(t + 1):
            t += 1
            continue
        end = next(e for e, cost in ways(t) if cost == best(t))
        orders.append((t + 1, sum(demand[t:end + 1])))
        t = end + 1
    each = order * sum(d > 0 for d in demand)
    return f"Order {len(orders)} times. It costs {num(best(0), 0)}, against {num(each, 0)} with an order every period.", [(f"In period {t}", num(q, 0)) for t, q in orders], "Wagner and Whitin’s algorithm. No plan is cheaper for this demand. If the demand is a forecast, order only the first one and work it out again next period."


def first(jobs):
    """Moore and Hodgson: the order of jobs on one machine that makes the fewest of them late. `jobs` is [(hours, due)]."""
    need(2 <= len(jobs) <= 500 and all(h > 0 for h, _ in jobs), "Give at least two jobs, each with its hours and when it is due.")
    row, late, clock = [], [], 0.0
    for i in sorted(range(len(jobs)), key=lambda i: jobs[i][1]):
        row.append(i)
        clock += jobs[i][0]
        if clock > jobs[i][1]:
            worst = max(row, key=lambda j: jobs[j][0])
            row.remove(worst)
            late.append(worst)
            clock -= jobs[worst][0]
    say = f"Do them in this order: {', '.join(str(i + 1) for i in row + late)}. " + (f"{len(late)} will be late, and fewer isn’t possible." if late else "All are on time.")
    return say, [(f"Job {i + 1}", f"{num(jobs[i][0])} hours, due after {num(jobs[i][1])}{', late' if i in late else ''}") for i in row + late], "Moore and Hodgson’s algorithm for one machine. It counts late jobs, and treats them all alike. If one customer matters more, say which."


def enough(good, n, floor, goal):
    """Wald's sequential test: whether what was seen so far already decides between two rates."""
    need(0 < floor < goal < 1 and 0 <= good <= n, "The rate to beat has to be below the one you hope for.")
    seen = good * log(goal / floor) + (n - good) * log((1 - goal) / (1 - floor))
    up, down = log(0.8 / 0.05), log(0.2 / 0.95)
    say = f"Stop. It reaches {share(goal)}." if seen >= up else f"Stop. It doesn’t get beyond {share(floor)}." if seen <= down else "Go on. It isn’t decided yet."
    more = (up - seen) / log(goal / floor) if seen < up else 0
    return say, [("Seen so far", f"{num(good, 0)} of {num(n, 0)}")] + ([("Decided at the earliest", f"after {int(more) + 1} more good ones in a row")] if down < seen < up else []), "Wald’s sequential test, with at most 5% false alarms and 20% misses. You may look after every case, and it stops as early as a test can on average."


def evidence(wins, losses):
    """How strongly paired cases speak for the new one, as odds. It is a bet that can't be won by luck: if both are the same, it reaches 20 in at
    most one of 20 trials, no matter how often somebody looks or when they stop (Ville 1939)."""
    return exp((wins + losses) * log(2) + lgamma(wins + 1) + lgamma(losses + 1) - lgamma(wins + losses + 2))


F = Field
SUMS = (
    Sum("capability", "production", r"\bcpk?\b|process capability|capable", (F("mean", "the mean", r"mean|average|centered (?:at|on)|runs at", "number"), F("sd", "the standard deviation", r"standard deviation|std ?dev|sd|sigma|spread", "number"), F("low", "the lower limit", r"lsl|lower(?: spec\w*)?(?: limit)?|minimum", "number"),
        F("high", "the upper limit", r"usl|upper(?: spec\w*)?(?: limit)?|maximum", "number"), F("n", "the sample size", r"sample(?: size)?(?: of)?|n ?=|pieces|parts|measured", "number?")), capability),
    Sum("defects", "production", r"dpmo|sigma level|defects? per million|how many sigma", (F("defects", "the number of defects", r"defects?(?! per)|errors?|faults?", "number"), F("units", "the number of units", r"units?|pieces|parts|orders|invoices", "number"), F("chances", "the chances for a defect in each", r"opportunit\w+|chances", "number?")), defects),
    Sum("oee", "production", r"\boee\b|overall equipment", (F("ready", "availability", r"availab\w+|uptime", "share"), F("speed", "speed", r"performance|speed", "share"), F("good", "quality", r"quality|yield|good", "share")), oee),
    Sum("lot", "purchasing", r"\beoq\b|economic order|(?:best|right|optimal) (?:order|lot) (?:size|quantity)|how (?:much|many) (?:should|do) (?:we|i) order (?:at a time|each time)", (F("demand", "the yearly demand", r"demand|a year|per year|annual\w*|yearly|use", "number"), F("order", "what one order costs", r"(?:order|setup|ordering)(?:ing)? costs?|cost (?:of|per) (?:an )?order\w*|(?:an|each|per) order", "number"),
        F("holding", "what holding one for a year costs", r"hold\w*(?: costs?)?|carry\w*(?: costs?)?|storage|keep\w*", "number")), lot),
    Sum("reorder", "stock", r"re-?order point|safety stock|when (?:should|do) (?:we|i) reorder", (F("daily", "the demand of a day", r"daily demand|demand(?: is| of)?|a day|per day|daily", "number"), F("lead", "the delivery time in days", r"lead ?time|delivery(?: time)?|takes", "number"), F("sd", "how much daily demand varies, as a standard deviation", r"standard deviation(?: of (?:daily )?demand)?|sd|std ?dev|varies by", "number?"),
        F("late", "how much delivery varies", r"lead ?time (?:varies by|deviation|sd)|delivery varies by", "number?"), F("service", "the service level", r"service(?: level)?", "share?")), reorder),
    Sum("newsboy", "purchasing", r"news(?:vendor|boy)|one (?:season|time) (?:order|buy)|left ?over.*season|season.*left ?over", (F("price", "the price", r"price|sells? (?:for|at)", "number"), F("cost", "the cost", r"costs?|buy (?:for|at)", "number"), F("average", "the average demand", r"average(?: demand)?|mean(?: demand)?|demand", "number"), F("sd", "how much demand varies", r"standard deviation|sd|varies by", "number"), F("salvage", "what a leftover brings", r"salvage|left ?overs?|scrap value", "number?")), newsboy),
    Sum("margin", "sales", r"\bmark-?up\b|\bmargin\b", (F("cost", "the cost", r"costs?|buy (?:for|at)|bought", "number"), F("price", "the price", r"price|sells? (?:for|at)|sold", "number")), margin),
    Sum("breakeven", "finance", r"break-?\s?even", (F("fixed", "the fixed cost", r"fixed(?: costs?)?|overhead", "number"), F("price", "the price", r"price|sells? (?:for|at)", "number"), F("cost", "the variable cost of one", r"variable(?: costs?)?|unit cost|costs? (?:us )?to make|cost each", "number")), breakeven),
    Sum("dso", "finance", r"\bdso\b|days sales outstanding", (F("owed", "what customers owe", r"receivables?|owed|outstanding of|unpaid", "number"), F("sales", "the credit sales", r"(?:credit |annual |yearly )?sales(?! outstanding)|revenue", "number"), F("days", "the days", r"over|period of", "number?")), dso),
    Sum("loan", "finance", r"(?:loan|mortgage|lease|credit).*(?:month|payment|year)|monthly payment", (F("amount", "the amount", r"loan(?: of)?|borrow\w*|amount|mortgage(?: of)?", "number"), F("rate", "the yearly rate", r"rate|interest|at|apr", "share"), F("months", "the number of months", r"months?|over", "number")), loan),
    Sum("loss", "security", r"\bale\b|annuali[sz]ed loss|expected loss|loss expectancy", (F("value", "the value of what is at risk", r"asset(?: value)?|value|worth", "number"), F("hit", "the share that one incident destroys", r"exposure(?: factor)?|share lost|destroys|damages", "share"), F("often", "how often it happens in a year", r"aro|times a year|(?:rate of )?occurrence|a year|per year", "number"),
        F("cost", "what the protection costs", r"control costs?|protection costs?|safeguard(?: costs?)?", "number?")), loss),
    Sum("ready", "production", r"\bmtbf\b|\bmttr\b|time between failures", (F("between", "the time between failures", r"mtbf|between failures", "number"), F("repair", "the time to repair", r"mttr|repair\w*", "number")), ready),
    Sum("test", "data", r"base rate|false alarm|false positive|prevalence|sensitivity|specificity", (F("common", "how common it is", r"prevalence|base rate|common|occurs? in|fraud rate", "share"), F("finds", "how many of the real ones it finds", r"sensitivity|recall|finds|catches|detects", "share"), F("clears", "how many of the others it clears", r"specificity|clears", "share")), test),
    Sum("scores", "data", r"\bprecision\b|\brecall\b|\bf1\b", (F("hits", "the true positives", r"true positives?|tp|hits", "number"), F("false", "the false positives", r"false positives?|fp|false alarms?", "number"), F("missed", "the false negatives", r"false negatives?|fn|misse[sd]|misses", "number")), scores),
    Sum("sample", "data", r"sample size|how (?:many|large).*(?:need|test|sample)|how long.*(?:test|experiment)", (F("base", "the rate today", r"baseline|today|now|current\w*|from|converts?", "share"), F("lift", "the difference you want to see", r"lift|improvement|difference|increase|detect|change|points?", "share")), sample),
    Sum("dies", "chips", r"die yield|defect density|murphy|poisson yield|dies per wafer|wafer", (F("density", "the defects per square centimeter", r"defect density|defects? per(?: square)? ?\w*|d0", "number"), F("area", "the area of a die in square centimeters", r"die(?: area| size)?|area", "number"), F("wafer", "the wafer in millimeters", r"wafer(?: diameter)?|diameter", "number?")), dies),
    Sum("stages", "space", r"how many stages|staging|stages", (F("dv", "the speed it has to gain", r"delta-?v|reach|speed|gain", "number"), F("isp", "the specific impulse", r"isp|specific impulse", "number"), F("frame", "the share of each stage that is structure", r"structur\w*(?: share| fraction)?|empty share", "share"), F("payload", "the payload in kilograms", r"payload", "number")), stages),
    Sum("rocket", "space", r"delta-?v|rocket equation|mass ratio", (F("isp", "the specific impulse", r"isp|specific impulse", "number"), F("full", "the full mass", r"full(?: mass)?|wet(?: mass)?|liftoff mass|initial mass", "number"), F("empty", "the empty mass", r"empty(?: mass)?|dry(?: mass)?|burnout mass|final mass", "number")), rocket),
    Sum("thrust", "space", r"\bthrust\b(?! coefficient)", (F("flow", "the mass flow in kilograms a second", r"mass flow|flow|burns", "number"), F("isp", "the specific impulse", r"isp|specific impulse", "number"), F("mass", "the liftoff mass", r"liftoff mass|mass|weighs", "number?")), thrust),
    Sum("orbit", "space", r"\borbit", (F("height", "the height in kilometers", r"at|height|altitude|from|orbit(?: of)?", "number"), F("target", "the height to reach", r"to|raise\w*", "number?")), orbit),
    Sum("wing", "space", r"\bwing\b|aspect ratio|lift coefficient", (F("mass", "the mass", r"mass|weighs", "number"), F("speed", "the speed in meters a second", r"speed|flies at|at", "number"), F("height", "the height in meters", r"height|altitude", "number"), F("area", "the wing area", r"(?:wing )?area", "number"), F("span", "the span", r"(?:wing)?span", "number"), F("drag", "the drag without lift", r"cd0|zero-lift drag", "number?")), wing),
    Sum("flight", "space", r"\bmach\b|dynamic pressure|max-?\s?q\b", (F("speed", "the speed in meters a second", r"speed|flies at|flying at|at", "number"), F("height", "the height in meters", r"height|altitude", "number")), flight),
    Sum("structure", "space", r"margin of safety", (F("allowed", "the stress that the material allows", r"allow\w*|ultimate|strength|yield", "number"), F("stress", "the stress that it sees", r"stress|sees|load(?:ed)?", "number"), F("factor", "the factor of safety", r"factor(?: of safety)?", "number?")), structure),
    Sum("solar", "solar", r"solar|photovoltaic|\bPV\b", (F("size", "the size in kilowatts", r"kw|kilowatts?|size|system(?: of)?|array(?: of)?", "number"), F("sun", "the full sun hours of a day", r"sun hours?|hours of sun|peak sun", "number"), F("price", "the price of a kilowatt hour", r"(?:a|per) kwh|price|electricity|rate", "number"), F("cost", "what it costs", r"costs?|invest\w*", "number?"), F("ratio", "the performance ratio", r"performance ratio", "share?")), solar),
    Sum("enough", "data", r"sequential test|(?:stop|enough|decided?).*(?:test|trial|pilot)|(?:test|trial|pilot).*(?:stop|enough|decided?)", (F("floor", "the rate to beat", r"beat|floor|old|worse|today|baseline|instead of", "share"), F("goal", "the rate you hope for", r"goal|hope\w*|target|new|want", "share")), enough),
)
NUMBER = re.compile(r"(?<![\w.])(-?)[$€£]?\s?(\d+(?:,\d{3})+|\d+)(\.\d+)?\s*(%|percent\b|thousand\b|million\b|k\b|m\b(?!m))?", re.I)
PAIR = re.compile(r"(\d[\d,]*)(?: [a-z]+)?\s*(?:of|out of|from|/)\s*(\d[\d,]*)")
TIMES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6}


def numbers(text):
    """Every number in a text: [(start, end, value, whether it is a percentage)]."""
    out = []
    for m in NUMBER.finditer(text):
        unit = (m[4] or "").lower()
        if unit == "m" and not re.search(r"[$€£]", m[0]):  # Meters, unless it is money.
            unit = ""
        out.append((m.start(), m.end(), float(f"{m[1]}{m[2].replace(',', '')}{m[3] or ''}") * TIMES.get(unit, 1), unit in ("%", "percent")))
    return out


def fill(fields, text):
    """Which number belongs to which input: the nearest one to its words, each number once. Nothing else is guessed."""
    found, near = numbers(text), []
    for f in fields:
        for m in re.finditer(rf"(?<!\w)(?:{f.words})(?!\w)", text, re.I):
            for i, (a, b, *_ ) in enumerate(found):
                if b > m.start() and a < m.end():
                    continue
                gap, cost = (text[m.end():a], 0) if a >= m.end() else (text[b:m.start()], 2)
                if len(gap) <= 28 and not NUMBER.search(gap):
                    near.append((len(gap) + cost + 12 * len(re.findall(r"[,;]|\band\b", gap)), -len(m[0]), f, i))
    out, used = {}, set()
    for _, _, f, i in sorted(near, key=lambda n: n[:2]):
        if f.key not in out and i not in used:
            _, _, value, percent = found[i]
            if f.kind.startswith("share"):
                value = value / 100 if percent or value > 1 else value
                need(0 <= value <= 1, f"{f.name.capitalize()} has to lie between 0% and 100%.")
            out[f.key] = value
            used.add(i)
    return out


def listed(text, words):
    """The row of numbers that follows these words, such as "demand 10, 40, 0, 25"."""
    m = re.search(rf"(?:{words})[^\d-]*((?:-?[$€£]?\d[\d.]*(?:,\d{{3}})*\s*(?:,\s+|,|;|\s|and)*)+)", text, re.I)
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d+(?:,\d{3}(?!\d))*(?:\.\d+)?", m[1])] if m else []


def said_mix(text):
    """Products and limits out of sentences such as "A sedan earns 3,000 and takes 20 press hours and 30 paint hours; at most 80 sell. We have 2,400
    press hours and 2,000 paint hours."""
    number = r"\$?(\d[\d,]*(?:\.\d+)?)"
    real = lambda x: float(x.replace(",", "").rstrip("."))  # noqa: E731
    products, limits = [], {}
    for part in re.split(r"(?<=[^\d])[.;](?:\s|$)|(?<=\d)[.;]\s", text):
        use = lambda s: {name.lower(): real(x) for x, name in re.findall(number + r"\s+([a-z]+)(?:\s+(?:hours?|minutes?))", s, re.I)}  # noqa: E731
        if m := re.search(rf"(?i)(?:an?|the|each|one)\s+([\w-]+)\s+(?:earns|brings|makes)\s+{number}(.*)", part):
            top = re.search(rf"(?i)(?:at most|up to|no more than)\s+{number}(?!\s+\w+\s+(?:hours?|minutes?))", m[3])
            products.append((m[1], real(m[2]), use(m[3]), real(top[1]) if top else None))
        elif m := re.search(rf"(?i)at most\s+{number}\s+(?:can )?(?:be )?s[oe]l", part):
            if products:
                products[-1] = (*products[-1][:3], real(m[1]))
        elif re.search(r"(?i)\bhave\b|there (?:are|is)|available", part):
            limits.update(use(part))
    return (products, limits) if products and limits else None


THREE = re.compile(r"([A-Za-z][\w ’'&/]{1,40}?)[:, ]+(\d+(?:\.\d+)?) ?(?:-|/|to) ?(\d+(?:\.\d+)?) ?(?:-|/|to) ?(\d+(?:\.\d+)?)\b")


def estimate(text):
    """Tasks with three numbers each: the good case, the likely one and the bad one. What goes wrong in one often goes wrong in the next, so they aren't added up as if they were independent."""
    unit = re.search(r"(?i)\b(day|week|hour|month)s?\b", text)
    tasks = [(m[1].strip(), *(float(m[i]) for i in (2, 3, 4))) for m in THREE.finditer(re.sub(r"(?i)^.*?\bestimat\w*\b[^:]*:", "", text))]
    if not unit or not re.search(r"(?i)\bestimat|how long|\bpert\b", text) or len(tasks) < 2 or any(not a <= b <= c for _, a, b, c in tasks):
        return None
    mean = [.3 * a + .4 * b + .3 * c for _, a, b, c in tasks]  # Swanson's rule: the good and the bad case happen about one time in ten each.
    sds = [sqrt(.3 * (a - m) ** 2 + .4 * (b - m) ** 2 + .3 * (c - m) ** 2) for (_, a, b, c), m in zip(tasks, mean)]
    sd = sqrt(sum(s * s for s in sds) / 2 + sum(sds) ** 2 / 2)  # Half of what delays one delays all.
    likely, whole = sum(b for _, _, b, _ in tasks), sum(mean)
    promise = whole + .8416 * sd
    late = 1 - NORMAL.cdf((likely - whole) / sd) if sd else 0
    word = lambda x: f"{num(x, 0 if x >= 10 else 1)} {unit[1].lower()}{'' if round(x, 1) == 1 else 's'}"  # noqa: E731
    risky = max(zip(sds, tasks))[1][0]
    return f"Promise {word(promise)}, and expect {word(whole)}.", [*[(name, word(m)) for (name, *_), m in zip(tasks, mean)], ("The likely numbers alone", f"{word(likely)}, and you would be late {round(10 * late)} times out of 10"),
            ("Do first", f"{risky[0].upper()}{risky[1:]}, since nobody knows less about any other")], "Your low and high numbers count as what happens one time in ten each, and half of what delays one task delays the others. Both are assumptions, so hold them against your last five projects. The promise is kept four times out of five."


def special(text):
    if done := estimate(text):
        return "estimate", "manager", done
    """Calculations that take a row of numbers or pairs instead of a few named ones."""
    if re.search(r"(?i)control (?:chart|limits?)|in control|is (?:it|this|the process) stable", text) and len(row := listed(text, r"values?|data|measure\w*|readings?|limits?|for|:")) >= 4:
        return "chart", "production", chart(row)
    if re.search(r"(?i)\bnpv\b|net present|\birr\b|internal rate|worth investing", text) and len(row := listed(text, r"cash ?flows?|returns?|brings?|comes? back")) >= 1:
        got = fill((F("rate", "the rate", r"rate|discount\w*|at|cost of capital|interest", "share"), F("paid", "what you pay today", r"invest\w*|pay\w*|costs?|outlay|today", "number")), text)
        flows = row if row[0] < 0 else [-got["paid"], *row] if "paid" in got else None
        if not flows or "rate" not in got:
            raise Missing(" and ".join(n for n, k in (("the yearly rate", "rate"), ("what you pay today", "paid")) if k not in got and not (k == "paid" and flows)))
        return "worth", "finance", worth(got["rate"], flows)
    if re.search(r"(?i)(?:order|buy|lot|production) plan|when (?:should|do) (?:we|i) order|lot.siz", text) and len(row := listed(text, r"demand\w*|needs?|we need")) >= 3:
        got = fill((F("order", "what one order costs", r"(?:an?|each|per|one) order(?: costs?)?|order(?:ing)? costs?|setup", "number"), F("holding", "what holding one for a period costs", r"hold\w*(?: costs?)?|keep\w*|stor\w+|carry\w*", "number")), text)
        if len(got) < 2:
            raise Missing(" and ".join(n for n, k in (("what one order costs", "order"), ("what holding one for a period costs", "holding")) if k not in got))
        return "plan", "purchasing", plan(tuple(row), got["order"], got["holding"])
    if re.search(r"(?i)(?:product )?mix\b|most profit\w*|which (?:models?|products?|cars?) .*(?:make|build)|how many of each", text) and (found := said_mix(text)):
        return "mix", "production", mix(*found)
    jobs = re.findall(r"(?i)(\d+(?:\.\d+)?)\s*(?:hours?|h)\b[^\d;]{0,20}?due\s*(?:in|after|at|by)?\s*(\d+(?:\.\d+)?)", text)
    if len(jobs) >= 2:
        return "first", "production", first([(float(a), float(b)) for a, b in jobs])
    pairs = [(int(a.replace(",", "")), int(b.replace(",", ""))) for a, b in PAIR.findall(text)]
    if len(pairs) == 2 and re.search(r"(?i)a/b|better|worse|differen|significan|luck|chance|convert|compare", text):
        return "compare", "data", compare(*pairs[0], *pairs[1])
    return None


def answer(text):
    """What a question with numbers comes to: which colleague, what is said, the steps, and the formula with what it takes for granted. None if
    it isn't one of these, or has no number in it."""
    text = " ".join(str(text)[:4000].split())
    if done := chance.answer(text) or books.answer(text) or circuits.answer(text) or everyday.answer(text):
        return done
    if not numbers(text) or re.search(r"(?i)\bwhat (?:does|do|is) .*\bmeans?\b|\bmeaning of\b", text):  # What a number means is no sum.
        return None
    try:
        if done := special(text):
            name, room, (say, rows, how) = done
            return {"id": name, "room": room, "say": say, "rows": rows, "how": how}
        for s in SUMS:
            if not re.search(s.asks, text, re.I):
                continue
            given = fill(s.fields, text)
            if s.id == "lot" and (rate := re.search(r"(?i)(?:hold|carry|keep|stor)\w*[^.;]{0,30}?(\d+(?:\.\d+)?) ?(?:%|percent)", text)):  # A share of the price, not an amount.
                if not (each := re.search(r"(?i)[$€£]?(\d[\d,]*(?:\.\d+)?) ?(?:dollars?|euros?|pounds?|[$€£])? ?(?:each|apiece|a piece|per piece|per unit|a unit)\b|\b(?:price|of|costs?) (?:is |of )?[$€£]?(\d[\d,]*(?:\.\d+)?)\b(?! ?(?:%|percent|per order|an order|a year))(?=[^%]*$)", text)):
                    raise Missing("what one piece costs, since holding is a share of it")
                given["holding"] = float(rate[1]) / 100 * float((each[1] or each[2]).replace(",", ""))
            if s.id == "capability" and "high" not in given and (span := re.search(r"(?i)(?:limits?|tolerance|spec\w*)[^\d-]{0,30}(-?\d+(?:\.\d+)?)\s*(?:and|to|-|–)\s*(-?\d+(?:\.\d+)?)", text)):
                given.update(zip(("low", "high"), sorted(map(float, span.groups()))))
            if s.id == "enough" and (pair := PAIR.search(text)):
                given = {**fill(s.fields, text.replace(pair[0], " ")), "good": int(pair[1].replace(",", "")), "n": int(pair[2].replace(",", ""))}
            elif s.id == "enough":
                raise Missing("how many went well, and out of how many")
            if s.id == "loan" and "months" in given and re.search(r"(?i)\d\s*years?", text):
                given["months"] *= 12
            missing = [f.name for f in s.fields if f.key not in given and not f.kind.endswith("?")]
            if missing:
                if not given or len(numbers(text)) > len(given) + 1:  # There is more in the question than this sum has room for, so it is another one.
                    continue
                raise Missing(", ".join(missing[:-1]) + (" and " if len(missing) > 1 else "") + missing[-1])
            say, rows, how = s.work(**given)
            return {"id": s.id, "room": s.room, "say": say, "rows": rows, "how": how}
    except Missing as error:
        room = next((s.room for s in SUMS if re.search(s.asks, text, re.I)), "finance")
        return {"id": None, "room": room, "say": f"I can work that out. I still need {error}.", "rows": [], "how": ""}
    except (ValueError, OverflowError, ZeroDivisionError) as error:
        room = next((s.room for s in SUMS if re.search(s.asks, text, re.I)), "finance")
        return {"id": None, "room": room, "say": str(error) if isinstance(error, ValueError) and str(error)[-1:] == "." else "These numbers don’t fit together. Check them once more.", "rows": [], "how": ""}
    return None


# A calculation that a model wrote down. It never works it out itself.

DOES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
CALLS = {"sqrt": sqrt, "ln": log, "exp": exp, "min": min, "max": max}
WRITE = ("Write down the one calculation that answers the question, and don't work it out. Use only numbers from the question or fixed constants, with + - * / ** ( ) sqrt() ln() exp() min() max(). "
         "Convert units inside it, such as * 60 for hours to minutes. If no calculation is needed, write none.")
SHAPE = {"type": "object", "properties": {"what": {"type": "string"}, "calculation": {"type": "string"}}, "required": ["what", "calculation"]}


def work_out(written):
    """The value of a written calculation, or None. Only arithmetic is possible in it."""
    written = str(written).split("=")[0].replace(",", "").replace("$", "").replace("^", "**").replace("\u00d7", "*").strip()
    if len(written) > 200 or len(re.findall(r"\d+(?:\.\d+)?", written)) < 2:
        return None

    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in DOES:
            a, b = value(node.left), value(node.right)
            need(not isinstance(node.op, ast.Pow) or abs(b) <= 100 and abs(a) <= 1e6, "Too large.")
            return DOES[type(node.op)](a, b)
        if isinstance(node, ast.UnaryOp) and type(node.op) in DOES:
            return DOES[type(node.op)](value(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CALLS and not node.keywords:
            return CALLS[node.func.id](*map(value, node.args))
        raise ValueError("Only arithmetic.")
    try:
        out = value(ast.parse(written, mode="eval").body)
        return float(out) if abs(out) < 1e15 else None
    except (ValueError, SyntaxError, TypeError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return None


def by_model(text, ask):
    """`ask(system, text, shape)` gives a model's answer as text. Says what was worked out, or nothing."""
    if len(numbers(text)) < 2:
        return ""
    try:
        said = json.loads(ask(WRITE, text[:1500], SHAPE))
        value = work_out(said["calculation"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return "" if value is None else f"Worked out by code from a calculation that you wrote down, so check that it is the right one: {str(said['what'])[:100]}: {said['calculation']} = {num(value, 4)}"
