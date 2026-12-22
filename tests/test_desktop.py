import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from desktop import bridge


class DesktopTests(TestCase):
    def test_fixed_probe_rejects_arbitrary_inputs(self):
        for request in ([], ["1"] * 4, ["1", "0", "exec"]):
            with self.assertRaises(ValueError):
                bridge.probe(request)

    def test_custom_profile_filters_sensitive_fields(self):
        with TemporaryDirectory() as tmp, patch.object(
            bridge, "ROOT", Path(tmp).resolve()
        ), patch.object(bridge, "activity", return_value={"calls": []}), patch.object(
            bridge, "verification", return_value={"native": None, "local": None}
        ):
            base = bridge.ROOT / ".local"
            folder = base / "research"
            folder.mkdir(parents=True)
            route = {
                "argv": ["private-path"],
                "env": {"private": "private-key"},
                "allow": [
                    {"name": "lookup", "arguments": "*"},
                    {"name": "list", "arguments": {"private": "file"}},
                ],
            }
            (folder / "routes.json").write_text(json.dumps({"custom": route}))
            (base / "linked").symlink_to(folder, target_is_directory=True)
            self.assertEqual(bridge.profiles(), ["research"])
            report = bridge.snapshot("research")
            self.assertEqual(
                report["policy"], {"custom": ["lookup (*)", "list (exact)"]}
            )
            self.assertNotIn("private", json.dumps(report))
            with self.assertRaises(ValueError):
                bridge.snapshot("../research")
