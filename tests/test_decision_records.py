"""Exercise the real browser CSV reader in Node without a server or packages."""
from pathlib import Path
import shutil
import subprocess
import unittest


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "decision"
PREPARE = r"""
const assert = require('node:assert/strict');
const csv = require('node:fs').readFileSync('ledger.csv', 'utf8');
const lines = csv.trimEnd().split('\n');
const first = lines[1].split(',');
function change(index, value) {
  const copy = first.slice();
  copy[index] = value;
  return [lines[0], copy.join(','), ...lines.slice(2)].join('\n');
}
"""


@unittest.skipUnless(shutil.which("node"), "install Node to exercise the offline CSV reader")
class Ledger(unittest.TestCase):
    def check_script(self, script):
        code = (EXAMPLE / "records.js").read_text(encoding="utf-8") + PREPARE + script
        result = subprocess.run(["node", "-"], input=code, cwd=EXAMPLE, capture_output=True,
                                encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_example_and_case_conversion(self):
        self.check_script(r"""
const rows = readLedger(csv);
assert.equal(rows.length, 98);
assert.deepEqual(rows[97], {date:'2026-12-27', demand:188, stock:8, unit:'CASE',
                             pack_size:12, priceCents:18000, units:96});
assert(rows.some(row => row.unit === 'EACH' && row.stock === row.units));
assert(rows.every(row => row.demand >= 180 && row.demand <= 250));
assert.equal(readLedger(change(5,'0.29'))[0].priceCents, 29);
assert.equal(readLedger(change(5,'0.1'))[0].priceCents, 10);
assert.equal(readLedger(change(1,'0'))[0].demand, 0);
assert.equal(readLedger(change(2,'0'))[0].units, 0);
""")

    def test_quoted_reordered_and_unsorted_csv(self):
        self.check_script(r"""
const reverse = [lines[0], ...lines.slice(1).reverse()];
const quoted = reverse.map(line => line.split(',').reverse().map(v => ' "' + v + '" ').join(','));
assert.deepEqual(readLedger('\uFEFF' + quoted.join('\r\n') + '\r\n'), readLedger(csv));
assert.deepEqual(readLedger(reverse.join('\r')), readLedger(csv));
""")

    def test_columns_dates_and_quoting(self):
        self.check_script(r"""
assert.throws(() => readLedger(csv.replace('price','unit')), /headings/);
assert.throws(() => readLedger(csv.replace('demand','email')), /headings/);
assert.throws(() => readLedger(csv.replace('price','price,email')), /columns/);
assert.throws(() => readLedger(csv + lines[1]), /Duplicate/);
assert.throws(() => readLedger(lines.filter((_,i) => i !== 12).join('\n')), /Missing/);
assert.throws(() => readLedger(csv + '\n'), /blank/);
for (let i=0; i<6; i++) assert.throws(() => readLedger(change(i,'')), /six/);
for (const value of ['2026-02-29', '2026-11-31', '2026-13-01', '2026-9-21', '0000-01-01']) {
  assert.throws(() => readLedger(change(0, value)), /calendar/);
}
for (const value of ['"123','12"3','"123"x','"1""23"', '"12,3"', '"12\n3"']) {
  assert.throws(() => readLedger(change(1, value)));
}
""")

    def test_limits_and_calendar_boundaries(self):
        self.check_script(r"""
const days = n => [lines[0], ...Array.from({length:n}, (_,i) =>
  new Date(Date.UTC(2024,1,1+i)).toISOString().slice(0,10) + ',0,100,CASE,10000,1000000.00')].join('\n');
assert.equal(readLedger(days(40)).length, 40);
assert.equal(readLedger(days(2500))[2499].units, 1000000);
assert.throws(() => readLedger(days(39)), /40/);
assert.throws(() => readLedger(days(2501)), /2,500/);
assert.throws(() => readLedger('x'.repeat(1000001)), /1 MB/);
assert.throws(() => readLedger(change(3,'BOX')), /EACH/);
assert.throws(() => readLedger(change(4,'0')), /pack size/);
assert.throws(() => readLedger(change(4,'10001')), /pack size/);
assert.throws(() => readLedger(change(2,'90000')), /conversion/);
for (const i of [1,2,4,5]) {
  for (const v of ['1e3','-1','1.001','NaN','Infinity','1000001','=1+1','alex@example.com']) {
    assert.throws(() => readLedger(change(i, v)), error => !error.message.includes(v));
  }
}
assert.throws(() => readLedger(change(5,'0')), /price/);
assert.throws(() => readLedger(change(5,'1000000.01')), /price/);
""")
