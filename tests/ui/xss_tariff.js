// Real-browser check that a time-of-use period name containing HTML is shown as text, not run. Needs the app on :8801 with seeded demo data (owner@demo).
const {chromium}=require('playwright');let f=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)f++};
(async()=>{const b=await chromium.launch();const errs=[];const B='http://127.0.0.1:8801';
const p=await (await b.newContext({viewport:{width:1400,height:1400}})).newPage();p.on('pageerror',e=>errs.push(e.message));
await p.addInitScript(()=>{window.__xss=0});
await p.goto(B+'/ui');await p.fill('#u','owner@demo');await p.fill('#pw','Demo-pass-1234');await p.click('button.go');await p.waitForTimeout(1200);
const tok=await p.evaluate(()=>window.tok);const H={Authorization:'Bearer '+tok,'Content-Type':'application/json'};
const bid=(await (await fetch(B+'/buildings',{headers:H})).json())[0].id;
const payload='<img src=x onerror="window.__xss=1">PEAK';
const r=await fetch(B+`/buildings/${bid}/tariffs`,{method:'POST',headers:H,body:JSON.stringify({kind:'electricity',name:'XSS check',effective_from:'2030-01-01',slabs:[{rate:6}],fixed_monthly:0,currency:'INR',tou_periods:[{name:payload,start_hour:18,end_hour:22,rate:9}]})});
ok(r.status===200,'tariff with an HTML-looking period name is stored as data ('+r.status+')');
await p.click('#nav >> text="Meters"');await p.waitForTimeout(2000);
const t=await p.innerText('#out');ok(t.includes('<img src=x onerror='),'the name is shown as plain text');
ok(await p.evaluate(()=>window.__xss)===0,'the markup did not execute');
ok(await p.locator('#out img[src="x"]').count()===0,'no injected element in the page');
ok(errs.length==0,'no JS errors '+JSON.stringify(errs));console.log(f?'FAILED':'ALL PASSED');await b.close();process.exit(f?1:0)})()
