"""Exercise the portable demand comparison in a JS context with no browser or network."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Node is needed for the portable forecast tests")
class DecisionEngineTests(unittest.TestCase):
    def test_forecast_and_time_boundaries(self):
        script = r"""
const assert = require('node:assert/strict');
const src = require('node:fs').readFileSync('examples/decision/engine.js', 'utf8');
const run = require('node:vm').runInNewContext(src + '\nforecastDemand');
const trend = Object.freeze(Array.from({length:60}, (_, i) => i + 1));
const r = run(trend);
assert.deepEqual(run(trend), r);
assert.deepEqual([r.trainRows, r.validationRows, r.testRows], [36,12,12]);
assert.equal(r.method, 'Ridge regression');
assert.ok(Math.abs(r.estimate - 60.79389313) < 1e-7);
assert.ok(Math.abs(r.methods[3].test - 0.21627749) < 1e-7);
assert.equal(r.methods[0].test, 1);
assert.equal(r.methods[1].test, 7);
assert.equal(r.methods[2].test, 4);
assert.equal(r.errors.length, 12);
assert.ok(r.errors.every(e => e > 0));
assert.ok(Math.abs(r.methods[3].test - r.errors.reduce((a,b) => a+Math.abs(b),0)/12) < 1e-12);
const weekly = trend.map((_,i) => i % 7);
const good = run(weekly);
assert.equal(good.estimate, 4);
assert.equal(good.method, 'Same day last week');
assert.ok(good.errors.every(e => e === 0));
const shift = run(weekly.map((v,i) => i < 48 ? v : 18));
assert.equal(shift.selected,good.selected);
assert.deepEqual(shift.methods.map(m => m.validation),good.methods.map(m => m.validation));
assert.equal(shift.method,shift.baseline);
assert.equal(shift.estimate,18);
assert.deepEqual(Array.from(shift.errors),[13, ...Array(11).fill(0)]);
assert.match(shift.warning,/No improvement/);
const falling = run(weekly.map((v,i)=>i < 48 ? v : 0));
assert.equal(falling.errors[0], -5);
const constant = run(Array(40).fill(0));
assert.equal(constant.method,constant.baseline);
assert.equal(constant.estimate,0);
for (const values of [Array(2500).fill(Number.MAX_VALUE), Array.from({length:43}, (_,i) =>
  i < 34 ? Number.MIN_VALUE : (i%2)*Number.MAX_VALUE)]) {
  const out = run(values);
  assert.equal(out.trainRows + out.validationRows + out.testRows, values.length);
  assert.ok(Number.isFinite(out.estimate) && out.estimate >= 0);
  assert.ok(out.methods.every(m => Number.isFinite(m.validation) && Number.isFinite(m.test)));
}
for (const input of [null, 'history', [], Array(39).fill(1), Array(2501).fill(1), Array(45)])
  assert.throws(()=>run(input));
for (const v of [null, NaN, -1, Infinity, false, '10', undefined])
  assert.throws(()=>run([...trend, v]));
"""
        out = subprocess.run(["node", "-e", script], cwd=Path(__file__).resolve().parents[1],
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(out.returncode, 0, out.stderr)
