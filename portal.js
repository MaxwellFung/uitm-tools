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
let paySeq=0, payPassword='', payPeriod='';
const payMonth=$('pay-month'), payContent=$('pay-content'), payExport=$('pay-export');
function clearCommission(){
 paySeq++;payPassword='';$('pay-password').value='';$('pay-unlock').hidden=true;
 payMonth.replaceChildren();payContent.replaceChildren();$('pay-status').textContent='';
 payMonth.disabled=payExport.disabled=true;
}
payMonth.onchange=()=>{payPeriod=payMonth.value;loadCommission()};
payExport.onclick=()=>loadCommission(true);
$('pay-unlock').onsubmit=e=>{
 e.preventDefault();payPassword=$('pay-password').value;$('pay-password').value='';loadCommission();
};
async function loadCommission(exporting=false){
 const id=++paySeq;
 const status=$('pay-status');
 payExport.disabled=payMonth.disabled=true;
 $('pay-unlock').hidden=true;
 if(!exporting)payContent.replaceChildren();
 status.textContent=exporting?'Preparing workbook…':'Loading commissions…';
 try{
  const response=await fetch('/api/commission?'+new URLSearchParams({period:payPeriod,export:exporting}),
   {method:'POST',cache:'no-store',redirect:'error',headers:{Authorization:'Bearer '+key,'X-Commission-Password':payPassword}});
  if(id!==paySeq)return;
  if(response.status===401){signout();$('error').textContent='Session expired. Sign in again.';return}
  if(!response.ok){
   const err=await response.json();
   if(id!==paySeq)return;
   if([403,429].includes(response.status)){
    payPassword='';payContent.replaceChildren();$('pay-unlock').hidden=false;$('pay-password').focus();
   }
   status.textContent=typeof err.detail==='string'?err.detail:'Check commission settings.';
   return;
  }
  if(exporting){
   const blob=await response.blob();if(id!==paySeq)return;
   const a=node('a');a.href=URL.createObjectURL(blob);
   a.download='UITM-commission-'+payPeriod+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
   status.textContent='';return;
  }
  const result=await response.json();if(id!==paySeq)return;
  payPeriod=result.period;
  payMonth.replaceChildren(...result.months.map(m=>new Option(
    new Date(m+'-01T00:00:00').toLocaleDateString('en-GB',{month:'long',year:'numeric'}),m)));
  payMonth.value=payPeriod;status.textContent='';
  drawCommission(result);
 }catch(e){
  if(id===paySeq)status.textContent='Unable to load commissions. Reopen this tab to retry.';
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
 const banner=node('p',result.demo?'Sample transactions · For testing only. No live receipts or payroll data.':
  'Imported ledger · Provisional calculations. Verify review items before payment.');
 banner.className='pay-banner';
 const metrics=node('div');metrics.className='pay-metrics';
 for(const [label,value] of [['Calculated commission','RM '+amount(sum('total'))],
    ['Standard collections','RM '+amount(sum('base')-rows.at(-1).base)],
    ['Pending commission','RM '+amount(sum('pending'))],['Needs review',review+' of '+rows.length]]){
  const box=node('div');box.append(node('span',label),node('strong',value));metrics.append(box);
 }
 payContent.append(banner,metrics);
 for(const note of result.notes)payContent.append(node('p',note));
 const detail=node('div');detail.className='pay-detail';detail.hidden=true;
 const buttons=[];
 // Keep the export's sales and target numeric. Combine them only in the dashboard.
 const headings=['Sales rep','Sales / target (RM)','Achieved','Commission rate',...result.head.slice(1,8),...result.head.slice(12)];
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
   const explain=r.rate==null?'Rate awaiting review':amount(r.sales)+' ÷ '+amount(r.target)+' = '+display(r.pct)+'% achieved · '+display(r.rate)+'% earned this month';
   detail.append(node('p',explain+'. Each receipt uses its own invoice month’s rate.'));
   if(r.issues.length)detail.append(node('p','Review · '+r.issues.join(' · ')));
   if(r.details.length){
    const select=node('select');select.setAttribute('aria-label','Filter invoice details');
    for(const s of ['All entries',...new Set(r.details.map(d=>d[9]))])select.add(new Option(s,s));
    const entries=node('div');
    select.onchange=()=>entries.replaceChildren(payTable(result.detailHead,
      r.details.filter(d=>!select.selectedIndex||d[9]===select.value)));
    select.onchange();detail.append(select,entries);
   }
  };
  const sales=node('span',amount(r.sales)+' / ');
  sales.append(node('strong',r.target?amount(r.target):'No target'));
  const achieved=node('span',r.pct==null?'—':display(r.pct)+'%');
  if(r.pct!=null){
   const progress=node('progress');
   progress.max=100;progress.value=Math.min(100,Math.max(0,r.pct));
   progress.setAttribute('aria-hidden','true');
   achieved.className=r.pct>=100?'pay-achieved met':'pay-achieved';
   achieved.prepend(progress);
  }
  const total=r.issues.length?(r.total?amount(r.total)+' *':'Review'):r.total;
  const rate=r.rate==null?'—':display(r.rate)+'%';
  return [btn,sales,achieved,rate,total,...r.values.slice(2,8).map(v=>v||'—'),...r.values.slice(12)];
 }));
 table.classList.add('pay-main');
 table.firstChild.setAttribute('aria-label','Commission by salesperson');
 payContent.append(node('p','Select a name to inspect receipts. Totals include calculated amounts only. Review or * indicates incomplete data.'),table,detail);
 const rules=node('div');rules.className='pay-rules';
 const annual=paySection('Annual incentives · excluded from monthly totals',
  node('p','Year-to-date ordinary sales by principal. A pool is shown when the threshold is reached. The proposed 2027 split gives 50% to the leader and divides the remainder among other contributors by sales.'),
  payTable(['Principal','Target','Sales YTD','Full pool','Indicative pool'],result.pools),
  node('p',period.startsWith('2027')?'Separate LiverScan proposal · 15 machines / RM 3 million. RM 30,000 pool, 10% to the leader and 90% shared by contribution including the leader. Tender target RM 4,116,000 with no pool.':
  '2026 pools have 80% and 100% thresholds. Tender target RM 2,280,000 with no pool.'),
  payTable(['Principal','2026 pool at 80%','2026 pool at 100%','2027 proposed pool'],p.annual.map(a=>[a[0],a[2],a[3],a[5]])));
 payContent.append(annual,node('h3','Assumptions & parameters'),rules);
 const eligibility=paySection('Payment eligibility and timing',
  node('p','Documented · Customer payment within six calendar months, including the last day. Gross profit must be at least 15% per product.'),
  node('p','Assumed · Invoice-month sales set the rate, even for later collections. Unpaid and low-margin ordinary sales count toward target. Sales are net of discounts and tax in RM. GP uses historical line cost.'),
  node('p','Partial collections earn a proportional share, rounded cumulatively to sen. Pending is the unpaid potential at month end. Excluded base shows late, expired or low-margin amounts considered this month. Credits require a signed adjustment.'));
 eligibility.open=true;
 rules.append(eligibility,
  paySection('Monthly targets by principal',node('p','Assumed · Targets are combined per person across principals. Both portfolios count together for the representative with two targets. The preview uses their combined team total as the group target.'),
   payTable(['Principal',...p.names.slice(0,p.rates.length)],Object.entries(p.targets).map(([k,v])=>[k,...v]))),
  paySection('Standard rates and sales agent codes',
   node('p','2026 · Below 65% earns 0% (assumed), then 1% from 65%, 2% from 85% and 3% from 100%. The proposed 2027 scale assumes zero below 85% and uses the printed rates.'),
   payTable(['Representative','Agent','2027 ≥85%','2027 ≥100%','LiverScan unit target'],p.names.slice(0,-1).map((name,i)=>
    [name,p.agents[i],...(p.rates[i]||[null,null]).map(v=>v==null?null:amount(v)+'%'),p.units[i]?.toString()])),
   node('p','No personal payout · '+p.nil.concat(p.inactive||[]).join(', '))),
  paySection('Manager override and tender',
   node('p',p.names.at(-1)+' · '+p.agents.at(-1)+' · Group sales determine the override. The same collections can pay a rep and a manager. The standard collections summary counts reps only.'),
   node('p','2026 · 0.20% below 80%, 0.50% from 80%, 1% from 100%. 2027 · Zero below 80%, unresolved from 80% to below 85%, 0.42% from 85%, 0.84% from 100%.'),
   node('p','Tender · 0.5% on TENDER 999 receipts for '+p.excluded[0]+' in 2026 and '+p.excluded.join(' and ')+' in 2027. Assumed override exclusion applies only to tender in 2026 and both customers in 2027.')),
  paySection('Reagent and LiverScan',
   node('p','REAGENT-T · RM 0.15 per test for the rep and RM 0.075 for the manager. Test counts require verified conversion. Special sales are excluded from ordinary targets and commissions.'),
   node('p','LS 001, LS 002, LS 002-L · 1% for the manager on sales. Rep rental rate 2%. Unit bonuses assume invoice order within each calendar year and full payment, with no minimum unit gate.'),
   payTable(['Unit','Bonus RM'],result.units.map((v,j)=>[String(j+1),v]))),
  paySection('Policy decisions still open',
   node('p','Confirm group target, 2027 effective date and manager gap, 2026 customer exclusion, and whether principal targets apply separately.'),
   node('p','Confirm credit reversals, eligibility of special sales, rental classification, test conversions, annual leader assignments, annual incentive approval, unit reset and bonuses after unit six. Unpriced lines are held for review.')));
}
