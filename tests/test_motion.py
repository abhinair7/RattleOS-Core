"""Exercise the educational motion calculation and invalidate stale results without a browser."""
import shutil
import subprocess
from pathlib import Path
import unittest


@unittest.skipUnless(shutil.which("node"), "Node is needed for desktop JS tests")
class MotionTests(unittest.TestCase):
    def test_stopping_bounds_and_inputs(self):
        script = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const box = {h(tag, props, ...kids) {
  return {tag, kids, value: tag === 'select' ? 'cart' : '', ...props, replaceChildren(...children) { this.kids = children; }};
}};
vm.createContext(box);
vm.runInContext(fs.readFileSync('launcher/page/motion.js','utf8'), box);
const cart = {speed:'1.5', delay:'0.5', decel:'1', clearance:'2.5'};
const test = changes => box.motionBound('cart', {...cart,...changes});
assert.equal(test({}).distance,1875n);
assert.equal(test({speed:'0'}).distance,0n);
assert.equal(test({clearance:'1.875'}).margin,0n);
assert.equal(test({speed:'0.001',delay:'0'}).distance,1n);
assert.equal(test({speed:'3',delay:'30',decel:'0.001'}).distance,4590000n);
for (const value of ['','NaN','Infinity','-1','3.001','0.0001','1e2',' 1',null]) {
  assert.throws(()=>test({speed:value}));
}
for (const changes of [{delay:'31'},{decel:'0'},{clearance:'501'}]) assert.throws(()=>test(changes));
const space = {speed:'0.1',delay:'2',force:'0.2',mass:'100',clearance:'2.5'};
assert.equal(box.motionBound('space', space).margin,-200n);
for (const changes of [{force:'0'},{mass:'0'},{speed:'0.501'}]) {
  assert.throws(()=>box.motionBound('space',{...space,...changes}));
}
assert.throws(()=>box.motionBound('other', cart));
const ore = box.mineralYield([100,8,10,30,.5,5,80]);
assert.equal(ore.limiting,'energy');
assert.ok(Math.abs(ore.recovered-2.4)<1e-10);
assert.throws(()=>box.mineralYield([100,8,10,30,0,5,80]));
assert.throws(()=>box.mineralYield([100,8,10,30,.5,101,80]));
const lab = box.motionLab();
const [, , label, , fields, run, status] = lab.kids;
run.onclick();
assert.match(status.kids[1].kids[0],/Stopping distance 1.875 m/);
const select = label.kids[1];
select.value = 'space';
select.onchange();
assert.equal(status.kids.length,0);
run.onclick();
assert.equal(status.kids[0].kids[0],'Clearance exceeded');
const speed = fields.kids[0].kids[1];
speed.value=''; speed.oninput();
assert.equal(status.kids.length,0);
run.onclick();
assert.match(status.kids[0].kids[0], /Speed in m\/s requires/);
"""
        checked = subprocess.run(["node", "-e", script], cwd=Path(__file__).resolve().parents[1],
                                 capture_output=True, text=True, timeout=15)
        self.assertEqual(checked.returncode, 0, checked.stderr)
