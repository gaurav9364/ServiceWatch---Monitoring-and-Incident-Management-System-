'use strict';
const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const when=x=>x?new Date(x).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
const number=x=>x===null||x===undefined?'—':Number(x).toLocaleString();
const pill=x=>'<span class="pill '+esc(String(x).toLowerCase())+'">'+esc(x)+'</span>';
const empty=(text,cols)=>cols?'<tr><td colspan="'+cols+'" class="empty">'+esc(text)+'</td></tr>':'<div class="empty">'+esc(text)+'</div>';
const btn=(action,id,label)=>'<button class="table-btn" data-action="'+action+'" data-id="'+Number(id)+'">'+label+'</button>';
let token=sessionStorage.getItem('sw_token'),user=null,serviceList=[],incidentList=[],historyId=null,page='overview',busy=false,timer=null,noticeTimer=null;
const isAdmin=()=>user?.role==='ADMIN';
const canWrite=()=>['ADMIN','OPERATOR'].includes(user?.role);
function notify(msg,bad=false){$('notice').textContent=msg;$('notice').classList.toggle('bad',bad);$('notice').hidden=false;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>$('notice').hidden=true,6500);}
function showLogin(){token=null;user=null;sessionStorage.removeItem('sw_token');clearInterval(timer);timer=null;$('workspace').hidden=true;$('login').hidden=false;document.querySelectorAll('dialog[open]').forEach(x=>x.close());}
async function api(path,method='GET',body){
 const headers={};if(token)headers.Authorization='Bearer '+token;if(body!==undefined)headers['Content-Type']='application/json';
 const r=await fetch('/api/v1'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body)});
 let data=null;if(r.status!==204){try{data=await r.json();}catch{data=null;}}
 if(!r.ok){if(r.status===401&&path!=='/auth/login')showLogin();let msg=Array.isArray(data?.detail)?data.detail.map(e=>e.msg).join('; '):data?.detail;throw Error(msg||'Request failed ('+r.status+')');}return data;
}
function openWorkspace(){
 $('login').hidden=true;$('workspace').hidden=false;$('user-name').textContent=user.name;$('user-role').textContent=user.role;$('avatar').textContent=user.name[0].toUpperCase();
 document.querySelectorAll('.admin').forEach(el=>el.hidden=!isAdmin());$('team-nav').hidden=!isAdmin();
 $('grafana-link').href=location.protocol+'//'+location.hostname+':3001';$('prom-link').href=location.protocol+'//'+location.hostname+':9091';
 go('overview');clearInterval(timer);timer=setInterval(refresh,5000);
}
function go(target){if(target==='team'&&!isAdmin())return;page=target;document.querySelectorAll('.page').forEach(x=>x.hidden=x.id!=='page-'+page);document.querySelectorAll('.nav').forEach(x=>x.classList.toggle('active',x.dataset.page===page));$('breadcrumb').textContent='Workspace / '+({overview:'Overview',services:'Monitors',incidents:'Incidents',alerts:'Alert history',team:'Team access'}[page]);refresh();}
function renderStats(d){
 const cards=[['Monitors',number(d.enabled),d.up+' healthy · '+d.slow+' slow · '+d.down+' down', ''],['Availability',d.availability_24h===null?'—':d.availability_24h.toFixed(2)+'%',number(d.checks_24h)+' checks in 24h','positive'],['Avg. response',d.avg_latency_ms===null?'—':number(d.avg_latency_ms)+' ms','Last 24 hours',''],['Active incidents',number(d.active_incidents),d.active_incidents?'Needs investigation':'No active incidents',d.active_incidents?'negative':'positive']];
 $('stats').innerHTML=cards.map(([title,value,detail,cls])=>'<div class="stat-card"><div class="stat-label">'+title+'</div><div class="stat-value '+cls+'">'+value+'</div><div class="stat-detail">'+esc(detail)+'</div></div>').join('');
 $('incident-badge').textContent=d.active_incidents||'';
 const avail=d.availability_24h;
 $('availability-bar').innerHTML=avail===null?'':'<div style="width:'+Math.max(0,Math.min(100,avail))+'%"></div><div class="unavailable" style="width:'+(100-avail)+'%"></div>';
 $('avail-details').textContent=avail===null?'No completed checks yet. Register a monitor or seed the demo.':avail.toFixed(2)+'% available · '+number(d.checks_24h)+' recorded checks · '+number(d.unknown)+' awaiting first check';
}
function renderHealth(){
 $('health-list').innerHTML=serviceList.length?serviceList.slice(0,6).map(s=>'<div class="health-row"><span class="health-icon">◉</span><div class="health-name"><strong>'+esc(s.name)+'</strong><small>'+esc(s.url)+'</small></div><span class="metric">'+(s.last_latency_ms===null?'—':number(s.last_latency_ms)+' ms')+'</span>'+pill(s.enabled?s.status:'PAUSED')+'</div>').join(''):empty('No monitors registered.');
 $('recent-incidents').innerHTML=incidentList.length?incidentList.slice(0,5).map(i=>'<div class="activity-row"><div class="health-name"><strong>'+esc(i.title)+'</strong><small>'+esc(when(i.opened_at))+'</small></div>'+pill(i.status)+'</div>').join(''):empty('No incidents recorded.');
}
function renderServices(){
 const term=$('filter').value.toLowerCase(),rows=serviceList.filter(s=>(s.name+' '+s.url).toLowerCase().includes(term));
 $('service-rows').innerHTML=rows.length?rows.map(s=>'<tr><td><strong>'+esc(s.name)+'</strong><small>'+esc(s.url)+'</small><small>Every '+s.interval_seconds+'s · '+s.failure_threshold+' failures to alert</small></td><td>'+pill(s.enabled?s.status:'PAUSED')+'</td><td>'+(s.last_latency_ms===null?'—':number(s.last_latency_ms)+' ms')+'</td><td>'+esc(when(s.last_checked_at))+'</td><td><div class="actions">'+btn('history',s.id,'History')+(canWrite()&&s.enabled?btn('check',s.id,'Check now'):'')+(isAdmin()?btn('toggle',s.id,s.enabled?'Pause':'Resume'):'')+'</div></td></tr>').join(''):empty('No matching monitors.',5);
}
function renderIncidents(){
 const filter=$('incident-filter').value,list=incidentList.filter(i=>filter==='all'||(filter==='active'?i.status!=='RESOLVED':i.status===filter));
 $('incident-rows').innerHTML=list.length?list.map(i=>'<tr><td><strong>#'+i.id+' '+esc(i.title)+'</strong></td><td>'+pill(i.status)+'</td><td>'+esc(when(i.opened_at))+'</td><td>'+esc(when(i.resolved_at))+(i.note?'<small>'+esc(i.note)+'</small>':'')+'</td><td>'+(i.status==='OPEN'&&canWrite()?btn('ack',i.id,'Acknowledge'):'—')+'</td></tr>').join(''):empty('No matching incidents.',5);
}
async function renderHistory(){
 if(historyId===null)return;
 const selected=historyId,rows=await api('/services/'+selected+'/checks?limit=50');if(historyId!==selected)return;
 $('history-panel').hidden=false;$('history-title').textContent=(serviceList.find(s=>s.id===selected)?.name||'Service')+' · probe history';
 $('check-rows').innerHTML=rows.length?rows.map(c=>'<tr><td>'+esc(when(c.checked_at))+'</td><td>'+pill(c.status)+'</td><td>'+esc(c.http_status??'—')+'</td><td>'+number(c.latency_ms)+' ms</td><td>'+esc(c.error??'—')+'</td></tr>').join(''):empty('No probe history.',5);
 const max=Math.max(1,...rows.map(c=>c.latency_ms));$('history-chart').innerHTML=rows.length?[...rows].reverse().map(c=>'<div class="bar '+c.status.toLowerCase()+'" style="height:'+Math.max(4,Math.round(100*c.latency_ms/max))+'%" title="'+esc(when(c.checked_at)+' · '+c.latency_ms+' ms · '+c.status)+'"></div>').join(''):empty('No latency data.');
}
async function refresh(){
 if(!user||busy)return;busy=true;try{
 const [d,s,i]=await Promise.all([api('/dashboard'),api('/services'),api('/incidents')]);if(!user)return;
 serviceList=s;incidentList=i;renderStats(d);renderHealth();renderServices();renderIncidents();
 if(page==='services'&&isAdmin()){try{const demo=await api('/demo/mode');$('demo-mode').outerHTML='<span id="demo-mode" class="pill '+esc(demo.mode)+'">'+esc(demo.mode.toUpperCase())+'</span>';}catch{$('demo-mode').textContent='Unavailable';}}
 if(page==='services'&&historyId!==null)await renderHistory();
 if(page==='alerts'){const a=await api('/alerts');$('alert-list').innerHTML=a.length?a.map(x=>'<div class="activity-row">'+pill(x.kind==='OPENED'?'OPEN':x.kind)+'<div class="health-name"><strong>'+esc(x.message)+'</strong><small>Incident #'+x.incident_id+' · '+esc(when(x.created_at))+'</small></div></div>').join(''):empty('No incident alerts yet.');}
 if(page==='team'&&isAdmin()){const users=await api('/users');$('team-rows').innerHTML=users.map(u=>'<tr><td>'+esc(u.name)+'</td><td>'+esc(u.email)+'</td><td>'+pill(u.role)+'</td><td>'+pill(u.active?'ACTIVE':'INACTIVE')+'</td></tr>').join('');}
 $('refresh-label').textContent='Live · 5s refresh';
 }catch(e){if(user){$('refresh-label').textContent='Refresh failed';notify(e.message,true);}}finally{busy=false;}
}
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;$('login-error').textContent='';try{const result=await api('/auth/login','POST',Object.fromEntries(new FormData(e.target)));token=result.access_token;sessionStorage.setItem('sw_token',token);user=result.user;e.target.reset();openWorkspace();}catch(err){$('login-error').textContent=err.message;}finally{b.disabled=false;}});
$('logout').onclick=async()=>{try{await api('/auth/logout','POST');}catch{}finally{showLogin();}};
$('refresh').onclick=refresh;$('filter').oninput=renderServices;$('incident-filter').onchange=renderIncidents;
$('close-history').onclick=()=>{historyId=null;$('history-panel').hidden=true;};
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 if(b.dataset.page){go(b.dataset.page);return;}if(b.dataset.go){go(b.dataset.go);return;}if(b.dataset.close){$(b.dataset.close).close();return;}
 const action=b.dataset.action,id=Number(b.dataset.id),mode=b.dataset.mode;
 if(!action&&!mode)return;
 if(action==='new-service'){$('service-form').reset();$('service-error').textContent='';$('service-dialog').showModal();return;}
 if(action==='new-user'){$('user-form').reset();$('user-error').textContent='';$('user-dialog').showModal();return;}
 if(action==='ack'){$('ack-form').reset();$('ack-form').elements.id.value=id;$('ack-error').textContent='';$('ack-dialog').showModal();return;}
 b.disabled=true;try{
 if(mode){await api('/demo/mode','POST',{mode});notify('Demo target set to '+mode+'. Wait for scheduled checks or use Check now.');}
 if(action==='check'){const c=await api('/services/'+id+'/check','POST');notify('Check completed: '+c.status+' · '+c.latency_ms+' ms');}
 if(action==='toggle'){const s=serviceList.find(x=>x.id===id);await api('/services/'+id,'PATCH',{enabled:!s.enabled});notify(s.enabled?'Monitor paused':'Monitor resumed');}
 if(action==='history'){historyId=id;await renderHistory();$('history-panel').scrollIntoView({behavior:'smooth',block:'start'});}
 await refresh();
 }catch(err){notify(err.message,true);}finally{b.disabled=false;}
});
function bindForm(id,path,transform,success){$(id+'-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.submitter;b.disabled=true;$(id+'-error').textContent='';try{let data=Object.fromEntries(new FormData(e.target));const endpoint=typeof path==='function'?path(data):path;data=transform(data);await api(endpoint,'POST',data);$(id+'-dialog').close();notify(success);await refresh();}catch(err){$(id+'-error').textContent=err.message;}finally{b.disabled=false;}});}
bindForm('service','/services',d=>{for(const k of ['interval_seconds','timeout_seconds','latency_threshold_ms','failure_threshold'])d[k]=Number(d[k]);return d;},'Monitor registered');
bindForm('ack',d=>'/incidents/'+Number(d.id)+'/acknowledge',d=>({note:d.note}),'Incident acknowledged');
bindForm('user','/users',d=>d,'Team member created');
(async()=>{if(token){try{user=await api('/auth/me');openWorkspace();}catch{showLogin();}}})();
