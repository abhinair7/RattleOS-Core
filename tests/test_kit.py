"""The kit for a computer without internet: what goes onto a stick, what comes off it, and what is refused. Two folders play the two computers."""

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from infra import install, kit

sha = lambda raw: hashlib.sha256(raw).hexdigest()


class Case(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.base = Path(held.name).resolve()
        for name in ("one", "two", "stick", "apps"):
            (self.base / name).mkdir()
        for target, value in ((kit, {"shipped": lambda: {"launch.py": Path(kit.ROOT) / "launch.py"}, "APP": self.base / "none.app"}), (install, {"KIT": self.base / "two/kit"})):
            for name, new in value.items():
                patcher = patch.object(target, name, new)
                patcher.start()
                self.addCleanup(patcher.stop)
        self.weights, self.config = b"w" * 300_000, b'{"arch":"arm64"}'
        self.model("one", "small:1b")

    def at(self, computer):
        return patch.dict(os.environ, {"OLLAMA_MODELS": str(self.base / computer / "models")})

    def model(self, computer, name):
        with self.at(computer):
            raw = json.dumps({"config": {"digest": "sha256:" + sha(self.config), "size": len(self.config)}, "layers": [{"digest": "sha256:" + sha(self.weights), "size": len(self.weights)}]}).encode()
            for blob in (self.weights, self.config):
                place = kit.root() / "blobs" / f"sha256-{sha(blob)}"
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_bytes(blob)
            place = kit.root() / kit.manifest(name)
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(raw)

    def make(self, **more):
        with self.at("one"):
            return kit.make(self.base / "stick", ["small:1b"], **more)

    def take(self, mark, **more):
        with self.at("two"):
            return kit.take(self.base / "stick", mark, apps=self.base / "apps", **more)

    @property
    def folder(self):
        return self.base / "stick/RattleOS kit"

    def arrived(self):
        return sorted(p.relative_to(self.base / "two").as_posix() for p in (self.base / "two").rglob("*") if p.is_file())


class Models(Case):
    def test_a_model_arrives_as_it_was(self):
        made = self.make()
        self.assertEqual(self.take(made["mark"].upper())["models"], ["small:1b"])
        there, here = (self.base / c / "models" for c in ("two", "one"))
        self.assertEqual(self.arrived(), sorted("models/" + p.relative_to(here).as_posix() for p in here.rglob("*") if p.is_file()))
        self.assertTrue(all((there / p.relative_to(here)).read_bytes() == p.read_bytes() for p in here.rglob("*") if p.is_file()))
        self.assertEqual(self.take(made["mark"])["models"], ["small:1b"])  # A second time does no harm.

    def test_anybody_can_check_it_without_rattleos(self):
        mark = self.make()["mark"]
        words = [w for w in (["shasum", "-a", "256"], ["sha256sum"]) if shutil.which(w[0])][0]
        said = subprocess.run([*words, "SHA256SUMS"], cwd=self.folder, capture_output=True, text=True, check=True).stdout
        self.assertTrue(said.startswith(mark.replace(" ", "")))
        said = subprocess.run([*words, "-c", "SHA256SUMS"], cwd=self.folder, capture_output=True, text=True, check=True).stdout
        self.assertEqual(said.count(": OK"), 5)
        self.assertIn(mark, (self.folder / kit.START).read_text())

    def test_what_was_changed_is_refused(self):
        mark = self.make()["mark"]
        blob = self.folder / f"models/blobs/sha256-{sha(self.weights)}"
        blob.write_bytes(b"x" + self.weights[1:])
        with self.assertRaisesRegex(ValueError, "thrown away"):
            self.take(mark)
        self.assertNotIn("manifest", " ".join(self.arrived()))
        self.assertFalse([n for n in self.arrived() if sha(self.weights) in n])
        # Someone who changes the list too, so that it all fits again, changes the mark.
        listed = (self.folder / kit.LIST).read_text()
        (self.folder / kit.LIST).write_text(listed.replace(sha(self.weights), sha(blob.read_bytes())))
        with self.assertRaises(ValueError):
            self.take(mark)
        blob.unlink()
        (self.folder / kit.LIST).write_text(listed)
        with self.assertRaisesRegex(ValueError, "missing"):
            self.take(mark)
        (self.folder / kit.ABOUT).write_text("{}")
        with self.assertRaisesRegex(ValueError, "changed after"):
            kit.look(self.base / "stick")

    def test_a_list_can_only_name_the_places_of_a_kit(self):
        one = "0" * 64
        for name in ("../x", "/etc/passwd", "models/blobs/../../x", "models/manifests/a/b/c/../../../../x", "models/blobs/sha256-" + "1" * 64, "models/manifests/a/.b/c", "run.sh", "models/blobs/" + one):
            with self.subTest(name), self.assertRaises(ValueError):
                kit.listed(f"{one}  {name}\n".encode())
        with self.assertRaises(ValueError):
            kit.listed(f"{one}  kit.json\n{one}  kit.json\n".encode())

    def test_only_whole_models_go_along(self):
        with self.at("one"):
            for name in ("nobody:1b", "../../etc:x", "small", ""):
                with self.subTest(name), self.assertRaises(ValueError):
                    kit.make(self.base / "stick", [name])
            (kit.root() / "blobs" / f"sha256-{sha(self.weights)}").write_bytes(b"x" * len(self.weights))
        with self.assertRaisesRegex(ValueError, "damaged"):
            self.make()
        with self.assertRaisesRegex(ValueError, "no finished kit"):
            kit.look(self.base / "stick")

    def test_a_kit_can_be_filled_again_and_stopped(self):
        first = self.make()["mark"]
        self.assertEqual(self.make()["mark"], first)
        with self.assertRaises(kit.Stopped):
            self.make(stopped=lambda: True)
        with self.assertRaises(ValueError):
            kit.look(self.base / "stick")

    def test_a_full_or_old_fashioned_stick(self):
        with patch.object(shutil, "disk_usage", return_value=type("Free", (), {"free": 10})()), self.assertRaisesRegex(ValueError, "free"):
            self.make()
        with patch.object(os, "fsync", side_effect=OSError(kit.errno.EFBIG, "too big")), self.assertRaisesRegex(ValueError, "FAT32"):
            self.make()

    def test_the_desktop_makes_and_takes_one(self):
        carrier = kit.Carrier()
        def go(**body):
            carrier.do({"folder": str(self.base / "stick"), **body})
            until = time.time() + 30
            while carrier.state["busy"] and time.time() < until:
                time.sleep(.01)
            return carrier.state
        with self.at("one"):
            made = go(do="make", models=["small:1b"])
        self.assertEqual((made["said"], made["done"], made["total"] > 0), ("Done", made["total"], True))
        seen = carrier.do({"do": "look", "folder": str(self.base / "stick")})["seen"]
        self.assertEqual((seen["mark"], seen["models"], seen["fits"]), (made["out"]["mark"], ["small:1b"], True))
        with self.at("two"):
            self.assertTrue(go(do="take", mark="0000 0000")["failed"])
            self.assertEqual(go(do="take", mark=seen["mark"])["out"]["models"], ["small:1b"])
        for wrong in ({"do": "look", "folder": "stick"}, {"do": "x"}, {"do": "make"}):
            with self.assertRaises(ValueError):
                carrier.do(wrong)


class Programs(Case):
    @unittest.skipUnless(sys.platform == "darwin", "needs a Mac")
    def test_ollama_goes_along_and_is_never_replaced(self):
        app = self.base / "Ollama.app"
        (app / "Contents/Resources").mkdir(parents=True)
        (app / "Contents/Resources/ollama").write_text("#!/bin/sh\necho ollama version is 1.2.3\n")
        (app / "Contents/Resources/ollama").chmod(0o755)
        with patch.object(kit, "APP", app):
            mark = self.make()["mark"]
        self.assertEqual(kit.look(self.base / "stick")["ollama"], "1.2.3")
        self.assertIn("Open Ollama once", self.take(mark)["ollama"])
        there = self.base / "apps/Ollama.app/Contents/Resources/ollama"
        self.assertTrue(os.access(there, os.X_OK))
        there.write_text("mine")
        self.assertIn("already", self.take(mark)["ollama"])
        self.assertEqual(there.read_text(), "mine")

    def test_a_tool_is_installed_from_the_kit_alone(self):
        """npm fetches a made-up package from a made-up registry once. The other computer has no registry."""
        if not shutil.which("npm"):
            self.skipTest("needs npm")
        web, locks = self.base / "web", self.base / "locks"
        web.mkdir()
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w:gz") as box:
            for name, text in (("package.json", '{"name":"tool","version":"1.0.0"}'), ("dist/index.js", "console.log(1)")):
                m = tarfile.TarInfo("package/" + name)
                m.size = len(text)
                box.addfile(m, io.BytesIO(text.encode()))
        (web / "tool-1.0.0.tgz").write_bytes(raw.getvalue())
        handler = type("Quiet", (SimpleHTTPRequestHandler,), {"log_message": lambda *a: None, "__init__": lambda me, *a: SimpleHTTPRequestHandler.__init__(me, *a, directory=str(web))})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        import base64
        entry = {"version": "1.0.0", "resolved": f"http://127.0.0.1:{server.server_port}/tool-1.0.0.tgz", "integrity": "sha512-" + base64.b64encode(hashlib.sha512(raw.getvalue()).digest()).decode()}
        (locks / "filesystem").mkdir(parents=True)
        (locks / "filesystem/package.json").write_text('{"name":"x","dependencies":{"tool":"1.0.0"}}')
        (locks / "filesystem/package-lock.json").write_text(json.dumps({"name": "x", "lockfileVersion": 3, "requires": True, "packages": {"": {"name": "x", "dependencies": {"tool": "1.0.0"}}, "node_modules/tool": entry}}))
        tool = ("npm", "node_modules/tool/dist/index.js", "a/b")
        with patch.object(install, "LOCKS", locks), patch.dict(install.TOOLS, {"filesystem": tool, "memory": tool}):
            mark = self.make(tools=["filesystem"])["mark"]
            server.shutdown()
            server.server_close()
            with self.assertRaises(RuntimeError):  # Without the kit, the other computer gets nowhere.
                install.install(self.base / "two/tools", "filesystem", self.base / "two/empty")
            self.assertEqual(self.take(mark)["tools"], ["filesystem"])
            install.install(self.base / "two/tools", "filesystem")
            self.assertTrue(install.installed(self.base / "two/tools", "filesystem"))
            with self.assertRaises((RuntimeError, OSError)):
                install.install(self.base / "two/tools", "restic")  # Not in this kit, and nothing is downloaded behind anybody's back.

    def test_tools_can_not_land_elsewhere(self):
        self.make()
        for name, kind, leads in (("../out", tarfile.REGTYPE, ""), ("/out", tarfile.REGTYPE, ""), ("store/a", tarfile.SYMTYPE, "../../out"), ("store/a", tarfile.SYMTYPE, "/etc"), ("store/a", tarfile.LNKTYPE, "../out"), ("store/a", tarfile.FIFOTYPE, "")):
            with tarfile.open(self.folder / "tools.tar", "w") as box:
                m = tarfile.TarInfo(name)
                m.type, m.linkname = kind, leads
                box.addfile(m)
            lines = [l for l in (self.folder / kit.LIST).read_text().splitlines() if "tools.tar" not in l]
            (self.folder / kit.LIST).write_text("\n".join([*lines, f"{sha((self.folder / 'tools.tar').read_bytes())}  tools.tar"]) + "\n")
            with self.subTest(name + leads), self.assertRaisesRegex(ValueError, "somewhere else"):
                self.take(kit.look(self.base / "stick")["mark"])
            self.assertFalse(install.KIT.exists())


if __name__ == "__main__":
    unittest.main()
