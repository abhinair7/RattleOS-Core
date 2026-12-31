"""The arithmetic of a board against published figures and against a second way to work it out."""
from math import cosh, log, pi, sqrt
import unittest

from launcher import circuits


def said(text):
    return circuits.answer(text)["say"]


class Circuits(unittest.TestCase):
    def test_tracks_against_the_curves_of_ipc_2221(self):
        self.assertAlmostEqual(circuits.width(1, 10, circuits.OZ) / circuits.MIL, 11.8, delta=.3)  # The published 1 A at 10 °C on 1 oz outside.
        self.assertAlmostEqual(circuits.width(1, 10, circuits.OZ, True) / circuits.width(1, 10, circuits.OZ), 2.6, delta=.01)
        for amps in (.3, 2, 9):
            w = circuits.width(amps, 20, circuits.OZ)
            self.assertAlmostEqual(circuits.carries(w * circuits.OZ, 20), amps, places=9)

    def test_impedance_against_the_exact_limits(self):
        wide, _ = circuits.microstrip(100, 1, 1.0)  # Far wider than high, it is a plate and its ground, with a little more at the edges.
        self.assertTrue(.9 < wide / (376.73 / 100) < 1)
        narrow, _ = circuits.microstrip(.01, 1, 1.0)  # Far narrower, it is a wire above its ground.
        self.assertAlmostEqual(narrow / (60 * log(8 / .01)), 1, delta=.001)
        for r in (.2, .5, 1, 2):  # A second formula for a line between two planes, good to a few parts in a million.
            k = 1 / cosh(pi * r / 2)
            other = sqrt(1 - k * k)
            ratio = log(2 * (1 + sqrt(other)) / (1 - sqrt(other))) / pi if other > sqrt(.5) else pi / log(2 * (1 + sqrt(k)) / (1 - sqrt(k)))
            self.assertAlmostEqual(circuits.stripline(r, 1, 1.0)[0] / (30 * pi / ratio), 1, delta=1e-4)
        self.assertAlmostEqual(circuits.microstrip(2.95, 1.5, 4.3)[0], 50, delta=1.5)  # The well-known 3 mm on a board of 1.5 mm.

    def test_what_it_answers(self):
        for text, start in (("How many vias do I need for 5 A?", "Use 6 vias"), ("Which resistor for a red LED at 5 V, 2 V drop and 10 mA?", "300 Ω"), ("RC low pass with 10k and 100nF, what is the cutoff?", "159 Hz"),
                            ("Voltage divider from 12V to 3.3V with 10k below", "27 kΩ on top"), ("Buck converter 24V to 5V at 3A, 500 kHz. Which inductor?", "9.1 µH"), ("Load capacitors for a crystal with 12 pF load?", "Two of 15 pF"),
                            ("LDO from 5V to 3.3V at 500 mA with 60 °C/W at 40°C, how hot?", "It turns 850 mW into heat and gets 91 °C"), ("Which pull-up for I2C at 400 kHz, 3.3 V and 200 pF?", "1.3 kΩ")):
            self.assertTrue(said(text).startswith(start), (text, said(text)))
        w = float(said("How wide is a 50 ohm microstrip 0.2 mm above the plane?").split()[2]) / 1000
        self.assertAlmostEqual(circuits.microstrip(w, .2e-3, 4.3)[0], 50, delta=.2)

    def test_what_is_missing_is_asked_for_and_what_is_left_over_is_said(self):
        self.assertIn("I still need the current", said("How wide does a trace have to be at 10 °C rise?"))
        self.assertIn("I didn’t use 47 pF", circuits.answer("Which resistor for an LED at 5 V, 2 V drop, 10 mA and 47 pF?")["how"])
        for text in ("Which machine stopped?", "Lathe 3 stopped at 5 V", "How long will the batteries last in stock?", "Order 25 Carbon fiber prepreg from Pallas Composites", "Create an order for 40 crystal filters"):
            self.assertIsNone(circuits.answer(text), text)


if __name__ == "__main__":
    unittest.main()
