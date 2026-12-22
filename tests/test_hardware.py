import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from desktop import zoo, indicator, providers
from desktop.studio import handle


class ProductBoundaries(unittest.TestCase):
    def test_no_authority_from_request(self):
        with patch("desktop.providers.http.client.HTTPSConnection") as conn:
            for q in (
                dict(provider="Flux", consent=1),
                dict(provider="Backflip", consent=True),
                dict(provider="CELUS", consent=True, prompt="source"),
                dict(provider="Flux", consent=True, host="localhost"),
            ):
                with self.assertRaises(PermissionError):
                    handle(dict(task="Provider", **q))
            conn.assert_not_called()
        with self.assertRaises(ValueError):
            indicator.assemble({"task": "Indicator", "open": True}, None)

    def test_proof_failure_precedes_launch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            zoo, "check_antt", side_effect=PermissionError
        ), patch.object(zoo, "measure") as server:
            folder = Path(tmp)
            with self.assertRaises(PermissionError):
                indicator.assemble({"task": "Indicator"}, folder)
            self.assertFalse(list(folder.iterdir()))
            server.assert_not_called()

    def test_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            base = root / "base.stl"
            self.assertEqual(indicator.geometry(indicator.BASE, base)[0], 428)
            self.assertEqual(
                indicator.geometry(indicator.LID, root / "lid.stl")[0], 392
            )
            self.assertEqual(
                zoo.authorize(zoo.TOOL, base, [])["arguments"],
                {"input_file": "base.stl"},
            )
            link = root / "plate.stl"
            link.symlink_to(base)
            for tool, path in [
                (zoo.TOOL, link),
                (zoo.TOOL, root / "base.step"),
                ("upload_job_execution_input", base),
            ]:
                with self.assertRaises(PermissionError):
                    zoo.authorize(tool, path, [])

    def test_rattle_denials(self):
        events = []
        self.assertEqual(zoo.checked("release_data", (1, 1, 1), events), 0)
        self.assertEqual(
            zoo.checked("prefer_workflow", (1, 1, 1, 1, 0, 0, 2, 1), events), 0
        )
        self.assertEqual(
            zoo.checked("sys_mcp_call", (3, 71, 72, 1, 1, 1, 79, 512), events), 0
        )
        self.assertEqual(
            zoo.checked("sys_mcp_call", (3, 71, 71, 1, 1, 1, 79, 512), events), 1
        )
