/* Opens the finished page's company in Node and asks it, before it is published: node site/try.mjs FOLDER */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { open } from './company.js';

process.on('uncaughtException', e => { console.log('WRONG', String(e?.message || e).slice(-1500)); process.exitCode = 1; });  // Node would print a whole file of Pyodide around it.
const at = resolve(process.argv[2]), { loadPyodide } = await import(`${at}/python/pyodide.mjs`);
const ask = await open(await loadPyodide({ indexURL: `${at}/python/` }), new Uint8Array(readFileSync(`${at}/mellobell.zip`)).buffer, await WebAssembly.compile(readFileSync(`${at}/engine.wasm`)));
const offered = [...readFileSync(`${at}/page.js`, 'utf8').matchAll(/'([A-Z][^']+\?|Build a [^']+)'/g)].map(m => m[1]);
let wrong = offered.length < 12;
for (const text of [...offered, 'What is our revenue?', 'Is Mill 2 running?', 'hi']) {
  const a = ask({ do: 'talk', text }), said = a.say || a.crew?.say; if (!said) wrong = true;
  console.log(said ? 'ok   ' : 'WRONG', text, '=>', String(said || a.wrong).slice(0, 110));
}
for (const d of ask({ do: 'drawers' }).drawers) if (ask({ do: 'drawer', drawer: d.id }).table.length !== d.count) { wrong = true; console.log('WRONG', d.name); }
process.exitCode = wrong ? 1 : 0;
