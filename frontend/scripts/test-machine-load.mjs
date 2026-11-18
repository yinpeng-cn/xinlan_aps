import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)('playwright');
const base=new URL('../public/xinlan-v3.3.21/',import.meta.url);
const index=fs.readFileSync(new URL('index.html',base),'utf8');
const template=index.match(/<template id="business-analysisTemplate">([\s\S]*?)<\/template>/)[1];
const script=fs.readFileSync(new URL('assets/js/business-analysis.js',base),'utf8');
const css=fs.readFileSync(new URL('assets/css/business-analysis.css',base),'utf8');
const browser=await chromium.launch({headless:true,channel:'msedge'});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('http://machine.test/**',route=>route.fulfill({contentType:'text/html',body:'<div id="businessAnalysisHost" data-initial-mode="load"></div>'}));
 await page.goto('http://machine.test/');
 await page.evaluate(({template,css})=>{
  document.querySelector('#businessAnalysisHost').attachShadow({mode:'open'}).innerHTML='<style>'+css+'</style>'+template;
  const sample={availability_calculated_from:'2026-11-03T09:00:00+08:00',workshop_name:'片染一车间',machine_type:'片染',load_percent:0,status:'AVAILABLE',status_text:'空闲',status_basis:'最近回执已完成',execution_source:'MES任务回执',status_updated_at:'2026-11-03T09:00:00+08:00',execution_state:'IDLE',availability_basis:'仅按计划计算',available_minutes:20160,planned_minutes:0,task_count:0,risk_level:'NORMAL',daily:[],window:{from_at:'2026-11-03T00:00:00+08:00',to_at:'2026-11-17T00:00:00+08:00'}};
  window.loadCalls=[];
  window.XinlanScheduleApi={workshops:async()=>[],machineLoad:async params=>{
   window.loadCalls.push(params);
   return [{...sample,machine_code:'P1',available_now:true,earliest_available_at:'2026-11-03T09:00:00+08:00'},
    {...sample,machine_code:'P2',machine_model:'TEST-MODEL',available_now:false,earliest_available_at:'2026-11-05T14:30:00+08:00'},
    {...sample,machine_code:'P3',status:'FAULT',status_text:'故障',risk_level:'STOPPED',availability_text:'待核实恢复时间',earliest_available_at:null},
    {...sample,machine_code:'P4',execution_state:'CONFLICT',status_text:'运行',status_basis:'已上机却有了机时间',risk_level:'NORMAL',availability_kind:'PLAN',judgment_text:'可承接',availability_basis:'执行时间冲突，显示计划空档',earliest_available_at:'2026-11-06T10:00:00+08:00'},
    {...sample,machine_code:'P5',status:'STOPPED',status_text:'STOPPED',risk_level:'STOPPED',earliest_available_at:null},
    {...sample,machine_code:'P6',availability_calculated_from:null,status_text:null,execution_state:null,earliest_available_at:'2026-11-03T00:00:00+08:00'},
    {...sample,machine_code:'P7',earliest_available_at:'2026-11-03T00:00:00+08:00'}];
  }};
 },{template,css});
 await page.addScriptTag({content:script});
 await page.locator('#loadBody tr').nth(2).waitFor();
 const header=await page.locator('thead').textContent();
 assert.match(header,/未来14天负荷/);assert.doesNotMatch(header,/已建链方案/);
 const rows=page.locator('#loadBody tr');
 assert.match(await rows.nth(0).innerText(),/片染.*预计 2026\/11\/03.*运行.*可承接/s);
 assert.match(await rows.nth(1).innerText(),/TEST-MODEL.*2026\/11\/05/s);
 assert.match(await rows.nth(2).innerText(),/待核实恢复时间.*停机.*故障/s);
 assert.match(await rows.nth(3).innerText(),/预计 2026\/11\/06.*运行.*可承接/s);
 assert.match(await rows.nth(4).innerText(),/停机/);
 for(const i of [5,6]){assert.match(await rows.nth(i).innerText(),/待核实.*运行/s);assert.doesNotMatch(await rows.nth(i).innerText(),/00:00/);}
 assert.deepEqual(await page.evaluate(()=>window.loadCalls),[{}]);
 await page.locator('#loadSync').click();
 await page.waitForFunction(()=>window.loadCalls.length===2);
 assert.doesNotMatch(await page.locator('#bizToast').textContent(),/已同步MES/);
 await rows.nth(1).locator('[data-device]').click();
 assert.match(await page.locator('#bizDrawerBody').textContent(),/不保证特定订单可以排入/);
 await page.locator('#bizDrawerClose').click();
 await rows.nth(3).locator('[data-device]').click();
 assert.match(await page.locator('#bizDrawerBody').textContent(),/已上机却有了机时间/);
 assert.deepEqual(errors,[]);
 console.log('PASS: future14 window, machine model, documented status, current/planned gaps, missing recovery and refresh');
}finally{await browser.close()}
