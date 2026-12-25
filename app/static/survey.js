const T=document.querySelector("meta[name=page-token]").content,$=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
(async()=>{const r=await fetch('/s/'+T+'/info');if(!r.ok){$('t').textContent='Survey not found';return}const d=await r.json();$('t').textContent=d.title;$('b').textContent=d.building+' · anonymous, takes about a minute';
 if(!d.open){$('f').innerHTML='<p>This survey is closed. Thank you.</p>';return}
 let h='';if(d.zones)h+='<div class=q><label class=t for=zone>Where do you mostly work?</label><select id=zone><option value="">Choose…</option>'+d.zones.map(z=>`<option>${esc(z)}</option>`).join('')+'</select></div>';
 for(const[k,l]of Object.entries(d.questions)){h+=`<div class=q><b id=q_${k}>${esc(l)}</b><div class=sc role=radiogroup aria-labelledby=q_${k}>`+[1,2,3,4,5,6,7].map(n=>`<label><input type=radio name=${k} value=${n} aria-label="${n} of 7${n==1?' ('+esc(d.scale.low)+')':n==7?' ('+esc(d.scale.high)+')':''}"><span aria-hidden=true>${n}</span></label>`).join('')+`</div><div class=ends><span>${esc(d.scale.low)}</span><span>${esc(d.scale.high)}</span></div></div>`}
 h+='<div class=q><label class=t for=cm>Anything else? (optional)</label><textarea id=cm rows=3 maxlength=500></textarea></div><button id=go>Send answers</button>';$('f').innerHTML=h;$('msg').setAttribute('role','status');
 $('go').onclick=async()=>{const scores={};for(const k of Object.keys(d.questions)){const x=document.querySelector(`input[name=${k}]:checked`);if(x)scores[k]=+x.value}
  if(!Object.keys(scores).length){$('msg').textContent='Please answer at least one question.';return}
  const z=$('zone');if(d.zones&&!z.value){$('msg').textContent='Please choose where you work.';return}
  $('go').disabled=true;      // one click, one answer
  const r=await fetch('/s/'+T+'/responses',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scores,zone:z?z.value:null,comment:$('cm').value})}).catch(()=>null);const j=r?await r.json().catch(()=>({})):{};
  if(r&&r.ok){$('f').innerHTML='<p>Thank you. '+esc(j.thanks)+'</p>';$('msg').textContent=''}else{$('go').disabled=false;$('msg').textContent=typeof j.detail=='string'?j.detail:'Could not send. Please try again.'}}})();
