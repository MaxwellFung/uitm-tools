'use strict';
const $=id=>document.getElementById(id);
let key='', data=null, col=null, dir=-1, seq=0;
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

 seq++;data=null;key='';$('key').value='';$('rows').replaceChildren();$('head').replaceChildren();
 $('board').hidden=true;$('login').hidden=false;$('error').textContent='';$('search').value='';$('review').checked=false;
 $('key').focus();
}
function issue(row){return Object.hasOwn(data.issues,row[1]) ? data.issues[row[1]] : ''}
function render(){
 if(!data)return;
 col??=data.headers.length-1;
 const demand=data.headers.indexOf('Monthly demand'),firstMonth=data.headers.indexOf('HQ')+1;
 const search=$('search').value.trim().toLowerCase();
 const rows=data.rows.filter(r=>r.slice(0,3).join(' ').toLowerCase().includes(search)&&(!$('review').checked||issue(r)));
 rows.sort((a,b)=>{
 const x=a[col],y=b[col];
 if(x==null||y==null)return Number(x==null)-Number(y==null);
 return dir*(typeof x==='number'?x-y:x.localeCompare(y,'en',{numeric:true}))||a[1].localeCompare(b[1]);
 });
 $('count').textContent=rows.length+' products · '+rows.filter(r=>issue(r)).length+' to review';
 $('head').replaceChildren(...data.headers.map((h,i)=>{
 const th=document.createElement('th'),btn=document.createElement('button');
 th.scope='col';btn.textContent=h+(col===i?(dir>0?' ↑':' ↓'):'');
 if(i===col)th.setAttribute('aria-sort',dir>0?'ascending':'descending');
 btn.onclick=()=>{dir=i===col?-dir:i<demand?1:-1;col=i;render()};th.append(btn);return th;
 }));
 const frag=document.createDocumentFragment();
 for(const r of rows){
 const tr=document.createElement('tr');
 r.forEach((v,i)=>{
 const td=document.createElement('td');
 td.textContent=v==null?'—':typeof v==='number'?fmt.format(v):v;
 if(i>=demand)td.className='stock-number'+(i>=firstMonth?' stock-forecast-cell':'');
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
 const res=await fetch('/api/forecast?'+args,{headers:{'X-UITM-Client':'portal'},cache:'no-store',redirect:'error'});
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
  const pending=fetch('/api/login',{method:'POST',headers:{'X-UITM-Client':'portal','X-Website-Password':input.value},redirect:'error',cache:'no-store'});
  input.value='';
  const res=await pending;
  if(res.status>=500)throw Error();
  if(!res.ok){$('error').textContent=res.status===429?'Wait a minute before trying again.':'Check the website password.';return}
  key=true;
  $('login-status').textContent='Loading forecast…';
  await request();
 }catch{$('error').textContent='Cannot reach the website. Try again.'}
 finally{
  button.disabled=input.disabled=false;
  $('login-status').textContent='Sign in';
  if(!$('login').hidden)input.focus();
 }
};
const sessionChannel=typeof BroadcastChannel==='function'?new BroadcastChannel('uitm-session'):null;
if(sessionChannel)sessionChannel.onmessage=({data})=>{
 if(data==='logout')signout();
 if(data==='lock')clearCommission();
};
$('logout').onclick=async ()=>{
 const pending=fetch('/api/logout',{method:'POST',headers:payHeaders(),keepalive:true,redirect:'error'});
 signout();
 sessionChannel?.postMessage('logout');
 try{
  const response=await pending;
  if(!response.ok&&response.status!==401)throw Error();
 }catch{$('error').textContent='Sign out could not be confirmed. Clear site cookies before leaving this device.'}
};
$('refresh').onclick=()=>{if($('planning').hidden)request();else refreshPlan()};
$('months').onchange=()=>request();
$('search').oninput=render;$('review').onchange=render;
document.querySelectorAll('[data-format]').forEach(b=>b.onclick=()=>request(b.dataset.format));
setInterval(()=>{
 if(!key||document.hidden||$('board').hidden||!$('commission').hidden)return;
 if($('planning').hidden)request();else loadPlan();
},300000);
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});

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
function remember(view){
 try{sessionStorage.setItem('uitm-view',JSON.stringify(view))}catch{}
}
function selectTab(tab){
 remember({tab:tab.hash,period:payPeriod});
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
 if(!$('commission').hidden){if(!payTicket)resumeCommission();return}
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
 for(const title of ['Supplier / Principal','Product / code','Sales total','Avg / mo','WH11','Incoming','Pending','Balance','Cover (mo)','Buffer qty',...plan.months,'6-mo qty','Unit AUD','Total AUD']){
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
  tr.append(node('td',row.supplier),product);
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
   method:'POST',headers:{'X-UITM-Client':'portal','Content-Type':'application/json'},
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
let payTicket='',payTimer;
function payHeaders(){
 return {'X-UITM-Client':'portal'};
}
function clearCommission(){
 paySeq++;clearTimeout(payTimer);

 payTicket='';
 if($('rules-editor').open)$('rules-editor').close();
 $('pay-panel').hidden=true;$('pay-lock').hidden=false;
 $('pay-secret').value='';$('pay-lock-message').textContent='';
 $('pay-lock').querySelector('button').disabled=false;
 payMonth.replaceChildren();payContent.replaceChildren();$('pay-status').textContent='';
 payMonth.disabled=payExport.disabled=true;
}
function showCommission(seconds){
 clearTimeout(payTimer);
 payTicket=true;
 payTimer=setTimeout(clearCommission,seconds*1000);
 $('pay-lock').hidden=true;$('pay-panel').hidden=false;
 loadCommission();
}
async function resumeCommission(){
 const id=++paySeq;
 $('pay-lock').hidden=true;
 try{
  const response=await fetch('/api/session',{headers:payHeaders(),cache:'no-store',redirect:'error'});
  if(!response.ok)throw Error();
  const state=await response.json();
  if(id!==paySeq)return;
  if(!state.active){signout();return}
  if(state.seconds>0)showCommission(state.seconds);
  else clearCommission();
 }catch{
  if(id!==paySeq)return;
  clearCommission();
  $('pay-lock-message').textContent='Could not check access. Refresh to retry.';
 }
}
$('pay-relock').onclick=async ()=>{
 const pending=fetch('/api/commission/lock',{method:'POST',headers:payHeaders(),keepalive:true,redirect:'error'});
 clearCommission();
 sessionChannel?.postMessage('lock');
 $('pay-secret').focus();
 try{
  const response=await pending;
  if(response.status===401)signout();
  else if(!response.ok)throw Error();
 }catch{$('pay-lock-message').textContent='Lock could not be confirmed. Sign out before leaving this device.'}
};
$('pay-lock').onsubmit=async e=>{
 e.preventDefault();
 const button=e.target.querySelector('button'), input=$('pay-secret'), message=$('pay-lock-message');
 if(button.disabled)return;
 const id=++paySeq;
 button.disabled=true;message.textContent='Unlocking…';
 try{
  const pending=fetch('/api/commission/unlock',{method:'POST',redirect:'error',cache:'no-store',
   headers:{'X-UITM-Client':'portal','X-Commission-Password':input.value}});
  input.value='';
  const response=await pending;
  const result=await response.json();
  if(id!==paySeq)return;
  if(response.status===401){signout();return}
  if(!response.ok){message.textContent=result.detail||'Unable to unlock Commission.';input.focus();return}
  showCommission(result.seconds);
 }catch{if(id===paySeq)message.textContent='Unable to unlock Commission. Try again.'}
 finally{input.value='';if(id===paySeq||payTicket)button.disabled=false}
};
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
   {method:'POST',cache:'no-store',redirect:'error',headers:payHeaders()});
  if(id!==paySeq)return;
  if(response.status===401){signout();$('error').textContent='Session expired. Sign in again.';return}
  if(response.status===403){clearCommission();return}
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
  remember({tab:'#commission',period:payPeriod});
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
function reconciliation(r){
 const wrap=payTable(['Date','Invoice','Credit note','Agent','Principal','Item','Net RM',r.salesOnly?'Treatment':'Target treatment','Counted RM'],r.salesLines);
 const foot=wrap.firstChild.createTFoot().insertRow();
 const label=foot.insertCell();label.colSpan=6;label.textContent='Subtotal';
 foot.insertCell().textContent=amount(r.salesLines.reduce((sum,line)=>sum+line[6],0));
 foot.insertCell();
 foot.insertCell().textContent=amount(r.sales);
 return paySection('Sales reconciliation · RM '+amount(r.sales),
  node('p','Dates show when each invoice or credit note was issued. Net includes all lines. Counted matches the sales figure above.'),wrap);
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
 const table=payTable(headings,[...rows,...(result.otherRows||[])].map(r=>{
  const btn=node('button',r.name);buttons.push(btn);btn.setAttribute('aria-expanded','false');
  if(r.salesOnly && r.agent && r.name!==r.agent){
   btn.classList.add('category-label');
   const label=node('span',r.name);
   label.append(node('small',r.agent));btn.replaceChildren(label);
  }
  btn.onclick=()=>{
   const open=btn.getAttribute('aria-expanded')==='false';
   buttons.forEach(b=>b.setAttribute('aria-expanded','false'));
   btn.setAttribute('aria-expanded',String(open));detail.hidden=!open;
   if(!open)return;
   const close=node('button','Close');close.onclick=()=>{btn.click();btn.focus({preventScroll:true})};
   const heading=node('div');heading.className='pay-bar';
   heading.append(node('h3',r.name+' · '+r.agent),close);
   if(r.salesOnly){
    detail.replaceChildren(heading,node('p','Sales only. This code has no individual target or commission. Its sales may also appear in group totals.'),reconciliation(r));
    return;
   }
   const parts=Object.entries({...r.parts,Adjustment:r.adjustment}).filter(([,v])=>v)
    .map(([k,v])=>k+' '+amount(v)).join(' + ');
   detail.replaceChildren(heading,node('strong',(parts||'No calculated payments')+' = RM '+amount(r.total)));
   const explain=r.inactive?'Inactive · sales shown for reference only':r.rate==null?'Rate awaiting review':amount(r.sales)+' ÷ '+amount(r.target)+' = '+display(r.pct)+'% achieved · '+fmt.format(r.rate)+'% earned this month';
   detail.append(node('p',explain+'. The invoice month sets the rate. '+(p.full?'Commission is released once the entire invoice clears.':'Receipts release proportional commission.')+' Pending RM is an estimate.'));
   if(r.salesLines?.length)detail.append(reconciliation(r));
   const trails=Object.entries(r.settlements||{});
   if(trails.length){
    const pick=node('select'),history=node('div');
    pick.setAttribute('aria-label','Invoice payment history');
    for(const [label] of trails)pick.add(new Option(label,label));
    pick.onchange=()=>history.replaceChildren(payTable(['Date','Type','Reference','Applied RM','Balance RM'],trails[pick.selectedIndex][1]));
    pick.onchange();
    detail.append(paySection('Invoice payment history',pick,history));
   }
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
  if(r.salesOnly)return [btn,amount(r.sales)+' / No target','—','—','Sales only',...Array(headings.length-5).fill('—')];
  const sales=node('span',amount(r.sales)+' / ');
  sales.append(node('strong',r.inactive?'Inactive':r.target==null?'Target pending':amount(r.target)));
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
   node('p','At least '+p.gp+'% gross margin. Payment within '+p.window+' calendar months of invoice, including the deadline. '+(p.full?'Full settlement requires receipts and linked credits to cover all invoice lines.':'Each receipt releases proportional commission.')+(p.salesRules.reviewAdvances?' Advance payments require review.':' Matched advances apply on the invoice date.')),
   node('p',p.salesRules.allowMissingCost?'Missing costs bypass the margin check.':'Missing costs require review.'),
   node('p','Invoice-month rates apply to later collections. Unpaid and low-margin standard sales count toward the monthly target. Credits reduce sales in the credit-note month. Only excess commission already earned is reversed.'),
   node('p','Customers excluded from sales achievement and all commissions · '+list(result.excludedCustomers||[])),
   node('p','Exclude invoice numbers containing · '+list(p.salesRules.excludedInvoiceText)),
   node('p','Exclude credit note numbers containing · '+list(p.salesRules.excludedCreditText)),
   node('p','Excluded products · '+list(p.salesRules.excludedProducts)+'. Inactive reps · '+list(p.salesRules.inactive)),
   node('p','Sales-only agents · '+list(p.ignored)+'. Explicit replacement rules for these agents can pay the manager. Manager override exclusions · '+list(p.noOverride)),
   node('p','Rental codes · '+list(p.rentals)+'. Verify rental status · '+list(p.uncertain))),
  paySection('Sales checkpoints · achievement → commission',payTable(['Name','Agent','Checkpoints'],rates)),
  paySection('Monthly targets · '+period,payTable(['Name','Monthly target (RM)'],rows.map(r=>[r.name,r.inactive?'Inactive':r.target??'Pending'])),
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
 return text+(p.eligible.length?' · '+p.eligible.join(', '):'');
}
function scopeSummary(r){
 const labels={products:'Products',agents:'Agents',customers:'Customers',principals:'Principals',exceptProducts:'Except products',exceptCustomers:'Except customers'};
 return [r.channel==='any'?'':r.channel==='sale'?'Sales only':'Rentals only',...Object.entries(labels).map(([k,v])=>r[k].length?v+' '+r[k].join(', '):'')].filter(Boolean).join(' · ')||'Choose a filter';
}

// Annual policy editor. Only authenticated server previews can be published.
(()=>{
 const dialog=$('rules-editor'),pane=$('rules-pane'),nav=$('rules-nav'),options=$('year-options'),actions=$('year-actions'),foot=$('rules-footer'),year=$('rules-year'),alert=$('rules-alert');
 const monthNames=Array.from({length:12},(_,i)=>new Date(2000,i,1).toLocaleString('en-GB',{month:'short'}));
 const clone=v=>JSON.parse(JSON.stringify(v));
 let book,plan,section,dirty=false,person=0,comparison=null,reference,busy=false,seq=0;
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
  for(const el of [pane,nav,options,foot,year,$('rules-copy')])el.inert=value;
  dialog.setAttribute('aria-busy',String(value));
 }
 async function requestRules(query='',body){
  const response=await fetch('/api/commission/rules'+query,{method:body?'POST':'GET',redirect:'error',cache:'no-store',
   headers:{...payHeaders(),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
  if(response.status===401){signout();throw Error('Session expired.')}
  if(response.status===403){clearCommission();throw Error('Unlock Commission again.')}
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
  const latest=Math.min(Number(book.current.slice(0,4)),plan.year);
  const yr=Object.keys(book.plans).filter(k=>+k<=latest).sort().at(-1);
  reference=payPeriod?.startsWith(yr)&&payPeriod<=book.current?payPeriod:yr+'-'+(yr===book.current.slice(0,4)?book.current.slice(5):'12');
  go('sales');
 }
 function mayLeave(){return !dirty||confirm('Discard unsaved edits to '+plan.year+'?')}
 function defaultYear(){
  const years=Object.keys(book.plans);
  return [payPeriod.slice(0,4),book.current.slice(0,4)].find(y=>book.plans[y])||years.at(-1);
 }
 $('manage-rules').onclick=()=>{
  pane.replaceChildren(hint('Loading rules…'));nav.replaceChildren();foot.replaceChildren();year.replaceChildren();actions.replaceChildren();
  year.disabled=true;options.hidden=$('rules-copy').hidden=true;
  dialog.showModal();
  run(async active=>{
   const data=await requestRules();if(!active())return;
   book=data;choose(defaultYear());
  });
 };
 dialog.oncancel=e=>{
  if(options.open){e.preventDefault();options.open=false;options.firstChild.focus();return}
  if(busy||!mayLeave())e.preventDefault();
 };
 dialog.onclose=()=>{seq++;setBusy(false);book=plan=comparison=null;dirty=false;options.open=false;
  for(const el of [nav,pane,foot,actions,year])el.replaceChildren();info()};
 $('rules-close').onclick=()=>{if(!busy&&mayLeave())dialog.close()};
 dialog.addEventListener('click',e=>{if(!options.contains(e.target))options.open=false});
 dialog.addEventListener('focusin',e=>{if(!options.contains(e.target))options.open=false});
 window.addEventListener('beforeunload',e=>{if(dialog.open&&dirty){e.preventDefault();e.returnValue=''}});
 year.onchange=()=>{if(mayLeave())choose(year.value);else year.value=plan.year};
 $('rules-copy').onclick=()=>go('create');
 function yearActions(){
  const y=plan.year;
  actions.replaceChildren();
  if(book.plans[y])actions.append(button('Version history',()=>go('history')));
  if(book.drafts[y]&&book.plans[y])actions.append(button('Discard draft',()=>{
   if(confirm('Discard the shared draft and any edits for '+y+'? Published rules will stay unchanged.'))submit('discard');
  }));
  if(!book.originals.includes(y)&&(!book.plans[y]||y>Number(book.current.slice(0,4)))){
   actions.append(button('Delete year',()=>go('delete'),'re-danger'));
  }
 }
 function yearForm(){
  const y=plan.year,creating=section==='create';
  const years=Object.keys({...book.plans,...book.drafts});
  const inputYear=number(Math.max(...years,y)+1,()=>{},'New year');
  inputYear.min=2026;inputYear.max=2199;inputYear.step=1;inputYear.oninput=()=>info();
  function confirmYear(){
   if(creating){
    const next=inputYear.valueAsNumber;
    if(!inputYear.checkValidity()||!Number.isInteger(next)||next===y||years.includes(String(next))){
     info('Enter an unused year between 2026 and 2199.');inputYear.focus();return;
    }
    if(dirty&&!confirm('Carry your unsaved edits into '+next+' only?'))return;
    plan.year=next;changed();go('sales');
   }else if(!years.includes(String(y)))choose(defaultYear());
   else submit('delete');
  }
  const message=book.plans[y]?'Remove all 12 months from reports, along with the published rules and any draft.':
     book.drafts[y]?'Remove the shared draft and any unsaved edits for everyone.':'Discard this unsaved copy.';
  const area=ctrl('div','re-year-form');
  area.append(heading(creating?'New commission year':'Delete '+y+'?',
   creating?'Copy the people, targets and rules from '+y+'. You can edit the copy before publishing.':message+' Other years and AutoCount records will stay unchanged.'));
  if(creating){
   area.append(field('Year',inputYear));
   inputYear.onkeydown=e=>{if(e.key==='Enter')confirmYear()};
  }
  area.append(line(button('Cancel',()=>go('sales')),button(creating?'Create draft':'Delete '+y,confirmYear,creating?'primary':'re-remove')));
  pane.append(area);
  if(creating){inputYear.focus();inputYear.select()}
 }
 function submit(action){
  const y=plan.year;
  const body={action,year:y,revision:book.revision,rules:plan,period:reference,confirmation:comparison?.confirmation||''};
  if(action==='delete'||action==='discard')body.rules=null;
  if(action==='delete')body.confirmation='delete '+y;
  run(async active=>{
   info(action==='preview'?'Comparing the same receipts…':action==='delete'?'Deleting year…':'Saving…');
   const data=await requestRules('',body);if(!active())return;info();
   if(action==='preview'){comparison=data;render();return}
   dirty=false;
   if(action==='publish'){
    if(!payPeriod.startsWith(String(y)))payPeriod=y+'-01';
    dialog.close();loadCommission();return;
   }
   const published=!!book.plans[y];
   const updated=await requestRules();if(!active())return;
   book=updated;
   if(action==='draft'){
    plan=clone(book.drafts[y]);render(true);status();
   }else if(action==='delete'){
    if(payPeriod.startsWith(String(y)))payPeriod='';
    choose(defaultYear());
    if(published)loadCommission();
    $('rule-state').textContent=y+' deleted';
   }else choose(y);
  });
 }
 function go(key){
  section=key;info();render();
  if(section!=='create'&&!busy)pane.focus({preventScroll:true});
 }
 function render(keep=false){
  const top=keep?pane.scrollTop:0;
  const opened=keep?[...pane.querySelectorAll('details')].map(d=>d.open):[];
  const years=[...new Set([...Object.keys(book.plans),...Object.keys(book.drafts),String(plan.year)])].sort();
  year.replaceChildren(...years.map(y=>new Option(y+(book.drafts[y]?' · Draft':''),y)));
  year.value=plan.year;
  const form=section==='create'||section==='delete';
  const locked=!!comparison||form;
  year.disabled=locked;options.open=false;
  options.hidden=$('rules-copy').hidden=locked;
  pane.replaceChildren();nav.replaceChildren();
  foot.hidden=form;nav.hidden=locked;
  if(comparison){showComparison();controls();pane.scrollTop=0;return}
  if(form){yearForm();pane.scrollTop=0;return}
  yearActions();
  const main=section==='sales'||section==='other';
  if(main){
   for(const [key,label] of [['sales','Targets & rates'],['other','Other rules']]){
    const b=button(label,()=>go(key));if(section===key)b.setAttribute('aria-current','page');
    nav.append(b);
   }
  }else{
   const salesPage=['person','shared','principals','history'].includes(section);
   nav.append(button(salesPage?'‹  Targets & rates':'‹  Other rules',()=>go(salesPage?'sales':'other'),'re-back'));
  }
  if(section.startsWith('rule'))special(Number(section.slice(4)));
  else ({sales,other,person:editPerson,shared,principals,terms,exclusions,individual,group,split,customers,pools,history:historyPane})[section]();
  pane.querySelectorAll('details').forEach((d,i)=>{if(opened[i]!=null)d.open=opened[i]});
  controls();pane.scrollTop=top;
 }
 function checkpoints(steps,title,award=false,onEdit=()=>{},target=null){
  const rows=steps.map(([at,v],i)=>{
   const min=number(at,x=>{steps[i][0]=x;onEdit()},title+' minimum '+(i+1));
   min.disabled=i===0&&!award;
   const value=number(v,x=>{steps[i][1]=x;onEdit()},title+' payout '+(i+1),award?'RM':'Review');
   const del=button('×',()=>{onEdit();remove(steps,i)},'re-delete','Remove checkpoint '+(i+1));
   del.disabled=(!award&&i===0)||steps.length===1;
   const salesAt=node('span');salesAt.className='re-sales-at';
   return [min,...(target?[salesAt]:[]),value,del];
  });
  const content=stack(table(['Target reached (%)',...(target?['Sales (RM)']:[]),award?'Pool (RM)':'Commission (%)',''],rows),
    line(button('+ Add checkpoint',()=>{onEdit();steps.push([Number(steps.at(-1)[0])+10,steps.at(-1)[1]]);redraw()},'re-link')));
  if(target){
   const show=()=>{
    const amounts=target();
    content.querySelectorAll('.re-sales-at').forEach((el,i)=>{
     const percent=steps[i][0];
     el.textContent=percent==null?'—':rangeText(amounts.map(x=>x==null?null:x*percent/100));
    });
   };
   content.updateSales=show;content.addEventListener('input',show);show();
  }
  return content;
 }
 function inherited(i){
  if(i===plan.people.length-1)return null;
  const numbers=Object.values(plan.targets).map(row=>row[i]).filter(v=>v!=null);
  return numbers.length?numbers.reduce((a,b)=>a+b,0):null;
 }
 function targets(i){
  const base=inherited(i);
  return plan.people[i].targets.map(t=>t??base);
 }
 function rangeText(values){
  const amounts=values.filter(v=>v!=null);
  if(!amounts.length)return '—';
  const lo=Math.min(...amounts),hi=Math.max(...amounts);
  return lo===hi?fmt.format(lo):fmt.format(lo)+'–'+fmt.format(hi);
 }
 function monthlySummary(i){
  const values=targets(i),parts=[];
  for(let a=0;a<12;){
   let b=a;
   while(b<11&&values[b+1]===values[a])b++;
   parts.push(monthNames[a]+(a===b?'':'–'+monthNames[b])+' '+(values[a]==null?'pending':'RM '+fmt.format(values[a])));
   a=b+1;
  }
  return parts.join(' · ');
 }
 function targetInput(i,update=()=>{}){
  const p=plan.people[i],base=inherited(i);
  const entry=number(null,v=>{
   p.targets.fill(v);entry.title=monthlySummary(i);entry.placeholder=base==null?'Set target':fmt.format(base);update();
  },'Monthly target for '+p.name);
  function sync(){
   const varies=p.targets.some(t=>t!==p.targets[0]),fromPrincipal=base!=null&&p.targets[0]==null&&!varies;
   const editing=document.activeElement===entry;
   entry.type=editing?'number':'text';
   entry.value=varies||p.targets[0]==null?'':editing?p.targets[0]:fmt.format(p.targets[0]);
   const values=targets(i);
   entry.placeholder=varies?(editing?'Set all months':values.includes(null)?'Varies':rangeText(values)):fromPrincipal?fmt.format(base):'Set target';
   entry.title=monthlySummary(i);
   entry.classList.toggle('inherited',fromPrincipal||varies);
   entry.classList.toggle('varies',varies);
  }
  entry.className='re-target-input';
  entry.onfocus=()=>{sync();entry.select()};
  entry.onpaste=e=>{
   const raw=e.clipboardData.getData('text').trim();
   if(!/^(?:RM\s*)?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?$/i.test(raw))return;
   e.preventDefault();entry.value=raw.replace(/^RM\s*|,/gi,'');entry.dispatchEvent(new Event('input'));
  };
  entry.onblur=sync;
  entry.sync=sync;sync();
  return entry;
 }
 function scales(bands){
  const wrap=ctrl('div','re-scale');
  if(bands.length===1&&bands[0][1]==null){wrap.append(node('span','Rates pending'));return wrap}
  for(const [at,pct] of bands){
   if(at===0&&pct===0&&bands.length>1)continue;
   wrap.append(ctrl('span','re-pair',node('span',(at??'—')+'%'),node('span','→'),node('b',pct==null?'Review':pct+'%')));
  }
  return wrap;
 }
 function sales(){
  const group=plan.people.slice(0,-1);
  const bar=ctrl('div','re-bar',hint('Enter a target once for all 12 months. Edit a person to vary it by month.'),
    button('Edit shared rates',()=>go('shared'),'re-link'));
  const list=ctrl('div','re-roster');
  list.append(ctrl('div','re-roster-head',node('span','Person'),node('span','Monthly target (RM)'),node('span','Target reached  →  Commission')));
  plan.people.forEach((p,i)=>{
   const manager=i===group.length;
   const edit=()=>{person=i;go('person')};
   const label=stack(node('b',p.name||'New person'));
   if(manager)label.append(node('small','Manager'));
   const cell=ctrl('div','re-amount',targetInput(i));
   const scale=scales(manager?plan.managerBands:p.bands||plan.repBands);
   const row=ctrl('div','re-person',label,cell,scale,button('Edit',edit,'re-link','Edit '+p.name));
   row.onclick=e=>{if(!e.target.closest('input,button,.re-amount'))edit()};
   list.append(row);
  });
  const add=button('+ Add person',()=>{
   person=group.length;
   plan.people.splice(person,0,{code:'',name:'',targets:Array(12).fill(null),unitTarget:null,bands:null});
   changed();go('person');pane.querySelector('[aria-label="Name"]').focus();
  },'re-link');
  pane.append(bar,list,ctrl('div','re-bar',add,button('Targets by principal',()=>go('principals'),'re-link')));
 }
 function editPerson(){
  const i=person,p=plan.people[i],manager=i===plan.people.length-1,isNew=!p.name||!p.code;
  const title=node('h3',p.name||'New person');
  const profile=fold('Person details',
   grid(field('Name',input(p.name,v=>{p.name=v;title.textContent=v||'New person'},'Name')),
        field('AutoCount agent code',input(p.code,v=>p.code=v.trim().toUpperCase(),'Agent code'))));
  if(p.unitTarget!=null)profile.append(field('Unit target (reference)',number(p.unitTarget,v=>p.unitTarget=v,'Unit target')));
  profile.append(hint('The agent code links invoices to this person. Check rule filters after changing it.'));
  if(!manager&&plan.people.length>2)profile.append(button('Remove person',()=>{
   if(p.name&&!confirm('Remove '+p.name+' and their targets from '+plan.year+'? Check rule assignments before publishing.'))return;
   plan.people.splice(i,1);Object.values(plan.targets).forEach(r=>r.splice(i,1));
   changed();go('sales');
  },'re-danger'));
  const top=ctrl('div','re-bar',title,button('Done',()=>go('sales')));
  pane.append(top);
  if(isNew){profile.open=true;pane.append(profile)}
  const note=hint('');
  const all=targetInput(i,refresh);
  function refresh(){
   note.textContent=p.targets[0]==null&&inherited(i)!=null?'Using the sum of principal targets.':
     'One monthly amount for January through December.'+(inherited(i)!=null?' Clear to use principal targets.':'');
   checkpointsBox.updateSales();
  }
  pane.append(ctrl('div','re-target',field('Monthly target for all months (RM)',all),note));
  const steps=manager?plan.managerBands:p.bands||clone(plan.repBands);
  const sharedNotice=hint('');
  const reset=button('Use shared rates',()=>{
   if(confirm('Replace these personal rates with the shared rates?')){p.bands=null;redraw()}
  },'re-link');
  function scope(){
   sharedNotice.textContent=manager?'Team sales determine the manager’s rate.':p.bands?'These rates apply only to this person.':
     'Using shared rates. Editing a checkpoint here changes only this person.';
   reset.hidden=manager||!p.bands;
  }
  const checkpointsBox=checkpoints(steps,'Sales',false,()=>{if(!manager)p.bands=steps;scope()},()=>targets(i));
  scope();refresh();
  pane.append(ctrl('div','re-bar',node('h4','Commission checkpoints'),reset),sharedNotice,checkpointsBox,
   hint('The highest checkpoint reached sets the rate. A blank rate means review. Zero pays no commission.'));
  if(!isNew)pane.append(profile);
 }
 function shared(){
  const names=plan.people.slice(0,-1).filter(p=>!p.bands).map(p=>p.name);
  pane.append(heading('Shared rates',names.length?'Applies to '+names.join(', ')+'. Personal rates stay unchanged.':'Used for new representatives. Everyone currently has personal rates.'),
    checkpoints(plan.repBands,'Sales'),hint('The highest checkpoint reached sets the rate. Leave a rate blank for review or enter 0 for no payout.'));
 }
 function principals(){
  const reps=plan.people.slice(0,-1);
  const rows=Object.entries(plan.targets).map(([name,values])=>[
   name,...reps.map((p,i)=>number(values[i],v=>values[i]=v,name+' · '+p.name,'—')),
   button('×',()=>{if(confirm('Remove '+name+' from all principal targets?')){delete plan.targets[name];redraw()}},'re-delete','Remove '+name)]);
  pane.append(heading('Targets by principal','Each column adds up to a monthly target. A target entered directly for a person takes priority.'),
   table(['Principal',...reps.map(p=>p.name),''],rows),
   button('+ Add principal',()=>{
    const label=prompt('Principal name')?.trim();if(!label)return;
    if(label in plan.targets){info('Choose a unique principal name.');return}
    plan.targets[label]=reps.map(()=>null);redraw();pane.querySelector('tr:last-child input')?.focus();
   },'re-link'));
 }
 function other(){
  const list=ctrl('div','re-list');
  function item(key,label,description){
   const b=button('',()=>go(key),'re-option',label);
   b.append(node('b',label),node('span',description),node('i','›'));list.append(b);
  }
  const names=plan.increases.map(x=>x.name+' +'+x.percent+'%');
  item('terms','Payment eligibility',plan.gp+'% minimum margin · '+plan.window+' months · '+(plan.full?'Full settlement':'By receipt'));
  item('exclusions','Exclusions & agent status','Invoices, credit notes, products, customers and agent status');
  item('split','Sales-only categories','Separate '+plan.salesRules.splits.filter(r=>r.enabled).map(r=>r.name).join(', ')+' from agent totals');
  item('individual','Individual sales rules','Choose which lines count toward each rep’s target');
  item('group','Manager sales rules','Group principals, projects, products and exceptions');
  item('customers','Customer increases',names.join(' · ')||'No increases');
  item('pools','Annual incentives',plan.pools.length+' principal pools');
  const specialList=ctrl('div','re-list');
  plan.specials.forEach((r,i)=>{
   const b=button('',()=>go('rule'+i),'re-option',r.name);
   const pay=[['Rep',r.rep],['Manager',r.manager]].filter(([,p])=>p.kind!=='off').map(([who,p])=>who+' '+({percent:p.value+'%',unit:'RM '+p.value+' per '+p.uom,tier:'tiered rates',ladder:'unit bonuses'})[p.kind]);
   b.append(node('b',r.name||'New rule'),stack(node('span',scopeSummary(r)),node('small',pay.join(' · ')||'No payout')),
    node('small',!r.enabled?'Off':r.mode==='add'?'Bonus':'Replacement'),node('i','›'));specialList.append(b);
  });
  pane.append(list,ctrl('div','re-bar',node('h4','Special rules'),button('+ Add rule',newRule,'re-link')));
  if(plan.specials.length)pane.append(specialList);
  else pane.append(hint('Add a rule for specific products, customers or agents.'));
 }
 function terms(){
  pane.append(heading('Payment eligibility','These conditions apply to invoices issued in '+plan.year+'.'),
   grid(field('Minimum gross margin (%)',number(plan.gp,v=>plan.gp=v,'Minimum gross margin')),
    field('Payment window (months)',number(plan.window,v=>plan.window=v,'Payment window'))),
   field('Commission release',select([['invoice','After full invoice settlement'],['receipts','Proportionally with each receipt']],plan.salesRules.settlement,v=>{
    plan.salesRules.settlement=v;plan.full=v==='invoice';changed();
   },'Commission release')),
   toggle('Hold prepayments for review',plan.salesRules.reviewAdvances,v=>plan.salesRules.reviewAdvances=v),
   hint('By default, partial payments earn zero until receipts and credits clear the invoice. Matched advances apply on the invoice date.'),
   hint('The invoice date starts the window. The last day counts. Disputed allocations require review.'),
   toggle('Allow commission when cost is missing',plan.salesRules.allowMissingCost,v=>plan.salesRules.allowMissingCost=v),
   hint('When enabled, missing costs bypass the margin check. Known margins below the minimum still fail.'),
   button('Exclusions & agent status',()=>go('exclusions'),'re-link'),
   tags('Products allowed zero cost',plan.salesRules,'zeroCostProducts','None'),
   hint('A recorded zero cost gives these products 100% margin. Other recorded zero costs follow the missing cost setting.'),
   fold('Rental products',tags('Rental product codes',plan,'rentals','None'),
   tags('Products needing rental verification',plan,'uncertain','None'),
   hint('Separate codes with commas. A confirmed rental takes precedence over rental verification.')));
 }
 function exclusions(){
  const s=plan.salesRules;
  pane.append(heading('Exclusions & agent status','Use comma-separated AutoCount codes. Clear a list to remove its restrictions.'),
   ctrl('div','re-card',node('h4','Exclude from all sales targets and payouts'),
    tags('Exclude invoice numbers containing',s,'excludedInvoiceText','None'),
    hint('Any match anywhere in the invoice number excludes the entire invoice and linked credits for every agent. Case is ignored. Clear the field to disable.'),
    tags('Exclude credit note numbers containing',s,'excludedCreditText','None'),
    hint('Separate terms with commas. Any match anywhere in the credit note number ignores case. Matching credits do not reduce sales, settle invoices or reverse commission. Clear to disable. The credit note year determines this rule.'),
    tags('Excluded product codes',s,'excludedProducts','None'),
    tags('Excluded customer codes',s,'excludedCustomers','None'),
    hint('Excluded lines remain visible in reconciliation. Their outstanding balances still affect full settlement.')),
   ctrl('div','re-card',node('h4','Agent status'),
    tags('Inactive representatives',s,'inactive','None'),
    hint('These representatives stay on the roster with zero individual commission.'),
    tags('Sales-only agent codes',plan,'ignored','None'),
    hint('These codes still show sales. Standard payouts are disabled. A matching replacement rule can still pay the manager. Removing a code does not add a rep to the roster.')),
   tags('Customers excluded from standard override',plan,'noOverride','None'),
   hint('To exclude a product from one payout rule only, open that special rule and use Exclude products.'));
 }
 function individual(){classification('repRules','Individual sales rules',
  'Standard sales count unless excluded here. These filters change achievement, not the payout base.')}
 function group(){classification('groupRules','Manager sales rules',
  'Principal mode uses the first matching exception, then the principal list. When off, standard override sales determine achievement.')}
 function split(){classification('splits','Sales-only categories',
  'Move matching lines from unassigned or sales-only codes into a separate report row. This does not change commission eligibility.')}
 function classification(key,title,help){
  const s=plan.salesRules, rules=s[key], split=key==='splits';
  pane.append(heading(title,help));
  if(split){
   const names=fold('Agent display names',hint('Used for remaining sales after categories are separated. The source code stays visible.'));
   for(const code of new Set([...plan.ignored,...Object.keys(s.agentLabels)])){
    names.append(field(code,input(s.agentLabels[code]||'',v=>{
     if(v.trim())s.agentLabels[code]=v.trim();else delete s.agentLabels[code];
    },'Display name for '+code,'text',code)));
   }
   pane.append(names);
  }
  if(key==='repRules')pane.append(toggle('Apply these sales rules to replacement sales too',s.countReplacementSales,v=>s.countReplacementSales=v),
   hint('When off, replacement sales are excluded from individual targets. When on, they count unless a filter excludes them.'));
  if(key==='groupRules'){
   const brands=node('textarea');brands.rows=4;brands.value=s.groupPrincipals.join(', ');
   brands.setAttribute('aria-label','Included principals');
   brands.oninput=()=>{s.groupPrincipals=[...new Set(brands.value.split(/[,;\n]/).map(v=>v.trim()).filter(Boolean))];changed()};
   pane.append(toggle('Use principal-based group sales',s.groupByPrincipal,v=>s.groupByPrincipal=v),
    field('Included principals',brands));
  }
  pane.append(hint('First enabled match wins. All filled fields must match. Separate alternatives with commas.'));
  const fields={agents:'Agent codes',customers:'Customer codes',products:'Product codes',principals:'Principal names',
   prefixes:'Principal starts with',ledgers:'Ledger accounts',projects:'Project codes',categories:'Sales categories'};
  const pair={pairedProducts:'Coded products to pair',pairedPrincipals:'Coded principals',descriptionLedgers:'Description ledgers',descriptionProjects:'Description projects'};
  function focusRule(i){
   const d=pane.querySelectorAll(':scope > details.sales-filter')[i];
   if(d){d.open=true;d.scrollIntoView({block:'nearest'});d.querySelector('input').focus({preventScroll:true})}
  }
  rules.forEach((r,i)=>{
   const label=()=>[i+1+'.',r.enabled?(split?'Separate':r.include?'Include':'Exclude'):'Off',r.name].join(' ');
   const box=fold(label());box.classList.add('sales-filter');
   const refresh=()=>box.querySelector('summary').textContent=label();
   const move=j=>{rules.splice(i,1);rules.splice(j,0,r);redraw();focusRule(j)};
   const up=button('Move up',()=>move(i-1)),down=button('Move down',()=>move(i+1));
   up.disabled=!i;down.disabled=i===rules.length-1;
   box.append(grid(field(split?'Report row name':'Rule name',input(r.name,v=>{r.name=v;refresh()},'Name '+(i+1))),
    toggle('Enabled',r.enabled,v=>{r.enabled=v;refresh()})));
   if(!split)box.append(field('Target treatment',select([['no','Exclude'],['yes','Include']],r.include?'yes':'no',v=>{r.include=v==='yes';changed();refresh()},'Target treatment')));
   if(!split)box.append(toggle('Deduct linked and standalone credits even when sales are excluded',r.countCredits,v=>r.countCredits=v));
   box.append(grid(...Object.entries(fields).map(([k,t])=>tags(t,r,k))),
    toggle('Only lines without a principal',r.blankPrincipal,v=>r.blankPrincipal=v));
   if(split)box.append(fold('Paired description lines',
    hint('Leave coded products empty to count every line. Otherwise one blank item and principal line per matching product is omitted when invoice, customer, date and amount agree.'),
    grid(...Object.entries(pair).map(([k,t])=>tags(t,r,k,k==='pairedProducts'?'No pairing':'All'))),
    toggle('Allow these coded products and principals to match other customers, including credits',r.matchPairedAcrossCustomers,v=>r.matchPairedAcrossCustomers=v),
    toggle('Also accept blank description projects',r.allowBlankProject,v=>r.allowBlankProject=v)));
   box.append(line(up,down,button('Remove',()=>{if(confirm('Remove '+r.name+' from the draft?'))remove(rules,i)},'re-danger')));
   pane.append(box);
  });
  pane.append(button(split?'+ Add category':'+ Add sales rule',()=>{
   const r={name:'',enabled:true,blankPrincipal:false};
   for(const k of Object.keys(fields))r[k]=[];
   if(split){for(const k of Object.keys(pair))r[k]=[];r.allowBlankProject=false;r.matchPairedAcrossCustomers=false}else {r.include=false;r.countCredits=false}
   rules.push(r);redraw();focusRule(rules.length-1);
  },'re-link'));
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
  box.append(hint('Full invoice settlement required for all commissions.'));
  if(p.eligible.length||p.kind==='ladder')box.append(tags('Approved payee codes',p,'eligible','All payees'),hint('Unlisted payees require review.'));
  return box;
 }
 function special(i){
  const r=plan.specials[i];
  const move=dir=>{plan.specials.splice(i,1);plan.specials.splice(i+dir,0,r);section='rule'+(i+dir);redraw()};
  const earlier=button('Move up',()=>move(-1)),later=button('Move down',()=>move(1));
  earlier.disabled=i===0;later.disabled=i===plan.specials.length-1;
  const choose=fold('Choose sales agents',ctrl('div','re-grid',...plan.people.map(p=>toggle(p.name+' · '+p.code,r.agents.some(a=>a.toUpperCase()===p.code.toUpperCase()),checked=>{
    r.agents=r.agents.filter(a=>a.toUpperCase()!==p.code.toUpperCase());if(checked)r.agents.push(p.code);
    pane.querySelector('[aria-label="Sales agent codes"]').value=r.agents.join(', ');
  }))));
  const filters=fold('Customer, agent and product filters',
    grid(tags('Customer codes',r,'customers'),tags('Sales agent codes',r,'agents'),tags('Principal names',r,'principals'),
    field('Transaction',select([['any','Sales and rentals'],['sale','Sales only'],['rental','Rentals only']],r.channel,v=>{r.channel=v;changed()},'Transaction'))),
    choose,grid(tags('Exclude products',r,'exceptProducts','None'),tags('Exclude customers',r,'exceptCustomers','None')),
    hint('All filled filters must match. Use commas to list alternatives.'));
  filters.open=r.channel!=='any'||[r.customers,r.agents,r.principals,r.exceptProducts,r.exceptCustomers].some(a=>a.length);
  const actions=fold('Order and options',
    hint('The first matching replacement wins. All matching bonuses apply.'),
    line(earlier,later,button('Duplicate',()=>{
     const copy=clone(r);copy.name+=' copy';plan.specials.splice(i+1,0,copy);changed();go('rule'+(i+1));
    }),button('Delete rule',()=>{if(confirm('Delete '+r.name+' from this draft?')){plan.specials.splice(i,1);changed();go('other')}},'re-danger')));
  pane.append(line(field('Rule name',input(r.name,v=>r.name=v,'Rule name')),toggle('Enabled',r.enabled,v=>r.enabled=v)),
   grid(tags('Product codes',r,'products','All products'),field('Effect',select([['replace','Replace standard & override'],['add','Add a bonus']],r.mode,v=>{r.mode=v;changed()},'Effect'))),
   filters,grid(paymentEditor(r.rep,'Sales rep'),paymentEditor(r.manager,'Manager')),actions);
  pane.querySelector('[aria-label="Sales agent codes"]').addEventListener('input',()=>{
   choose.querySelectorAll('input').forEach((e,j)=>e.checked=r.agents.some(a=>a.toUpperCase()===plan.people[j].code.toUpperCase()));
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
     if(active()){plan=v;changed();go('sales')}
    });
   })));
  }
 }
 function showComparison(){
  const c=comparison,before=c.before.rows,after=c.after.rows;
  const periods=Object.keys(book.plans).flatMap(y=>monthNames.map((m,i)=>[y+'-'+String(i+1).padStart(2,'0'),m+' '+y])).filter(([k])=>k<=book.current);
  const summary=rows=>rows.reduce((s,r)=>s+r.total,0);
  const delta=v=>(v>0?'+':'')+amount(v);
  const metric=(title,v)=>stack(node('span',title),node('strong',v));
  const left=summary(before),right=summary(after);
  pane.append(node('h3','Preview '+plan.year+' rules'),
    line(field('Compare on',select(periods,reference,v=>{reference=v;submit('preview')},'Comparison month')),hint(c.source)),
    ctrl('div','re-totals',metric('Published (RM)',amount(left)),metric('Draft (RM)',amount(right)),metric('Change (RM)',delta(right-left))));
  if(!reference.startsWith(plan.year))pane.append(hint('Simulation using '+reference.slice(0,4)+' receipts. Only '+plan.year+' rules will change.'));
  const agents=new Set([...before,...after].map(r=>r.agent));
  pane.append(table(['Person','New target','Rate','Before','After','Change RM'],[...agents].map(k=>{
   const a=before.find(x=>x.agent===k),b=after.find(x=>x.agent===k);
   return [(b||a).name,b?.target??'—',b?.rate==null?'—':fmt.format(b.rate)+'%',a?.total??'—',b?.total??'—',delta((b?.total||0)-(a?.total||0))];
  })));
  const oldSales=new Map(c.before.otherSales),newSales=new Map(c.after.otherSales);
  const changedSales=[...new Set([...oldSales.keys(),...newSales.keys()])].filter(k=>oldSales.get(k)!==newSales.get(k));
  const salesChanges=after.filter(r=>r.sales!==before.find(x=>x.agent===r.agent)?.sales)
   .map(r=>[r.name,before.find(x=>x.agent===r.agent)?.sales??0,r.sales]);
  if(changedSales.length||salesChanges.length)pane.append(table(['Sales changes','Before RM','After RM'],
   [...salesChanges,...changedSales.map(k=>[k,oldSales.get(k)??0,newSales.get(k)??0])]));
  const original=book.plans[plan.year];
  const summaryChanges=[];
  if(original){
   for(const [i,p] of plan.people.entries()){
    const old=original.people.find(other=>other.code===p.code);
    if(!old){summaryChanges.push('Added '+p.name);continue}
    const edits=[];
    if(old.name!==p.name||old.unitTarget!==p.unitTarget)edits.push('person details');
    if(JSON.stringify(old.bands)!==JSON.stringify(p.bands))edits.push('rates');
    if(JSON.stringify(old.targets)!==JSON.stringify(p.targets)){
     if(p.targets.every(t=>t===p.targets[0])){
      edits.push(p.targets[0]!=null?'RM '+fmt.format(p.targets[0])+' per month for all 12 months':
       inherited(i)!=null?'principal targets for all months':'monthly targets cleared');
     }else edits.push(monthlySummary(i));
    }
    if(edits.length)summaryChanges.push(p.name+' · '+edits.join(', '));
   }
   for(const old of original.people)if(!plan.people.some(p=>p.code===old.code))summaryChanges.push('Removed '+old.name);
   for(const [key,title] of Object.entries({settlement:'Commission release',reviewAdvances:'Prepayments',allowMissingCost:'Missing costs',countReplacementSales:'Replacement sales',inactive:'Inactive reps',excludedCustomers:'Customer exclusions',excludedProducts:'Product exclusions',excludedInvoiceText:'Invoice number exclusions',excludedCreditText:'Credit note number exclusions',zeroCostProducts:'Zero-cost products',groupByPrincipal:'Group sales method',groupPrincipals:'Included principals',repRules:'Individual sales filters',groupRules:'Manager sales filters',agentLabels:'Agent display names',splits:'Sales-only categories'})){
    if(JSON.stringify(original.salesRules[key])!==JSON.stringify(plan.salesRules[key]))summaryChanges.push(title);
   }
   const labels={increases:'Customer increases',repBands:'Shared rates',managerBands:'Manager checkpoints',window:'Payment window',full:'Partial payments',gp:'Minimum margin',ignored:'Sales-only agents',noOverride:'Override exclusions',rentals:'Rentals',uncertain:'Rental review',pools:'Annual pools',targets:'Principal targets',memo:'Annual notes'};
   for(const [k,label] of Object.entries(labels))if(JSON.stringify(original[k])!==JSON.stringify(plan[k]))summaryChanges.push(label);
   const prev=original.specials.map(x=>x.name),next=plan.specials.map(x=>x.name);
   for(const name of new Set([...prev,...next])){
    if(!prev.includes(name))summaryChanges.push('Added '+name);
    else if(!next.includes(name))summaryChanges.push('Removed '+name);
    else if(JSON.stringify(original.specials[prev.indexOf(name)])!==JSON.stringify(plan.specials[next.indexOf(name)]))summaryChanges.push('Changed '+name);
   }
   if(prev.filter(x=>next.includes(x)).join('|')!==next.filter(x=>prev.includes(x)).join('|'))summaryChanges.push('Rule order');
  }
  if(summaryChanges.length>2)pane.prepend(fold('Review changes ('+summaryChanges.length+')',...summaryChanges.map(hint)));
  else pane.prepend(ctrl('div','re-diff',node('strong',original?'Changes':'New year'),node('span',original?(summaryChanges.join(' · ')||'No changes from published rules'):plan.year+' · '+plan.people.length+' people · '+plan.specials.length+' special rules')));
  const warnings=[...c.after.notes,...after.filter(r=>r.issues.length).map(r=>r.name+' · '+r.issues.join(', '))];
  if(warnings.length)pane.append(fold('Needs review ('+warnings.length+')',...warnings.map(hint)));
  if(c.after.pools.length)pane.append(fold('Annual incentives',table(['Principal','Target','Sales YTD','Top pool','Indicative'],c.after.pools)));
  pane.append(ctrl('div','re-notice','Publishing recalculates all '+plan.year+' invoices, including past reports and later collections. This changes the website and exports for everyone. No payments are sent.'));
 }
})();


async function restoreSession(){
 const button=$('login').querySelector('button');
 button.disabled=$('key').disabled=true;
 $('login-status').textContent='Checking session…';
 try{
  let state;
  for(let attempt=0;attempt<4;attempt++){
   try{
    const res=await fetch('/api/session',{headers:payHeaders(),cache:'no-store',redirect:'error'});
    if(!res.ok)throw Error();
    state=await res.json();
    break;
   }catch(err){
    if(attempt===3)throw err;
    await new Promise(resolve=>setTimeout(resolve,1000*(attempt+1)));
   }
  }
  if(!state.active)return;
  key=true;
  let view;
  try{view=JSON.parse(sessionStorage.getItem('uitm-view'))}catch{}
  $('login-status').textContent='Loading forecast…';
  await request();
  if(!key||!data)return;
  const tab=tabs.find(t=>t.hash===view?.tab&&!t.hidden);
  if(!tab)return;
  payPeriod=view.period||'';
  selectTab(tab);
 }catch{$('error').textContent='Could not check your session. Refresh to retry.'}
 finally{
  button.disabled=$('key').disabled=false;
  $('login-status').textContent='Sign in';
 }
}
restoreSession();
