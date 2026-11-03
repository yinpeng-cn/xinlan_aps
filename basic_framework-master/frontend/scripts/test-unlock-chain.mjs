import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const fn=(name,next)=>source.slice(source.indexOf(`  ${name}`),source.indexOf(`  ${next}`,source.indexOf(`  ${name}`)));
const plans=[1,2,3,4,5].map(id=>({id:`T${id}`,backendTaskId:id,status:'locked',source:'backend',
  backendTaskStatus:'SCHEDULED',start:'2026-10-27',machine:'P8',backendMachineReservationHeld:true}));
const chains=[{id:'C1',ids:['T1','T2','T3']},{id:'C2',ids:['T3','T4']},{id:'C3',ids:['T5']}];
chains.forEach(c=>Object.assign(c,{linkedScheduled:true,resourceReservations:{old:true},databaseResourceCheckedAt:99}));
let submit,fail='',calls=0,syncs=0,messages=[];
const ctx={A:plans,E:chains,M:new Set(['T1']),apsUnlockRequests:[],apsExecutionAudit:[],apsUnlockRequestSeq:1,
  apsPlanVersions:[],apsCurrentVersion:{versionNo:'V1',state:'LOCKED',lockedChainIds:['C1','C2','C3']},window:{XinlanScheduleApi:{async unlockMany(ids,reason){calls++;
    assert.deepEqual(Array.from(ids),[1,2,3,4],'selected chain includes shared-task members but excludes unrelated chain');
    assert.equal(reason,'设备故障需要重排');
    if(fail==='network')throw Error('network');
    return {released:fail!=='release',task_ids:fail==='partial'?[1]:ids};
  },async sync(force){assert.equal(force,true);syncs++;}}},Ct:c=>c.ids.map(id=>plans.find(p=>p.id===id)),
  xinlanUnlockPolicy:()=>({approverRole:'计划主管',requestExpiryHours:24}),
  xinlanChainBatchNo:c=>c.id,Je:(title,html,cb)=>{submit=cb;},F:v=>v,
  e:()=>({value:'设备故障需要重排'}),he:(msg)=>messages.push(msg),
  xinlanExecutionCompactDate:()=>'',xinlanExecutionNow:()=>'',xinlanCurrentGanttUser:()=>'',
  xinlanRenderExecutionBar(){},Pt(){},ce(){},Fe(){}};
vm.createContext(ctx);
vm.runInContext(fn('function xinlanFindChainsByPlanIds','function xinlanRejectUnlockRequest')+
  fn('function Ge()','function Ve()')+
  fn('function xinlanTaskOccupiesMachine','// 校验卡片里的时窗文案'),ctx);
vm.runInContext('Ge()',ctx);
assert.equal(calls,0,'opening the dialog must not release resources');
for(const mode of ['network','release','partial']){
  fail=mode;
  assert.equal(await submit(),false);
  assert.equal(syncs,0,'failed/incomplete release cannot refresh as success');
  assert.equal(ctx.M.size,1,'failed release keeps selection');
  assert.equal(plans[0].status,'locked','no local success simulation');
}
fail='';
assert.equal(await submit(),true);
assert.equal(syncs,1,'success re-reads server state');
assert.equal(ctx.M.size,0);
assert.equal(ctx.apsUnlockRequests.length,0,'direct unlock no longer creates approval requests');
assert.equal(chains[2].linkedScheduled,true,'unrelated chain is untouched');
assert(messages.some(x=>x.includes('服务端释放')));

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
console.log('PASS: whole-chain direct unlock, shared tasks, API failures, refresh after complete server release, released TRIAL conflicts and time boundaries');
