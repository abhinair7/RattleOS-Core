"""The arithmetic of a circuit board, worked out exactly: how wide a track has to be, what impedance it has, which parts a supply needs, how hot
it gets. No model takes part. Values are read with their units, and what is missing is asked for. What is taken for granted is said.

tests/test_circuits.py checks each against a second way of working it out or against published figures.
"""

from math import ceil, exp, floor, log, log10, pi, sqrt, tanh
import re

C, COPPER, OZ, MIL = 299_792_458.0, 1.72e-8, 34.8e-6, 25.4e-6  # Speed of light, resistance of copper, one ounce of it in meters, a thousandth of an inch.
SCALE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "c": 1e-2, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "": 1.0}
UNITS = (  # In this order: what is written, what it is, and what one of it comes to.
    (r"(?:°|deg(?:rees?)? ?)C ?(?:/|per) ?W", "heat", None), (r"(?:°|deg(?:rees?)? ?)C\b|degrees\b|°|K(?= rise)", "deg", None), (r"([mu]?)A ?h\b", "charge", None), (r"([pnuµμmkMG]?)Hz\b", "hertz", None), (r"([pnuµμm]?)F\b", "farad", None),
    (r"([pnuµμm]?)H\b", "henry", None), (r"([mu]?)A\b|(?:amps?|amperes?)\b", "ampere", None), (r"([mk]?)V\b|volts?\b", "volt", None), (r"([mk]?)W\b|watts?\b", "watt", None), (r"([kKM]?)(?:Ω|[Oo]hms?\b)|([kKM])\b(?!Hz)", "ohm", None),
    (r"([pnuµμm]?)s\b", "second", None), (r"mils?\b|thou\b", "meter", MIL), (r"inch(?:es)?\b|in\b(?= long)", "meter", .0254), (r"([uµμmc]?)m\b", "meter", None), (r"oz\b|ounces?\b", "ounce", None), (r"%", "percent", None),
)
ALL = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?) ?(?:-(?=[a-zA-Z]))?(" + "|".join(f"(?:{re.sub(r'(?<![?])[(](?![?])', '(?:', w)})" for w, *_ in UNITS) + ")")
E24 = (1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1)


class Lacks(ValueError):
    pass


class Said:
    """The quantities of a question, each with its unit and its place."""

    def __init__(self, text):
        self.text, self.found = text, []
        for m in ALL.finditer(text):
            for written, kind, one in UNITS:
                if u := re.fullmatch(written, m[2]):
                    letter = next((g for g in u.groups() if g), "") if u.groups() else ""
                    self.found.append((m.start(), m.end(), float(m[1]) * (one or SCALE[letter]), kind))
                    break

    def take(self, kind, words="", name=None, other=None):
        """The quantity of this kind that stands nearest to these words, and only once. `name` is what is asked for if it is missing."""
        ours = [f for f in self.found if f[3] == kind]
        if words and ours:
            near = []
            for m in re.finditer(words, self.text, re.I):
                for f in ours:
                    gap = self.text[m.end():f[0]] if f[0] >= m.end() else self.text[f[1]:m.start()]
                    if len(gap) <= 22 and not ALL.search(gap) and not re.search(r"[,;]| and ", gap):
                        near.append((len(gap) + (2 if f[0] < m.start() else 0), f))
            ours = [min(near)[1]] if near else [] if other is not None or len(ours) != 1 else ours
        if not ours:
            if name and other is None:
                raise Lacks(name)
            return other
        self.found.remove(ours[0])
        return ours[0][2]


def steps_down(q):
    """The higher and the lower of the two voltages, however they were named."""
    if sum(f[3] == "volt" for f in q.found) < 2:
        raise Lacks("the voltage that comes in and the one that goes out")
    a, b = q.take("volt"), q.take("volt")
    return max(a, b), min(a, b)


def show(x, unit, digits=3):
    """A value as it is written on a drawing: 4.7 kΩ, 100 nF."""
    if not x:
        return f"0 {unit}"
    power = max(-4, min(3, floor(log10(abs(x)) / 3 + 1e-9)))
    value = float(f"{x / 1000 ** power:.{digits}g}")
    if abs(value) >= 1000 and power < 3:
        value, power = value / 1000, power + 1
    return f"{value:g} {({-4: 'p', -3: 'n', -2: 'µ', -1: 'm', 0: '', 1: 'k', 2: 'M', 3: 'G'})[power]}{unit}"


def length(x):
    return f"{x * 1000:.3g} mm ({x / MIL:.3g} mil)"


def standard(x, up=False):
    """The next value that can be bought: the nearest one, or the next one up."""
    ten = 10 ** floor(log10(x))
    row = [v * ten for v in (*E24, 10.0)]
    return next(v for v in row if v >= x * (1 - 1e-9)) if up else min(row, key=lambda v: abs(log(v / x)))


# Tracks

def width(amps, rise, thick, inner=False):
    """IPC-2221: the current that a cross-section carries at a rise in temperature, solved for the width."""
    area = (amps / ((.024 if inner else .048) * rise ** .44)) ** (1 / .725)  # In square mils.
    return area * MIL * MIL / thick


def carries(area, rise, inner=False):
    return (.024 if inner else .048) * rise ** .44 * (area / MIL ** 2) ** .725


def microstrip(w, h, er):
    """Impedance of a track above its ground, and the dielectric constant that it sees. After Hammerstad, for thin copper."""
    r = w / h
    see = (er + 1) / 2 + (er - 1) / 2 * ((1 + 12 / r) ** -.5 + (.04 * (1 - r) ** 2 if r < 1 else 0))
    return (60 / sqrt(see) * log(8 / r + r / 4) if r <= 1 else 120 * pi / (sqrt(see) * (r + 1.393 + .667 * log(r + 1.444)))), see


def mean(a, b):
    while abs(a - b) > 1e-15 * a:
        a, b = (a + b) / 2, sqrt(a * b)
    return a


def stripline(w, b, er):
    """Impedance of a track in the middle between two grounds that stand `b` apart. Exact for thin copper."""
    k = tanh(pi * w / (2 * b))
    return 30 * pi / sqrt(er) * mean(1, sqrt(1 - k * k)) / mean(1, k), er


def halve(f, goal, low, high):
    for _ in range(200):
        half = sqrt(low * high)
        low, high = (half, high) if f(half) > goal else (low, half)
    return low


def track(q, t):
    amps, rise = q.take("ampere", name="the current"), q.take("deg", r"rise|hotter|warmer|increase", other=0) or q.take("deg", other=10.0)
    ounces, inner = q.take("ounce", other=1.0), bool(re.search(r"\binner|internal|inside", t))
    w, long = width(amps, rise, ounces * OZ, inner), q.take("meter", r"long|length|over", other=0)
    rows = [("Current", show(amps, "A")), ("Warmer by", f"{rise:g} °C"), ("Copper", f"{ounces:g} oz, {'inside' if inner else 'outside'}")]
    if long:
        drop = COPPER * long / (w * ounces * OZ) * amps
        rows += [("Lost on the way", f"{show(drop, 'V')}, {show(drop * amps, 'W')}")]
    has = q.take("meter", r"trace|track|wide|width", other=0)
    return (f"No, it has to be at least {length(w)} wide." if 0 < has < w else f"Yes. {length(w)} would be enough." if has else f"Make it at least {length(w)} wide."), rows, "IPC-2221, which is careful for tracks near a plane. " + ("" if re.search(r"\binner|internal|outer|external|outside|inside", t) else "I took an outer layer; inside it has to be about 2.6 times as wide.")


def via(q, t):
    hole, plate = q.take("meter", r"hole|drill|via|diameter", other=.3e-3), q.take("meter", r"plat\w*|wall|barrel", other=25e-6)
    rise, amps = q.take("deg", other=10.0), q.take("ampere", other=0)
    one = carries(pi * (hole + plate) * plate, rise, True)
    say = f"Use {ceil(amps / one - 1e-9)} vias." if amps else f"One via carries about {show(one, 'A', 2)}."
    return say, [("Hole", length(hole)), ("Copper on the wall", show(plate, "m")), ("Warmer by", f"{rise:g} °C"), *([("One carries", show(one, "A", 2))] if amps else [])], "IPC-2221 for copper inside the board, with the ring of the wall as the cross-section. It leaves a margin."


def impedance(q, t):
    m = re.search(r"(?i)(?:\ber\b|dielectric constant|εr|\bdk\b|permittivity)(?: of| is|=|:)? ?(\d+(?:\.\d+)?)", t)
    er, strip, pair = float(m[1]) if m else 4.3, bool(re.search(r"(?i)stripline|between (?:two )?planes|\binner|internal", t)), bool(re.search(r"(?i)differential|\bpair\b|usb|ethernet|\bhdmi|\blvds|\bpcie", t))
    ohms, gap = q.take("ohm", other=0), q.take("meter", r"spac\w*|gap|apart|between them", other=0) if pair else 0
    h = q.take("meter", r"above|height|dielectric|prepreg|thick\w*|plane|core|substrate|apart|between", "the distance to the ground plane")
    w = q.take("meter", r"wide|width|trace|track", other=0)
    form = (lambda x: stripline(x, h, er)) if strip else (lambda x: microstrip(x, h, er))
    alone = lambda x: form(x)[0]  # noqa: E731
    both = lambda x: 2 * form(x)[0] * (1 - (.347 * exp(-2.9 * gap / h) if strip else .48 * exp(-.96 * gap / h)))  # noqa: E731
    z = both if pair else alone
    if pair and not gap:
        raise Lacks("the gap between the two tracks")
    if not w and not ohms:
        raise Lacks("the width of the track, or the impedance that you want")
    how = f"{'Exact for thin copper in the middle between two planes' if strip else 'After Hammerstad, for thin copper'}, with a dielectric constant of {er:g}{'' if m else ', which I took for FR-4'}." + (" The coupling of the pair is an approximation, good to a few percent." if pair else " Good to about 2%.") + " Let the board house confirm it with their layers."
    if not w:
        if not z(h * .02) > ohms > z(h * 20):
            raise ValueError("That can’t be reached with this distance to the plane.")
        w = halve(z, ohms, h * .02, h * 20)
        return f"Make {'each track' if pair else 'it'} {length(w)} wide.", [("Goal", show(ohms, "Ω")), ("Distance to the plane", length(h)), *([("Gap", length(gap))] if gap else [])], how
    see = form(w)[1]
    return f"It has {z(w):.1f} Ω.", [("Width", length(w)), ("Distance to the plane", length(h)), *([("Gap", length(gap)), ("One alone", f"{alone(w):.1f} Ω")] if gap else []), ("Signal needs", f"{sqrt(see) / C * 1e12 * .01:.0f} ps for a centimeter")], how


def edge(q, t):
    rise = q.take("second", name="the rise time of the signal")
    m = re.search(r"(?i)(?:dielectric constant|εr|\ber\b)(?: of| is|=)? ?(\d+(?:\.\d+)?)", t)
    see = microstrip(1, .5, float(m[1]) if m else 4.3)[1]
    far = rise * C / sqrt(see)
    return f"From {length(far / 6)} on, treat it as a line: match its impedance and end it.", [("The edge is spread over", length(far)), ("It holds frequencies up to about", show(.35 / rise, "Hz"))], "A sixth of the way that the signal travels while it rises. For a track on the outside of FR-4."


# Parts and supplies

def led(q, t):
    volts, drop = steps_down(q) if sum(f[3] == "volt" for f in q.found) > 1 else (q.take("volt", name="the supply voltage"), 2.0)
    amps = q.take("ampere", other=.010)
    if volts <= drop:
        raise ValueError("The supply has to be above the voltage of the light.")
    r = standard((volts - drop) / amps, True)
    now = (volts - drop) / r
    return f"{show(r, 'Ω')}.", [("Current then", show(now, "A")), ("Heat in the resistor", show(now * now * r, "W"))], f"The rest of the voltage over the current, and the next value up that you can buy. The light takes {drop:g} V here."


def divider(q, t):
    volts, out = steps_down(q)
    low = q.take("ohm", other=10_000.0)
    high = standard(low * (volts / out - 1))
    real = volts * low / (low + high)
    return f"{show(high, 'Ω')} on top and {show(low, 'Ω')} below.", [("It gives", f"{real:.4g} V"), ("Off by", f"{abs(real / out - 1) * 100:.2g}%"), ("It takes all the time", show(volts / (low + high), "A"))], "With values that you can buy. What you connect to it pulls the voltage down, so it should take less than a hundredth of that current."


def filter_(q, t):
    r, c, l_, f = q.take("ohm", other=0), q.take("farad", other=0), q.take("henry", other=0), q.take("hertz", other=0)
    if l_ and c:
        return f"It rings at {show(1 / (2 * pi * sqrt(l_ * c)), 'Hz')}.", [("Its impedance", show(sqrt(l_ / c), "Ω"))], "One over two pi times the root of L times C."
    if r and c:
        return f"{show(1 / (2 * pi * r * c), 'Hz')}.", [("Time constant", show(r * c, "s")), ("Settled to 1% after", show(r * c * log(100), "s"))], "One over two pi times R times C. There the signal is down to 71%."
    if f and (r or c):
        x = 1 / (2 * pi * f * (r or c))
        return f"Take {show(standard(x), 'F' if r else 'Ω')}.", [("Exactly", show(x, "F" if r else "Ω"))], "One over two pi times the frequency and the other part."
    raise Lacks("two of these: the resistor, the capacitor, the frequency")


def buck(q, t):
    into, out = steps_down(q)
    amps, f = q.take("ampere", name="the output current"), q.take("hertz", name="the switching frequency")
    share, wave = out / into, .3 * amps
    coil = (into - out) * share / (f * wave)
    cap = wave / (8 * f * .01 * out)
    return f"{show(standard(coil), 'H')} and at least {show(cap, 'F')}.", [("Duty cycle", f"{share * 100:.1f}%"), ("Peak in the coil", show(amps + wave / 2, "A")), ("Coil, exactly", show(coil, "H")), ("The input capacitor carries", f"{show(amps * sqrt(share * (1 - share)), 'A')} of ripple")], \
        "The coil’s current may swing by 30%, and the output by 1%. Ceramic capacitors lose up to half of their value under voltage, so take two to three times as much, and a coil that saturates above the peak."


def linear(q, t):
    heat = q.take("heat", other=0)
    into, out = steps_down(q)
    amps, air = q.take("ampere", name="the current"), q.take("deg", other=25.0)
    lost = (into - out) * amps
    say = f"It turns {show(lost, 'W')} into heat" + (f" and gets {air + lost * heat:.0f} °C hot." if heat else ".")
    return say, [("Of the power, useful", f"{out / into * 100:.0f}%"), *([("Air around it", f"{air:g} °C")] if heat else [])], ("Most chips end at 125 °C, and you want to stay well below. " if heat else "Tell me its thermal resistance in °C/W, and I say how hot it gets. ") + ("A switching regulator would waste far less." if lost > .7 else "")


def pullup(q, t):
    volts, bus = q.take("volt", other=3.3), q.take("farad", name="the capacitance of the bus")
    speed = q.take("hertz", other=100e3 if "standard" in t else 400e3)
    rise, sink = (1000e-9, .003) if speed <= 100e3 else (300e-9, .003) if speed <= 400e3 else (120e-9, .020)
    low, high = (volts - .4) / sink, rise / (log(.7 / .3) * bus)
    if low > high:
        return "No resistor fits. The bus is too long for this speed.", [("Smallest allowed", show(low, "Ω")), ("Largest that is fast enough", show(high, "Ω"))], "Shorten it, slow it down, or split it with a buffer."
    return f"{show(standard(sqrt(low * high)), 'Ω')}.", [("Smallest allowed", show(low, "Ω")), ("Largest that is fast enough", show(high, "Ω"))], f"At {show(speed, 'Hz')} and {volts:g} V. Below, the chips can’t pull it down. Above, it rises too slowly."


def crystal(q, t):
    load, stray = q.take("farad", r"load|crystal|\bcl\b", "the load capacitance of the crystal"), q.take("farad", r"stray|parasitic|board|pins?", other=5e-12)
    if load <= stray:
        raise ValueError("The load has to be above what the board has already.")
    return f"Two of {show(standard(2 * (load - stray)), 'F')}.", [("Exactly", show(2 * (load - stray), "F")), ("Board and pins", show(stray, "F"))], "Twice the load less what the board and the pins bring. " + ("Without a figure I took 5 pF for those." if "stray" not in t else "")


def battery(q, t):
    charge, amps = q.take("charge", name="the capacity of the battery"), q.take("ampere", name="the average current")
    hours = charge * .8 / amps
    return f"About {f'{hours:.0f} hours' if hours < 72 else f'{hours / 24:.0f} days' if hours < 24 * 730 else f'{hours / 8766:.1f} years'}.", [("On paper", f"{charge / amps:,.0f} hours")], "With 80% of what is printed on it, since cold, age and the last bit cost the rest."


SUMS = (
    ("via", r"\bvias?\b.*(?:current|carry|amps?|(?-i:\bA\b)|many)|(?:current|carry|many).*\bvias?\b", via),
    ("impedance", r"impedance|microstrip|stripline|\b(?:50|75|90|100|120) ?(?:ohms?|Ω).*(?:trace|track|pair|line)|(?:trace|track|pair).*\b(?:50|75|90|100|120) ?(?:ohms?|Ω)", impedance),
    ("edge", r"rise time|(?:trace|track).*(?:transmission line|too long|critical length|terminat)", edge),
    ("track", r"(?:trace|track|copper).*(?:wide|width|current|carry|amps?|(?-i:\bA\b))|(?:wide|width|\d ?(?:amps?|(?-i:A))\b).*(?:trace|track)", track),
    ("led", r"\bleds?\b.*(?:resistor|ohm|limit|series)|(?:resistor|limit).*\bleds?\b", led),
    ("crystal", r"crystal|load cap", crystal), ("pullup", r"pull-?\s?ups?|\bi2c\b|\bi²c\b", pullup),
    ("buck", r"\bbuck\b|step.?down|switching regulator", buck), ("linear", r"\bldo\b|linear regulator", linear),
    ("divider", r"voltage divider|divid\w+ .*\bV\b|resistor divider", divider), ("battery", r"^(?!.*\b(?:how (?:big|large)|what size|which)\b).*batter\w+.*(?:last|life|long|run)|(?:last|long|run).*batter", battery),
    ("filter", r"cut-?\s?off|low.?pass|high.?pass|\brc\b|\blc\b|resonan|time constant|corner frequency", filter_),
)


def answer(text):
    """What a question about a board comes to, in the form of reckon, or None if it isn't one."""
    text = " ".join(str(text).split())
    if len(text) > 1000 or not re.search(r"\d", text):
        return None
    for id_, asks, work in SUMS:
        if re.search(asks, text, re.I):
            q = Said(text)
            if not q.found:
                return None
            try:
                say, rows, how = work(q, text)
            except Lacks as error:
                return {"id": None, "room": "production", "say": f"I can work that out. I still need {error}.", "rows": [], "how": ""}
            except (ValueError, OverflowError, ZeroDivisionError) as error:
                return {"id": None, "room": "production", "say": str(error) if str(error)[-1:] == "." else "These values don’t fit together. Check them once more.", "rows": [], "how": ""}
            if left := [text[a:b] for a, b, *_ in q.found]:  # Better to ask than to pass over something that was said.
                how += f" I didn’t use {', '.join(left)}. If it matters, say what it belongs to."
            return {"id": id_, "room": "production", "say": say, "rows": rows, "how": how.strip()}
    return None
