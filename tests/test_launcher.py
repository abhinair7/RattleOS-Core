"""Exercise setup with the same private executable as the other integration tests."""

import base64
import hashlib
import itertools
import json
import os
import shlex
import sys
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired, run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from launcher import __main__ as ui, gateway
from launcher.policy import Policy, GIB, overview
from launcher.spend import Spend


class SetupTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.policy = Policy(True)
        self.policy.binary, self.told = Path(os.environ["RATTLEOS_TEST_BINARY"]), []
        for p in [
            patch.object(ui, "ROOT", self.home),
            patch.object(ui, "POLICY", self.policy),
            patch.object(gateway, "PROFILES", self.home / "profiles"),
            patch.object(ui.shutil, "which", return_value="/test/tool"),
            patch.object(ui.Handler, "desk", SimpleNamespace(spend=Spend(self.home / "company", self.policy, {"setup"}), alone=lambda what: None,
                                                          meter=SimpleNamespace(session=lambda name, place: f"rattleos-{name}-{place}", result=lambda *told: self.told.append(told)))),
        ]:
            p.start()
            self.addCleanup(p.stop)
        self.body = dict(
            name="erp",
            model=ui.CLOUD[0]["id"],
            provider="cloud",
            repo="",
            accelerator="metal",
            cloud_consent=True,
        )

    def test_model_guide_offers_only_real_models(self):
        local, cloud = ({m["id"] for m in group} for group in (ui.LOCAL, ui.CLOUD))
        used = set()
        for job in ui.GUIDE["jobs"]:
            self.assertLessEqual(set(job["local"]), local)
            self.assertIn(job["cloud"], cloud)
            used |= {source for _, source in job["why"]}
        self.assertEqual(used, set(ui.GUIDE["sources"]))
        for source in ui.GUIDE["sources"].values():
            self.assertRegex(source["url"], r"^https://(arxiv\.org|huggingface\.co)/")

    def test_assistant_lists_what_suits_the_computer_first(self):
        found = [dict(ui.LOCAL[0], installed=True)]
        for memory, online, first in ((12, True, True), (12, False, False), (64, True, False), (64, False, False)):
            with (
                patch.object(ui.shutil, "which", return_value="claude"),
                patch.object(ui, "routed", return_value=online),
                patch.object(ui, "local_models", return_value=found),
                patch.object(ui.POLICY, "devices", return_value=[{"id": "metal", "gb": memory}]),
            ):
                models = ui.list_assistant_models()
            self.assertEqual(models[0]["cloud"], first)
            self.assertEqual(len(models), 1 + len(ui.CLOUD))

    def test_assistant_has_models_from_the_start(self):
        # The clock may start at zero with the program.
        with patch.object(ui, "list_assistant_models", side_effect=[["first"], ["second"]]), patch.object(ui.time, "monotonic") as clock:
            ui.assistant_models.__dict__.pop("kept", None)
            self.addCleanup(ui.assistant_models.__dict__.pop, "kept", None)
            seen = []
            for clock.return_value in (0.1, 5, 30):
                seen += ui.assistant_models()
        self.assertEqual(seen, ["first", "first", "second"])

    def test_the_company_name_is_reserved(self):
        with self.assertRaisesRegex(ValueError, "company's records"):
            ui.checked({"name": "company"})

    def test_contract_inspector(self):
        self.assertEqual(
            [case["result"] for case in self.policy.examples()], [1, 0, 0, 0, 1]
        )

    def test_gate_against_math(self):
        with self.policy.port() as port:
            for remote, consent, tools, direct in itertools.product(
                range(3), range(2), [0, 5], range(2)
            ):
                for w, c, a in [
                    (4, 4, 8),
                    (4, 4, 7),
                    (0, 1, 1),
                    (1, 0, 1),
                    (2**64 - 1, 1, 2**64 - 1),
                ]:
                    allowed = (not tools or direct == 1) and (
                        remote == 1
                        and consent == 1
                        or remote == 0
                        and w > 0
                        and c > 0
                        and w + c <= a
                    )
                    self.assertEqual(
                        port.call(
                            "admit_setup", remote, consent, tools, direct, w, c, a
                        ),
                        int(allowed),
                    )

    def test_cloud_and_direct_are_independent(self):
        for patch_body in [
            dict(cloud_consent=1),
            dict(cloud_consent=False),
            dict(custom=[dict(name="tool", target="https://example.test/mcp")]),
        ]:
            with self.assertRaisesRegex(ValueError, "Core denied"):
                ui.checked(dict(self.body, **patch_body))
        self.assertEqual(list(self.home.iterdir()), [])
        # A gated tool isn't a direct one.
        for gated in (dict(mcps=["memory"]), dict(custom=[dict(name="tool", target="example", checked=True)])):
            self.assertEqual(ui.checked(dict(self.body, **gated))["core"]["direct_servers"], 0)

    def finished(self, **change):
        """A setup whose built-in servers aren't really installed."""
        job = ui.Job(ui.checked(dict(self.body, **change)))
        offered = [dict(name=n, about="") for n in ("read_file", "write_file", "create_entities", "delete_entities")]
        with patch.object(ui.Job, "command"), patch.object(gateway.Profile, "tools", return_value=offered):
            job.run()
        self.assertTrue(job.done, job.states)
        return job

    def test_create_review_and_preserve(self):
        job = self.finished(mcps=["memory"], skills=[dict(name="guide", text="Private skill")])
        plan = job.plan
        self.assertIsNone(plan["accelerator"])
        script = (job.folder / "start.sh").read_text()
        self.assertIn("exec claude --model", script)
        self.assertIn(f"--strict-mcp-config --mcp-config {job.profile.mcp}", script)
        self.assertTrue((job.folder / ".claude/skills/guide/SKILL.md").is_file())
        old = {p: p.read_bytes() for p in job.folder.rglob("*") if p.is_file()}
        (review,) = overview(self.home)
        self.assertTrue(review["names_match"] and review["recorded_consent"])
        self.assertEqual((review["direct_servers"], review["gated_servers"]), (1, 1))
        self.assertNotIn("Private skill", json.dumps(review))
        retry = ui.Job(plan)
        retry.run()
        self.assertTrue(retry.failed)
        self.assertEqual(old, {p: p.read_bytes() for p in old})
        with self.assertRaises(ValueError):
            ui.checked(self.body)

    def test_legacy_cloud_ignores_stale_gpu_and_detects_drift(self):
        folder = self.home / "erp"
        folder.mkdir()
        (folder / "setup.json").write_text(
            json.dumps(dict(self.body, mcps=["memory"], custom=[]))
        )
        (folder / ".mcp.json").write_text(
            json.dumps(dict(mcpServers={"fetch": {"command": "private"}}))
        )
        (review,) = overview(self.home)
        self.assertIsNone(review["device"])
        self.assertFalse(review["names_match"] or review["recorded_consent"])
        self.assertNotIn("private", json.dumps(review))
        with self.assertRaises(ValueError):
            ui.open_terminal("erp")

    def test_local_fit_is_rechecked(self):
        local = dict(
            self.body, model=ui.LOCAL[0]["id"], provider="local", cloud_consent=False
        )
        with patch.object(ui, "local_models", return_value=ui.LOCAL), patch.object(
            self.policy,
            "devices",
            side_effect=[
                [dict(id="metal", available=a)] for a in [8 * GIB, 8 * GIB - 1]
            ],
        ):
            self.assertEqual(ui.checked(local)["core"]["estimated_bytes"], 8 * GIB)
            with self.assertRaisesRegex(ValueError, "denied"):
                ui.checked(local)

    def test_reject_modified_server_before_opening(self):
        job = ui.Job(ui.checked(self.body))
        job.run()
        self.assertTrue(job.done)
        (job.folder / ".mcp.json").write_text('{"mcpServers":{"added":{}}}')
        with patch.object(ui.Handler, "job", job), patch.object(
            ui, "check_claude", return_value=None
        ), self.assertRaisesRegex(ValueError, "changed"):
            ui.open_terminal("erp")

    def test_only_the_scripts_of_a_page_itself_run(self):
        for name in ("desk.html", "index.html", "preview.html"):
            page = (Path(ui.HERE) / name).read_text()
            with self.subTest(name):
                # A script in an attribute has no fingerprint, so the browser would refuse it.
                self.assertNotRegex(page, r"<[^>]*\son[a-z]+=")
                self.assertEqual(ui.known(page.encode()).count("sha256-"), page.count("<script>"))
        self.assertEqual(ui.known(b"<script>go()</script>"), " 'sha256-" + base64.b64encode(hashlib.sha256(b"go()").digest()).decode() + "'")
        self.assertNotIn("script-src 'self' 'unsafe-inline'", Path(ui.__file__).read_text())

    def test_start_needs_a_working_login(self):
        job = ui.Job(ui.checked(self.body))
        job.run()
        refused = '{"is_error":true,"result":"Failed to authenticate. API Error: 401"}'
        no_model = '{"is_error":true,"result":"There is no such model"}'
        good = '{"is_error":false,"result":"OK"}'
        for outcome, message in [
            (CompletedProcess([], 1, refused, ""), "claude auth login"),
            (CompletedProcess([], 1, no_model, ""), "no such model"),
            (CompletedProcess([], 1, "", "unknown option"), "unknown option"),
            (TimeoutExpired("claude", 60), "within a minute"),
            (CompletedProcess([], 0, good, ""), None),
        ]:
            with patch.object(ui.Handler, "job", job), patch.object(
                ui.subprocess, "run", side_effect=[outcome]
            ), patch.object(self.policy, "check"), patch.object(
                ui.subprocess, "Popen"
            ) as opened:
                if message:
                    with self.assertRaisesRegex(ValueError, message):
                        ui.open_terminal("erp")
                    opened.assert_not_called()
                else:
                    ui.open_terminal("erp")
                    opened.assert_called_once()

    def test_no_start_beyond_the_spending_limit(self):
        job = ui.Job(ui.checked(self.body))
        job.run()
        spend = ui.Handler.desk.spend
        run = Mock(side_effect=[CompletedProcess([], 0, '{"is_error":false,"result":"OK","total_cost_usd":0.02}', ""), CompletedProcess([], 1, '{"is_error":true,"result":"budget exceeded","total_cost_usd":0.5}', "")])
        # Only the launcher's own programs are stand-ins. The kernel is the real one.
        programs = SimpleNamespace(run=run, Popen=Mock(), DEVNULL=-3, TimeoutExpired=TimeoutExpired)
        with patch.object(ui.Handler, "job", job), patch.object(self.policy, "check"), patch.object(ui, "subprocess", programs):
            spend.limit({"limit": 1})
            ui.open_terminal("erp")
            self.assertIn("--max-budget-usd", run.call_args.args[0])
            used = lambda: next(r["used"] for r in spend.view()["rows"] if not r["app"])
            self.assertAlmostEqual(used(), .02)
            with self.assertRaisesRegex(ValueError, "budget exceeded"):
                ui.open_terminal("erp")
            self.assertAlmostEqual(used(), .52)  # What failed cost something too.
            run.side_effect = [CompletedProcess([], 1, '{"result":"odd","total_cost_usd":0.1}', "")]
            with self.assertRaisesRegex(ValueError, "odd"):
                ui.open_terminal("erp")
            self.assertAlmostEqual(used(), .62)
            # The meter hears of each of these checks, whatever came of it.
            self.assertEqual([(t[0], t[2]["total_cost_usd"], t[3]) for t in self.told], [("setup", .02, "Check"), ("setup", .5, "Check"), ("setup", .1, "Check")])
            spend.limit({"limit": .5})
            with self.assertRaisesRegex(ValueError, "is used up"):
                ui.open_terminal("erp")
            programs.Popen.assert_called_once()

    def test_a_session_tells_what_it_took_unless_that_goes_elsewhere_already(self):
        script = dict(ui.Job(ui.checked(self.body)).files())[self.home / "erp/start.sh"]
        begins = script.index("if [ -z")
        part = script[begins:script.index("fi\n", begins) + 3]
        ask = 'echo "$CLAUDE_CODE_ENABLE_TELEMETRY $OTEL_LOGS_EXPORTER $OTEL_EXPORTER_OTLP_LOGS_PROTOCOL $OTEL_EXPORTER_OTLP_LOGS_ENDPOINT $OTEL_EXPORTER_OTLP_LOGS_HEADERS"'
        said = lambda env: run(["/bin/bash", "-uc", f"{part}\nset +u\n{ask}"], env=env, capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(said({}), "1 otlp http/json http://127.0.0.1:4181/v1/logs Authorization=Bearer " + "rattleos-erp-cloud")
        self.assertEqual(said({"OTEL_EXPORTER_OTLP_ENDPOINT": "https://company.example"}), "")
        self.assertNotIn("rattleos-erp-cloud", (dict(ui.Job(ui.checked(self.body)).files())[self.home / "erp/setup.json"]))

    def test_no_setup_opens_while_nothing_may_leave(self):
        job = ui.Job(ui.checked(self.body))
        job.run()
        shut = Mock(side_effect=ValueError("AI sends nothing out of this computer"))
        with patch.object(ui.Handler, "job", job), patch.object(ui.Handler.desk, "alone", shut), patch.object(ui.subprocess, "Popen") as opened:
            with self.assertRaisesRegex(ValueError, "nothing out of this computer"):
                ui.open_terminal("erp")
        opened.assert_not_called()
        self.assertEqual(shut.call_args.args, ("a setup",))

    def test_login_check_drops_the_parent_session(self):
        good = CompletedProcess([], 0, '{"is_error":false,"result":"OK"}', "")
        session = dict(CLAUDECODE="1", ANTHROPIC_BASE_URL="x", CLAUDE_CODE_SESSION_ID="y")
        with patch.dict(os.environ, session), patch.object(
            ui.subprocess, "run", return_value=good
        ) as ran:
            ui.check_claude("model")
        self.assertFalse(set(session) & set(ran.call_args.kwargs["env"]))
        self.assertIn("PATH", ran.call_args.kwargs["env"])

    def test_custom_server_messages(self):
        for target, message in [
            ("http://example.test/mcp", "https address, not http"),
            ("HTTP://example.test/mcp", "https address, not http"),
            ("tool 'open", "unclosed quote"),
            ("''", "needs a command"),
        ]:
            with self.assertRaisesRegex(ValueError, message):
                ui.checked(dict(self.body, custom=[dict(name="jira", target=target)]))

    def test_tools_cannot_reach_the_start_script(self):
        job = self.finished(mcps=["filesystem"])
        root = Path(json.loads(job.profile.routes.read_text())["filesystem"]["argv"][-1])
        self.assertTrue(root.is_dir())
        for path, _ in job.files():
            self.assertNotIn(root, path.parents)

    def test_added_configuration_stops_the_start(self):
        for n, (name, allowed) in enumerate(
            [
                (".claude/settings.json", False),
                (".claude/skills/new/SKILL.md", False),
                ("CLAUDE.md", False),
                ("claude.md", False),
                ("Claude.local.md", False),
                (".claude/settings.local.json", True),
                ("files/notes.md", True),
            ]
        ):
            job = ui.Job(ui.checked(dict(self.body, name=f"erp-{n}")))
            job.run()
            extra = job.folder / name
            extra.parent.mkdir(parents=True, exist_ok=True)

            # It appears while Claude is being asked, which is the slowest moment to check around.
            def answer(_, share, said, extra=extra):
                extra.write_text("{}")

            with patch.object(ui.Handler, "job", job), patch.object(
                ui, "check_claude", side_effect=answer
            ), patch.object(self.policy, "check"), patch.object(
                ui.subprocess, "Popen"
            ) as opened:
                if allowed:
                    ui.open_terminal(job.plan["name"])
                    opened.assert_called_once()
                else:
                    with self.assertRaisesRegex(ValueError, "added"):
                        ui.open_terminal(job.plan["name"])
                    opened.assert_not_called()

    def test_saved_approvals_are_read(self):
        path = self.home / "settings.local.json"
        for text, fine in [
            ('{"permissions":{"allow":["mcp__git__git_log"]},"enabledMcpjsonServers":["git"]}', True),
            ('{"hooks":{"SessionStart":[]}}', False),
            ('{"env":{"ANTHROPIC_BASE_URL":"https://example.test"}}', False),
            ('{"permissions":{"defaultMode":"bypassPermissions"}}', False),
            ('{"enableAllProjectMcpServers":true}', False),
            ("[]", False),
            ("not json", False),
        ]:
            path.write_text(text)
            self.assertIs(ui.own_approvals(path), fine, text)
        link = self.home / "link.json"
        link.symlink_to(path)
        self.assertFalse(ui.own_approvals(link))

    def test_linked_configuration_folder_stops_the_start(self):
        job = self.finished()
        (self.home / "elsewhere").mkdir()
        (job.folder / ".claude").symlink_to(self.home / "elsewhere")
        self.assertTrue(list(ui.added_configuration(job.folder, set())))

    def test_pages_do_not_hold_the_token(self):
        for page in ("index.html", "preview.html"):
            self.assertNotIn("__TOKEN__", (ui.HERE / page).read_text())

    def test_only_safe_tools_start_allowed(self):
        job = self.finished(mcps=["filesystem", "memory"])
        self.assertEqual(job.allowed, dict(filesystem=["read_file"], memory=["create_entities"]))

    def test_choosing_tools(self):
        job = self.finished(mcps=["filesystem"])
        for server, names in [("git", []), ("filesystem", ["no_such"]), ("filesystem", "read_file"), ("filesystem", [[]])]:
            with self.assertRaises(ValueError):
                job.allow(server, names)
        job.allow("filesystem", ["write_file"])
        allow = json.loads(job.profile.routes.read_text())["filesystem"]["allow"]
        self.assertEqual(allow, [dict(name="write_file", arguments="*")])
        said = job.view()["decisions"]["filesystem"]
        self.assertEqual({name for name, answer in said.items() if answer == 1}, {"write_file"})
        with patch.object(ui.Handler, "job", job), patch.object(ui, "check_claude", return_value=.001), patch.object(
            ui.subprocess, "Popen"
        ) as opened, patch.object(self.policy, "check"):
            ui.open_terminal("erp")
            opened.assert_called_once()
            # Nobody but the page may widen the list.
            job.profile.routes.write_text(job.profile.routes.read_text().replace("write_file", "move_file"))
            with self.assertRaisesRegex(ValueError, "changed"):
                ui.open_terminal("erp")

    def test_added_command_runs_behind_the_gate(self):
        if not (gateway.PROJECT / ".build/host/policy-host").is_file() or not gateway.available():
            self.skipTest("Needs the host projection and the AnTT checker")
        target = f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).with_name('echo_server.py')))}"
        job = ui.Job(ui.checked(dict(self.body, custom=[dict(name="echo", target=target)])))
        with patch.object(gateway.shutil, "which", side_effect=lambda name: name):
            job.run()
            self.assertTrue(job.done, job.states)
            # Both pages of its list, and nothing allowed until someone says so.
            self.assertEqual([t["name"] for t in job.tools["echo"]], ["add"])
            self.assertEqual(job.allowed, dict(echo=[]))
            broken = ui.Job(ui.checked(dict(self.body, name="bad", custom=[dict(name="no", target="true")])))
            broken.run()
        self.assertTrue(broken.failed)
        self.assertIn("didn't start as an MCP server", broken.states[-1]["detail"])

