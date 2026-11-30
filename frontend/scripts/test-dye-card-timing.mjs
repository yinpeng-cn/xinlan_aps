import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const pick=(name,next)=>source.slice(source.indexOf(`  function ${name}(`),source.indexOf(`  function ${next}(`));
const ctx=vm.createContext({ xinlanChainPlanned:c=>c.linkedScheduled===true,
 xinlanGanttStartDate:r=>new Date(r.start),xinlanGanttEndDate:r=>new Date(r.end),
 xinlanChainWarpingWindow:()=>({start:''}),F:String,O:[],me:()=>null,xinlanCandidateMachines:()=>[],xinlanOverviewWarpHandover:()=>({progressText:'',timeText:'正式排产后倒算',className:'scheduled'}) });
vm.runInContext(pick('xinlanFormalTaskForDue','xinlanChainDueVerdict')+pick('xinlanDisplayQuantity','xinlanCheckProseClean')+pick('xinlanPlannedMomentText','xinlanBeamLedgerType')+pick('xinlanOverviewTrialLabel','xinlanOverviewFilteredSchemes')+pick('xinlanOverviewDyeTiming','xinlanOverviewDyeCard')+pick('xinlanOverviewDyeCard','xinlanSchemeResourceRecommendationHtml'),ctx);
const d={id:'D1',backendTaskId:1,backendPlanStatus:'CONFIRMED',backendTaskStatus:'SCHEDULED',backendLockState:'LOCKED',ganttStartAt:'2026-10-30T00:00:00Z',ganttEndAt:'2026-10-30T01:30:00Z',order:'PO1',batchNo:'B1',qty:2000};
const timing=rows=>ctx.xinlanOverviewDyeTiming({chains:[]},rows);
let checks=0;
const check=f=>{f();checks++;};
check(()=>{const r=timing([d]);assert.equal(r.statusText,'已排');assert.equal(r.durationText,'1.5小时');assert.match(r.windowText,/08:00.*09:30/);});
check(()=>{const r=timing([{...d,backendTaskStatus:'PLANNED',backendLockState:'UNLOCKED'}]);assert.equal(r.statusText,'试算参考');assert.match(r.windowText,/08:00.*09:30/);});
check(()=>assert.equal(timing([{...d,backendPlanStatus:'TRIAL',backendPlacementStrategy:'BACKWARD'}]).statusText,'倒排参考'));
Object.assign(ctx,{Ct:chain=>chain.tasks,xinlanSchemeProductionStatus:scheme=>scheme.state,aa:scheme=>({className:scheme.conclusion || 'ok'})});
check(()=>{
  const group=ctx.xinlanOverviewScheduleGroup;
  const scheme={chains:[{tasks:[d]}],state:'formal'};
  assert.equal(group(scheme,{hasRisk:false}),'formal');
  assert.equal(group(scheme,{hasRisk:true}),'risk');
  assert.equal(group({...scheme,state:'trial'},{hasRisk:false}),'risk');
  assert.equal(group({...scheme,conclusion:'warn'},{hasRisk:false}),'risk');
  assert.equal(group({...scheme,chains:[{tasks:[{...d,ganttEndAt:null}]}]},{hasRisk:true}),'');
});
check(()=>{const r=timing([d,{...d,id:'D2',backendTaskId:2,backendTaskStatus:'PLANNED',backendLockState:'UNLOCKED'}]);assert.equal(r.statusText,'部分已排');assert.match(r.windowText,/部分已排/);});
check(()=>assert.equal(timing([{...d,backendTaskStatus:'RUNNING',backendLockState:'UNLOCKED'}]).statusText,'生产中'));
check(()=>assert.equal(timing([{...d,backendTaskStatus:'COMPLETED',backendLockState:'UNLOCKED'}]).statusText,'已完成'));
check(()=>{const r=timing([{...d,ganttStartAt:null}]);assert.equal(r.statusText,'已排');assert.equal(r.windowText,'已排时窗待同步');});
check(()=>assert.equal(timing([d,d]).durationText,'1.5小时'));
check(()=>assert.equal(timing([{...d,ganttStartAt:'2026-10-29T23:30:00Z',ganttEndAt:'2026-10-30T00:30:00Z'}]).durationText,'1小时'));
check(()=>assert.equal(timing([{...d,ganttEndAt:'2026-10-31T01:30:00Z',ganttSegments:[{start:'2026-10-30T00:00:00Z',end:'2026-10-30T01:00:00Z'},{start:'2026-10-31T01:00:00Z',end:'2026-10-31T01:30:00Z'}]}]).durationText,'1.5小时'));
const chains=[{order:'PO1',batchNo:'B1',dyeIds:['D1'],beamQty:1},{order:'PO2',batchNo:'B2',dyeIds:['D1'],beamQty:2}],
 shared={...d,qty:5000,mergeMembers:[{order:'PO1',batchNo:'B1',shareQuantity:2000},{order:'PO2',batchNo:'B2',shareQuantity:3000}]};
check(()=>{const r=ctx.xinlanOverviewDyeCard({chains,dyes:[shared]},{});assert.match(r.detailHtml,/5,000米/);assert.doesNotMatch(r.detailHtml,/备纱|整经交接/);});
check(()=>assert.match(ctx.xinlanOverviewDyeCard({chains:[chains[1]],dyes:[shared]},{}).detailHtml,/3,000米/));
check(()=>assert.match(ctx.xinlanOverviewDyeCard({chains:[chains[0]],dyes:[d,{...d,id:'D3',backendTaskId:3}]},{}).detailHtml,/2,000米/));
for (const qty of [0, undefined]) {
 check(()=>assert.match(ctx.xinlanOverviewDyeCard({chains:[chains[0]],dyes:[{...d,qty}]},{}).detailHtml,/数量待核对/));
}
check(()=>assert.match(ctx.xinlanOverviewDyeCard({chains,dyes:[{
 ...shared, mergeMembers:[shared.mergeMembers[0],{...shared.mergeMembers[1],shareQuantity:0}],
}]},{}).detailHtml,/数量待核对/));
vm.runInContext(pick('xinlanOverviewTaskLine','xinlanSchemeYarnFocusChain')+pick('xinlanConclusionPrerequisiteTaskHtml','xinlanConclusionPrerequisiteStageHtml'),ctx);
const prep={label:'整经交接',taskId:'WARP-B1',quantity:'3轴',progressText:'',window:'计划窗口待同步',prerequisite:'前置依据'};
check(()=>{const html=ctx.xinlanOverviewTaskLine(prep);assert.match(html,/整经交接/);assert.doesNotMatch(html,/完成量未回传/);});
check(()=>assert.match(ctx.xinlanOverviewTaskLine({...prep,progressText:'已完成 2轴'}),/已完成 2轴/));
check(()=>assert.doesNotMatch(ctx.xinlanConclusionPrerequisiteTaskHtml(prep),/完成情况|完成量未回传/));
assert.match(source,/dyeCard\.timing\?\.statusText/);
if (process.argv[2]) {
 const data=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
 const rows=data['染色'].timing_rows.map(row=>({id:`DB-TASK-${row.id}`,backendTaskId:row.id,
   backendPlanStatus:row.plan_status,backendTaskStatus:row.status,backendLockState:row.lock_state,
   ganttStartAt:row.start_at,ganttEndAt:row.end_at,
   ganttSegments:(row.segments||[]).map(s=>({start:s.start_at,end:s.end_at}))}));
 const result=timing(rows);
 assert.equal(result.statusText,'已排');assert.doesNotMatch(result.windowText,/正式排产时计算|待同步/);
 console.log('PG snapshot dye card:',JSON.stringify(result));
}
console.log(`PASS: ${checks} dye timing/status/duration and merge quantity checks`);
