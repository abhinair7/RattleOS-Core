"""The words that an expert would say. Everybody has the same tools, and the exact term is what changes the result.

Each layer names a weakness that anybody can see, the terms that fix it, and how to tell that it is fixed. A plan is worked through one layer at a
time, with before and after next to each other, so each change can be judged alone and nothing that already works is built anew.
"""

import re

LAYERS = {  # Kind: (words that give it away, ((what is weak, the exact terms, done when), ...) with what matters most first)
    "market": (r"bloomberg|trading|market data|stock (?:price|market)s?|tickers?|order book|quant\w*|portfolio|crypto|backtest\w*", (
        ("The past looks better than it was", "point-in-time data, look-ahead bias, survivorship bias, walk-forward validation", "A test on shuffled dates earns nothing."),
        ("A strategy earns on paper only", "transaction costs, slippage, market impact, deflated Sharpe ratio", "The profit is shown after costs, with the number of tries that it took."),
        ("A price is missing and nobody notices", "sequence numbers, gap detection, snapshot and replay", "Dropping one message on purpose brings up a warning and a repair."),
        ("Sums are off by a cent", "integer ticks, fixed-point arithmetic, explicit rounding mode", "A million random trades add up to exactly zero."))),
    "scene": (r"3-?d|scene|game|flight|render\w*|simulat\w*|animation|virtual (?:tour|world)|three\.?js|webgl|unreal|unity|visuali[sz]ation of a (?:city|building|plant)", (
        ("Light comes from nowhere", "HDRI environment map, image-based lighting, physically based sun and sky", "A chrome ball in the scene shows the sky around it."),
        ("Everything looks like plastic", "physically based materials: albedo, roughness and metalness maps, normal maps, texel density", "Stone, metal and wood differ with the color taken away."),
        ("Things seem to float", "soft shadows, contact shadows, ambient occlusion", "Every object is darker where it touches the ground."),
        ("Water looks painted", "water shader, planar reflection, Fresnel effect, scrolling normal maps", "Water is clear when looked at from above and mirrors at a flat angle."),
        ("The air is empty", "volumetric light, height fog, GPU particles", "Far things are paler than near ones."),
        ("Light stops where it lands", "global illumination, light probes, path tracing for still pictures", "A red wall tints the white floor beside it."),
        ("It looks like a computer made it", "ACES tone mapping, exposure, color grading, restrained bloom", "Bright spots keep their color and don't turn white."),
        ("It stutters", "level of detail, instancing, frustum culling, texture compression", "16 ms a frame on the weakest computer that has to run it."))),
    "numbers": (r"dashboard|terminal|report\w*|monitor\w*|kpis?|metrics|analytics|charts?|statistics|control (?:room|center)|tables?", (
        ("An old number looks new", "as-of timestamp, staleness threshold, data lineage", "With the source switched off, the number turns gray and says since when."),
        ("Numbers are hard to compare", "tabular figures, right alignment, the same number of decimals, units in the heading", "The decimal points of a column stand on one line."),
        ("You can't see what is unusual", "baseline comparison, small multiples, sparklines, sort by deviation", "Somebody new points to the problem within five seconds."),
        ("It stutters while data comes in", "backpressure, conflation, requestAnimationFrame batching, list virtualization", "A thousand changes a second, and every frame within 16 ms."),
        ("It warns too often", "hysteresis, debouncing, alert deduplication, acknowledged state", "A value that swings around its limit warns once."),
        ("Everything needs the mouse", "command palette, keyboard-first navigation, roving tabindex", "The five most frequent things work with the mouse unplugged."))),
    "page": (r"web ?sites?|web ?pages?|landing|home ?page|pages?|store|shop|portal|blog|portfolio site|saas|startup|app\b|marketplace", (
        ("Everything is equally loud", "visual hierarchy, modular type scale, one primary action per screen", "With the page blurred, the one thing to press still stands out."),
        ("The distances look random", "8-point spacing grid, proximity, line length of 45 to 75 characters", "Every distance is a step of one scale."),
        ("It looks like every other page", "one typeface with character set large, one accent color in OKLCH, real photos and real numbers", "Somebody can tell whose page it is with the logo covered."),
        ("It jumps while it loads", "reserved image dimensions, font size-adjust, cumulative layout shift under 0.1, largest contentful paint under 2.5 s", "Nothing moves after the first second on a slow phone."),
        ("It falls apart on a phone", "mobile first, container queries, fluid type with clamp(), 44-pixel touch targets", "At 360 pixels nothing scrolls sideways."),
        ("Some people can't use it", "semantic HTML, visible focus, contrast of 4.5 to 1, reduced motion, labels for screen readers", "The whole way through works with the keyboard alone."),
        ("It doesn't answer when pressed", "hover, active, disabled, empty and error states, optimistic updates", "Every press shows something within 100 ms."))),
    "service": (r"apps?|application|software|system|platform|saas|api|backend|server|marketplace|portal|tool|product|checkout|payments?|booking|website that|terminal", (
        ("Pressing twice does it twice", "idempotency keys, unique constraints, one transaction", "The same request sent ten times at once changes one thing."),
        ("One customer sees another's data", "row-level security, tenant isolation, server-side authorization on every request", "Changing the number in the address gives nothing."),
        ("One slow part stops everything", "timeouts, exponential backoff with jitter, circuit breaker, graceful degradation", "With that part switched off, the rest works."),
        ("It gets slow with many records", "indexes for the filter and the order, keyset pagination, no N+1 queries, EXPLAIN ANALYZE", "A million rows, and 95 of 100 answers within 200 ms."),
        ("Nobody knows why it broke", "structured logs with a request ID, distributed tracing, p95 latency", "One ID leads from what the customer saw to the line that failed."),
        ("Every update is a gamble", "expand-and-contract migrations, feature flags, canary release, one-step rollback", "Yesterday's version is back within a minute."),
        ("Mistakes come back", "property-based tests, contract tests, a regression test for each fixed bug", "Undoing a fix makes a test fail."))),
    "model": (r"\bai\b|chat\w*|assistant|agents?|summar\w+|language model|llm|rag|answers? questions|copilot", (
        ("It sounds right and isn't", "retrieval with citations, grounding check, abstention", "Asked about something that isn't there, it says so."),
        ("Nobody knows whether a change helped", "held-out evaluation set, paired comparison, confidence interval", "Each version has a score on the same cases, with how sure it is."),
        ("It obeys a sentence in a document", "prompt injection, tool allowlist, least privilege, human approval for writes", "A document that says to delete everything changes nothing."),
        ("It finds the wrong passage", "hybrid search with BM25 and embeddings, reranking, recall at 10", "The right passage is among the first ten in 95 of 100 questions."),
        ("Its answers break the program", "structured output, JSON schema, constrained decoding, validation", "A thousand answers in a row can be read by code."),
        ("It is slow and expensive", "prompt caching, streaming, routing easy questions to a small model, time to first token", "The first word comes within a second, and each answer shows its cost."))),
    "forecast": (r"predict\w*|forecast\w*|churn|scoring|machine learning|classif\w+|anomal\w+|fraud", (
        ("It knows things it couldn't know yet", "target leakage, time-based split, embargo", "Training on data up to a day and testing after it gives the same score."),
        ("It is no better than guessing", "naive seasonal baseline, gradient boosting, skill score", "It beats last year's number by more than chance."),
        ("Its 80% isn't 80%", "calibration, reliability diagram, conformal prediction intervals", "Of the cases at 80%, about 80 of 100 happen."),
        ("The wrong mistakes are made", "cost-weighted threshold, precision and recall, expected value", "The limit follows from what each kind of mistake costs."),
        ("It gets worse unnoticed", "data drift, population stability index, champion and challenger", "Changed data brings a warning before the score falls."))),
    "data": (r"pipeline|etl|data ?(?:base|warehouse|lake)|import|sync\w*|integrat\w+|spreadsheet|migrat\w+", (
        ("Running it twice counts twice", "idempotent load, natural key, upsert", "The second run changes nothing."),
        ("Late records are lost", "watermark, late-arriving data, backfill", "A record that comes three days late lands on its own day."),
        ("A changed column breaks it silently", "schema contract, data quality assertions, quarantine table", "A renamed column stops the load and says which one."),
        ("Nobody can say where a number is from", "column-level lineage, slowly changing dimensions, audit columns", "One click leads from the number to its rows."))),
    "thing": (r"rockets?|cars?|vehicles?|engines?|machines?|robots?|drones?|devices?|aircraft|satellites?|circuit|board|hardware|sensors?", (
        ("Nobody can say when it is good enough", "verifiable requirements, verification matrix, margin policy", "Each requirement names the test that shows it."),
        ("It fails in a way that nobody thought of", "FMEA, fault tree, single point of failure", "Every part that stops the whole has a second or a reason."),
        ("The first fits and the hundredth doesn't", "tolerance stack-up, process capability of 1.33, design for manufacturing", "The worst parts within tolerance go together."),
        ("It breaks where it wasn't looked at", "load path, stress concentration, fatigue life, thermal cycling", "A part tested until it breaks fails where the calculation says."),
        ("Software and hardware meet too late", "hardware in the loop, interface control document, iron bird", "The real controller runs against a simulated machine from the first week."))),
}
MOST = 8
WANTS = re.compile(r"(?i)\b(?:(?:right|exact|expert|better|professional|technical) (?:words|terms|vocabulary|wording)|(?:better|good|expert|improve|write|sharpen) (?:me )?(?:a |an |the |this |my )?(?:\w+ )?prompt|"
                   r"what (?:should|do|would|must|can) (?:i|we|an expert|a pro\w*|one) (?:say|tell|ask|call)\b.{0,40}\b(?:ai|for|claude|chatgpt|codex|cursor|when|to get)|how (?:would|does|do) (?:an expert|a pro\w*|experts?|pros?) (?:ask|say|describe|call))\b")
LEAD = re.compile(r"(?i)^.*?\b(?:prompt|words|terms|vocabulary|wording|ask|say|tell|describe|call)\b(?: (?:an? |my |the |our )?(?:ai|claude|chatgpt|codex|cursor))?(?: (?:it|this|them))?(?: (?:to|for|when|so that|about|if|get|have|build|make))*[:,]?\s*")


def kinds(text):
    """What is to be made, and what stands first in the sentence comes first."""
    hits = [(m.start(), k) for k, (words, _) in LAYERS.items() if (m := re.search(rf"(?i)(?<!\w)(?:{words})(?!\w)", text))]
    order = list(LAYERS)
    if len(hits) > 1:  # A dashboard for five machines is a dashboard, and no machine.
        hits = [h for h in hits if h[1] not in ("thing", "data") or h[0] == min(hits)[0]]
    return [k for _, k in sorted(hits, key=lambda h: (order.index(h[1]) > 1, h[0], order.index(h[1])))]


def layers(text, most=MOST):
    """The weaknesses to fix in this order: the first of each kind, then the second of each, so nothing important waits for a whole list."""
    found = [LAYERS[k][1] for k in kinds(text)[:3]]
    out = [x[i] for i in range(max(map(len, found), default=0)) for x in found if i < len(x)]
    return out[:most]


def spelled(text, wish=None):
    """The wish in expert words, for any AI that builds."""
    all_ = layers(text)
    return "\n".join([wish or text.strip().rstrip(".") + ".", "", "Build the plainest version that works first, and show it. Then go through the layers below, one at a time and in this order. "
                      "After each one, show before and after next to each other, leave everything else as it is, and don't go on until its check passes.", "",
                      *[f"{i}. {weak}. Use: {terms}.\n   Done when: {done}" for i, (weak, terms, done) in enumerate(all_, 1)], ""]) if all_ else None


def wanted(text):
    return bool(WANTS.search(text))


def answer(text):
    """The words for what somebody wants to have made, or None."""
    wish = LEAD.sub("", " ".join(text.split()), count=1).strip(" ?.!\u201c\u201d\"") or text
    wish = wish if layers(wish) else text
    all_ = layers(wish)
    if not all_:
        return None
    whole = re.sub(r"(?i)^(?:(?:an? |the |my |our )?)(?=\w)", lambda m: f"Build {m[0].lower() or ''}", wish, count=1) if not re.match(r"(?i)(?:build|make|create|design|write|develop)\b", wish) else wish[0].upper() + wish[1:]
    return {"id": "craft", "room": None, "say": f"Say \u201c{all_[0][1].split(',')[0].split(':')[0]}\u201d first.", "more": f"What gives a first version away: {all_[0][0][0].lower() + all_[0][0][1:]}. These are the {len(all_)} weaknesses in the order I would fix them. Give your AI one at a time, and compare before and after.",
            "rows": [[weak, terms] for weak, terms, _ in all_], "how": "", "copy": spelled(wish, whole.rstrip(".") + ".")}
