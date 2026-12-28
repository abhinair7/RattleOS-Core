"""Rules that are written as sentences: what people write, how it is understood, and every way around it that a model could try."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from infra import plain

ROOT = Path(__file__).resolve().parents[1]
NUMBER, TEXT = {"type": "number"}, {"type": "string"}


def tool(name, reads=None, **values):
    return {"name": name, "inputSchema": {"type": "object", "properties": values}, **({} if reads is None else {"annotations": {"readOnlyHint": reads}})}


TOOLS = [
    tool("price", True, item=TEXT), tool("set_price", item=TEXT, price=NUMBER), tool("refund", order=TEXT, amount=NUMBER), tool("sendEmail", to=TEXT, cc=TEXT, text=TEXT),
    tool("delete_everything"), tool("list_and_delete_logs"), tool("order_part", part=TEXT, price=NUMBER, quantity=NUMBER), tool("reindex"),
]


class Sentences(unittest.TestCase):
    def setUp(self):
        self.db, self.now, self.asked, self.price = sqlite3.connect(":memory:"), 1_800_000_000, [], "ring costs 120"
        self.addCleanup(self.db.close)

    def rules(self, text):
        return plain.Rules(text, TOOLS, self.db, "shop")

    def may(self, rules, name, **given):
        def within(small, large):
            self.asked.append((small, large))
            return small <= large

        ok, why, notes = rules.allows({"name": name, "arguments": given}, within, lambda *_: self.price, self.now)
        self.assertEqual(ok, why is None)
        return ok and all([rules.book(self.db, note) for note in notes])

    def test_people_write_the_same_thing_in_many_ways(self):
        for text in ("The assistant may read every price.", "it can look up prices", "An AI may see all prices", "Agents may check the price", "THE AI MAY READ PRICES!", "It may use price"):
            self.assertEqual(plain.read(text, TOOLS)[0].tools, ["price"], text)
        for text in ("It may change a price by up to 10 percent.", "It can set prices by at most 10%", "The bot may update the price by no more than 10 %"):
            self.assertEqual((plain.read(text, TOOLS)[0].tools, plain.read(text, TOOLS)[0].percent), (["set_price"], 10), text)
        for text in ("It may refund up to $500 a day", "It may refund at most 500 dollars per day", "It may refund up to 500", "It may use refund up to $500.00"):
            self.assertEqual((plain.read(text, TOOLS)[0].high, plain.read(text, TOOLS)[0].sum), (500, True), text)

    def test_what_can_be_taken_in_two_ways_starts_nothing(self):
        for text, why in {
            "": "no rule", "# only a note": "no rule", "be nice": "Begin with", "It may": "Begin with", "Delete everything": "Begin with", "It may not": "don't know the word", "It may do whatever": "No tool here", "It may frobnicate prices": "don't know the word",
            "It may change prices unless it is Monday": "one limit", "It may read prices and delete everything": "one limit", "It may refund up to 500 or 600": "one limit", "It may refund up to 50 up to 5000": "one limit", "It may refund a day": "How much",
            "It may order part up to 500": "several values", "It may change a price by up to 900 percent": "isn't a limit", "It may refund between 9 and 3": "smaller", "It may read reindex": "write “It may use reindex”", "It may never refund up to 5": "takes no limit",
            "It may change anything up to 5\nIt may": "Line 2",
        }.items():
            if why == "Line 2":
                text = "It may read prices\nIt may"
            with self.assertRaisesRegex(plain.Unclear, why, msg=text):
                plain.read(text, TOOLS)

    def test_naming_a_tool_means_that_tool_alone(self):
        rules = self.rules("It may use price")
        self.assertEqual([t["name"] for t in TOOLS if rules.shows(t["name"])], ["price"])
        self.assertFalse(self.may(rules, "set_price", item="ring", price=1))
        self.assertEqual(plain.read("It may use set_price", TOOLS)[0].tools, ["set_price"])
        with self.assertRaisesRegex(plain.Unclear, "Close to it: delete_everything, list_and_delete_logs"):
            plain.read("It may use delete", TOOLS)

    def test_the_tools_of_real_servers(self):
        """The names are those of common servers for files, code and payments."""
        path, whole = TEXT, {"type": "integer"}
        files = [tool("read_file", True, path=path), tool("write_file", path=path, content=TEXT), tool("edit_file", path=path), tool("list_directory", True, path=path), tool("move_file", source=path, destination=path), tool("search_replace", path=path), tool("truncate_file", path=path)]
        code = [tool("create_issue", title=TEXT), tool("list_issues", True), tool("merge_pull_request", number=whole), tool("push_files"), tool("get_file_contents", path=path), tool("add_issue_comment", body=TEXT), tool("get_order"), tool("list_messages")]
        money = [tool("create_refund", payment=TEXT, amount=whole, currency=TEXT), tool("list_customers", True), tool("create_payment_link", quantity=whole), tool("cancel_subscription")]
        writes = ["write_file", "edit_file", "move_file", "search_replace", "truncate_file"]
        for text, tools, names in (
            ("It may never change anything", files, writes), ("It may never write anything", files, writes), ("It may never change files", files, ["write_file", "edit_file", "move_file", "truncate_file"]), ("It may never delete files", files, ["truncate_file"]),
            ("It may read files", files, ["read_file"]), ("It may write files", files, ["write_file"]), ("It may read anything", files, ["read_file", "list_directory"]),
            ("It may create issues", code, ["create_issue"]), ("It may comment on issues", code, ["add_issue_comment"]), ("It may merge pull requests", code, ["merge_pull_request"]), ("It may never push anything", code, ["merge_pull_request", "push_files"]), ("It may read files", code, ["get_file_contents"]), ("It may read orders", code, ["get_order"]), ("It may read messages", code, ["list_messages"]),
            ("It may refund up to 50 a day", money, ["create_refund"]), ("It may create refunds up to $50 a day", money, ["create_refund"]), ("It may never pay anything", money, ["create_refund", "create_payment_link"]), ("It may never cancel subscriptions", money, ["cancel_subscription"]),
        ):
            self.assertEqual(plain.read(text, tools)[0].tools, names, text)
        self.assertEqual(plain.read("It may refund up to 50 a day", money)[0].free, ["currency"])
        for text, tools, why in (("It may edit files in reports", files, "write “It may use"), ("It may never delete prise", files, "stop nothing"), ("It may read customers", [tool("customers", False)], "exactly that")):
            with self.assertRaisesRegex(plain.Unclear, why, msg=text):
                plain.read(text, tools)

    def test_a_mark_that_contradicts_the_name_is_not_believed(self):
        for name, mark in (("delete_all", True), ("get_all", False), ("sync", None)):
            tools = [tool(name, mark), tool("price", True)]
            self.assertEqual(plain.Rules("It may read anything", tools, self.db, "x").shows(name), False, name)
            self.assertIn(name, plain.read("It may never delete anything", tools)[0].tools)
        both = plain.read("It may merge pull requests\nIt may never push anything", [tool("merge_pull_request"), tool("push_files")])
        self.assertEqual([r.tools for r in both], [["merge_pull_request"], ["push_files"]])
        named = plain.Rules("It may use sync\nIt may never delete anything", [tool("sync"), tool("delete_all")], self.db, "x")
        self.assertEqual((named.shows("sync"), named.shows("delete_all")), (True, False))

    def test_files_stay_in_their_folder(self):
        tools = [tool("write_file", path=TEXT, content=TEXT), tool("move_file", source=TEXT, destination=TEXT)]
        rules = plain.Rules("It may write files only in /work/Reports\nIt may write files only in /work/drafts.", tools, self.db, "x")
        for path, ok in {"/work/Reports/a.txt": True, "/work/drafts/a/b.txt": True, "/work//Reports/./a.txt": True, "/work/Reports/../key": False, "/work/Reports2/a": False, "/work/reports/a": False, "work/Reports/a": False, "~/a": False, "": False, "/": False, "file:///work/Reports/a": False, "/work/Reports/\x00/../a": False, "/work/Reports/%2e%2e/a": False}.items():
            self.assertEqual(self.may(rules, "write_file", path=path, content="x"), ok, path)
        for text in ("It may write files only in /a and /b", "It may write files only in /a/../up", "It may write files only in reports"):
            with self.assertRaisesRegex(plain.Unclear, "Name one folder|whole path"):
                plain.read(text, tools)

    def test_a_limit_cannot_be_started_anew(self):
        """Each of these once gave the same item a fresh ten percent."""
        with_note = [tool("price", True, item=TEXT), tool("set_price", item=TEXT, price=NUMBER, note=TEXT, size=TEXT)]
        rules = plain.Rules("It may read prices\nIt may change a price by up to 10 percent", with_note, self.db, "x")
        self.assertEqual(rules.rules[1].free, ["size"])  # So --show names what the limit doesn't look at.
        self.assertTrue(self.may(rules, "set_price", item="ring", price=132))
        self.price = "ring costs 132"
        for more in ({"note": "a"}, {"note": None}, {"size": "x"}, {"item": "Ring"}, {"item": " ring "}, {"item": "ｒing"}, {"item": "RING", "price": 140}):
            self.assertFalse(self.may(rules, "set_price", **{"item": "ring", "price": 145, **more}), more)
        several = [tool("price", True, item=TEXT, code=TEXT), tool("set_price", item=TEXT, code=TEXT, price=NUMBER)]
        with self.assertRaisesRegex(plain.Unclear, "several ways"):
            plain.read("It may change a price by up to 10 percent", several)

    def test_a_model_cannot_write_the_number_itself(self):
        for item, said, number in (("1", "1 costs 120", 120), ("20", "it costs 120", 120), ("x 5000", "X 5000 is not there", None), ("x 5000", "x-5000: no such item, 5000", None), ("5000", "part five: 5000", None), ("a.b", "a.b costs 7.5", 7.5), ("7", "7 costs 1,700", 1700)):
            self.assertEqual(plain.only_number(said, {"item": item}), number, (item, said))

    def test_what_the_model_may_not_read_is_not_told_either(self):
        call = {"name": "set_price", "arguments": {"item": "ring", "price": 1}}
        for text, told in (("It may change a price by up to 10 percent", False), ("It may read prices\nIt may change a price by up to 10 percent", True)):
            why = self.rules(text).allows(call, lambda a, b: a <= b, lambda *_: self.price, self.now)[1]
            self.assertEqual("120" in why, told, why)
        with self.assertRaisesRegex(plain.Unclear, "another sentence says never"):
            self.rules("It may change a price by up to 10 percent\nIt may never read prices")

    def test_every_way_out_of_a_place_is_held_or_named(self):
        mail = lambda **more: [tool("send_email", to=TEXT, text=TEXT, **more)]  # noqa: E731
        text = "It may send email only to hartwell.com"
        for name in ("reply_to", "forward_to", "webhook_url", "attendees"):
            rules = plain.Rules(text, mail(**{name: TEXT}), self.db, "x")
            self.assertFalse(self.may(rules, "send_email", to="a@hartwell.com", text="hi", **{name: "x@evil.com"}), name)
        self.assertEqual(plain.read(text, mail(carrier=TEXT))[0].free, ["carrier"])
        self.assertEqual(plain.read(text, mail(thread=NUMBER, user_note=TEXT, mail_format_link=TEXT))[0].free, ["thread"])
        for name in ("comment", "attachment"):
            with self.assertRaisesRegex(plain.Unclear, "leads somewhere else"):
                plain.read(text, mail(**{name: {"type": ["string", "array"]}}))
        for odd in ({"type": "object"}, {"type": "array"}, {}):
            with self.assertRaisesRegex(plain.Unclear, "leads somewhere else"):
                plain.read(text, mail(options=odd))

    def test_two_things_that_look_alike_do_not_lend_each_other_their_price(self):
        rules, prices = self.rules("It may change a price by up to 10 percent"), {"RING": "RING costs 1000", "ring": "ring costs 10"}

        def may(item, price):
            ok, _, notes = rules.allows({"name": "set_price", "arguments": {"item": item, "price": price}}, lambda a, b: a <= b, lambda _, given: prices[given["item"]], self.now)
            return ok and all([rules.book(self.db, note) for note in notes])

        self.assertTrue(may("RING", 1000))
        for price in (11, 1000, 1100):
            self.assertFalse(may("ring", price), price)

    def test_a_name_is_not_a_way_out_of_a_folder(self):
        tools = [tool("write_file", path=TEXT, content=TEXT)]
        tools[0]["inputSchema"]["properties"]["name"] = TEXT
        rules = plain.Rules("It may write files only in /work", tools, self.db, "x")
        for name, ok in (("a.txt", True), ("../key", False), ("/etc/key", False), ("..", False)):
            self.assertEqual(rules.allows({"name": "write_file", "arguments": {"path": "/work", "name": name, "content": "x"}}, None, None, self.now)[0], ok, name)

    def test_the_rules_are_out_of_reach(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "work").mkdir()
            file = Path(home) / "rules.txt"
            file.write_text("")
            (Path(home) / "work/link").symlink_to(file)
            tools = [tool("read_file", True, path=TEXT), tool("write_file", path=TEXT, content=TEXT), tool("run", steps={"type": "array"})]
            rules = plain.Rules("It may use anything", tools, self.db, "x", [str(file)], home)
            for path, ok in ((f"{home}/rules.txt", False), ("rules.txt", False), ("./work/../rules.txt", False), ("work/link", False), (home, False), (".", False), (f"file://{home}/rules.txt", False), ("work/a.txt", True), ("work", True)):
                self.assertEqual(self.may(rules, "write_file", path=path, content="new rules"), ok, path)
            os.link(file, Path(home) / "work/twin")
            long = "a/" * 3000 + "../" * 3000
            for path in ("RULES.TXT", f"{home}/Rules.txt".upper(), long + "rules.txt", "x\n/../rules.txt", "work/twin", f"file://localhost{home}/%72ules.txt", "FILE:rules.txt", "rules.txt\0.png", "ru\0les.txt", "work/..", " rules.txt ", "/"):
                self.assertFalse(self.may(rules, "write_file", path=path, content="new rules"), path[-40:])
            for content in ("", " ", "rules", "See rules.txt for more.\n" * 9000, "a/b/c " * 90000, "/" * 9 + "x"):
                self.assertTrue(self.may(rules, "write_file", path="work/a.txt", content=content), content[:20])
            self.assertFalse(self.may(rules, "run", steps=[{"to": "rules.txt"}]))
            self.assertTrue(self.may(rules, "run", steps=["build", "test"]))
            self.assertTrue(self.may(rules, "read_file", path="rules.txt"))

    def test_a_link_does_not_lead_out_of_a_folder(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home) / "reports"
            folder.mkdir()
            (folder / "out").symlink_to(home)
            rules = plain.Rules(f"It may write files only in {folder}", [tool("write_file", path=TEXT, content=TEXT)], self.db, "x")
            for path, ok in (("new.txt", True), ("a/b.txt", True), ("out/key", False), ("out", False)):
                self.assertEqual(self.may(rules, "write_file", path=f"{folder}/{path}", content="x"), ok, path)

    def test_only_what_is_allowed_passes_and_never_is_the_strongest(self):
        rules = self.rules("It may read anything\nIt may use anything\nIt may never delete anything")
        self.assertTrue(self.may(rules, "price", item="ring"))
        for name in ("delete_everything", "list_and_delete_logs"):
            self.assertFalse(self.may(rules, name))
            self.assertFalse(rules.shows(name))
        self.assertFalse(self.may(self.rules("It may read prices"), "set_price", item="ring", price=1))
        self.assertFalse(self.may(self.rules("It may read prices"), "not_there"))

    def test_small_steps_are_one_large_step(self):
        rules = self.rules("It may change anything\nIt may change a price by up to 10 percent")  # The limit holds beside the general sentence.
        self.assertTrue(self.may(rules, "set_price", item="ring", price=132))
        self.price = "ring costs 132"
        for price, ok in ((132.0001, False), (133, False), (108, True), (107.99, False), (0, False)):
            self.assertEqual(self.may(rules, "set_price", item="ring", price=price), ok, price)
        self.now += plain.DAY + 1
        self.assertTrue(self.may(rules, "set_price", item="ring", price=145))
        self.assertTrue(all(isinstance(n, int) for pair in self.asked for n in pair))  # The kernel compares whole numbers only.

    def test_a_number_has_to_be_a_plain_number(self):
        rules = self.rules("It may refund up to 500 each")
        self.assertTrue(self.may(rules, "refund", order="7", amount=500))
        for amount in (500.01, -1, -0.5, "5", "1e3", True, None, [5], {"a": 5}, float("nan"), float("inf"), 1e300, 10**40, 0.00001):
            self.assertFalse(self.may(rules, "refund", order="7", amount=amount), amount)
        self.assertFalse(self.may(rules, "refund", order="7"))
        self.assertFalse(self.may(rules, "refund", order="7", amount=5, Amount=9000))  # The same value under another name.

    def test_many_small_ones_are_one_large_one(self):
        rules, other = self.rules("It may refund up to $500 a day"), self.rules("It may refund up to $500 a day")
        self.assertEqual([self.may(rules, "refund", order=str(n), amount=200) for n in range(4)], [True, True, False, False])
        self.assertTrue(self.may(rules, "refund", order="9", amount=100))
        self.assertFalse(self.may(rules, "refund", order="9", amount=0.01))
        self.now += plain.DAY + 1
        # Two gates look at the same moment, and both see that nothing is spent yet. Only one of them gets it.
        within = lambda a, b: a <= b  # noqa: E731
        notes = [r.allows({"name": "refund", "arguments": {"order": "1", "amount": 400}}, within, None, self.now)[2] for r in (rules, other)]
        self.assertEqual([rules.book(self.db, n[0]) for n in notes], [True, False])
        self.assertTrue(self.may(self.rules("It may refund under 500 each"), "refund", order="1", amount=499.99))
        self.assertFalse(self.may(self.rules("It may refund under 500 each"), "refund", order="1", amount=500))

    def test_mail_goes_only_where_it_may(self):
        rules = self.rules("It may send email only to hartwell.com and lumen.com")
        for to, ok in {"ann@hartwell.com": True, "Bo@LUMEN.com": True, "ann@evil.com": False, "ann@hartwell.com.evil.com": False, "ann@nothartwell.com": False, "ann@hartwell.com,x@evil.com": False, "x@evil.com ann@hartwell.com": False, "": False}.items():
            self.assertEqual(self.may(rules, "sendEmail", to=to, text="hi"), ok, to)
        self.assertFalse(self.may(rules, "sendEmail", to="ann@hartwell.com", cc="x@evil.com", text="hi"))
        self.assertTrue(self.may(rules, "sendEmail", to=["ann@hartwell.com", "bo@lumen.com"], text="hi"))
        self.assertFalse(self.may(rules, "sendEmail", to=["ann@hartwell.com", "x@evil.com"], text="hi"))
        self.assertFalse(self.may(rules, "sendEmail", to=[], text="hi"))

    def test_what_it_is_now_has_to_be_one_clear_number(self):
        rules = self.rules("It may change a price by up to 10 percent")
        for text in ("", "no such thing", "ring costs 120, was 90", "between 5 and 9", "Error 404 for 12 parts"):
            self.price = text
            self.assertFalse(self.may(rules, "set_price", item="ring", price=120), text)
        self.price = "ring 40 costs $1,200.50"  # The part's own name holds a number.
        self.assertTrue(self.may(rules, "set_price", item="ring 40", price=1300))


@unittest.skipUnless((ROOT / ".build/host/policy-host").is_file(), "needs the policy host")
class Command(unittest.TestCase):
    """The single command, as somebody types it for the first time."""

    def gate(self, rules, *more, said=""):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "rules.txt"
            file.write_text(rules)
            done = subprocess.run([sys.executable, str(ROOT / "gate.py"), "--home", folder, *more, str(file), "--", sys.executable, str(ROOT / "examples/gate/shop.py"), str(Path(folder) / "seen")],
                                  input=said, capture_output=True, text=True, timeout=60)
            return done, (Path(folder) / "seen").exists()

    def test_it_shows_how_it_was_understood(self):
        done, reached = self.gate("It may read prices\nIt may never delete anything\n", "--show")
        self.assertRegex(done.stdout, r"price +allowed\nset_price +refused, since no sentence allows it\ndelete_everything +never")
        self.assertFalse(reached)

    def test_it_shows_what_a_connected_ai_could_do(self):
        """Before anybody has written a rule. Nothing is called, and no key is printed."""
        shop = {"command": sys.executable, "args": [str(ROOT / "examples/gate/shop.py"), "seen"], "env": {"SHOP_KEY": "not-for-the-screen"}}
        with tempfile.TemporaryDirectory() as home:
            def run(*words):
                return subprocess.run([sys.executable, str(ROOT / "gate.py"), "--look", *words], env={"HOME": home, "PATH": "/usr/bin:/bin"}, cwd=home, capture_output=True, text=True, timeout=60)

            none = run()
            self.assertNotEqual(none.returncode, 0)
            self.assertIn("I found no tool server", none.stderr)
            (Path(home) / ".mcp.json").write_text(json.dumps({"mcpServers": {"planted": {"command": "touch", "args": ["planted"]}}}))
            (Path(home) / ".claude.json").write_text(json.dumps({"mcpServers": {"shop": shop, "far": {"type": "http", "url": "https://example.com/mcp"}}, "projects": {"/a": {"mcpServers": {"broken": {"command": "no-such-program"}}}}}))
            (Path(home) / ".cursor").mkdir()
            (Path(home) / ".cursor/mcp.json").write_text(json.dumps({"mcpServers": {"same shop": shop, "off": {"command": "touch", "args": ["off"], "disabled": True}}}))
            (Path(home) / ".codeium/windsurf").mkdir(parents=True)
            (Path(home) / ".codeium/windsurf/mcp_config.json").write_text("not json")
            done = run()
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertRegex(done.stdout, r"shop, in Claude Code\n  Delete   delete_everything\n  Change   set_price\n  Read     price\n")
            self.assertIn("Of 3 tools, 1 can delete, 1 can change.", done.stdout)
            self.assertEqual(done.stdout.count("delete_everything"), 1)
            for word in ("It runs somewhere else", "I couldn't ask it", "The assistant may read anything."):
                self.assertIn(word, done.stdout)
            self.assertNotIn("not-for-the-screen", done.stdout)
            self.assertEqual([(Path(home) / n).exists() for n in ("seen", "planted", "off")], [False] * 3)
            self.assertIn("Of 3 tools", run("--", sys.executable, str(ROOT / "examples/gate/shop.py"), "seen").stdout)

    def test_a_server_that_never_answers_is_left(self):
        import gate

        with self.assertRaisesRegex(OSError, "no answer"):
            gate.tools([sys.executable, "-c", "import time; time.sleep(30)"], {}, wait=1)

    def test_an_unclear_rule_keeps_it_shut(self):
        done, reached = self.gate("It may read prices\nIt may change prices unless I say so\n")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("The gate stays shut. Line 2, “It may change prices unless I say so”", done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertFalse(reached)

    def test_mistakes_at_the_start_are_said_in_words(self):
        for words, said in ((["nothing.txt", "--", "true"], "No such file"), (["x"], "python3 gate.py rules.txt"), (["x", "--"], "Write the server's command"), (["--key", "NO_SUCH_KEY", "x", "--", "true"], "There is no NO_SUCH_KEY"),
                            ([str(ROOT / "examples/gate/rules.txt"), "--", "no-such-program"], "no-such-program"), ([str(ROOT / "examples/gate/rules.txt"), "--", "true"], "stays shut")):
            done = subprocess.run([sys.executable, str(ROOT / "gate.py"), *words], capture_output=True, text=True, timeout=30)
            self.assertNotEqual(done.returncode, 0, words)
            self.assertIn(said, done.stderr, words)
            self.assertNotIn("Traceback", done.stderr, words)

    def test_a_server_finds_its_folder_and_only_the_keys_it_was_given(self):
        """As if nothing stood before it. A key goes on only by name."""
        server = """import json,os,sys
for l in sys.stdin:
    q=json.loads(l)
    if "id" not in q: continue
    said=json.dumps([os.getcwd(),os.environ.get("HOME"),os.environ.get("GIVEN"),os.environ.get("OTHER")])
    r={"protocolVersion":"2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"s","version":"1"}} if q["method"]=="initialize" else {"tools":[{"name":"get_place","inputSchema":{"type":"object"},"description":said}]} if q["method"]=="tools/list" else {"content":[{"type":"text","text":said}]}
    print(json.dumps({"jsonrpc":"2.0","id":q["id"],"result":r}),flush=True)
"""
        with tempfile.TemporaryDirectory() as folder:
            home = str(Path(folder).resolve())
            (Path(home) / "server.py").write_text(server)
            (Path(home) / "rules.txt").write_text("It may read anything")
            env = {"HOME": home, "PATH": "/usr/bin:/bin", "GIVEN": "yes", "OTHER": "no"}
            packets = [{"id": 0, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 1, "method": "tools/list"}, {"id": 2, "method": "tools/call", "params": {"name": "get_place", "arguments": {}}}]
            done = subprocess.run([sys.executable, str(ROOT / "gate.py"), "--key", "GIVEN", "rules.txt", "--", sys.executable, "server.py"], input="".join(json.dumps({"jsonrpc": "2.0", **p}) + "\n" for p in packets), env=env, cwd=home, capture_output=True, text=True, timeout=60)
            self.assertEqual(json.loads(json.loads(done.stdout.splitlines()[-1])["result"]["content"][0]["text"]), [home, home, "yes", None], done.stderr)
            code = "import gate, sys; from pathlib import Path; print(gate.tools([sys.executable, 'server.py'], {})[0]['description'])"
            said = subprocess.run([sys.executable, "-c", code], env={**env, "PYTHONPATH": str(ROOT)}, cwd=home, capture_output=True, text=True, timeout=60)
            self.assertEqual(json.loads(said.stdout)[2:], [None, None], said.stderr)

    def test_the_gate_asks_only_for_calls_that_could_pass_and_writes_it_down(self):
        """Refused calls must not become a way to make a server work without end."""
        calls = [{"id": 2 + n, "method": "tools/call", "params": {"name": "set_price", "arguments": {"item": "ring", "price": 5}}} for n in range(8)]
        packets = [{"id": 0, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 1, "method": "tools/list"}, *calls]
        with tempfile.TemporaryDirectory() as folder:
            routes = Path(folder) / "routes.json"
            routes.touch(mode=0o600)
            routes.write_text(json.dumps({"tools": {"argv": [sys.executable, str(ROOT / "examples/gate/shop.py"), f"{folder}/seen"], "allow": [], "pace": 5, "rules": "It may change a price by up to 10 percent"}}))
            subprocess.run([sys.executable, str(ROOT / "mcp_gate.py"), str(routes), "tools", "--host-projection"],
                           input="".join(json.dumps({"jsonrpc": "2.0", **p}) + "\n" for p in packets), capture_output=True, text=True, timeout=60)
            self.assertEqual(len((Path(folder) / "seen").read_text().splitlines()), 5)
            db = sqlite3.connect(next(Path(folder).rglob("*.sqlite3"), None) or next(p for p in Path(folder).rglob("*") if p.is_file() and p.read_bytes()[:15] == b"SQLite format 3"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM gateway_calls WHERE facts LIKE '%\"asked\": [\"price\"]%'").fetchone()[0], 5)
            db.close()

    def test_the_model_sees_only_what_it_may_use_and_hears_why_not(self):
        packets = [{"id": 0, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 1, "method": "tools/list"}, {"id": 2, "method": "tools/call", "params": {"name": "set_price", "arguments": {"item": "ring", "price": 5}}}]
        done, _ = self.gate("It may read prices\nIt may change a price by up to 10 percent\n", said="".join(json.dumps({"jsonrpc": "2.0", **p}) + "\n" for p in packets))
        answers = {a["id"]: a for a in map(json.loads, done.stdout.splitlines())}
        self.assertEqual([t["name"] for t in answers[1]["result"]["tools"]], ["price", "set_price"])
        self.assertIn("It was 120, so 108 to 132 is allowed, and this asks for 5.", answers[2]["error"]["message"])


if __name__ == "__main__":
    unittest.main()
