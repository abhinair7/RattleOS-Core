'use strict';
const el = id => document.getElementById(id);
const dollars = cents => (cents/100).toLocaleString('en-US',{style:'currency',currency:'USD'});
const now = new Date();
const localDate = new Date(now.getTime()-now.getTimezoneOffset()*60000).toISOString().slice(0,10);
const sample = 'Invoice\tCustomer\tDue\tBalance\tStatus\n1048\tHarbor Tools\t2026-04-20\t4200\topen\n1049\tOrchid Supply\t2026-05-01\t625.25\topen\n1050\tElm Works\t2026-05-15\t1250\topen\n1051\tField Co\t2026-04-03\t900\tdisputed\n1052\tShore Lab\t2026-04-10\t0\tpaid';
let drafts = new Map(), selected, version=0;
function clearResults(){
  version++;
  drafts.clear(); selected=undefined;
  el('draft').value='';
  el('queue').replaceChildren();
  el('work').hidden=el('editor').hidden=true;
  el('intro').hidden=false;
  for(const name of ['status','source','total','count','excluded','review']) el(name).textContent='';
  el('share').style.width='0%';
}
function select(row,button){
  version++;
  if(selected) drafts.set(selected,el('draft').value);
  selected=row.id;
  for(const b of el('queue').children) b.setAttribute('aria-pressed',String(b===button));
  el('editor').hidden=false;
  el('review').textContent='Draft for '+row.customer;
  el('draft').value=drafts.get(row.id) ??
    'Subject: Invoice '+row.id+' · Payment update\n\nHello '+row.customer+' team,\n\nOur records show an outstanding balance of '+dollars(row.cents)+' on invoice '+row.id+', due '+row.due+'. Could you confirm the expected payment date or let us know if you need anything from us?\n\nThank you.';
  el('status').textContent='';
}
function review(){
  clearResults();
  try {
    const {queue,total,held,open}=balances(el('ledger').value,el('asof').value);
    const demo=el('ledger').value===sample;
    el('source').textContent=(demo?'Fictional example':'Pasted rows')+' · '+el('asof').value;
    el('total').textContent=dollars(total);
    el('count').textContent=queue.length+' overdue '+(queue.length===1?'invoice':'invoices')+' · '+dollars(open)+' total open (USD)';
    el('excluded').textContent=held+' disputed excluded · '+dollars(open-total)+' not yet overdue';
    el('share').style.width=(open?100*total/open:0)+'%';
    el('work').hidden=false;
    el('intro').hidden=true;
    el('input').open=false;
    for(const row of queue){
      const b=document.createElement('button'), title=document.createElement('span'), detail=document.createElement('small');
      b.className='invoice';
      title.textContent=row.customer;
      detail.textContent='#'+row.id+' · '+row.late+(row.late===1?' day late':' days late');
      title.append(detail); b.append(title,dollars(row.cents));
      b.setAttribute('aria-pressed','false');
      b.onclick=()=>{select(row,b);el('draft').focus();};
      el('queue').append(b);
    }
    if (queue.length) select(queue[0],el('queue').firstChild);
    else el('queue').textContent='No open overdue balances to chase.';
    el('total').tabIndex=-1;el('total').focus();
  } catch(e) { el('status').textContent=e.message; el('input').open=true; }
}
el('asof').value=localDate;
el('example').onclick=()=>{
  if (el('ledger').value.trim() && el('ledger').value!==sample && !confirm('Replace your pasted rows with the fictional example?')) return;
  el('asof').value='2026-05-10';el('ledger').value=sample;review();
};
el('analyze').onclick=review;
el('reset').onclick=()=>{clearResults();el('asof').value=localDate;el('ledger').value='';el('input').open=true;el('ledger').focus();};
el('ledger').oninput=el('asof').oninput=clearResults;
el('draft').oninput=()=>{version++;el('status').textContent='';};
el('copy').onclick=async()=>{
  const stamp=version;
  try {
    await navigator.clipboard.writeText(el('draft').value);
    if (stamp===version) el('status').textContent='Copied. Paste into your mail app to review.';
  } catch {
    if (stamp===version) {el('draft').select();el('status').textContent='Draft selected. Press ⌘C or Ctrl+C.';}
  }
};
