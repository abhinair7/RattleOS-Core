from pathlib import Path
import shutil
import tempfile
import unittest

from ci import quantum


class QuantumTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("rustc"), "needs rustc")
    def test_only_the_entangled_circuit_learns_what_hangs_on_both_numbers(self):
        with tempfile.TemporaryDirectory() as folder:
            table = quantum.run(folder)
        self.assertEqual(len(table), 6)
        self.assertGreater(table["sides", "entangled"][1], 0.9)   # Its worst seed.
        self.assertLess(table["sides", "apart"][2], 0.65)         # Without entangling gates even its best is a coin.
        self.assertGreater(table["circle", "apart"][0], 0.9)      # Where the numbers add up, it doesn't need them.

    @unittest.skipUnless(quantum.ANTT.is_file(), "needs Rattle's proof checker")
    def test_the_gate_proofs_are_admitted_and_a_wrong_gate_is_not(self):
        proofs = (Path(__file__).resolve().parents[1] / "quantum/Circuit.antt").read_text()
        self.assertTrue(quantum.prove(proofs))
        self.assertFalse(quantum.prove(proofs.replace("after one t = flip t", "after one t = one")))
