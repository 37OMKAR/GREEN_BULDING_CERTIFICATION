// Real-browser check under the strict content security policy: every page of the portal (owner and administrator) must load with no CSP violation and no script error,
// and every data-click / data-change / data-submit action rendered on it must be understood by the parser and be in the allowed list. Needs the app on :8801 with seeded demo data.
const {chromium}=require('playwright');let f=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)f++};
async function sweep(b,user,pw,label){
  const p=await (await b.newContext({viewport:{width:1400,height:1400}})).newPage();const bad=[];let checked=0,names=new Set();
  p.on('pageerror',e=>bad.push('pageerror: '+e.message));p.on('console',m=>{const t=m.text();if(m.type()==='error'&&!/Failed to load resource/.test(t))bad.push('console: '+t.slice(0,160))});
  await p.addInitScript(()=>{window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+(e.blockedURI||'')+' '+(e.sample||'').slice(0,60)))});
  await p.goto('http://127.0.0.1:8801/ui');await p.fill('#u',user);await p.fill('#pw',pw);await p.click('button.go');await p.waitForTimeout(1500);
  const items=await p.$$eval('#nav a, #nav li, #nav [data-go], #nav button',els=>els.map(e=>(e.textContent||'').trim()).filter(Boolean));
  const uniq=[...new Set(items)];
  for(const name of uniq){
    try{await p.click('#nav >> text="'+name+'"',{timeout:3000})}catch(e){continue}
    await p.waitForTimeout(700);
    const r=await p.evaluate(()=>{const out=[];for(const t of ['click','change','submit'])document.querySelectorAll('[data-'+t+']').forEach(el=>{const s=el.getAttribute('data-'+t);let c=null;try{c=parseCall(s)}catch(e){}
        out.push({t,s:s.slice(0,80),ok:!!c&&Object.prototype.hasOwnProperty.call(ACT,c.name)})});return out});
    for(const x of r){checked++;if(!x.ok)bad.push('unparsed '+x.t+': '+x.s)}
    for(const x of r){const m=/^\s*([\w$]+)/.exec(x.s);if(m)names.add(m[1])}
  }
  const v=await p.evaluate(()=>window.__csp);
  ok(uniq.length>10,label+': visited '+uniq.length+' pages');ok(checked>50,label+': checked '+checked+' rendered actions ('+names.size+' distinct)');
  ok(v.length===0,label+': no CSP violations '+JSON.stringify(v.slice(0,3)));ok(bad.length===0,label+': no script errors or unparsed actions '+JSON.stringify(bad.slice(0,4)));
  await p.close();
}
(async()=>{const b=await chromium.launch();
 await sweep(b,'owner@demo','Demo-pass-1234','owner');await sweep(b,'admin@platform','Admin-demo-pass-1','admin');
 console.log(f?'FAILED':'ALL PASSED');await b.close();process.exit(f?1:0)})()
