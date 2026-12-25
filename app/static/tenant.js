const T=document.querySelector("meta[name=page-token]").content,$=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const LBL={eui:'Energy use (kWh/m²/yr)',water_intensity:'Water use',waste_diversion:'Waste diverted from landfill',renewable_share:'Renewable energy share',occupant_satisfaction:'Occupant satisfaction'};
(async()=>{const r=await fetch('/t/'+T+'/info');if(!r.ok){$('t').textContent='This page is not available';return}const d=await r.json();
 $('t').textContent=d.building;$('sub').textContent=d.city?d.city:'';
 if(d.certificate)$('cert').innerHTML='<div class=card><span class=badge>Green certified</span> '+esc(d.certificate.rating)+(d.certificate.valid_until?'<br><small>valid until '+esc(d.certificate.valid_until)+'</small>':'')+'</div>';
 if(d.welcome)$('wel').innerHTML='<div class=card>'+esc(d.welcome)+'</div>';
 if(d.performance)$('perf').innerHTML='<div class=card><b>How the building is doing</b><div class=kpi>'+Object.entries(d.performance).map(([k,v])=>`<div><b>${esc(v.value)} ${esc(v.unit||'')}</b><small>${esc(LBL[k]||k)}</small></div>`).join('')+'</div></div>';
 $('tips').innerHTML=d.tips.map(x=>'<li>'+esc(x)+'</li>').join('');
 if(d.survey)$('sv').innerHTML='<div class=card><b>'+esc(d.survey.title)+'</b><br><a href="'+esc(d.survey.link)+'">Take the comfort survey</a> (2 minutes, anonymous)</div>';
 $('f').innerHTML='<label for=cat>What is it about?</label><select id=cat>'+Object.entries(d.categories).map(([k,v])=>`<option value=${k}>${esc(v)}</option>`).join('')+'</select><label for=zone>Where? (floor, room, area)</label><input id=zone maxlength=60><label for=m>Tell us what you noticed</label><textarea id=m rows=4 maxlength=1000></textarea><label for=ct>How can we reach you? (optional)</label><input id=ct maxlength=120><button id=go>Send</button>';
 $('go').onclick=async()=>{if(!$('m').value.trim()){$('msg').textContent='Please tell us what you noticed.';$('m').focus();return}
  $('go').disabled=true;      // one click, one report
  const r=await fetch('/t/'+T+'/requests',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({category:$('cat').value,message:$('m').value,zone:$('zone').value,contact:$('ct').value})}).catch(()=>null);const j=r?await r.json().catch(()=>({})):{};
  if(r&&r.ok){$('f').innerHTML='<p>'+esc(j.thanks)+'</p>';$('msg').textContent=''}else{$('go').disabled=false;$('msg').textContent=typeof j.detail=='string'?j.detail:'Please check what you entered'}}})();
