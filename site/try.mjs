/* Opens the finished page's company in Node and asks it the whole morning, before it is published: node site/try.mjs FOLDER */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { open } from './company.js';

process.on('uncaughtException', e => { console.log('WRONG', String(e?.message || e).slice(-1500)); process.exitCode = 1; });  // Node would print a whole file of Pyodide around it.
const at = resolve(process.argv[2]), { loadPyodide } = await import(`${at}/python/pyodide.mjs`);
const ask = await open(await loadPyodide({ indexURL: `${at}/python/` }), new Uint8Array(readFileSync(`${at}/mellobell.zip`)).buffer, await WebAssembly.compile(readFileSync(`${at}/engine.wasm`)));
const { MORE, MORNING } = await import(`${at}/session.js`);
let wrong = false, approve = '';
const bills = ask({ do: 'drawer', drawer: 'invoice' }), owing = bills.table.filter(r => r[bills.head.indexOf('Status')] === 'overdue'), late = owing[0]?.[0];
const orders = ask({ do: 'drawer', drawer: 'order' }), first = ask({ do: 'talk', text: 'Who should I chase first?' }).table[0][0], held = orders.table.find(r => r[orders.head.indexOf('Status')] === 'open' && r[1] === first)?.[0];
for (const step of [...MORNING, ...MORE, 'hi']) {
  const text = step.replace('{late}', late).replace('{held}', held).replace('{approve}', approve), a = ask({ do: 'talk', text });
  const good = !!a.say && !/didn.t understand|don.t say/i.test(a.say) && (!step.startsWith('Mark') || !!a.card) && (!step.startsWith('Ship') || !!a.against) && (!step.startsWith('But') || a.waiting) && (step !== 'Yes' || a.changed) && (step !== '{approve}' || /^Done/.test(a.say)) && (!step.startsWith('Email') || !!a.letter);
  approve = `${a.say || ''}`.match(/approve \d+/)?.[0] || approve; wrong ||= !good;
  console.log(good ? 'ok   ' : 'WRONG', text, '=>', String(a.say || a.wrong).slice(0, 110));
}
for (const d of ask({ do: 'drawers' }).drawers) if (ask({ do: 'drawer', drawer: d.id }).table.length !== d.count) { wrong = true; console.log('WRONG', d.name); }
process.exitCode = wrong ? 1 : 0;
