/* The company behind the page. It runs here, beside the page, so that the page never stands still. */
import { loadPyodide } from './python/pyodide.mjs';
import { open } from './company.js';

const bytes = async name => { const r = await fetch(name); if (!r.ok) throw Error(`${name} is missing.`); return r.arrayBuffer(); };
const ready = Promise.all([loadPyodide({ indexURL: new URL('./python/', import.meta.url).href }), bytes('mellobell.zip'), bytes('engine.wasm').then(b => WebAssembly.compile(b))]).then(parts => open(...parts));
ready.then(() => postMessage({ ready: true }), error => postMessage({ failed: String(error?.message || error) }));
onmessage = async ({ data: { id, ...body } }) => {
  try { postMessage({ id, answer: (await ready)(body) }); } catch { postMessage({ id, answer: { wrong: 'I stumbled over that one. Try it in other words.' } }); }
};
