'use strict';
(() => {
  const el = id => document.getElementById(id);
  const put = (id, value) => { el(id).textContent = value; };
  const money = cents => (cents/100).toLocaleString('en-US', {style:'currency',currency:'USD',minimumFractionDigits:cents%100?2:0});
  const sample = el('sample').textContent;
  const limits = ['hours','rate','energy','intensity'];
  let source, rows, latest, fit, undo, decision, version=0;
  function download(name, text, type) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], {type}));
    a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  function table(id, data) {
    el(id).replaceChildren(...data.map(values => {
      const tr = document.createElement('tr');
      values.forEach(value => { const td=document.createElement('td'); td.textContent=value; tr.append(td); });
      return tr;
    }));
  }
  function plot() {
    const data = rows.slice(-35).map(x => x.demand);
    const min = Math.min(...data,fit.estimate), max = Math.max(...data,fit.estimate);
    const height = y => 102-(y-min)*90/Math.max(1,max-min);
    const points=data.map((v,i) => (i*12+12)+','+height(v));
    const svg = el('chart'); svg.replaceChildren();
    function draw(type, props) {
      const node = document.createElementNS('http://www.w3.org/2000/svg',type);
      Object.entries(props).forEach(([key,val])=>node.setAttribute(key,val));svg.append(node);
    }
    for(let y=12;y<=102;y+=30) draw('line',{x1:10,x2:450,y1:y,y2:y,stroke:'#dce8f0'});
    draw('polyline',{points:points.join(' '),fill:'none',stroke:'#164c87','stroke-width':2.4});
    draw('path',{d:'M'+points[34]+' L445,'+height(fit.estimate),stroke:'#a33907','stroke-width':2,'stroke-dasharray':'4 3'});
    draw('circle',{cx:445,cy:height(fit.estimate),r:5,fill:'#a33907'});
    put('history','35 days · '+min.toFixed(0)+'–'+max.toFixed(0)+' units incl. forecast');
    put('future','Forecast '+Math.ceil(fit.estimate));
  }
  function field(id) {
    const node=el(id);
    if (!node.value || !node.validity.valid || !Number.isFinite(node.valueAsNumber)) throw Error('Check '+node.parentElement.firstChild.textContent+'. Enter a value from '+node.min+' to '+node.max+' in steps of '+node.step+'.');
    return node.valueAsNumber;
  }
  function payoff() {
    if (!decision) { put('payoff',''); return; }
    delete decision.economics;
    if(!decision.gap){put('payoff','No additional units needed for this scenario. Undo the simulation to price the gap.');return;}
    if(!el('unitCost').value || !el('fixedCost').value){put('payoff','Enter both costs to estimate the contribution.');return;}
    try {
      const variableCents = Math.round(100*field('unitCost'));
      const fixedCents = Math.round(100*field('fixedCost'));
      const netCents = decision.gap * (latest.priceCents-variableCents) - fixedCents;
      if(!Number.isSafeInteger(netCents))throw Error('Reduce the amounts and try again.');
      decision.economics={variableCents,fixedCents,netCents,assumesFullSellThrough:true};
      put('payoff',money(netCents)+' incremental contribution if all '+decision.gap+' additional units can be produced and sold. Excludes indirect costs.');
    } catch(e) { put('payoff',e.message); }
  }
  el('unitCost').oninput=el('fixedCost').oninput=payoff;
  function calculate() {
    decision=null;el('export').disabled=true;el('proposal').hidden=true;el('undo').hidden=!undo;
    const scenario=el('scenario').value;
    el('bookedLabel').hidden=scenario!=='book';
    if (!rows) return;
    put('alert','');
    try {
      const [hours,rate,energy,intensity] = limits.map(field);
      const upper=Math.max(0,[...fit.errors].sort((a,b)=>a-b)[Math.ceil(.9*fit.errors.length)-1]);
      const demand = scenario==='book'?field('booked'):Math.ceil(fit.estimate+(scenario==='stress'?upper:0));
      const timeMax=Math.floor(hours*rate), cost=Math.round(intensity*100);
      const energyMax=Math.floor(Math.round(energy*100)/cost);
      const needed=Math.max(0,demand-latest.units), made=Math.min(needed,timeMax,energyMax), gap=needed-made;
      const exposure=latest.priceCents*gap;
      if (!Number.isSafeInteger(exposure)) throw Error('Check the price and volume before relying on this estimate.');
      put('headline',gap?gap.toLocaleString()+' units short next shift':'The shift covers '+demand.toLocaleString()+' units');
      put('value',gap?money(exposure)+' in potential sales exposed at '+money(latest.priceCents)+' per unit. Confirm the order book before acting.':'No projected shortfall under these assumptions. Verify inventory and machine availability.');
      put('question',(scenario==='book'?'Confirmed demand':scenario==='stress'?'Stress case':'Expected demand')+' · '+demand+' units');
      const used = Math.min(demand,latest.units);
      [['stock',used],['made',made],['gap',gap]].forEach(([id,n])=>{el(id).style.width=100*n/Math.max(1,demand)+'%';});
      put('available',used+' from stock');put('output',made+' to make');put('short',gap+' short');
      const reason=timeMax===energyMax?'Time and energy':timeMax<energyMax?'Time':'Energy';
      put('constraint',reason+' · production limit of '+Math.min(timeMax,energyMax)+' units.');
      const minHours=rate?Math.ceil(needed*4/rate)/4:null,minEnergy=needed*cost/100;
      let suggested=null;
      if(!gap) put('advice','Stock remaining after the shift would be '+(latest.units-used)+' units. No extra production is assumed.');
      else if (!rate || minHours>24 || minEnergy>1000000) put('advice','The current rate or energy requirement is outside one shift’s limits. Check another line or split the order.');
      else {
        const change=[];
        if(minHours>hours)change.push((minHours-hours)+' more hours');
        if(minEnergy>energy)change.push(Number((minEnergy-energy).toFixed(2))+' more kWh');
        put('advice','Covering the gap requires '+change.join(' and ')+'. Check capacity and cost before committing.');
        suggested=[Math.max(hours,minHours),rate,Math.max(energy,minEnergy),intensity];
        put('proposal','Simulate '+change.join(' and '));el('proposal').hidden=false;
      }
      el('proposal').onclick=()=>{
        if(!suggested || !decision)return;
        undo=limits.map(id=>el(id).value);
        limits.forEach((id,i)=>{el(id).value=suggested[i];});calculate();
      };
      decision={source,asOf:latest.date,latest,scenario,demand,hours,rate,energy,intensity,timeMax,energyMax,made,gap,
        potentialSalesCents:exposure,upperError:upper,models:fit,reviewRequired:true,
        assumption:'No rejects, downtime or feedstock limits. Exposure is not a realized loss. No action was taken.'};
      el('export').disabled=false;payoff();
    } catch(e) {
      payoff();put('alert',e.message);put('headline','Review shift limits');put('value','');
      for(const id of ['available','output','short','constraint','question','advice'])put(id,'');
      for(const id of ['stock','made','gap'])el(id).style.width='0';
    }
  }
  function load(text,example) {
    const data=readLedger(text), model=forecastDemand(data.map(r=>r.demand));
    rows=data;latest=data[data.length-1];fit=model;undo=null;
    source=example?'Fictional pump assemblies':'Local CSV · one product';
    limits.forEach(id=>{el(id).value=el(id).defaultValue;});
    el('unitCost').value=el('fixedCost').value='';
    el('scenario').value='forecast';el('booked').value='';
    put('origin',source);put('asof',rows.length+' days through '+latest.date);
    put('observation',latest.unit==='CASE'?latest.stock+' cases × '+latest.pack_size+' items = '+latest.units+' units on hand. Counting cases as items would understate stock by '+(latest.units-latest.stock)+'.':latest.stock+' individual items on hand. No case conversion applied.');
    put('units',rows.filter(r=>r.unit==='CASE').length+' counts in cases. Conversions use the pack size on each date.');
    table('records',[...rows].reverse().map(r=>[r.date,r.demand,r.stock+' '+r.unit,r.pack_size,r.units,money(r.priceCents)]));
    table('methods',fit.methods.map(m=>[m.name,m.validation.toFixed(2),m.test.toFixed(2)]));
    const winner=fit.methods.find(m=>m.name===fit.method);
    put('method',fit.method+' · '+winner.test.toFixed(2)+' units average absolute error over '+fit.testRows+' test days.');
    put('uncertainty','The stress case adds the positive part of the 90th percentile of past signed errors. Future coverage is unknown.');
    put('split',fit.trainRows+' days for history, '+fit.validationRows+' for selection and '+fit.testRows+' for the final check.');
    put('verdict',fit.selected+' won selection. '+fit.warning);
    plot();el('workspace').hidden=false;calculate();
  }
  el('proposal').hidden=true;
  el('undo').onclick=()=>{if(undo)limits.forEach((id,i)=>{el(id).value=undo[i];});undo=null;calculate();};
  for(const id of [...limits,'scenario','booked'])el(id).oninput=()=>{undo=null;calculate();};
  el('restart').onclick=()=>{version++;el('csv').value='';load(sample,true);};
  el('import').onclick=()=>{el('csv').value='';el('csv').click();};
  el('csv').onchange=async()=>{
    const file=el('csv').files[0];if(!file)return;
    const ticket=++version;
    rows=null;decision=null;el('workspace').hidden=true;put('alert','Checking the selected records…');
    try{
      if(file.size>1000000)throw Error('Choose a file under 1 MB.');
      const bytes=await file.arrayBuffer();
      if(ticket===version)load(new TextDecoder('utf-8',{fatal:true}).decode(bytes),false);
    }catch(e){if(ticket===version)put('alert',e.message+' Choose another CSV or reset the example.');}
  };
  el('template').onclick=()=>download('ledger.csv',sample,'text/csv');
  el('export').onclick=()=>{if(decision)download('shift-decision.json',JSON.stringify(decision,null,2),'application/json');};
  load(sample,true);
})();
