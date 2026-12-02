const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'../public/xinlan-v3.3.21/assets/js/plan-schedule.js'),'utf8');
const parsed=ts.createSourceFile('plan-schedule.js',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS);
function fn(name){let result;function visit(n){if(ts.isFunctionDeclaration(n)&&n.name?.text===name)result=n.getText(parsed);ts.forEachChild(n,visit)}visit(parsed);assert.ok(result,name);return result}
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const readinessResult=id=>({chains:[{
  batch_id:id,production_order_no:`PO-${id}`,batch_no:`BATCH-${id}`,
  checks:[{key:'beam',state:'ok'}],
}]});

test('thousand-order startup uses six summary requests and no detail requests',async()=>{
  let calls=0,details=0;
  const contexts=Array.from({length:1024},(_,id)=>({detail_loaded:false,production_order_id:id+1,production_order_no:`PO-${id}`,production_order:{id:id+1,quantity:1000},batches:[{id,quantity:1000,status:'READY'}]}));
  const sandbox={O:[],xinlanProductionLoadGeneration:0,xinlanFetchOperationalRules:async()=>{},
    window:{XinlanBackend:{productionBatches:{context:async()=>{details++},summaries:async(page,size)=>{calls++;return {items:contexts.slice((page-1)*size,page*size),has_more:page*size<contexts.length}}}}},
    xinlanDedupeSchemeHistory:x=>x,xinlanFormatAuditTimestamp:x=>x,xinlanBatchCapacityDraft:()=>0,xinlanBatchMaxQty:()=>1000,
    xinlanActiveDatabaseBatches:o=>o.dbBatches,
    xinlanDyeWorkshopOptionsForCard:()=>[],xinlanDyeWorkshopDrafts:new Map(),
    xinlanBackendOrderCount:0,xinlanBackendPendingOrderCount:0,xinlanBackendBatchCount:0,
    tt:()=>({}),dt:()=>{},console};
  vm.createContext(sandbox);
  vm.runInContext([
    fn('xinlanReadOrderSummaries'),
    fn('xinlanProductionStage'),
    fn('xinlanPreserveManualBatchSelection'),
    fn('xinlanLoadBackendProductionOrders'),
    'this.load=xinlanLoadBackendProductionOrders',
  ].join('\n'),sandbox);
  assert.equal(await sandbox.load(),true);assert.equal(sandbox.O.length,1024);assert.equal(calls,6);assert.equal(details,0);
  assert.ok(sandbox.O.every(o=>o.backendDetailLoaded===false));
  sandbox.window.XinlanBackend.productionBatches.summaries=async()=>({items:[],has_more:false});
  await sandbox.load();assert.equal(sandbox.O.length,0);
});

test('detail requests deduplicate and stale replies cannot replace a newer sync',async()=>{
 let calls=0,merges=0;const order={order:'PO-1',backendDetailLoaded:false};
 const sandbox={O:[order],xinlanProductionLoadGeneration:1,xinlanOrderDetailRequests:new Map(),
 window:{XinlanBackend:{productionBatches:{context:async()=>{calls++;await delay(20);return {production_order_no:'PO-1'}}}}},
 xinlanLoadBackendProductionOrders:async()=>{merges++}};
 vm.createContext(sandbox);vm.runInContext(fn('xinlanEnsureOrderDetail')+';this.ensure=xinlanEnsureOrderDetail',sandbox);
 await Promise.all([sandbox.ensure(order),sandbox.ensure(order)]);assert.equal(calls,1);assert.equal(merges,1);
 const stale=sandbox.ensure(order);sandbox.xinlanProductionLoadGeneration++;
 assert.equal(await stale,null);assert.equal(merges,1);
});

function readinessHarness(readiness){
 const listeners=new Map(),registered=[],errors=[];
 const list={
   innerHTML:'',
   setAttribute(){},
   removeAttribute(){},
   querySelector(selector){
     assert.equal(selector,'[data-overview-sync-retry]');
     assert.match(this.innerHTML,/data-overview-sync-retry/);
     return {addEventListener(){}};
   },
 };
 const sandbox={console,Map,Set,Promise,CustomEvent:class{constructor(type,options){this.type=type;this.detail=options.detail}},
 xinlanBackendReadiness:new Map(),overviewSelectionTargets:[],E:[],d:'overview',
 e:id=>id==='linkageList'?list:null,Pt:()=>{},ce:()=>{},
 xinlanRenderExecutionBar:()=>{},he:message=>errors.push(message),
 window:{setTimeout,clearTimeout,XinlanBackend:{schedule:{readiness}},XinlanReadinessBridge:{register:rows=>{registered.push(...rows);return rows.length}},
 addEventListener:(type,handler)=>{if(!listeners.has(type))listeners.set(type,[]);listeners.get(type).push(handler)},
 dispatchEvent:event=>{for(const handler of listeners.get(event.type)||[])handler(event)}}};
 vm.createContext(sandbox);
 const start=source.indexOf('  let xinlanOverviewSyncActive =');
 const end=source.indexOf('  function xinlanChainDueVerdict',start);
 vm.runInContext([
   fn('xinlanMapLimited'),
   fn('xinlanSyncOverviewSelectAll'),
   source.slice(start,end),
   'this.begin=xinlanBeginOverviewSync;this.sync=xinlanSyncBackendReadiness;',
 ].join('\n'),sandbox);
 return {sandbox,list,registered,errors,listeners};
}

test('readiness is bounded to four concurrent requests and failures stay visible',async()=>{
 let active=0,max=0,calls=0;
 const h=readinessHarness(async id=>{calls++;max=Math.max(max,++active);await delay(15);active--;if(id===4)throw Error('test failure');return readinessResult(id)});
 const finished=new Promise(resolve=>h.sandbox.window.addEventListener('xinlan:readiness-loaded',resolve));
 h.sandbox.begin([]);h.sandbox.sync([1,2,3,4,5,6,7,8,9,10,10]);
 const event=await finished;assert.equal(calls,10);assert.equal(max,4);assert.deepEqual(Array.from(event.detail.failedPlanIds),[4]);
 assert.match(h.list.innerHTML,/读取失败/);assert.equal(h.registered.length,9);
});

test('a newer overview discards stale readiness and shares the concurrency budget',async()=>{
 let active=0,max=0;
 const h=readinessHarness(async id=>{max=Math.max(max,++active);await delay(60);active--;return readinessResult(id)});
 h.sandbox.begin([]);h.sandbox.sync([1,2,3,4,5,6,7,8]);await delay(180);
 h.sandbox.begin([]);const finished=new Promise(resolve=>h.sandbox.window.addEventListener('xinlan:readiness-loaded',resolve));h.sandbox.sync([99]);
 await finished;assert.ok(max<=4);assert.deepEqual(h.registered.map(x=>x.batch_id),[99]);
});

test('empty workshop replies do not release the gate while readiness is running',async()=>{
 const h=readinessHarness(async id=>{await delay(100);return readinessResult(id)});
 const events=[];h.sandbox.window.addEventListener('xinlan:readiness-loaded',e=>events.push(e));
 h.sandbox.begin([]);h.sandbox.sync([1,2]);await delay(180);h.sandbox.sync([]);
 await delay(25);assert.equal(events.length,0);
 await delay(120);assert.equal(events.length,1);assert.equal(h.registered.length,2);
});

test('overlapping workshop batches publish readiness only after both batches finish',async()=>{
 const h=readinessHarness(async id=>{await delay(id===1?220:60);return readinessResult(id)});
 const events=[];h.sandbox.window.addEventListener('xinlan:readiness-loaded',e=>events.push(e));
 h.sandbox.begin([]);h.sandbox.sync([1]);await delay(180);h.sandbox.sync([2]);
 await delay(250);assert.equal(events.length,0);
 await delay(100);assert.equal(events.length,1);assert.deepEqual(h.registered.map(x=>x.batch_id),[1,2]);
});
