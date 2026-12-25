const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let tab='dash',bid=null;
// ---- words shown to people: field names and codes from the server are never shown raw ----
const WORDS={name:'Name',category:'Category',lat:'Latitude',lon:'Longitude',built_up_area:'Built-up area',floors:'Floors',ownership_type:'Ownership',developer_name:'Developer',use_type:'Use',address:'Address',city:'City',district:'District',state:'State',pin_code:'PIN code',climate_zone:'Climate zone',plot_area:'Plot area',carpet_area:'Carpet area',height_m:'Height',construction_year:'Construction year',occupancy_capacity:'Occupancy',elevation_m:'Elevation',basement_area:'Basement area',basement_levels:'Basement levels',stage:'Lifecycle stage',email:'E-mail',
 eui:'Energy use intensity (EUI)',energy_eui:'Energy use intensity (EUI)',renewable_share:'Renewable energy share',water_intensity:'Water intensity',water_reuse:'Water reuse',waste_diversion:'Waste diversion',green_cover:'Green cover',ventilation_rate:'Ventilation rate',daylight_factor:'Daylight factor',operational_carbon:'Operational carbon',embodied_carbon:'Embodied carbon',occupant_satisfaction:'Occupant satisfaction',
 design_estimate:'Design estimate',measured:'Measured',calculated:'Calculated',self_reported:'Self-reported',pre_design:'Pre-design',design:'Design',construction:'Construction',operation:'Operation',
 water_stress:'Water stress',air_quality:'Air quality',very_high:'Very high',recycled_water:'Recycled water',in_progress:'In progress',no_data:'No data',daily_max:'Daily maximum (units a day)',daily_spike:'Daily spike (times the usual day)',public_private:'Public-private',site_general:'Site (general)',
 annual_kwh:'Annual energy (kWh)',area_m2:'Floor area (m²)',renewable_kwh:'Renewable energy (kWh)',total_kwh:'Total energy (kWh)',annual_litres:'Water used in the year (litres)',reused_litres:'Water reused (litres)',wastewater_litres:'Wastewater produced (litres)',reused_kg:'Waste reused (kg)',recycled_kg:'Waste recycled (kg)',recovered_kg:'Waste recovered (kg)',total_kg:'Total waste (kg)',green_m2:'Green area (m²)',site_m2:'Site area (m²)',people:'People',floor_area_m2:'Floor area (m²)',design_airflow_ls:'Design airflow (litres per second)',window_area_m2:'Window area (m²)',room_surface_area_m2:'Room surface area (m²)',
 content_base64:'File',contact_email:'Contact e-mail',password_hash:'Password',kg_co2e_per_unit:'kgCO2e per unit',source_url:'Source URL',effective_from:'Start date',effective_to:'End date',period_start:'Period start',period_end:'Period end',bill_number:'Bill number',fixed_monthly:'Fixed monthly charge',min_value:'Minimum',max_value:'Maximum',planned_date:'Planned date',version_id:'Framework version',building_id:'Building',credit_ids:'Credits',expires_on:'Expiry date',org_id:'Organisation',gwp_a1_a3:'A1-A3 kgCO2e per unit',baseline_year:'Baseline year',target_year:'Target year',target_pct_reduction:'Reduction %',expected_share:'Expected share of points',awarded_points:'Awarded points',assessor_email:'Assessor e-mail',reviewer_email:'Reviewer e-mail'};
const cap=s=>s?s[0].toUpperCase()+s.slice(1):s;
const nice=k=>{k=String(k??'');return Object.prototype.hasOwnProperty.call(WORDS,k)?WORDS[k]:cap(k.replace(/_/g,' '))};
const low=k=>{const w=nice(k);return /^[A-Z][a-z]/.test(w)?w[0].toLowerCase()+w.slice(1):w};
// ---- one place that words what the server refuses ----
function plain(msg){let m=String(msg);
 if(/^role \w+ not allowed$/.test(m))return 'Your role does not allow this.';
 if(/^mfa enrolment required/i.test(m))return 'Set up two-factor authentication on the Security page first.';
 m=m.replace(/^Value error, /,'').replace(/;? ?resubmit with force=true/,'').replace(/:? ?POST \/[^\s)]+/g,'').replace(/ \(see \/[^)]*\)/g,'')
  .replace(/^(lat|lon|name|floors|category)\b/,k=>nice(k)).replace(/\b[a-z]+(?:_[a-z0-9]+)+\b/g,(k,at)=>Object.prototype.hasOwnProperty.call(WORDS,k)?(at?low(k):nice(k)):k);
 return cap(m)}
function errText(d,status){
 if(d==null||d==='')return status==429?'Too many requests. Wait a minute and try again.':status>=500?'The server had a problem and could not do this. Try again.':`This could not be done (error ${status}).`;
 if(status==404&&(d=='assessor'||d=='reviewer'))return `No ${d} account has that e-mail address.`;
 if(status==404&&/^not found$/i.test(String(d)))return 'This does not exist, or you do not have access to it.';
 if(Array.isArray(d))return d.map(x=>{if(typeof x=='string')return plain(x);const f=(x.loc||[]).filter(p=>typeof p=='string'&&!['body','query','path'].includes(p)).pop();
  const m=x.type=='missing'?'is required':/^(int|float)_/.test(x.type||'')?'must be a number':plain(x.msg||'is not valid');return f?nice(f)+': '+m:cap(m)}).join('\n');
 if(typeof d=='object'){if(d.gaps)return 'Not ready to submit yet:\n• '+d.gaps.map(g=>plain(typeof g=='string'?g:g.message||'')).join('\n• ');
  if(d.issues)return 'The certificate cannot be issued yet:\n• '+d.issues.map(plain).join('\n• ');
  return Object.entries(d).map(([k,v])=>nice(k)+': '+plain(v)).join('\n')}
 return plain(d)}
// ---- one place that talks to the server ----
const NEVER=new Promise(()=>{});   // a reply nobody wants any more (signed out, or the person moved on): the caller simply stops
let GEN=0,ROUTE='',FOCUS=null,UID=0;
// call when a different screen is about to be drawn: replies still on the way for the old one are dropped
function screen(key){if(key===ROUTE)return;ROUTE=key;GEN++;window.viewOnly=false;FOCUS=FOCUS||'heading';window.scrollTo(0,0);navOpen(false);$('out').innerHTML='<p class=loading role=status>Loading…</p>'}
async function afetch(url,opt){opt=opt||{};const tok=window.tok,headers={...(opt.headers||{})};if(tok)headers.Authorization='Bearer '+tok;
 let r;try{r=await fetch(url,{...opt,headers})}catch(e){r=new Response(JSON.stringify({detail:'The server could not be reached. Check your connection and try again.'}),{status:503})}
 if(tok&&(tok!==window.tok||r.status===401)){if(tok===window.tok)sessionEnded();return NEVER}
 return r}
function loadFailed(msg){if(document.querySelector('#out>.loading'))$('out').innerHTML=`<div class=card role=alert><h3>This could not be loaded</h3><p>${esc(msg)}</p><button data-click="go('dash')">Go to the dashboard</button></div>`;else alert(msg)}
async function api(p,m='GET',b){const gen=GEN,r=await afetch(p,{method:m,headers:{'Content-Type':'application/json'},body:b?JSON.stringify(b):undefined});
 const j=await r.json().catch(()=>({}));
 if(gen!==GEN){if(m!='GET'&&!r.ok)alert(errText(j.detail,r.status));return NEVER}
 if(!r.ok){const t=errText(j.detail,r.status);if(m=='GET')loadFailed(t);else alert(t);return null}
 return j}
const qapi=async p=>{const gen=GEN,r=await afetch(p),j=await r.json().catch(()=>null);return gen===GEN?(r.ok?j:null):NEVER};
function save(blob,name){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)}
async function dl(path,name){const r=await afetch(path);if(!r.ok)return alert('Download failed. '+errText((await r.json().catch(()=>({}))).detail,r.status));save(await r.blob(),name)}
async function openPdf(path){const r=await afetch(path);if(!r.ok)return alert('Download failed. '+errText((await r.json().catch(()=>({}))).detail,r.status));window.open(URL.createObjectURL(await r.blob()),'_blank')}
// ---- questions and form checks: Cancel records nothing ----
const CANCEL=Symbol('cancelled');
function ask(msg,def){const v=prompt(msg,def??'');if(v===null)throw CANCEL;return v.trim()}
function stop(msg){alert(msg+' Nothing was recorded.');throw CANCEL}
function num(v){v=String(v??'').trim();return /^[+-]?(\d+(\.\d*)?|\.\d+)$/.test(v)?Number(v):null}
function askText(msg,min,def){const v=ask(msg,def);if(v.length<(min||1))stop(min>1?`Please write at least ${min} characters.`:'This answer is needed.');return v}
function askNum(msg,def,optional){const v=ask(msg,def);if(v===''&&optional)return null;const n=num(v);if(n===null)stop(v===''?'A number is needed.':`"${v}" is not a number. Use digits only, for example 8500 or 12.5.`);return n}
function askDate(msg,optional){const v=ask(msg);if(v===''&&optional)return null;if(!/^\d{4}-\d{2}-\d{2}$/.test(v)||isNaN(Date.parse(v)))stop(`"${v}" is not a date. Use YYYY-MM-DD, for example 2026-03-31.`);return v}
function fail(e){if(e!==CANCEL)console.error(e)}
function clearErrs(){$('out').querySelectorAll('.ferr').forEach(x=>x.remove());$('out').querySelectorAll('[aria-invalid]').forEach(x=>{x.removeAttribute('aria-invalid');x.removeAttribute('aria-describedby')})}
function fieldErr(id,msg){const e=$(id);if(!e)return;const s=document.createElement('small');s.id=id+'_err';s.className='ferr';s.setAttribute('role','alert');s.textContent=msg;e.after(s);e.setAttribute('aria-invalid','true');e.setAttribute('aria-describedby',s.id)}
// every id given must have a value; says so next to each empty field
function required(...ids){clearErrs();let first=null;ids.forEach(id=>{const e=$(id);if(e&&!String(e.value).trim()){fieldErr(id,e.validity&&e.validity.badInput?'Type a number.':'This is required.');first=first||e}});if(first){first.focus();return false}return true}
// ---- keyboard and screen readers: applied to whatever a page draws ----
const ARIA={tm:'Message',tme:'E-mail of the person to add',tma:'Access',fl_l:'Floor label',fl_n:'Floor level',fl_a:'Floor area in m²',mn:'Name',mk:'Kind',kn:'Gateway name',rk:'Alert rule',rt:'Threshold',opm:'Month',sn:'Sensor name',sk:'Sensor kind',sz:'Zone',on:'New organisation name',ot:'Organisation type',ne:'E-mail of the new user',nr:'Role of the new user',no:'Organisation of the new user',np:'Password of the new user',
 gf:'Emission factor',gq:'Quantity',gs:'Scope',mq:'Quantity or search text',mf:'kgCO2e per unit',mst:'Life-cycle stage',blk:'Baseline kind',blv:'Baseline value',blp:'Baseline period',bm:'Material',bq:'Quantity',be:'Building element',bi:'Invoice reference',mn2:'Material name',mc:'Material category',mu:'Unit',mg:'A1-A3 kgCO2e per unit',ms:'Supplier',msrc:'Data source',men:'EPD number',mev:'EPD valid until',wmo:'Month',wd:'Date',wph:'Phase',wst:'Waste stream',wde:'Destination',wkg:'Weight in kg',wha:'Hauler',wti:'Ticket or manifest number',
 pn:'Point name',chk:'Certificate PDF to check',efsup:'Supersedes factor',efsc:'Scope',efvf:'Valid from',efvt:'Valid to',eva:'Application',lat:'Latitude',lon:'Longitude',rrate:'Energy price',aq:'Question for the assistant',mqi:'Search the marketplace',pfmute:'Notification kinds not to e-mail',pw0:'Current password',pw1:'New password',mfacode:'6-digit code',tpw:'Welcome message',mtk:'Template kind',mts:'Subject',mtb:'Body',rpn:'Profile name',rpb:'Base role',rpu:'User',rpr:'Role profile',fwj:'Framework version as JSON',cki:'New checklist item',hol:'Organisation',hor:'Reason for the hold',exo:'Organisation to export',nc_code:'Credit code',nc_name:'Credit name',nc_cat:'Credit category',nc_pts:'Credit points',sd:'Allowed e-mail domains',sn2:'Name'};
function a11y(){const out=$('out');
 out.querySelectorAll('[data-click]').forEach(e=>{if(!/^(BUTTON|A|INPUT|SELECT|TEXTAREA|SUMMARY|LABEL)$/i.test(e.tagName)&&!e.hasAttribute('tabindex')){e.setAttribute('tabindex','0');e.setAttribute('role','button')}});
 out.querySelectorAll('label:not([for])').forEach(l=>{if(l.querySelector('input,select,textarea'))return;const n=l.nextElementSibling;if(n&&/^(INPUT|SELECT|TEXTAREA)$/.test(n.tagName)){if(!n.id)n.id='field'+(++UID);l.htmlFor=n.id}});
 out.querySelectorAll('input,select,textarea').forEach(e=>{if(e.labels&&e.labels.length||e.hasAttribute('aria-label'))return;const t=e.title||e.placeholder||ARIA[e.id];if(t)e.setAttribute('aria-label',t)});
 // after a navigation, keyboard and screen-reader users start at the new page's heading
 if(FOCUS){const el=FOCUS=='bsel'?$('bsel'):out.querySelector('h1,h2,h3');if(el){if(FOCUS!='bsel')el.tabIndex=-1;el.focus({preventScroll:true});FOCUS=null}}}
// ---- sign in and out ----
function loginMsg(t){const m=$('loginmsg');m.textContent=t;m.hidden=!t}
function navOpen(v){document.body.classList.toggle('navopen',v);const b=$('navbtn');if(b)b.setAttribute('aria-expanded',v?'true':'false')}
function navToggle(){navOpen(!document.body.classList.contains('navopen'))}
function afterLogin(j){window.tok=j.token;window.role=j.role;window.email=$('u').value||'';ROUTE='';loginMsg('');document.body.classList.add('authed');$('av').textContent=(window.email||'?').slice(0,2).toUpperCase();$('uname').textContent=window.email||'Signed in';$('urole').textContent=(j.role||'').replace('_',' ');if(j.mfa_setup_required){alert('Your role requires two-factor authentication. Set it up now.');return go('sec')}go('dash')}
async function mfaStep(j){const code=prompt('Enter the 6-digit code from your authenticator app (or a recovery code)');if(!code)return;
 const r2=await afetch('/login/mfa',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mfa_token:j.mfa_token,code})});
 const j2=await r2.json().catch(()=>({}));if(!r2.ok)return loginMsg(r2.status==429?'Too many failed attempts. Try again later.':'That code was not accepted. Sign in again to retry.');afterLogin(j2)}
async function login(){loginMsg('');const email=$('u').value.trim(),password=$('pw').value;if(!email||!password)return loginMsg('Enter your e-mail and password.');
 const r=await afetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password})});const j=await r.json().catch(()=>({}));
 if(r.status==429){const s=+r.headers.get('Retry-After');return loginMsg('Too many failed attempts. Try again '+(s?`in about ${Math.ceil(s/60)} minute(s).`:'later.'))}
 if(r.status==401)return loginMsg('The e-mail or password is not correct.');
 if(!r.ok)return loginMsg(errText(j.detail,r.status));
 if(j.mfa_required)return mfaStep(j);afterLogin(j)}
async function ssoInit(){const h=location.hash;
 if(h.startsWith('#sso=')){const code=decodeURIComponent(h.slice(5));history.replaceState(null,'',location.pathname);const r=await fetch('/sso/exchange',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code})});const j=await r.json().catch(()=>({}));
  if(!r.ok)loginMsg('Single sign-on failed. '+errText(j.detail,r.status));else if(j.mfa_required)mfaStep(j);else afterLogin(j)}
 else if(h.startsWith('#sso_error=')){loginMsg('Single sign-on failed: '+decodeURIComponent(h.slice(11)));history.replaceState(null,'',location.pathname)}
 try{const ps=await (await fetch('/sso/providers')).json();const hd=$('ssoBtns');ps.forEach(p=>{const a=document.createElement('a');a.href='/sso/'+p.id+'/login';a.textContent='Continue with '+p.name;hd.appendChild(a)});if(ps.length){const d=document.createElement('div');d.style.cssText='text-align:center;color:#47574e;font-size:13px;margin:4px 0';d.textContent='or with e-mail';hd.appendChild(d)}}catch(e){}}
ssoInit();
// forget everything about the person who was signed in, so the next one starts clean
function resetState(){window.tok=window.role=window.email=window.recRate=window.mq=window.mk=window.cpSc=window.ieqDays=window.matq=window.edv=window.MTD=null;
 tab='dash';bid=null;ROUTE='';FOCUS=null;GEN++;MAPD=null;ITPL=null;efs=[];bs0=[];as0=[];CURB=null;CREDITS={};EVS={};clearLines();Object.keys(coiDone).forEach(k=>delete coiDone[k]);
 document.body.classList.remove('authed');navOpen(false);$('pw').value='';$('out').innerHTML='';$('nav').innerHTML='';$('crumb').innerHTML=''}
function sessionEnded(){resetState();loginMsg('Your session has ended. Please sign in again.');($('u').value?$('pw'):$('u')).focus()}
async function logout(){try{await fetch('/logout',{method:'POST',headers:{'Authorization':'Bearer '+(window.tok||'')}})}catch(e){}resetState();loginMsg('')}
// data-r="role,role": write controls the server would refuse to others (or to a view-only team member) are not shown
function gate(){document.querySelectorAll('[data-r]').forEach(e=>e.classList.toggle('hide',window.viewOnly||!e.dataset.r.split(',').includes(window.role)))}
const OPS='owner,consultant,admin,facility_manager',CONSTR='owner,consultant,admin,facility_manager,contractor';
new MutationObserver(()=>{gate();a11y()}).observe(document.getElementById('out'),{childList:true,subtree:true});
const NAV=()=>[['Certification',[['dash','Dashboard'],['wf','Workflow'],['plan','Certification plan'],['cert','Certificates'],['note','Notifications']]],['Building performance',[['port','Portfolio'],['map','Map'],['met','Meters'],['twin','Live twin'],['conn','Connected building'],['ww','Water &amp; waste'],['perf','Energy &amp; water performance'],['ieq','Air &amp; comfort'],['nz','Net zero &amp; materials'],['carb','Carbon'],['clim','Climate']]],['Tools',[['feas','Feasibility'],['evc','Evidence checks'],['calc','Calculators'],['con','Construction'],['rec','Improve'],['insp','Inspections']]],['Ecosystem',[['fin','Green finance'],['mkt','Marketplace']]],['Account',[['org','Organisation'],['sec','Security']].concat(window.role=='admin'?[['adm','Admin']]:[])]];
function go(t){tab=t;const nv=NAV();$('nav').innerHTML=nv.map(([g,items])=>`<div class=grp>${g}</div>`+items.map(([k,l])=>`<button class="${k==tab?'on':''}" ${k==tab?'aria-current=page':''} data-click="go('${k}')">${l}</button>`).join('')).join('');
 $('crumb').innerHTML=Object.fromEntries(nv.flatMap(x=>x[1]))[t]||'';screen('tab:'+t);navOpen(false);
 ({plan:planScreen,conn,perf,feas,evc,org,dash,twin,map:mapv,fin,mkt,calc,con,rec,insp,clim,carb,port,wf,met,ieq,ww,nz,cert,note,sec,adm})[t]()}
async function buildingPicker(){const bs=await api('/buildings');if(!bs)return NEVER;
 if(!bs.length){$('out').innerHTML=`<h3>${$('crumb').innerHTML}</h3><div class=card>No buildings yet. ${['owner','consultant'].includes(window.role)?'<button data-click="newB()">Register building</button>':'A building owner has to register one, or add you to a project.'}</div>`;return NEVER}
 if(!bid||!bs.find(b=>b.id==bid))bid=bs[0].id;
 const mine=['owner','consultant','contractor','facility_manager','investor'].includes(window.role)?await qapi('/my/projects')||[]:[];
 window.viewOnly=mine.some(p=>p.building_id==bid&&p.access=='view');
 return `<div class=card><label for=bsel>Building</label><select id=bsel data-change="setBid(this)">${bs.map(b=>`<option value="${b.id}" ${b.id==bid?'selected':''}>${esc(b.code)} ${esc(b.name)}</option>`).join('')}</select>${window.viewOnly?'<small class=viewonly>You have view-only access to this project.</small>':''}</div>`}
// ---- dashboard ----
const CHIP={'Pending verification':'#DDEAF8|#12406E','Clarification required':'#FFF0D4|#7A4B00','Not applicable':'#ECE9DF|#4A5A51','Ineligible':'#FDECEA|#8A1C12','Open':'#FFF0D4|#7A4B00','Reopened':'#FFF0D4|#7A4B00','Responded':'#DDEAF8|#12406E','Closed':'#E3F3EA|#14492F','Draft':'#ECE9DF|#4A5A51','Submitted':'#DDEAF8|#12406E','Under review':'#DDEAF8|#12406E','Clarification requested':'#FFF0D4|#7A4B00','Technical review':'#EBE3F7|#4B2C82','Ready for approval':'#E3F3EA|#14492F','Certificate issued':'#FCEFC7|#7A4B00','Rejected':'#FDECEA|#8A1C12','Withdrawn':'#ECE9DF|#4A5A51','Appealed':'#FFF0D4|#7A4B00','Active':'#E3F3EA|#14492F','Expired':'#FDECEA|#8A1C12','Suspended':'#FFF0D4|#7A4B00','Revoked':'#FDECEA|#8A1C12','Accepted':'#E3F3EA|#14492F','Pending':'#ECE9DF|#4A5A51','Uploaded':'#DDEAF8|#12406E'};
const chip=t=>{const [bg,fg]=(CHIP[t]||'#ECE9DF|#4A5A51').split('|');return `<span class=chip style="background:${bg};color:${fg}">${esc(t)}</span>`};
const STAGES=['Draft','Submitted','Under review','Technical review','Ready for approval','Certificate issued'];
const STAGE_OF={'Draft':0,'Submitted':1,'Under review':2,'Clarification requested':2,'Technical review':3,'Ready for approval':4,'Certificate issued':5};
function stepper(st){const i=STAGE_OF[st];if(i===undefined)return `<div class="card warn"><b>${esc(st)}</b> <small>This application is no longer moving through the normal steps.</small></div>`;
 return `<ol class=steps>${STAGES.map((l,n)=>`<li class="${n<i?'done':n==i?'cur':''}"><span>${n<i?'✓':n+1}</span>${l}</li>`).join('')}</ol>`}
const pbar=(v,m)=>`<div class=pbar><div style="width:${m?Math.min(100,Math.round(100*v/m)):0}%"></div></div>`;
async function dash(){let [bs,as,cs,nt,sl,env]=await Promise.all([api('/buildings'),api('/applications'),qapi('/certificates'),qapi('/notifications'),qapi('/sla'),qapi('/dashboard/environment')]);
 bs0=bs||[];as0=as||[];cs=cs||[];nt=nt||[];sl=sl||[];
 const active=cs.filter(c=>c.status=='Active'),inflight=as0.filter(a=>!['Draft','Certificate issued','Rejected','Withdrawn'].includes(a.status)),unread=nt.filter(n=>!n.read);
 const kpi=(l,v,n)=>`<div class=kpi><div class=kl>${l}</div><div class=kv>${v}</div><div class=kn>${n||''}</div></div>`;
 const counts=STAGES.map(x=>[x,as0.filter(a=>a.status==x||(x=='Under review'&&a.status=='Clarification requested')).length]);
 const certOf=b=>cs.find(c=>c.building==b.name);
 const appOf=b=>as0.filter(a=>a.building==b.name).slice(-1)[0];
 const todo=[...sl.filter(x=>x.overdue).map(x=>({t:`Application #${x.application_id} is overdue`,s:`${x.status} · waiting on ${x.waiting_on} · ${x.days_overdue} days over`,c:'#C2410C',f:`open_(${x.application_id})`})),
  ...sl.filter(x=>!x.overdue).slice(0,4).map(x=>({t:`Application #${x.application_id}: ${x.status}`,s:`waiting on ${x.waiting_on} · due ${x.due}`,c:'#B45309',f:`open_(${x.application_id})`})),
  ...unread.slice(0,4).map(n=>({t:nice(n.kind||'notification'),s:n.message,c:'#1F6B4A',f:`go('note')`}))].slice(0,6);
 $('out').innerHTML=`<div class=pagehead><div><h3>Overview</h3><div class=sub>${bs0.length} building(s) · ${as0.length} application(s)</div></div>${['owner','consultant'].includes(window.role)?'<button data-click="newB()">Register building</button>':''}</div>
 <div class=kpis>${kpi('Buildings',bs0.length,bs0.length?[...new Set(bs0.map(b=>b.category))].join(' · '):'Register your first building')}${kpi('Active certificates',active.length,active[0]?esc(active[0].rating)+(active[0].valid_until?' · valid to '+esc(active[0].valid_until):''):'None yet')}${kpi('Applications in progress',inflight.length,inflight.length?'Moving through assessment':'Nothing waiting')}${kpi('Unread notifications',unread.length,unread.length?'See what changed':'All caught up')}</div>
 <div class=card><div class=cardhead><h4>Where applications are</h4><a href="#" data-click="go('wf');return false">Open workflow</a></div><div class=pipe>${counts.map(([l,n],i)=>`<div><div class="pb ${n?'on':''}"></div><b>${l}</b><small>${n} application${n==1?'':'s'}</small></div>`).join('')}</div></div>
 <div class=cols><section><div class=cardhead><h4>Buildings</h4></div>${bs0.map(b=>{const c=certOf(b),ap=appOf(b);return `<article class="card brow" data-click="bprofile(${b.id})"><div class=btile>${esc(b.name.split(' ').map(w=>w[0]).join('').slice(0,2).toUpperCase())}</div><div class=bmain><b>${esc(b.name)}</b><small>${esc(b.code)} · ${esc(b.category)} · ${esc(nice(b.stage))}</small></div><div class=bst>${c?chip(c.status)+' <span class=rating>'+esc(c.rating)+'</span>':ap?chip(ap.status):'<small>No application</small>'}</div></article>`}).join('')||'<div class=card><small>No buildings yet.</small></div>'}</section>
 <section><div class=cardhead><h4>Needs your attention</h4></div><div class=card>${todo.map(x=>`<div class=todo data-click="${x.f}"><i style="background:${x.c}"></i><div><b>${esc(x.t)}</b><small>${esc(x.s)}</small></div></div>`).join('')||'<small>Nothing needs you right now.</small>'}</div>
 <div class=cardhead><h4>Applications</h4></div>${as0.map(a=>`<div class="card arow" data-click="open_(${a.id})"><b>#${a.id} ${esc(a.building)}</b>${chip(a.status)}</div>`).join('')||'<div class=card><small>No applications yet.</small></div>'}</section></div>${envPanel(env)}`}
// ---- dashboard: environmental intelligence ----
const NEXT={location:['Add coordinates','bprofile'],boundary:['Add site boundary','goMap'],climate:['Assess climate risk','goClim'],energy:['Add energy data','goCalc'],carbon:['Calculate carbon','goCarbon'],certification:['View certification','bprofile']};
function goMap(i){bid=i;go('map')}function goClim(i){bid=i;go('clim')}function goCalc(i){bid=i;go('calc')}function goCarbon(i){bid=i;go('carb')}
const none='<span class=nodata>no data</span>';
const metric=m=>m?`<b>${esc((+m.value).toLocaleString(undefined,{maximumFractionDigits:1}))}</b> <small>${esc(m.unit)}</small><small class=basis>${esc(low(m.basis||''))}</small>`:none;
const GRP={built_up:'Built-up',trees_and_grass:'Trees and grass',crops_and_fallow:'Crops and fallow',water_and_wetland:'Water and wetland',barren_and_waste:'Barren and waste',snow:'Snow',other:'Other'};
const around=l=>l?`<b>${l.shares.built_up}%</b> <small>built-up</small><small class=basis>${l.shares.trees_and_grass}% trees/grass · ${l.shares.water_and_wetland}% water</small><small class=basis>${esc((l.year||'').replace('_','-'))} ${esc(l.scale)}</small>`:none;
function envPanel(e){if(!e||!e.buildings)return '';const n=e.buildings;
 const cov=[['located','Location'],['boundary','Site boundary'],['climate','Climate risk'],['energy','Energy'],['water','Water'],['carbon','Carbon'],['land_cover','Land cover']];
 const risk=c=>c.highest?`<span class=chip style="background:${HZC[c.highest.level]}22;color:#1f2b24;border:1px solid ${HZC[c.highest.level]}">${esc(nice(c.highest.level))} · ${esc(low(c.highest.hazard))}</span><small class=basis>${c.assessed} of ${c.of} hazards assessed</small>`:'<span class=nodata>not assessed</span>';
 return `<div class=cardhead><h4>Environmental intelligence</h4><small>${esc(e.scope)} · recorded data only, nothing is estimated</small></div>
 <div class=card><div class=covgrid>${cov.map(([k,l])=>`<div><b>${l}</b>${pbar(e.coverage[k],n)}<small>${e.coverage[k]} of ${n} buildings</small></div>`).join('')}</div></div>
 <div class="card envwrap"><table class="envt cardrows"><thead><tr><th>Building</th><th>Next step</th><th>Site</th><th>Climate risk</th><th>Surroundings</th><th>Energy use</th><th>Water use</th><th>Operational carbon</th><th>Embodied carbon</th></tr></thead><tbody>${e.rows.map(r=>`<tr><td data-label="Building"><a href="#" data-click="bprofile(${r.id});return false"><b>${esc(r.name)}</b></a><small class=basis>${esc(r.code)}${r.city?' · '+esc(r.city):''} · profile ${r.profile_completeness}%</small></td>
 <td data-label="Next step">${r.next_step?`<button data-click="${NEXT[r.next_step][1]}(${r.id})">${NEXT[r.next_step][0]}</button>`:'<small>Complete</small>'}</td><td data-label="Site">${r.site_area_m2!=null?`<b>${r.site_area_m2.toLocaleString()}</b> <small>m²</small>`:r.located?'<span class=nodata>point only</span>':'<span class=nodata>no location</span>'}</td><td data-label="Climate risk">${risk(r.climate)}</td><td data-label="Surroundings">${around(r.land_cover)}</td><td data-label="Energy use">${metric(r.energy)}</td><td data-label="Water use">${metric(r.water)}</td><td data-label="Operational carbon">${metric(r.operational_carbon)}</td><td data-label="Embodied carbon">${metric(r.embodied_carbon)}</td></tr>`).join('')}</tbody></table></div>`}
let bs0=[],as0=[],CURB=null,CREDITS={},EVS={};
const coiDone={};
const NUMF=['lat','lon','built_up_area','floors','plot_area','carpet_area','height_m','construction_year','occupancy_capacity','elevation_m','basement_area','basement_levels'];
const INTF=['floors','construction_year','occupancy_capacity','basement_levels'];
const REQF=['name','category','lat','lon','built_up_area','floors'];
const PF=[['name','Name'],['category','Category (commercial, residential...)'],['lat','Latitude'],['lon','Longitude'],['built_up_area','Built-up area m²'],['floors','Floors'],['ownership_type','Ownership'],['developer_name','Developer'],['use_type','Use'],['address','Address'],['city','City'],['district','District'],['state','State'],['pin_code','PIN code'],['climate_zone','Climate zone'],['plot_area','Plot area m²'],['carpet_area','Carpet area m²'],['height_m','Height m'],['construction_year','Construction year'],['occupancy_capacity','Occupancy'],['elevation_m','Elevation m'],['basement_area','Basement area m²'],['basement_levels','Basement levels']];
const OWN=['','private','government','public_private','cooperative','trust','other'],CZ=['','Composite','Hot and Dry','Warm and Humid','Moderate','Cold'];
function pfield(k,l,v){const val=v??'',lab=`<label for="p_${k}">${l}${REQF.includes(k)?' <small>(required)</small>':''}</label>`;
 if(k=='ownership_type'||k=='climate_zone'){const opts=(k=='climate_zone'?CZ:OWN).slice();if(val&&!opts.includes(val))opts.push(val);
  return `<div class=pf>${lab}<select id="p_${k}">${opts.map(o=>`<option value="${esc(o)}" ${o==val?'selected':''}>${o?esc(k=='climate_zone'?o:nice(o)):'Not stated'}</option>`).join('')}</select></div>`}
 return `<div class=pf>${lab}<input id="p_${k}" value="${esc(val)}" ${NUMF.includes(k)?'inputmode=decimal':''}></div>`}
// orig: the building as loaded when editing, null when registering. Returns only what to send, or null if something needs correcting.
function readForm(orig){clearErrs();const d={};let first=null;
 PF.forEach(([k])=>{const id='p_'+k,v=$(id).value.trim(),was=orig?orig[k]:undefined,had=was!=null&&was!=='';let msg='';
  if(v===''){if(REQF.includes(k)&&(!orig||had))msg=nice(k)+' is required.';else if(orig&&had)d[k]=null}      // null only for a field the person emptied
  else if(NUMF.includes(k)){const n=num(v);
   if(n===null)msg=`Type a number only, without commas, units or letters (you typed "${v}").`;
   else if(INTF.includes(k)&&!Number.isInteger(n))msg='Type a whole number.';
   else if(k=='lat'&&Math.abs(n)>90)msg='Latitude must be between -90 and 90.';
   else if(k=='lon'&&Math.abs(n)>180)msg='Longitude must be between -180 and 180.';
   else if(!orig||n!==was)d[k]=n}
  else if(!orig||v!==String(was??'').trim())d[k]=v;
  if(msg){fieldErr(id,msg);first=first||id}});
 if(first){$(first).focus();return null}
 return d}
function newB(){screen('newb');$('out').innerHTML=`<button data-click="go('dash')">Back</button><h3>Register building</h3><div class=card><div class=pfgrid>${PF.map(([k,l])=>pfield(k,l,k=='category'?'commercial':'')).join('')}</div><button data-click="saveNew()">Register</button></div>`}
async function saveNew(force,data){const d=data||readForm(null);if(!d)return;
 const r=await afetch('/buildings'+(force?'?force=true':''),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});const j=await r.json().catch(()=>({}));
 if(r.status==409&&confirm(errText(j.detail,409)+'\n\nRegister anyway?'))return saveNew(true,d);
 if(!r.ok){if(r.status!=409)alert(errText(j.detail,r.status));return}bprofile(j.id)}
const STAGEK=['pre_design','design','construction','operation'];
const shown=(field,v)=>v==null||v===''?'empty':typeof v=='object'?JSON.stringify(v):['stage','ownership_type'].includes(field)?nice(v):String(v);
async function bprofile(id){screen('b:'+id);const b=await api('/buildings/'+id);if(!b)return;CURB=b;bid=id;
 const R=window.role,[p,fl,ch,tm,my]=await Promise.all([api(`/buildings/${id}/passport`),api(`/buildings/${id}/floors`),api(`/buildings/${id}/changes`),qapi(`/buildings/${id}/team`),qapi('/my/projects')]);if(!p)return;
 const ro=(my||[]).some(x=>x.building_id==id&&x.access=='view'),applicant=['owner','consultant'].includes(R)&&!ro,canStage=['owner','consultant','admin'].includes(R)&&!ro;
 const vers=applicant?await qapi('/frameworks/available-versions?building_id='+id)||[]:[];
 const perf=typeof p.performance==='string'?'<small>No results recorded yet. Record them with Calculators or Meters.</small>':Object.entries(p.performance).map(([k,v])=>`<div><small>${esc(nice(k))}: <b>${(+v.value).toFixed(2)} ${esc(v.unit)}</b> <span class=tag>${esc(nice(v.basis))}</span></small></div>`).join('');
 const apps=(p.applications||[]).slice().reverse(),active=apps.some(x=>!CLOSED_APP.includes(x.status));
 const start=!applicant?'':!vers.length?`<p><small>No framework version is open for applications for the category "${esc(b.category)}". Ask the platform administrator to publish one.</small></p>`
  :`${active?'<details><summary><small>Start another application</small></summary>':''}<label for=fwv>Framework version</label><select id=fwv>${vers.map(v=>`<option value=${v.id}>${esc(v.framework)} · version ${esc(v.version)}</option>`).join('')}</select> <button data-click="startApp(${id})">Start application</button>${active?'</details>':''}`;
 const stages=STAGEK.filter((s,i)=>s==b.stage||i>STAGEK.indexOf(b.stage)||R=='admin');
 $('out').innerHTML=`<button data-click="go('dash')">Back</button><h3>${esc(b.name)} <span class=tag>${esc(b.code)}</span> <span class=tag>${esc(nice(b.stage))}</span></h3>
 <div class=card id=certcard><h4 class=first>Certification</h4>${apps.map(x=>`<div class=approw><span><b>Application #${x.id}</b> ${chip(x.status)}</span><button data-click="open_(${x.id})">Open application #${x.id}</button></div>`).join('')||'<small>No application yet.</small>'}${start}</div>
 <div class=card><b>Profile ${b.profile_completeness}% complete</b><div class=pbar><div style="width:${b.profile_completeness}%"></div></div>
 ${b.missing_fields.length?`<small>Still missing: ${b.missing_fields.map(k=>esc(low(k))).join(', ')}</small>`:''}</div>
 <div class=card><div class=cardhead><b>Passport</b><button data-click="dl('/buildings/${id}/passport.pdf','passport-${esc(p.building_id)}.pdf')">Download passport (PDF)</button></div>${perf}<br><small>Climate hazards assessed: ${p.climate.hazards_assessed.length}/8 · Open non-conformances: ${p.open_non_conformances} · Site area: ${p.site_area_m2==null?'not recorded':p.site_area_m2.toLocaleString()+' m²'}</small><br>
 <small>Certificates: ${p.certification_history.map(c=>esc(c.number)+' '+esc(c.rating)+' ('+esc(c.status)+')').join('; ')||'none'}</small></div>
 <div class=card><b>Lifecycle stage</b><br>${canStage?stages.map(s=>`<button ${s==b.stage?'disabled aria-current=true':''} data-click="setStage(${id},'${s}')">${nice(s)}</button>`).join(''):`<small>${esc(nice(b.stage))}</small>`}</div>
 <div class=card>${applicant?`<b>Edit profile</b><div class=pfgrid>${PF.map(([k,l])=>pfield(k,l,b[k])).join('')}</div><button data-click="saveB(${id})">Save changes</button>`:`<b>Profile</b>${PF.filter(([k])=>b[k]!=null&&b[k]!=='').map(([k,l])=>`<div><small>${l}: <b>${esc(shown(k,b[k]))}</b></small></div>`).join('')}`}</div>
 <div class=card><b>Floors</b>${(fl||[]).map(f=>`<div><small>Level ${f.level} ${esc(f.label)} · ${f.area} m² ${esc(f.use||'')}</small></div>`).join('')||'<small> none</small>'}<br>
 ${applicant?`<input id=fl_l placeholder="Floor label" size=10><input id=fl_n type=number placeholder="Level" size=5><input id=fl_a type=number placeholder="Area m²" size=8><button data-click="addFloor(${id})">Add floor</button> <button data-click="bimPick(${id})">Import from IFC model…</button><input type=file id=bimf accept=".ifc" style="display:none" data-change="bimRead(${id})">`:''}</div>
 ${tm?`<div class=card><b>Project team</b> <small>(people outside the owning organisation who may work on this building)</small>${tm.map(m=>`<div><small>${esc(m.email)} · ${esc(nice(m.role))} · <b>${esc(m.access)}</b> <button data-click="teamSet(${id},${m.user_id})">Change</button> <button data-click="teamDel(${id},${m.user_id})">Remove</button></small></div>`).join('')||'<small>No external members.</small>'}<br>
 <input id=tme type=email placeholder="E-mail of the person"><select id=tma><option>view</option><option>contribute</option><option>manage</option></select><button data-click="teamAdd(${id})">Add</button></div>`:''}
 <div class=card><b>Change history</b>${(ch||[]).map(c=>`<div><small>${esc(c.at.slice(0,16).replace('T',' '))} ${esc(c.by)}: <b>${esc(nice(c.field))}</b> ${esc(shown(c.field,c.old))} → ${esc(shown(c.field,c.new))}</small></div>`).join('')||'<small> none</small>'}</div>`}
async function saveB(id){const d=readForm(CURB);if(!d)return;if(!Object.keys(d).length)return alert('No changes to save.');const r=await api('/buildings/'+id,'PATCH',d);if(r){alert(r.changed.length?'Saved: '+r.changed.map(low).join(', '):'No changes');bprofile(id)}}
async function setStage(id,s){let reason='';if(STAGEK.indexOf(s)<STAGEK.indexOf(CURB.stage))reason=askText('Reason for moving the building back to an earlier stage (at least 5 characters)',5);
 const r=await api(`/buildings/${id}/stage`,'POST',{stage:s,reason});if(r)bprofile(id)}
function bimPick(id){$('bimf').click()}
async function bimRead(id){const f=$('bimf').files[0];if(!f)return;const buf=new Uint8Array(await f.arrayBuffer());let bin='';for(let i=0;i<buf.length;i+=32768)bin+=String.fromCharCode.apply(null,buf.subarray(i,i+32768));const b64=btoa(bin);
 const p=await api(`/buildings/${id}/bim/preview`,'POST',{content_base64:b64});if(!p)return;
 const msg=`Model: ${p.building||'(unnamed)'} (${p.schema})\n`+p.floors.map(x=>`  ${x.label}: ${x.area_m2??'no area'} m²${x.clashes?' — level exists, will be skipped':''}`).join('\n')+(p.warnings.length?'\n\nWarnings:\n'+p.warnings.join('\n'):'')+'\n\nCreate these floors?';
 if(!confirm(msg))return;const r=await api(`/buildings/${id}/bim/apply`,'POST',{content_base64:b64,set_location:true});if(r){alert(`Created ${r.created.length} floor(s)`+(r.skipped.length?'; skipped: '+r.skipped.map(x=>x.label+' ('+x.reason+')').join(', '):''));bprofile(id)}}
async function addFloor(id){if(!required('fl_l','fl_n','fl_a'))return;const r=await api(`/buildings/${id}/floors`,'POST',{label:$('fl_l').value.trim(),level:+$('fl_n').value,area:+$('fl_a').value});if(r)bprofile(id)}
// ---- one application: what happens next depends on its status and on who is looking ----
async function startApp(id){if(!required('fwv'))return;const r=await api('/applications','POST',{building_id:id,version_id:+$('fwv').value});if(r)open_(r.id)}
const CLOSED_APP=['Certificate issued','Rejected','Withdrawn'];
const AUTO_REASONS=['submitted','assigned','resubmitted','recommended','approved','observation raised','observation reopened','recommended to technical review'];
const CONTRACTOR_FOLDERS=['Site','Materials','Waste','Construction'];
function histLine(h){const reason=h.reason&&!AUTO_REASONS.includes(h.reason)?h.reason:'';
 return `<div class=tl><i></i><div><b>${esc(h.to)}</b><small>${h.from?'Changed from '+esc(h.from):'Created'} by ${esc(h.by)}${h.at?' on '+esc(h.at.slice(0,10)):''}</small>${reason?`<small>Reason: ${esc(reason)}</small>`:''}</div></div>`}
async function open_(id){screen('app:'+id);const a=await api('/applications/'+id);if(!a)return;
 const R=window.role,st=a.status;
 const [evs0,hist0,obs0,gp,rep,apl]=await Promise.all([qapi(`/applications/${id}/evidence`),qapi(`/applications/${id}/history`),qapi(`/applications/${id}/observations`),qapi(`/applications/${id}/evidence-gaps`),qapi(`/applications/${id}/assessment-report`),qapi(`/applications/${id}/appeals`)]);
 const evs=evs0||[],hist=hist0||[],obsl=obs0||[],appeals=apl||[];
 const team=['owner','consultant','contractor'].includes(R)?await qapi('/my/projects')||[]:[];
 const ro=!!rep&&team.some(p=>p.code==rep.building.code&&p.access=='view');
 const applicant=(R=='owner'||R=='consultant')&&!ro,editable=st=='Draft'||st=='Clarification requested',canUp=(applicant||R=='contractor'&&!ro)&&editable;
 const assessing=R=='assessor'&&st=='Under review',boss=R=='admin'||R=='authority',closed=CLOSED_APP.includes(st);
 const nvs=st=='Draft'&&applicant?await qapi(`/applications/${id}/newer-versions`)||[]:[];
 const chk=R=='authority'&&st=='Ready for approval'?await qapi(`/applications/${id}/approval-check`):null;
 const users=R=='admin'&&!closed?await qapi('/users'):null;
 CREDITS={};a.credits.forEach(c=>CREDITS[c.credit_id]=c);EVS={};evs.forEach(e=>EVS[e.id]=e);
 const scored=a.credits.filter(c=>!c.mandatory&&c.decision!='Not applicable'),claimed=scored.reduce((t,c)=>t+(c.claimed||0),0),maxp=scored.reduce((t,c)=>t+(c.max||0),0);
 const undecided=a.credits.filter(c=>c.decision=='Pending'&&(c.claimed>0||c.mandatory)),openObs=obsl.filter(o=>o.status!='Closed'),unanswered=obsl.filter(o=>o.status=='Open'||o.status=='Reopened');
 const appeal=appeals.find(x=>x.status=='Open');
 const btn=(fn,l,x)=>`<button data-click="${fn}" ${x||''}>${l}</button>`;
 let next='',acts=[],block=[];
 if(st=='Draft'){next=applicant?'Claim points for the credits you are applying for, upload evidence for every claimed credit and every prerequisite, then submit.':'Waiting for the applicant to finish and submit.';if(applicant)acts.push(btn(`act(${id},'submit')`,'Submit for assessment'))}
 else if(st=='Submitted'){next=boss?'Assign an assessor to start the assessment.':'Submitted. Waiting for the authority to assign an assessor.'}
 else if(st=='Under review'){if(assessing){next='Check the evidence, decide every claimed credit and prerequisite, then recommend approval.';acts.push(btn(`act(${id},'recommend')`,'Recommend approval'));
   if(undecided.length)block.push(`Still to decide: ${undecided.map(c=>c.code).join(', ')}`);if(openObs.length)block.push(`${openObs.length} observation(s) not closed yet`);const n=evs.filter(e=>e.status!='Accepted').length;if(n)block.push(`${n} evidence item(s) not accepted: the certificate cannot be issued until they are`)}
  else next=boss?'The assessor is reviewing it.':'With the assessor. You only need to act if they raise an observation.'}
 else if(st=='Clarification requested'){next=applicant?(unanswered.length?`Reply to ${unanswered.length} open observation(s) below (open each thread), then resubmit. You can also change claims and add evidence.`:'Every observation has a reply. Resubmit to send the application back to the assessor.'):R=='assessor'?'Waiting for the applicant. You can close or reopen observations in their threads.':'Waiting for the applicant to answer the assessor.';
  if(applicant)acts.push(btn(`act(${id},'resubmit')`,'Resubmit to assessor',unanswered.length?'disabled title="Reply to every open observation first"':''))}
 else if(st=='Technical review'){if(R=='reviewer'){next='Check the assessment, then pass it on or return it to the assessor.';acts.push(btn(`reasoned(${id},'review/recommend')`,'Technical review: pass'),btn(`reasoned(${id},'review/return')`,'Return to assessor'))}else next='With the technical reviewer.'}
 else if(st=='Ready for approval'){if(R=='authority'){next='Approve to issue the certificate, or reject with a reason.';acts.push(btn(`act(${id},'approve')`,'Approve and issue certificate'),btn(`reasoned(${id},'reject')`,'Reject application','class=danger'));block=(chk&&chk.issues||[]).map(plain)}else next='Waiting for an authority user to approve or reject it.'}
 else if(st=='Certificate issued'){next='The certificate has been issued.';acts.push(btn("go('cert')",'View certificates'))}
 else if(st=='Rejected'){const can=applicant&&!appeals.length;next=can?'You can appeal this rejection once, within the appeal window.':'The application was rejected.';if(can)acts.push(btn(`appeal(${id})`,'Appeal this rejection'))}
 else if(st=='Appealed'){if(R=='authority'&&appeal){next='Decide the appeal. Grounds given: '+appeal.reason;acts.push(btn(`decAppeal(${appeal.id},'uphold',${id})`,'Uphold rejection'),btn(`decAppeal(${appeal.id},'reassess',${id})`,'Grant reassessment'))}else next='The appeal is waiting for an authority decision.'}
 else if(st=='Withdrawn')next='The application was withdrawn.';
 if(applicant&&!closed)acts.push(btn(`reasoned(${id},'withdraw')`,'Withdraw','class=ghost'));
 const who=kind=>{const f='as_'+kind,list=users?users.filter(x=>x.role==kind&&x.active):null;
  return `<div class=assign><label for=${f}>${kind=='assessor'?'Assessor':'Technical reviewer'}</label>${list?`<select id=${f}><option value="">Choose…</option>${list.map(x=>`<option value="${esc(x.email)}">${esc(x.email)}</option>`).join('')}</select>`:`<input id=${f} type=email placeholder="E-mail of the ${kind}" autocomplete=off>`} <button data-click="assign(${id},'${kind}')">Assign ${kind}</button></div>`};
 const assessor=rep&&rep.application.assessor;
 const assignCard=boss&&!closed&&st!='Draft'&&st!='Appealed'?`<div class=card id=people><h4 class=first>Who assesses it</h4><p>Assessor: <b>${assessor?esc(assessor):'not assigned yet'}</b></p>${['Submitted','Under review','Clarification requested'].includes(st)?who('assessor'):''}${who('reviewer')}<small>A technical reviewer is needed only where the framework version asks for technical review.</small></div>`:'';
 const coiCard=R=='assessor'&&(st=='Under review'||st=='Clarification requested')?`<div class=card id=coi><h4 class=first>Conflict of interest</h4><p>${coiDone[id]?'You declared that you have no conflict of interest on this application.':'Before you accept evidence, decide credits or raise observations, declare whether you have a conflict of interest. Once per application is enough.'}</p>${coiDone[id]?'':btn(`coiDecl(${id},false)`,'Declare no conflict of interest')} ${btn(`coiDecl(${id},true)`,'Declare a conflict')}</div>`:'';
 const creditRow=c=>{const na=c.decision=='Not applicable',x=[];
  if(applicant&&editable&&!c.mandatory&&!na)x.push(btn(`claim(${id},${c.credit_id})`,c.claimed>0?'Change claim':'Claim',`aria-label="Claim points for ${esc(c.code)}"`));
  if(assessing&&!na&&(c.claimed>0||c.mandatory)){x.push(btn(`dec(${id},${c.credit_id},'Accepted',${+c.claimed||0})`,'Accept',`aria-label="Accept ${esc(c.code)}"`));
   if(!c.mandatory)x.push(btn(`decLess(${id},${c.credit_id})`,'Award fewer',`aria-label="Award fewer points for ${esc(c.code)}"`));x.push(btn(`dec(${id},${c.credit_id},'Rejected',0)`,'Reject',`aria-label="Reject ${esc(c.code)}"`))}
  return `<div class=trow><div class=tcode>${esc(c.code)}</div><div class=tname><b>${esc(c.name)}</b>${c.mandatory?' <span class=tag>prerequisite</span>':''}${c.path?` <span class=tag>path ${esc(c.path)}</span>`:''}${na?`<small>${esc(c.note||'')}</small>`:''}</div><div class=tclaim>${c.mandatory?'<small>no points</small>':`<b>${c.claimed}</b> <small>of ${c.max} points claimed</small>${pbar(c.claimed,c.max)}`}</div><div class=tdec>${chip(c.decision)}${c.awarded!=null&&!c.mandatory&&c.decision!='Pending'?`<small>awarded ${c.awarded}</small>`:''}</div><div class=tact>${x.join('')}</div></div>`};
 const evCard=e=>{const x=[];if(e.has_file){x.push(btn(`evfile(${e.id})`,'View'));if(['owner','consultant','assessor','reviewer','admin'].includes(R))x.push(btn(`evRead(${e.id})`,'Read file'))}
  if(assessing)x.push(btn(`evstat(${id},${e.id},'Accepted')`,'Accept',`aria-label="Accept evidence ${esc(e.title)}"`),btn(`evstat(${id},${e.id},'Rejected')`,'Reject',`aria-label="Reject evidence ${esc(e.title)}"`),btn(`evstat(${id},${e.id},'Clarification required')`,'Ask for clarification'));
  if(canUp&&(R!='contractor'||CONTRACTOR_FOLDERS.includes(e.folder)))x.push(btn(`reRev(${e.id})`,'Upload new version'));
  const codes=(e.credit_ids||[]).map(i=>CREDITS[i]&&CREDITS[i].code).filter(Boolean).join(', ');
  return `<div class="card erow ${e.status=='Expired'?'high':''}"><div class=file aria-hidden=true>${e.has_file?'FILE':'—'}</div><div class=fmain><b>${esc(e.title)}</b><small>${esc(e.folder)} · ${e.versions} version(s)${codes?' · supports '+esc(codes):''}${e.expires_on?' · expires '+esc(e.expires_on):''}${e.carried_from_id?' · carried over':''}</small><div>${chip(e.status)}</div><div>${x.join('')}</div></div></div>`};
 const folders=R=='contractor'?CONTRACTOR_FOLDERS:FOLDERS;
 const upload=canUp?`<details class=card id=evbox><summary><b>Upload evidence</b></summary><label for=evt>Title</label><input id=evt style="width:100%"><label for=evf>File (PDF, JPEG, PNG, WebP)</label><input id=evf type=file accept="application/pdf,image/*">
  <label for=evd>Folder</label><select id=evd>${folders.map(f=>`<option>${f}</option>`).join('')}</select><label for=eve>Expiry date (optional)</label><input id=eve type=date>
  <fieldset id=evcredits><legend>Supports credits (tick at least one)</legend>${a.credits.filter(c=>c.decision!='Not applicable').map(c=>`<label class=check><input type=checkbox class=evc value=${c.credit_id}> ${esc(c.code)} <small>${esc(c.name)}</small></label>`).join('')}</fieldset>
  <label for=evr>Replaces earlier evidence? (optional)</label><select id=evr><option value="">No, this is new evidence</option>${evs.filter(e=>R!='contractor'||CONTRACTOR_FOLDERS.includes(e.folder)).map(e=>`<option value=${e.id}>${esc(e.title)} (${esc(e.folder)})</option>`).join('')}</select><br>${R=='contractor'||R=='owner'||R=='consultant'?btn(`evSuggest(${id})`,'Suggest credits'):''} ${btn(`evup(${id})`,'Upload')}<div id=evsug></div></details>`:'';
 $('out').innerHTML=`<div class=crumbs><a href="#" data-click="go('dash');return false">Overview</a> / Application #${a.id}</div>
 <div class=pagehead><div><h3>${esc(rep?rep.building.name:'Application')} ${chip(st)}</h3><div class=sub>Application #${a.id}${rep?' · '+esc(rep.framework.name)+' '+esc(rep.framework.version):''} · ${claimed} of ${maxp} points claimed</div></div></div>
 <div class=card id=next><h4 class=first>What happens next</h4><p>${esc(next)}</p>${block.length?`<ul>${block.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`:''}<div class=actions>${acts.join('')}</div></div>`
 +coiCard+assignCard+`<div class=card>${stepper(st)}</div>`
 +(nvs.length?`<div class="card warn"><b>Another framework version is in force.</b> ${nvs.map(v=>btn(`moveVer(${id},${v.id})`,`Review move to v${esc(v.version)}`)).join(' ')}<br><small>Your claims are carried over by credit code. Nothing changes until you confirm.</small></div>`:'')
 +`<div class="card ${gp&&gp.summary.gaps_blocking?'high':gp&&gp.summary.gaps_warning?'warn':'low'}"><div class=cardhead><b>Evidence check: ${gp?(gp.ready_to_submit?'no blocking gaps':gp.summary.gaps_blocking+' blocking gap(s)')+' · '+gp.summary.gaps_warning+' warning(s)':'unavailable'}</b><span>${btn(`repdl(${a.id},'pdf')`,'Assessment report')}${btn(`repdl(${a.id},'xlsx')`,'Excel')}</span></div>
 ${gp?gp.gaps.filter(g=>g.severity!='info').slice(0,6).map(g=>`<div><small><b>${esc(g.credit)}</b> ${esc(plain(g.message))}</small></div>`).join(''):''}</div>
 <div class=cols2><section>
 <div class=card flush><div class=cardhead style="padding:16px 22px 8px"><h4 style="margin:0">Credits</h4><small>${claimed} / ${maxp} points claimed</small></div><div class=tbl>${a.credits.map(creditRow).join('')}</div></div>
 <div class=cardhead><h4>Observations</h4>${assessing?btn(`newObs(${a.id})`,'Raise observation'):''}</div>`
 +(obsl.length?obsl.map(o=>`<div class="card ${o.overdue?'high':''}"><b>${esc(o.code)}</b> ${esc(o.issue)} ${chip(o.status)} ${o.due?`<small>due ${esc(o.due)}${o.overdue?' · OVERDUE':''}</small>`:''}<br>${btn(`thread(${o.id},${a.id})`,'Open thread',`aria-label="Open thread ${esc(o.code)}"`)}</div>`).join(''):'<div class=card><small>No observations raised.</small></div>')
 +`</section><aside><div class=cardhead><h4>Evidence</h4></div>${evs.map(evCard).join('')||'<div class=card><small>No evidence uploaded yet.</small></div>'}${upload}
 <div id=invbox></div><div class=cardhead><h4>Status history</h4></div><div class=card>${hist.map(histLine).join('')||'<small>No history.</small>'}</div></aside></div>`;loadInv(id)}
async function assign(a,kind){const f='as_'+kind;if(!required(f))return;
 const r=await api(`/applications/${a}/${kind=='assessor'?'assign':'assign-reviewer'}?${kind}_email=${encodeURIComponent($(f).value.trim())}`,'POST');if(r){alert(`The ${kind} has been assigned.`);open_(a)}}
function reRev(id){const e=EVS[id];if(!e)return;$('evbox').open=true;$('evr').value=id;$('evd').value=e.folder;$('evt').value=e.title;document.querySelectorAll('.evc').forEach(c=>c.checked=(e.credit_ids||[]).includes(+c.value));$('evf').focus();$('evbox').scrollIntoView({block:'center'})}
async function newObs(a){const issue=askText('Observation (what must the applicant fix or explain?)'),due=askDate('Due date YYYY-MM-DD (leave empty for none)',true);
 const r=await api(`/applications/${a}/observations`,'POST',{issue,due});if(r){alert(r.code+' raised');open_(a)}}
async function thread(o,a){screen('thread:'+o);const t=await api('/observations/'+o);if(!t)return;const ap=await api('/applications/'+a);if(!ap)return;
 const R=window.role,closed=CLOSED_APP.includes(ap.status),post=['owner','consultant','assessor','reviewer'].includes(R)&&!closed&&t.status!='Closed';
 const x=[];if(R=='assessor'&&t.status=='Responded')x.push(`<button data-click="obsact(${o},${a},'close')">Close observation</button>`);
 if(R=='assessor'&&['Closed','Responded'].includes(t.status)&&!closed&&ap.status!='Ready for approval')x.push(`<button data-click="obsact(${o},${a},'reopen')">Reopen observation</button>`);
 $('out').innerHTML=`<button data-click="open_(${a})">Back to application #${a}</button><h3>${esc(t.code)} <span class=tag>${esc(t.status)}</span> ${t.due?`<small>due ${esc(t.due)}</small>`:''}</h3>`
 +t.thread.map(m=>`<div class=card><small><b>${esc(m.author)}</b> (${esc(nice(m.role))}) · ${esc(nice(m.kind))} · ${esc(String(m.at).slice(0,16).replace('T',' '))}</small><br>${esc(m.body)}</div>`).join('')
 +(post||x.length?`<div class=card>${post?`<label for=tm>Message</label><textarea id=tm rows=3 style="width:95%" placeholder="Write a message"></textarea><br><button data-click="postMsg(${o},${a})">Send</button> `:''}${x.join(' ')}</div>`:'<div class=card><small>This thread is closed to new messages.</small></div>')}
async function postMsg(o,a){if(!required('tm'))return;const r=await api(`/observations/${o}/messages`,'POST',{body:$('tm').value});if(r)thread(o,a)}
async function obsact(o,a,what){let body;if(what=='reopen')body={reason:askText('Reason for reopening (at least 5 characters)',5)};
 const r=await api(`/observations/${o}/${what}`,'POST',body);if(r)thread(o,a)}
async function teamAdd(id){if(!required('tme'))return;if(await api(`/buildings/${id}/team`,'POST',{email:$('tme').value.trim(),access:$('tma').value}))bprofile(id)}
async function teamSet(id,u){const access=askText('Access: view, contribute or manage').toLowerCase();if(!['view','contribute','manage'].includes(access))stop('Access must be view, contribute or manage.');if(await api(`/buildings/${id}/team/${u}`,'PUT',{access}))bprofile(id)}
async function teamDel(id,u){if(confirm('Remove this person from the project?')&&await api(`/buildings/${id}/team/${u}`,'DELETE'))bprofile(id)}
async function coiDecl(a,conflict){const note=conflict?askText('Describe the conflict of interest (at least 10 characters). You will be removed from this application.',10):'';
 const r=await api(`/applications/${a}/conflict-declaration`,'POST',{conflict,note});if(!r)return;
 if(conflict){alert('Recorded. The application has gone back to the authority to be reassigned.');return go('dash')}coiDone[a]=true;alert('Recorded: no conflict of interest.');open_(a)}
async function appeal(a){const reason=askText('Grounds for appeal (at least 20 characters)',20);const r=await api(`/applications/${a}/appeal`,'POST',{reason});if(r){alert('Appeal filed');open_(a)}}
async function wf(){const priv=['authority','admin'].includes(window.role);const [sl,ap,an]=await Promise.all([api('/sla'),priv?api('/appeals'):[],priv?qapi('/reports/authority'):null]);if(!sl)return;
 const od=sl.filter(x=>x.overdue),cols=[['Submitted','Waiting for an assessor'],['Under review','Being assessed'],['Clarification requested','Waiting for the applicant'],['Technical review','Technical review'],['Ready for approval','Ready for approval']];
 const card=x=>`<div class="kcard ${x.overdue?'late':''}" data-click="open_(${x.application_id})"><b>#${x.application_id}</b><small>waiting on ${esc(x.waiting_on)}</small><div class=pbarwrap>${pbar(Math.min(x.days_in_status,x.sla_days),x.sla_days)}</div><small>day ${x.days_in_status} of ${x.sla_days}${x.overdue?` · <b class=late-text>${x.days_overdue} over</b>`:' · due '+esc(x.due)}</small></div>`;
 $('out').innerHTML=`<div class=pagehead><div><h3>Workflow</h3><div class=sub>${sl.length} open · ${od.length?`<b class=late-text>${od.length} overdue</b>`:'none overdue'}</div></div></div>
 ${an?`<div class=kpis><div class=kpi><small style="display:block">Avg days to certificate</small><b style="display:block;font-size:28px;margin:6px 0">${an.days_submission_to_certificate.mean??'–'}</b><small>${an.days_submission_to_certificate.n} issued</small></div>
 <div class=kpi><small style="display:block">Approval rate</small><b style="display:block;font-size:28px;margin:6px 0">${an.approval_rate_pct==null?'–':an.approval_rate_pct+'%'}</b><small>${an.outcomes.issued} issued · ${an.outcomes.rejected} rejected</small></div>
 <div class=kpi><small style="display:block">Unassigned</small><b style="display:block;font-size:28px;margin:6px 0">${an.unassigned_open}</b><small>${an.open_applications} open in total</small></div>
 <div class=kpi><small style="display:block">Assessor workload</small>${Object.entries(an.assessor_workload).map(([k,v])=>`<div><small>${esc(k)}</small> <b>${v}</b></div>`).join('')||'<small>none assigned</small>'}</div></div>`:''}
 <div class=board>${cols.map(([k,l])=>{const items=sl.filter(x=>x.status==k);return `<div class=bcol><div class=bhead><b>${l}</b><span class=count>${items.length}</span></div>${items.map(card).join('')||'<small class=empty>Nothing here</small>'}</div>`}).join('')}</div>`
 +((ap||[]).filter(x=>!x.status||x.status=='Open').length?`<h4>Appeals to decide</h4>`+ap.filter(x=>!x.status||x.status=='Open').map(x=>`<div class=card><b>Application #${x.application_id}</b> filed by ${esc(x.filed_by)}<br><small>${esc(x.reason)}</small><br><button data-click="open_(${x.application_id})">Open application</button>${window.role=='authority'?` <button data-click="decAppeal(${x.id},'uphold')">Uphold rejection</button> <button data-click="decAppeal(${x.id},'reassess')">Grant reassessment</button>`:' <small>An authority user decides appeals.</small>'}</div>`).join(''):'')}
async function decAppeal(id,outcome,aid){const note=askText('Reasons for your decision (at least 10 characters)',10);if(await api(`/appeals/${id}/decide`,'POST',{outcome,note}))aid?open_(aid):wf()}
async function reasoned(a,what){const reason=askText('Reason (required, at least 5 characters)',5);
 const r=await api(`/applications/${a}/${what}`,'POST',{reason});if(r)open_(a)}
const FOLDERS=['Registration','Site','Architecture','Energy','Water','Materials','Waste','Indoor Environment','Climate','Construction','Certification','Other'];
async function evSuggest(a){const f=$('evf').files[0];const r=await api(`/applications/${a}/evidence-suggestions`,'POST',{title:$('evt').value,filename:f?f.name:''});
 $('evsug').innerHTML=r&&r.suggestions.length?'<small>Suggested credits (tick them above): '+r.suggestions.map(x=>`<b>${esc(x.credit)}</b> ${esc(x.name)}`).join(' · ')+'</small>':'<small>No suggestion: add the title or pick credits yourself.</small>'}
const b64of=f=>new Promise((res,rej)=>{const fr=new FileReader();fr.onload=()=>res(fr.result.split(',')[1]||'');fr.onerror=()=>rej(fr.error);fr.readAsDataURL(f)});
async function evup(a){clearErrs();const f=$('evf').files[0],ids=[...document.querySelectorAll('.evc:checked')].map(x=>+x.value);
 if(!f){fieldErr('evf','Choose a file first.');$('evf').focus();return}if(!ids.length){fieldErr('evcredits','Tick at least one credit this file supports.');document.querySelector('.evc').focus();return}
 const body={title:$('evt').value.trim()||f.name,filename:f.name,content_base64:await b64of(f),credit_ids:ids,folder:$('evd').value,expires_on:$('eve').value||null};
 if($('evr').value){body.evidence_id=+$('evr').value;body.reason='revision'}
 const r=await api(`/applications/${a}/evidence`,'POST',body);if(r)open_(a)}
async function evRead(id){const r=await api(`/evidence/${id}/extract`,'POST');if(!r)return;
 const f=r.figures.map(x=>`${low(x.indicator)}: ${x.value} ${x.unit}`).join('\n')||'none found';
 alert(`What the file says (candidates, nothing recorded)\n\nFigures:\n${f}\n\nExpiry dates mentioned: ${r.expiry_candidates.join(', ')||'none'}\nCredits it may support: ${r.suggested_credits.map(x=>x.credit).join(', ')||'none'}${r.scanned_hint?'\n\nThis looks like a scan; text cannot be read without OCR.':''}`)}
async function evstat(a,e,s){if(await api(`/evidence/${e}/status?status=${encodeURIComponent(s)}`,'POST'))open_(a)}
async function evfile(e){const r=await afetch('/evidence/'+e+'/file');if(!r.ok)return alert('This file is not available.');window.open(URL.createObjectURL(await r.blob()),'_blank')}
async function loadInv(a){const xs=await qapi(`/applications/${a}/invoices`);const el=$('invbox');if(!el||!xs||!xs.length)return;const staff=['admin','authority'].includes(window.role);
 el.innerHTML='<div class=cardhead><h4>Fees</h4></div>'+xs.map(x=>`<div class=card><b>${esc(x.number)}</b> ${chip(x.status=='paid'?'Active':x.status=='void'?'Withdrawn':'Submitted')} <small>${esc(x.status)}</small><br>${x.lines.map(l=>`<small style="display:block">${esc(l.description)}: ${l.amount.toLocaleString()}</small>`).join('')}
  <small>Tax ${x.tax.toLocaleString()}</small><br><b>${esc(x.currency)} ${x.total.toLocaleString()}</b>${x.payment_ref?`<br><small>paid · ref ${esc(x.payment_ref)}</small>`:''}<br>
  <button data-click="openPdf('/invoices/${x.id}/pdf')">PDF</button>${staff&&x.status=='issued'?` <button data-click="invPay(${x.id},${a})">Record payment</button>`:''}</div>`).join('')}
async function invPay(id,a){const r=askText('Payment reference (bank / UTR / receipt number)');if(await api(`/invoices/${id}/pay`,'POST',{reference:r}))open_(a)}
async function claim(a,cid){const c=CREDITS[cid];let path,max=c.max;
 if(c.paths&&c.paths.length){const typed=askText(`Compliance path for ${c.code}. Type ${c.paths.map(p=>`${p.code} (${p.name}, up to ${p.max_points} points)`).join(' or ')}`,1,c.path||'');
  const p=c.paths.find(x=>String(x.code).toLowerCase()==typed.toLowerCase());if(!p)stop(`"${typed}" is not one of the paths.`);path=p.code;max=p.max_points}
 const points=askNum(`Points to claim for ${c.code} (0 to ${max})`,c.claimed||max);if(points<0||points>max)stop(`Points must be between 0 and ${max}.`);
 if(await api(`/applications/${a}/claims`,'POST',{credit_id:cid,points,path}))open_(a)}
async function dec(a,c,d,p){const body={credit_id:c,decision:d,awarded_points:p};if(d=='Rejected')body.comment=askText(`Reason for rejecting ${CREDITS[c].code} (the applicant sees it)`);
 if(await api(`/applications/${a}/decisions`,'POST',body))open_(a)}
async function decLess(a,c){const x=CREDITS[c],points=askNum(`Points to award for ${x.code} (fewer than the ${x.claimed} claimed)`);if(points<0||points>=x.claimed)stop(`Award 0 or more, but fewer than ${x.claimed}.`);
 const comment=askText('Reason for awarding fewer points (the applicant sees it)');if(await api(`/applications/${a}/decisions`,'POST',{credit_id:c,decision:'Accepted',awarded_points:points,comment}))open_(a)}
async function act(a,x){const r=await api(`/applications/${a}/${x}`,'POST');if(!r)return;if(r.verify_url)alert(`Certificate ${r.certificate} (${r.rating}) issued.\nAnyone can check it at ${location.origin+r.verify_url}`);open_(a)}
// ---- calculators ----
const CALCS={eui:['annual_kwh','area_m2'],renewable_share:['renewable_kwh','total_kwh'],water_intensity:['annual_litres','area_m2'],
 water_reuse:['reused_litres','wastewater_litres'],waste_diversion:['reused_kg','recycled_kg','recovered_kg','total_kg'],green_cover:['green_m2','site_m2'],ventilation_rate:['people','floor_area_m2','design_airflow_ls'],daylight_factor:['window_area_m2','room_surface_area_m2']};
async function calc(){const pick=await buildingPicker(),W='owner,consultant,assessor,admin';
 $('out').innerHTML=`<h3>Calculators</h3>`+pick+`<div class=card data-r="${W}"><label for=ind>Indicator</label><select id=ind data-change="fields()">${Object.keys(CALCS).map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select>
 <div id=flds></div><label for=basis>Basis of the figures</label><select id=basis>${['design_estimate','measured','calculated','self_reported'].map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select>
 <label for=period>Period</label><input id=period placeholder="FY25"><br><button data-click="runCalc()">Calculate</button><div id=res></div></div>
 <div class=card data-r="${W}"><b>Energy savings vs baseline</b><label for=by>Baseline year</label><input id=by value=FY24 size=6><label for=ry>Reporting year</label><input id=ry value=FY25 size=6>
 <label for=bk>Baseline kWh</label><input id=bk type=number><label for=ak>Actual kWh</label><input id=ak type=number><br><button data-click="runSave()">Estimate savings</button><div id=sres></div></div>
 <div class=card><b>Carbon</b> <small>(emission factors are managed on the Carbon page)</small></div><div id=hist></div>`;
 fields();hist()}
function fields(){$('flds').innerHTML=CALCS[$('ind').value].map(f=>`<label for="f_${f}">${nice(f)}</label><input id="f_${f}" type=number step=any>`).join('')}
async function runCalc(){const names=CALCS[$('ind').value];if(!required(...names.map(f=>'f_'+f)))return;const inputs={};names.forEach(f=>inputs[f]=parseFloat($('f_'+f).value));
 const r=await api('/calculations','POST',{building_id:+bid,indicator:$('ind').value,inputs,basis:$('basis').value,period:$('period').value});
 if(r){$('res').innerHTML=`<p><b>${r.value.toFixed(2)} ${esc(r.unit)}</b> <span class=tag>${esc(nice(r.basis))}</span><br><small>${esc(r.method)}</small></p>`;hist()}}
async function runSave(){if(!required('by','ry','bk','ak'))return;const r=await api('/energy/savings','POST',{building_id:+bid,baseline_year:$('by').value,reporting_year:$('ry').value,baseline_kwh:+$('bk').value,actual_kwh:+$('ak').value});
 if(r)$('sres').innerHTML=`<p>Savings <b>${r.savings_kwh.toFixed(0)} kWh (${r.savings_pct.toFixed(1)}%)</b><br><small>${esc(r.status)}</small></p>`}
async function hist(){const h=await api(`/buildings/${bid}/calculations`)||[];
 $('hist').innerHTML='<h4>Stored results</h4>'+(h.map(r=>`<div class=card>${esc(nice(r.indicator))}: <b>${(+r.value).toFixed(2)} ${esc(r.unit)}</b> <span class=tag>${esc(nice(r.basis))}</span> <small>${esc(r.period)}</small></div>`).join('')||'<div class=card><small>Nothing calculated yet.</small></div>')}
// ---- map ----
const mx=lon=>(lon+180)/360,my=lat=>{const r=lat*Math.PI/180;return (1-Math.log(Math.tan(r)+1/Math.cos(r))/Math.PI)/2};
const HZC={low:'#4C9A6A',moderate:'#E0A526',high:'#D9622B',very_high:'#B3261E'};
function mapSvg(pts,rings,cfg,W,H){ // pts: [{lat,lon,color,label,id}], rings: [[lon,lat]...]
 const xs=[],ys=[];pts.forEach(p=>{xs.push(mx(p.lon));ys.push(my(p.lat))});rings.forEach(r=>r.forEach(q=>{xs.push(mx(q[0]));ys.push(my(q[1]))}));
 let x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);const pad=Math.max(x1-x0,y1-y0,rings.length?0.00001:0.0004)*0.25+(rings.length?0.000002:0.0002);x0-=pad;x1+=pad;y0-=pad;y1+=pad;
 const k=Math.min(W/(x1-x0),H/(y1-y0)),ox=(W-(x1-x0)*k)/2,oy=(H-(y1-y0)*k)/2,X=v=>ox+(v-x0)*k,Y=v=>oy+(v-y0)*k;
 let tiles='';if(cfg&&cfg.tile_url){const z=Math.max(1,Math.min(18,Math.floor(Math.log2(k/256)))),n=2**z;
  for(let tx=Math.floor(x0*n);tx<=Math.floor(x1*n);tx++)for(let ty=Math.floor(y0*n);ty<=Math.floor(y1*n);ty++){if(ty<0||ty>=n)continue;const u=cfg.tile_url.replace('{z}',z).replace('{x}',((tx%n)+n)%n).replace('{y}',ty);
   tiles+=`<image href="${esc(u)}" x="${X(tx/n)}" y="${Y(ty/n)}" width="${k/n+0.6}" height="${k/n+0.6}"/>`}}
 const poly=rings.map(r=>`<polygon points="${r.map(q=>X(mx(q[0])).toFixed(1)+','+Y(my(q[1])).toFixed(1)).join(' ')}" fill="#1F6B4A33" stroke="#1F6B4A" stroke-width="2"/>`).join('');
 const dots=pts.map(p=>`<g style="cursor:pointer" tabindex=0 role=button aria-label="${esc(p.label||'Building')}" data-click="mapPick(${p.id})"><circle cx="${X(mx(p.lon)).toFixed(1)}" cy="${Y(my(p.lat)).toFixed(1)}" r="${p.r||11}" fill="${p.color}" stroke="#fff" stroke-width="2.5"/><text x="${(X(mx(p.lon))+16).toFixed(1)}" y="${(Y(my(p.lat))+4).toFixed(1)}" font-size="15" font-weight="600" fill="#12362A" paint-order="stroke" stroke="#fff" stroke-width="3">${esc(p.label||'')}</text></g>`).join('');
 return `<svg role=group aria-label="Map" viewBox="0 0 ${W} ${H}" style="width:100%;border-radius:14px;background:#E9EFE7;border:1px solid var(--line)">${tiles}${poly}${dots}</svg>${cfg&&cfg.attribution?`<small>${esc(cfg.attribution)}</small>`:''}`}
let MAPD=null;
async function twin(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}const d=await api(`/buildings/${bid}/twin`);if(!d)return;
 const col={ok:'#2e8b57',alert:'#c0392b',stale:'#d4a017',no_data:'#9aa5a0'},lab={ok:'normal',alert:'out of range',stale:'no recent data',no_data:'no data'};
 const chipS=x=>`<span title="${esc(x.name)}${x.zone?' · '+esc(x.zone):''}${x.at?' · '+esc(x.at):''}" style="display:inline-block;margin:2px 4px 2px 0;padding:2px 8px;border-radius:99px;background:${col[x.state]};color:#fff;font-size:12px">${esc(x.kind)} ${x.value==null?'–':esc(x.value)+' '+esc(x.unit)}</span>`;
 $('out').innerHTML=`<h3>Live twin · ${esc(d.building)}</h3>`+pick+`<div class=card><b style="color:${col[d.health]}">${d.health=='ok'?'Everything normal':d.health=='alert'?'Needs attention':'No live data yet'}</b> <small>updated ${esc(d.generated)} UTC · ${esc(d.note)}</small></div>
 <div style="max-width:640px;margin:10px 0">${d.floors.map(f=>`<div style="border:2px solid ${col[f.state]};border-radius:6px;background:#fff;margin:-2px 0;padding:8px 12px;display:flex;justify-content:space-between;align-items:center;gap:10px"><div style="min-width:110px"><b>${esc(f.label)}</b><br><small>${f.area?f.area+' m²':''} ${esc(f.use||'')}</small></div><div style="flex:1">${f.sensors.map(chipS).join('')||'<small>no sensors on this floor</small>'}</div><small style="color:${col[f.state]}">${lab[f.state]}</small></div>`).join('')||'<div class=card><small>No floors or sensors yet. Add floors on the building profile and sensors on Air &amp; comfort.</small></div>'}</div>
 ${d.unplaced_sensors.length?`<div class=card><b>Not placed on a floor</b><br>${d.unplaced_sensors.map(chipS).join('')}</div>`:''}
 ${d.energy.length?`<div class=card><b>Energy, latest day</b>${d.energy.map(e=>`<div>${esc(e.meter)}: <b>${e.value} ${esc(e.unit)}</b> on ${esc(e.latest_day)} ${e.typical?`<small>(typical ${e.typical}; ${e.ratio}×)</small>`:'<small>(not enough history for a norm)</small>'} ${e.state=='alert'?'<span class=tag>high</span>':''}</div>`).join('')}</div>`:''}
 <div class=card><b>Open alerts</b> ${d.open_alerts.map(a=>`<div><small>${esc(a.raised)}</small> ${esc(a.message)}</div>`).join('')||'<small>none</small>'}<br><small>Open non-conformances: ${d.open_non_conformances}</small></div>`}
async function mapv(){const pick=await buildingPicker();const [cfg,pm,bm,lc]=await Promise.all([qapi('/map/config'),api('/portfolio/map'),api(`/buildings/${bid}/map`),qapi(`/buildings/${bid}/land-cover`)]);if(!pm)return;MAPD=pm;
 const colr=p=>!p.certificate?'#8A948E':p.certificate.status=='Active'?'#1F6B4A':'#D9622B';
 const pts=pm.points.map(p=>({...p,color:colr(p),label:p.name}));
 let site='';if(bm){const one=[{lat:bm.building.lat,lon:bm.building.lon,id:bm.building.id,color:'#1F6B4A',label:bm.building.name,r:7}].concat(bm.neighbours.map(n=>({lat:n.lat,lon:n.lon,id:n.id,color:'#8A948E',label:n.name,r:5})));
  site=`<div class=cardhead><h4>${esc(bm.building.name)} · site</h4><small>${bm.site_area_m2?bm.site_area_m2.toLocaleString()+' m² boundary':'no boundary drawn yet'}</small></div>
  <div class=card>${bm.building.lat==null?'<small>This building has no coordinates.</small>':mapSvg(bm.boundary?[one[0]]:one.slice(0,1),bm.boundary?[bm.boundary]:[],cfg,900,420)}
  <p>${Object.keys(bm.hazards).length?Object.entries(bm.hazards).map(([h,l])=>`<span class=chip style="background:${HZC[l]}22;color:#1f2b24;border:1px solid ${HZC[l]}">${esc(nice(h))}: ${esc(low(l))}</span>`).join(' '):'<small>No climate hazards assessed — see Climate.</small>'}</p></div>
  <details class=card data-r="owner,consultant" ${bm.boundary?'':'open'}><summary><b>${bm.boundary?'Replace':'Add'} site boundary</b></summary><label for=bnd_pts>One corner per line as latitude, longitude (at least three, in order around the site)</label><textarea id=bnd_pts rows=5 placeholder="12.97160, 77.59460"></textarea><button data-click="saveBoundary(${bm.building.id})">Save boundary</button></details>${landCard(bm.building.id,lc)}`}
 $('out').innerHTML=pick+`<div class=pagehead><div><h2>Map</h2><small>${esc(pm.scope)} · ${pm.points.length} placed${pm.unplaced.length?' · '+pm.unplaced.length+' without coordinates':''}</small></div></div>
 <div class=cols><section style="flex:2 1 560px"><div class=card>${pts.length?mapSvg(pts,[],cfg,900,520):'<small>No buildings with coordinates yet.</small>'}
 <p><span class=chip style="background:#1F6B4A22;color:#1F6B4A">● active certificate</span> <span class=chip style="background:#D9622B22;color:#D9622B">● lapsed or suspended</span> <span class=chip style="background:#8A948E22;color:#4A5A51">● not certified</span></p></div>${site}</section>
 <section style="flex:1 1 300px"><div class=cardhead><h4>Buildings</h4></div><div id=mapinfo class=card><small>Click a marker to see its details.</small></div></section></div>`}
const yr=y=>esc(String(y||'').replace('_','-'));
function lcShares(rec){const s=rec.summary,L=s.latest,ch=s.change,year=rec.theme=='district'?(rec.rows[0]||{}).year:L.year;
 const label=rec.theme=='district'?(year=='1112'?'2011-12':year=='0506'?'2005-06':yr(year)):yr(year);
 return `<p><b>${esc(rec.area)}</b> <small>${esc(rec.scale)}${label?' · '+label:''}</small></p>
 <table class=envt style="min-width:0"><thead><tr><th>Cover</th><th>Share</th>${ch?`<th>Change since ${yr(ch.from)}</th>`:''}</tr></thead><tbody>${Object.entries(L.shares).filter(([k,v])=>v>0||(ch&&ch.points[k])).map(([k,v])=>`<tr><td>${GRP[k]}</td><td><b>${v}%</b>${pbar(v,100)}</td>${ch?`<td>${ch.points[k]>0?'+':''}${ch.points[k]} points</td>`:''}</tr>`).join('')}</tbody></table>`}
function landCard(id,lc){if(!lc)return '';const ok=t=>lc.records.find(x=>x.status=='ok'&&t.includes(x.theme));
 const area=ok(['250k','50k']),point=ok(['point']),dist=ok(['district']);
 const may=['owner','consultant','assessor'].includes(window.role)&&!window.viewOnly;
 const form=!may?'<small>Owners, consultants and assessors can fetch land cover.</small>':lc.enabled?`<div class=lcform><div><label for=lc_theme>What to look up</label><select id=lc_theme data-change="lcToggle()">${Object.entries(lc.themes).map(([k,v])=>`<option value="${k}">${esc(v)}</option>`).join('')}</select></div>
 <div id=lc_area><label for=lc_radius>Area</label><select id=lc_radius><option value=1000>1 km around the building</option><option value=500>500 m around</option><option value=2000>2 km around</option><option value=5000>5 km around</option><option value=0>Inside the site boundary</option></select></div>
 <div id=lc_distbox hidden><label for=lc_dist>District</label><select id=lc_dist><option value="">Loading districts…</option></select></div>
 <div id=lc_yearbox hidden><label for=lc_year>Year</label><select id=lc_year><option value=1112>2011-12</option><option value=0506>2005-06</option></select></div>
 <div><label for=lc_token>Bhuvan access token</label><input id=lc_token type=password autocomplete=off placeholder="from the Bhuvan API page"></div></div>
 <p><small>Get a token at <a href="${esc(lc.token_page)}" target=_blank rel="noopener noreferrer">${esc(lc.token_page)}</a> (sign in, then Access Token). Area lookups and the two statistics lookups use different tokens. It is used once and not stored. The chosen location is sent to NRSC.</small></p>
 <button data-click="fetchLand(${id})">Get land cover</button>`:'<small>Bhuvan lookups are switched off on this server (BHUVAN_ENABLED=1 turns them on).</small>';
 const note=r=>`<p><small>${esc(r.note)}</small></p>`;
 return `<div class=cardhead><h4>Surrounding land cover</h4><small>Bhuvan, NRSC/ISRO</small></div>
 <div class=card>${area?lcShares(area)+'<p><small>Coarse mapping: it describes the surroundings, not the plot.</small></p>'+note(area):'<small>No surroundings result yet.</small>'}</div>
 ${point?`<div class=card><b>Class at the building's point</b>${point.summary.point.map(p=>`<div>${yr(p.year)}: <b>${esc(p.class)}</b></div>`).join('')}<p><small>One map cell at ${esc(point.scale)}; it is not a description of the plot.</small></p>${note(point)}</div>`:''}
 ${dist?`<div class=card>${lcShares(dist)}<p><small>District-wide context, not this site.</small></p>${note(dist)}</div>`:''}
 <div class=card>${form}</div>`}
async function lcToggle(){const t=$('lc_theme').value,isArea=t=='250k'||t=='50k';$('lc_area').hidden=!isArea;$('lc_distbox').hidden=$('lc_yearbox').hidden=t!='district';
 if(t!='district'||$('lc_dist').options.length>1)return;
 const list=await api('/bhuvan/districts');if(!list)return;const city=((MAPD&&MAPD.points.find(p=>p.id==bid))||{}).city||'';
 $('lc_dist').innerHTML='<option value="">Choose a district</option>'+list.map(d=>`<option value="${esc(d.code)}" ${d.name.toLowerCase()==city.toLowerCase()?'selected':''}>${esc(d.name)} (${esc(d.code)})</option>`).join('')}
async function fetchLand(id){const t=$('lc_theme').value,tok=$('lc_token').value.trim();
 if(t=='district'&&!required('lc_dist'))return;
 const r=await api(`/buildings/${id}/land-cover`,'POST',{theme:t,radius_m:+$('lc_radius').value,year:t=='district'?$('lc_year').value:'all',distcode:t=='district'?$('lc_dist').value:null,token:tok||null});
 if(r){if(r.status=='no data')alert('Bhuvan returned no data for this.');mapv()}}
const canEditSite=()=>['owner','consultant'].includes(window.role)&&!window.viewOnly;
async function saveBoundary(id){clearErrs();const lines=$('bnd_pts').value.split('\n').map(l=>l.trim()).filter(Boolean),ring=[];
 if(lines.length<3)return fieldErr('bnd_pts','Give at least three corners, one per line.');
 for(const l of lines){const p=l.split(/[,\s]+/).map(num);if(p.length!==2||p.some(v=>v===null))return fieldErr('bnd_pts','Each line needs a latitude and a longitude, as two plain numbers: '+l);ring.push([p[1],p[0]])}
 const r=await api(`/buildings/${id}/boundary`,'POST',{ring});if(r){alert('Boundary saved: '+r.area_m2.toLocaleString()+' m²'+(r.warnings.length?'. Note: '+r.warnings.join('; '):''));mapv()}}
function mapPick(id){const p=MAPD.points.find(x=>x.id==id);if(!p)return;bid=id;
 $('mapinfo').innerHTML=`<b>${esc(p.name)}</b><br><small>${esc(p.code)} · ${esc(p.category)} · ${esc(nice(p.stage))}${p.city?' · '+esc(p.city):''}</small>
 <p>${p.certificate?`<span class=chip style="background:#E3F3EA;color:#14492F">${esc(p.certificate.rating)} · ${esc(p.certificate.status)}</span>`:'<small>No certificate</small>'} ${p.application_status?chip(p.application_status):''}</p>
 <p><small>Energy use intensity: ${p.eui??'not recorded'} · open NCs: ${p.open_non_conformances}${p.highest_hazard?' · top hazard: '+esc(low(p.highest_hazard.hazard))+' ('+esc(low(p.highest_hazard.level))+')':''}</small></p><button data-click="mapv()">Show site</button> <button data-click="bprofile(${p.id})">Open building</button>`}
// ---- recommendations ----
function fcCard(f){if(!f||!f.ok)return f&&f.reason?`<div class=card><b>Forecast</b><br><small>${esc(f.reason)}</small></div>`:'';
 const mx=Math.max(...f.history.map(x=>x.value),...f.months.map(x=>x.high||x.value||0),1);
 return `<div class=card><b>Next ${f.months.length} months of ${esc(f.kind)}</b> <span class=tag>${esc(f.confidence)} confidence</span><br><small>${esc(f.method)}${f.typical_error_pct!=null?` · typical miss ${f.typical_error_pct}%`:''}</small>
 <div style="display:flex;align-items:flex-end;gap:3px;height:90px;margin:8px 0">${f.history.slice(-12).map(x=>`<div title="${esc(x.month)}: ${x.value}" style="flex:1;background:#8aa;height:${Math.round(x.value/mx*100)}%"></div>`).join('')}<div style="width:8px"></div>${f.months.map(x=>x.value==null?'<div style="flex:1"></div>':`<div title="${esc(x.month)}: ${x.value}${x.low?` (${x.low}-${x.high})`:''}" style="flex:1;background:#2d7;height:${Math.round(x.value/mx*100)}%"></div>`).join('')}</div>
 <small>Grey: recent months. Green: forecast. Total next ${f.months.length} months: <b>${f.next_total?.toLocaleString()} ${esc(f.unit)}</b>.</small></div>`}
function wxCard(w){const r=w&&w.result;if(!r)return'';if(!r.ok)return`<div class=card><b>Weather-normalised use</b><br><small>${esc(r.reason)}</small></div>`;
 return `<div class=card><b>Weather-normalised ${esc(w.kind)} use</b><br>Actual: <b>${r.actual_annual.toLocaleString()} ${esc(w.unit)}/yr</b> · typical weather year: <b>${r.typical_year.toLocaleString()} ${esc(w.unit)}</b>${r.typical_per_m2?` (${r.typical_per_m2} per m²)`:''}<br><small>Weather explains ${esc(r.weather_explains)} the monthly pattern (R² ${r.r2}); fixed base load is ${Math.round((r.baseload_share||0)*100)}% of the year. Model: ${esc(r.model)} on ${r.months_used} months. Weather: Open-Meteo.</small></div>`}
async function rec(){const pick=await buildingPicker();const rate=window.recRate||'';const d=await api(`/buildings/${bid}/recommendations${rate?'?rate='+rate:''}`);if(!d)return;const bm=await qapi(`/buildings/${bid}/benchmark`);const wx=await qapi(`/buildings/${bid}/weather-normalised`);const fc=await qapi(`/buildings/${bid}/forecast?horizon=6`);const ast=await qapi('/assistant/status');
 $('out').innerHTML=pick+`<div class=pagehead><div><h2>How to improve</h2><small>${esc(d.building.name)}${d.next_level?' · next level: '+esc(d.next_level.name||JSON.stringify(d.next_level)):''}</small></div></div>
 <div class=cols><section><div class=cardhead><h4>Credits that could add points</h4></div><div class="card" flush>${d.credit_opportunities.map(c=>`<div class=erow style="padding:12px 18px;border-top:1px solid #EFEBE0;justify-content:space-between"><div><b>${esc(c.credit)}</b> ${esc(c.name)}<br><small>${esc(c.category)} · evidence ${esc(c.evidence_state)}</small></div><div style="text-align:right"><b>+${c.points_available}</b><br><small>${esc(c.effort)} effort</small></div></div>`).join('')||'<div style="padding:18px"><small>No open credits (or no application yet).</small></div>'}</div></section>
 <section><div class=cardhead><h4>Measures from the catalogue</h4><small>Energy price <input style="width:70px" id=rrate value="${d.energy_rate??''}" data-change="setRecRate(this)">${d.energy_rate_source?' ('+esc(d.energy_rate_source)+')':''}</small></div>
 ${d.measures.map(m=>`<div class=card><b>${esc(m.name)}</b> <span class=chip style="background:#E3F3EA;color:#14492F">${esc(nice(m.domain))}</span><br><small>${esc(nice(m.indicator))} now ${m.current} ${esc(m.unit)} (${esc(low(m.current_basis))}) → ${esc(m.expected_change)}</small>
  <p>${m.capex_estimate!=null?'Cost about <b>'+m.capex_estimate.toLocaleString()+'</b>':''} ${m.annual_saving_money!=null?' · saves <b>'+m.annual_saving_money.toLocaleString()+'</b>/yr':''} ${m.simple_payback_years!=null?' · payback <b>'+m.simple_payback_years+' yr</b>':''}</p><small>Source: ${esc(m.source)}</small></div>`).join('')||'<div class=card><small>No matching measures. Measures need recorded results (Calculators/Meters) and a catalogue entry from an administrator.</small></div>'}
 ${window.role=='admin'?`<details class=card><summary><b>Add catalogue measure</b></summary><label>Name</label><input id=mn><label>Indicator</label><select id=mi>${['eui','water_intensity','operational_carbon','waste_diversion'].map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select><label>Typical saving %</label><input id=ms type=number><label>Cost per m² (optional)</label><input id=mc type=number><label>Source (required)</label><input id=mso><br><button data-click="mAdd()">Add</button></details>`:''}</section></div>
 ${bm?`<div class=cardhead><h4>How you compare</h4><small>${esc(bm.peer_group)}</small></div><div class=card>${Object.entries(bm.indicators).map(([k,v])=>v.available?`<div style="margin-bottom:10px"><b>${esc(nice(k))}</b> ${v.value} ${esc(v.unit)} <small>· peers: median ${v.median}, middle half ${v.p25}–${v.p75} (${v.peers} buildings)</small>${pbar(v.better_than_pct,100)}<small>better than ${v.better_than_pct}% of peers</small></div>`:`<div style="margin-bottom:6px"><b>${esc(nice(k))}</b> ${v.value} ${esc(v.unit)} <small>· ${esc(v.note)}</small></div>`).join('')||'<small>Record results to compare.</small>'}</div>`:''}
${ast&&ast.enabled&&['owner','consultant','admin','assessor','facility_manager'].includes(window.role)?`<div class=cardhead><h4>Ask the assistant</h4><small>model ${esc(ast.model)}</small></div><div class=card><input id=aq placeholder="e.g. What is the quickest way to reach the next level?" style="width:75%"> <button data-click="askAI()">Ask</button><div id=aans></div><small>${esc(ast.privacy)}</small></div>`:''}
 ${d.notes.map(n=>`<small style="display:block">${esc(n)}</small>`).join('')}${wxCard(wx)}${fcCard(fc)}`}
async function askAI(){if(!required('aq'))return;$('aans').innerHTML='<small>Thinking…</small>';const r=await api(`/buildings/${bid}/assistant`,'POST',{question:$('aq').value});$('aans').innerHTML=r?`<p style="white-space:pre-wrap">${esc(r.answer)}</p><small>${esc(r.note)}</small>`:'<small>The assistant could not answer.</small>'}
async function mAdd(){if(!required('mn','ms','mso'))return;if(await api('/measures','POST',{name:$('mn').value,indicator:$('mi').value,saving_pct:+$('ms').value,capex_per_m2:$('mc').value?+$('mc').value:null,source:$('mso').value}))rec()}
// ---- green finance and marketplace ----
async function fin(){const pick=await buildingPicker();const d=await api(`/buildings/${bid}/finance-readiness`);if(!d)return;
 $('out').innerHTML=pick+`<div class=pagehead><div><h2>Green finance readiness</h2><small>${esc(d.building.name)}${d.certificate?' · '+esc(d.certificate.rating)+' ('+esc(d.certificate.status)+')':' · no certificate yet'}</small></div></div>
 ${d.programmes.map(p=>`<div class=card><b>${esc(p.programme)}</b> <small>${esc(p.provider)}</small> <span class=chip style="background:${p.eligible?'#E3F3EA':'#FFF0D4'};color:${p.eligible?'#14492F':'#7A4B00'}">${p.eligible?'meets all criteria':p.met+' of '+p.total+' met'}</span>
  ${p.criteria.map(c=>`<div class=todo style="margin-top:6px"><span>${c.met?'✓':'✗'} ${esc(c.criterion)}</span><br><small>${esc(c.actual)}</small></div>`).join('')}</div>`).join('')||'<div class=card><small>No finance programmes are set up. An administrator adds a lender\'s criteria here.</small></div>'}
 ${window.role=='admin'?`<details class=card><summary><b>Add programme</b></summary><label>Name</label><input id=fpn><label>Provider</label><input id=fpp><label>Criteria (JSON list)</label><textarea id=fpc rows=5 style="width:95%">[{"kind":"certificate","ratings":["Gold","Platinum"]},{"kind":"indicator","indicator":"eui","op":"<=","value":150,"min_basis":"calculated"},{"kind":"climate","max_level":"high"}]</textarea><br><button data-click="fpAdd()">Add</button></details>`:''}<small>${esc(d.note)}</small>`}
async function fpAdd(){if(!required('fpn','fpp'))return;let cr;try{cr=JSON.parse($('fpc').value)}catch(e){return alert('Criteria is not valid JSON')}if(await api('/finance-programmes','POST',{name:$('fpn').value,provider:$('fpp').value,criteria:cr}))fin()}
async function mkt(){const q=window.mq||'',k=window.mk||'';const ls=await api(`/listings?${k?'kind='+k+'&':''}${q?'q='+encodeURIComponent(q)+'&':''}`);if(!ls)return;const mine=await qapi('/listings?mine=true')||[];const w=['owner','consultant','admin'].includes(window.role),buyer=['owner','consultant'].includes(window.role);
 $('out').innerHTML=`<div class=pagehead><div><h2>Marketplace</h2><small>Consultants, products and services from organisations on the platform</small></div></div>
 <div class=card><input id=mqi placeholder="Search" value="${esc(q)}" data-change="setMq(this)"> <select data-change="setMk(this)"><option value="">All</option>${['consultant','product','service'].map(x=>`<option ${x==k?'selected':''}>${x}</option>`).join('')}</select></div>
 ${ls.map(x=>`<div class=card><b>${esc(x.title)}</b> <span class=chip style="background:#E3F3EA;color:#14492F">${esc(x.kind)}</span> <small>${esc(x.organisation||'')}${x.region?' · '+esc(x.region):''}</small><p>${esc(x.description)}</p>${x.tags.map(t=>`<span class=tag>${esc(t)}</span>`).join(' ')}
  <p><small>${esc(x.contact_email)}</small> ${buyer&&!mine.find(m=>m.id==x.id)?`<button data-click="enq(${x.id})">Send enquiry</button>`:''}</p></div>`).join('')||'<div class=card><small>Nothing listed yet.</small></div>'}
 ${w?`<h3>Your listings</h3>${mine.map(x=>`<div class=card><b>${esc(x.title)}</b> ${x.active?'':'(hidden)'} <button data-click="lsAct(${x.id},${!x.active})">${x.active?'Hide':'Show'}</button> <button data-click="lsEnq(${x.id})">Enquiries</button></div>`).join('')||'<small>None yet.</small>'}
 <details class=card><summary><b>New listing</b></summary><label>Type</label><select id=lk><option>consultant<option>product<option>service</select><label>Title</label><input id=lt><label>Description</label><textarea id=ld rows=3 style="width:95%"></textarea><label>Tags (comma separated)</label><input id=lg><label>Region</label><input id=lr><label>Contact e-mail</label><input id=le><br><button data-click="lsAdd()">Publish</button></details>`:''}`}
async function lsAdd(){if(!required('lt','ld','le'))return;if(await api('/listings','POST',{kind:$('lk').value,title:$('lt').value,description:$('ld').value,tags:$('lg').value.split(',').map(x=>x.trim()).filter(Boolean),region:$('lr').value||null,contact_email:$('le').value}))mkt()}
async function lsAct(id,v){await api(`/listings/${id}/active?active=${v}`,'PUT');mkt()}
async function enq(id){const message=askText('Your message to the organisation (at least 10 characters)',10);if(await api(`/listings/${id}/enquiries`,'POST',{message}))alert('Enquiry sent')}
async function lsEnq(id){const r=await api(`/listings/${id}/enquiries`);if(r)alert(r.map(e=>e.from+': '+e.message).join('\n\n')||'No enquiries yet')}
// ---- construction ----
let MILES={};
const CSTATE={planned:'#ECE9DF|#4A5A51',"in progress":'#DDEAF8|#12406E',delayed:'#FDECEA|#8A1C12',done:'#E3F3EA|#14492F',"done late":'#FFF0D4|#7A4B00',overdue:'#FDECEA|#8A1C12',scheduled:'#ECE9DF|#4A5A51'};
const cchip=k=>{const [bg,fg]=(CSTATE[k]||CSTATE.planned).split('|');return `<span class=chip style="background:${bg};color:${fg}">${esc(k)}</span>`};
async function con(){const pick=await buildingPicker();const d=await api(`/buildings/${bid}/construction`);if(!d)return;const w=CONSTR.split(',').includes(window.role)&&!window.viewOnly,sched=w||window.role=='assessor';
 const ck=d.checklist;MILES={};d.milestones.forEach(m=>MILES[m.id]=m);
 $('out').innerHTML=pick+`<div class=pagehead><div><h2>Construction progress</h2><small>${esc(d.building.name)} · stage: ${esc(low(d.stage))}</small></div></div>
 <div class=kpis><div class=kpi><small style="display:block">Overall progress</small><b style="display:block;font-size:30px;margin:6px 0">${d.overall_percent}%</b>${pbar(d.overall_percent,100)}</div><div class=kpi><small style="display:block">Milestones</small><b style="display:block;font-size:30px;margin:6px 0">${d.count}</b><small>${d.done} done</small></div>
 <div class=kpi><small style="display:block">Delayed</small><b style="display:block;font-size:30px;margin:6px 0">${d.delayed}</b><small>${d.flags.length?esc(d.flags[0]):'on track'}</small></div><div class=kpi><small style="display:block">Open non-conformances</small><b style="display:block;font-size:30px;margin:6px 0">${d.open_non_conformances}</b></div></div>
 <div class=cols><section><div class=cardhead><h4>Milestones</h4></div><div class=card flush>${d.milestones.map(m=>`<div class=erow style="padding:14px 18px;border-top:1px solid #EFEBE0;justify-content:space-between;align-items:center"><div style="flex:1"><b>${esc(m.name)}</b> ${cchip(m.state)}<br><small>${esc(nice(m.phase))} · planned ${esc(m.planned_date)}${m.actual_date?' · done '+esc(m.actual_date):''}</small>${pbar(m.percent,100)}</div>
  ${w?`<div><input type=number min=0 max=100 value=${m.percent} style="width:70px" aria-label="Percent complete: ${esc(m.name)}" data-change="msPct(${m.id},this.value)"> %</div>`:''}</div>`).join('')||'<div style="padding:18px"><small>No milestones yet.</small></div>'}</div>
  ${w?`<details class=card><summary><b>Add milestone</b></summary><label>Name</label><input id=msn><label>Phase</label><select id=msp>${['pre_design','design','construction','commissioning','handover'].map(k=>`<option value=${k} ${k=='construction'?'selected':''}>${nice(k)}</option>`).join('')}</select><label>Planned date</label><input id=msd type=date><br><button data-click="msAdd()">Add</button></details>`:''}
  <div class=cardhead><h4>Inspection schedule</h4></div><div class=card>${d.inspections.map(x=>`<div class=todo style="display:flex;justify-content:space-between;gap:8px;margin-bottom:8px"><span><b>${esc(x.title)}</b> <small>due ${esc(x.due)}${x.assignee?' · '+esc(x.assignee):''}</small> ${cchip(x.overdue?'overdue':x.status=='done'?'done':'scheduled')}</span>${x.status=='scheduled'&&sched?`<button data-click="schedSet(${x.id},'done')">Mark done</button>`:''}</div>`).join('')||'<small>Nothing scheduled.</small>'}
  ${sched?`<details><summary>Schedule an inspection</summary><label>Title</label><input id=sct><label>Due</label><input id=scd type=date><label>Assignee (email)</label><input id=sca><br><button data-click="schedAdd()">Schedule</button></details>`:''}</div></section>
 <section><div class=cardhead><h4>${esc(nice(ck.stage))} checklist</h4><small>${ck.required_done}/${ck.required_total} required done</small></div><div class=card>${ck.items.map(i=>`<label class=todo style="display:flex;gap:8px;align-items:flex-start"><input type=checkbox ${i.done?'checked':''} ${w?'':'disabled'} data-change="tick('${ck.stage}','${i.code}',this.checked)"><span>${esc(i.text)}${i.required?' <small>(required)</small>':''}<br><small>${i.done?'by '+esc(i.done_by||''):''}</small></span></label>`).join('')}
  ${['owner','consultant','admin'].includes(window.role)?`<details><summary>Add item</summary><input id=cki placeholder="Checklist item" style="width:90%"><br><label><input type=checkbox id=ckr style="width:auto"> required</label> <button data-click="ckAdd('${ck.stage}')">Add</button></details>`:''}
  <p>${ck.ready?cchip('done').replace('>done<','>Ready to move on<'):cchip('done late').replace('>done late<','>Required items outstanding<')}</p></div></section></div>`}
async function msAdd(){if(!required('msn','msd'))return;const r=await api(`/buildings/${bid}/milestones`,'POST',{name:$('msn').value,phase:$('msp').value,planned_date:$('msd').value,percent:0});if(r)con()}
async function msPct(id,v){const m=MILES[id];if(!m)return;const p=num(v);if(p===null||p<0||p>100){alert('Type a percentage from 0 to 100. Nothing was changed.');return con()}
 await api(`/milestones/${id}`,'PUT',{name:m.name,phase:m.phase,planned_date:m.planned_date,percent:p,actual_date:p>=100?new Date().toISOString().slice(0,10):null});con()}
async function tick(st,code,v){await api(`/buildings/${bid}/checklist/${st}/${code}`,'PUT',{done:v});con()}
async function ckAdd(st){if(!required('cki'))return;const r=await api(`/buildings/${bid}/checklist/${st}`,'POST',{text:$('cki').value,required:$('ckr').checked});if(r)con()}
async function schedAdd(){if(!required('sct','scd'))return;const r=await api(`/buildings/${bid}/inspection-schedule`,'POST',{title:$('sct').value,due:$('scd').value,assignee:$('sca').value||null});if(r)con()}
async function schedSet(id,s){await api(`/inspection-schedule/${id}`,'PUT',{status:s});con()}
// ---- inspections ----
async function insp(){const pick=await buildingPicker();const ncs=await api(`/buildings/${bid}/non-conformances`)||[];
 $('out').innerHTML=`<h3>Inspections</h3>`+pick+`<div class=card data-r="assessor,consultant,owner,contractor"><b>New site inspection</b><label for=ik>Checklist (optional)</label><select id=ik data-change="ikChange()"><option value="">Free-form, no checklist</option>${['site_general','materials','waste','commissioning'].map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select><div id=ichk></div><label for=notes>Notes</label><textarea id=notes rows=3 style="width:95%"></textarea>
 <label for=photo>Photo (JPEG/PNG/WebP/PDF)</label><input id=photo type=file accept="image/*,application/pdf" capture="environment"><br><button data-click="gps()">Use my GPS</button> <input id=lat placeholder=Latitude inputmode=decimal size=11> <input id=lon placeholder=Longitude inputmode=decimal size=11> <small id=gpsmsg role=status></small>
 <br><button data-click="saveInsp()">Submit inspection</button><div id=ires></div></div>
 <div class=card data-r="assessor"><b>Raise non-conformance</b><label for=nci>Inspection number</label><input id=nci type=number><label for=ncc>Credit code</label><input id=ncc>
 <label for=ncd>Description</label><input id=ncd style="width:95%"><label for=ncr>Responsible person</label><input id=ncr><label for=ncdue>Due date</label><input id=ncdue type=date><br><button data-click="saveNC()">Open NC</button></div>
 <h4>Non-conformances</h4>`+(ncs.map(n=>`<div class=card><b>${esc(n.code)}</b> ${esc(n.credit)} <span class=tag>${esc(n.status)}</span> <small>due ${esc(n.due)}</small></div>`).join('')||'<div class=card><small>None recorded.</small></div>')}
let ITPL=null;
async function ikChange(){const k=$('ik').value;if(!k){$('ichk').innerHTML='';return}if(!ITPL)ITPL=(await api('/inspection-templates')||{}).templates||{};
 $('ichk').innerHTML=(ITPL[k]||[]).map((it,i)=>`<div class=irow><label for=ir${i}>${esc(it)}</label><select class=ir id=ir${i} data-i="${esc(it)}"><option value="">Choose…</option><option value=pass>Pass</option><option value=fail>Fail</option><option value=na>Not applicable</option></select> <input class=in id=in${i} aria-label="Note for: ${esc(it)}" placeholder="Note (needed for a fail)" style="width:60%"></div>`).join('')}
function gps(){const m=$('gpsmsg');m.textContent='Finding your position…';navigator.geolocation.getCurrentPosition(p=>{$('lat').value=p.coords.latitude.toFixed(6);$('lon').value=p.coords.longitude.toFixed(6);m.textContent='Position filled in.'},()=>{m.textContent='Your position is not available here. Type the latitude and longitude of the site instead.'},{timeout:10000})}
async function saveInsp(){clearErrs();const k=$('ik').value,sel=[...document.querySelectorAll('.ir')];let first=null;const bad=(id,msg)=>{fieldErr(id,msg);first=first||id};
 if(k&&!sel.length)return;sel.forEach((s,i)=>{if(!s.value)bad(s.id,'Choose a result for this item.');else if(s.value=='fail'&&$('in'+i).value.trim().length<3)bad('in'+i,'Say what failed.')});
 const lat=num($('lat').value),lon=num($('lon').value);
 if(lat===null||Math.abs(lat)>90)bad('lat','Where was the inspection? Use my GPS, or type the latitude.');if(lon===null||Math.abs(lon)>180)bad('lon','Type the longitude.');
 if(first){$(first).focus();return}
 const cl=k?sel.map((s,i)=>({item:s.dataset.i,result:s.value,note:$('in'+i).value.trim()||null})):null;
 const r=await api('/inspections','POST',{building_id:+bid,notes:$('notes').value,lat,lon,kind:k||null,checklist:cl});if(!r)return;let msg=`Inspection #${r.id} saved.${r.failed_items?' '+r.failed_items+' item(s) failed.':''}`;const f=$('photo').files[0];
 if(f){const a=await api('/attachments','POST',{building_id:+bid,entity:'inspection:'+r.id,filename:f.name,content_base64:await b64of(f)});
  msg+=a?` Photo stored (${a.mime}, ${a.size} bytes).`:' Photo upload failed.'}
 $('ires').innerHTML=`<p role=status>${esc(msg)}</p>`}
async function saveNC(){if(!required('nci','ncc','ncd','ncr','ncdue'))return;const r=await api('/non-conformances','POST',{inspection_id:+$('nci').value,credit_code:$('ncc').value.trim(),description:$('ncd').value,responsible:$('ncr').value,due:$('ncdue').value});if(r){alert(r.code+' opened');insp()}}
// ---- climate ----
const HZ=['flood','heat','cyclone','coastal','landslide','water_stress','air_quality','biodiversity'];
async function resBox(){const r=await qapi(`/buildings/${bid}/resilience`);if(!r)return '';const w=['owner','consultant','admin','assessor'].includes(window.role)&&!window.viewOnly;const rk=await riskBox(w);
 const band={low:'#E3F3EA|#14492F',moderate:'#FFF0D4|#7A4B00',high:'#FDECEA|#8A1C12','very high':'#FDECEA|#8A1C12'}[r.risk_band]||'#ECE9DF|#4A5A51',[bg,fg]=band.split('|');
 return `<h3>Climate risk and adaptation</h3><div class=card><b style="font-size:26px">${r.risk_score==null?'–':r.risk_score}</b> <span class=chip style="background:${bg};color:${fg}">${esc(nice(r.risk_band||'not assessed'))}</span> <small>${r.hazards_assessed}/${r.hazards_total} hazards assessed${r.resilience_pct!=null?' · '+r.resilience_pct+'% of high risks being addressed':''}</small>
  ${r.flags.map(f=>`<small style="display:block;color:#7A4B00">${esc(f)}</small>`).join('')}<small style="display:block">${esc(r.method)}</small></div>
  ${rk}
  ${r.actions.map(x=>`<div class=card><b>${esc(nice(x.hazard))}</b>: ${esc(x.action)} <small>${esc(nice(x.status))}${x.due?' · due '+esc(x.due):''}${x.cost!=null?' · cost '+x.cost.toLocaleString():''}${x.owner?' · '+esc(x.owner):''}</small>
   ${w?`<select aria-label="Status of: ${esc(x.action)}" data-change="actSet(${x.id},this.value)">${['planned','in_progress','done','dropped'].map(s=>`<option value=${s} ${s==x.status?'selected':''}>${nice(s)}</option>`).join('')}</select>`:''}</div>`).join('')}
  ${w?`<details class=card><summary><b>Add adaptation action</b></summary><label>Hazard</label><select id=ah>${HZ.map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select><label>Action</label><input id=aa style="width:90%"><label>Owner</label><input id=ao><label>Due</label><input id=ad type=date><label>Cost</label><input id=ac type=number><label>Declared likelihood reduction when done (0-2 levels)</label><input id=ar type=number min=0 max=2><br><button data-click="actAdd()">Add</button></details>`:''}`}
async function actAdd(){if(!required('aa'))return;if(await api(`/buildings/${bid}/adaptation-actions`,'POST',{hazard:$('ah').value,action:$('aa').value,owner:$('ao').value||null,due:$('ad').value||null,cost:$('ac').value?+$('ac').value:null,reduction_steps:$('ar').value!==''?+$('ar').value:null}))clim()}
const BANDC={low:'#E3F7EE|#0a6a4d',moderate:'#FFF0D4|#7A4B00',high:'#FFD9B0|#7a3a00',very_high:'#FBC4C4|#8A1C12'};
function bchip(b){const [bg,fg]=(BANDC[b]||'#ECE9DF|#4A5A51').split('|');return `<span class=chip style="background:${bg};color:${fg}">${esc(b?b.replace('_',' '):'n/a')}</span>`}
async function riskBox(w){const r=await qapi(`/buildings/${bid}/climate-risk`);if(!r)return '';
 const rows=Object.entries(r.hazards).map(([h,x])=>x.state=='no_data'?`<tr><td data-label="Hazard">${esc(nice(h))}</td><td colspan=5 data-label="Result"><small>no data - not scored (not a low-risk result)</small></td></tr>`:
  `<tr><td data-label="Hazard">${esc(nice(h))}</td><td data-label="Likelihood">${x.likelihood}</td><td data-label="Consequence">${w?`<select aria-label="Consequence of ${esc(low(h))}" data-change="riskSet('${h}',this.value)"><option value="">-</option>${[1,2,3,4].map(n=>`<option ${n==x.consequence?'selected':''}>${n}</option>`).join('')}</select>`:(x.consequence||'-')}</td><td data-label="Inherent">${x.state=='scored'?bchip(x.inherent_band)+' '+x.inherent_score:'<small>needs consequence</small>'}</td><td data-label="Controls">${x.state=='scored'?x.controls_steps:''}</td><td data-label="Residual">${x.state=='scored'?bchip(x.residual_band)+' '+x.residual_score:''}</td></tr>`).join('');
 return `<div class=card><div class=cardhead><h4>Risk matrix (likelihood x consequence)</h4><span>Overall: ${bchip(r.overall_band)} ${r.driving_hazard?'<small>driven by '+esc(low(r.driving_hazard))+'</small>':''}</span></div><table class=cardrows style="width:100%"><tr><th align=left>Hazard</th><th>Likelihood</th><th>Consequence</th><th>Inherent</th><th>Controls</th><th>Residual</th></tr>${rows}</table><details><summary><small>Assumptions</small></summary>${r.assumptions.map(a=>`<small style="display:block">${esc(a)}</small>`).join('')}</details></div>`}
async function riskSet(h,v){if(!v)return;const why=prompt('Reason for this consequence rating (at least 10 characters)');if(why===null)return clim();if(why.trim().length<10){alert('Please write at least 10 characters. Nothing was recorded.');return clim()}await api(`/buildings/${bid}/risk-inputs/${h}`,'PUT',{consequence:+v,rationale:why.trim()});clim()}
async function actSet(id,s){await api('/adaptation-actions/'+id,'PUT',{status:s});clim()}

async function hzScreen(){const r=await api('/buildings/'+bid+'/hazard-screen');if(!r)return;
 $('hzr').innerHTML=Object.entries(r.hazards).map(([h,x])=>x.status=='no data'?`<div><b>${esc(nice(h))}</b>: <i>no data</i> <small>(not a low-risk result)</small></div>`:`<div><b>${esc(nice(h))}</b>: ${esc(x.highest_level?low(x.highest_level):'outside every polygon')}${x.layers.map(l=>`<br><small>${esc(l.layer)} (${esc(l.provider)}, ${esc(l.data_year||'?')}): point ${esc(l.point_level?low(l.point_level):'none')}${l.share_by_level?', footprint: '+esc(Object.entries(l.share_by_level).map(([k,v])=>low(k)+' '+v+'%').join(', ')||'none'):''}</small>`).join('')}</div>`).join('')+`<small>${esc(r.disclaimer)}</small>`}
async function lyrList(){const ls=await api('/geo-layers')||[];for(let i=0;i<40&&!$('lyr');i++)await new Promise(r=>setTimeout(r,100));if(!$('lyr'))return;$('lyr').innerHTML='<b>Hazard layers</b> <small>(admin)</small>'+(ls.map(l=>`<div><small>#${l.id} ${esc(nice(l.hazard))} · ${esc(l.name)} · ${esc(l.provider)} · ${l.feature_count} features · <b>${esc(l.status)}</b></small>${l.status=='draft'?` <button data-click="lyrSt(${l.id},'approved')">Approve</button>`:''}${l.status=='approved'?` <button data-click="lyrSt(${l.id},'retired')">Retire</button>`:''}</div>`).join('')||'<small>none</small>')+`<details><summary>Upload layer</summary><select id=lh aria-label="Hazard of the layer">${HZ.map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select><input id=ln placeholder="name"><input id=lp placeholder="provider"><input id=lu placeholder="https source URL"><input id=ll placeholder="licence"><input id=ly type=number placeholder="data year" size=6> <label><input type=checkbox id=lt> licence checked for this use</label><br><textarea id=lg rows=4 style="width:100%" placeholder="GeoJSON FeatureCollection, properties.level = low|moderate|high|very_high"></textarea><button data-click="lyrUp()">Save as draft</button></details>`}
async function lyrUp(){if(!required('ln','lp','lg'))return;let g;try{g=JSON.parse($('lg').value)}catch(e){alert('GeoJSON is not valid JSON');return}const v=x=>$(x).value||null;if(await api('/geo-layers','POST',{name:$('ln').value,hazard:$('lh').value,provider:$('lp').value,source_url:v('lu'),licence:v('ll'),data_year:$('ly').value?+$('ly').value:null,terms_verified:$('lt').checked,geojson:g}))lyrList()}
async function lyrSt(id,s){const note=s=='retired'?askText('Reason for retiring (required)'):'';if(await api('/geo-layers/'+id+'/status','PUT',{status:s,note}))lyrList()}
async function clim(){const pick=await buildingPicker();const p=await api(`/buildings/${bid}/climate-profile`);if(!p)return;setTimeout(()=>{if(window.role=='admin')lyrList()},0);
 $('out').innerHTML=`<h3>Climate profile</h3>`+pick+`<p><small>Site area: ${p.site_area_m2==null?'not recorded (draw the boundary on the Map page)':p.site_area_m2.toLocaleString()+' m²'}</small></p>`
 +HZ.map(h=>{const x=p.hazards[h];return `<div class="card ${x.highest_level||'warn'}"><b>${esc(nice(h))}</b> <span class=tag>${esc(low(x.status))}</span>`
  +x.indicators.map(i=>`<br><small>${esc(nice(i.level))} · <b>${esc(low(i.evidence_type))}</b> · ${esc(i.source)} (${esc(i.source_date)})</small>`).join('')+'</div>'}).join('')
 +'<div id=hzs class=card><b>Hazard screening</b> <small>from approved data layers; screening only</small> <button data-click="hzScreen()">Screen this building</button><div id=hzr></div></div>'
 +(window.role=='admin'?'<div id=lyr class=card></div>':'')
 +`<div class=card data-r="owner,consultant,assessor"><b>Add indicator</b><label>Hazard</label><select id=h>${HZ.map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select>
 <label>Level</label><select id=lv>${['low','moderate','high','very_high'].map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select>
 <label>Evidence type</label><select id=et>${['observed','historical','modelled','projected','professional'].map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select>
 <label>Source (required)</label><input id=src style="width:95%"><label>Source date</label><input id=sd type=date><br><button data-click="addClim()">Add</button></div>
 <small>${esc(p.disclaimer)}</small>`+await resBox()}
async function addClim(){if(!required('src','sd'))return;const r=await api(`/buildings/${bid}/climate`,'POST',{hazard:$('h').value,level:$('lv').value,evidence_type:$('et').value,source:$('src').value,source_date:$('sd').value});if(r)clim()}
// ---- carbon ----
let ghgLines=[],matLines=[],efs=[],linesFor=null;
function clearLines(){ghgLines=[];matLines=[];linesFor=null}
async function carb(){const pick=await buildingPicker();efs=await api('/emission-factors')||[];
 if(linesFor!=bid){clearLines();linesFor=bid;window.cpSc=''}      // lines typed for one building never carry over to another
 $('out').innerHTML=`<h3>Carbon</h3>`+pick+`<div class=card><b>Whole-life carbon</b> <small>(recorded stages only)</small><div class=lcform><div><label for=wl_years>Assumed building lifetime, years</label><input id=wl_years type=number min=10 max=150 placeholder="for example 60"></div></div><label><input type=checkbox id=wl_annual> The latest operational carbon figure covers one year</label><button data-click="wholeLife()">Work it out</button><div id=wl_out></div></div><div class=card><b>Emission factors</b> <small>(version-controlled; source required)</small>
 ${efs.length?efs.map(e=>`<div class=efrow data-ef="${e.id}"><small>#${e.id} ${esc(e.activity)}: ${e.kg_co2e_per_unit} kgCO2e/${esc(e.unit)} · scope ${e.scope??'?'} · ${esc(e.source)} · v${esc(e.version)} · ${e.year} · ${esc(e.region)} · ${esc(e.gwp_basis)} · valid ${esc(e.valid_from||'?')}→${esc(e.valid_to||'open')} · <b class=efst>${esc(e.status)}</b>${e.legacy?' <i>(legacy, never verified: cannot be used until approved with full provenance)</i>':''}${e.supersedes_id?' · supersedes #'+e.supersedes_id:''}${e.approved_by?' · approved by '+esc(e.approved_by):''}</small>${window.role=='admin'&&(e.status=='draft'||e.status=='legacy')?` <button class=efap data-click="efSt(${e.id},'approved')">Approve</button>`:''}${window.role=='admin'&&e.status=='approved'?` <button class=efrt data-click="efSt(${e.id},'retired')">Retire</button>`:''} <details style="display:inline"><summary><small>history</small></summary>${(e.history||[]).map(h=>`<div><small>${esc(h.at)} ${esc(h.by)}: ${esc(h.from||'-')} → ${esc(h.to)} ${esc(h.note||'')}</small></div>`).join('')||'<small>none (legacy record)</small>'}</details></div>`).join(''):'<small>None yet.</small>'}
 <details data-r="admin"><summary>Add factor</summary><input id=efa placeholder="activity e.g. grid_electricity"><input id=efu placeholder="unit e.g. kWh" size=8><input id=efv type=number step=any placeholder="kgCO2e/unit" size=10>
 <input id=efs placeholder="full citation (required)"><input id=efurl placeholder="https source URL"><input id=efver placeholder="version" size=8><input id=efy type=number placeholder="year" size=6>
 <select id=efsc><option value=1>Scope 1</option><option value=2 selected>Scope 2</option><option value=3>Scope 3</option></select> valid from <input id=efvf type=date> to <input id=efvt type=date>
 supersedes <select id=efsup><option value="">none</option>${efs.filter(e=>e.status=='approved').map(e=>`<option value=${e.id}>#${e.id} ${esc(e.activity)}</option>`).join('')}</select><button data-click="addEF()">Save as draft</button></details></div>
 <div class=card data-r="owner,consultant,admin"><b>Operational carbon</b> <small>(Scope 1/2/3)</small><div id=gl></div>
 <select id=gf data-change="gsFill(this)">${efs.filter(e=>e.usable).map(e=>`<option value=${e.id} data-sc=${e.scope}>#${e.id} ${esc(e.activity)} (${esc(e.unit)}, scope ${e.scope})</option>`).join('')}</select>
 <input id=gq type=number step=any placeholder=quantity size=10><select id=gs><option>1</option><option selected>2</option><option>3</option></select><button data-click="addG()">Add line</button>
 <label>Reductions tCO2e / Offsets tCO2e <small>(reported separately, never netted from gross)</small></label><input id=gr type=number step=any value=0 size=8><input id=go type=number step=any value=0 size=8>
 <br><button data-click="runG()">Calculate</button><div id=gres></div></div>
 <div class=card data-r="owner,consultant,admin"><b>Embodied carbon</b> <small>(by life-cycle stage)</small><div id=ml></div>
 <input id=mn placeholder=material size=12><input id=mq type=number step=any placeholder=quantity size=9><input id=mf type=number step=any placeholder="kgCO2e/unit" size=10>
 <select id=mst><option>A1-A3</option><option>A4</option><option>A5</option><option>B</option><option>C</option><option>D</option></select><button data-click="addM()">Add</button>
 <br><button data-click="runM()">Calculate</button><div id=mres></div></div><div id=cplan></div>`;showG();showM();carbPlan()}
async function wholeLife(){const y=+$('wl_years').value;if(!(y>=10&&y<=150))return alert('Enter a lifetime between 10 and 150 years.');
 const d=await api(`/buildings/${bid}/whole-life?years=${y}&operational_is_annual=${$('wl_annual').checked}`);if(!d)return;
 $('wl_out').innerHTML=(d.total_tco2e==null?'<p><small>No carbon figures recorded yet.</small></p>':`<p><b>${d.total_tco2e.toLocaleString()} tCO2e</b> recorded over ${d.years} years${d.kgco2e_per_m2!=null?` · ${d.kgco2e_per_m2.toLocaleString()} kgCO2e/m²`:''}</p>`)
 +`<table class=envt style="min-width:0"><thead><tr><th>Stage</th><th>tCO2e</th></tr></thead><tbody>${d.rows.map(r=>`<tr><td>${esc(r.label)}</td><td>${r.tco2e==null?'<span class=nodata>not recorded</span>':r.tco2e.toLocaleString()}${r.tco2e!=null&&d.total_tco2e?pbar(r.tco2e,d.total_tco2e):''}</td></tr>`).join('')}</tbody></table>
 <p><small>Not included: ${d.missing.map(esc).join('; ')}.</small></p><p><small>${d.assumptions.map(esc).join(' ')}</small></p>`}
async function carbPlan(){const sid=window.cpSc||'';const d=await qapi(`/buildings/${bid}/carbon-pathway${sid?'?scenario_id='+sid:''}`);const el=$('cplan');if(!d||!el)return;const w=['owner','consultant','admin'].includes(window.role)&&!window.viewOnly;const p=d.pathway;let h='<h3>Target and pathway</h3>';
 if(p.ready){const rows=p.rows,mx=Math.max(...rows.flatMap(r=>[r.pathway,r.actual||0,r.scenario||0]))*1.1||1,W=760,H=220,X=i=>40+i*(W-60)/Math.max(1,rows.length-1),Y=v=>H-24-(H-44)*v/mx;
  const line=(k,c,dash)=>{const pts=rows.map((r,i)=>r[k]==null?null:[X(i),Y(r[k])]).filter(Boolean);return pts.length?`<polyline fill=none stroke="${c}" stroke-width=2.5 ${dash?'stroke-dasharray="6 4"':''} points="${pts.map(q=>q.join(',')).join(' ')}"/>${pts.map(q=>`<circle cx=${q[0]} cy=${q[1]} r=3.5 fill="${c}"/>`).join('')}`:''};
  h+=`<div class=card><svg viewBox="0 0 ${W} ${H}" style="width:100%">${rows.map((r,i)=>`<text x=${X(i)} y=${H-6} font-size=11 text-anchor=middle fill="#5b6b62">${r.year}</text>`).join('')}${line('pathway','#8A948E',1)}${line('actual','#1F6B4A')}${line('scenario','#D9622B',1)}</svg>
  <small><b style="color:#1F6B4A">— actual</b> · <b style="color:#8A948E">- - pathway</b> · <b style="color:#D9622B">- - scenario</b></small><p>Baseline ${p.baseline_tco2e} tCO2e (${p.baseline_year}) → target <b>${p.target_tco2e}</b> by ${p.target_year}. ${p.status?`Latest ${p.latest_actual_year}: <b>${p.status}</b> (${p.gap_to_pathway_tco2e>0?'+':''}${p.gap_to_pathway_tco2e} t).`:''}
  ${p.scenario_meets_target_in?` Scenario reaches the target in <b>${p.scenario_meets_target_in}</b>${p.scenario_meets_target_by_target_year?'':' (after the target year)'}.`:(sid?' Scenario does not reach the target.':'')}</p>${p.year_on_year.length?`<small>Year on year: ${p.year_on_year.map(y=>y.year+' '+(y.change_pct>0?'+':'')+y.change_pct+'%').join(' · ')}</small>`:''}</div>`}
 else h+=`<div class=card><small>${esc(p.reason)}</small></div>`;
 h+=`<div class=card><b>Scenarios</b> <select data-change="setCpSc(this)"><option value="">none</option>${d.scenarios.map(x=>`<option value=${x.id} ${x.id==sid?'selected':''}>${esc(x.name)}</option>`).join('')}</select>
  ${w?`<details><summary>New scenario</summary><label>Name</label><input id=scn><label>Measures: one per line as name, tCO2e saved per year, from year</label><textarea id=scm rows=3 placeholder="LED lighting, 10, 2026"></textarea><br><button data-click="scAdd()">Save scenario</button></details>
  <details><summary>${d.target?'Change':'Set'} target</summary><label>Baseline year</label><input id=cby type=number value="${d.target?d.target.baseline_year:new Date().getFullYear()-1}"><label>Target year</label><input id=cty type=number value="${d.target?d.target.target_year:2030}"><label>Reduction %</label><input id=cpc type=number value="${d.target&&d.target.target_pct_reduction||30}"><br><button data-click="tgSet()">Save target</button></details>`:''}</div>`;
 el.innerHTML=h}
async function tgSet(){if(!required('cby','cty','cpc'))return;if(await api(`/buildings/${bid}/carbon-target`,'PUT',{baseline_year:+$('cby').value,target_year:+$('cty').value,target_pct_reduction:+$('cpc').value}))carbPlan()}
async function scAdd(){if(!required('scn','scm'))return;const rows=$('scm').value.split('\n').map(l=>l.split(',').map(x=>x.trim())).filter(a=>a.join(''));
 const bad=rows.find(a=>a.length!=3||!a[0]||num(a[1])===null||num(a[2])===null);if(bad)return fieldErr('scm','Each line needs a name, tonnes saved per year and the starting year, separated by commas: '+bad.join(', '));
 const ms=rows.map(a=>({name:a[0],tco2e_per_year:num(a[1]),from_year:num(a[2])}));if(await api(`/buildings/${bid}/carbon-scenarios`,'POST',{name:$('scn').value,measures:ms}))carbPlan()}
async function efSt(id,s){const note=s=='retired'?askText('Reason for retiring this factor (required)'):'';if(await api('/emission-factors/'+id+'/status','PUT',{status:s,note}))carb()}
async function addEF(){if(!required('efa','efu','efv','efs','efver','efy'))return;const v=x=>$(x).value||null;const r=await api('/emission-factors','POST',{activity:$('efa').value,unit:$('efu').value,kg_co2e_per_unit:+$('efv').value,source:$('efs').value,source_url:v('efurl'),version:$('efver').value,year:+$('efy').value,scope:+$('efsc').value,valid_from:v('efvf'),valid_to:v('efvt'),supersedes_id:$('efsup').value?+$('efsup').value:null});if(r)carb()}
function addG(){if(!required('gf','gq'))return;ghgLines.push({factor_id:+$('gf').value,quantity:+$('gq').value,scope:+$('gs').value});showG()}
function showG(){$('gl').innerHTML=ghgLines.map((l,i)=>`<div><small>factor #${l.factor_id} × ${l.quantity} · scope ${l.scope} <a href="#" data-click="ghgDel(${i});return false">remove</a></small></div>`).join('')}
async function runG(){if(!ghgLines.length)return alert('Add at least one line first.');const r=await api('/carbon/operational','POST',{building_id:+bid,lines:ghgLines,reductions_tco2e:+$('gr').value,offsets_tco2e:+$('go').value});if(!r)return;
 $('gres').innerHTML=`<p><b>Gross ${r.gross_tco2e.toFixed(1)} tCO2e</b><br>`+Object.entries(r.by_scope).map(([k,v])=>`${esc(nice(k).replace(/^Scope ?/,'Scope '))}: ${v.toFixed(1)}`).join(' · ')
 +`<br>Reductions: ${r.reductions_tco2e} · Offsets (separate): ${r.offsets_tco2e}<br><small>${esc(r.note)}</small></p>`}
function addM(){if(!required('mq','mf'))return;matLines.push({name:$('mn').value||'material',quantity:+$('mq').value,factor_kg_per_unit:+$('mf').value,stage:$('mst').value});showM()}
function showM(){$('ml').innerHTML=matLines.map((l,i)=>`<div><small>${esc(l.name)} ${l.quantity} × ${l.factor_kg_per_unit} · ${esc(l.stage)} <a href="#" data-click="matDel(${i});return false">remove</a></small></div>`).join('')}
async function runM(){if(!matLines.length)return alert('Add at least one material first.');const r=await api('/carbon/embodied','POST',{building_id:+bid,materials:matLines});if(!r)return;
 $('mres').innerHTML=`<p><b>Total ${r.total_tco2e.toFixed(1)} tCO2e</b><br>`+Object.entries(r.by_stage_tco2e).map(([k,v])=>`${esc(k)}: ${v.toFixed(1)}`).join(' · ')+`</p>`}
// ---- certificates ----
async function cert(){const cs=await api('/certificates')||[],R=window.role,today=Date.now();
 const canRecert=c=>['owner','consultant'].includes(R)&&(c.status=='Expired'||c.status=='Active'&&c.valid_until&&Date.parse(c.valid_until)-today<=180*864e5);
 $('out').innerHTML='<h3>Certificates</h3>'+(cs.length?cs.map(c=>`<div class=card><b>${esc(c.number)}</b> ${esc(c.building)} <span class=tag>${esc(c.rating)}</span> <span class=tag>${esc(c.status)}</span> <small>valid until ${esc(c.valid_until||'n/a')}</small><br>
 <button data-click="pdf('${esc(c.number)}')">Download PDF</button> <a href="/verify/${encodeURIComponent(c.number)}" target=_blank>Public verification</a> · <a href="/verify/${encodeURIComponent(c.number)}/qr.png" target=_blank>QR</a>
 ${canRecert(c)?`<button data-click="recert('${esc(c.number)}')">Start recertification</button>`:''}
 ${R=='authority'&&c.status=='Active'?`<button data-click="certact('${esc(c.number)}','suspend')">Suspend</button>`:''}${R=='authority'&&c.status=='Suspended'?`<button data-click="certact('${esc(c.number)}','reinstate')">Reinstate</button>`:''}${R=='authority'&&['Active','Suspended'].includes(c.status)?`<button class=danger data-click="certact('${esc(c.number)}','revoke')">Revoke</button>`:''}
 <button style="background:#555" data-click="certhist('${esc(c.number)}')">History</button></div>`).join(''):'<div class=card>No certificates issued yet.</div>')+`<div class=card><b>Check a certificate PDF</b> <small>(digital signature and current status)</small><br><input type=file id=chk accept=".pdf,application/pdf"> <button data-click="chkPdf()">Check</button><div id=chkout></div></div>`}
async function certact(n,what){const reason=askText(`${nice(what)} certificate ${n}: reason (required, at least 5 characters)`,5);
 const r=await api('/certificates/'+encodeURIComponent(n)+'/'+what+'?reason='+encodeURIComponent(reason),'POST');if(r)cert()}
async function certhist(n){const h=await api('/certificates/'+encodeURIComponent(n)+'/history')||[];alert(h.length?h.map(x=>`Changed from ${x.from} to ${x.to} by ${x.by}: ${x.reason}`).join('\n'):'No status changes')}
async function recert(n){if(!confirm('Start recertification for '+n+'? Earlier evidence is carried over but must be re-verified.'))return;
 const r=await api('/certificates/'+encodeURIComponent(n)+'/recertify','POST',{});if(r){alert('Application #'+r.application_id+' created. Carried evidence: '+r.carried_evidence+(r.dropped_credit_codes.length?'. Dropped (no matching credit): '+r.dropped_credit_codes.join(', '):''));open_(r.application_id)}}
async function moveVer(id,to){const p=await api(`/applications/${id}/version-preview?to=${to}`);if(!p)return;
 const lines=[`Move from v${p.from.version} to v${p.to.version}`,`Points: ${p.old.points} -> ${p.new.points}`,`Rating: ${p.old.rating||'none'} -> ${p.new.rating||'none'}`];
 p.claims_capped.forEach(c=>lines.push(`Claim ${c.credit} capped from ${c.claimed} to ${c.capped_to}`));p.points_lost_to_removed_credits.forEach(c=>lines.push(`Credit ${c.credit} removed (${c.claimed} points lost)`));
 if(p.new_mandatory_credits.length)lines.push('New prerequisites needing evidence: '+p.new_mandatory_credits.join(', '));if(p.evidence_left_without_credit.length)lines.push('Evidence left without a credit: '+p.evidence_left_without_credit.join(', '));
 if(!confirm(lines.join('\n')+'\n\nMove this application?'))return;const r=await api(`/applications/${id}/move-version`,'POST',{version_id:to,confirm:true});if(r){alert('Moved to v'+r.version);open_(id)}}
async function repdl(id,ext){await dl(`/applications/${id}/assessment-report.${ext}`,`assessment-report-${id}.${ext}`)}
async function pdf(n){await openPdf('/certificates/'+encodeURIComponent(n)+'/pdf')}


async function conn(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const [c,ms,ss]=await Promise.all([api(`/buildings/${bid}/connectivity`),api(`/buildings/${bid}/meters`),api(`/buildings/${bid}/sensors`)]);if(!c)return;
 const w=['owner','consultant','admin','facility_manager'].includes(window.role);
 const col={ok:'#E3F7EE|#0a6a4d',stale:'#FFF0D4|#7A4B00',no_data:'#ECE9DF|#4A5A51',out_of_range:'#FDECEA|#8A1C12',disabled:'#ECE9DF|#4A5A51'};
 const st=x=>{const [bg,fg]=(col[x]||col.no_data).split('|');return `<span class=chip style="background:${bg};color:${fg}">${esc(x.replace(/_/g,' '))}</span>`};
 const tg=[...(ms||[]).map(m=>`<option value="meter:${esc(m.name)}">meter: ${esc(m.name)}</option>`),...(ss||[]).map(x=>`<option value="sensor:${esc(x.name)}">sensor: ${esc(x.name)}</option>`)].join('');
 $('out').innerHTML=pick+`<h3>Connected building · ${esc(c.building.name)}</h3>
 <div class=kpis><div class=kpi><div class=kl>Connection</div><div class=kv>${esc(c.status)}</div><div class=kn>${c.healthy_pct==null?'no live points':c.healthy_pct+'% of points healthy'}</div></div><div class=kpi><div class=kl>Points</div><div class=kv>${c.points}</div><div class=kn>${c.disabled} retired</div></div><div class=kpi><div class=kl>Stale</div><div class=kv>${c.stale}</div><div class=kn>3 missed polls</div></div><div class=kpi><div class=kl>No data / out of range</div><div class=kv>${c.no_data+c.out_of_range}</div><div class=kn>${c.out_of_range} implausible</div></div></div>
 <small>${esc(c.note)}</small>
 ${c.points_detail.map(p=>`<div class=card><b>${esc(p.name)}</b> ${st(p.state)} <small>${esc(p.protocol)}${p.device_id!=null?' · device '+p.device_id:''}${p.object_type?' · '+esc(p.object_type)+' '+p.object_instance:''} → ${esc(p.target_kind)} ${esc(p.target_name||'')} · ${esc(p.source_unit)} → ${esc(p.platform_unit)} · every ${p.poll_seconds}s · last ${p.last_ts?esc(p.last_ts)+'Z = '+p.last_value:'never'}</small> ${w&&p.active?`<button data-r="${OPS}" data-click="pointRetire(${p.id})">Retire</button>`:''}</div>`).join('')||'<div class=card><small>No points mapped yet. Add one below; a gateway reads this list and posts the readings.</small></div>'}
 ${w?`<details class=card data-r="${OPS}"><summary><b>Map a point</b></summary><label>Name</label><input id=pn><label>Protocol</label><select id=pp><option>bacnet</option><option>modbus</option><option>mqtt</option></select>
 <label>BACnet device instance</label><input id=pd type=number><label>Object type</label><select id=pt>${['analog-input','analog-value','analog-output','accumulator','multi-state-input','pulse-converter'].map(x=>`<option>${x}</option>`).join('')}</select><label>Object instance</label><input id=pi type=number>
 <label>Device address</label><input id=pa placeholder="10.0.0.5"><label>Feeds</label><select id=pg>${tg}</select><label>Source unit</label><input id=pu placeholder="kWh, Wh, degF, degC, ppm ...">
 <label>Poll every (seconds)</label><input id=ps type=number value=300><label>Plausible minimum / maximum (in the platform unit)</label><input id=pl type=number><input id=ph type=number><br><button data-click="pointAdd()">Add point</button></details>
 <small>Gateway: <code>scripts/bacnet_gateway.py</code> reads this list with a per-building ingest key (create one on the Meters page). It has not been run against real BACnet devices.</small>`:''}`}
async function pointAdd(){if(!required('pn','pu','pg'))return;const [k,t]=$('pg').value.split(/:(.*)/s);const n=x=>$(x).value===''?null:+$(x).value;
 if(await api(`/buildings/${bid}/bms-points`,'POST',{name:$('pn').value,protocol:$('pp').value,device_id:n('pd'),object_type:$('pp').value=='bacnet'?$('pt').value:null,object_instance:n('pi'),address:$('pa').value||null,target_kind:k,target:t,source_unit:$('pu').value,poll_seconds:n('ps')||300,min_valid:n('pl'),max_valid:n('ph')}))conn()}
async function pointRetire(id){if(confirm('Retire this point? Readings already stored are kept.')&&await api('/bms-points/'+id,'DELETE'))conn()}
async function perf(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const [e,w,bl]=await Promise.all([api('/buildings/'+bid+'/performance/energy'),api('/buildings/'+bid+'/performance/water'),api('/buildings/'+bid+'/baselines')]);if(!e||!w)return;
 const f=(v,u)=>v==null?'<i>not available</i>':v+' '+u;
 $('out').innerHTML=`<h3>Energy and water performance</h3>`+pick+`<small>Indicative screening from metered and recorded data. Not weather-normalised and not a certification result.</small>
 <div class=card><b>Energy</b><br>EUI: ${f(e.eui_kwh_m2_year,'kWh/m²/year')}<br>Renewable share: ${f(e.renewable_share_pct,'%')}<br>Base load (lowest month / average): ${e.base_load?e.base_load.lowest_share_pct+' %':'<i>needs 6+ months</i>'}<br>Change vs baseline: ${f(e.reduction_vs_baseline_pct,'%')}${e.notes.map(n=>`<br><small>${esc(n)}</small>`).join('')}</div>
 <div class=card><b>Water</b><br>Freshwater intensity: ${f(w.freshwater_intensity_l_m2_year,'L/m²/year')}<br>Per person: ${f(w.litres_per_person_day,'L/person/day')}<br>Unaccounted: ${f(w.unaccounted_pct,'%')}<br>Change vs baseline: ${f(w.reduction_vs_baseline_pct,'%')}
 ${w.leak_screening.map(l=>`<br>Meter ${esc(l.meter)}: ${l.status?esc(l.status)+' - '+esc(l.reason):(l.suspected_continuous_flow?'<b>night flow suspected</b>':'no continuous night flow')+' (floor '+l.night_floor_pct_of_average+'% of average)'}`).join('')}${w.notes.map(n=>`<br><small>${esc(n)}</small>`).join('')}</div>
 <div class=card><b>Baselines</b> ${bl.map(x=>`<div><small>${esc(nice(x.kind))}: ${x.value} ${esc(x.unit)} · ${esc(x.period||'')} · ${esc(low(x.basis))} · ${esc(x.set_by)}</small></div>`).join('')||'<small>none set</small>'}
 <div data-r="${OPS}"><select id=blk><option value=energy_eui>Energy use intensity (kWh/m²/year)</option><option value=water_intensity>Water (L/m²/year)</option></select><input id=blv type=number step=any placeholder=value><input id=blp placeholder="period e.g. 2023"><button data-click="blSet()">Set baseline</button></div></div>`}
async function blSet(){if(!required('blv'))return;if(await api('/buildings/'+bid+'/baselines/'+$('blk').value,'PUT',{value:+$('blv').value,period:$('blp').value||null}))perf()}
async function feas(){$('out').innerHTML=`<h3>Feasibility screening</h3><div class=card><small>Indicative only. This never gives a rating or certificate.</small><br>
 <label for=fc>Category</label><input id=fc value=commercial><label for=fa>Built-up area (m²)</label><input id=fa type=number><label for=ff>Floors</label><input id=ff type=number><label for=fe>Expected share of points (%)</label><input id=fe type=number><br>${['owner','consultant','admin'].includes(window.role)?'<button data-click="feasRun()">Screen</button>':'<small>Owners and consultants can run a screening.</small>'}</div><div id=fr></div>`}
async function feasRun(){if(!required('fc','fa'))return;const n=id=>$(id).value===''?null:Number($(id).value);const r=await api('/feasibility','POST',{category:$('fc').value.trim(),built_up_area:n('fa'),floors:n('ff'),expected_share:n('fe')});if(!r)return;
 $('fr').innerHTML=`<div class=card>Data completeness ${Math.round(r.data_completeness*100)}% · confidence ${esc(r.confidence)}</div>`+(r.frameworks.length?r.frameworks.map(f=>`<div class="card ${f.applications_enabled?'':'warn'}"><b>${esc(f.name)}</b> ${esc(f.version)} · ${esc(f.lifecycle)} · prerequisites ${f.prerequisites} · available points ${f.available_points}${f.potential?`<br>Indicative ${f.potential.indicative_points} ${esc(f.potential.unit)} → ${esc(f.potential.level||'below lowest level')}`:''}${f.caveat?`<br><small>${esc(f.caveat)}</small>`:''}</div>`).join(''):'<div class=card>No framework covers this category.</div>')+`<div class=card><b>Not assessed</b><ul>${Object.entries(r.not_assessed).map(([k,v])=>`<li>${esc(nice(k))}: ${esc(v)}</li>`).join('')}</ul></div>`}
async function evc(){const as=await api('/applications')||[];$('out').innerHTML=`<h3>Evidence checks</h3><div class=card>Application <select id=eva>${as.map(a=>`<option value=${a.id}>#${a.id} ${esc(a.building)} (${esc(a.status)})</option>`).join('')}</select> <button data-click="evcRun()">Run checks</button><br><small>Advisory only. Scanned files cannot be compared (no OCR).</small></div><div id=evr></div>`}
async function evcRun(){const r=await api('/applications/'+$('eva').value+'/evidence-checks');if(!r)return;
 $('evr').innerHTML=`<div class=card>${r.summary.evidence} evidence items · ${r.summary.errors} errors · ${r.summary.credits_without_evidence} credits claimed without evidence${r.credits_claimed_without_evidence.length?': '+esc(r.credits_claimed_without_evidence.join(', ')):''}</div>`+r.items.map(i=>`<div class="card ${i.findings.some(x=>x.level=='error')?'warn':''}"><b>${esc(i.title)}</b> · ${esc(i.status)} <button data-r="owner,consultant,assessor,reviewer,admin" data-click="exRun(${i.evidence_id})">Read document</button><div id=ex${i.evidence_id}></div>${i.findings.map(x=>`<br>${esc(x.level)}: ${esc(x.message)}`).join('')||'<br>No findings'}</div>`).join('')}
async function exRun(id){const x=await api('/evidence/'+id+'/extractions','POST');if(x)exShow(id,x)}
function exShow(id,x){$('ex'+id).innerHTML=`<small>Record #${x.id} · ${esc(x.engine)} · ${esc(x.status)}${x.error?' · '+esc(x.error):''} · ${x.words||0} words · sha ${esc((x.sha256||'').slice(0,10))}</small>`+(x.expiry_candidates||[]).map(d=>`<br><small>Date found: ${esc(JSON.stringify(d))}</small>`).join('')+(x.suggestions||[]).map(g=>`<div>Suggested credit <b>${esc(g.code)}</b> ${esc(g.name)} (${esc(g.status)}) ${g.status=='proposed'&&['owner','consultant','assessor','admin'].includes(window.role)?`<button data-click="exDec(${id},${x.id},${g.credit_id},'accept')">Accept</button> <button data-click="exDec(${id},${x.id},${g.credit_id},'reject')">Reject</button>`:''}</div>`).join('')}
async function exDec(id,xid,cid,d){const x=await api('/extractions/'+xid+'/suggestions/'+cid,'POST',{decision:d});if(x)exShow(id,x)}
const ORGF=[['legal_name','Legal name'],['registration_number','Registration no.'],['address','Address'],['country','Country'],['state','State'],['district','District'],['postal_code','Postal code'],['contact_name','Contact name'],['contact_email','Contact e-mail'],['contact_phone','Contact phone'],['authorised_admin_email','Authorised admin e-mail'],['billing_email','Billing e-mail'],['billing_address','Billing address'],['tax_registration','Tax registration']];
async function org(){const m=await api('/me');if(!m)return;if(!m.org_id){$('out').innerHTML='<h3>Organisation</h3><div class=card>Your account has no organisation.</div>';return}
 const o=await api('/orgs/'+m.org_id+'/profile');if(!o)return;const ed=['admin','owner','consultant'].includes(window.role);
 $('out').innerHTML=`<h3>Organisation: ${esc(o.name)}</h3><div class=card>Verification: <b>${esc(o.verification_status)}</b>${o.verified_by?' by '+esc(o.verified_by):''}${o.missing.length?'<br>Missing for verification: '+esc(o.missing.map(k=>(ORGF.find(f=>f[0]===k)||[k,nice(k)])[1]).join(', ')):''}</div><div class=card>${ORGF.map(([k,l])=>`<label>${l}</label><input id=og_${k} value="${esc(o.profile[k]||'')}" ${ed?'':'disabled'}>`).join('')}${ed?`<button data-click="orgSave(${o.id})">Save</button>`:''}${window.role=='admin'?` <button data-click="orgVer(${o.id},'verified')">Verify</button> <button data-click="orgVer(${o.id},'rejected')">Reject</button>`:''}</div>`}
async function orgSave(id){const p={};ORGF.forEach(([k])=>{const v=$('og_'+k).value.trim();if(v)p[k]=v});if(await api('/orgs/'+id+'/profile','PUT',{profile:p}))org()}
async function orgVer(id,s){const n=ask(`${s=='verified'?'Verify':'Reject'} this organisation. Note (optional)`);if(await api('/orgs/'+id+'/verify','POST',{status:s,note:n}))org()}
async function note(){const ns=await api('/notifications')||[];const tf=['owner','consultant','contractor','facility_manager','investor'].includes(window.role)?((await api('/notifications/team'))||[]):[];
 $('out').innerHTML='<h3>Notifications</h3>'+(ns.length?ns.map(n=>`<div class="card ${n.read?'':'warn'}">${esc(n.message)}<br><small>${esc(nice(n.kind))} · ${esc(String(n.created).slice(0,16).replace('T',' '))}</small> ${n.read?'':`<button data-click="mark(${n.id})">Mark read</button>`}</div>`).join(''):'<div class=card>No notifications.</div>')+(tf.length?'<h3>Team activity</h3><small>What happened for your colleagues on your organisation\'s buildings.</small>'+tf.map(n=>`<div class=card>${esc(n.message)}<br><small>${esc(nice(n.kind))} · ${esc(String(n.created).slice(0,16).replace('T',' '))}</small></div>`).join(''):'')}
async function sec(){const m=await api('/me'),ss=await api('/sessions')||[],pf=await api('/me/notification-preferences')||{};if(!m)return;
 $('out').innerHTML=`<h3>Security</h3><div class=card><b>Two-factor authentication:</b> ${m.mfa_enabled?'ON ('+m.recovery_codes_left+' recovery codes left) <button data-click="mfaOff()">Turn off</button>':'OFF <button data-click="mfaOn()">Set up</button>'}<div id=mfabox></div></div>
 <div class=card><b>Your data</b> <button data-click="dl('/me/export','my-data.json')">Download everything we hold about me</button></div>
 <div class=card><b>Change password</b><br><input id=pw0 type=password placeholder="Current password" autocomplete=current-password><input id=pw1 type=password placeholder="New password (min 10 characters)" autocomplete=new-password><button data-click="chpw()">Change</button></div>
 <div class=card><b>E-mail notifications</b> ${pf.email_available?'':'<small>(the administrator has not set up e-mail yet; in-app notifications still work)</small>'}<br>
  <label><input type=checkbox id=pfon ${pf.email_notifications!==false?'checked':''}> Send me notifications by e-mail</label><br><small>Do not e-mail me about (names of notification types, separated by commas, for example: SLA overdue, operations report):</small><br><input id=pfmute style="width:70%" value="${esc((pf.muted||[]).map(low).join(', '))}"> <button data-click="savePrefs()">Save</button></div>
 <div class=card><b>Active sessions</b> <button data-click="logoutAll()">Sign out everywhere</button>${ss.map(x=>`<div><small>${esc(x.ip)} · ${esc(x.user_agent).slice(0,50)} · last seen ${esc(x.last_seen)} ${x.current?'(this device)':`<button data-click="endSess(${x.id})">End</button>`}</small></div>`).join('')}</div>`}
async function savePrefs(){const KEY={'sla overdue':'sla_overdue','operations report':'ops_report'},muted=$('pfmute').value.split(',').map(x=>x.trim().toLowerCase()).filter(Boolean).map(x=>KEY[x]||x.replace(/[ -]+/g,'_'));if(await api('/me/notification-preferences','PUT',{email_notifications:$('pfon').checked,muted}))alert('Saved')}
async function forgot(){const email=prompt('Your account e-mail');if(!email)return;const r=await api('/password/forgot','POST',{email});if(r)alert(r.message)}
async function linkFlow(){const h=location.hash;let m=h.match(/^#(invite|reset)=(.+)$/);if(!m)return;const kind=m[1],token=m[2];history.replaceState(null,'',location.pathname);
 const pw=prompt(kind=='invite'?'Welcome! Choose a password (min 10 characters):':'Choose a new password (min 10 characters):');if(!pw)return;
 const r=await api(kind=='invite'?'/invite/accept':'/password/reset','POST',{token,password:pw});if(r){$('u').value=r.email;alert('Password set. Sign in with your e-mail and the new password.')}}
linkFlow();
async function mfaOn(){const r=await api('/mfa/setup','POST');if(!r)return;$('mfabox').innerHTML=`<p>Add this key to your authenticator app (Google Authenticator, Authy, 1Password…):</p><code class=longtext>${esc(r.secret)}</code><p><a href="${esc(r.otpauth_uri)}">Open in an authenticator app on this device</a></p><details><summary><small>Set-up address</small></summary><small class=longtext>${esc(r.otpauth_uri)}</small></details><input id=mfacode inputmode=numeric autocomplete=one-time-code placeholder="6-digit code"><button data-click="mfaConfirm()">Confirm</button>`}
async function mfaConfirm(){if(!required('mfacode'))return;const r=await api('/mfa/enable','POST',{code:$('mfacode').value});if(!r)return;alert('Save these recovery codes now; they are shown only once:\n\n'+r.recovery_codes.join('\n'));sec()}
async function mfaOff(){const password=askText('Your password'),code=askText('Authenticator or recovery code');if(await api('/mfa/disable','POST',{password,code}))sec()}
async function chpw(){if(!required('pw0','pw1'))return;if($('pw1').value.length<10)return fieldErr('pw1','At least 10 characters.');const r=await api('/password','POST',{current:$('pw0').value,new:$('pw1').value});if(r){alert('Password changed; '+r.other_sessions_revoked+' other session(s) signed out');sec()}}
async function endSess(id){await api('/sessions/'+id,'DELETE');sec()}
async function logoutAll(){if(await api('/logout-all','POST')){resetState();loginMsg('Signed out on every device.')}}
const ROLES=['admin','owner','consultant','assessor','reviewer','authority','contractor','facility_manager','regulator','investor'];
async function mailTplAdm(){const r=await api('/admin/mail-templates');if(!r)return'';
 const by=Object.fromEntries(r.templates.map(x=>[x.kind,x]));window.MTD={by,def:r.default};const kinds=['*',...r.known_kinds];
 setTimeout(()=>{if($('mtk'))mailTplPick()},60);return `<h3>E-mail templates</h3><div class=card><small>Wording of the e-mail copy of each notification. Placeholders: ${r.tokens.map(x=>'{'+x+'}').join(' ')}. The body must contain {message}. Kind <b>*</b> is the default for every kind without its own template.</small><br>
 <select id=mtk data-change="mailTplPick()">${kinds.map(k=>`<option value="${esc(k)}" ${by[k]?'style="font-weight:bold"':''}>${esc(k=='*'?'* (default)':nice(k))}${by[k]?' (custom)':''}</option>`).join('')}</select>
 <input id=mts placeholder="subject" style="width:90%"><textarea id=mtb rows=5 style="width:90%" placeholder="body"></textarea>
 <button data-click="mailTplSave()">Save template</button> <button data-click="mailTplReset()">Reset to built-in</button></div>`}
function mailTplData(){return window.MTD}
function mailTplKind(){return $('mtk').value}
function mailTplPick(){const d=mailTplData(),x=d.by[mailTplKind()]||d.def;$('mts').value=x.subject;$('mtb').value=x.body}
async function mailTplSave(){const r=await api('/admin/mail-templates/'+encodeURIComponent(mailTplKind()),'PUT',{subject:$('mts').value,body:$('mtb').value});if(r){alert('Saved');adm()}}
async function mailTplReset(){if(!confirm('Reset this template to the built-in wording?'))return;const r=await api('/admin/mail-templates/'+encodeURIComponent(mailTplKind()),'DELETE');if(r)adm()}
async function roleAdm(){const [rs,caps,us]=await Promise.all([api('/admin/custom-roles'),api('/admin/capabilities'),api('/users')]);if(!rs)return'';
 return `<h3>Role profiles</h3><div class=card><small>A profile takes a role's access <b>away</b>, never adds to it. Pick a base role, tick what to deny, then assign it to a user below.</small>
 ${rs.map(r=>`<div><b>${esc(r.name)}</b> <span class=tag>${esc(r.base_role)}</span> <small>${r.users} user(s) · denies: ${r.denied.map(d=>esc((caps.find(c=>c.key==d)||{label:d}).label)).join('; ')||'nothing'}</small> <button data-click="roleDel(${r.id})">Delete</button></div>`).join('')}
 <hr><input id=rpn placeholder="profile name"><select id=rpb>${ROLES.filter(x=>x!='admin').map(x=>`<option value=${x}>${nice(x)}</option>`).join('')}</select>
 <div>${caps.map(c=>`<label style="display:inline-block;margin-right:10px"><input type=checkbox class=rpc value=${c.key}> ${esc(c.label)}</label>`).join('')}</div><button data-click="roleAdd()">Create profile</button>
 <hr>Assign to user: <select id=rpu>${us.filter(x=>x.role!='admin').map(x=>`<option value=${x.id}>${esc(x.email)} (${esc(low(x.role))})</option>`).join('')}</select><select id=rpr><option value="">(no profile)</option>${rs.map(r=>`<option value=${r.id}>${esc(r.name)}</option>`).join('')}</select><button data-click="roleAssign()">Assign</button></div>`}
async function roleAdd(){if(!required('rpn'))return;const r=await api('/admin/custom-roles','POST',{name:$('rpn').value,base_role:$('rpb').value,denied:[...document.querySelectorAll('.rpc:checked')].map(x=>x.value)});if(r)adm()}
async function roleDel(id){if(confirm('Delete this profile?')&&await api('/admin/custom-roles/'+id,'DELETE'))adm()}
async function roleAssign(){const v=$('rpr').value;const r=await api('/users/'+$('rpu').value,'PUT',v?{custom_role_id:+v}:{clear_custom_role:true});if(r)adm()}
async function feesAdm(){const [fs,iv]=await Promise.all([qapi('/fee-schedules'),qapi('/invoices')]);if(!fs)return '';
 return `<h3>Fees and invoices</h3><div class=card>${fs.map(f=>`<div class=todo><span><b>${esc(f.name)}</b> <small>${f.base_amount} + ${f.per_m2}/m² + ${f.tax_pct}% tax · ${esc(f.currency)}${f.building_category?' · '+esc(f.building_category):''}</small> ${f.active?'':'(off)'}</span> <button data-click="feeOn(${f.id},${!f.active})">${f.active?'Turn off':'Turn on'}</button></div>`).join('')||'<small>No fee schedules: applications are not invoiced.</small>'}
  <details><summary>Add fee schedule</summary><label>Name</label><input id=fn><label>Base amount</label><input id=fb type=number value=0><label>Per m²</label><input id=fm type=number value=0><label>Tax %</label><input id=ft type=number value=0><label>Currency</label><input id=fc value=INR size=4><label>Building category (optional)</label><input id=fcat><br><button data-click="feeAdd()">Add</button></details>
  ${iv?`<p><small>Outstanding ${iv.outstanding.toLocaleString()} · paid ${iv.paid.toLocaleString()} · ${iv.invoices.length} invoice(s)</small></p>`:''}</div>`}
async function feeAdd(){if(!required('fn','fb','fm','ft','fc'))return;if(await api('/fee-schedules','POST',{name:$('fn').value,base_amount:+$('fb').value,per_m2:+$('fm').value,tax_pct:+$('ft').value,currency:$('fc').value,building_category:$('fcat').value||null}))adm()}
async function feeOn(id,v){await api(`/fee-schedules/${id}/active?active=${v}`,'PUT');adm()}
async function adm(){const [os,us,fs,au,ob,sc,sso,rt,sg,sto]=await Promise.all([api('/orgs'),api('/users'),api('/frameworks'),api('/audit?limit=30'),api('/admin/outbox?limit=15'),api('/admin/scheduler'),api('/admin/sso-providers'),api('/admin/retention'),api('/admin/signing'),api('/admin/storage')]);if(!os)return;
 const ro=r=>ROLES.map(x=>`<option value=${x} ${x==r?'selected':''}>${nice(x)}</option>`).join(''),oo=v=>os.map(o=>`<option value=${o.id} ${o.id==v?'selected':''}>${esc(o.name)}</option>`).join('');
 const feeBox=await feesAdm()+await mailTplAdm()+await roleAdm();
 $('out').innerHTML=feeBox+`<h3>Organisations</h3>${os.map(o=>`<div class=card>${esc(o.name)} <span class=tag>${esc(o.type)}</span> <small>${o.users} user(s)</small></div>`).join('')}
 <div class=card><input id=on placeholder="new organisation name"><select id=ot><option>developer</option><option>consultancy</option><option>authority</option></select><button data-click="addOrg()">Add organisation</button></div>
 <h3>Users</h3>${us.map(x=>`<div class=card ${x.active?'':'style="opacity:.55"'}><b>${esc(x.email)}</b> ${x.mfa?'<span class=tag>MFA</span>':''}${x.active?'':' <span class=tag>disabled</span>'}<br>
  <select id=r${x.id}>${ro(x.role)}</select><select id=o${x.id}>${oo(x.org_id)}</select><button data-click="saveUser(${x.id})">Save</button>
  <button data-click="resetPw(${x.id})">Reset password</button> <button data-click="invite(${x.id})">Send invite</button> <button data-click="eraseUser(${x.id})">Erase identity</button> <button data-click="userAct(${x.id},'${x.active?'disable':'enable'}')">${x.active?'Disable':'Enable'}</button>${x.mfa?` <button data-click="userAct(${x.id},'mfa-reset')">Reset MFA</button>`:''}</div>`).join('')}
 <div class=card><input id=ne placeholder="email"><select id=nr>${ro('owner')}</select><select id=no>${oo()}</select><input id=np type=password placeholder="password (min 10)"><button data-click="addUser()">Add user</button></div>
 <h3>Frameworks</h3>${fs.map(f=>`<div class=card><b>${esc(f.name)}</b> <span class=tag>${esc(f.code)}</span>${f.versions.map(v=>`<div><small>v${esc(v.version)} · ${v.credits} credits · ${v.published?'published':'draft'} · <span class=tag title="${v.applications_enabled?'Open for new certification applications':'Not open for new applications until validated'}">${esc((v.lifecycle||'').replace('_',' '))}${v.applications_enabled?' · applications enabled':''}</span> <button data-click="fwEd(${v.id})">${v.published?'View':'Edit'}</button>${v.published?'':` <button data-click="pubFw(${v.id})">Publish</button>`}</small></div>`).join('')}</div>`).join('')}
 <div class=card><b>New framework version (JSON)</b><textarea id=fwj rows=6 style="width:100%" placeholder='{"code":"X","name":"X","version":"1","building_types":["commercial"],"levels":[...],"credits":[...]}'></textarea><button data-click="addFw()">Create draft</button></div>
 <h3>E-mail and scheduler</h3><div class=card><b>E-mail:</b> backend <span class=tag>${esc(ob?ob.backend:'?')}</span> ${ob?Object.entries(ob.counts).map(([k,v])=>`<span class=tag>${k}: ${v}</span>`).join(' '):''}
  <button data-click="mailRun()">Deliver now</button> <button data-click="mailTest()">Send test to me</button>
  ${ob?ob.items.map(m=>`<div><small>#${m.id} ${esc(m.status)} → ${esc(m.to)} · ${esc(m.subject)} ${m.last_error?'· '+esc(m.last_error):''} ${m.status=='failed'?`<button data-click="mailRetry(${m.id})">Retry</button>`:''}</small></div>`).join(''):''}</div>
  <div class=card><b>Scheduler</b> ${sc&&sc.running_in_this_process?'<span class=tag>running</span>':'<span class=tag>not running here (set SCHEDULER=1)</span>'} <button data-click="schedRun('')">Run due jobs now</button>
  ${sc?sc.jobs.map(j=>`<div><small>${esc(j.name)} · every ${j.every_seconds}s · last ${esc(j.last_status||'never')} ${esc((j.last_finished||'').slice(0,19))} · next ${esc(String(j.next_due).slice(0,19))} <button data-click="schedRun('${j.name}')">Run</button></small></div>`).join(''):''}</div>
 <h3>Single sign-on (OpenID Connect)</h3><div class=card><small>Callback URL to register with the provider: <code>${esc(sso&&sso[0]?sso[0].callback_url:location.origin+'/sso/callback')}</code></small>
  ${(sso||[]).map(p=>`<div><b>${esc(p.name)}</b> <small>${esc(p.issuer)} · domains ${esc((p.allowed_domains||[]).join(', '))} · ${p.auto_create?'creates accounts as '+esc(p.default_role):'existing accounts only'}</small> <span class=tag>${p.enabled?'enabled':'disabled'}</span> <button data-click="ssoTest(${p.id})">Test</button> <button data-click="ssoToggle(${p.id},${!p.enabled})">${p.enabled?'Disable':'Enable'}</button> <button data-click="ssoDel(${p.id})">Delete</button></div>`).join('')}
  <div><input id=sn placeholder="name (button label)"><input id=si placeholder="issuer URL (https://...)"><input id=sc placeholder="client id"><input id=ss type=password placeholder="client secret"><input id=sd placeholder="allowed e-mail domains, comma separated"><select id=so>${oo()}</select><label><input type=checkbox id=sa>create accounts</label><button data-click="ssoAdd()">Add provider</button></div></div>
 <h3>Data retention and export</h3><div class=card><small>Never purged: ${esc(rt?rt.never_purged.join('; '):'')}.</small>
  ${rt?rt.policies.map(p=>`<div><b>${esc(p.label)}</b> keep <input id=rd_${p.key} type=number value=${p.days} min=${p.minimum_days} style="width:80px"> days <label><input type=checkbox id=re_${p.key} ${p.enabled?'checked':''}>purge automatically</label> <button data-click="retSave('${p.key}')">Save</button> <small>would remove now: ${rt.preview[p.key]?rt.preview[p.key].eligible:0}</small></div>`).join(''):''}
  <button data-click="retRun()">Purge now</button></div>
  <div class=card><b>Legal holds</b> <small>(suspend purging and erasure for an organisation)</small>
  ${rt?rt.holds.map(h=>`<div><small>${esc(h.org)} · ${esc(h.reason)} · ${h.released?'released':`<b>active</b> <button data-click="holdRel(${h.id})">Release</button>`}</small></div>`).join(''):''}
  <select id=hol>${oo()}</select><input id=hor placeholder="reason"><button data-click="holdAdd()">Place hold</button></div>
  <div class=card><b>Export an organisation's data</b> <select id=exo>${oo()}</select> <label><input type=checkbox id=exf>include files</label> <button data-click="dlOrgExport()">Download ZIP</button></div>
 <h3>Digital signature of certificates</h3><div class=card>${!sg?'':!sg.configured?`<span class=tag>not configured</span> <small>Certificate PDFs are issued unsigned. Set SIGNING_KEY_FILE and SIGNING_CERT_FILE (see docs/DEPLOY.md).${sg.required?' <b>Signing is required, so downloads fail until it is set up.</b>':''}</small>`
  :!sg.ok?`<span class=tag style="background:#b3261e;color:#fff">error</span> ${esc(sg.error)}`:`<span class=tag>${esc(sg.self_test||'')}</span> <b>${esc(sg.subject)}</b><br><small>issued by ${esc(sg.issuer)} · valid until ${esc(sg.not_after.slice(0,10))} (${sg.days_left} days) · SHA-256 ${esc(sg.sha256.slice(0,16))}… · time-stamping ${sg.timestamping?'on':'off'} · <a href="/pki/certificate">download certificate</a></small>${sg.warnings.map(w=>`<div style="color:#8a6d00"><small>⚠ ${esc(w)}</small></div>`).join('')}`}</div>
 <h3>File storage and virus scanning</h3><div class=card>${!sto?'':`<b>Storage:</b> <span class=tag>${esc(sto.storage.backend)}</span> <small>${esc(sto.storage.location)} · ${sto.storage.reachable?'reachable':'<b style="color:#b71c1c">NOT reachable</b>'}${sto.storage.encryption?' · encryption '+esc(sto.storage.encryption):''}</small><br>
  <b>Scanner:</b> <span class=tag>${esc(sto.scanner.engine)}</span> <small>${sto.scanner.engine=='clamav'?(sto.scanner.reachable?'connected · '+esc(sto.scanner.version||''):'<b style="color:#b71c1c">NOT reachable</b> · uploads are '+(sto.scanner.fail_open?'accepted unscanned':'refused')):esc(sto.scanner.note)}</small><br>
  <small>${Object.entries(sto.files).map(([k,v])=>`${esc(k)}: ${v}`).join(' · ')||'no files scanned yet'}</small> <button data-click="stoRescan()">Scan now</button>
  ${sto.flagged.map(f=>`<div style="border-top:1px solid #ddd;margin-top:6px"><span class=tag style="background:${f.status=='infected'?'#b71c1c':'#ef6c00'};color:#fff">${esc(f.status)}</span> ${esc(f.detail)} <small>${esc(f.sha256.slice(0,16))}… · used by ${f.references} record(s) ${f.purged?'· purged':''}</small>
   ${f.purged?'':`<button data-click="stoPurge('${f.sha256}')">Delete file</button>${f.status=='suspicious'?` <button data-click="stoAccept('${f.sha256}')">Accept after review</button>`:''}`}</div>`).join('')}`}</div>
 <h3>Recent audit</h3><div class=card><small>${au.map(a=>`${esc(a.at.slice(0,19))} ${esc(a.actor)} ${esc(a.action)} ${esc(a.entity)}`).join('<br>')}</small></div>`}
async function ssoAdd(){if(!required('sn','si','sc'))return;if(await api('/admin/sso-providers','POST',{name:$('sn').value,issuer:$('si').value,client_id:$('sc').value,client_secret:$('ss').value||null,allowed_domains:$('sd').value.split(',').map(x=>x.trim()).filter(Boolean),org_id:+$('so').value,auto_create:$('sa').checked,default_role:'consultant'}))adm()}
async function ssoTest(id){const r=await api('/admin/sso-providers/'+id+'/test','POST');if(r)alert(JSON.stringify(r))}
async function ssoToggle(id,en){const p=((await api('/admin/sso-providers'))||[]).find(x=>x.id==id);if(!p)return;if(await api('/admin/sso-providers/'+id,'PUT',{...p,client_secret:null,enabled:en}))adm()}
async function ssoDel(id){if(confirm('Delete this provider?')&&await api('/admin/sso-providers/'+id,'DELETE'))adm()}
async function retSave(k){if(await api('/admin/retention/'+k,'PUT',{days:+$('rd_'+k).value,enabled:$('re_'+k).checked}))adm()}
async function retRun(){const d=await api('/admin/retention/run','POST',{dry_run:true});if(!d)return;if(!confirm('This permanently deletes:\n'+JSON.stringify(d.result,null,1)+'\nContinue?'))return;const r=await api('/admin/retention/run','POST',{dry_run:false});if(r){alert(JSON.stringify(r.result));adm()}}
async function holdAdd(){if(!required('hor'))return;if(await api('/admin/legal-holds','POST',{org_id:+$('hol').value,reason:$('hor').value}))adm()}
async function holdRel(id){if(await api('/admin/legal-holds/'+id+'/release','POST'))adm()}
async function eraseUser(id){if(!confirm('Erase this person\'s identity? This cannot be undone.'))return;const r=await api('/users/'+id+'/anonymise','POST',{confirm:true});if(r){alert(r.note);adm()}}

function fwBar(sm){const tot=sm.points_available||1;const cols=['#2e7d32','#1565c0','#ef6c00','#6a1b9a','#00838f','#8d6e63','#c62828'];let i=0;
 const segs=Object.entries(sm.by_category).map(([k,v])=>`<div title="${esc(k)}: ${v} points" style="flex:${v};background:${cols[i++%cols.length]};color:#fff;font-size:11px;padding:2px 4px;overflow:hidden;white-space:nowrap">${esc(k)} ${v}</div>`).join('');
 const marks=sm.levels.map(l=>l.min_points>sm.points_available?'':`<div title="${esc(l.name)} from ${l.min_points}" style="position:absolute;left:${100*l.min_points/tot}%;top:-4px;bottom:-4px;border-left:2px solid #000"><span style="position:absolute;top:-16px;left:2px;font-size:11px;white-space:nowrap">${esc(l.name)} ${l.min_points}</span></div>`).join('');
 return `<div style="position:relative;margin:22px 0 8px"><div style="display:flex;height:22px">${segs}</div>${marks}</div><small>${sm.points_available} points available · ${sm.prerequisites} prerequisite(s) · ${sm.credits} credits</small>`}
function fwPanel(e){return `<div id=edsum>${fwBar(e.summary)}${e.problems.length?e.problems.map(p=>`<div style="color:${p.level=='error'?'#b71c1c':'#8a6d00'}"><small>${p.level=='error'?'✖':'⚠'} ${esc(p.credit?p.credit+': ':'')}${esc(p.message)}</small></div>`).join(''):'<div style="color:#2e7d32"><small>✔ no problems found</small></div>'}</div>`}
let FWC={};
async function fwEd(vid){screen('fw:'+vid);const e=await api('/framework-versions/'+vid+'/editor');if(!e)return;window.edv=vid;const ro=e.editable?'':'disabled';
 FWC={};e.credits.forEach(c=>FWC[c.id]=c);
 const cats=[...new Set(e.credits.map(c=>c.category))];
 $('out').innerHTML=`<button data-click="go('adm')">← Back to admin</button><h3>${esc(e.framework.name)} <span class=tag>${esc(e.framework.code)}</span> v${esc(e.version)} <span class=tag>${esc(e.state)}</span></h3>
 ${e.editable?'':'<div class=card><small>Published versions cannot be changed. Clone it to a new draft to make changes (or publish an addendum).</small> <input id=cln placeholder="new version label"><button data-click="fwClone()">Clone to draft</button></div>'}
 <div class=card><b>Details</b><br>Version <input id=ev ${ro} value="${esc(e.version)}" data-change="fwMetaVersion(this)" style="width:90px">
  Building types <input id=ebt ${ro} value="${esc((e.building_types||[]).join(', '))}" data-change="fwMetaTypes(this)">
  Validity (years, blank = no expiry) <input id=evy ${ro} type=number min=1 value="${e.validity_years??''}" data-change="fwMetaValidity(this)" style="width:70px">
  <label><input type=checkbox ${ro} ${e.requires_technical_review?'checked':''} data-change="fwMetaReview(this)">technical review required</label></div>
 <div class=card><b>Rating levels</b>${e.levels.map((l,i)=>`<div><input ${ro} value="${esc(l.name)}" data-change="fwLevel(${i},'name',this.value)"> from <input ${ro} type=number min=0 value="${l.min_points}" data-change="fwLevelPoints(${i},this)" style="width:70px"> points ${e.editable?`<button data-click="fwLevelDel(${i})">Remove</button>`:''}</div>`).join('')}
  ${e.editable?'<button data-click="fwLevelAdd()">Add level</button>':''}</div>
 <div class=card><b>Points</b>${fwPanel(e)}</div>
 ${cats.map(k=>`<div class=card><b>${esc(k)}</b>${e.credits.filter(c=>c.category==k).map(c=>`<div><input ${ro} value="${esc(c.code)}" style="width:90px" data-change="fwCr(${c.id},'code',this.value)"> <input ${ro} value="${esc(c.name)}" style="width:280px" data-change="fwCr(${c.id},'name',this.value)">
   <input ${ro} value="${esc(c.category)}" style="width:110px" data-change="fwCr(${c.id},'category',this.value)"> <label><input type=checkbox ${ro} ${c.mandatory?'checked':''} data-change="fwCrMandatory(${c.id},this)">prerequisite</label>
   <input ${ro} type=number min=0 step=0.5 value="${c.max_points}" style="width:70px" data-change="fwCrMax(${c.id},this)"> pts ${c.condition?'<span class=tag>conditional</span>':''}${c.paths?'<span class=tag>'+c.paths.length+' paths</span>':''} ${e.editable?`<button data-click="fwRules(${c.id})">Rules</button> <button data-click="fwCrDel(${c.id})">Remove</button>`:''}</div>`).join('')}</div>`).join('')}
 ${e.editable?`<div class=card><b>Add a credit</b><br><input id=nc_code placeholder="code" style="width:90px"><input id=nc_name placeholder="name" style="width:280px"><input id=nc_cat placeholder="category" list=catl style="width:110px"><datalist id=catl>${cats.map(k=>`<option>${esc(k)}</option>`).join('')}</datalist>
   <label><input type=checkbox id=nc_man>prerequisite</label><input id=nc_pts type=number min=0 step=0.5 value=1 style="width:70px"> pts <button data-click="fwCrAdd()">Add</button></div>
  <div class=card><button data-click="fwPub()">Publish this version</button> <button data-click="fwDiscard()">Discard draft</button> <small>Publishing is refused while errors remain.</small></div>`:''}`}
async function fwRefresh(){const e=await api('/framework-versions/'+edv+'/editor');if(e)fwEd(edv)}
async function fwMeta(b){const r=await api('/framework-versions/'+edv+'/meta','PUT',b);if(r)fwRefresh()}
async function fwLevel(i,k,v){const e=await api('/framework-versions/'+edv+'/editor');if(!e)return;const lv=e.levels.map(l=>({...l}));lv[i][k]=v;fwMeta({levels:lv})}
async function fwLevelDel(i){const e=await api('/framework-versions/'+edv+'/editor');if(!e)return;fwMeta({levels:e.levels.filter((_,j)=>j!=i)})}
async function fwLevelAdd(){const e=await api('/framework-versions/'+edv+'/editor');if(!e)return;fwMeta({levels:[...e.levels,{name:'New level',min_points:(Math.max(0,...e.levels.map(l=>l.min_points))||0)+10}]})}
async function fwRules(id){const c=FWC[id]||{};const s=prompt('Rules as JSON. condition: {"categories":[],"min_area":0,"max_area":0,"min_floors":0,"max_floors":0,"stages":[]}  paths: [{"code":"A","name":"..","max_points":0},...]. Empty clears.',JSON.stringify({condition:c.condition||undefined,paths:c.paths||undefined}));if(s===null)return;
 let o={};if(s.trim()&&s.trim()!='{}'){try{o=JSON.parse(s)}catch(e){return alert('Not valid JSON')}}
 const b={clear_condition:!o.condition,clear_paths:!o.paths};if(o.condition)b.condition=o.condition;if(o.paths)b.paths=o.paths;const r=await api('/framework-versions/'+edv+'/credits/'+id,'PUT',b);if(r)fwRefresh()}
async function fwCr(id,k,v){const r=await api('/framework-versions/'+edv+'/credits/'+id,'PUT',{[k]:v});fwRefresh()}
async function fwCrDel(id){if(await api('/framework-versions/'+edv+'/credits/'+id,'DELETE'))fwRefresh()}
async function fwCrAdd(){if(!required('nc_code','nc_name','nc_cat','nc_pts'))return;if(await api('/framework-versions/'+edv+'/credits','POST',{code:$('nc_code').value,name:$('nc_name').value,category:$('nc_cat').value,mandatory:$('nc_man').checked,max_points:+$('nc_pts').value||0}))fwRefresh()}
async function fwClone(){if(!required('cln'))return;const v=$('cln').value.trim();const r=await api('/framework-versions/'+edv+'/clone','POST',{version:v});if(r){edv=r.version_id;fwRefresh()}}
async function fwPub(){if(!confirm('Publish? A published version can no longer be edited.'))return;if(await api('/framework-versions/'+edv+'/publish','POST')){fwRefresh()}}
async function fwDiscard(){if(!confirm('Discard this draft?'))return;if(await api('/framework-versions/'+edv,'DELETE'))adm()}
async function chkPdf(){const f=$('chk').files[0];if(!f)return alert('Choose a PDF first');const b=await new Promise(r=>{const x=new FileReader();x.onload=()=>r(x.result.split(',')[1]);x.readAsDataURL(f)});
 const r=await fetch('/verify-pdf',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({content_base64:b})});const j=await r.json();if(!r.ok){$('chkout').innerHTML='<div style="color:#b71c1c">'+esc(j.detail)+'</div>';return}
 $('chkout').innerHTML=`<div style="color:${j.ok?'#2e7d32':'#b71c1c'}"><b>${j.ok?'✔ Signature intact':'✖ '+(j.signed?'Signature problem':'Not digitally signed')}</b></div>`+j.signatures.map(x=>`<small>${esc(x.signer||'')} · ${x.intact?'content unchanged':'CONTENT ALTERED'} · ${x.covers_whole_file?'nothing added after signing':'changed after signing'} · ${x.trusted?'signer trusted by this platform':'signer not trusted'} · signed ${esc(x.signed_at||'?')} (${esc(x.time_source||'')})</small><br>`).join('')+j.certificates_named.map(c=>`<div>Register: <b>${esc(c.number)}</b> — ${esc(c.status)}${c.rating?' · '+esc(c.rating):''}</div>`).join('')+`<small>${esc(j.advice)}</small>`}
async function stoRescan(){const r=await api('/admin/storage/rescan','POST',{limit:200});if(r){alert(JSON.stringify(r));adm()}}
async function stoPurge(h){if(confirm('Permanently delete this file? Records that refer to it will show it as missing.')&&await api('/admin/storage/'+h+'/purge','POST'))adm()}
async function stoAccept(h){if(confirm('Accept this PDF after reviewing it? It will be treated as clean.')&&await api('/admin/storage/'+h+'/accept','POST'))adm()}
async function invite(id){const r=await api('/users/'+id+'/invite','POST');if(!r)return;alert(r.emailed?'Invitation e-mailed.':'No e-mail is set up. Give this link to the user:\n\n'+location.origin+r.link.replace(/^https?:\/\/[^/]*/,''))}
async function mailRun(){const r=await api('/admin/outbox/run','POST');if(r){alert(JSON.stringify(r));adm()}}
async function mailTest(){const r=await api('/admin/email-test','POST',{});if(r)alert('Sent to '+r.sent_to)}
async function mailRetry(id){if(await api('/admin/outbox/'+id+'/retry','POST'))adm()}
async function schedRun(job){const r=await api('/admin/scheduler/run','POST',job?{job}:{});if(r){alert(r.results.map(x=>x.job+': '+(x.ran?x.status:'not due')).join('\n'));adm()}}
async function addOrg(){if(!required('on'))return;if(await api('/orgs','POST',{name:$('on').value,type:$('ot').value}))adm()}
async function addUser(){if(!required('ne'))return;if(!/^\S+@\S+$/.test($('ne').value.trim()))return fieldErr('ne','Type an e-mail address.');if(await api('/users','POST',{email:$('ne').value,role:$('nr').value,org_id:+$('no').value,password:$('np').value||null}))adm()}
async function saveUser(id){if(await api('/users/'+id,'PUT',{role:$('r'+id).value,org_id:+$('o'+id).value}))adm()}
async function resetPw(id){const p=askText('New password (min 10 characters)',10);if(await api('/users/'+id,'PUT',{password:p}))alert('Password reset; user signed out')}
async function userAct(id,a){if(await api('/users/'+id+'/'+a,'POST'))adm()}
async function pubFw(v){if(confirm('Publish? Published versions are immutable.')&&await api('/framework-versions/'+v+'/publish','POST'))adm()}
async function addFw(){let b;try{b=JSON.parse($('fwj').value)}catch(e){return alert('Invalid JSON')}if(await api('/frameworks','POST',b))adm()}
async function port(){const d=await api('/dashboard/portfolio');if(!d)return;const T=d.totals,kv=m=>Object.entries(m).map(([k,v])=>`<span class=tag>${esc(nice(k))}: ${v}</span> `).join('')||'–';
 const tile=(l,v)=>`<div class=card style="display:inline-block;min-width:130px;margin-right:6px"><small>${l}</small><br><b style="font-size:20px">${v}</b></div>`;
 $('out').innerHTML=`<h3>Portfolio · ${esc(d.scope)}</h3><small>as of ${esc(d.as_of)}</small><br>
 <button data-click="dl('/reports/portfolio.pdf','portfolio-report.pdf')">Download PDF</button> <button data-click="dl('/reports/portfolio.xlsx','portfolio-report.xlsx')">Download Excel</button><br>
 ${tile('Buildings',T.buildings)}${tile('Built-up m²',T.built_up_area)}${tile('Active certificates',T.certified_active)}${tile('Average EUI',T.avg_eui??'–')}${tile('Open observations',T.open_observations)}${tile('Open NCs',T.open_non_conformances)}${tile('Expired evidence',T.expired_evidence)}
 <div class=card><b>Stage</b> ${kv(d.by_stage)}<br><b>Ratings</b> ${kv(d.ratings)}<br><b>Certificates</b> ${kv(d.certificate_status)}<br><b>Applications</b> ${kv(d.application_status)}</div>
 <h3>Expiring / expired certificates</h3>${d.expiring.length?d.expiring.map(x=>`<div class="card warn">${esc(x.number)} · ${esc(x.building)} · ${esc(x.valid_until)} (${x.days_left<0?'expired '+(-x.days_left)+' d ago':x.days_left+' d left'})</div>`).join(''):'<div class=card>None within 90 days.</div>'}
 <h3>Buildings</h3>${d.buildings.map(r=>`<div class=card data-click="bprofile(${r.id})" style="cursor:pointer"><b>${esc(r.name)}</b> <span class=tag>${esc(r.code)}</span> <small>${esc(nice(r.stage))}</small><br>
  <small>${r.certificate?esc(r.certificate.rating)+' ('+esc(r.certificate.status)+(r.certificate.valid_until?' until '+esc(r.certificate.valid_until):'')+')':'No certificate'} · ${r.application?esc(r.application.status):'no application'}</small><br>
  <small>${Object.entries(r.indicators).map(([k,v])=>esc(nice(k))+': '+v[0]+' '+esc(v[1])).join(' · ')||'no indicators yet'}</small><br>
  <small>${r.open_observations} obs · ${r.expired_evidence} expired evidence · ${r.open_non_conformances} NCs</small></div>`).join('')}`}
let BILLS={};
async function met(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const [ms,cs,al,ru,ks,sv,tf]=await Promise.all([api(`/buildings/${bid}/meters`),api(`/buildings/${bid}/consumption`),api(`/buildings/${bid}/alerts?status=open`),api(`/buildings/${bid}/alert-rules`),['owner','consultant','admin'].includes(window.role)?api(`/buildings/${bid}/ingest-keys`):[],api(`/buildings/${bid}/ops-reports`),api(`/buildings/${bid}/tariffs`)]);if(!ms)return;
 const KINDS=['electricity','solar','gas','water','recycled_water'];
 const spark=(ser)=>{const mx=Math.max(1,...ser.map(x=>x.value));return `<div style="display:flex;align-items:flex-end;height:46px;gap:2px">${ser.map(x=>`<div title="${esc(x.month)}: ${x.value}" style="flex:1;background:${x.value?'#1f6e4a':'#c33'};height:${Math.max(2,x.value/mx*46)}px"></div>`).join('')}</div>`};
 $('out').innerHTML=`<h3>Meters</h3>`+pick+`${ms.map(m=>`<div class=card><b>${esc(m.name)}</b> <span class=tag>${esc(low(m.kind))}</span> <small>${esc(m.unit)} · ${m.readings} readings · to ${esc(m.last_period_end||'–')}${m.active?'':' · retired'}</small><br>
  ${m.active?`<span data-r="${OPS}"><button data-click="addCsv(${m.id})">Paste CSV</button> <button data-click="addRead(${m.id})">Add reading</button> <button data-click="retire(${m.id})">Retire</button></span>`:''}</div>`).join('')||'<div class=card>No meters yet.</div>'}
 <div class=card data-r="${OPS}"><input id=mn placeholder="Meter name"><select id=mk>${KINDS.map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select><button data-click="addMeter()">Add meter</button></div>
 <h3>Consumption${cs.window?' · '+esc(cs.window.start)+' to '+esc(cs.window.end):''}</h3>${(cs.notes||[]).map(n=>`<div class="card warn">${esc(n)}</div>`).join('')}
 ${Object.entries(cs.kinds||{}).map(([k,v])=>`<div class=card><b>${esc(nice(k))}</b> ${v.total} ${esc(v.unit)} <small>· coverage ${Math.round(v.coverage*100)}%${v.estimated_readings?' · '+v.estimated_readings+' estimated':''}</small>${spark(v.series)}
  ${v.anomalies.map(a=>`<small class=tag>${esc(a.month)} ${esc(low(a.kind))}</small>`).join(' ')}</div>`).join('')}
 ${cs.indicators_ready&&Object.keys(cs.indicators_ready).length?`<div class=card><b>Measured indicators ready:</b> ${Object.keys(cs.indicators_ready).map(k=>esc(low(k))).join(', ')} <button data-r="${OPS}" data-click="recInd()">Save as measured results</button></div>`:''}
 <h3>Monthly operations reports</h3><div class=card><input id=opm type=month value="${new Date(Date.now()-30*864e5).toISOString().slice(0,7)}"> <button data-click="opsView()">View</button> <button data-click="dlOpsReport()">PDF</button>
  <div id=opsout></div>${(sv||[]).map(r=>`<div><small>${esc(r.month)} snapshot <button data-click="dl('/ops-reports/${r.id}.pdf','operations-${esc(r.month)}.pdf')">PDF</button></small></div>`).join('')}</div>
 <h3>Bills &amp; tariffs</h3><div class=card>${ms.map(m=>`<div><small><b>${esc(m.name)}</b> <button data-r="${OPS}" data-click="addBill(${m.id})">Upload bill</button> <button data-click="showBills(${m.id})">List</button></small></div>`).join('')}<div id=billout></div></div>
 <div class=card><b>Tariffs</b>${(tf||[]).map(x=>`<div><small>${esc(nice(x.kind))} · ${esc(x.name)} · ${esc(x.effective_from)} → ${esc(x.effective_to||'open')} · fixed ${x.fixed_monthly} ${esc(x.currency)} · ${x.slabs.map(s=>esc(s.up_to??'rest')+'@'+esc(s.rate)).join(', ')}${x.tou_periods?' · TOU '+x.tou_periods.map(p=>esc(p.name)+' '+esc(p.start_hour)+'-'+esc(p.end_hour)+'@'+esc(p.rate)).join(', '):''}${x.demand_rate!=null?' · demand '+x.demand_rate+'/kW ('+x.demand_interval_minutes+' min)':''} ${x.effective_to?'':`<button data-r="owner,consultant,admin" data-click="endTariff(${x.id})">End</button>`}</small></div>`).join('')||'<small>No tariffs yet.</small>'}
  <br><button data-r="owner,consultant,admin" data-click="addTariff()">Add tariff</button> <button data-click="showCosts()">Cost summary (12 months)</button><div id=costout></div></div>
 <h3>Alerts</h3>${(al||[]).map(a=>`<div class="card warn">${esc(a.message)}<br><small>${esc(a.raised)}</small> <button data-r="${OPS}" data-click="resAlert(${a.id})">Resolve</button></div>`).join('')||'<div class=card>No open alerts.</div>'}
 <div class=card><b>Alert rules</b>${(ru||[]).filter(r=>r.active).map(r=>`<div><small>${esc(nice(r.kind))} · ${r.threshold} (${esc(r.unit)}) ${r.meter_id?'· meter '+r.meter_id:'· all meters'} <button data-r="${OPS}" data-click="delRule(${r.id})">Remove</button></small></div>`).join('')}
  <div data-r="${OPS}"><select id=rk><option value=no_data>No data (hours)</option><option value=daily_max>Daily maximum (units a day)</option><option value=daily_spike>Daily spike (times the usual day)</option></select><input id=rt type=number placeholder="Threshold"><button data-click="addRule()">Add rule</button></div></div>
 ${['owner','consultant','admin'].includes(window.role)?`<div class=card><b>BMS / IoT feed keys</b>${(ks||[]).map(k=>`<div><small>${esc(k.name)} · ${esc(k.prefix)}… ${k.revoked?'(revoked)':`<button data-click="revKey(${k.id})">Revoke</button>`} · last used ${esc(k.last_used||'never')}</small></div>`).join('')}
  <input id=kn placeholder="gateway name"><button data-click="addKey()">Create key</button><br><small>Gateway sends POST /ingest/samples with header X-Ingest-Key and {"samples":[{"meter":"name","ts":"ISO-8601","value":kWh}]}</small></div>`:''}`}
async function opsView(){const r=await api(`/buildings/${bid}/ops-report?month=`+$('opm').value);if(!r)return;
 $('opsout').innerHTML=Object.entries(r.kinds).map(([k,v])=>`<div><b>${esc(nice(k))}</b> ${v.total} ${esc(v.unit)} <small>${v.change_vs_previous_pct!=null?'· '+v.change_vs_previous_pct+'% vs previous month':''} ${v.change_vs_last_year_pct!=null?'· '+v.change_vs_last_year_pct+'% vs last year':''} · coverage ${Math.round(v.coverage*100)}%</small></div>`).join('')+(Object.entries(r.indicators).map(([k,v])=>`<div><small>${esc(nice(k))}: ${v}</small></div>`).join(''))+r.notes.map(n=>`<div class="card warn">${esc(n)}</div>`).join('')||'No data.'}
async function billSend(id,f){const bill_number=askText('Bill number'),period_start=askDate('Billing period start (YYYY-MM-DD)'),period_end=askDate('Billing period end (YYYY-MM-DD)'),units=askNum('Units consumed (kWh or kL)'),amount=askNum('Amount billed');
 const create_reading=confirm('Also record the units as a meter reading for this period?\n\nOK: record the bill and the reading. Cancel: record the bill only.');
 if(await api(`/meters/${id}/bills`,'POST',{bill_number,period_start,period_end,units,amount,filename:f.name,content_base64:await b64of(f),create_reading}))met()}
function addBill(id){const inp=document.createElement('input');inp.type='file';inp.accept='application/pdf,image/*';inp.onchange=()=>{const f=inp.files[0];if(f)billSend(id,f).catch(fail)};inp.click()}
async function showBills(id){const bs=await api(`/meters/${id}/bills`)||[];BILLS={};bs.forEach(b=>BILLS[b.id]=b.filename);$('billout').innerHTML=bs.map(b=>`<div><small>${esc(b.bill_number)} · ${esc(b.period_start)}→${esc(b.period_end)} · ${b.units} units · ${b.amount} ${esc(b.currency)} <button data-click="billFile(${b.id})">File</button></small></div>`).join('')||'<small>No bills.</small>'}
function billFile(id){return dl(`/bills/${id}/file`,BILLS[id]||'bill')}
async function addTariff(){const kind=askText('Utility: electricity, gas, water or recycled water').toLowerCase().replace(/ /g,'_');if(!['electricity','gas','water','recycled_water'].includes(kind))stop('The utility must be electricity, gas, water or recycled water.');
 const name=askText('Tariff name'),effective_from=askDate('Effective from (YYYY-MM-DD)');
 const raw=askText('Slabs as "limit@rate" separated by commas; last one just a rate. Example: 100@5,300@7,10  (first 100 units at 5, up to 300 at 7, the rest at 10)'),fixed_monthly=askNum('Fixed monthly charge (0 if none)','0');
 const parts=raw.split(',').map(x=>x.trim()),slabs=parts.map((p,i)=>{const q=p.split('@'),last=i==parts.length-1;if(q.length!=(last?1:2)||q.some(v=>num(v)===null))stop(`Could not read the slab "${p}".`);return last?{up_to:null,rate:num(q[0])}:{up_to:num(q[0]),rate:num(q[1])}});
 let extra={};if(kind=='electricity'&&confirm('Add time-of-use periods and/or a demand charge? (needs interval data from a BMS feed)')){
  const tp=ask('Time-of-use periods as name:start-end@rate, comma separated (hours 0-24, local time). Example: peak:18-22@10,night:22-6@3 . The slab rate above applies to all other hours. Leave blank for none.');
  if(tp)extra.tou_periods=tp.split(',').map(x=>{const m=x.trim().match(/^(\w+):(\d+)-(\d+)@([\d.]+)$/);return m?{name:m[1],start_hour:+m[2],end_hour:+m[3],rate:+m[4]}:null});
  if(extra.tou_periods&&extra.tou_periods.includes(null))stop('Could not read the periods.');
  const dr=askNum('Demand charge per kW of peak demand (blank for none)','',true);if(dr!==null){extra.demand_rate=dr;extra.demand_interval_minutes=askNum('Demand interval minutes (15, 30 or 60)','30')}
  extra.utc_offset_minutes=askNum('Local time offset from UTC in minutes (India = 330)','330')}
 if(await api(`/buildings/${bid}/tariffs`,'POST',{kind,name,effective_from,slabs,fixed_monthly,...extra}))met()}
async function endTariff(id){const d=askDate('Last day this tariff applies (YYYY-MM-DD)');if(await api(`/tariffs/${id}/end`,'POST',{effective_to:d}))met()}
async function showCosts(){const r=await api(`/buildings/${bid}/costs`);if(!r)return;$('costout').innerHTML=`<div><b>${esc(r.from_month)} to ${esc(r.to_month)}: ${r.total}</b> ${r.cost_per_m2!=null?'('+r.cost_per_m2+' per m²)':''}</div>`+Object.entries(r.totals_by_utility).map(([k,v])=>`<div><small>${esc(nice(k))}: ${v}</small></div>`).join('')+`<small>${esc(r.note)}</small>`}
const NZC={achieved:'#1f6e4a',achieved_with_offsets:'#7a9a2a',near:'#c98a00',not_met:'#b33',no_data:'#888'};
async function nz(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const q=window.matq||'';const [r,h,mk,cat,bom,sm]=await Promise.all([api(`/buildings/${bid}/net-zero`),api(`/buildings/${bid}/net-zero/history`),api('/materials/kinds'),api('/materials?q='+encodeURIComponent(q)),api(`/buildings/${bid}/materials`),api(`/buildings/${bid}/materials-summary`)]);if(!r||!sm)return;
 const D=r.dimensions,O=r.overall,names={energy:'Energy',water:'Water',waste:'Waste',carbon:'Operational carbon'};
 $('out').innerHTML=`<h3>Net-zero evaluation</h3>`+pick+`<div class=card><b>${esc(nice(O.status))}</b> · ${esc(O.summary)} ${O.offset_reliant?'<span class=tag>relies on offsets</span>':''}
  <div style="display:flex;gap:8px;flex-wrap:wrap;margin:8px 0">${Object.entries(D).map(([k,v])=>`<div style="flex:1;min-width:170px;border-left:5px solid ${NZC[v.status]};padding:4px 8px;background:#f6f8f6"><b>${names[k]}</b><br>${esc(nice(v.status))}${v.value!=null?`<br><b>${v.value}</b> <small>${esc(v.unit)}</small>`:''}
   <br><small>${esc(v.gap||v.detail||'')}</small><br><small style="color:#666">${esc(v.source||'')}</small></div>`).join('')}</div>
  ${r.embodied_carbon?`<small>Embodied carbon (reported separately): ${r.embodied_carbon.total_tco2e} tCO2e${r.embodied_carbon.intensity_kgco2e_per_m2?' · '+r.embodied_carbon.intensity_kgco2e_per_m2+' kgCO2e/m²':''} · ${esc(r.embodied_carbon.source)}</small><br>`:''}
  <details><summary>How each dimension is judged</summary>${Object.entries(r.criteria).map(([k,v])=>`<div><small><b>${names[k]}:</b> ${esc(v)}</small></div>`).join('')}</details>
  <button data-click="nzWhatIf(false)">What-if (manual figures)</button> <button data-r="${OPS}" data-click="nzWhatIf(true)">Record snapshot</button>
  ${h.length?`<div><small>History: ${h.slice(0,6).map(x=>esc(x.at.slice(0,10))+' '+esc(low(x.overall))).join(' · ')}</small></div>`:''}</div>
 <h3>Materials</h3><div class=card>${sm.lines?`${sm.lines} line(s) · <b>${sm.total_tco2e} tCO2e</b> ${sm.intensity_kgco2e_per_m2?'· '+sm.intensity_kgco2e_per_m2+' kgCO2e/m²':''} · ${Object.entries(sm.by_stage_tco2e).map(([k,v])=>`<span class=tag>${esc(k)} ${v}</span>`).join('')}
  ${sm.recycled_content?`<span class=tag>recycled ${sm.recycled_content.pct_by_mass}%</span>`:''}${Object.entries(sm.data_quality).filter(([k,v])=>v).map(([k,v])=>`<span class=tag>${esc(nice(k))}: ${v}</span>`).join('')}
  ${sm.flags.map(f=>`<div class=high><small>${esc(f)}</small></div>`).join('')}<button data-r="${OPS}" data-click="recBom()">Save as indicator</button>`:'No bill of quantities yet.'}</div>
 ${bom.map(l=>`<div class=card><small><b>${esc(l.material)}</b> ${l.quantity} ${esc(l.unit)} · ${esc(l.element||'–')} · ${esc(low(l.epd_state))} ${l.invoice_ref?'· '+esc(l.invoice_ref):''}</small> <button data-r="${OPS},contractor" data-click="delBom(${l.id})">Remove</button></div>`).join('')}
 <div class=card data-r="${OPS},contractor"><b>Add to bill of quantities</b><br><select id=bm>${cat.map(m=>`<option value=${m.id}>${esc(m.name)} (${esc(m.unit)}, ${m.gwp_a1_a3} kgCO2e · ${esc(m.epd_state)})</option>`).join('')}</select> <input id=bq type=number step=any placeholder="quantity" style="width:90px"> <input id=be placeholder="element"> <input id=bi placeholder="invoice ref"> <button data-click="addBom()">Add</button></div>
 <h3>Material catalogue</h3><div class=card><input id=mq placeholder="search" value="${esc(q)}"> <button data-click="setMatq()">Search</button>
  <small>${cat.length} shown</small>${cat.slice(0,12).map(m=>`<div><small><b>${esc(m.name)}</b> <span class=tag>${esc(m.category)}</span> ${m.gwp_a1_a3} kgCO2e/${esc(m.unit)} · ${esc(m.source)} · ${esc(m.epd_state)} ${m.supplier?'· '+esc(m.supplier):''}</small></div>`).join('')}</div>
 <div class=card data-r="admin,owner,consultant"><b>New material</b><br><input id=mn2 placeholder="name"> <select id=mc>${mk.categories.map(x=>`<option>${x}</option>`).join('')}</select> <select id=mu>${mk.units.map(x=>`<option>${x}</option>`).join('')}</select>
  <input id=mg type=number step=any placeholder="A1-A3 kgCO2e/unit" style="width:130px"> <input id=ms placeholder="supplier"> <select id=msrc aria-label="Data source">${mk.sources.map(x=>`<option value="${esc(x)}">${esc(nice(x))}</option>`).join('')}</select>
  <input id=men placeholder="EPD number"> <input id=mev type=date title="EPD valid until"> <label><input id=mevf type=checkbox> third-party verified</label> <button data-click="addMat()">Add</button></div>`}
async function nzWhatIf(rec){const body={record:rec},e=askNum('Energy: on-site renewable generation kWh/yr (leave empty to use recorded data)','',true);
 if(e!==null)body.energy={generation_kwh:e,grid_kwh:askNum('Grid-supplied kWh/yr')};
 const c=askNum('Operational carbon: gross tCO2e/yr (leave empty to use recorded data)','',true);if(c!==null)body.carbon={gross_tco2e:c,offsets_tco2e:askNum('Offsets tCO2e/yr','0')};
 const r=await api(`/buildings/${bid}/net-zero`,'POST',body);if(r){alert('Overall: '+low(r.overall.status)+'\n'+r.overall.summary+'\n\n'+Object.entries(r.dimensions).map(([k,v])=>nice(k)+': '+low(v.status)+(v.value!=null?' ('+v.value+' '+v.unit+')':'')).join('\n'));if(rec)nz()}}
async function addBom(){if(!required('bm','bq'))return;if(await api(`/buildings/${bid}/materials`,'POST',{material_id:+$('bm').value,quantity:+$('bq').value,element:$('be').value||null,invoice_ref:$('bi').value||null}))nz()}
async function delBom(id){if(await api(`/buildings/${bid}/materials/${id}`,'DELETE'))nz()}
const savedMsg=r=>'Saved: '+Object.entries(r||{}).map(([k,v])=>nice(k)+' '+(v&&typeof v=='object'?(v.value??JSON.stringify(v))+' '+(v.unit||''):v)).join(', ');
async function recBom(){const r=await api(`/buildings/${bid}/materials-summary/record`,'POST');if(r)alert(savedMsg(r.recorded||r))}
async function addMat(){if(!required('mn2','mg'))return;const src=$('msrc').value;if(await api('/materials','POST',{name:$('mn2').value,category:$('mc').value,unit:$('mu').value,gwp_a1_a3:+$('mg').value,supplier:$('ms').value||null,source:src,epd_number:$('men').value||null,epd_valid_until:$('mev').value||null,epd_verified:$('mevf').checked&&src=='epd'}))nz()}
async function ww(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const [wk,wb,sk,ws,wl]=await Promise.all([api('/water/kinds'),api(`/buildings/${bid}/water-balance`),api('/waste/kinds'),api(`/buildings/${bid}/waste-summary`),api(`/buildings/${bid}/waste`)]);if(!wb||!ws)return;
 const mo=new Date().toISOString().slice(0,7),I=wb.indicators||{},wi=ws.indicator;
 const grp=(t,o)=>`<b>${t}</b><br>`+Object.entries(o).map(([k,l])=>`<label style="display:inline-block;width:46%;font-size:12px">${esc(l)} <input id=wk_${k} type=number step=any style="width:70px"></label>`).join('');
 $('out').innerHTML=`<h3>Water balance</h3>`+pick+`<div class=card>${wb.months_covered?`${wb.months_covered} month(s) · supply ${wb.supply_kl} kL · use ${wb.use_kl} kL · fresh ${wb.fresh_kl} kL
  ${I.freshwater_intensity?`<span class=tag>freshwater ${I.freshwater_intensity.value} ${esc(I.freshwater_intensity.unit)}</span>`:''}${I.alternative_source_share_pct!=null?`<span class=tag>alternative sources ${I.alternative_source_share_pct}%</span>`:''}${I.wastewater_reuse?`<span class=tag>wastewater reuse ${I.wastewater_reuse.value}%</span>`:''}
  ${wb.flags.map(f=>`<div class=high><small>${esc(f)}</small></div>`).join('')}${wb.notes.map(f=>`<div><small>${esc(f)}</small></div>`).join('')}
  <table style="width:100%;font-size:12px"><tr><th align=left>Month</th><th>Supply</th><th>Use</th><th>Unaccounted</th></tr>${wb.months.map(m=>`<tr><td>${esc(m.month)}</td><td align=center>${m.supply_kl}</td><td align=center>${m.use_kl}</td><td align=center>${m.unaccounted_kl}</td></tr>`).join('')}</table>
  <button data-r="${OPS}" data-click="recWater()">Save as indicators</button>`:'No water data yet.'}</div>
 <div class=card data-r="${OPS}"><b>Enter a month (kL)</b> <input id=wmo value="${mo}" style="width:80px"><br>${grp('Sources',wk.sources)}<br>${grp('Uses',wk.uses)}<br>${grp('Wastewater',wk.wastewater)}<br><button data-click="saveWater()">Save month</button></div>
 <h3>Waste register</h3><div class=card>${ws.entries?`${ws.total_kg} kg in ${ws.entries} consignment(s)${wi?` <span class=tag>diversion ${wi.value}%</span>`:''}${ws.hazardous_kg?` <span class=tag>hazardous ${ws.hazardous_kg} kg</span>`:''}
  ${ws.flags.map(f=>`<div class=high><small>${esc(f)}</small></div>`).join('')}${ws.notes.map(f=>`<div><small>${esc(f)}</small></div>`).join('')}
  <div>${Object.entries(ws.by_stream).map(([k,v])=>`<span class=tag>${esc(nice(k))}: ${v.kg} kg${v.diversion_pct!=null?' ('+v.diversion_pct+'% diverted)':''}</span>`).join(' ')}</div>
  <button data-r="${OPS}" data-click="recWaste()">Save as indicator</button> <button data-click="wasteCsv()">Download CSV</button>`:'No waste recorded yet.'}</div>
 ${wl.slice(-15).reverse().map(x=>`<div class=card><small>${esc(x.date)} · ${esc(low(x.phase))} · <b>${esc(low(x.stream))}</b> → ${esc(low(x.destination))} · ${x.kg} kg · ${esc(x.hauler||'no hauler')} ${x.ticket_ref?'· '+esc(x.ticket_ref):''}</small> <button data-r="${OPS},contractor" data-click="voidWaste(${x.id})">Void</button></div>`).join('')}
 <div class=card data-r="${OPS},contractor"><b>Add consignment</b><br><input id=wd type=date value="${new Date().toISOString().slice(0,10)}"> <select id=wph>${sk.phases.map(x=>`<option value="${x}">${esc(nice(x))}</option>`).join('')}</select>
  <select id=wst>${Object.keys(sk.streams).map(x=>`<option value=${x}>${esc(sk.streams[x])}</option>`).join('')}</select> <select id=wde>${sk.destinations.map(x=>`<option value="${x}">${esc(nice(x))}</option>`).join('')}</select>
  <input id=wkg type=number step=any placeholder="kg" style="width:80px"> <input id=wha placeholder="hauler"> <input id=wti placeholder="ticket / manifest"> <button data-click="addWaste()">Add</button></div>`}
async function saveWater(){if(!required('wmo'))return;const values={};document.querySelectorAll('[id^=wk_]').forEach(e=>{if(e.value!=='')values[e.id.slice(3)]=+e.value});if(!Object.keys(values).length)return alert('Enter at least one figure.');if(await api(`/buildings/${bid}/water/${$('wmo').value}`,'PUT',{values}))ww()}
async function recWater(){const r=await api(`/buildings/${bid}/water-balance/record`,'POST');if(r)alert(savedMsg(r.recorded))}
async function addWaste(){if(!required('wd','wkg'))return;if(await api(`/buildings/${bid}/waste`,'POST',{date:$('wd').value,phase:$('wph').value,stream:$('wst').value,destination:$('wde').value,kg:+$('wkg').value,hauler:$('wha').value||null,ticket_ref:$('wti').value||null}))ww()}
async function voidWaste(id){const reason=askText('Reason for voiding (at least 5 characters)',5);if(await api('/waste/'+id+'/void','POST',{reason}))ww()}
async function recWaste(){const r=await api(`/buildings/${bid}/waste-summary/record`,'POST');if(r)alert('Diversion '+r.waste_diversion+'% saved')}
async function wasteCsv(){await dl(`/buildings/${bid}/waste.csv`,'waste-register.csv')}
async function ieq(){const pick=await buildingPicker();if(!bid){$('out').innerHTML=pick;return}
 const [ss,r,lim]=await Promise.all([api(`/buildings/${bid}/sensors`),api(`/buildings/${bid}/ieq?days=${window.ieqDays||30}`),api(`/buildings/${bid}/ieq-limits`)]);if(!ss)return;
 const KS=Object.keys(lim||{}),bar=p=>`<div style="background:#eee;height:8px;border-radius:4px"><div style="width:${p}%;height:8px;border-radius:4px;background:${p>=95?'#1f6e4a':p>=80?'#e0a800':'#c33'}"></div></div>`;
 $('out').innerHTML=`<h3>Air quality &amp; comfort</h3>`+pick+`<div class=card>Window: <select aria-label="Window in days" data-change="setIeqDays(this)">${[7,30,90].map(d=>`<option ${d==(window.ieqDays||30)?'selected':''}>${d}</option>`).join('')}</select> days
  ${Object.entries(r.kinds).map(([k,v])=>`<div style="margin-top:8px"><b>${esc(nice(k))}</b> ${v.within_limits_pct}% within limits <small>(${esc(v.limit.min??'')}${v.limit.min!=null&&v.limit.max!=null?'–':''}${esc(v.limit.max??'')} ${esc(v.unit)}${v.limit.min==null?' max':v.limit.max==null?' min':''} · worst sensor ${esc(v.worst_sensor)})</small>${bar(v.within_limits_pct)}</div>`).join('')||'<small>No sensor data in this window.</small>'}
  ${Object.keys(r.kinds).length?`<br><button data-r="${OPS}" data-click="ieqRec()">Save as measured results</button>`:''}</div>
 <h3>Sensors</h3>${ss.map(x=>`<div class=card><b>${esc(x.name)}</b> <span class=tag>${esc(low(x.kind))}</span> <small>${esc(x.zone||'')} ${x.floor!=null?'floor '+x.floor:''} · ${x.samples} samples · last ${esc(x.last_ts||'–')}</small>
  ${(r.sensors.find(s=>s.sensor_id==x.id)||{}).exceedance_events?.length?`<br><small class=tag>${r.sensors.find(s=>s.sensor_id==x.id).exceedance_events.length} exceedance event(s), worst ${r.sensors.find(s=>s.sensor_id==x.id).exceedance_events[0].worst} ${esc(x.unit)}</small>`:''}
  ${x.active?`<br><span data-r="${OPS}"><button data-click="sensCsv(${x.id})">Paste CSV</button> <button data-click="sensOff(${x.id})">Retire</button></span>`:' (retired)'}</div>`).join('')||'<div class=card>No sensors yet.</div>'}
 <div class=card data-r="${OPS}"><input id=sn placeholder="Sensor name"><select id=sk>${KS.map(k=>`<option value=${k}>${nice(k)}</option>`).join('')}</select><input id=sz placeholder="zone (optional)"><button data-click="addSens()">Add sensor</button></div>
 <div class=card><b>Limits</b> <small>(override a default with the value your standard requires)</small>${KS.map(k=>`<div><small>${esc(nice(k))}: ${esc(lim[k].min??'–')} to ${esc(lim[k].max??'–')} ${esc(lim[k].unit)} ${lim[k].custom?'<b>custom</b>':''} <button data-r="${OPS}" data-click="setLim('${k}')">Change</button></small></div>`).join('')}</div>
 <small>Gateways post to /ingest/ieq with the same X-Ingest-Key as meter feeds (create keys on the Meters tab).</small>`+await svyBox()+await tenantBox()}
async function addSens(){if(!required('sn'))return;if(await api(`/buildings/${bid}/sensors`,'POST',{name:$('sn').value,kind:$('sk').value,zone:$('sz').value||null}))ieq()}
async function sensOff(id){if(confirm('Retire this sensor?')&&await api(`/sensors/${id}/retire`,'POST'))ieq()}
async function sensCsv(id){const csv=askText('Paste CSV with columns ts,value (ISO 8601 timestamps)');const r=await api(`/sensors/${id}/samples/csv`,'POST',{csv});if(r){alert(r.accepted+' samples stored');ieq()}}
async function setLim(k){const min_value=askNum(`${nice(k)}: minimum (leave empty for none)`,'',true),max_value=askNum(`${nice(k)}: maximum (leave empty for none)`,'',true),basis=ask('Source of this limit (standard or specification)')||null;
 if(await api(`/buildings/${bid}/ieq-limits`,'PUT',{kind:k,min_value,max_value,basis}))ieq()}
async function tenantBox(){const w=OPS.split(',').includes(window.role)&&!window.viewOnly;const p=await qapi(`/buildings/${bid}/tenant-portal`);if(!p)return'';
 const rq=p.configured?await qapi(`/buildings/${bid}/tenant-requests`):null;
 return `<h3>Tenant portal</h3><div class=card>${p.configured?`<b>${p.enabled?'Live':'Switched off'}</b> · <a href="${esc(p.link)}" target=_blank class=longtext>${esc(location.origin+p.link)}</a><br><small>Share this link or a QR code in the lobby. No login needed; reports are anonymous unless the occupant adds contact details.</small>`:'<small>A public page for occupants: building status, tips, and a form to report problems or ideas.</small>'}
 ${w?`<br><textarea id=tpw rows=2 maxlength=600 placeholder="Welcome message (optional)">${esc(p.welcome||'')}</textarea><label><input type=checkbox id=tpp ${p.show_performance?'checked':''}> Show performance figures to occupants</label> <label><input type=checkbox id=tpe ${p.configured&&!p.enabled?'':'checked'}> Page enabled</label> <button data-click="tenantSave()">${p.configured?'Save':'Create page'}</button>`:''}</div>
 ${rq?`<div class=card><b>Occupant reports</b> <small>${rq.counts.new} new · ${rq.counts.acknowledged} acknowledged · ${rq.counts.resolved} resolved</small>${rq.requests.slice(0,15).map(r=>`<div style="border-top:1px solid #eee;padding:6px 0"><span class=tag>${esc(p.categories[r.category]||r.category)}</span> ${chip(r.status=='resolved'?'Active':r.status=='new'?'Under review':'Submitted')}${r.zone?` <small>${esc(r.zone)}</small>`:''}<br>${esc(r.message)}${r.contact?`<br><small>contact: ${esc(r.contact)}</small>`:''}${r.note?`<br><small>Done: ${esc(r.note)}</small>`:''}
  ${w&&r.status!='resolved'?`<br><button data-click="tenantSet(${r.id},'acknowledged')">Acknowledge</button><button data-click="tenantSet(${r.id},'resolved')">Resolve…</button>`:''}</div>`).join('')||'<div><small>None yet.</small></div>'}</div>`:''}`}
async function tenantSave(){if(await api(`/buildings/${bid}/tenant-portal`,'PUT',{welcome:$('tpw').value,show_performance:$('tpp').checked,enabled:$('tpe').checked}))ieq()}
async function tenantSet(id,st){const note=st=='resolved'?askText('What was done?'):null;if(await api('/tenant-requests/'+id,'PUT',{status:st,note}))ieq()}
async function svyBox(){const w=OPS.split(',').includes(window.role)&&!window.viewOnly;const ls=await qapi(`/buildings/${bid}/surveys`)||[];
 const rs=await Promise.all(ls.map(x=>qapi(`/surveys/${x.id}/results`)));
 return `<h3>Occupant comfort surveys</h3>${ls.map((x,i)=>{const r=rs[i];return `<div class=card><b>${esc(x.title)}</b> ${chip(x.status=='open'?'Active':'Withdrawn')} <small>${x.responses} responses${r&&r.valid?' · '+r.satisfaction_pct+'% satisfied overall':' · needs '+x.min_responses}</small><br>
  <small>Share this link with occupants: <a href="${esc(x.link)}" target=_blank class=longtext>${location.origin}${esc(x.link)}</a></small>
  ${r&&r.responses?Object.values(r.questions).map(q=>`<div style="margin-top:6px">${esc(q.label)}: <b>${q.mean}</b>/7 · ${q.satisfied_pct}% satisfied${pbar(q.satisfied_pct,100)}</div>`).join(''):''}
  ${r&&r.flags.map(f=>`<small style="display:block;color:#7A4B00">${esc(f)}</small>`).join('')||''}
  ${w?`<div style="margin-top:8px"><button data-click="svyRec(${x.id})">Save as measured result</button> <button data-click="svyState(${x.id},'${x.status=='open'?'closed':'open'}')">${x.status=='open'?'Close':'Reopen'}</button></div>`:''}</div>`}).join('')||'<div class=card><small>No surveys yet.</small></div>'}
 ${w?`<details class=card><summary><b>New survey</b></summary><label>Title</label><input id=svt><label>Zones (comma separated, optional)</label><input id=svz><label>Responses needed</label><input id=svm type=number value=10><br><button data-click="svyAdd()">Create survey</button></details>`:''}`}
async function svyAdd(){if(!required('svt'))return;const z=$('svz').value.split(',').map(x=>x.trim()).filter(Boolean);if(await api(`/buildings/${bid}/surveys`,'POST',{title:$('svt').value,zones:z.length?z:null,min_responses:+$('svm').value||10}))ieq()}
async function svyState(id,s){await api('/surveys/'+id,'PUT',{status:s});ieq()}
async function svyRec(id){const r=await api(`/surveys/${id}/record`,'POST');if(r)alert(savedMsg(r.recorded))}
async function ieqRec(){const r=await api(`/buildings/${bid}/ieq/record?days=${window.ieqDays||30}`,'POST');if(r)alert(savedMsg(r.recorded))}
async function resAlert(id){await api(`/alerts/${id}/resolve`,'POST');met()}
async function addRule(){if(!required('rt'))return;if(await api(`/buildings/${bid}/alert-rules`,'POST',{kind:$('rk').value,threshold:+$('rt').value}))met()}
async function delRule(id){await api(`/alert-rules/${id}`,'DELETE');met()}
async function addKey(){if(!required('kn'))return;const r=await api(`/buildings/${bid}/ingest-keys`,'POST',{name:$('kn').value});if(r){prompt('Copy this key now; it will not be shown again:',r.key);met()}}
async function revKey(id){if(confirm('Revoke this key? The gateway will stop working.')&&await api(`/ingest-keys/${id}`,'DELETE'))met()}
async function addMeter(){if(!required('mn'))return;if(await api(`/buildings/${bid}/meters`,'POST',{name:$('mn').value,kind:$('mk').value}))met()}
async function retire(id){if(confirm('Retire this meter? No new readings can be added.')&&await api(`/meters/${id}/retire`,'POST'))met()}
async function addCsv(id){const csv=askText('Paste CSV with columns: period_start,period_end,value[,quality]\n(dates YYYY-MM-DD)');const r=await api(`/meters/${id}/readings/csv`,'POST',{csv});if(r){alert(r.added+' readings added');met()}}
async function addRead(id){const period_start=askDate('Period start (YYYY-MM-DD)'),period_end=askDate('Period end (YYYY-MM-DD)'),value=askNum('Consumption in the period');
 if(await api(`/meters/${id}/readings`,'POST',{readings:[{period_start,period_end,value}]}))met()}
async function recInd(){const r=await api(`/buildings/${bid}/consumption/record-indicators`,'POST');if(r){alert(savedMsg(r.recorded));met()}}
async function mark(id){await api('/notifications/'+id+'/read','POST');note()}


// ---- named wrappers for handlers that used to be several statements (inline handlers are no longer allowed by the page's content security policy) ----
function setBid(el){bid=el.value;ROUTE='';FOCUS='bsel';go(tab)}
function togg(id,cls){$(id).classList.toggle(cls)}
function setRecRate(el){window.recRate=el.value;rec()}
function setMq(el){window.mq=el.value;mkt()}
function setMk(el){window.mk=el.value;mkt()}
function gsFill(el){if(el.selectedOptions[0])$('gs').value=el.selectedOptions[0].dataset.sc}
function setCpSc(el){window.cpSc=el.value;carbPlan()}
function ghgDel(i){ghgLines.splice(i,1);showG()}
function matDel(i){matLines.splice(i,1);showM()}
function dlOrgExport(){dl('/orgs/'+$('exo').value+'/export?files='+($('exf').checked?1:0),'organisation-export.zip')}
function fwMetaVersion(el){fwMeta({version:el.value})}
function fwMetaTypes(el){fwMeta({building_types:el.value.split(',').map(x=>x.trim()).filter(Boolean)})}
function fwMetaValidity(el){fwMeta(el.value?{validity_years:+el.value}:{clear_validity:true})}
function fwMetaReview(el){fwMeta({requires_technical_review:el.checked})}
function fwLevelPoints(i,el){fwLevel(i,'min_points',+el.value)}
function fwCrMandatory(id,el){fwCr(id,'mandatory',el.checked)}
function fwCrMax(id,el){fwCr(id,'max_points',+el.value)}
function dlOpsReport(){dl('/buildings/'+bid+'/ops-report.pdf?month='+$('opm').value,'operations-'+$('opm').value+'.pdf')}
function setMatq(){window.matq=$('mq').value;nz()}
function setIeqDays(el){window.ieqDays=+el.value;ieq()}

const ACT={plnAll,plnBulk,plnClear,plnLevel,plnOpen,plnPick,plnSave,plnView,plnXlsx,assign,billFile,decLess,navToggle,reRev,startApp,$,NAV,fetchLand,lcToggle,goCalc,goCarbon,goClim,goMap,saveBoundary,wholeLife,act,actAdd,actSet,addBill,addBom,addClim,addCsv,addEF,addFloor,addFw,addG,addKey,addM,addMat,addMeter,addOrg,addRead,addRule,addSens,addTariff,addUser,addWaste,adm,afterLogin,api,appeal,askAI,bchip,bimPick,bimRead,blSet,bprofile,buildingPicker,calc,carb,carbPlan,cchip,cert,certact,certhist,chip,chkPdf,chpw,ckAdd,claim,clim,coiDecl,con,conn,dash,dec,decAppeal,delBom,delRule,dl,dlOpsReport,dlOrgExport,efSt,endSess,endTariff,enq,eraseUser,esc,evRead,evSuggest,evc,evcRun,evfile,evstat,evup,exDec,exRun,exShow,fcCard,feas,feasRun,feeAdd,feeOn,feesAdm,fields,fin,forgot,fpAdd,fwBar,fwClone,fwCr,fwCrAdd,fwCrDel,fwCrMandatory,fwCrMax,fwDiscard,fwEd,fwLevel,fwLevelAdd,fwLevelDel,fwLevelPoints,fwMeta,fwMetaReview,fwMetaTypes,fwMetaValidity,fwMetaVersion,fwPanel,fwPub,fwRefresh,fwRules,gate,ghgDel,go,gps,gsFill,hist,holdAdd,holdRel,hzScreen,ieq,ieqRec,ikChange,insp,invPay,invite,linkFlow,loadInv,login,logout,logoutAll,lsAct,lsAdd,lsEnq,lyrList,lyrSt,lyrUp,mAdd,mailRetry,mailRun,mailTest,mailTplAdm,mailTplData,mailTplKind,mailTplPick,mailTplReset,mailTplSave,mapPick,mapSvg,mapv,mark,matDel,met,mfaConfirm,mfaOff,mfaOn,mfaStep,mkt,moveVer,msAdd,msPct,mx,newB,newObs,note,nz,nzWhatIf,obsact,openPdf,open_,opsView,org,orgSave,orgVer,pbar,pdf,perf,pfield,pointAdd,pointRetire,port,postMsg,pubFw,qapi,readForm,reasoned,rec,recBom,recInd,recWaste,recWater,recert,repdl,resAlert,resBox,resetPw,retRun,retSave,retire,revKey,riskBox,riskSet,roleAdd,roleAdm,roleAssign,roleDel,runCalc,runG,runM,runSave,saveB,saveInsp,saveNC,saveNew,savePrefs,saveUser,saveWater,scAdd,schedAdd,schedRun,schedSet,sec,sensCsv,sensOff,setBid,setCpSc,setIeqDays,setLim,setMatq,setMk,setMq,setRecRate,setStage,showBills,showCosts,showG,showM,ssoAdd,ssoDel,ssoInit,ssoTest,ssoToggle,stepper,stoAccept,stoPurge,stoRescan,svyAdd,svyBox,svyRec,svyState,teamAdd,teamDel,teamSet,tenantBox,tenantSave,tenantSet,tgSet,thread,tick,togg,twin,userAct,voidWaste,wasteCsv,wf,ww,wxCard};
// ---- delegated event handling: data-click / data-change / data-submit hold ONE call with literal arguments, e.g. open_(5) or tick('a','b',this.checked).
// They are parsed here (never evaluated), so injected markup cannot run code, and only functions in ACT can be called. ----
function parseCall(src){
  const n=src.length;let i=0;const ws=()=>{while(i<n&&/\s/.test(src[i]))i++};
  ws();const m=/^([A-Za-z_$][\w$]*)\s*\(/.exec(src.slice(i));if(!m)return null;i+=m[0].length;
  const val=()=>{ws();const c=src[i];
    if(c==="'"||c==='"'){let j=i+1,s='';while(j<n&&src[j]!==c){if(src[j]==='\\'){s+=src[j+1];j+=2}else s+=src[j++]}if(j>=n)throw 0;i=j+1;return s}
    if(c==='['||c==='{'){let d=0,j=i,q=null;for(;j<n;j++){const ch=src[j];if(q){if(ch==='\\')j++;else if(ch===q)q=null}else if(ch==='"'||ch==="'")q=ch;else if(ch==='['||ch==='{')d++;else if(ch===']'||ch==='}'){d--;if(d===0){j++;break}}}
      if(d!==0)throw 0;const v=JSON.parse(src.slice(i,j));i=j;return v}
    const t=/^(?:[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?|true|false|null|undefined|NaN|this\.value|this\.checked|this)(?![\w$.])/.exec(src.slice(i));if(!t)throw 0;i+=t[0].length;
    const w=t[0];if(w==='true')return true;if(w==='false')return false;if(w==='null')return null;if(w==='undefined')return undefined;if(w==='NaN')return NaN;
    if(w==='this')return {$this:1};if(w==='this.value')return {$this:'value'};if(w==='this.checked')return {$this:'checked'};return Number(w)};
  const args=[];ws();
  if(src[i]===')')i++;else for(;;){args.push(val());ws();if(src[i]===','){i++;continue}if(src[i]===')'){i++;break}throw 0}
  const rest=src.slice(i).trim();const prevent=/^;?\s*return\s+false\s*;?$/.test(rest);
  if(rest&&!prevent&&rest!==';')throw 0;
  return {name:m[1],args,prevent};
}
function runAction(el,src,ev){
  let c;try{c=parseCall(src)}catch(e){c=null}
  if(!c||!Object.prototype.hasOwnProperty.call(ACT,c.name)){console.error('action not allowed or not understood:',src);return}
  const a=c.args.map(x=>x&&typeof x==='object'&&'$this' in x?(x.$this===1?el:el[x.$this]):x);
  if(c.prevent)ev.preventDefault();
  if(el.dataset&&el.dataset.busy)return;      // still saving the last click: a second click must not record it twice
  try{const r=ACT[c.name](...a);
    if(r&&typeof r.then==='function'){const lock=el.tagName==='BUTTON'||el.tagName==='FORM'||el.type==='checkbox';
      if(lock){el.dataset.busy='1';el.setAttribute('aria-busy','true')}
      const free=()=>{if(lock){delete el.dataset.busy;el.removeAttribute('aria-busy')}};
      r.then(free,e=>{free();if(e===CANCEL&&el.type==='checkbox')el.checked=!el.checked;fail(e)})}
  }catch(e){fail(e)}
}
document.addEventListener('keydown',ev=>{const el=ev.target;
  if(ev.key==='Escape'&&document.body.classList.contains('navopen')){navOpen(false);$('navbtn').focus();return}
  if((ev.key==='Enter'||ev.key===' ')&&el.getAttribute&&el.getAttribute('role')==='button'&&el.hasAttribute('data-click')){ev.preventDefault();el.dispatchEvent(new MouseEvent('click',{bubbles:true}))}
});
for(const type of ['click','change','submit'])document.addEventListener(type,ev=>{
  for(let el=ev.target;el&&el.nodeType===1;el=el.parentElement){const s=el.getAttribute('data-'+type);if(s!=null)runAction(el,s,ev)}
});
