/* Opens the company: Python with the code of Rattle OS, and the engine's question reader. worker.js uses it in a browser, and try.mjs before anything is published. */
export async function open(python, code, reader) {
  let e; const fresh = () => { e = new WebAssembly.Instance(reader, {}).exports; }; fresh();
  const engine = text => {
    const asked = new TextEncoder().encode(text);
    try {
      const at = e.room(asked.length); new Uint8Array(e.memory.buffer, at, asked.length).set(asked);
      const long = e.answer(); return new TextDecoder().decode(new Uint8Array(e.memory.buffer, e.said(), long));
    } catch { fresh(); return '{}'; }  // One question it stumbles over doesn't take the next ones with it.
  };
  python.unpackArchive(code, 'zip', { extractDir: '/home/pyodide/mellobell' });
  const ask = python.runPython('import sys; sys.path[:0] = ["/home/pyodide/mellobell/site", "/home/pyodide/mellobell"]; import company; company.begin')('/home/pyodide/company', engine);
  return body => JSON.parse(ask(JSON.stringify(body)));
}
