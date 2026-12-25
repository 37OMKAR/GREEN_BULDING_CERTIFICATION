const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await (await b.newContext({viewport:{width:1400,height:1000}})).newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('dialog',d=>{errs.push('dialog '+d.message());d.accept()});
await p.goto('http://127.0.0.1:8801/ui');await p.fill('#u','owner@demo');await p.fill('#pw','Demo-pass-1234');await p.click('button.go');await p.waitForTimeout(1200);
await p.click('#nav >> text="Energy & water performance"');await p.waitForTimeout(1200);
let t=await p.innerText('#out');console.log(/Energy and water performance/.test(t)&&/Baselines/.test(t)?'PASS page renders':'FAIL render');
await p.selectOption('#blk','water_intensity');await p.fill('#blv','150');await p.fill('#blp','2023');await p.click('button:has-text("Set baseline")');await p.waitForTimeout(1000);
t=await p.innerText('#out');console.log(/water[ _]intensity: 150/i.test(t)?'PASS baseline saved and listed':'FAIL baseline');console.log(errs.length?'FAIL errors '+errs.join('|'):'PASS no JS errors/dialogs');await b.close()})()
