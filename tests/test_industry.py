"""Where AI pays: every industry leads to a plan that can be worked out, sentences are heard, and nothing is claimed as known that isn't."""

import json
import re
import stat
from pathlib import Path
import unittest

from launcher import builder
from launcher.industry import KINDS, MOST, WAYS, counted, fields, files, usual
from tests import test_documents

ROOT = Path(__file__).resolve().parents[1]
SAID = [
    ("We are an HVAC contractor with 120 technicians", "238220", {"people": 120}),
    ("I run a plumbing and heating business, 9 techs, 400 maintenance plans", "238220", {"people": 9, "contracts": 400}),
    ("we service chillers and want AI", "238220", {}),
    ("Our machine shop has 40 machines and 3% scrap", "3327", {"machines": 40, "scrap": 0.03}),
    ("a regional bank with 900 employees", "522", {"staff": 900}),
    ("We farm 4,000 acres of corn and wheat", "111", {"acres": 4000}),
    ("trucking company, 45 trucks", "484", {"trucks": 45}),
    ("Our family owns 12 restaurants", "722", {"sites": 12}),
    ("we run a hospital", "622", {}),
    ("dental group with 3k appointments a month", "6212", {"bookings": 3000}),
    ("We build satellites", "3364", {}),
    ("property management for 300 buildings", "531", {"units": 300}),
    ("a law firm of 60 people", "5411", {"staff": 60}),
    ("We're a staffing agency", "5613", {}),
    ("I own a hotel", "721", {}),
    ("city government", "92", {}),
    ("electrician with 25 technicians, 10% callbacks", "238210", {"people": 25, "second": 0.1}),
    ("our warehouse ships for online shops", "493", {}),
    ("we make injection molded parts", "326", {}),
    ("insurance broker", "524", {}),
    ("hello there", None, {}),
]
# What a company does today, as people say it, and the lines of work it belongs to. The first ones have to be in what is heard.
DOES = [
    ("Cooling for data centers, 60 technicians", ["hvac-datacenter"]),
    ("We do HVAC for hospitals", ["hvac-commercial"]),
    ("we service rooftop units for a grocery chain with 300 stores", ["hvac-commercial"]),
    ("We install heat pumps in homes and also refrigeration for supermarkets", ["hvac-pumps"]),
    ("We write building automation controls", ["hvac-controls"]),
    ("We test and balance air in hospitals, 14 people", ["hvac-testing"]),
    ("We rent out 2,000 GPUs", ["gpucloud"]),
    ("we host inference for open models on 512 gpus", ["inference", "gpucloud"]),
    ("We build satellites", ["satellites"]),
    ("We run a hospital", ["hospitals"]),
    ("Our machine shop has 40 machines", ["machining"]),
    ("we make plastic parts", ["plastics"]),
]
# Whether the one field sends a sentence to this window. The others belong to somebody else.
WAY = [
    ("We are an HVAC company, how do we start with AI?", True), ("let's say we deploy HVAC and want to make our systems agentic", True), ("Where does AI pay for a farm?", True),
    ("Our bank wants to do something with AI", True), ("where should we start with AI", True), ("which orders are late", False), ("stop mill 1 because of coolant", False),
    ("our suppliers deliver late", False), ("Find out why Mill 2 keeps overheating", False), ("We are an HVAC company and we miss phone calls, build something that helps", False),
    ("We are an HVAC company and want an AI agent that rings back missed calls", False), ("We run a hotel. How do we begin with an AI agent for bookings?", True),
]


class IndustryTests(test_documents.Case):
    def setUp(self):
        super().setUp()
        self.window = self.desk.industry

    def test_every_file_fits_together(self):
        industries, bases, kinds = files()
        everywhere = fields()
        apps = set(re.findall(r"^  (\w+): \{ name:|APPS\.(\w+) = ", "".join((ROOT / "launcher" / f).read_text() for f in ("desk.js", "links.js")), re.M))
        apps = {a or b for a, b in apps}
        have = {b["id"] for b in bases}
        ideas = [i for part in [*kinds.values(), *everywhere] for i in part["ideas"]]
        lines = [line for f in everywhere for line in f["lines"]]
        self.assertEqual(len({line["id"] for line in lines}), len(lines))
        for line in lines:
            self.assertTrue(line["name"] and line["does"] and line["now"] and line["next"]["what"] and line["next"]["until"] and line["words"], line["id"])
            self.assertTrue(1 <= len(line["kinds"]) <= WAYS and set(line["kinds"]) <= set(KINDS), line["id"])
            self.assertTrue(line["ideas"] and set(line["ideas"]) <= {i["id"] for i in ideas}, line["id"])
            self.assertIn(line["code"], {i["code"] for i in industries}, line["id"])
            self.assertLessEqual(set(line["usual"]), {i["code"] for i in industries}, line["id"])
        links = [line["source"] for line in lines if line.get("source")] + [i[k] for i in ideas for k in ("why", "law") if i.get(k)]
        self.assertTrue(all(name and url.startswith("https://") for name, url in links))
        self.assertTrue(all(i.get("law") for i in ideas if i.get("must")), "What the law asks says where it stands.")
        self.assertEqual([i["code"] for i in industries if not usual(i["code"], everywhere)], [])
        self.assertEqual(len({i["id"] for i in ideas}), len(ideas))
        self.assertEqual(len({i["code"] for i in industries}), len(industries))
        self.assertEqual(sum(len(i["code"]) == 2 or "-" in i["code"] for i in industries), 20)
        for i in industries:
            self.assertTrue(1 <= len(i["kinds"]) <= 3 and set(i["kinds"]) <= set(KINDS) and i["words"], i)
        for b in bases:
            self.assertIn(b["app"], apps)
        for i in ideas:
            self.assertLessEqual(set(i["needs"]), have, i["id"])
            self.assertTrue(i["hurts"] and i["does"] and i["name"], i["id"])
            if "app" in i["first"]:
                self.assertIn(i["first"]["app"], apps, i["id"])
            else:  # The Builder knows the problem, so “Build it” builds something.
                known = builder.think({"talk": None, "text": i["first"]["say"], "here": {"models": 1}})["talk"]["issues"]
                self.assertTrue(known and known[0] != "own", i["first"]["say"])

    def test_every_industry_has_a_plan(self):
        for i in files()[0]:
            plan = self.window.work_out({"code": i["code"], "kinds": i["kinds"]})
            self.assertEqual(set(plan["order"]), {x["id"] for x in plan["ideas"] if x["does"] == "do"}, i["code"])
            self.assertTrue(all(x["low"] <= x["brings"] <= x["high"] for x in plan["ideas"]), i["code"])
            self.assertLessEqual(plan["together"], plan["apart"] + 1e-6)
            self.assertFalse(any(n["said"] for n in plan["numbers"] if n["from"] is None))

    def test_every_line_of_work_has_a_plan_of_its_own(self):
        own = {i["id"] for f in fields() for i in f["ideas"]}
        for f in fields():
            for line in f["lines"]:
                plan = self.window.work_out(self.window.pick(line["code"], [line["id"]]))
                self.assertTrue(plan["order"], line["id"])
                self.assertEqual([x["id"] for x in plan["lines"]], [line["id"]])
                self.assertLessEqual({i for i in line["ideas"]}, {x["id"] for x in plan["ideas"]}, line["id"])
                if not own & {x["id"] for x in plan["ideas"]}:
                    self.fail(f"{line['id']} has nothing that other industries don't have")

    def test_a_company_picks_its_lines(self):
        plan = self.window.do({"do": "lines", "lines": ["hvac-datacenter", "hvac-cold"]})["plan"]
        self.assertEqual((plan["word"], plan["field"], [x["id"] for x in plan["lines"]]), ("HVAC", "hvac", ["hvac-datacenter", "hvac-cold"]))
        self.assertFalse({"hvac-datacenter", "hvac-cold"} & {x["id"] for b in plan["beside"] for x in b["lines"]})
        self.assertLessEqual({"flush", "slowleak", "refrigerant"}, {i["id"] for i in plan["ideas"]})
        self.assertIn("server halls", self.window.does())
        # What was told stays when a line comes or goes.
        self.window.do({"do": "number", "key": "people", "value": 70})
        plan = self.window.do({"do": "lines", "lines": ["hvac-cold"]})["plan"]
        self.assertEqual(next(n for n in plan["numbers"] if n["key"] == "people")["value"], 70)
        before = self.window.file.read_text()
        for lines in ([], ["moon"], ["hvac-cold", "hvac-cold"], [line["id"] for f in fields() for line in f["lines"]][:MOST + 1], "hvac-cold", [1]):
            with self.assertRaises(ValueError, msg=str(lines)):
                self.window.do({"do": "lines", "lines": lines})
        self.assertEqual(self.window.file.read_text(), before)
        # A company that was set up before there were lines of work has the usual ones.
        self.window.keep({"code": "238220", "kinds": ["visits"], "known": {}, "have": {}, "without": []})
        self.assertTrue(self.window.view()["plan"]["lines"])

    def test_a_line_of_work_is_heard(self):
        for text, lines in DOES:
            self.assertEqual(self.window.hear(text)["lines"][:len(lines)], lines, text)

    def test_sentences_are_heard(self):
        for text, code, numbers in SAID:
            said = self.window.hear(text)
            self.assertEqual((said["code"], said["numbers"]), (code, numbers), text)

    def test_the_one_field_knows_what_belongs_here(self):
        for text, here in WAY:
            self.assertEqual(self.desk.say({"text": text, "context": {}})["kind"] == "industry", here, text)

    def test_a_plan_follows_what_the_company_says(self):
        first = self.window.do({"do": "say", "text": "We are an HVAC company with 120 technicians"})["plan"]
        people = next(n for n in first["numbers"] if n["key"] == "people")
        self.assertEqual((people["value"], people["from"]), (120, "you"))
        self.assertEqual(stat.S_IMODE(self.window.file.stat().st_mode), 0o600)
        # Twelve hours a month are fewer ideas than two hundred.
        few, more = (self.window.do({"do": "team", "value": v})["plan"] for v in (12, 200))
        self.assertLess(len(few["order"]), len(more["order"]))
        self.assertLessEqual(more["months"], 24)
        top = more["order"][0]
        without = self.window.do({"do": "idea", "id": top, "in": False})["plan"]
        self.assertNotIn(top, without["order"])
        self.assertEqual(next(i for i in without["ideas"] if i["id"] == top)["does"], "out")
        self.assertIn(top, self.window.do({"do": "idea", "id": top, "in": True})["plan"]["order"])
        there = self.window.do({"do": "have", "base": "visits", "yes": True})["plan"]
        self.assertEqual(next(b for b in there["bases"] if b["id"] == "visits")["hours"], 0)
        self.assertIn("HVAC", self.window.does())
        self.assertIsNone(self.window.do({"do": "forget"})["plan"])
        self.assertEqual(self.window.does(), "")

    def test_size_decides_and_the_plan_says_so(self):
        way = lambda n: next(i for i in self.window.do({"do": "say", "text": f"HVAC with {n} technicians"})["plan"]["ideas"] if i["id"] == "routes")["way"]
        self.assertEqual((way(4), way(300)), ("table", "calculation"))

    def test_a_trial_takes_longer_for_a_smaller_change(self):
        self.window.do({"do": "say", "text": "HVAC with 120 technicians"})
        large, small = (self.window.do({"do": "trial", "id": "second", "share": 0.09, "less": v}) for v in (0.4, 0.1))
        self.assertGreater(small["weeks"], large["weeks"])
        with self.assertRaisesRegex(ValueError, "money and hours"):
            self.window.do({"do": "trial", "id": "routes"})

    def test_the_records_answer_what_they_can(self):
        self.assertEqual(counted({"machines": [{"rate": 6000}, {"rate": 8000}]}), {"machines": 2, "rate": 70})
        self.assertEqual(counted({}), {})

    def test_what_cant_be_right_is_refused_and_not_kept(self):
        with self.assertRaisesRegex(ValueError, "Say first"):
            self.window.do({"do": "team", "value": 5})
        self.window.do({"do": "pick", "code": "238220"})
        before = self.window.file.read_text()
        for body in ({"do": "pick", "code": "9"}, {"do": "number", "key": "people", "value": -1}, {"do": "number", "key": "nothing", "value": 1}, {"do": "number", "key": "people", "value": "12"}, {"do": "kinds", "kinds": []}, {"do": "kinds", "kinds": ["visits", "visits"]}, {"do": "have", "base": "moon", "yes": True}, {"do": "idea", "id": "moon", "in": False}, {"do": "say", "text": " "}, {"do": "x"}):
            with self.assertRaises(ValueError, msg=json.dumps(body)):
                self.window.do(body)
        self.assertEqual(self.window.file.read_text(), before)


if __name__ == "__main__":
    unittest.main()
