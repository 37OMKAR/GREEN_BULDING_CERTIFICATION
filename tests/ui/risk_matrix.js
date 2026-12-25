// Real-browser check of the climate risk matrix: needs the app on :8801 with seeded demo data (owner@demo).
const {chromium}=require('playwright');let f=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)f++};
(async()=>{const b=await chromium.launch();const errs=[];const B='http://127.0.0.1:8801';
const p=await (await b.newContext({viewport:{width:1400,height:1400}})).newPage();p.on('pageerror',e=>errs.push(e.message));
let why='Basement plant room has flooded before';p.on('dialog',d=>d.accept(why));
await p.goto(B+'/ui');await p.fill('#u','owner@demo');await p.fill('#pw','Demo-pass-1234');await p.click('button.go');await p.waitForTimeout(1200);
const tok=await p.evaluate(()=>window.tok);const H={Authorization:'Bearer '+tok,'Content-Type':'application/json'};
const bs=await (await fetch(B+'/buildings',{headers:H})).json();const bid=bs[0].id;
await fetch(B+`/buildings/${bid}/climate`,{method:'POST',headers:H,body:JSON.stringify({hazard:'flood',level:'high',evidence_type:'modelled',source:'UI fixture indicator',source_date:'2025-01-01'})});
await p.click('#nav >> text="Climate"');await p.waitForTimeout(1500);
let t=(await p.innerText('#out')).replace(/\s+/g,' ');
ok(/Risk matrix/.test(t),'risk matrix panel is shown');ok(/needs consequence/.test(t),'flood needs a consequence rating before it is scored');ok(/heat no data - not scored/i.test(t),'hazards without data are not scored');
const sel=p.locator('tr:has-text("flood") select').first();await sel.selectOption('3');await p.waitForTimeout(1500);
t=(await p.innerText('#out')).replace(/\s+/g,' ');ok(/flood 3 3 high 9/.test(t)||/high 9/.test(t),'flood scored 3 x 3 = 9 (high): '+(t.match(/flood[^A-Za-z]*\S* \S* \S* \S* \S*/)||[''])[0]);
const r=await (await fetch(B+`/buildings/${bid}/climate-risk`,{headers:H})).json();ok(r.hazards.flood.rationale==why,'rationale was stored with the rating');ok(r.overall_band==='high'&&r.driving_hazard==='flood','overall band is the worst hazard');
await p.click('summary:has-text("Assumptions")');t=await p.innerText('#out');ok(/never counted as low/.test(t),'assumptions are visible');
ok(errs.length==0,'no JS errors '+JSON.stringify(errs));console.log(f?'FAILED':'ALL PASSED');await b.close();process.exit(f?1:0)})()
