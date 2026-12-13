const {chromium}=require('playwright');let f=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)f++};
(async()=>{const b=await chromium.launch();const errs=[];
async function sess(u,pw){const p=await (await b.newContext({viewport:{width:1400,height:1100}})).newPage();p.on('pageerror',e=>errs.push(e.message));p.on('dialog',d=>{console.log('DIALOG',d.message());errs.push('dialog '+d.message());d.accept('Superseded by newer release')});await p.goto('http://127.0.0.1:8801/ui');await p.fill('#u',u);await p.fill('#pw',pw);await p.click('button.go');await p.waitForTimeout(1200);await p.click('#nav >> text="Climate"');await p.waitForTimeout(1000);return p}
const adm=await sess('admin@platform','Admin-demo-pass-1');
// find the building coordinates through the API
const tok=await adm.evaluate(()=>window.tok);const bs=await (await fetch('http://127.0.0.1:8801/buildings',{headers:{Authorization:'Bearer '+tok}})).json();const bb=(await (await fetch('http://127.0.0.1:8801/buildings/'+bs[0].id+'/map',{headers:{Authorization:'Bearer '+tok}})).json()).building;
const d=0.02,lat=bb.lat,lon=bb.lon;const gj={type:'FeatureCollection',features:[{type:'Feature',properties:{level:'high',name:'z'},geometry:{type:'Polygon',coordinates:[[[lon-d,lat-d],[lon+d,lat-d],[lon+d,lat+d],[lon-d,lat+d],[lon-d,lat-d]]]}}]};
await adm.click('summary:has-text("Upload layer")');await adm.selectOption('#lh','flood');await adm.fill('#ln','UI test flood');await adm.fill('#lp','Fixture provider');await adm.fill('#lu','https://example.org/f');await adm.fill('#ll','Fixture licence');await adm.fill('#ly','2024');await adm.check('#lt');await adm.fill('#lg',JSON.stringify(gj));await adm.click('button:has-text("Save as draft")');await adm.waitForTimeout(900);
let t=await adm.innerText('#lyr');ok(/UI test flood/.test(t)&&/draft/.test(t),'layer uploaded as draft');
await adm.click('#lyr button:has-text("Approve")');await adm.waitForTimeout(900);t=await adm.innerText('#lyr');ok(/approved/.test(t),'layer approved');
await adm.click('button:has-text("Screen this building")');await adm.waitForTimeout(1200);t=await adm.innerText('#hzr');
ok(/flood: high/.test(t)||/flood\s*:\s*high/.test(t),'flood screens as high for the building: '+t.slice(0,60).replace(/\n/g,' '));ok(/heat: no data/.test(t.replace(/\s+/g,' ')),'hazards without a layer show no data');
await adm.click('#lyr button:has-text("Retire")');await adm.waitForTimeout(900);await adm.click('button:has-text("Screen this building")');await adm.waitForTimeout(1000);t=(await adm.innerText('#hzr')).replace(/\s+/g,' ');ok(/flood: no data/.test(t),'retired layer no longer screens');
ok(errs.filter(e=>!e.startsWith('dialog')).length==0,'no JS errors '+JSON.stringify(errs));console.log(f?'FAILED':'ALL PASSED');await b.close();process.exit(f?1:0)})()
