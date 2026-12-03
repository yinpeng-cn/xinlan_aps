import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const listeners=new Map(),requests=[];
let failDye=false,withoutDye=false,trial=false,holdDyeSummary,planId=3,clock=0;
let beamOutputOffsetMinutes=null;
const now=Date.now();
const weaveDeadline=now-1000-90*60_000;
class TestDate extends Date { static now(){return now+clock;} }
const window={localStorage:{getItem:()=>null},sessionStorage:{getItem:()=>null},
  addEventListener:(name,fn)=>{const list=listeners.get(name)||[];list.push(fn);listeners.set(name,list);},
  dispatchEvent(event){for(const fn of listeners.get(event.type)||[])fn(event);},setTimeout};
const document={body:{dataset:{planMode:'overview'}},getElementById:()=>null,addEventListener(){}};
const fetch=async url=>{
  requests.push(url);
  const endpoint=new URL(url,'http://localhost'),workshop=endpoint.searchParams.get('workshop');
  if(workshop==='染色'&&endpoint.searchParams.get('include')==='dye_summary'&&holdDyeSummary) await holdDyeSummary;
  if(failDye && workshop==='染色') {
    return {ok:false,json:async()=>({detail:'染色车间接口暂不可用'})};
  }
  const requestedPlanId=Number(endpoint.searchParams.get('plan_ids'));
  const data=url.includes('/overview')?{plan_ids:[planId],plans:[{id:planId,status:'CONFIRMED'}],
    tasks:[{batch_id:1,batch_ids:[1,2]},{batch_id:2}],devices:[]}:
    workshop==='染色'&&withoutDye?[]:
    [{id:`${requestedPlanId}:${workshop}`,plan_id:requestedPlanId,process:workshop,order:`PO${requestedPlanId}`,batchNo:'B1',qty:1,
      status:trial?'scheduled':'locked',backendPlanStatus:trial?'TRIAL':'CONFIRMED',backendTaskStatus:'SCHEDULED',backendLockState:trial?'UNLOCKED':'LOCKED',mergeMembers:[],
      beamPreparationMinutes:0,operationTransferMinutes:90,
      backendBatchId:1,
      beamProductionWindows:workshop==='织造'&&beamOutputOffsetMinutes!==null?[{
        batch_id:1,operation_code:'OP-108',
        start_at:new Date(weaveDeadline+(beamOutputOffsetMinutes-60)*60_000).toISOString(),
        end_at:new Date(weaveDeadline+beamOutputOffsetMinutes*60_000).toISOString(),
      }]:[],
      start:workshop==='染色'?now-3000:now-1000,end:workshop==='染色'?now-2000:now+600000}];
  return {ok:true,json:async()=>({data})};
};
const plans=[],chains=[],noop=()=>{};
const context=vm.createContext({window,document,fetch,AbortSignal,URLSearchParams,Date:TestDate,
  CustomEvent:class{constructor(name,options){this.type=name;this.detail=options.detail;}},setTimeout,console,
  A:plans,E:chains,O:[],e:()=>null,Pt:noop,he:noop,
  mapBackendTask:row=>({...row}),rebuildBackendMachines:noop,alignGanttWindowToBackendTasks:noop,
  xinlanGanttStartDate:row=>new Date(row.start),xinlanGanttEndDate:row=>new Date(row.end),
  xinlanChainWeaves:chain=>plans.filter(row=>chain.weaveIds.includes(row.id)),
  xinlanChainWarpingWindow:()=>({}),
  xinlanParseGanttDateTime:()=>null,xinlanFormatGanttDateTime:date=>date.toISOString(),
  xinlanRecomputePlanConflicts:noop,xinlanLoadBeamLedgerForTasks:noop,
  xinlanBeginOverviewSync:noop,xinlanFinishOverviewSyncIfReady:noop,xinlanSyncBackendReadinessFromTasks:noop});
const planSource=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
for (const [start,end] of [['xinlanHandoverPolicy','xinlanMinutesText'],['xinlanChainBeamOutput','xinlanChainWarpingWindow']]) {
  vm.runInContext(planSource.slice(planSource.indexOf(`  function ${start}(`),planSource.indexOf(`  function ${end}(`)),context);
}
const rebuildStart=planSource.indexOf('      function rebuildBackendSchedule(tasks)');
const workshopListenersEnd=planSource.indexOf('    })(),',rebuildStart);
assert.ok(rebuildStart>=0&&workshopListenersEnd>rebuildStart);
vm.runInContext(`(function(){ const backendTasksById=new Map(); let backendRenderScheduled=false,
  xinlanOverviewSyncActive=false,xinlanOverviewSyncWorkshops=new Set(),xinlanOverviewSyncReadinessDone=false,
  xinlanOverviewSyncFailureDetails=[];\n${planSource.slice(rebuildStart,workshopListenersEnd)}\n})()`,context);
vm.runInContext(fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/schedule-api.js',import.meta.url),'utf8'),context);
const enter=mode=>{for(const fn of listeners.get('xinlan:module-changed')||[])fn({detail:mode});};
const settle=()=>new Promise(setImmediate);
assert.equal(requests.length,0,'home must not eagerly query scheduling');
enter({name:'plan',mode:'pending'});enter({name:'business-analysis',mode:'monitor'});await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,1,'pending batches preload the overview badge');
assert.equal(requests.filter(x=>x.includes('/tasks')).length,0,'pending batches and monitor do not load schedule tasks');
assert.equal(window.XinlanScheduleApi.overviewBatchCount(),2,'merged tasks count each batch once');
enter({name:'plan',mode:'overview'});enter({name:'plan',mode:'overview'});await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,1,'first entry triggers exactly one in-flight overview');
assert.equal(requests.filter(x=>x.includes('/tasks')).length,2,'overview loads both workshops');
const currentWeaving=()=>plans.find(plan=>plan.process==='织造');
assert.equal(currentWeaving()?.status,'locked','woven batch waits for its dye predecessor');
requests.length=0;
await window.XinlanScheduleApi.sync(true,{workshop:'织造'}); await settle();
assert.equal(currentWeaving()?.status,'locked','forced refresh after formal scheduling keeps the dye predecessor');
assert.equal(chains[0].dyeIds.length,1,'formal scheduling keeps the full chain');
requests.length=0;
enter({name:'plan',mode:'weaving'});await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,0,'workshop uses the current overview plan IDs');
assert.equal(requests.filter(x=>x.includes('/tasks')).length,0,'weaving reuses the same tasks and coverage from overview');
requests.length=0;
for(const mode of ['overview','weaving','overview']) { enter({name:'plan',mode}); await settle(); }
assert.deepEqual(requests,[],'revisited scopes reuse loaded data');
failDye=true;
enter({name:'plan',mode:'dye'}); await settle();
assert.equal(requests.length,1);
assert.equal(currentWeaving()?.status,'locked','failed dye data cannot certify that weaving has no predecessor');
failDye=false;
enter({name:'plan',mode:'dye'}); await settle();
assert.ok(requests.slice(1).some(url=>url.includes(encodeURIComponent('染色'))),'failed workshop can be tried again');
requests.length=0;
await window.XinlanScheduleApi.sync(true); await settle();
assert.equal(requests.filter(x=>x.includes('/overview')).length,1,'forced refresh fetches new plan IDs');
assert.equal(requests.filter(x=>x.includes('/tasks')).length,2,'forced refresh reloads both workshops');
requests.length=0;
await Promise.all([window.XinlanScheduleApi.sync(true),window.XinlanScheduleApi.sync(true)]);
assert.equal(requests.filter(x=>x.includes('/overview')).length,2,'an explicit refresh can follow an earlier request started before a write');
requests.length=0;
clock=60001;planId=4;
enter({name:'plan',mode:'weaving'});await settle();
assert.equal(currentWeaving()?.plan_id,4,'workshop reloads after expiry');
assert.equal(currentWeaving()?.status,'locked','expiry reloads dye before using the new weaving state');
assert.deepEqual(plans.map(plan=>plan.plan_id),[4,4],'new snapshot keeps both workshops and drops old plan tasks');
requests.length=0;
enter({name:'plan',mode:'overview'});await settle();
assert.deepEqual(requests,[],'overview can reuse the refreshed shared snapshot');

let releaseDyeSummary;
holdDyeSummary=new Promise(resolve=>{releaseDyeSummary=resolve;});
const firstRefresh=window.XinlanScheduleApi.sync(true);
await settle();
planId=5;
const nextRefresh=window.XinlanScheduleApi.sync(true,{workshop:'织造'});
const nextMenu=window.XinlanScheduleApi.sync(false,{workshop:'染色'});
await settle();
assert.equal(requests.filter(url=>url.includes('/overview')).length,1,'another snapshot waits for the pending workshop reads');
assert.equal(requests.filter(url=>url.includes('include=dye_resources')).length,0,'summary and detail do not announce overlapping scopes');
holdDyeSummary=null;
releaseDyeSummary();
await Promise.all([firstRefresh,nextRefresh,nextMenu]);
assert.deepEqual(plans.map(plan=>plan.plan_id),[5,5],'the post-write snapshot wins on both workshops');
assert.equal(requests.filter(url=>url.includes('include=dye_resources')).length,1,'dye detail upgrades the latest snapshot once');

withoutDye=true;
await window.XinlanScheduleApi.sync(true,{workshop:'织造'});
assert.equal(currentWeaving()?.status,'running','a known empty dye result allows weaving to run');
trial=true;
await window.XinlanScheduleApi.sync(true);
assert.notEqual(chains[0].linkedScheduled,true,'trial remains unlocked');
assert.equal(chains[0].beamNeedAt,new Date(currentWeaving().start-90*60_000).toISOString(),'trial weaving without dye still has a deadline');
assert.equal(chains[0].handover,'','missing output is kept separate from the calculated deadline');
assert.equal(chains[0].buffer,null,'missing output has no calculable buffer');
for (const [offset,buffer,status] of [[-90,1,'normal'],[0,0,'normal'],[10,-1,'risk']]) {
  beamOutputOffsetMinutes=offset;
  await window.XinlanScheduleApi.sync(true,{workshop:'织造'});
  assert.equal(chains[0].handover,new Date(weaveDeadline+offset*60_000).toISOString());
  assert.equal(chains[0].buffer,buffer);
  assert.equal(chains[0].status,status);
}
console.log('PASS: scope caching, failed workshop retry, cross-workshop status, queued refreshes, and beam handover');

const cacheSource = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/xinlan-fetch-dedupe.js', import.meta.url), 'utf8');
let requestCount = 0;
let releaseOldRead;
const cacheWindow = {fetch: async (_path, init) => {
  if (init?.method === 'POST') return new Response('written');
  const number = ++requestCount;
  if (number === 4) await new Promise(resolve => { releaseOldRead = resolve; });
  return new Response(String(number));
}};
vm.runInNewContext(cacheSource, {window:cacheWindow, location:{origin:'http://localhost'}, URL, Headers, Request, Response});
const url = '/api/v1/xinlan/schedules/overview';
const authA = {headers:{Authorization:'Bearer synthetic-a'}};
const authB = {headers:{Authorization:'Bearer synthetic-b'}};
assert.equal(await (await cacheWindow.fetch(url, authA)).text(), '1');
assert.equal(await (await cacheWindow.fetch(url, authA)).text(), '1');
assert.equal(await (await cacheWindow.fetch(url, {...authA,cache:'no-store'})).text(), '2');
assert.equal(await (await cacheWindow.fetch(url, authB)).text(), '3');
cacheWindow.XinlanFetchCache.clear();
const readBeforeWrite = cacheWindow.fetch(url, authA);
await cacheWindow.fetch(url, {...authA,method:'POST'});
assert.equal(await (await cacheWindow.fetch(url, authA)).text(), '5');
releaseOldRead();
assert.equal(await (await readBeforeWrite).text(), '4');
assert.equal(await (await cacheWindow.fetch(url, authA)).text(), '5');
console.log('PASS: force bypasses shared fetch cache, credentials isolate cache, and old reads cannot refill after writes');
