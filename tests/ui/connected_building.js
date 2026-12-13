// Real-browser check of the Connected building page: needs the app on :8801 with seeded demo data (owner@demo).
const {chromium}=require('playwright');let f=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)f++};
(async()=>{const b=await chromium.launch();const errs=[];const B='http://127.0.0.1:8801';
const p=await (await b.newContext({viewport:{width:1400,height:1500}})).newPage();p.on('pageerror',e=>errs.push(e.message));let dlg=[];p.on('dialog',d=>{dlg.push(d.message());d.accept()});
await p.goto(B+'/ui');await p.fill('#u','owner@demo');await p.fill('#pw','Demo-pass-1234');await p.click('button.go');await p.waitForTimeout(1200);
const tok=await p.evaluate(()=>window.tok);const H={Authorization:'Bearer '+tok,'Content-Type':'application/json'};
await p.click('#nav >> text="Connected building"');await p.waitForTimeout(1200);
let t=(await p.innerText('#out')).replace(/\s+/g,' ');ok(/Connected building/.test(t)&&/No points mapped yet/.test(t),'page opens with no points');
const bid=(await (await fetch(B+'/buildings',{headers:H})).json())[0].id;const ms=await (await fetch(B+`/buildings/${bid}/meters`,{headers:H})).json();const mname=ms.find(m=>m.kind=='electricity'||true).name;
await p.click('summary:has-text("Map a point")');await p.fill('#pn','AHU-1 energy');await p.fill('#pd','1001');await p.fill('#pi','7');await p.selectOption('#pt','accumulator');await p.fill('#pa','10.0.0.5');
await p.selectOption('#pg','meter:'+mname);await p.fill('#pu','Wh');await p.fill('#ps','60');await p.click('button:has-text("Add point")');await p.waitForTimeout(1200);
t=(await p.innerText('#out')).replace(/\s+/g,' ');ok(/AHU-1 energy/.test(t)&&/no data/.test(t)&&/Wh → kWh/.test(t),'point added, unit conversion shown, no data yet');
await p.click('summary:has-text("Map a point")');await p.fill('#pn','Bad');await p.fill('#pu','furlongs');await p.click('button:has-text("Add point")');await p.waitForTimeout(800);
t=(await p.innerText('#out')).replace(/\s+/g,' ');ok(!/Bad ·/.test(t)&&!/furlongs →/.test(t),'unknown unit is refused');
const k=await (await fetch(B+`/buildings/${bid}/ingest-keys`,{method:'POST',headers:H,body:JSON.stringify({name:'ui test'})})).json();
const cfg=await (await fetch(B+'/ingest/config',{headers:{'X-Ingest-Key':k.key}})).json();ok(cfg.points.length==1&&cfg.points[0].address=='10.0.0.5','gateway reads the point list with its key');
const ts=new Date(Date.now()-5000).toISOString().slice(0,19);
const r=await fetch(B+'/ingest/samples',{method:'POST',headers:{'X-Ingest-Key':k.key,'Content-Type':'application/json'},body:JSON.stringify({samples:[{meter:cfg.points[0].target_id,ts,value:12.5}]})});ok(r.status==200,'a converted reading is accepted');
await p.click('#nav >> text="Connected building"');await p.waitForTimeout(1200);t=(await p.innerText('#out')).replace(/\s+/g,' ');
ok(/healthy/.test(t)&&/\bok\b/.test(t)&&/= 12.5/.test(t),'point shows ok with the last value');
await p.click('button:has-text("Retire")');await p.waitForTimeout(1200);t=(await p.innerText('#out')).replace(/\s+/g,' ');ok(/disabled/.test(t),'point retired');
ok(errs.length==0,'no JS errors '+JSON.stringify(errs));console.log(f?'FAILED':'ALL PASSED');await b.close();process.exit(f?1:0)})()
