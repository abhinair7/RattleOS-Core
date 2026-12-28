"""The example that shows the gate without the desktop does what the README says."""

import importlib.util
from pathlib import Path
import unittest

FILE = Path(__file__).resolve().parents[1] / "examples/gate/try.py"


class Example(unittest.TestCase):
    def test_only_what_a_person_allowed_reaches_the_server(self):
        spec = importlib.util.spec_from_file_location("try_gate", FILE)
        example = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(example)
        self.assertEqual(example.main(), 2)


if __name__ == "__main__":
    unittest.main()
