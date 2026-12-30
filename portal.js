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
 if($('planning').hidden)showSource(data);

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
 if(!key||document.hidden||$('board').hidden)return;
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
  if(link===tab)link.setAttribute('aria-current','page');
  else link.removeAttribute('aria-current');
 }
 $('title').textContent=tab.textContent.trim();
 $('forecast').hidden=planning;
 $('planning').hidden=!planning;
 $('stamp').hidden=planning;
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
