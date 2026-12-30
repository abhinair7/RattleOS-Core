// Opens each page of a folder in Chrome, without scripts from elsewhere, and counts what holds on it. See words.py.
import { spawn } from 'node:child_process'; import { mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'; import { tmpdir } from 'node:os'; import { join, resolve } from 'node:path';
const folder = resolve(process.argv[2]), dir = mkdtempSync(join(tmpdir(), 'words-')), chrome = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const c = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${dir}`, '--no-first-run', '--host-resolver-rules=MAP * 127.0.0.1:9', 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const ws = await new Promise(r => { let b = ''; c.stderr.on('data', d => { b += d; const m = b.match(/ws:\/\/\S+/); if (m) r(m[0]); }); });
const tab = (await (await fetch('http://' + new URL(ws).host + '/json')).json()).find(t => t.type === 'page'), s = new WebSocket(tab.webSocketDebuggerUrl); await new Promise(r => { s.onopen = r; });
let n = 0; const wait = new Map(); s.onmessage = e => { const m = JSON.parse(e.data); if (m.id) wait.get(m.id)(m); };
const cdp = (method, params = {}) => new Promise(r => { wait.set(++n, r); s.send(JSON.stringify({ id: n, method, params })); }), nap = t => new Promise(r => setTimeout(r, t));
const run = async f => (await cdp('Runtime.evaluate', { expression: `(${f})()`, returnByValue: true })).result.result.value;
const wide = width => cdp('Emulation.setDeviceMetricsOverride', { width, height: 900, deviceScaleFactor: 1, mobile: false });
const LOOK = () => {
  const seen = [...document.body.querySelectorAll('*')].filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden'), css = e => getComputedStyle(e);
  const texts = seen.filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())), px = v => parseFloat(v) || 0;
  const rgb = v => { const m = v.match(/[\d.]+/g)?.map(Number) || [0, 0, 0, 0]; return m.length < 4 ? [...m, 1] : m; }, lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
  const behind = e => { for (; e; e = e.parentElement) { if (css(e).backgroundImage !== 'none') return null; const c = rgb(css(e).backgroundColor); if (c[3] === 1) return c; } return [255, 255, 255, 1]; };
  const faint = texts.filter(e => { const b = behind(e), f = rgb(css(e).color); if (!b) return false; const [x, y] = [lum(b.slice(0, 3)), lum(f.slice(0, 3))].sort((p, q) => q - p); return (x + .05) / (y + .05) < (px(css(e).fontSize) >= 24 ? 3 : 4.5); });
  const cells = [...document.querySelectorAll('td')].filter(e => /^[-+$€£]?\s?[\d.,]+\s?%?$/.test(e.textContent.trim())), steps = seen.flatMap(e => ['paddingTop', 'paddingLeft', 'marginTop', 'marginBottom', 'rowGap'].map(k => px(css(e)[k]))).filter(v => v > 0);
  const press = seen.filter(e => e.matches('button,input,select,a[href]') || e.onclick);
  const rules = [...document.styleSheets].flatMap(x => { try { return [...x.cssRules].map(r => r.cssText); } catch { return []; } }).join(' ');
  return {
    'Text can be read': !faint.length,
    'Few type sizes': new Set(texts.map(e => Math.round(px(css(e).fontSize)))).size <= 6,
    'One scale of distances': steps.length > 0 && steps.filter(v => v % 4 === 0).length / steps.length >= .95,
    'Digits line up': cells.length ? cells.every(e => /right|end/.test(css(e).textAlign) && css(e).fontVariantNumeric.includes('tabular-nums')) : null,
    'Says from when it is': /\b(as of|updated|last (update|sync|refresh)|data from)\b/i.test(document.body.innerText),
    'One heading, one main part': document.querySelectorAll('h1').length === 1 && !!document.querySelector('main'),
    'Focus can be seen': /:focus/.test(rules) && !/:focus[^{]*\{[^}]*outline: (none|0)[^}]*\}/.test(rules.replace(/box-shadow/g, '')),
    'Everything to press is a button or link': press.every(e => e.matches('button,input,select,a[href]')),
    'Less motion for who wants it': /prefers-reduced-motion/.test(rules),
  };
};
const PHONE = () => ({ 'Fits a phone': document.documentElement.scrollWidth <= 376, 'Fingers hit it': [...document.querySelectorAll('button,select,input,nav a')].filter(e => e.getClientRects().length).every(e => e.getBoundingClientRect().height >= 43.5) });
await cdp('Page.enable'); await cdp('Runtime.enable'); const sum = {}, table = {};
for (const f of readdirSync(folder).filter(f => f.endsWith('.html')).sort()) {
  const way = f.split('-')[1].slice(0, -5); await wide(1280); await cdp('Page.navigate', { url: `file://${join(folder, f)}` }); await nap(900); const a = await run(LOOK);
  writeFileSync(join(folder, f.replace('.html', '.jpg')), Buffer.from((await cdp('Page.captureScreenshot', { format: 'jpeg', quality: 80 })).result.data, 'base64')); await wide(375); await nap(300);
  const all = { ...a, ...await run(PHONE) }, counted = Object.values(all).filter(v => v !== null); console.log(f, `${counted.filter(Boolean).length} of ${counted.length}`); (sum[way] ||= []).push(counted.filter(Boolean).length / counted.length);
  for (const [k, v] of Object.entries(all)) if (v !== null) { const t = (table[k] ||= {}), w = (t[way] ||= [0, 0]); w[0] += v; w[1]++; }
}
for (const [k, t] of Object.entries(table)) console.log(k.padEnd(42), Object.entries(t).map(([w, [x, y]]) => `${w} ${x} of ${y}`).join(', '));
await cdp('Browser.close').catch(() => {}); setTimeout(() => { rmSync(dir, { recursive: true, force: true }); process.exit(0); }, 400);
