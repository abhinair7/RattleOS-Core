import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ci import verification as collector
from launcher import verification as reports


class VerificationTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.out = root / ".build/evidence"
        for module, key, value in [
            (collector, "OUT", self.out),
            (reports, "PROJECT", root),
        ]:
            override = patch.object(module, key, value)
            override.start()
            self.addCleanup(override.stop)

    def test_separate_reports(self):
        collector.publish("local-checks", {"checks": [{"ok": True}]})
        self.assertIsNone(reports.verification()["native"])
        for status, conclusion, active in [
            ("queued", "", True),
            ("completed", "failure", False),
            ("completed", "success", False),
        ]:
            run = {"status": status, "conclusion": conclusion}
            with patch.object(
                collector.subprocess, "check_output", return_value=json.dumps([run])
            ):
                self.assertEqual(collector.github(), active)
            self.assertEqual(reports.verification()["native"]["run"], run)

    def test_org_run_uses_its_own_repository(self):
        collector.publish(
            "runner-review", dict(run=123, submitted=True, zeroBlock=True)
        )
        run = dict(status="queued", databaseId=123)
        jobs = {
            "jobs": [dict(status="queued", labels=["blacksmith-8vcpu-ubuntu-2404"])]
        }
        with patch.object(
            collector.subprocess,
            "check_output",
            side_effect=[json.dumps([run]), json.dumps(jobs)],
        ) as query:
            self.assertTrue(collector.github(collector.BUILD_REPO))
        for call in query.call_args_list:
            self.assertIn(collector.BUILD_REPO, " ".join(call.args[0]))
        report = reports.verification()["native"]
        self.assertEqual(report["repo"], collector.BUILD_REPO)
        self.assertTrue(report["review"]["submitted"])
        self.assertTrue(report["review"]["zeroBlock"])
        self.assertIsNone(report["queue"])

    def test_runner_transition_clears_pending_warning(self):
        collector.publish(
            "runner-review",
            dict(run=42, requiresVerification=True, submitted=True, zeroBlock=True),
        )
        for status, assigned in [("queued", False), ("in_progress", True)]:
            run = dict(status=status, databaseId=42)
            steps = (
                [dict(name="Build", status=status, conclusion=None)] if assigned else []
            )
            jobs = dict(
                jobs=[
                    dict(
                        name="proof",
                        labels=["depot-ubuntu-24.04-8"],
                        runner_id=int(assigned),
                        steps=steps,
                    )
                ]
            )
            with patch.object(
                collector.subprocess,
                "check_output",
                side_effect=[json.dumps([run]), json.dumps(jobs)],
            ):
                collector.github(collector.BUILD_REPO)
            report = reports.verification()["native"]
            self.assertEqual(report["review"]["requiresVerification"], not assigned)
            self.assertEqual(report["job"]["runner"], "depot-ubuntu-24.04-8")
            self.assertEqual(report["job"]["assigned"], assigned)
            self.assertEqual(len(report["job"]["steps"]), int(assigned))

    def test_queue_counts_only_idle_matching_hosts(self):
        labels = ["self-hosted", "linux", "X64", "rattle-avx2"]
        jobs = {"jobs": [dict(status="queued", labels=labels, created_at="start")]}

        def runner(tags, busy=False, status="online"):
            return dict(
                name="private",
                busy=busy,
                status=status,
                labels=[dict(name=x.lower()) for x in tags],
            )

        runners = [
            runner(labels),
            runner(labels, True),
            runner(labels, status="offline"),
            runner(labels[:-1]),
        ]
        with patch.object(
            collector.subprocess,
            "check_output",
            side_effect=[
                json.dumps(jobs),
                json.dumps(dict(total_count=4, runners=runners)),
            ],
        ):
            self.assertEqual(
                collector.queue_info(1),
                dict(created="start", registered=4, matching=3, idle=1),
            )

    def test_refuse_invalid_reports(self):
        self.out.mkdir(parents=True)
        path = self.out / "native-run.json"
        for bad in ["{", "[]", "{}" + " " * 16384]:
            path.write_text(bad)
            self.assertIsNone(reports.verification()["native"])
        other = self.out / "other.json"
        other.write_text('{"run": {}}')
        path.unlink()
        path.symlink_to(other)
        self.assertIsNone(reports.verification()["native"])

    def test_watch_recovers_without_overwriting_last_sample(self):
        collector.publish("native-run", {"run": {"status": "in_progress"}})
        with patch.object(
            collector, "github", side_effect=[OSError(), True, False]
        ), patch.object(collector.time, "sleep") as wait:
            collector.follow(collector.BUILD_REPO)
            self.assertEqual(wait.call_count, 2)
        self.assertEqual(
            reports.verification()["native"]["run"]["status"], "in_progress"
        )


class ReceiptTests(TestCase):
    def test_changes_invalidate_receipt(self):
        import hashlib
        import shutil

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            receipt = "docs/linux-verdict.json"
            names = list(json.loads((reports.PROJECT / receipt).read_text())["hashes"])
            for name in names + [receipt]:
                (root / name).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(reports.PROJECT / name, root / name)
            # The report is for the sources of that day. Here it is made to fit the ones of today, so that only the changes below count.
            report = json.loads((root / receipt).read_text())
            report["hashes"] = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in names}
            (root / receipt).write_text(json.dumps(report))
            with patch.object(reports, "PROJECT", root):
                self.assertIn("51008272505", reports.linux_receipt())
                extra = root / "kernel/unreviewed.rt"
                extra.write_text("change")
                self.assertIsNone(reports.linux_receipt())
                extra.unlink()
                (root / "kernel/mmu.rt").write_text("change")
                self.assertIsNone(reports.linux_receipt())
