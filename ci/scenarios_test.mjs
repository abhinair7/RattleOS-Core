import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
const load = (file, fn) => runInNewContext(readFileSync(new URL('../launcher/page/' + file, import.meta.url), 'utf8') + '\n' + fn, {});
const exposure = load('reports.js', 'priceExposure');
const routes = [{ answers: 5, cost: 4, uncosted: 1 }, { answers: 3, cost: null, uncosted: 3 }, { answers: 2, cost: 0, uncosted: 0 }];
const summary = exposure(routes, new Set([0, 1]), 25);
assert.equal(summary.total, 10);
assert.equal(summary.affected, 8);
assert.equal(summary.before, 4);
assert.equal(summary.after, 5);
assert.equal(summary.missing, 4);
assert.equal(exposure(routes, new Set([1]), 50).after, null);
assert.equal(exposure(routes, new Set([2]), 50).after, 0);
assert.equal(exposure(routes, new Set([0]), -100).after, 0);
assert.equal(exposure(routes, new Set([0]), -101), null);
assert.equal(exposure(routes, new Set([0]), NaN), null);
const paths = load('supply.js', 'supplierPaths');
const records = {
  materials: [
    { name: 'Oak', offers: [{supplier: 'A'}, {supplier: 'B'}], goes_into: [{product: 'Desk'}] },
    { name: 'Glue', offers: [], goes_into: [{product: 'Desk'}] },
    { name: 'Ink', offers: [{supplier: 'B'}], goes_into: [] }
  ],
  purchases: ['open','cancelled','received'].map(status => ({status, supplier:'A', lines:[
    {material:'Glue', quantity:5, good:2}, {material:'Glue', quantity:2, good:1}]})),
  orders: ['open','shipped','cancelled'].map((status,id) => ({status,id,lines:[{product:'Desk'},{product:'Desk'}]}))
};
const original = JSON.stringify(records);
const rows = paths(records,'A');
assert.equal(rows.length, 2);
assert.deepEqual([...rows[0].alternatives], ['B']);
assert.equal(rows[1].pending, 4);
assert.deepEqual([...rows[1].paths[0].orders], [0]);
assert.equal(paths(records, 'Unknown').length, 0);
assert.equal(JSON.stringify(records), original);
console.log('Price, outage, supplier dependency and read-only checks passed');
