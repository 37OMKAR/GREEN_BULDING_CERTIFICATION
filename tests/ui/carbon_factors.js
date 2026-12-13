// Browser test of the Carbon page factor workflow. Needs a freshly seeded instance on :8801 (scripts/seed_demo.py) plus one status=legacy factor row; run with Node + Playwright.
const {chromium}=require('playwright');const B='http://127.0.0.1:8801';let fails=0;
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)fails++};
(async()=>{const b=await chromium.launch();
async function sess(u,pw){const ctx=await b.newContext({viewport:{width:1440,height:1200}});const p=await ctx.newPage();p.errs=[];p.alerts=[];
 p.on('pageerror',e=>p.errs.push(e.message));p.on('dialog',async d=>{p.alerts.push(d.message());if(d.type()=='prompt')await d.accept('Superseded by newer publication');else await d.accept()});
 await p.goto(B+'/ui');await p.fill('#u',u);await p.fill('#pw',pw);await p.click('button.go');await p.waitForTimeout(1200);
 await p.click('#nav >> text="Carbon"');await p.waitForTimeout(800);return p}
const adm=await sess('admin@platform','Admin-demo-pass-1');
const opts=async p=>p.$$eval('#gf option',o=>o.map(x=>x.textContent));
const addf=async(p,o)=>{await p.click('summary:has-text("Add factor")');await p.fill('#efa',o.act);await p.fill('#efu','kWh');await p.fill('#efv',String(o.v));await p.fill('#efs',o.src||'Published national grid report 2024, table 3');
 await p.fill('#efurl',o.url??'https://example.org/grid-2024');await p.fill('#efver',o.ver);await p.fill('#efy','2024');await p.selectOption('#efsc',o.sc||'2');await p.fill('#efvf','2024-01-01');if(o.sup)await p.selectOption('#efsup',String(o.sup));await p.click('button:has-text("Save as draft")');await p.waitForTimeout(900)};
// legacy row visible, labelled, not usable
let txt=await adm.innerText('#out');ok(/legacy_grid/.test(txt)&&/legacy, never verified/.test(txt),'legacy factor shown and labelled');
ok(!(await opts(adm)).some(x=>x.includes('legacy_grid')),'legacy factor not offered for calculations');
// add draft
await addf(adm,{act:'uitest_grid',v:0.71,ver:'u1'});
txt=await adm.innerText('#out');ok(/uitest_grid[\s\S]*draft/.test(txt),'new factor is a draft');
ok(!(await opts(adm)).some(x=>x.includes('uitest_grid')),'draft not offered for calculations');
// bad approval: missing url
await addf(adm,{act:'uitest_nourl',v:0.5,ver:'u2',url:''});
const row=n=>adm.locator('.efrow',{hasText:n+':'});
await row('uitest_nourl').locator('.efap').click();await adm.waitForTimeout(700);
ok(adm.alerts.some(a=>/https source URL/.test(a)),'approval without https source URL refused in UI');
// approve good one
await row('uitest_grid').locator('.efap').click();await adm.waitForTimeout(900);
ok(/approved/.test(await row('uitest_grid').innerText())&&(await opts(adm)).some(x=>x.includes('uitest_grid')),'approved factor appears in calculation list');
const id1=await row('uitest_grid').getAttribute('data-ef');
// supersede
await addf(adm,{act:'uitest_grid_v2',v:0.69,ver:'u3',sup:id1});
await row('uitest_grid_v2').locator('.efap').click();await adm.waitForTimeout(900);
await row('uitest_grid').locator('summary').click();ok(/retired/.test(await row('uitest_grid').locator('.efst').innerText())&&/superseded by factor/.test(await row('uitest_grid').innerText()),'superseded factor retired with history');
ok(!(await opts(adm)).some(x=>/uitest_grid \(/.test(x)),'retired factor not offered');
// use as owner
const own=await sess('owner@demo','Demo-pass-1234');
const oo=await opts(own);ok(oo.some(x=>x.includes('uitest_grid_v2'))&&!oo.some(x=>x.includes('legacy_grid'))&&!oo.some(x=>x.includes('uitest_nourl')),'owner sees only usable factors');
await own.selectOption('#gf',{label:oo.find(x=>x.includes('uitest_grid_v2'))});await own.fill('#gq','100000');await own.click('button:has-text("Add line")');await own.click('button:has-text("Calculate") >> nth=0');await own.waitForTimeout(1200);
const g=await own.innerText('#gres');ok(/tCO2e|t CO2e|gross/i.test(g),'calculation with approved factor succeeds: '+g.slice(0,80).replace(/\n/g,' '));
// retire explicitly and verify the API refuses
await adm.reload();await adm.waitForTimeout(500);
// reload drops session; re-login
const adm2=await sess('admin@platform','Admin-demo-pass-1');
const r2=adm2.locator('.efrow',{hasText:'uitest_grid_v2:'});await r2.locator('.efrt').click();await adm2.waitForTimeout(900);
ok(/retired/.test(await r2.locator('.efst').innerText()),'explicit retire with reason works');
// API refusal for draft / retired / legacy
const tok=await own.evaluate(()=>window.tok);const fs=await (await fetch(B+'/emission-factors',{headers:{Authorization:'Bearer '+tok}})).json();
const bid=(await (await fetch(B+'/buildings',{headers:{Authorization:'Bearer '+tok}})).json())[0].id;
for(const n of ['uitest_nourl','uitest_grid_v2','legacy_grid']){const f=fs.find(x=>x.activity==n)||(await (await fetch(B+'/emission-factors',{headers:{Authorization:'Bearer '+tok}})).json()).find(x=>x.activity==n);
 const fs2=await (await fetch(B+'/emission-factors',{headers:{Authorization:'Bearer '+tok}})).json();const ff=fs2.find(x=>x.activity==n);
 const r=await fetch(B+'/carbon/operational',{method:'POST',headers:{Authorization:'Bearer '+tok,'Content-Type':'application/json'},body:JSON.stringify({building_id:bid,lines:[{factor_id:ff.id,quantity:1,scope:2}]})});ok(r.status==422,n+' ('+ff.status+') refused by API: '+r.status)}
ok(adm.errs.length+own.errs.length+adm2.errs.length==0,'no JS errors '+JSON.stringify([...adm.errs,...own.errs]));
await own.screenshot({path:'/tmp/claude-0/s/952702717944/scratchpad/carbon-ui.png'});
console.log(fails?'FAILED '+fails:'ALL PASSED');await b.close();process.exit(fails?1:0)})()
