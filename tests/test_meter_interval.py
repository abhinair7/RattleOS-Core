"""Exercise the same register arithmetic as the desktop, independently of the UI."""
from pathlib import Path
import shutil
import subprocess
import unittest


@unittest.skipUnless(shutil.which("node"), "Requires Node.js")
class MeterIntervalTests(unittest.TestCase):
    def test_registers_and_limits(self):
        script = (Path(__file__).resolve().parents[1] / "launcher/page/compute.js").read_text()
        subprocess.run(["node"], text=True, check=True, input=script + r"""
const assert = require('node:assert/strict');
assert.deepEqual(meterInterval('47235','48310','100','1000'), {total:1075, average:10.75, difference:75});
assert.deepEqual(meterInterval('8.9','10.1','2'), {total:1.2, average:0.6, difference:null});
assert.equal(meterInterval('0.1','0.3','1','0.2').difference, 0);
assert.equal(meterInterval('1','1','2','0').difference, 0);
assert.equal(meterInterval('1','2','1','2').difference, -1);
assert.equal(meterInterval('999999999999.998','999999999999.999','1').total, 0.001);
assert.throws(() => meterInterval('10','9','1'), /lower/);
for (const invalid of ['-1', '0.0001', '1,500', 'NaN', '1e3', 'Infinity', '1000000000000']) {
  assert.throws(() => meterInterval('0',invalid,'1'));
  assert.throws(() => meterInterval('0','1','1',invalid));
}
for (const hours of ['0', '', '-1', 'NaN', '1e100', '0.0001'])
  assert.throws(() => meterInterval('1','2',hours));
""")
