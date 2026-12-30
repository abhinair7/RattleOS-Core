'use strict';
function day(value) {
  const d = Date.parse(value + 'T00:00:00Z');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || !Number.isFinite(d) || new Date(d).toISOString().slice(0,10) !== value) throw Error('Use a valid YYYY-MM-DD date.');
  return d / 86400000;
}
function balances(raw, date) {
  const today = day(date);
  if (!raw.trim() || raw.length > 250000) throw Error('Paste up to 250,000 characters of invoice rows.');
  const rows = raw.replace(/\r\n?/g,'\n').replace(/\n+$/, '').split('\n');
  let start = rows[0].trim().toLowerCase() === 'invoice\tcustomer\tdue\tbalance\tstatus' ? 1 : 0;
  if (rows.length === start || rows.length-start > 2000) throw Error('Provide 1 to 2,000 invoices.');
  const ids = new Set(), queue = [];
  let total = 0, open = 0, held = 0;
  for (let i=start;i<rows.length;i++) {
    const fields = rows[i].split('\t').map(v=>v.trim());
    const [id,customer,due,amount,state] = fields;
    const issue = text => Error('Row ' + (i+1) + ' · ' + text);
    if (fields.length !== 5 || !id || !customer || id.length>64 || customer.length>100 || /[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/.test(id+customer)) throw issue('Check the five columns and both names.');
    const key = id.normalize('NFKC').toUpperCase();
    if (ids.has(key)) throw issue('Duplicate invoice ID. Reconcile the rows first.');
    ids.add(key);
    let late;
    try { late=today-day(due); } catch(e) { throw issue(e.message); }
    if (!/^\d{1,9}(\.\d{1,2})?$/.test(amount)) throw issue('Use a positive USD balance or zero, without commas or symbols.');
    const [units,decimals=''] = amount.split('.');
    const cents = Number(units)*100+Number(decimals.padEnd(2,'0'));
    const status = state.toLowerCase();
    if (!['open','paid','disputed'].includes(status)) throw issue('Use open, paid or disputed.');
    if (status==='paid' && cents) throw issue('A paid invoice has a balance. Verify it first.');
    if (status==='disputed') held++;
    if (status!=='open' || cents===0) continue;
    open+=cents;
    if (late<=0) continue;
    total+=cents;
    queue.push({id,customer,due,cents,late});
  }
  queue.sort((a,b)=>b.cents-a.cents || b.late-a.late);
  return {queue,total,open,held};
}
if (typeof module !== 'undefined') module.exports = balances;
