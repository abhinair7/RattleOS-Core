"""Local JS checks of opportunity estimates and exact approval button binding.

These exercise page functions with a minimal DOM stub, not a browser or real model.
"""
import shutil
import subprocess
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("node"), "Node is needed for desktop JS tests")
class HomeTests(unittest.TestCase):
    def test_pilots_and_approval_binding(self):
        script = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const calls = [], undone = [], notices = [];
const box = {
  calm: true, h: (tag, props, ...kids) => ({tag, props, kids, focus() {}}),
  asked: () => null, button: (label, fn) => ({label, fn}),
  api: async (path, body) => { calls.push(body); return {done:'Saved', all:[body.id]}; },
  ways: a => a, refresh: async () => {}, undoable: [],
  takeBack: async a => undone.push(...a), toast: m => notices.push(m)
};
vm.createContext(box);
vm.runInContext(fs.readFileSync('launcher/page/home.js','utf8'), box);
(async () => {
  const evaluate = s => vm.runInContext(s, box);
  assert.equal(evaluate('homeOpportunity({})'), null);
  assert.equal(evaluate('homeExposure({})'), null);
  const issue = evaluate('homeExposure({summary:{needs:[{kind:"ship",money:900,orders:[4]},{kind:"owed",money:300,invoices:[7]},{kind:"part",money:600,orders:[2]},{kind:"late",money:600,orders:[2]}]}})');
  assert.equal(issue.cents,600); assert.equal(issue.app,'supply');
  assert.equal(evaluate('homeExposure({summary:{needs:[{kind:"owed",money:300,invoices:[7]}]}}).app'), 'invoices');
  assert.equal(evaluate('homeExposure({summary:{needs:[{kind:"owed",money:300,invoices:[]}]}})'),null);
  assert.equal(evaluate('attentionLine({})'), '');
  assert.match(evaluate('attentionLine({decisions:3})'), /3 decisions/);
  assert.match(evaluate('attentionLine({stopped:true,decisions:3})'), /paused/);
  assert.match(evaluate('attentionLine({uncertain:1,decisions:3})'), /unconfirmed/);
  const goals = evaluate('homeGoals({})');
  assert.equal(goals.kids[1].kids[0].length, 7);
  assert.equal(goals.kids[1].kids[0][0].props['aria-label'], 'Monthly findings from emails');
  assert.equal(evaluate('homeOpportunity({company:{},materials:[{}]}).app'), 'supply');
  assert.equal(evaluate('homeOpportunity({company:{}}).app'), 'industry');
  assert.match(evaluate('homeOpportunity({company:{},customers:[{}],orders:[{},{}]}).reason'), /1 customer records and 2 orders/);
  assert.match(evaluate('homeOpportunity({company:{},customers:[{}]}).task'), /Never contact a customer/);
  const m = evaluate('homeInference(1000,3000,120,15,60,1,5)');
  assert.equal(m.tokens,3120000); assert.equal(m.local,8);
  assert.equal(m.cloud,2); assert.equal(m.cost,3.6);
  function proposal(id) {
    let visible;
    box.proposed({id,label:id}, (...v) => {visible=v;}, ()=>{});
    const [yes,no] = visible[2].kids;
    return {yes,no, visible:()=>visible};
  }
  const old = proposal('old'), current = proposal('current');
  await old.yes.fn();
  assert.equal(calls.length,0);
  await Promise.all([current.yes.fn(),current.no.fn()]);
  assert.equal(calls.length,1);
  assert.equal(calls[0].id,'current'); assert.equal(calls[0].yes,true);
  const oldUndo = current.visible()[1].kids[0];
  const next = proposal('next'); await next.yes.fn();
  await oldUndo.fn(); assert.equal(undone.length,0);
  await next.visible()[1].kids[0].fn(); assert.deepEqual(undone,['next']);
  box.h = (tag, props, ...kids) => ({tag, ...props, kids, value:'',
    append(...nodes){this.kids.push(...nodes);},
    replaceChildren(...nodes){this.kids=nodes;this.textContent='';}});
  let release;
  box.api = path => path.endsWith('/documents')
    ? Promise.resolve({rows:[{id:7,name:'Manual',pages:1,apps:['agents']}]})
    : new Promise(resolve => {release=resolve;});
  const [, ,load,panel,live,fields,,run,status] = box.pilotEvaluation().kids;
  await load.onclick();
  const check = panel.kids[0].kids[0];
  check.checked=true; check.onchange();
  const input=live.kids[2].kids[1], drafts=live.kids[3].kids[1].kids[1], lookup=live.kids[4], answer=live.kids[5];
  input.value='Returns?';
  const pending=lookup.onclick();
  input.value='Delivery?';input.oninput();
  release({message:'Old answer',sources:[]}); await pending;
  assert.equal(answer.kids.length,0); assert.equal(answer.textContent,'');
  const checking=lookup.onclick();
  drafts.value='Revised reply.';drafts.oninput();
  release({message:'Stale approval',sources:[]});await checking;
  assert.equal(answer.kids.length,0);assert.equal(answer.textContent,'');
  fields.kids[0].kids[1].kids[1].value='Returns?';
  const audit=run.onclick();
  check.checked=false;check.onchange();
  release({cases:[],p95_ms:{}});await audit;
  assert.equal(status.kids.length,0); assert.equal(status.textContent,'');
  assert.equal(run.disabled,true);assert.equal(lookup.disabled,true);
})().catch(e=>{console.error(e); process.exitCode=1});
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
