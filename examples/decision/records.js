'use strict';

/* One part, one observation per day. Never include source values in diagnostics. */
function readLedger(text) {
  if (typeof text !== 'string' || !text.length || text.length > 1000000 ||
      new TextEncoder().encode(text).length > 1000000) {
    throw new Error('Choose a UTF-8 CSV up to 1 MB.');
  }
  const columns = ['date', 'demand', 'stock', 'unit', 'pack_size', 'price'];
  const rows = [];
  let header, fields = [], field = '', quoted = false, closed = false;
  const issue = message => new Error('Record ' + (rows.length + (header ? 2 : 1)) + '. ' + message);
  function finishField() {
    if (fields.length === columns.length) throw issue('Keep only the six columns in the example.');
    fields.push(field.trim());
    field = '';
    closed = false;
  }
  function whole(value, low, high, name) {
    if (!/^\d+$/.test(value) || Number(value) < low || Number(value) > high) {
      throw issue('Enter a whole number from ' + low + ' to ' + high + ' for ' + name + '.');
    }
    return Number(value);
  }
  function finishRow() {
    finishField();
    if (!header) {
      header = fields.map(name => name.toLowerCase());
      if (header.length !== columns.length || columns.some(name => !header.includes(name))) {
        throw new Error('Use exactly these headings in any order. ' + columns.join(', ') + '.');
      }
    } else {
      if (rows.length >= 2500) throw new Error('Choose at most 2,500 consecutive days.');
      if (fields.length !== columns.length || fields.includes('')) throw issue('Fill all six fields. Remove any blank lines.');
      const [date, demandText, stockText, unitText, packText, price] = columns.map(name => fields[header.indexOf(name)]);
      const stamp = Date.parse(date + 'T00:00:00Z');
      if (!/^\d{4}-\d\d-\d\d$/.test(date) || date.startsWith('0000') || !Number.isFinite(stamp) ||
          new Date(stamp).toISOString().slice(0, 10) !== date) {
        throw issue('Use a real calendar date in YYYY-MM-DD format.');
      }
      const demand = whole(demandText, 0, 1000000, 'demand in individual items');
      const stock = whole(stockText, 0, 1000000, 'stock');
      const unit = unitText.toUpperCase();
      if (unit !== 'EACH' && unit !== 'CASE') throw issue('Use EACH or CASE for the stock unit.');
      const pack_size = whole(packText, 1, 10000, 'pack size');
      const units = unit === 'CASE' ? stock * pack_size : stock;
      if (units > 1000000) throw issue('Stock exceeds 1,000,000 individual items after case conversion.');
      const [dollars, cents = ''] = price.split('.');
      const priceCents = Number(dollars) * 100 + Number(cents.padEnd(2, '0'));
      if (!/^\d+(?:\.\d{1,2})?$/.test(price) || priceCents < 1 || priceCents > 100000000) {
        throw issue('Enter an item price from 0.01 to 1000000 USD with at most two decimal places.');
      }
      rows.push({ date, demand, stock, unit, pack_size, priceCents, units });
    }
    fields = [];
  }

  // The six scalar fields never contain line breaks, including inside quotes.
  for (let i = text.startsWith('\uFEFF') ? 1 : 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '\n' || ch === '\r') {
      if (quoted) throw issue('Close quoted fields on the same line.');
      if (ch === '\r' && text[i + 1] === '\n') i++;
      finishRow();
    } else if (quoted) {
      if (ch !== '"') field += ch;
      else if (text[i + 1] === '"') { field += '"'; i++; }
      else { quoted = false; closed = true; }
    } else if (ch === ',') finishField();
    else if (closed) {
      if (ch !== ' ' && ch !== '\t') throw issue('Check the text after a closing quote.');
    } else if (ch === '"') {
      if (field.trim()) throw issue('Check the quotation marks.');
      quoted = true;
    } else field += ch;
    if (field.length > 64) throw issue('Check the field length and commas.');
  }
  if (quoted) throw issue('Close the last quoted field.');
  if (fields.length || field || closed) finishRow();
  rows.sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
  for (let i = 1; i < rows.length; i++) {
    const days = (Date.parse(rows[i].date) - Date.parse(rows[i - 1].date)) / 86400000;
    if (days === 0) throw new Error('Duplicate date ' + rows[i].date + '. Keep one row per day.');
    if (days !== 1) throw new Error('Missing daily records after ' + rows[i - 1].date + '. Check the source before continuing.');
  }
  if (rows.length < 40) throw new Error('Supply at least 40 consecutive days for one part.');
  return rows;
}
