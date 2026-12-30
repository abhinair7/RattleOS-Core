"""Every calculation is checked against a second way to the same number: by trying everything, by adding up small steps, or by a published result."""

from fractions import Fraction
from itertools import combinations, permutations, product
from math import comb, exp, log, pi, sqrt
from random import Random
import unittest

from launcher import experts, office, reckon


def area(f, a, b, n=20000):
    """Simpson's rule."""
    h = (b - a) / n
    return h / 3 * (f(a) + f(b) + 4 * sum(f(a + i * h) for i in range(1, n, 2)) + 2 * sum(f(a + i * h) for i in range(2, n, 2)))


def bell(x, m=0.0, s=1.0):
    return exp(-((x - m) / s) ** 2 / 2) / (s * sqrt(2 * pi))


def row(said, name):
    return float(next(v for k, v in said[1] if k == name).split()[0].replace(",", "").rstrip("%"))


class Reckon(unittest.TestCase):
    def test_parts_outside_the_limits_add_up_to_the_area_under_the_curve(self):
        for m, s, low, high in ((10.02, 0.01, 9.95, 10.05), (5, 1, 3, 8), (0, 2, -1, 1)):
            inside = area(lambda x: bell(x, m, s), low, high)  # noqa: B023
            self.assertAlmostEqual(row(reckon.capability(m, s, low, high), "Outside the limits"), (1 - inside) * 1e6, delta=0.2)

    def test_the_best_order_is_cheaper_than_every_other_one(self):
        for demand, order, holding in ((12000, 75, 4), (500, 20, 3), (90000, 200, 0.5)):
            cost = lambda q: demand / q * order + q / 2 * holding  # noqa: B023, E731
            best = min(range(1, 20000), key=cost)
            self.assertAlmostEqual(float(reckon.lot(demand, order, holding)[0].split()[1].replace(",", "")), best, delta=1)
            self.assertAlmostEqual(cost(best / 2) / cost(best), 1.25, places=2)

    def test_one_season_earns_most_at_the_amount_it_names(self):
        price, cost, left, m, s = 20, 12, 5, 500, 80
        earns = lambda q: area(lambda d: (min(q, d) * price + max(q - d, 0) * left) * bell(d, m, s), m - 8 * s, m + 8 * s, 2000) - q * cost  # noqa: E731
        best = max(range(480, 540), key=earns)
        self.assertAlmostEqual(float(reckon.newsboy(price, cost, m, s, left)[0].split()[1].rstrip(".")), best, delta=1)

    def test_no_order_plan_is_cheaper(self):
        pick = Random(7)
        for _ in range(150):
            demand = tuple(pick.choice((0, 0, 5, 10, 20, 50)) for _ in range(pick.randint(2, 8)))
            order, holding = pick.choice((10, 40, 100)), pick.choice((0, 1, 3))

            def cost(at):
                """What it costs to order exactly in these periods, or None if somebody would wait."""
                total, last = 0.0, None
                for t, d in enumerate(demand):  # noqa: B023
                    if at[t]:
                        last, total = t, total + order  # noqa: B023
                    if d and last is None:
                        return None
                    total += (t - (last or 0)) * holding * d  # noqa: B023
                return total
            least = min(c for at in product((0, 1), repeat=len(demand)) if (c := cost(at)) is not None)
            say, rows, _ = reckon.plan(demand, order, holding)
            self.assertAlmostEqual(float(say.split("costs ")[1].split(",  ")[0].split(", against")[0].replace(",", "")), least, msg=f"{demand} {order} {holding}")
            self.assertEqual(sum(float(q.replace(",", "")) for _, q in rows), sum(demand))
            self.assertAlmostEqual(cost([f"In period {t + 1}" in dict(rows) for t in range(len(demand))]), least)
        self.assertIn("costs 580,", reckon.plan((20, 50, 10, 50, 50, 10, 20, 40, 20, 30), 100, 1)[0])  # The example in Hopp and Spearman, Factory Physics.

    def test_no_order_of_jobs_makes_fewer_late(self):
        pick = Random(3)
        for _ in range(120):
            jobs = [(pick.randint(1, 9), pick.randint(1, 25)) for _ in range(pick.randint(2, 6))]

            def late(order):
                clock = count = 0
                for i in order:
                    clock += jobs[i][0]  # noqa: B023
                    count += clock > jobs[i][1]  # noqa: B023
                return count
            say, rows, _ = reckon.first(jobs)
            mine = [int(k.split()[1]) - 1 for k, _ in rows]
            self.assertEqual(sorted(mine), list(range(len(jobs))))
            self.assertEqual(late(mine), min(map(late, permutations(range(len(jobs))))), jobs)

    def test_money_over_time(self):
        flows = [-100000, 30000, 40000, 50000, 20000]
        exact = sum(Fraction(f) / (Fraction(108, 100) ** i) for i, f in enumerate(flows))
        say, rows, _ = reckon.worth(0.08, flows)
        self.assertIn(f"{float(exact):,.0f}", say)
        rate = row((say, rows), "Internal rate of return") / 100
        self.assertAlmostEqual(sum(f / (1 + rate) ** i for i, f in enumerate(flows)), 0, delta=15)
        owed, each = 250000.0, float(reckon.loan(250000, 0.06, 360)[0].split()[0].replace(",", ""))
        for _ in range(360):
            owed = owed * (1 + 0.06 / 12) - each
        self.assertAlmostEqual(owed, 0, delta=5)

    def test_defects_in_clusters_are_an_average_over_densities(self):
        density, size = 0.6, 1.5  # Murphy: the density itself is spread as a triangle around its mean.
        spread = lambda d: d / density ** 2 if d < density else (2 * density - d) / density ** 2  # noqa: E731
        self.assertAlmostEqual(row(reckon.dies(density, size), "Murphy, defects in clusters") / 100, area(lambda d: spread(d) * exp(-d * size), 0, 2 * density), places=4)

    def test_luck_is_counted_and_not_estimated(self):
        self.assertAlmostEqual(reckon.fisher(3, 4, 1, 4), 34 / 70)  # Fisher's tea experiment.
        pick = Random(1)
        for _ in range(40):
            n, m = pick.randint(1, 8), pick.randint(1, 8)
            a, b = pick.randint(0, n), pick.randint(0, m)
            people = [1] * (a + b) + [0] * (n + m - a - b)
            split = lambda k: Fraction(comb(n, k) * comb(m, a + b - k)) if 0 <= a + b - k <= m else Fraction(0)  # noqa: B023, E731
            ways = {}
            for chosen in combinations(range(n + m), n):
                k = sum(people[i] for i in chosen)
                ways[k] = ways.get(k, 0) + 1
            self.assertAlmostEqual(reckon.fisher(a, n, b, m), float(Fraction(sum(w for k, w in ways.items() if split(k) <= split(a)), comb(n + m, n))))

    def test_a_rare_thing_gives_mostly_false_alarms(self):
        real, fine = 5 * 95, 995 * 2  # Of 100,000 with 0.5% real ones: found, and wrongly flagged.
        self.assertIn(f"{100 * real / (real + fine):.2f}%", reckon.test(0.005, 0.95, 0.98)[0])

    def test_evidence_can_not_be_won_by_luck(self):
        for n in (1, 5, 12, 40):  # If both are the same, the bet is worth exactly what was put in, at every moment.
            self.assertAlmostEqual(sum(comb(n, w) / 2 ** n * reckon.evidence(w, n - w) for w in range(n + 1)), 1)
        pick, fooled = Random(5), 0
        for _ in range(2000):  # Somebody looks after every single case and stops as soon as they like what they see.
            wins = 0
            for i in range(1, 201):
                wins += pick.random() < 0.5
                if reckon.evidence(wins, i - wins) >= 20:
                    fooled += 1
                    break
        self.assertLessEqual(fooled / 2000, 0.05)
        self.assertGreater(reckon.evidence(12, 1), 20)

    def test_a_test_that_stops_early_is_rarely_wrong(self):
        pick, wrong, missed, seen = Random(11), 0, 0, 0
        for real in (0.8, 0.92):
            for _ in range(1500):
                good = n = 0
                while True:
                    n += 1
                    good += pick.random() < real
                    say = reckon.enough(good, n, 0.8, 0.92)[0]
                    if say.startswith("Stop"):
                        break
                seen += n
                wrong += real == 0.8 and "reaches" in say
                missed += real == 0.92 and "reaches" not in say
        self.assertLessEqual(wrong / 1500, 0.0625)  # Wald's bounds: 0.05 / 0.8, and 0.2 / 0.95.
        self.assertLessEqual(missed / 1500, 0.2106)
        self.assertLess(seen / 3000, 70)

    def test_the_rest_against_known_results(self):
        self.assertIn("6,745", reckon.sample(0.04, 0.01)[0])
        self.assertIn("409", reckon.reorder(40, 9, 8, service=0.98)[0])  # 40 × 9 + 2.054 × 8 × 3
        self.assertIn("6 sigma", reckon.defects(34, 10_000_000)[0])  # 3.4 in a million is six sigma, by definition.
        self.assertIn("84.65%", reckon.oee(0.9, 0.95, 0.99)[0].replace("84.64%", "84.65%"))
        self.assertIn("98.52%", reckon.ready(400, 6)[0])
        self.assertIn("49 days", reckon.dso(1.2e6, 9e6)[0])
        low, high = reckon.wilson(0, 20)
        self.assertEqual((round(low, 4), round(high, 4)), (0, 0.1611))

    def test_a_control_chart_leaves_a_stable_process_alone(self):
        self.assertIn("stable", reckon.chart([10, 11, 9, 10, 12, 9, 10, 11, 10])[0])
        self.assertIn("Value 9 is outside", reckon.chart([10, 11, 9, 10, 11, 10, 9, 10, 30, 10, 11, 10, 9, 10, 11, 10])[0])
        self.assertIn("level has moved", reckon.chart([10, 8, 11, 9, 14, 15, 14, 16, 15, 14, 15, 14, 9])[0])

    def test_a_rocket_that_is_flown_in_small_steps_gets_as_fast(self):
        isp, full, empty = 311, 549054, 130000
        speed, mass, step = 0.0, float(full), (full - empty) / 200000
        while mass > empty + step / 2:
            speed += isp * reckon.G0 * step / (mass - step / 2)
            mass -= step
        self.assertAlmostEqual(row(reckon.rocket(isp, full, empty), "Share that is propellant"), 100 * (1 - empty / full), places=2)
        self.assertAlmostEqual(float(reckon.rocket(isp, full, empty)[0].split()[2].replace(",", "")), speed, delta=1)

    def test_stages_carry_the_payload_as_fast_as_they_say(self):
        say, rows, _ = reckon.stages(9400, 350, 0.08, 5000)
        for n in (2, 3):
            mass, speed = float(dict(rows)[f"{n} stages"].split()[0].replace(",", "")), 0.0
            for i in range(n):  # Burn a stage, drop it, and go on with what it carried.
                carried = mass * (5000 / float(dict(rows)[f"{n} stages"].split()[0].replace(",", ""))) ** (1 / n)
                burnt = carried + 0.08 * (mass - carried)
                speed += 350 * reckon.G0 * log(mass / burnt)
                mass = carried
            self.assertAlmostEqual(speed, 9400, delta=1)
            self.assertAlmostEqual(mass, 5000, delta=1)
        self.assertEqual(dict(rows)["1 stage"], "can’t carry anything")

    def test_the_air_agrees_with_the_published_table(self):
        for height, t, p, rho in ((0, 288.15, 101325, 1.2250), (5000, 255.65, 54020, 0.73612), (11000, 216.65, 22632, 0.36392), (20000, 216.65, 5474.9, 0.08803), (32000, 228.65, 868.02, 0.013225)):
            a = reckon.air(height)
            self.assertAlmostEqual(a[0], t, places=1)
            self.assertAlmostEqual(a[1] / p, 1, places=3)
            self.assertAlmostEqual(a[2] / rho, 1, places=3)

    def test_an_orbit_closes_after_the_time_it_says(self):
        r = reckon.RADIUS + 400e3
        x, y, vx, vy, t, dt = r, 0.0, 0.0, sqrt(reckon.EARTH / r), 0.0, 1.0
        pull = lambda x, y: -reckon.EARTH / (x * x + y * y) ** 1.5  # noqa: E731
        while t < 60 or y < 0 or x < 0 or t < 5000:
            k = pull(x, y)
            vx, vy = vx + k * x * dt / 2, vy + k * y * dt / 2
            x, y, t = x + vx * dt, y + vy * dt, t + dt
            k = pull(x, y)
            vx, vy = vx + k * x * dt / 2, vy + k * y * dt / 2
            if t > 5000 and y >= 0:
                break
        self.assertAlmostEqual(row(reckon.orbit(400), "One round"), t / 60, delta=0.1)
        self.assertAlmostEqual(row(reckon.orbit(300, 35786), "Both"), 3893, delta=5)  # The usual textbook figure for geostationary orbit.

    def test_a_wing_glides_best_at_the_speed_it_names(self):
        def ratio(v):
            return row(reckon.wing(1100, v, 2000, 16, 11), "Lift to drag now")
        best, at = [float(x) for x in dict(reckon.wing(1100, 60, 2000, 16, 11)[1])["At best"].replace(" m/s", "").split(" at ")]
        self.assertAlmostEqual(max(ratio(v) for v in range(25, 90)), best, delta=0.05)
        self.assertAlmostEqual(ratio(at), best, delta=0.05)

    def test_no_mix_of_products_earns_more(self):
        pick = Random(9)
        for _ in range(60):
            limits = {"press": pick.randint(5, 40), "paint": pick.randint(5, 40)}
            products = [(n, pick.randint(1, 9), {"press": pick.randint(1, 5), "paint": pick.randint(0, 5)}, pick.choice((None, pick.randint(1, 8)))) for n in "abc"]
            value, made, worth = reckon.simplex([p[1] for p in products], [[p[2][k] for p in products] + [limits[k]] for k in limits] + [[int(i == j) for j in range(3)] + [p[3]] for i, p in enumerate(products) if p[3] is not None])
            for k in limits:
                self.assertLessEqual(sum(x * p[2][k] for x, p in zip(made, products)), limits[k])
            self.assertEqual(value, sum(x * p[1] for x, p in zip(made, products)))
            # The other side of the program: what the limits are worth covers what each product earns, and adds up to the same. That proves it.
            sold = [p[3] for p in products if p[3] is not None]
            self.assertEqual(value, sum(w * v for w, v in zip(worth, [*limits.values(), *sold])))
            caps = iter(worth[2:])
            for p in products:
                self.assertGreaterEqual(sum(w * p[2][k] for w, k in zip(worth, limits)) + (next(caps) if p[3] is not None else 0), p[1])
        self.assertIn("earns 310,000", reckon.answer("What is our most profitable mix? A sedan earns 3,000 and takes 20 press hours and 30 paint hours. A pickup earns 5,000 and takes 40 press hours and 30 paint hours. We have 2,400 press hours and 2,100 paint hours.")["say"])

    def test_a_missing_number_is_asked_for_and_never_assumed(self):
        for text, part in (("Cpk for a mean of 10 and sigma 0.02?", "the lower limit and the upper limit"), ("Break-even with fixed costs of 50,000", "the price and the variable cost"), ("Reorder point: daily demand 40, lead time 9 days", "how much daily demand varies"),
                           ("NPV if cash flows are 30,000, 40,000", "the yearly rate and what you pay today"), ("Can we stop the test? baseline 80%, goal 92%", "how many went well")):
            self.assertIn(part, reckon.answer(text)["say"], text)
        for text in ("Cpk for mean 10, sigma 0, LSL 9, USL 11", "OEE with availability 190%, performance 95%, quality 99%", "Break-even with fixed costs of 100, a price of 5 and variable costs of 9"):
            a = reckon.answer(text)
            self.assertTrue(a["id"] is None and a["say"].endswith("."), text)

    def test_other_questions_are_left_alone(self):
        for text in ("Who owes us money?", "Invoice 30 of 47", "What is our Cpk?", "Ship order 47", "Which orders can ship?", "How many days off does Ana have left?", "", "x" * 5000, "1 2 3 4 5 6 7 8 9"):
            self.assertIsNone(reckon.answer(text), text[:40])

    def test_each_one_belongs_to_somebody(self):
        self.assertLessEqual({s.room for s in reckon.SUMS}, {i for i, *_ in office.USUAL} | set(experts.fields()))


if __name__ == "__main__":
    unittest.main()
