import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const fn=(name,next)=>source.slice(source.indexOf(`  ${name}`),source.indexOf(`  ${next}`,source.indexOf(`  ${name}`)));
const plans=[1,2,3,4,5].map(id=>({id:`T${id}`,backendTaskId:id,status:'locked',source:'backend',
  backendTaskStatus:'SCHEDULED',start:'2026-10-27',machine:'P8',backendMachineReservationHeld:true}));
const chains=[{id:'C1',ids:['T1','T2','T3']},{id:'C2',ids:['T3','T4']},{id:'C3',ids:['T5']}];
chains.forEach(c=>Object.assign(c,{linkedScheduled:true,resourceReservations:{old:true},databaseResourceCheckedAt:99}));
let submit,fail='',calls=0,syncs=0,refreshes=0,messages=[];
const ctx={xinlanUnlockDecisions:new Map(),A:plans,E:chains,M:new Set(['T1']),apsUnlockRequests:[],apsExecutionAudit:[],apsUnlockRequestSeq:1,
  apsPlanVersions:[],apsCurrentVersion:{versionNo:'V1',state:'LOCKED',lockedChainIds:['C1','C2','C3']},window:{XinlanScheduleApi:{async requestUnlock(ids,reason){calls++;
    assert.deepEqual(Array.from(ids),[1,2,3,4],'request includes shared-task chains');
    assert.equal(reason,'设备故障需要重排');
    if(fail==='network')throw Error('network');
    return {requestNo:'ULK-1',status:'PENDING'};
  },async decideUnlock(no,approve){
    assert.equal(no,'ULK-1');assert.equal(approve,true);
    if(fail==='network')throw Error('network');
    return {released:fail!=='release',task_ids:[1,2,3,4]};
  },async sync(force){assert.equal(force,true);syncs++;}}},Ct:c=>c.ids.map(id=>plans.find(p=>p.id===id)),
  xinlanUnlockPolicy:()=>({approverRole:'计划主管',requestExpiryHours:24}),
  xinlanChainBatchNo:c=>c.id,Je:(title,html,cb)=>{submit=cb;},F:v=>v,
  e:()=>({value:'设备故障需要重排'}),he:(msg)=>messages.push(msg),
  xinlanExecutionCompactDate:()=>'',xinlanExecutionNow:()=>'',xinlanCurrentGanttUser:()=>'',
  async xinlanRefreshUnlockRequests(){refreshes++;},
  xinlanRenderExecutionBar(){},Pt(){},ce(){},Fe(){}};
vm.createContext(ctx);
vm.runInContext(fn('function xinlanFindChainsByPlanIds','function xinlanRejectUnlockRequest')+
  fn('function Ge()','function Ve()')+
  fn('function xinlanTaskOccupiesMachine','// 校验卡片里的时窗文案'),ctx);
vm.runInContext('Ge()',ctx);
assert.equal(calls,0,'opening the dialog must not release resources');
for(const mode of ['network']){
  fail=mode;
  assert.equal(await submit(),false);
  assert.equal(syncs,0,'failed/incomplete release cannot refresh as success');
  assert.equal(ctx.M.size,1,'failed release keeps selection');
  assert.equal(plans[0].status,'locked','no local success simulation');
}
fail='';
assert.equal(await submit(),true);
assert.equal(syncs,0,'submitting approval cannot unlock or refresh as released');
assert.equal(refreshes,1,'pending request is read back from server');
assert.equal(ctx.M.size,0);
assert(plans.every(p=>p.status==='locked' && p.backendMachineReservationHeld),'request keeps locks and reservations');
assert.equal(chains[2].linkedScheduled,true,'unrelated chain is untouched');
assert(messages.some(x=>x.includes('资源继续锁定')));
vm.runInContext(fn('async function xinlanApproveUnlock','async function xinlanShowUnlockApprovals'),ctx);
for (const mode of ['network','release']) {
  fail=mode;await assert.rejects(()=>ctx.xinlanApproveUnlock({requestNo:'ULK-1',status:'PENDING'}));
  assert.equal(syncs,0);
}
fail='';await ctx.xinlanApproveUnlock({requestNo:'ULK-1',status:'PENDING'});
assert.equal(syncs,1,'only server approval with complete release re-reads formal plan');
await assert.rejects(()=>ctx.xinlanApproveUnlock({status:'APPROVED'}));

const occupies=ctx.window.XinlanTaskOccupiesMachine;
assert.equal(occupies({source:'backend',status:'scheduled',backendPlanStatus:'TRIAL',backendMachineReservationHeld:false}),false);
assert.equal(occupies({source:'backend',status:'scheduled',backendPlanStatus:'TRIAL',backendMachineReservationHeld:true}),true);
assert.equal(occupies({source:'local',status:'scheduled'}),true);
assert.equal(occupies({source:'backend',status:'locked'}),true,'old API conservative fallback');

// Run the real overlap function: released historical task 2701 must not block 2724.
ctx.xinlanWorkshopVisiblePlan=()=>true;
ctx.xinlanGanttNormalizedSegments=p=>p.segments||[];
ctx.xinlanGanttStartDate=p=>new Date(p.ganttStartAt);
ctx.xinlanGanttEndDate=p=>new Date(p.ganttEndAt);
vm.runInContext(fn('function xinlanPlansOverlapInTime','function xinlanTaskOccupiesMachine'),ctx);
const actual={id:2724,machine:'P8',start:'2026-10-27',status:'locked',source:'backend',backendMachineReservationHeld:true,
  ganttStartAt:'2026-10-27T03:29:00Z',ganttEndAt:'2026-10-27T20:57:00Z'};
const old={...actual,id:2701,status:'scheduled',backendMachineReservationHeld:false,
  ganttStartAt:'2026-10-26T01:57:00Z',ganttEndAt:'2026-10-29T17:14:00Z'};
assert.equal(ctx.xinlanPlansOverlapInTime(actual,old),false);
assert.equal(ctx.xinlanPlansOverlapInTime(actual,{...old,backendMachineReservationHeld:true}),true);
assert.equal(ctx.xinlanPlansOverlapInTime(actual,{...old,backendMachineReservationHeld:true,ganttStartAt:actual.ganttEndAt}),false);
console.log('PASS: approval submission preserves locks; shared chain scope; approval failures; server-confirmed release; released TRIAL conflicts and boundaries');
