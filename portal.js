'use strict';
const $=id=>document.getElementById(id);
let key='', data=null, col=12, dir=-1, seq=0;
const fmt=new Intl.NumberFormat('en',{maximumFractionDigits:6});
function signout(){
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
 $('login').hidden=true;$('board').hidden=false;
 $('stamp').textContent='Updated '+data.asof.replace('T',' ')+' · Server time';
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
 button.disabled=true;
 $('error').textContent='';
 try{
  const pending=fetch('/api/login',{method:'POST',headers:{'X-Website-Password':input.value},redirect:'error',cache:'no-store'});
  input.value='';
  const res=await pending;
  if(!res.ok){$('error').textContent=res.status===429?'Wait a minute before trying again.':'Check the website password.';return}
  key=(await res.json()).token;
  await request();
 }catch{$('error').textContent='Cannot reach the website. Try again.'}
 finally{button.disabled=false}
};
$('logout').onclick=signout;
$('refresh').onclick=()=>request();
$('months').onchange=()=>request();
$('search').oninput=render;$('review').onchange=render;
document.querySelectorAll('[data-format]').forEach(b=>b.onclick=()=>request(b.dataset.format));
setInterval(()=>{if(key&&!document.hidden&&!$('board').hidden)request()},300000);
window.addEventListener('pagehide',signout);
