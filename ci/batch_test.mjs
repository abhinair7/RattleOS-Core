// Run with node ci/batch_test.mjs. No browser, customer data or service needed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
const source = readFileSync(new URL('../launcher/page/ledger.js', import.meta.url), 'utf8');
const batch = runInNewContext(source + '\nbatchWindow', { list3: () => {} });
const [normal, rush] = batch(30, 60, 20, 3, 2);
assert.equal(normal.start, 5);
assert.equal(rush.start, -1);
assert.equal(rush.short, 0);
assert.equal(batch(2, 60, 3, 2, 0)[0].short, 3);
assert.equal(batch(0, 120, 1, 0, 0)[1].short, 3);
for (const n of [0, -1, 2.5, NaN, Infinity]) assert.equal(batch(9, n, 20, 3, 0), null);
for (let count = 0; count < 200; count++) {
  for (const rate of [1, 7, 13, 51, 100]) {
    const [a, b] = batch(count, rate, 10, 4, 3);
    assert.ok(b.start <= a.start && b.short >= a.short);
    assert.ok(a.empty * rate <= count * 60 && (a.empty + 1) * rate > count * 60);
  }
}
console.log('1,000 demand comparisons passed');
