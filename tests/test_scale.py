"""Scale: files that can be read, readings that add up, and a pick that comes with its evidence."""

import ast
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest import mock

from launcher import scale


class ScaleTest(unittest.TestCase):
    def test_the_files_have_the_right_form(self):
        for pattern in scale.PATTERNS:
            for name, text in scale.files(pattern["id"]).items():
                with self.subTest(pattern=pattern["id"], file=name):
                    self.assertNotRegex(text, r"\{name\}|\{file\}|\t")
                    if name.endswith(".py"):
                        ast.parse(text)
                    if name.endswith(".sbatch"):
                        self.assertEqual(subprocess.run(["bash", "-n"], input=text, text=True).returncode, 0)
                    if name == "compose.yaml":  # Every door opens to this computer only, and every image has a version.
                        for port in re.findall(r'"([\d.:]+:\d+)"', text):
                            self.assertTrue(port.startswith("127.0.0.1:"), port)
                        for image in re.findall(r"image: (\S+)", text):
                            self.assertTrue(":" in image and not image.endswith(":latest"), image)

    @unittest.skipUnless(__import__("importlib.util").util.find_spec("yaml"), "PyYAML isn't here")
    def test_the_yaml_can_be_read(self):
        import yaml

        for pattern in scale.PATTERNS:
            for name, text in scale.files(pattern["id"]).items():
                if name.endswith(".yaml"):
                    for part in yaml.safe_load_all(text):
                        self.assertTrue("services" in part or {"apiVersion", "kind", "metadata", "spec"} <= set(part))

    def test_the_tightest_comes_first(self):
        calm = {"total": 16 * 2**30, "used": 0.4, "short": False, "swap": 0}
        with mock.patch.object(scale, "models", return_value=[]), mock.patch.object(scale.os, "getloadavg", return_value=(0.5, 0, 0)):
            with mock.patch.object(scale, "memory", return_value={**calm, "used": 0.97, "short": True}):
                self.assertEqual(scale.now("/")["limit"], "memory")
            with mock.patch.object(scale, "memory", return_value=calm), mock.patch.object(scale.shutil, "disk_usage", return_value=mock.Mock(used=1, total=100, free=99e9)):
                self.assertIsNone(scale.now("/")["limit"])

    def test_a_changed_file_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            ran = []
            one = scale.Scale(folder, folder, lambda *words: ran.append(words))
            place = Path(one.do({"do": "write", "id": "cache"})["folder"])
            (place / "compose.yaml").write_text("mine")
            self.assertEqual(one.do({"do": "write", "id": "cache"})["kept"], ["compose.yaml"])
            self.assertEqual((place / "compose.yaml").read_text(), "mine")
            with mock.patch.object(scale, "find", return_value=None), self.assertRaises(ValueError):
                one.do({"do": "start", "id": "cache"})
            self.assertEqual(ran, [])
            with self.assertRaises(ValueError):
                one.do({"do": "write", "id": "../out"})

    def test_a_cluster_is_read(self):
        answers = {"docker": '{"Names":"a","Image":"b","State":"running","Status":"Up"}\n', "config": "prod\n", "get": '{"items":[{"kind":"Deployment","metadata":{"name":"app","namespace":"x"},"spec":{"replicas":3},"status":{"readyReplicas":1}}]}'}
        with mock.patch.object(scale, "find", return_value="/x"), mock.patch.object(scale, "said", side_effect=lambda words, *_: answers["docker"] if words[0] == "docker" else answers[words[1]]):
            seen = scale.running()
        self.assertEqual(seen["docker"]["rows"][0]["state"], "running")
        self.assertEqual((seen["cluster"]["name"], seen["cluster"]["rows"][0]["ready"], seen["cluster"]["rows"][0]["wanted"]), ("prod", 1, 3))


if __name__ == "__main__":
    unittest.main()
