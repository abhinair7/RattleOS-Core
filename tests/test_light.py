"""How Mello behaves towards somebody: it looks at them and at what they write, bows at a yes, presses nobody, and shows a specialist only if it asked one."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

PAGE = Path(__file__).resolve().parents[1] / "launcher/page"
STAGE = """const heard = {}; globalThis.matchMedia = () => ({ matches: false }); globalThis.addEventListener = (name, f) => { heard[name] = f; }; globalThis.requestAnimationFrame = () => 0;
"""
RUN = """
const run = (seconds, t = 0) => { for (let i = 0; i < seconds * 30; i++) { looks(sight, t + i / 30, 1 / 30); step(sight, 1 / 30); } };
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class Light(unittest.TestCase):
    def js(self, body):
        code = STAGE + (PAGE / "light.js").read_text() + RUN + f"console.log(JSON.stringify((() => {{ {body} }})()));"
        return json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True, timeout=20).stdout)

    def test_it_looks_at_you_and_at_what_you_write(self):
        far, down, after = self.js("""mood('rest'); let far = 0; for (let n = 0; n < 60; n++) { run(1, n); far = Math.max(far, Math.hypot(...sight.gaze)); }
            heard.input({ target: { closest: () => true } }); run(.8); const down = sight.gaze[1]; run(6); return [far, down, Math.hypot(...sight.gaze)];""")
        self.assertLess(far, .2)  # At rest it doesn't look about the room.
        self.assertGreater(down, .8)
        self.assertLess(after, .2)

    def test_it_bows_and_comes_up_again(self):
        low, end = self.js("mood('rest'); nod(); const bow = () => Math.sin(Math.PI * sight.dip); let low = 0; for (let i = 0; i < 30; i++) { step(sight, 1 / 30); low = Math.max(low, bow()); } return [low, bow()];")
        self.assertGreater(low, .95)
        self.assertLess(end, .01)

    def test_only_who_was_asked_is_there(self):
        nobody, three, gone = self.js("mood('think'); run(3); const nobody = sight.apart; sight.heard = 3; run(3); const three = sight.apart; mood('speak'); run(3); return [nobody, three, sight.apart];")
        self.assertEqual(nobody, 0)
        self.assertGreater(three, .95)
        self.assertLess(gone, .01)  # When it answers, they are one again.

    def test_it_looks_at_whoever_speaks(self):
        self.assertTrue(self.js("""mood('think'); sight.heard = 2; const right = []; for (let i = 0; i < 300; i++) { const t = i / 30; looks(sight, t, 1 / 30); step(sight, 1 / 30); const a = turnOf(sight, 0, t), b = turnOf(sight, 1, t); if (Math.max(a, b) > .9) right.push((sight.gaze[0] > 0) === (a > b)); }
            return right.length > 20 && right.every(Boolean);"""))

    def test_everybody_fits_on_a_phone(self):
        for wide, high in ((375, 812), (320, 568), (932, 1180), (1440, 900)):
            out = self.js(f"const {{ x, r }} = stands({{ classList: {{ contains: () => false }}, dataset: {{}} }}, {wide}, {high}); return SEATS.map((_, i) => [Math.abs(seat(i, r, x)[0]) + r * .36, x, Math.abs(seat(i, r, x)[0]) - r * .36 > r * .9]);")
            for reach, half, apart in out:
                self.assertLessEqual(reach, half, (wide, high))
                self.assertTrue(apart, (wide, high))  # And nobody stands in front of it.

    def test_a_question_waits_and_a_yes_gets_a_bow(self):
        self.assertRegex((PAGE / "reply.js").read_text(), r"mood\(/\\\?\$/\.test\(words\.trim\(\)\) \? 'wait' : 'rest'\)")
        self.assertIn("if (root && YES.test(t)) nod();", (PAGE / "home.js").read_text())


if __name__ == "__main__":
    unittest.main()
