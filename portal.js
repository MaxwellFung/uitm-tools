'use strict';
const $=id=>document.getElementById(id);
let key='', data=null, col=12, dir=-1, seq=0;
const fmt=new Intl.NumberFormat('en',{maximumFractionDigits:6});
const compact=matchMedia('(max-width: 750px)');
const toggle=$('navigation-toggle');
function navigation(open){
 $('board').dataset.navigationOpen=String(open);
 toggle.setAttribute('aria-expanded',String(open));
}
navigation(!compact.matches);
compact.addEventListener('change',()=>navigation(!compact.matches));
toggle.onclick=()=>navigation(toggle.getAttribute('aria-expanded')!=='true');
$('sidebar').querySelector('nav').onclick=e=>{
 if(e.target.closest('a') && compact.matches)navigation(false);
};
document.addEventListener('keydown',e=>{
 if(e.key==='Escape' && compact.matches && !$('board').hidden && toggle.getAttribute('aria-expanded')==='true'){
  navigation(false);toggle.focus();
 }
});
function signout(){
 if($('rules-editor').open)$('rules-editor').close();
 payPeriod='';
 resetPlanning();
 navigation(!compact.matches);
 $('sidebar').querySelector('details').open=false;
 if(key)fetch('/api/logout',{method:'POST',headers:{Authorization:'Bearer '+key},keepalive:true,redirect:'error'}).catch(()=>{});
 seq++;data=null;key='';$('key').value='';$('rows').replaceChildren();$('head').replaceChildren();
 $('board').hidden=true;$('login').hidden=false;$('error').textContent='';$('search').value='';$('review').checked=false;
 $('key').focus();
}
function issue(row){return Object.hasOwn(data.issues,row[0]) ? data.issues[row[0]] : ''}
function render(){
 if(!data)return;
 const search=$('search').value.trim().toLowerCase();
 const rows=data.rows.filter(r=>r.slice(0,2).join(' ').toLowerCase().includes(search)&&(!$('review').checked||issue(r)));
 rows.sort((a,b)=>{
 const x=a[col],y=b[col];
 if(x==null||y==null)return Number(x==null)-Number(y==null);
 return dir*(typeof x==='number'?x-y:x.localeCompare(y,'en',{numeric:true}))||a[0].localeCompare(b[0]);
 });
 $('count').textContent=rows.length+' products · '+rows.filter(r=>issue(r)).length+' to review';
 $('head').replaceChildren(...data.headers.map((h,i)=>{
 const th=document.createElement('th'),btn=document.createElement('button');
 th.scope='col';btn.textContent=h+(col===i?(dir>0?' ↑':' ↓'):'');
 if(i===col)th.setAttribute('aria-sort',dir>0?'ascending':'descending');
 btn.onclick=()=>{dir=i===col?-dir:i<3?1:-1;col=i;render()};th.append(btn);return th;
 }));
 const frag=document.createDocumentFragment();
 for(const r of rows){
 const tr=document.createElement('tr');
 r.forEach((v,i)=>{
 const td=document.createElement('td');
 td.textContent=v==null?'—':typeof v==='number'?fmt.format(v):v;
 if(i>=3)td.className='stock-number'+(i>=8?' stock-forecast-cell':'');
 if(v==null && issue(r)){td.title=issue(r);td.setAttribute('aria-label',issue(r))}
 tr.append(td);
 });frag.append(tr);
 }
 $('rows').replaceChildren(frag);
}
async function request(format='json'){
 const exporting=format!=='json';
 if(!$('months').checkValidity()||!$('months').value){$('months').reportValidity();return}
 const id=exporting?seq:++seq;
 const args=new URLSearchParams({lookback:$('months').value,fmt:format,search:$('search').value,review:$('review').checked});
 if(!exporting){$('stamp').textContent='Updating…';$('error').textContent='';$('notice').textContent=''}
 try{
 const res=await fetch('/api/forecast?'+args,{headers:{Authorization:'Bearer '+key},cache:'no-store',redirect:'error'});
 if(id!==seq)return;
 if(res.status===401){signout();$('error').textContent='Session expired. Sign in again.';return}
 if(!res.ok)throw Error();
 if(exporting){
 const url=URL.createObjectURL(await res.blob()), a=document.createElement('a');a.href=url;
 a.download='UITM-forecast.'+format;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);return;
 }
 const next=await res.json();if(id!==seq)return;data=next;
 tabs[1].hidden=!data.planning_enabled;
 $('login').hidden=true;$('board').hidden=false;
 $('stamp').textContent='Updated '+data.asof.replace('T',' ')+' · Server time';
 if(!$('forecast').hidden)showSource(data);

 $('period').textContent='Billed demand · '+data.period+' · Latest invoice '+data.last_invoice;
 $('notice').textContent=data.missing.length?'Missing sales months: '+data.missing.join(', '):'';
 render();
 }catch{
 if(id!==seq)return;
 if(exporting){$('notice').textContent='Export failed. Retry after refreshing.';return}
 data=null;$('rows').replaceChildren();$('head').replaceChildren();$('count').textContent='';$('period').textContent='';
 $('stamp').textContent='Offline';$($('board').hidden?'error':'notice').textContent='Forecast unavailable. Check the SQL connection and refresh.';
 }
}
$('login').onsubmit=async e=>{
 e.preventDefault();
 const input=$('key'), button=e.target.querySelector('button');
 if(button.disabled)return;
 button.disabled=input.disabled=true;
 $('login-status').textContent='Signing in…';
 $('error').textContent='';
 try{
  const pending=fetch('/api/login',{method:'POST',headers:{'X-Website-Password':input.value},redirect:'error',cache:'no-store'});
  input.value='';
  const res=await pending;
  if(!res.ok){$('error').textContent=res.status===429?'Wait a minute before trying again.':'Check the website password.';return}
  key=(await res.json()).token;
  $('login-status').textContent='Loading forecast…';
  await request();
 }catch{$('error').textContent='Cannot reach the website. Try again.'}
 finally{
  button.disabled=input.disabled=false;
  $('login-status').textContent='Sign in';
  if(!$('login').hidden)input.focus();
 }
};
$('logout').onclick=signout;
$('refresh').onclick=()=>{if($('planning').hidden)request();else refreshPlan()};
$('months').onchange=()=>request();
$('search').oninput=render;$('review').onchange=render;
document.querySelectorAll('[data-format]').forEach(b=>b.onclick=()=>request(b.dataset.format));
setInterval(()=>{
 if(!key||document.hidden||$('board').hidden||!$('commission').hidden)return;
 if($('planning').hidden)request();else loadPlan();
},300000);
window.addEventListener('pagehide',signout);

const tabs=[...document.querySelectorAll('.mode-button')];
const money=new Intl.NumberFormat('en-AU',{minimumFractionDigits:2,maximumFractionDigits:2});
const decimal=new Intl.NumberFormat('en',{maximumFractionDigits:2});
const display=v=>v==null?'—':decimal.format(v);
const amount=v=>v==null?'—':money.format(v);
let plan=null, expanded=new Set(), planSeq=0;
for(let n=1;n<=12;n++)$('history').add(new Option(n+' month'+(n===1?'':'s'),n));
$('history').value='11';
function showSource(snapshot){
 $('source-date').textContent=snapshot.last_invoice||snapshot.invoice;
 $('source-products').textContent=fmt.format(snapshot.rows.length);
 $('source-name').textContent=snapshot.source||'AutoCount';
}
function selectTab(tab){
 const planning=tab.hash==='#planning';
 for(const link of tabs){
  $(link.hash.slice(1)).hidden=link!==tab;
  if(link===tab)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 $('title').textContent=tab.textContent.trim();
 $('stamp').hidden=$('forecast').hidden;
 $('refresh').hidden=!$('commission').hidden;
 document.querySelector('.source-section').hidden=!$('commission').hidden;
 if(!$('commission').hidden){loadCommission();return}
 clearCommission();
 if(planning){
  loadPlan();
 }else if(data)showSource(data);
}
for(const tab of tabs)tab.addEventListener('click',event=>{
 event.preventDefault();
 selectTab(tab);
 $(tab.hash.slice(1)).focus({preventScroll:true});
});
function resetPlanning(){
 planSeq++;plan=null;expanded.clear();
 $('plan-body').replaceChildren();$('plan-head').replaceChildren();
 $('history').value='11';$('buffer').value='2';$('plan-search').value='';
 for(const id of ['plan-count','plan-period','plan-source','plan-error','plan-empty'])$(id).textContent='';
 selectTab(tabs[0]);
}
function node(tag,text){
 const element=document.createElement(tag);
 if(text!=null)element.textContent=text;
 return element;
}
function breakdown(row){
 const article=node('article');
 article.append(node('strong',row.supplier+' · '+row.name+' · '+row.unit));
 if(row.price_source)article.append(node('p','AUD price from '+row.price_source));
 const history=node('dl');
 plan.history.forEach((label,i)=>{
  const pair=node('div');pair.append(node('dt',label),node('dd',display(row.sales[i])));history.append(pair);
 });
 article.append(history);
 const wrap=node('div'),table=node('table');
 wrap.className='scroll';
 const labels=node('tr');
 for(const title of ['Month','Opening','Incoming','Overdue','Due','Demand','Purchase','Closing'])labels.append(node('th',title));
 table.append(labels);
 row.schedule.forEach((m,i)=>{
  const tr=node('tr');tr.append(node('td',plan.months[i]));
  for(const v of [m.opening,m.supply,m.overdue,m.due,m.demand,m.qty,m.closing])tr.append(node('td',display(v)));
  table.append(tr);
 });
 wrap.append(table);article.append(wrap);
 if(row.notes.length){const p=node('p',row.notes.join(' · '));p.className='warning';article.append(p)}
 return article;
}
function renderPlan(){
 const heading=node('tr');
 for(const title of ['Product / code','Sales total','Avg / mo','WH11','Incoming','Pending','Balance','Cover (mo)','Buffer qty',...plan.months,'6-mo qty','Unit AUD','Total AUD']){
  const th=node('th',title);th.scope='col';
  if(plan.months.includes(title))th.className='receipt';
  heading.append(th);
 }
 $('plan-head').replaceChildren(heading);
 const fragment=document.createDocumentFragment();
 let cents=0,unpriced=0;
 for(const row of plan.rows){
  const tr=node('tr'),product=node('td'),button=node('button',row.name);
  button.className='product-link';
  button.setAttribute('aria-expanded',String(expanded.has(row.code)));
  product.append(button,node('small',row.code+' · '+row.unit));
  if(row.notes.length){
   const note=node('span',row.notes.join(' · '));note.className='warning';product.append(note);
  }
  tr.append(product);
  for(const value of [row.total,row.average,row.stock,row.incoming,row.pending,row.balance])tr.append(node('td',display(value)));
  tr.append(node('td',row.coverage==null?'—':row.coverage.toFixed(1)),node('td',display(row.target)));
  for(const m of row.schedule){
   const td=node('td',display(m.qty));
   td.className='receipt';
   td.title='Projected closing stock '+display(m.closing);
   tr.append(td);
  }
  tr.append(node('td',display(row.units)),node('td',amount(row.price)),node('td',amount(row.cost)));
  if(row.cost==null)unpriced++;else cents+=Math.round(row.cost*100);
  const detail=node('tr');detail.className='breakdown';detail.hidden=!expanded.has(row.code);
  function fill(){
   const cell=node('td');cell.colSpan=heading.children.length;cell.append(breakdown(row));detail.replaceChildren(cell);
  }
  if(!detail.hidden)fill();
  button.onclick=()=>{
   detail.hidden=!detail.hidden;
   if(detail.hidden)expanded.delete(row.code);else{expanded.add(row.code);fill()}
   button.setAttribute('aria-expanded',String(!detail.hidden));
  };
  fragment.append(tr,detail);
 }
 $('plan-body').replaceChildren(fragment);
 $('plan-count').textContent=plan.rows.length+' products · '+(unpriced?'Partial total ':'')+'AU$'+amount(cents/100);
 $('plan-empty').textContent=plan.rows.length?'':'No products match the filters.';
 $('plan-period').textContent=plan.source+' · '+plan.history[0]+' – '+plan.history.at(-1)+' sales · '+plan.asof;
 $('plan-source').textContent=plan.source==='Sample data'?'Preview only. Delivery dates and pack sizes are illustrative.':'Check overdue receipts before ordering. AUD prices use the latest eligible purchase invoice, then purchase order.';
 if(!$('planning').hidden)showSource(plan);
}
async function loadPlan(exporting=false){
 const id=++planSeq;
 $('plan-error').textContent='';
 $('plan-export').disabled=true;
 $('plan-count').textContent=exporting?'Preparing Excel…':'Calculating…';
 const options={lookback:Number($('history').value),buffer:Number($('buffer').value),
   search:$('plan-search').value,revision:plan?.revision||''};
 try{
  const res=await fetch('/api/planning'+(exporting?'?export=true':''),{
   method:'POST',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
   body:JSON.stringify(options),redirect:'error',cache:'no-store'});
  if(id!==planSeq)return;
  if(res.status===401){signout();$('error').textContent='Session expired. Sign in again.';return}
  if(!res.ok)throw Error(res.status);
  if(exporting){
   const file=await res.blob();if(id!==planSeq)return;
   const url=URL.createObjectURL(file),a=node('a');
   a.href=url;a.download='Chee-San-Stock-Planning.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);
  }else{
   const result=await res.json();if(id!==planSeq)return;
   plan=result;
  }
  renderPlan();
  $('plan-export').disabled=!plan.rows.length;
 }catch(err){
  if(id!==planSeq)return;
  $('plan-count').textContent='';
  $('plan-error').textContent=err.message==='409'?'The source changed. Refresh to start a new plan.':'Planning unavailable. Refresh to retry.';
  $('plan-body').replaceChildren();
  $('plan-head').replaceChildren();
  $('plan-empty').textContent='';
  plan=null;
 }
}
function refreshPlan(){
 plan=null;loadPlan();
}
$('plan-export').onclick=()=>loadPlan(true);
for(const id of ['history','buffer'])$(id).onchange=()=>loadPlan();
$('plan-search').oninput=()=>loadPlan();

// Commission data lives only while the tab is active.
let paySeq=0, payPeriod='';
const payMonth=$('pay-month'), payContent=$('pay-content'), payExport=$('pay-export');
function clearCommission(){
 paySeq++;
 payMonth.replaceChildren();payContent.replaceChildren();$('pay-status').textContent='';
 payMonth.disabled=payExport.disabled=true;
}
payMonth.onchange=()=>{payPeriod=payMonth.value;loadCommission()};
payExport.onclick=()=>loadCommission(true);
async function loadCommission(exporting=false){
 const id=++paySeq;
 let stage='connection';
 const status=$('pay-status');
 payExport.disabled=payMonth.disabled=true;
 if(!exporting)payContent.replaceChildren();
 status.textContent=exporting?'Preparing workbook…':'Loading commissions…';
 try{
  const response=await fetch('/api/commission?'+new URLSearchParams({period:payPeriod,export:exporting}),
   {method:'POST',cache:'no-store',redirect:'error',headers:{Authorization:'Bearer '+key}});
  if(id!==paySeq)return;
  if(response.status===401){signout();$('error').textContent='Session expired. Sign in again.';return}
  if(!response.ok){
   const err=await response.json().catch(()=>({detail:'Commission request failed (HTTP '+response.status+').'}));
   if(id!==paySeq)return;
   status.textContent=typeof err.detail==='string'?err.detail:'Check commission settings.';
   return;
  }
  if(exporting){
   const blob=await response.blob();if(id!==paySeq)return;
   const a=node('a');a.href=URL.createObjectURL(blob);
   a.download='UITM-commission-'+payPeriod+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
   status.textContent='';return;
  }
  stage='response';
  const result=await response.json();if(id!==paySeq)return;
  stage='display';
  payPeriod=result.period;
  payMonth.replaceChildren(...result.months.map(m=>new Option(
    new Date(m+'-01T00:00:00').toLocaleDateString('en-GB',{month:'long',year:'numeric'}),m)));
  payMonth.value=payPeriod;status.textContent='';
  drawCommission(result);
 }catch(e){
  if(id===paySeq)status.textContent='Commission '+stage+' failed ('+e.name+'). Reopen this tab to retry.';
 }finally{
  if(id===paySeq){payMonth.disabled=!payMonth.length;payExport.disabled=!payContent.children.length}
 }
}
function payTable(head,rows){
 const wrap=node('div'), table=node('table'), header=table.createTHead().insertRow(), body=table.createTBody();
 wrap.className='pay-scroll';wrap.tabIndex=0;
 for(const h of head){const th=node('th',h);th.scope='col';header.append(th)}
 for(const values of rows){
  const tr=body.insertRow();
  for(const v of values){
   const td=tr.insertCell();
   if(v instanceof Node)td.append(v);
   else td.textContent=typeof v==='number'?amount(v):v==null||v===''?'—':v;
  }
 }
 wrap.append(table);return wrap;
}
function paySection(title,...contents){
 const details=node('details');details.append(node('summary',title),...contents);return details;
}
function drawCommission(result){
 const {policy:p,rows,period}=result;
 const sum=k=>rows.reduce((s,r)=>s+r[k],0);
 const review=rows.filter(r=>r.issues.length).length;
 const banner=node('p',result.future?'Targets only · '+period:result.demo?'Sample transactions · For testing only. No live receipts or payroll data.':
  result.source+' · Verify review items before payment.');
 banner.className='pay-banner';
 const metrics=node('div');metrics.className='pay-metrics';
 for(const [label,value] of [['Calculated commission','RM '+amount(sum('total'))],
    ['Standard collections','RM '+amount(result.standardCollections)],
    ['Pending commission','RM '+amount(sum('pending'))],['Needs review',review+' of '+rows.length]]){
  const box=node('div');box.append(node('span',label),node('strong',value));metrics.append(box);
 }
 payContent.append(banner,metrics);
 if(result.notes.length)payContent.append(paySection('Report notes ('+result.notes.length+')',...result.notes.map(n=>node('p',n))));
 const detail=node('div');detail.className='pay-detail';detail.hidden=true;
 const buttons=[];
 // Keep the export's sales and target numeric. Combine them only in the dashboard.
 const headings=['Sales rep','Sales / target (RM)','Achieved','Commission rate','Total RM',...result.parts,...result.head.slice(-4)];
 const table=payTable(headings,rows.map(r=>{
  const btn=node('button',r.name);buttons.push(btn);btn.setAttribute('aria-expanded','false');
  btn.onclick=()=>{
   const open=btn.getAttribute('aria-expanded')==='false';
   buttons.forEach(b=>b.setAttribute('aria-expanded','false'));
   btn.setAttribute('aria-expanded',String(open));detail.hidden=!open;
   if(!open)return;
   const close=node('button','Close');close.onclick=()=>{btn.click();btn.focus({preventScroll:true})};
   const heading=node('div');heading.className='pay-bar';
   heading.append(node('h3',r.name+' · '+r.agent),close);
   const parts=Object.entries({...r.parts,Adjustment:r.adjustment}).filter(([,v])=>v)
    .map(([k,v])=>k+' '+amount(v)).join(' + ');
   detail.replaceChildren(heading,node('strong',(parts||'No calculated payments')+' = RM '+amount(r.total)));
   const explain=r.rate==null?'Rate awaiting review':amount(r.sales)+' ÷ '+amount(r.target)+' = '+display(r.pct)+'% achieved · '+fmt.format(r.rate)+'% earned this month';
   detail.append(node('p',explain+'. Each receipt uses its own invoice month’s rate.'));
   if(r.hiddenSM)detail.append(node('p','SM invoices are included in totals and hidden from the breakdown.'));
   if(r.issues.length)detail.append(node('p','Review · '+r.issues.join(' · ')));
   if(r.details.length){
    const select=node('select');select.setAttribute('aria-label','Filter invoice details');
    const statusIndex=result.detailHead.indexOf('Status');
    for(const s of ['All entries',...new Set(r.details.map(d=>d[statusIndex]))])select.add(new Option(s,s));
    const entries=node('div');
    select.onchange=()=>entries.replaceChildren(payTable(result.detailHead,
      r.details.filter(d=>!select.selectedIndex||d[statusIndex]===select.value)));
    select.onchange();detail.append(select,entries);
   }
  };
  const sales=node('span',amount(r.sales)+' / ');
  sales.append(node('strong',r.target==null?'Target pending':amount(r.target)));
  const achieved=node('span',r.pct==null?'—':display(r.pct)+'%');
  if(r.pct!=null){
   const progress=node('progress');
   progress.max=100;progress.value=Math.min(100,Math.max(0,r.pct));
   progress.setAttribute('aria-hidden','true');
   achieved.className=r.pct>=100?'pay-achieved met':'pay-achieved';
   achieved.prepend(progress);
  }
  const total=r.issues.length?(r.total?amount(r.total)+' *':'Review'):r.total;
  const rate=r.rate==null?'—':fmt.format(r.rate)+'%';
  return [btn,sales,achieved,rate,total,...result.parts.map(k=>r.parts[k]||'—'),...r.values.slice(-4)];
 }));
 table.classList.add('pay-main');
 table.firstChild.setAttribute('aria-label','Commission by salesperson');
 payContent.append(node('p','Select a name to inspect receipts. Totals include calculated amounts only. Review or * indicates incomplete data.'),table,detail);
 const rules=node('div');rules.className='pay-rules';
 if(result.pools.length||p.memo)payContent.append(paySection('Annual incentives · excluded from monthly totals',
  ...(result.pools.length?[payTable(['Principal','Target','Sales YTD','Checkpoints','Indicative pool'],result.pools.map(([name,target,sales,top,award],i)=>
    [name,target,sales,p.pools[i].steps.map(([a,v])=>fmt.format(a)+'% → RM '+amount(v)).join(' · '),award]))]:[]),
  node('p','Based on standard invoice sales by matching principal. '+p.memo)));
 payContent.append(node('h3',p.year+' rules · '+(result.version?'Version '+result.version:'Original')),rules);
 const list=values=>values.join(', ')||'None';
 const bandsText=bands=>bands.map(([at,v])=>fmt.format(at)+'% → '+(v==null?'Review':fmt.format(v)+'%')).join('   ·   ');
 const rates=p.people.map((person,i)=>[person.name,person.code,bandsText(i===p.people.length-1?p.managerBands:person.bands||p.repBands)]);
 rules.append(paySection('Payment eligibility and timing',
   node('p','At least '+p.gp+'% gross margin. Payment within '+p.window+' calendar months of invoice, including the deadline. '+(p.full?'Full payment required.':'Proportional payment unless a rule requires full payment.')),
   node('p','Invoice-month rates apply to later collections. Unpaid and low-margin standard sales count toward the monthly target. Credits reduce sales in the credit-note month. Only excess commission already earned is reversed.'),
   node('p','Excluded agents · '+list(p.ignored)+'. Explicit replacement rules for these agents can pay the manager. Manager override exclusions · '+list(p.noOverride)),
   node('p','Rental codes · '+list(p.rentals)+'. Verify rental status · '+list(p.uncertain))),
  paySection('Sales checkpoints · achievement → commission',payTable(['Name','Agent','Checkpoints'],rates)),
  paySection('Monthly targets · '+period,payTable(['Name','Monthly target (RM)'],rows.map(r=>[r.name,r.target??'Pending'])),
    ...(Object.keys(p.targets).length?[payTable(['Principal',...p.people.slice(0,-1).map(x=>x.name)],Object.entries(p.targets).map(([k,v])=>[k,...p.people.slice(0,-1).map((_,i)=>v[i]??null)]))]:[])));
 if(p.increases.length)rules.append(paySection('Customer increases',
  node('p','Applied to commission for the sales rep and manager, before rounding. Sales and targets stay the same.'),
  payTable(['Customer','Code','Increase','Multiplier'],p.increases.map(x=>[x.name,x.customer,fmt.format(x.percent)+'%',fmt.format(1+x.percent/100)+'×']))));
 for(const r of p.specials.filter(x=>x.enabled)){
  rules.append(paySection(r.name+' · '+(r.mode==='add'?'Additional':'Replaces standard'),
   node('p',scopeSummary(r)),node('p','Sales rep · '+paymentText(r.rep)),node('p','Manager · '+paymentText(r.manager))));
 }
}

function paymentText(p){
 const text={off:'No payout',tier:'Monthly RM '+amount(p.target)+' · '+(p.bands||[]).map(([a,v])=>a+'% → '+(v==null?'Review':v+'%')).join(' · '),percent:fmt.format(p.value)+'% of receipts',unit:'RM '+fmt.format(p.value)+' per '+p.uom,
  ladder:'RM '+p.amounts.map(x=>fmt.format(x)).join(' / ')+' by '+p.uom+' in invoice order'}[p.kind];
 return text+(p.full?' · full payment':'')+(p.eligible.length?' · '+p.eligible.join(', '):'');
}
function scopeSummary(r){
 const labels={products:'Products',agents:'Agents',customers:'Customers',principals:'Principals',exceptProducts:'Except products',exceptCustomers:'Except customers'};
 return [r.channel==='any'?'':r.channel==='sale'?'Sales only':'Rentals only',...Object.entries(labels).map(([k,v])=>r[k].length?v+' '+r[k].join(', '):'')].filter(Boolean).join(' · ')||'Choose a filter';
}

// Annual policy editor. Only authenticated server previews can be published.
(()=>{
 const dialog=$('rules-editor'),pane=$('rules-pane'),nav=$('rules-nav'),jump=$('rules-jump'),foot=$('rules-footer'),year=$('rules-year'),alert=$('rules-alert');
 const monthNames=Array.from({length:12},(_,i)=>new Date(2000,i,1).toLocaleString('en-GB',{month:'short'}));
 const clone=v=>JSON.parse(JSON.stringify(v));
 let book,plan,section,dirty=false,person='base',expandedAgent=null,comparison=null,reference,busy=false,seq=0;
 const ctrl=(tag,c,...children)=>{
  const el=node(tag);el.className=c;el.append(...children);return el;
 };
 const stack=(...els)=>ctrl('div','re-stack',...els);
 const line=(...els)=>ctrl('div','re-line',...els);
 const grid=(...els)=>ctrl('div','re-grid',...els);
 const hint=text=>node('p',text);
 const heading=(title,help)=>stack(node('h3',title),hint(help));
 function button(label,fn,c='',aria=''){
  const b=node('button',label);b.type='button';b.className=c;b.onclick=fn;
  if(aria)b.setAttribute('aria-label',aria);return b;
 }
 function field(title,el){return ctrl('label','re-field',node('span',title),el)}
 function info(message=''){alert.textContent=message;alert.hidden=!message}
 function changed(){
  dirty=true;comparison=null;info();status();
 }
 function input(value,fn,label,kind='text',placeholder=''){
  const e=node('input');e.type=kind;e.value=value??'';e.placeholder=placeholder;
  e.setAttribute('aria-label',label);
  if(kind==='number'){e.min=0;e.step='any';e.inputMode='decimal'}
  e.oninput=()=>{fn(kind==='number'?(e.value===''?null:e.valueAsNumber):e.value);changed()};
  return e;
 }
 function number(value,fn,label,placeholder=''){return input(value,fn,label,'number',placeholder)}
 function select(values,value,fn,label){
  const e=node('select');e.setAttribute('aria-label',label);
  for(const [id,text] of values)e.add(new Option(text,id));
  e.value=value;e.onchange=()=>fn(e.value);return e;
 }
 function toggle(title,value,fn){
  const e=node('input');e.type='checkbox';e.checked=value;
  e.onchange=()=>{if(!comparison)changed();fn(e.checked)};
  return ctrl('label','re-check',e,node('span',title));
 }
 function tags(title,obj,k,placeholder='All'){
  return field(title,input(obj[k].join(', '),v=>obj[k]=[...new Set(v.split(/[,;\n]/).map(s=>s.trim()).filter(Boolean))],title,'text',placeholder));
 }
 function table(headers,body){
  const t=payTable(headers,body);t.className='re-table';return t;
 }
 function fold(title,...contents){const d=paySection(title,...contents);d.className='re-fold';return d}
 function redraw(){changed();render(true)}
 function remove(arr,i){arr.splice(i,1);redraw()}
 function status(){
  const s=$('rule-state');if(!s||!plan)return;
  s.textContent=dirty?'Unsaved changes':book.drafts[plan.year]?'Shared draft':publishedName();
 }
 function publishedName(){
  const count=book.history[plan.year]?.length;
  return count?'Published · v'+count:'Original rules';
 }
 function controls(){
  foot.replaceChildren();
  if(comparison){
   const agree=toggle('Apply to all '+plan.year+' invoices',false,v=>publish.disabled=!v);
   const publish=button('Publish '+plan.year,()=>submit('publish'),'primary');publish.disabled=true;
   foot.append(button('Back to editor',()=>{comparison=null;render()}),agree,publish);return;
  }
  const s=node('span');s.id='rule-state';s.setAttribute('role','status');foot.append(s);status();
  foot.append(button('Save draft',()=>submit('draft')),button('Preview changes',()=>submit('preview'),'primary'));
 }
 function setBusy(value){
  busy=value;
  for(const el of [pane,nav,jump,foot,year,$('rules-copy')])el.inert=value;
  dialog.setAttribute('aria-busy',String(value));
 }
 async function requestRules(query='',body){
  const response=await fetch('/api/commission/rules'+query,{method:body?'POST':'GET',redirect:'error',cache:'no-store',
   headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  if(response.status===401){signout();throw Error('Session expired.')}
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Check the policy fields and try again.');
  return data;
 }
 async function run(fn){
  const id=++seq;info();setBusy(true);
  try{await fn(()=>id===seq&&dialog.open)}
  catch(e){if(id===seq){if(comparison){comparison=null;render()}info(e.message)}}
  finally{if(id===seq)setBusy(false)}
 }
 function choose(y){
  plan=clone(book.drafts[y]||book.plans[y]);dirty=false;comparison=null;
  section='sales';person=plan.people[0].bands?'0':'base';expandedAgent=null;
  const latest=Math.min(Number(book.current.slice(0,4)),plan.year);
  const yr=Object.keys(book.plans).filter(k=>+k<=latest).sort().at(-1);
  reference=payPeriod?.startsWith(yr)&&payPeriod<=book.current?payPeriod:yr+'-'+(yr===book.current.slice(0,4)?book.current.slice(5):'12');
  info();render();
 }
 function mayLeave(){return !dirty||confirm('Discard unsaved edits to '+plan.year+'?')}
 $('manage-rules').onclick=()=>{
  pane.replaceChildren(hint('Loading rules…'));nav.replaceChildren();foot.replaceChildren();year.replaceChildren();jump.replaceChildren();
  dialog.showModal();
  run(async active=>{
   const data=await requestRules();if(!active())return;
   book=data;choose(book.plans[payPeriod.slice(0,4)]?payPeriod.slice(0,4):Object.keys(book.plans).at(-1));
  });
 };
 dialog.oncancel=e=>{if(busy||!mayLeave())e.preventDefault()};
 dialog.onclose=()=>{seq++;setBusy(false);book=plan=comparison=null;dirty=false;pane.replaceChildren();nav.replaceChildren();foot.replaceChildren();jump.replaceChildren();info()};
 $('rules-close').onclick=()=>{if(!busy&&mayLeave())dialog.close()};
 window.addEventListener('beforeunload',e=>{if(dialog.open&&dirty){e.preventDefault();e.returnValue=''}});
 year.onchange=()=>{if(mayLeave())choose(year.value);else year.value=plan.year};
 $('rules-copy').onclick=()=>{
  const years=Object.keys({...book.plans,...book.drafts});
  const y=prompt('Copy these rules and targets to a new year',String(Math.max(...years,plan.year)+1));
  if(y===null)return;
  if(!/^\d{4}$/.test(y)||+y<2026||+y>2199||years.includes(y)||+y===plan.year){info('Enter an unused year between 2026 and 2199.');return}
  if(dirty&&!confirm('Move your current edits into a new '+y+' draft? The original year will stay unchanged.'))return;
  plan.year=+y;section='sales';person=plan.people[0].bands?'0':'base';comparison=null;changed();render();
 };
 function submit(action){
  const y=plan.year;
  const body={action,year:y,revision:book.revision,rules:plan,period:reference,confirmation:comparison?.confirmation||''};
  run(async active=>{
   info(action==='preview'?'Comparing both policies on the same receipts…':'Saving…');
   const data=await requestRules('',body);if(!active())return;info();
   if(action==='preview'){comparison=data;render();return}
   dirty=false;
   if(action==='publish'){
    if(!payPeriod.startsWith(String(y)))payPeriod=y+'-01';
    dialog.close();loadCommission();return;
   }
   const updated=await requestRules();if(!active())return;
   book=updated;
   if(action==='draft'){
    plan=clone(book.drafts[y]);render(true);status();
   }else choose(book.plans[y]?y:Object.keys(book.plans).at(-1));
  });
 }
 function go(key){section=key;expandedAgent=null;info();render()}
 function render(keep=false){
  const top=keep?pane.scrollTop:0;
  const opened=keep?[...pane.querySelectorAll('details')].map(d=>d.open):[];
  const years=[...new Set([...Object.keys(book.plans),...Object.keys(book.drafts),String(plan.year)])].sort();
  year.replaceChildren(...years.map(y=>new Option(y+(book.drafts[y]?' · Draft':''),y)));
  year.value=plan.year;year.disabled=$('rules-copy').disabled=!!comparison;
  pane.replaceChildren();nav.replaceChildren();jump.replaceChildren();
  dialog.classList.toggle('reviewing',!!comparison);
  if(comparison){showComparison();controls();pane.scrollTop=0;return}
  function item(id,label){
   const b=button(label,()=>go(id));if(id===section)b.setAttribute('aria-current','page');
   nav.append(b);jump.add(new Option(label,id));
  }
  nav.append(node('small','Core rules'));
  item('sales','Sales checkpoints');item('people','People & targets');item('terms','Eligibility');item('customers','Customer increases');
  nav.append(node('small','Special rules'));
  plan.specials.forEach((r,i)=>item('rule'+i,(r.enabled?'':'Off · ')+r.name));
  const add=button('+ Add rule',newRule,'re-add');nav.append(add);jump.add(new Option('+ Add rule','add'));
  nav.append(node('small','Annual'));item('pools','Incentive pools');item('history','Version history');
  jump.value=section;jump.onchange=()=>jump.value==='add'?newRule():go(jump.value);
  if(section.startsWith('rule'))special(Number(section.slice(4)));
  else ({sales,people,terms,customers,pools,history:historyPane})[section]();
  pane.querySelectorAll('details').forEach((d,i)=>{if(opened[i])d.open=true});
  controls();pane.scrollTop=top;
 }
 function checkpoints(steps,title,award=false){
  const rows=steps.map(([at,v],i)=>{
   const min=number(at,x=>steps[i][0]=x,title+' minimum '+(i+1));
   min.disabled=i===0&&!award;
   const value=number(v,x=>steps[i][1]=x,title+' payout '+(i+1),award?'RM':'Review');
   const del=button('×',()=>remove(steps,i),'re-delete','Remove checkpoint '+(i+1));
   del.disabled=(!award&&i===0)||steps.length===1;
   return [min,value,del];
  });
  return stack(table(['Minimum achieved (%)',award?'Pool (RM)':'Commission (%)',''],rows),
    line(button('+ Add checkpoint',()=>{steps.push([Number(steps.at(-1)[0])+10,steps.at(-1)[1]]);redraw()},'re-link')));
 }
 function sales(){
  const reps=plan.people.slice(0,-1),mgr=plan.people.at(-1);
  const options=[['base','Default for reps'],['manager','Manager · '+mgr.name],...reps.map((p,i)=>[String(i),p.name+(p.bands?' · Custom':'')])];
  const who=select(options,person,v=>{person=v;render()},'Rate schedule');
  const p=reps[Number(person)];
  const steps=person==='manager'?plan.managerBands:p?.bands||plan.repBands;
  pane.append(heading('Sales checkpoints','The highest checkpoint reached sets the rate on eligible collections for that invoice month.'),
    line(field('Rate schedule',who),...(p?[button(p.bands?'Use default':'Customize rates',()=>{
     if(p.bands&&!confirm('Replace this personal scale with the default?'))return;
     p.bands=p.bands?null:clone(plan.repBands);redraw();
    })]:[])));
  if(person==='base')pane.append(hint('Applies to '+(reps.filter(x=>!x.bands).map(x=>x.name).join(', ')||'new representatives')+'.'));
  if(p&&!p.bands)pane.append(hint('Using the default scale. Customize to edit this person separately.'));
  const box=checkpoints(steps,'Sales');
  if(p&&!p.bands)box.querySelectorAll('input,button').forEach(e=>e.disabled=true);
  pane.append(box,hint('Enter checkpoints in ascending order. A blank rate flags the band for review. Zero pays no commission.'));
  const sample=number(100,()=>{},'Test achievement');
  sample.oninput=update;const result=node('strong');
  function update(){
   const picked=steps.filter(s=>s[0]!=null&&s[0]<=sample.valueAsNumber).at(-1);
   result.textContent=picked?.[1]==null?'Review':fmt.format(picked[1])+'% commission';
  }
  box.addEventListener('input',update);update();
  pane.append(ctrl('div','re-example',node('span','At'),sample,node('span','% achieved'),node('span','→'),result));
  const compare=fold('Compare all rates');
  function refreshScales(){
   const scales=table(['Person','Rate scale'],plan.people.map((who,i)=>[button(who.name,()=>{person=i===reps.length?'manager':String(i);render()},'re-link'),
     (i===reps.length?plan.managerBands:who.bands||plan.repBands).map(([a,r])=>(a??'—')+'% → '+(r==null?'Review':r+'%')).join('  ·  ')]));
   compare.replaceChildren(compare.firstChild,scales);
  }
  compare.ontoggle=()=>{if(compare.open)refreshScales()};
  box.addEventListener('input',()=>{if(compare.open)refreshScales()});
  pane.append(compare);
 }
 function people(){
  const reps=plan.people.slice(0,-1);
  const inherited=i=>{
   const nums=Object.values(plan.targets).map(row=>row[i]).filter(v=>v!=null);
   return nums.length?amount(nums.reduce((a,b)=>a+b,0)):'Pending';
  };
  pane.append(heading('People & targets','Set a monthly target in RM for the year. Open a person for month-by-month changes. Blank targets use principal totals where available.'));
  const rows=plan.people.map((p,i)=>{
   const same=p.targets.every(v=>v===p.targets[0]);
   const target=number(same?p.targets[0]:null,v=>p.targets.fill(v),'Monthly target for '+p.name,same?inherited(i):'Varies');

   if(!same)target.disabled=true;
   return [button(i===reps.length?p.name+' · Manager':p.name||'New rep',()=>{expandedAgent=expandedAgent===i?null:i;render(true)},'re-link'),
    p.code,target,button(expandedAgent===i?'Close':'Edit',()=>{expandedAgent=expandedAgent===i?null:i;render(true)},'','Edit '+p.name)];
  });
  pane.append(table(['Person','Agent code','Monthly RM',''],rows));
  if(expandedAgent!=null){
   const i=expandedAgent,p=plan.people[i],manager=i===reps.length;
   const box=ctrl('div','re-card',node('h4',manager?'Manager':p.name||'New representative'));
   const code=input(p.code,v=>p.code=v.trim().toUpperCase(),'Agent code');
   box.append(grid(field('Name',input(p.name,v=>p.name=v,'Name')),field('Agent code',code)));
   const months=ctrl('div','re-months');
   monthNames.forEach((m,j)=>months.append(field(m,number(p.targets[j],v=>p.targets[j]=v,m+' target',inherited(i)))));
   box.append(months,line(button('Use January for all months',()=>{p.targets.fill(p.targets[0]);redraw()},'re-link'),
    button('Clear monthly overrides',()=>{p.targets.fill(null);redraw()},'re-link')));
   if(!manager)box.append(field('Unit target (reference)',number(p.unitTarget,v=>p.unitTarget=v,'Unit target','Optional')));
   box.append(hint('Agent codes link to invoices. Check any filters using the old code after a change.'));
   const done=button('Done',()=>{expandedAgent=null;render(true)},'primary');
   const actions=line(done);
   if(!manager&&reps.length>1)actions.append(button('Remove rep',()=>{
    if(!confirm('Remove this person and their targets from this year? Check special rule assignments before publishing.'))return;
    plan.people.splice(i,1);Object.values(plan.targets).forEach(r=>r.splice(i,1));
    expandedAgent=null;person='base';redraw();
   },'re-danger'));
   box.append(actions);pane.append(box);requestAnimationFrame(()=>box.scrollIntoView({block:'nearest'}));
  }
  pane.append(button('+ Add representative',()=>{
   expandedAgent=reps.length;
   plan.people.splice(reps.length,0,{code:'',name:'',targets:Array(12).fill(null),unitTarget:null,bands:null});
   redraw();pane.querySelector('.re-card input')?.focus();
  },'re-link'));
  const principalRows=Object.entries(plan.targets).map(([name,values])=>[
   name,...reps.map((p,i)=>number(values[i],v=>values[i]=v,name+' · '+p.name,'—')),
   button('×',()=>{delete plan.targets[name];redraw()},'re-delete','Remove '+name)]);
  const principal=fold('Monthly breakdown by principal',hint('Monthly overrides above take priority. Scroll across for all representatives.'),
   table(['Principal',...reps.map(p=>p.name),''],principalRows),
   button('+ Add principal',()=>{
    const label=prompt('Principal name')?.trim();if(!label)return;
    if(label in plan.targets){info('Choose a unique principal name.');return}
    plan.targets[label]=reps.map(()=>null);redraw();pane.querySelector('details').open=true;
   },'re-link'));
  pane.append(principal);
 }
 function terms(){
  pane.append(heading('Eligibility','These conditions apply to invoices issued in '+plan.year+'.'),
   grid(field('Minimum gross margin (%)',number(plan.gp,v=>plan.gp=v,'Minimum gross margin')),
    field('Payment window (months)',number(plan.window,v=>plan.window=v,'Payment window'))),
   field('Partial receipts',select([['share','Pay in proportion to receipts'],['full','Wait for full payment']],plan.full?'full':'share',v=>{plan.full=v==='full';changed()},'Partial receipts')),
   hint('The invoice date starts the window. The last day counts. Missing costs and disputed allocations require review.'),
   tags('Excluded agent codes',plan,'ignored','None'),
   hint('An explicit replacement rule for an excluded code can still pay the manager, for example on tender sales.'),
   tags('Customers excluded from standard override',plan,'noOverride','None'),
   tags('Rental product codes',plan,'rentals','None'),
   tags('Products needing rental verification',plan,'uncertain','None'),
   hint('Separate codes with commas. A confirmed rental takes precedence over rental verification.'));
 }
 function customers(){
  pane.append(heading('Customer increases','Increase the calculated commission on every matching invoice for the sales rep and manager. Sales and targets stay the same.'));
  if(plan.increases.length){
   pane.append(table(['Customer','AutoCount code','Increase (%)','Multiplier',''],plan.increases.map((r,i)=>{
    const factor=node('strong');
    const update=()=>{factor.textContent=r.percent>0?fmt.format(1+r.percent/100)+'×':'—'};
    update();
    return [input(r.name,v=>r.name=v,'Customer name '+(i+1)),
      input(r.customer,v=>r.customer=v.trim().toUpperCase(),'Customer code '+(i+1)),
      number(r.percent,v=>{r.percent=v;update()},'Increase percentage '+(i+1)),
      factor,button('×',()=>remove(plan.increases,i),'re-delete','Remove customer '+(i+1))];
   })));
  }
  pane.append(button('+ Add customer',()=>{
   plan.increases.push({name:'',customer:'',percent:null});redraw();
   pane.querySelector('tbody tr:last-child input').focus();
  },'re-link'),hint('Use one row per customer code. A 3% increase turns RM 100 in commission into RM 103. The invoice year determines the increase.'));
 }
 function newRule(){
  const empty=()=>({kind:'off',value:0,uom:'UNIT',amounts:[],full:false,eligible:[]});
  plan.specials.push({name:'New rule',enabled:true,channel:'any',mode:'replace',products:[],customers:[],agents:[],principals:[],exceptCustomers:[],exceptProducts:[],rep:{...empty(),kind:'percent'},manager:empty()});
  changed();go('rule'+(plan.specials.length-1));pane.querySelector('input').select();
 }
 function paymentEditor(p,label){
  const kind=select([['off','No payout'],['percent','% of collections'],['tier','Sales checkpoints'],['unit','RM per unit'],['ladder','Progressive unit bonus']],p.kind,v=>{
   p.kind=v;
   if(v==='tier'&&!p.bands)p.bands=[[0,0],[100,1]];
   if(v==='ladder'){if(!p.amounts.length)p.amounts=[0];p.full=true}
   if(v!=='ladder')p.full=false;
   redraw();
  },label+' calculation');
  const box=ctrl('div','re-card',node('h4',label),field('Calculation',kind));
  if(p.kind==='off')return box;
  if(p.kind==='tier'){
   box.append(field('Monthly target (RM)',number(p.target,v=>p.target=v,label+' product target')),
    hint('Only matching sales count. Each rep has a separate target. The manager uses all matching sales.'),
    checkpoints(p.bands,label+' product'));
  }
  if(['percent','unit'].includes(p.kind))box.append(field(p.kind==='percent'?'Rate (%)':'Amount (RM)',number(p.value,v=>p.value=v,label+' amount')));
  if(['ladder','unit'].includes(p.kind))box.append(field('AutoCount unit',input(p.uom,v=>p.uom=v.trim().toUpperCase(),label+' unit')));
  if(p.kind==='ladder'){
   box.append(hint('Full bonus per successive unit each year. Units beyond the list require review.'));
   p.amounts.forEach((v,i)=>box.append(line(node('span','#'+(i+1)),number(v,x=>p.amounts[i]=x,label+' unit '+(i+1)),button('×',()=>remove(p.amounts,i),'re-delete','Remove unit '+(i+1)))));
   box.append(button('+ Add unit',()=>{p.amounts.push(p.amounts.at(-1)??0);redraw()},'re-link'));
  }
  if(!plan.full)box.append(toggle('Full payment required',p.full,v=>p.full=v));
  else box.append(hint('Full payment required by eligibility settings.'));
  if(p.eligible.length||p.kind==='ladder')box.append(tags('Approved payee codes',p,'eligible','All payees'),hint('Unlisted payees require review.'));
  return box;
 }
 function special(i){
  const r=plan.specials[i];
  const move=dir=>{plan.specials.splice(i,1);plan.specials.splice(i+dir,0,r);section='rule'+(i+dir);redraw()};
  const earlier=button('↑',()=>move(-1),'','Move rule earlier'),later=button('↓',()=>move(1),'','Move rule later');
  earlier.disabled=i===0;later.disabled=i===plan.specials.length-1;
  const name=input(r.name,v=>r.name=v,'Rule name');
  name.onchange=()=>{nav.querySelector('[aria-current]').textContent=r.name;jump.selectedOptions[0].textContent=r.name};
  pane.append(heading('Special rule','Rules run from top to bottom. The first matching replacement wins. All matching additional bonuses stack.'),
   line(field('Rule name',name),toggle('Enabled',r.enabled,v=>{r.enabled=v;redraw()}),earlier,later),
   grid(field('Effect',select([['replace','Replace standard & override'],['add','Add a bonus']],r.mode,v=>{r.mode=v;changed()},'Effect')),
    field('Transaction',select([['any','Sales and rentals'],['sale','Sales only'],['rental','Rentals only']],r.channel,v=>{r.channel=v;changed()},'Transaction'))),
   node('h4','Which invoices qualify?'),hint('Match every filled field. Separate alternatives with commas. Blank fields include all.'),
   grid(tags('Product codes',r,'products'),tags('Principal names',r,'principals'),tags('Customer codes',r,'customers'),tags('Sales agent codes',r,'agents')),
   fold('Choose sales agents',ctrl('div','re-grid',...plan.people.map(p=>toggle(p.name+' · '+p.code,r.agents.some(a=>a.toUpperCase()===p.code.toUpperCase()),checked=>{
    r.agents=r.agents.filter(a=>a.toUpperCase()!==p.code.toUpperCase());if(checked)r.agents.push(p.code);
    pane.querySelector('[aria-label="Sales agent codes"]').value=r.agents.join(', ');
   })))),

   fold('Exceptions'+(r.exceptProducts.length+r.exceptCustomers.length?' · '+(r.exceptProducts.length+r.exceptCustomers.length):''),grid(tags('Exclude products',r,'exceptProducts','None'),tags('Exclude customers',r,'exceptCustomers','None'))),
   grid(paymentEditor(r.rep,'Sales rep'),paymentEditor(r.manager,'Manager')),
   line(button('Duplicate',()=>{
    const copy=clone(r);copy.name+=' copy';plan.specials.splice(i+1,0,copy);changed();go('rule'+(i+1));
   }),button('Delete rule',()=>{if(confirm('Delete '+r.name+' from this draft?')){plan.specials.splice(i,1);changed();go('sales')}},'re-danger')));
  pane.querySelector('[aria-label="Sales agent codes"]').addEventListener('input',()=>{
   pane.querySelectorAll('details:first-of-type input[type=checkbox]').forEach((e,j)=>e.checked=r.agents.some(a=>a.toUpperCase()===plan.people[j].code.toUpperCase()));
  });
 }
 function pools(){
  pane.append(heading('Annual incentive pools','Year-to-date standard sales by principal. Pools are indicative and excluded from monthly payments.'));
  plan.pools.forEach((pool,i)=>{
   const box=fold(pool.name+' · RM '+amount(pool.target),
    grid(field('Principal',input(pool.name,v=>pool.name=v,'Principal name')),field('Annual target (RM)',number(pool.target,v=>pool.target=v,'Annual target'))),
    checkpoints(pool.steps,'Pool',true),button('Remove pool',()=>remove(plan.pools,i),'re-danger'));
   box.addEventListener('input',()=>box.firstChild.textContent=pool.name+' · RM '+amount(pool.target));pane.append(box);
  });
  pane.append(button('+ Add pool',()=>{plan.pools.push({name:'New principal',target:0,steps:[[100,0]]});redraw();const d=[...pane.querySelectorAll('details')].at(-1);d.open=true;d.querySelector('input').focus()},'re-link'));
  const memo=node('textarea');memo.rows=3;memo.value=plan.memo;memo.maxLength=1500;
  memo.oninput=()=>{plan.memo=memo.value;changed()};
  pane.append(field('Annual notes shown on the report',memo));
 }
 function historyPane(){
  const y=plan.year;
  pane.append(heading('Version history','Load a previous version into the editor. Preview and publish it to restore those rules.'));
  const versions=(book.history[y]||[]).map((at,i)=>[i+1,'Version '+(i+1),at.slice(0,16).replace('T',' ')+' MYT']).reverse();
  if(book.originals.includes(y))versions.push([0,'Original rules','Initial configuration']);
  for(const [id,name,time] of versions){
   pane.append(line(node('strong',name),node('span',time),button('Load',()=>{
    if(!mayLeave())return;
    run(async active=>{
     const v=await requestRules('?year='+y+'&version='+id);
     if(active()){plan=v;person='base';changed();go('sales')}
    });
   })));
  }
  if(book.drafts[y])pane.append(button('Discard saved draft',()=>{
   if(confirm('Discard the shared draft for '+y+'? Published rules will stay unchanged.'))submit('discard');
  },'re-danger'));
 }
 function showComparison(){
  const c=comparison,before=c.before.rows,after=c.after.rows;
  const options=Object.keys(book.plans).flatMap(y=>monthNames.map((m,i)=>[y+'-'+String(i+1).padStart(2,'0'),m+' '+y])).filter(([k])=>k<=book.current);
  const summary=rows=>rows.reduce((s,r)=>s+r.total,0);
  const delta=v=>(v>0?'+':'')+amount(v);
  const metric=(title,v)=>stack(node('span',title),node('strong',v));
  const left=summary(before),right=summary(after);
  pane.append(heading('Preview '+plan.year+' rules','Compare the same receipts using the published rates and your draft. Earlier invoice years keep their own rules.'),
    line(field('Compare on',select(options,reference,v=>{reference=v;submit('preview')},'Comparison month')),hint(c.source)),
    ctrl('div','re-totals',metric('Published (RM)',amount(left)),metric('Draft (RM)',amount(right)),metric('Change (RM)',delta(right-left))));
  if(!reference.startsWith(plan.year))pane.append(hint('Simulation only. This applies your '+plan.year+' draft to '+reference.slice(0,4)+' invoices in the comparison. It will only be published for '+plan.year+'.'));
  const agents=new Set([...before,...after].map(r=>r.agent));
  pane.append(table(['Person','New target','Rate','Before','After','Change RM'],[...agents].map(k=>{
   const a=before.find(x=>x.agent===k),b=after.find(x=>x.agent===k);
   return [(b||a).name,b?.target??'—',b?.rate==null?'—':fmt.format(b.rate)+'%',a?.total??'—',b?.total??'—',delta((b?.total||0)-(a?.total||0))];
  })));
  const original=book.plans[plan.year];
  const summaryChanges=[];
  if(original){
   const labels={increases:'Customer increases',people:'People or monthly targets',repBands:'Default sales checkpoints',managerBands:'Manager checkpoints',window:'Payment window',full:'Partial payments',gp:'Minimum margin',ignored:'Excluded agents',noOverride:'Override exclusions',rentals:'Rentals',uncertain:'Rental review',pools:'Annual pools',targets:'Principal targets',memo:'Annual notes'};
   for(const [k,label] of Object.entries(labels))if(JSON.stringify(original[k])!==JSON.stringify(plan[k]))summaryChanges.push(label);
   const prev=original.specials.map(x=>x.name),next=plan.specials.map(x=>x.name);
   for(const name of new Set([...prev,...next])){
    if(!prev.includes(name))summaryChanges.push('Added '+name);
    else if(!next.includes(name))summaryChanges.push('Removed '+name);
    else if(JSON.stringify(original.specials[prev.indexOf(name)])!==JSON.stringify(plan.specials[next.indexOf(name)]))summaryChanges.push('Changed '+name);
   }
   if(prev.filter(x=>next.includes(x)).join('|')!==next.filter(x=>prev.includes(x)).join('|'))summaryChanges.push('Rule order');
  }
  pane.prepend(ctrl('div','re-diff',node('strong',original?'Changes':'New policy'),node('span',original?(summaryChanges.join(' · ')||'No changes from published rules'):plan.year+' · '+plan.people.length+' people · '+plan.specials.length+' special rules')));
  const warnings=[...c.after.notes,...after.filter(r=>r.issues.length).map(r=>r.name+' · '+r.issues.join(', '))];
  if(warnings.length)pane.append(fold('Needs review ('+warnings.length+')',...warnings.map(hint)));
  if(c.after.pools.length)pane.append(fold('Annual incentives',table(['Principal','Target','Sales YTD','Top pool','Indicative'],c.after.pools)));
  pane.append(ctrl('div','re-notice','Publishing recalculates all '+plan.year+' invoices, including past reports and later collections. This changes the website and exports for everyone. No payments are sent.'));
 }
})();
