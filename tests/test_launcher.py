"""Exercise setup with the same private executable as the other integration tests."""

import itertools
import json
import os
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from launcher import __main__ as ui
from launcher.policy import Policy, GIB, overview


class SetupTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.policy = Policy(True)
        self.policy.binary = Path(os.environ["RATTLEOS_TEST_BINARY"])
        for p in [
            patch.object(ui, "ROOT", self.home),
            patch.object(ui, "POLICY", self.policy),
            patch.object(ui.shutil, "which", return_value="/test/tool"),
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
            dict(mcps=["memory"]),
            dict(custom=[dict(name="tool", target="example")]),
        ]:
            with self.assertRaisesRegex(ValueError, "Core denied"):
                ui.checked(dict(self.body, **patch_body))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_create_review_and_preserve(self):
        plan = ui.checked(
            dict(
                self.body,
                mcps=["memory"],
                direct_consent=True,
                skills=[dict(name="guide", text="Private skill")],
            )
        )
        self.assertIsNone(plan["accelerator"])
        job = ui.Job(plan)
        job.run()
        self.assertTrue(job.done, job.states)
        self.assertIn("exec claude --model", (job.folder / "start.sh").read_text())
        self.assertTrue((job.folder / ".claude/skills/guide/SKILL.md").is_file())
        old = {p: p.read_bytes() for p in job.folder.rglob("*") if p.is_file()}
        (review,) = overview(self.home)
        self.assertTrue(review["names_match"] and review["recorded_consent"])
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
            ui, "check_claude"
        ), self.assertRaisesRegex(ValueError, "changed"):
            ui.open_terminal("erp")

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
        job = ui.Job(ui.checked(dict(self.body, mcps=["filesystem"], direct_consent=True)))
        job.run()
        self.assertTrue(job.done, job.states)
        config = json.loads((job.folder / ".mcp.json").read_text())
        root = Path(config["mcpServers"]["filesystem"]["args"][-1])
        self.assertTrue(root.is_dir())
        for path, _ in job.files():
            self.assertNotIn(root, path.parents)

    def test_added_configuration_stops_the_start(self):
        for n, (name, allowed) in enumerate(
            [
                (".claude/settings.json", False),
                (".claude/skills/new/SKILL.md", False),
                ("CLAUDE.md", False),
                (".claude/settings.local.json", True),
                ("files/notes.md", True),
            ]
        ):
            job = ui.Job(ui.checked(dict(self.body, name=f"erp-{n}")))
            job.run()
            extra = job.folder / name
            extra.parent.mkdir(parents=True, exist_ok=True)

            # It appears while Claude is being asked, which is the slowest moment to check around.
            def answer(_, extra=extra):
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

    def test_page_does_not_hold_the_token(self):
        self.assertNotIn("__TOKEN__", (ui.HERE / "index.html").read_text())

