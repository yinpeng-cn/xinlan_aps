import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('C:/Users/ZhuanZ/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base=new URL('../public/xinlan-v3.3.21/',import.meta.url),dir=new URL('../../../tmp/settings_fix_20261103/',import.meta.url);mkdirSync(dir,{recursive:true});
const template=readFileSync(new URL('index.html',base),'utf8').split('<template id="system-settingsTemplate">')[1].split('</template>')[0];
// Synthetic fixture only; no credentials or factory records are required.
const policy={version:'APS-POLICY-3.0-R001',weights:{due:50,color:20,customer:15,continuity:15},deviceWeights:{completion:40,capacity:30,setup:20,load:10},general:{earlyDays:10,horizonDays:90},customerFactors:{S:1.5,A:1.2,B:1.1,C:1}};
const initialParams=[{id:1,config_key:'xinlan_operational_rules',config_value:JSON.stringify({published:{policy,schedule:{yarn_prep_lead_days:1,warping_lead_days:1},resource:{beam_turnaround_hours:2,beam_type_strict_check:false},customer_levels:['S','A','B','C'].map(grade=>({grade,factor:1,delay_days:0}))}})},{id:2,config_key:'xinlan_notice_channels',config_value:'inapp'}];
const capacity={id:1,mapping_ids:[1],product_ids:[1],product_code:'TEST',product_name:'测试产品',product_category:'测试类别',operation_id:1,operation_name:'染色',resource_type:'MACHINE',resource_code:'P1',mapping_type:'ALLOWED',efficiency_factor:1,min_batch_qty:6756,max_batch_qty:10000,status:'ACTIVE',machine_id:1,machine_code:'P1',machine_name:'测试染机',machine_type:'DYEING',batch_capacity:1680,actual_capacity:1680,capacity_unit:'米/日',effective_capacity:1680,workshop_name:'染色一车间'};
const fixtures={'/api/v1/system/param/list?page_no=1&page_size=100':{data:{items:initialParams}},'/api/v1/xinlan/process-routes/capacity-matrix':{data:[capacity]}};
let params=structuredClone(fixtures['/api/v1/system/param/list?page_no=1&page_size=100'].data.items),calls=[],failSync=false;
params.forEach((row,i)=>row.id=i+1);
const runtime=()=>params.find(r=>r.config_key==='xinlan_operational_rules');
const scripts=['master-data','aps-policy','system-settings','p0-foundation','p0-governance','p0-operations','xinlan-settings-real'];
const html='<meta charset="utf-8"><button data-app-module="process-data" onclick="window.navigated=true">工艺数据</button><div id="host"></div><template id="t">'+template+'</template><script>const host=document.getElementById("host"),root=host.attachShadow({mode:"open"});root.append(document.getElementById("t").content.cloneNode(true));window.XinlanModuleRegistry={getHost:n=>n==="system-settings"?host:null};window.syncCount=0;window.XinlanScheduleApi={sync:async()=>{window.syncCount++}};window.XinlanDebug={schemes:()=>[{id:"REGRESSION",order:"REGRESSION",source:"backend",chains:[{}],due:"2026-12-31",color:"BLUE",customer:"S"}]};</script>'+scripts.map(n=>'<script src="/js/'+n+'.js"></script>').join('');
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
let page;const errors=[],passed=[];
async function open(){
 const context=await browser.newContext();page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));page.on('dialog',d=>d.accept());
 await page.route('**/*',async route=>{
  const req=route.request(),url=new URL(req.url()),path=url.pathname+url.search;let body;
  if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:html});
  if(url.pathname.startsWith('/js/'))return route.fulfill({contentType:'application/javascript',body:readFileSync(new URL('assets/js/'+url.pathname.slice(4),base),'utf8')});
  calls.push({method:req.method(),path});
  if(path.includes('/system/param/list'))body={data:{items:params}};
  else if(path.includes('/system/param/update/')||path==='/api/v1/system/param/create'){
   const data=req.postDataJSON(),id=Number(path.split('/').at(-1)),row=params.find(r=>r.id===id);
   if(row)Object.assign(row,data);else params.push({...data,id:999});body={data:data};
  }else if(path==='/api/v1/system/param/info')body={data:Object.fromEntries(params.map(r=>[r.config_key,r.config_value]))};
  else if(path==='/api/v1/system/user/current/info')body={data:{id:1,username:'isolated-admin',is_superuser:true,roles:[],permissions:[]}};
  else if(path==='/api/v1/system/auth/login-security')body={data:{redis_available:true,locked_accounts:[]}};
  else if(path==='/api/v1/xinlan/workshop-calendars/sync'){
   if(failSync)return route.fulfill({status:500,json:{msg:'isolated sync failure'}});
   body={data:{workshop_calendar_count:2,machine_calendar_count:4}};
  }else body=fixtures[path]||{data:[]};
  return route.fulfill({json:body});
 });
 await page.goto('http://settings.test/');await page.waitForTimeout(500);
}
const ev=fn=>page.evaluate(fn);
const check=async(name,fn)=>{assert.ok(await ev(fn),name);passed.push(name);};
const click=async id=>{await page.evaluate(id=>document.getElementById('host').shadowRoot.getElementById(id).click(),id);await page.waitForTimeout(180);};
try{
 await open();
 await check('13 settings pages rendered',()=>document.getElementById('host').shadowRoot.querySelectorAll('.setting-nav-item:not([style*="display:none"])').length===13);
 await check('five device objectives present',()=>document.getElementById('host').shadowRoot.querySelectorAll('.weight-row[data-scope="device"]').length===5);
 await ev(()=>{const r=document.getElementById('host').shadowRoot;for(const key of ['completion','capacity','setup','load','energy']){const el=r.querySelector(`.weight-row[data-scope="device"][data-key="${key}"] .weight-input`);el.value={completion:35,capacity:30,setup:20,load:10,energy:5}[key];el.dispatchEvent(new Event('input',{bubbles:true}));}const el=r.getElementById('apsCustomerDelayS');el.value='7';el.dispatchEvent(new Event('input',{bubbles:true}));});
 await ev(()=>{const r=document.getElementById('host').shadowRoot;r.getElementById('yarnPrepLeadDays').value='2';r.getElementById('warpingLeadDays').value='3';});
 await click('saveBtn');
 assert.deepEqual(JSON.parse(runtime().config_value).draft.settingsPayload.schedule,{yarn_prep_lead_days:2,warping_lead_days:3});
 assert.deepEqual(JSON.parse(runtime().config_value).published.schedule,{yarn_prep_lead_days:1,warping_lead_days:1});passed.push('preparation draft persists without changing published rules');
 assert.equal(JSON.parse(runtime().config_value).draft.settingsPayload.customerLevels.find(r=>r.grade==='S').delay_days,7,'draft customer delay');passed.push('customer draft persists server payload');
 await page.context().close();await open();
 await check('customer draft survives new session',()=>document.getElementById('host').shadowRoot.getElementById('apsCustomerDelayS').value==='7');
 await check('preparation draft survives new browser session',()=>{const r=document.getElementById('host').shadowRoot;return r.getElementById('yarnPrepLeadDays').value==='2'&&r.getElementById('warpingLeadDays').value==='3'});
 await click('customerLevelManageBtn');
 await check('customer maintenance only S/A/B/C',()=>[...document.getElementById('host').shadowRoot.querySelector('#fGrade').options].map(r=>r.value).join(',')==='S,A,B,C');
 await click('modalCancel');
 await ev(()=>window.XinlanMasterData.registerMachines([{id:'P1',type:'DYEING',workshop:'染色一车间'},{id:'W1',type:'WEAVING',workshop:'织造一车间'}]));await click('addMappingBtn');
 await check('DYEING machine available in fixed mapping',()=>[...document.getElementById('host').shadowRoot.querySelector('#fLine').options].some(r=>r.value==='P1'));await click('modalCancel');
 await check('mapping replace removes deleted entries and exact product match',()=>{const m=window.XinlanMasterData;m.registerFixedMappings([{id:'a',product:'ABC',spec:'S',dyeMachineId:'P1'}]);m.registerFixedMappings([]);if(m.state.fixedMappings.length)return false;m.registerFixedMappings([{id:'b',product:'ABC',spec:'S',dyeMachineId:'P1'}]);return !m.getFixedMapping({product:'AB',spec:'S'})});
 await click('govRuleTrialBtn');await check('trial automatically loads backend chains',()=>window.syncCount===1&&window.XinlanRuleGovernance.getState().draft.status==='TESTED');
 const previous=structuredClone(JSON.parse(runtime().config_value).published);
 await click('govRulePublishBtn');
 assert.notEqual(JSON.parse(runtime().config_value).published.policy.version,previous.policy.version,'publication');passed.push('publication stores complete server history');
 assert.deepEqual(JSON.parse(runtime().config_value).published.schedule,{yarn_prep_lead_days:2,warping_lead_days:3});passed.push('publishing activates both preparation controls');
 const oldVersion=previous.policy.version;
 await page.context().close();await open();
 await page.evaluate(v=>window.XinlanRuleGovernance.rollback(v),oldVersion);await page.waitForTimeout(150);
 const reverted=JSON.parse(runtime().config_value).published;
 assert.deepEqual(reverted.schedule,previous.schedule);passed.push('rollback restores preparation controls');
 assert.deepEqual(reverted.resource,previous.resource);assert.deepEqual(reverted.customer_levels,previous.customer_levels);passed.push('new session rollback restores full resources and customers');
 await click('p0SyncCalendar');assert.ok(calls.some(c=>c.method==='POST'&&c.path==='/api/v1/xinlan/workshop-calendars/sync'));passed.push('calendar synchronization calls backend POST');
 failSync=true;await click('p0SyncCalendar');await check('calendar failure shown without success',()=>document.getElementById('host').shadowRoot.getElementById('toast').textContent.includes('失败'));failSync=false;
 await click('p0AddCapacity');await check('add capacity navigates to process data',()=>window.navigated===true);
 await check('beam compatibility switch cannot be disabled',()=>{const r=document.getElementById('host').shadowRoot;const el=[...r.querySelectorAll('.setting-row')].find(row=>row.querySelector('.setting-name')?.textContent==='轴型与机型强校验')?.querySelector('.config-switch');el.click();return el.classList.contains('on')&&el.getAttribute('aria-disabled')==='true'});
 await ev(()=>{const r=document.getElementById('host').shadowRoot;const el=r.getElementById('apsEarlyDays');el.value='-1';el.dispatchEvent(new Event('input',{bubbles:true}));});const count=calls.filter(r=>r.method==='PUT').length;await click('saveBtn');assert.equal(calls.filter(r=>r.method==='PUT').length,count);passed.push('invalid numeric settings rejected before write');
 await click('restoreBtn');await check('restore defaults leaves reviewable form and five valid defaults',()=>{const r=document.getElementById('host').shadowRoot;return r.getElementById('apsEarlyDays').value==='10'&&[...r.querySelectorAll('.weight-row[data-scope="device"] .weight-input')].reduce((s,e)=>s+Number(e.value),0)===100});

 await ev(()=>{const r=document.getElementById('host').shadowRoot;for(const el of r.querySelectorAll('[data-notice-channel]')){el.checked=false;}const el=r.querySelector('[data-notice-channel]');el.dispatchEvent(new Event('change',{bubbles:true}));});await page.waitForTimeout(180);
 assert.equal(params.find(r=>r.config_key==='xinlan_notice_channels').config_value,'');passed.push('empty notification selection persists as empty');
 await page.context().close();await open();await check('empty notification selection survives new session',()=>![...document.getElementById('host').shadowRoot.querySelectorAll('[data-notice-channel]')].some(e=>e.checked));
 await ev(()=>{window.exports=[];URL.createObjectURL=blob=>{blob.text().then(t=>window.exports.push(t));return 'blob:http://settings.test/export'};HTMLAnchorElement.prototype.click=function(){};});await click('exportBtn');
 await check('config export excludes immediate security, permission and backup controls',()=>{const data=JSON.parse(window.exports.at(-1));return [...data.inputs,...data.switches,...data.checks].every(row=>!(/panel-(security|permission|backup)/.test(row.key)))&&data.policy&&Object.hasOwn(data.policy.deviceWeights,'energy')});
 assert.deepEqual(errors,[]);passed.push('no uncaught browser errors');
 writeFileSync(new URL('browser-results.json',dir),JSON.stringify({environment:'isolated browser fixture; real source; in-memory API',passed,calls},null,2));
 console.log(JSON.stringify({passed:passed.length,checks:passed}));
}catch(e){console.log('FAIL: '+e.message);writeFileSync(new URL('browser-failure.json',dir),JSON.stringify({error:e.message,errors,passed,calls},null,2));process.exitCode=1;}finally{await browser.close();}

