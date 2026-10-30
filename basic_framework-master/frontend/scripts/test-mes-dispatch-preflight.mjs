import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p1-execution.js',import.meta.url),'utf8');
let selected=['C1'], calls=0, failure='', published=0;
const chains=[{id:'C1',batchNo:'PB-1',dyeIds:['T1'],linkedScheduled:true,resourceReservations:{receiptNo:'OLD-LOCAL'}},
              {id:'C2',batchNo:'PB-2',linkedScheduled:true}];
const window={addEventListener(){},dispatchEvent(){},
  XinlanDebug:{chains,plans:[{id:'T1',backendTaskId:1,backendPlanId:7,machine:'M1',
    ganttStartAt:'2026-10-24T00:00:00Z',ganttEndAt:'2026-10-24T02:00:00Z'}],execution:{
    current:()=>({state:'LOCKED',lockedChainIds:['C1','C2']}),
    selectedDispatchChainIds:()=>selected,publish:()=>{published++;},
  }},XinlanScheduleApi:{async dispatchResourceReceipts(batchNos){
    calls++;
    if(failure==='network')throw new Error('request failed');
    if(failure==='scope')selected=['C2'];
    return {ready:failure!=='released',batches:batchNos.map(batch_no=>({batch_no,
      ready:failure!=='released',issues:failure==='released'?[{detail:'预占已释放'}]:[],
      receipt:failure==='omitted'?null:{source:'database',batchNo:batch_no,taskIds:[1],reservations:[{id:99}],
        tasks:[{id:1,plan_id:7,machine_code:failure==='changed'?'M2':'M1',
          start_at:'2026-10-24T00:00:00+00:00',end_at:'2026-10-24T02:00:00+00:00'}]},
    }))};
  }}};
const memory=new Map();
vm.runInNewContext(source,{window,document:{addEventListener(){},getElementById(){return null;}},
  localStorage:{getItem:k=>memory.get(k)??null,setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k)},
  CustomEvent:class{},setTimeout(){},console,Date,alert(){}});
const api=window.XinlanP1Execution;
await api.prepareDispatch();
assert.equal(calls,1);
assert.equal(chains[0].resourceReservations.source,'database');
assert(chains[0].databaseResourceCheckedAt>0);

for(const kind of ['network','released','omitted','scope','changed']){
  selected=['C1'];failure=kind;
  chains[0].resourceReservations={source:'database',receiptNo:'STALE'};
  await assert.rejects(api.prepareDispatch());
  assert.equal(chains[0].resourceReservations,undefined,kind+' must clear stale receipts');
}
selected=['C1','C2'];failure='';
await api.prepareDispatch();
assert.equal(chains[1].resourceReservations.batchNo,'PB-2');
assert.equal(api.dispatchCurrent().ok,false);
assert.equal(api.retryDispatch('old').ok,false);
assert.equal(published,0,'no fake dispatch may freeze the version');
assert(!source.includes('MES工位编码暂未匹配'),'remove simulated last-task failure');
console.log('MES database receipt recovery, failure/stale/scope checks and no simulated delivery PASS');

// Execute the actual modal handler: it must await the fresh confirmation check.
const safety=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p0-interaction-safety.js',import.meta.url),'utf8');
const nodes=new Map();
function node(){return {textContent:'',innerHTML:'',disabled:false,className:'',style:{},
  classList:{add(){},remove(){},toggle(){}},focus(){},
  addEventListener(name,fn){this[name]=fn;},querySelector(){return node();}};}
for(const id of ['p0SafeTitle','p0SafeSub','p0SafeBody','p0SafeOk','p0SafeCancel'])nodes.set(id,node());
let prepared=0,dispatchAttempts=0;
const w={addEventListener(){},XinlanDebug:{chains:[],plans:[],execution:{current:()=>({successChainIds:[]})}},
  XinlanP1Execution:{prepareDispatch:async()=>{prepared++;},dispatchCurrent:()=>{dispatchAttempts++;return {ok:false,message:'MES未对接'};}}};
vm.runInNewContext(safety,{window:w,document:{getElementById:id=>nodes.get(id),
  createElement:node,body:{appendChild(){}},addEventListener(){}},
  MutationObserver:class{},setTimeout(){},Date,console});
await w.XinlanP0Safety.guardLifecycle('dispatch');
assert.equal(prepared,1);
await nodes.get('p0SafeOk').click();
assert.equal(prepared,2,'confirmation must re-read database reservations');
assert.equal(dispatchAttempts,1);
assert.equal(nodes.get('p0SafeOk').disabled,false);
console.log('MES async confirmation rechecks database and releases button PASS');

// Execute the real lifecycle validator with otherwise valid resource fixtures.
const loop=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/aps-closed-loop-fixes.js',import.meta.url),'utf8');
const validateSource=loop.slice(loop.indexOf('  function validateLifecycle('),loop.indexOf('  function afterLock('));
const dye={id:'D',machine:'S1',start:'2026-10-24'},weave={id:'W',machine:'3030',start:'2026-10-24'};
const chain={id:'C',order:'MW262005',qty:3000,resourceReservations:{source:'database'},databaseResourceCheckedAt:Date.now()};
const rc={beams:[{},{}],beamCount:2,branchRows:[{weave,beamCount:2,reed:{}}],
  material:{code:'Y1'},yarnDiagnostic:{hardBlocked:false}};
const helpers={
  window:{XinlanReedCapacityCheck:()=>({ready:true})},
  buildResourceAllocation:()=>new Map([['C',rc]]),findChain:()=>chain,
  chainPlans:()=>[dye,weave],orderSource:()=>null,chainDyes:()=>[dye],chainWeaves:()=>[weave],
  legQty:()=>3000,master:()=>({getMachine:()=>({})}),isUnstarted:()=>false,
  mappedMachine:p=>p.machine,machineAvailable:()=>true,plans:()=>[dye,weave],
  activeForConflict:()=>false,overlapPrecise:()=>false,routeStepOf:()=>null,
  dbg:()=>({precheckChain:()=>({runnable:true})}),Date,
};
const validate=new Function(...Object.keys(helpers),validateSource+';return validateLifecycle;')(...Object.values(helpers));
assert.equal(validate({successChainIds:['C']},'dispatch').ok,true);
delete chain.resourceReservations;
assert(validate({successChainIds:['C']},'dispatch').issues.some(x=>x.title.includes('缺少资源锁定回执')));
chain.resourceReservations={source:'database'};chain.databaseResourceCheckedAt=Date.now()-61000;
assert.equal(validate({successChainIds:['C']},'dispatch').ok,false);
console.log('Actual lifecycle validator accepts fresh database facts and rejects absent/stale receipts PASS');
