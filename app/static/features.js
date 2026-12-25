// Certification plan screen: credit work plan, target-rating gap and document checklist (server: app/features_workplan.py).
// Loaded before ui.js. Only declarations here: the helpers from ui.js ($, esc, api, qapi, screen, chip, nice, dl, fieldErr) are used when
// these functions run, and ui.js lists the actions in its ACT allow-list. No inline handlers (strict content security policy).
const PLN_ROLES=['owner','consultant','contractor','facility_manager','investor','admin'];
const PLN_EVIDENCE={none:'No document',pending:'Pending',accepted:'Accepted',rejected:'Rejected',expired:'Expired','n/a':'Not needed'};
const PLN_PREREQ={accepted:'Accepted',awaiting_assessment:'Awaiting assessment',no_document:'No document',document_rejected:'Document rejected',document_expired:'Document expired',choose_path:'Choose a path',refused:'Refused'};

async function planScreen(){await plnDraw()}
async function plnDraw(){
 const views=[['work','Work plan'],['target','Target rating'],['docs','Documents']].filter(v=>v[0]!='work'||PLN_ROLES.includes(window.role));
 if(!views.some(v=>v[0]==window.plnTab))window.plnTab=views[0][0];
 const apps=await api('/applications');if(!apps)return;
 if(!apps.length){$('out').innerHTML='<h3>Certification plan</h3><div class=card>There is no application yet. Open a building from the dashboard to start one.</div>';return}
 if(!apps.some(a=>a.id==window.plnApp))window.plnApp=(apps.find(a=>!CLOSED_APP.includes(a.status))||apps[apps.length-1]).id;
 const id=window.plnApp,tab=window.plnTab;screen(`plan:${tab}:${id}`);
 const level=window.plnLevelFor==id&&window.plnLevelName?'?level='+encodeURIComponent(window.plnLevelName):'';
 const path={work:`/applications/${id}/work-plan`,target:`/applications/${id}/target${level}`,docs:`/applications/${id}/document-checklist`}[tab];
 const [d,mine]=await Promise.all([api(path),tab=='work'&&window.role!='investor'?qapi('/work-plan/mine'):null]);if(!d)return;
 const head=`<div class=pagehead><div><h3>Certification plan</h3><div class=sub>Who does what, what is still needed for a rating, and which documents are missing.</div></div></div>
 <div class=card><label for=plnapp>Application</label><select id=plnapp data-change="plnPick(this)">${apps.map(a=>`<option value="${a.id}" ${a.id==id?'selected':''}>#${a.id} ${esc(a.building)} · ${esc(a.status)}</option>`).join('')}</select> <button data-click="open_(${id})">Open application</button>
 <div class=actions role=group aria-label="Plan views">${views.map(([k,l])=>`<button class="${k==tab?'':'ghost'}" aria-pressed="${k==tab}" data-click="plnView('${k}')">${l}</button>`).join('')}</div></div>`;
 $('out').innerHTML=head+({work:plnWorkView,target:plnTargetView,docs:plnDocsView})[tab](d,mine||[])}
function plnPick(el){window.plnApp=+el.value;plnDraw()}
function plnView(view){window.plnTab=view;plnDraw()}
function plnLevel(el){window.plnLevelName=el.value;window.plnLevelFor=window.plnApp;plnDraw()}
function plnOpen(app){window.plnApp=app;window.plnTab='work';go('plan')}
function plnKpi(label,value,note){return `<div class=kpi><div class=kl>${label}</div><div class=kv>${value}</div><div class=kn>${note||''}</div></div>`}
function plnWho(t){return !t||!t.assignee_id?'':esc(t.assignee||'someone no longer on the project')}
function plnDue(t){return t&&t.due?`due ${esc(t.due)}${t.overdue?' <b class=late-text>overdue</b>':''}`:''}

// ---- work plan ----
function plnRow(d,r){
 const t=r.task,id=r.credit_id,manage=d.can_manage&&r.applies,mine=r.can_update;
 const credit=`<b>${esc(r.code)}</b> ${esc(r.name)}<small class=basis>${esc(r.category)} · ${r.mandatory?'prerequisite':`${r.claimed} of ${r.max} points claimed`}</small>`;
 if(!r.applies&&!t)return `<tr id=plnrow${id}><td data-label="Select"></td><td data-label="Credit">${credit}</td><td data-label="Plan" colspan=6><small>Does not apply to this building.</small></td></tr>`;
 const field=(prefix,value)=>`id=${prefix}${id} data-cid=${id} data-was="${esc(value)}"`;
 const known=t&&d.assignees.some(p=>p.id==t.assignee_id);
 const who=manage?`<select ${field('plnw',t&&t.assignee_id||'')} aria-label="Who does ${esc(r.code)}"><option value="">Nobody yet</option>${t&&t.assignee_id&&!known?`<option value="${t.assignee_id}" selected>${plnWho(t)}</option>`:''}${d.assignees.map(p=>`<option value="${p.id}" ${t&&t.assignee_id==p.id?'selected':''}>${esc(p.email)} (${esc(low(p.role))})</option>`).join('')}</select>`:plnWho(t)||'<small>Nobody yet</small>';
 const due=manage?`<input type=date ${field('plnd',t&&t.due||'')} value="${esc(t&&t.due||'')}" aria-label="Due date for ${esc(r.code)}">${t&&t.overdue?' <b class=late-text>overdue</b>':''}`:plnDue(t)||'<small>No date</small>';
 const status=t?t.status:'not_started';
 const progress=mine?`<select ${field('plns',status)} aria-label="Progress of ${esc(r.code)}">${d.statuses.map(x=>`<option value="${x}" ${x==status?'selected':''}>${nice(x)}</option>`).join('')}</select>`:nice(status);
 const note=mine?`<input ${field('plnn',t&&t.note||'')} value="${esc(t&&t.note||'')}" maxlength=500 aria-label="Note on ${esc(r.code)}">`:esc(t&&t.note||'');
 const buttons=(mine?`<button data-click="plnSave(${id})" aria-label="Save ${esc(r.code)}">Save</button>`:'')+(d.can_manage&&t?`<button class=ghost data-click="plnClear(${id})" aria-label="Clear the plan for ${esc(r.code)}">Clear</button>`:'');
 return `<tr id=plnrow${id} class="${t&&t.overdue?'high':''}"><td data-label="Select">${manage?`<input type=checkbox class=plnsel value=${id} aria-label="Tick ${esc(r.code)}">`:''}</td><td data-label="Credit">${credit}${r.applies?'':'<small>No longer applies to this building.</small>'}</td>
 <td data-label="Documents">${chip(PLN_EVIDENCE[r.evidence_state]||r.evidence_state)}</td><td data-label="Who">${who}</td><td data-label="Due">${due}</td><td data-label="Progress">${progress}</td><td data-label="Note">${note}</td><td data-label="Actions">${buttons}</td></tr>`}
function plnWorkView(d,mine){
 const s=d.summary;
 const yours=mine.length?`<div class=card><h4 class=first>Your open credits</h4>${mine.map(m=>`<div class=approw><span><b>${esc(m.code)}</b> ${esc(m.name)} <small>${esc(m.building)} · application #${m.application_id} · ${nice(m.status)}${m.due?' · due '+esc(m.due):''}${m.overdue?' · <b class=late-text>overdue</b>':''}</small></span>${m.application_id==d.application.id?'':`<button data-click="plnOpen(${m.application_id})">Show plan</button>`}</div>`).join('')}</div>`:'';
 const kpis=`<div class=kpis>${plnKpi('Done',s.percent_done+'%',`${s.done} of ${s.credits} credits`)}${plnKpi('Overdue',s.overdue,s.overdue?'Past the due date':'Nothing is late')}${plnKpi('Nobody assigned',s.unassigned,`of ${s.credits} credits`)}${plnKpi('Blocked',s.blocked,`${s.in_progress} in progress`)}</div>`;
 const people=`<div class=card><h4 class=first>By person</h4>${s.by_assignee.map(p=>`<div class=approw><span>${p.assignee_id?esc(p.assignee||'someone no longer on the project'):'<b>Nobody yet</b>'}</span><small>${p.done} of ${p.credits} done${p.overdue?` · <b class=late-text>${p.overdue} overdue</b>`:''}</small></div>`).join('')}${s.done_without_document.length?`<small>Marked done but no document uploaded: ${esc(s.done_without_document.join(', '))}</small>`:''}</div>`;
 const bulk=d.can_manage?`<div class=card><b>Change the ticked credits together</b><br><select id=plnbw aria-label="Who does the ticked credits"><option value=keep>Keep who has them</option><option value="">Nobody</option>${d.assignees.map(p=>`<option value="${p.id}">${esc(p.email)}</option>`).join('')}</select>
  <input id=plnbd type=date aria-label="Due date for the ticked credits"><select id=plnbs aria-label="Progress of the ticked credits"><option value="">Keep progress</option>${d.statuses.map(x=>`<option value="${x}">${nice(x)}</option>`).join('')}</select>
  <button data-click="plnBulk()">Apply</button> <label class=check><input type=checkbox data-change="plnAll(this)"> Tick all</label></div>`:'';
 const closed=d.application.closed?`<div class="card warn">This application is ${esc(low(d.application.status))}, so its plan can no longer be changed.</div>`:'';
 return yours+closed+kpis+people+bulk+`<div class="card tbl"><table class=cardrows style="width:100%"><tr><th></th><th align=left>Credit</th><th align=left>Documents</th><th align=left>Who</th><th align=left>Due</th><th align=left>Progress</th><th align=left>Note</th><th></th></tr>${d.credits.map(r=>plnRow(d,r)).join('')}</table></div>`}
// redraw, keeping what was typed in rows that were not part of this change
async function plnRedraw(changed){const keep={};document.querySelectorAll('#out [data-was]').forEach(e=>{if(!changed.includes(+e.dataset.cid)&&e.value!==e.dataset.was)keep[e.id]=e.value});
 await plnDraw();for(const [id,v] of Object.entries(keep))if($(id))$(id).value=v}
async function plnSave(credit){const el=p=>$(p+credit),body={};
 if(el('plnd')&&el('plnd').validity.badInput){clearErrs();fieldErr('plnd'+credit,'Choose a full date.');return}
 if(el('plnw'))body.assignee_id=el('plnw').value?+el('plnw').value:null;
 if(el('plnd'))body.due=el('plnd').value||null;
 if(el('plns'))body.status=el('plns').value;
 if(el('plnn'))body.note=el('plnn').value;
 if(await api(`/applications/${window.plnApp}/work-plan/${credit}`,'PATCH',body))await plnRedraw([credit])}
async function plnClear(credit){if(!confirm('Remove the person, date, progress and note for this credit?'))return;
 if(await api(`/applications/${window.plnApp}/work-plan/${credit}`,'DELETE'))await plnRedraw([credit])}
function plnAll(el){document.querySelectorAll('.plnsel').forEach(c=>c.checked=el.checked)}
async function plnBulk(){const ids=[...document.querySelectorAll('.plnsel:checked')].map(c=>+c.value),body={credit_ids:ids};
 if($('plnbd').validity.badInput){clearErrs();fieldErr('plnbd','Choose a full date.');return}
 if(!ids.length)return alert('Tick at least one credit first.');
 if($('plnbw').value!='keep')body.assignee_id=$('plnbw').value?+$('plnbw').value:null;
 if($('plnbd').value)body.due=$('plnbd').value;
 if($('plnbs').value)body.status=$('plnbs').value;
 if(Object.keys(body).length==1)return alert('Choose who, a date or a progress to apply.');
 if(await api(`/applications/${window.plnApp}/work-plan`,'POST',body))await plnRedraw(ids)}

// ---- target rating ----
function plnTargetView(d){
 const unit=d.unit=='percent'?'%':' points',t=d.target,plan=x=>d.has_plan&&x.task?[plnWho(x.task),plnDue(x.task)].filter(Boolean).join(' · '):'';
 let say=d.reached_on_points?`The points counted now already reach ${esc(t.name)}.`:`About ${d.points_needed} more points are needed for ${esc(t.name)}.`;
 if(!d.reachable)say+=` It cannot be reached: the most possible with the credits that apply here is ${d.best_possible.value}${unit}${d.best_possible.level?' ('+esc(d.best_possible.level)+')':''}.`;
 if(d.prerequisites_open)say+=` No rating is given until every prerequisite is accepted; ${d.prerequisites_open} are still open.`;
 return `<div class=card><label for=plnlevel>Rating you are aiming for</label><select id=plnlevel data-change="plnLevel(this)">${d.levels.map(l=>`<option value="${esc(l.name)}" ${l.name==t.name?'selected':''}>${esc(l.name)} (from ${l.min_points}${unit})</option>`).join('')}</select></div>
 <div class=kpis>${plnKpi('Counted now',d.current.value+unit,'Awards where decided, claims otherwise')}${plnKpi(esc(t.name)+' needs',t.min_points+unit,'')}${plnKpi('Short by',d.short_by+unit,d.short_by?`${d.points_needed} points`:'Reached on points')}${plnKpi('Open prerequisites',d.prerequisites_open,`of ${d.prerequisites.length}`)}</div>
 <div class="card ${d.reached_on_points&&!d.prerequisites_open?'low':'warn'}">${say}${d.claims_can_change?'':` <br><small>Claims cannot be changed while the application is ${esc(low(d.application.status))}.</small>`}</div>
 ${d.prerequisites.length?`<div class=card><h4 class=first>Prerequisites</h4>${d.prerequisites.map(p=>`<div class=approw><span><b>${esc(p.code)}</b> ${esc(p.name)} <small>${plan(p)}</small></span>${chip(PLN_PREREQ[p.state]||p.state)}</div>`).join('')}</div>`:''}
 <div class=cardhead><h4>Credits that could still add points</h4><small>${d.suggested_points?`The ticked ones add ${d.suggested_points} points together.`:''}</small></div>
 <div class="card tbl"><table class=cardrows style="width:100%"><tr><th align=left>Suggested</th><th align=left>Credit</th><th>Can still add</th><th align=left>Documents</th><th align=left>Plan</th></tr>
 ${d.candidates.map(c=>`<tr><td data-label="Suggested">${c.suggested?'<span class=tag>✓ suggested</span>':''}</td><td data-label="Credit"><b>${esc(c.code)}</b> ${esc(c.name)}<small class=basis>${esc(c.category)} · claimed ${c.claimed} of ${c.max}${c.notes.length?' · '+esc(c.notes.join(' · ')):''}</small></td><td data-label="Can still add">${c.adds}</td><td data-label="Documents">${chip(PLN_EVIDENCE[c.evidence_state]||c.evidence_state)}</td><td data-label="Plan"><small>${plan(c)}</small></td></tr>`).join('')||'<tr><td colspan=5><small>No credit has points left to claim.</small></td></tr>'}</table></div>
 <small>${esc(d.note)}</small>`}

// ---- document checklist ----
function plnDocsView(d){
 const n=d.summary;
 return `<div class=kpis>${plnKpi('Need a document',n.needed,'Claimed credits and prerequisites')}${plnKpi('Have one',n.with_document,`${n.documents} document(s) uploaded`)}${plnKpi('Accepted',n.accepted,'By the assessor')}${plnKpi('Still missing',n.missing,n.missing?'Upload these':'Nothing missing')}</div>
 <div class=card><button data-click="plnXlsx()">Download as a spreadsheet</button>${d.requirements_recorded?'':' <small>This framework version does not record what evidence each credit needs, so only what you have uploaded is listed.</small>'}</div>
 <div class="card tbl"><table class=cardrows style="width:100%"><tr><th align=left>Credit</th><th align=left>Evidence asked for</th><th align=left>Uploaded</th><th align=left>State</th><th align=left>Plan</th></tr>
 ${d.rows.filter(r=>r.applies).map(r=>`<tr class="${r.missing?'warn':''}"><td data-label="Credit"><b>${esc(r.code)}</b> ${esc(r.name)}<small class=basis>${r.needed?'needed':'not claimed'}${r.mandatory?' · prerequisite':''}</small></td>
 <td data-label="Evidence asked for">${r.requirements.map(x=>`<small class=basis>${esc(x)}</small>`).join('')}${r.accepted_kinds.length?`<small class=basis>Accepted kinds: ${esc(r.accepted_kinds.join(', '))}</small>`:''}${r.requirements.length||r.accepted_kinds.length?'':'<small>Not recorded</small>'}</td>
 <td data-label="Uploaded">${r.documents.map(e=>`<small class=basis>${esc(e.title)}${e.file?' ('+esc(e.file)+')':''} · ${esc(e.status)}</small>`).join('')||'<small>Nothing</small>'}</td>
 <td data-label="State">${r.missing?'<b class=late-text>Missing</b>':chip(PLN_EVIDENCE[r.evidence_state]||r.evidence_state)}</td><td data-label="Plan"><small>${d.has_plan&&r.task?[plnWho(r.task),plnDue(r.task)].filter(Boolean).join(' · '):''}</small></td></tr>`).join('')}</table></div>`}
function plnXlsx(){return dl(`/applications/${window.plnApp}/document-checklist.xlsx`,`document-checklist-${window.plnApp}.xlsx`)}
