import json
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from desktop import studio
from desktop.parts import generate


class EngineeringStudio(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        override = patch.object(studio, "HOME", Path(home.name).resolve())
        override.start()
        self.addCleanup(override.stop)

    def test_geometry(self):
        p = studio.explicit_dimensions(
            "80 × 40 mm plate, 4 mm thick with a 20 by 10 mm opening."
        )
        self.assertEqual(generate(p, studio.HOME)["dimensions"], [80, 40, 4, 20, 10])
        data = (studio.HOME / "plate.stl").read_bytes()
        self.assertEqual(struct.unpack("<I", data[80:84])[0], 64)
        self.assertEqual(len(data), 84 + 50 * 64)
        for invalid in (79, 81, float("inf"), -1):
            with self.assertRaises(ValueError):
                generate(dict(p, cutWidth=invalid), studio.HOME)
        with self.assertRaises(ValueError):
            studio.explicit_dimensions("Plate with threaded holes")

    def test_retrieval_and_no_match(self):
        q = dict(
            task="Retrieve", rag=True, prompt="alloy", documents="alloy 7075\n\nsilicon"
        )
        result = studio.handle(q)
        self.assertEqual([r["label"] for r in result["passages"]], ["P1"])
        self.assertEqual(studio.handle(dict(task="Read", id=result["id"])), result)
        with patch.object(studio, "fetch") as fetch:
            self.assertIn("error", studio.handle(dict(q, task="Ask", prompt="resin")))
            fetch.assert_not_called()

    def test_crash_is_visible_and_write_rolls_back(self):
        with self.assertRaises(RuntimeError), studio.database() as db, db:
            db.execute("INSERT INTO cache VALUES('x',1,'uncommitted')")
            raise RuntimeError("Simulated failed write")
        with studio.database() as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM cache").fetchone()[0], 0)
            db.execute(
                "INSERT INTO runs VALUES('id','date','Compare','running',NULL,'{}',NULL)"
            )
        row = studio.handle(dict(task="History"))["runs"][0]
        self.assertIsNone(row["ms"])
        self.assertEqual(row["status"], "running")

    def test_market_requires_consent_and_caches(self):
        q = dict(task="Market", source="Parts", term="4864")
        data = dict(
            product_id="4864",
            product_name="Example",
            product_mpn="ABC",
            product_manufacturer="Test",
            product_price="1",
            product_stock="unknown",
        )
        with patch.object(studio, "fetch", return_value=json.dumps(data)) as get:
            self.assertIn("error", studio.handle(q))
            get.assert_not_called()
            result = studio.handle(dict(q, consent=True))
            self.assertEqual(result["title"], "Example")
            self.assertTrue(
                studio.handle(dict(q, consent=True))["stamp"].startswith("Cached")
            )
            get.assert_called_once()
            with studio.database() as db, db:
                db.execute("UPDATE cache SET sampled=1")
            get.side_effect = OSError()
            self.assertTrue(
                studio.handle(dict(q, consent=True))["stamp"].startswith("Offline")
            )
            with self.assertRaises(PermissionError):
                studio.gate(True, True, True)

    def test_trace_boundaries(self):
        for row, accepted in [
            ("2,20000,8000,79", True),
            ("2,20000,8000,80", False),
            ("2,20000,8001,79", False),
            ("2,20001,8000,79", False),
            ("3,20000,8000,79", False),
            ("2,0,8000,79", False),
        ]:
            result = studio.handle(dict(task="Trace", trace="1,0,0,40\n" + row))
            self.assertEqual(result["admitted"], accepted, result)

    def test_models_ignore_remote(self):
        with patch.object(
            studio,
            "fetch",
            return_value=json.dumps(
                {
                    "models": [
                        {
                            "name": "example",
                            "size": 123,
                            "remote_host": "remote",
                            "digest": "1",
                        },
                        {"name": "local", "size": 123, "digest": "2"},
                    ]
                }
            ),
        ):
            self.assertEqual(studio.models(), {"local": "2"})


class ProductSecurity(unittest.TestCase):
    request = dict(
        task="Build",
        kit="Assembly",
        open=False,
        width=80,
        depth=40,
        height=4,
        cutWidth=20,
        cutDepth=10,
    )

    def test_build(self):
        from desktop import workflows as w

        with tempfile.TemporaryDirectory() as tmp, patch.object(w, "trusted") as trust:
            folder = Path(tmp).resolve()
            result = w.create(self.request, folder)
            trust.assert_not_called()
            self.assertEqual(len(list(folder.iterdir())), 4)
            self.assertIn("Generate files", result["rule"])
            self.assertIn(
                "(end 80.000000 40.000000)", (folder / "board.kicad_pcb").read_text()
            )
            self.assertEqual((folder / "plate.dxf").read_text().count("LINE"), 8)

    def test_refuse(self):
        from desktop import workflows as w

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            w, "trusted", return_value=False
        ):
            for extra in [
                dict(open=True),
                dict(path="/tmp/x"),
                dict(kit="../x"),
                dict(open=1),
            ]:
                with self.assertRaises((ValueError, PermissionError)):
                    w.create(dict(self.request, **extra), Path(tmp))
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_launch_contract(self):
        from desktop import workflows as w

        with patch.object(w, "trusted", return_value=True):
            self.assertIn(
                "Open generated documents · AnTT checked", w.plan("Assembly", True)
            )
            with patch.object(w, "check_antt", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    w.plan("PCB", True)
