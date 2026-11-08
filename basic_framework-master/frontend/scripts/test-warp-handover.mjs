import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const pick = (name, next) => source.slice(source.indexOf(`  function ${name}(`), source.indexOf(`  function ${next}(`));
const context = vm.createContext({
  A: [], xinlanFormalTaskForDue: row => row.backendPlanStatus === 'CONFIRMED' && row.backendLockState === 'LOCKED',
  xinlanYarnSupplyLeadConfig: () => ({prepDays:1,warpingDays:1}), xinlanChainPlanned: chain => chain.linkedScheduled === true,
  xinlanChainWeaves: chain => context.A.filter(row => (chain.weaveIds || []).includes(row.id)),
  xinlanGanttStartDate: row => row.start ? new Date(row.start) : null,
  xinlanGanttEndDate: row => row.end ? new Date(row.end) : null,
  xinlanCompactResourceDate: value => value,
});
vm.runInContext(fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/preparation-window-contract.js', import.meta.url),'utf8'),context);
context.window={XinlanPreparationWindows:context.XinlanPreparationWindows};
vm.runInContext(pick('xinlanChainWarpingWindow', 'xinlanChainBeamWindow') + pick('xinlanOverviewWarpHandover', 'xinlanOverviewDyeCard'), context);
const c1 = {id:'C1', order:'PO1', batchNo:'B1', beamQty:3, dyeIds:['D1'], weaveIds:['W1'], linkedScheduled:true};
const c2 = {id:'C2', order:'PO1', batchNo:'B2', beamQty:2, dyeIds:['D2'], weaveIds:['W2'], linkedScheduled:true};
const d1 = {id:'D1', backendTaskId:1, backendBatchId:11, backendOperationCode:'OP-102', order:'PO1', batchNo:'B1', status:'running',start:'2026-10-31T00:00:00Z',end:'2026-10-31T02:00:00Z'};
const d2 = {id:'D2', backendTaskId:2, backendBatchId:12, backendOperationCode:'OP-102', order:'PO1', batchNo:'B2', status:'scheduled',start:d1.start,end:d1.end};
const feedback = (row, qty) => ({...row, warpStatusSource:'MES', warpCompletedQty:qty});
const run = (chains, rows, yarn={stockReady:true,displayStatus:'现货满足'}) => context.xinlanOverviewWarpHandover({chains}, rows, yarn);
let count=0;
const check = fn => {fn();count++;};
check(() => { const r=run([c1],[d1]); assert.equal(r.requiredQty,3); assert.equal(r.completedQty,null); assert.equal(r.realtime,false); assert.match(r.progressText,/完成量未回传/); assert.equal(r.status,'待整经'); });
check(() => assert.equal(run([c1],[{...d1,status:'completed'}]).completedQty,null));
check(() => assert.equal(run([c1],[{...d1,warpCompletedQty:3}]).realtime,false));
check(() => {const r=run([c1],[feedback(d1,0)]); assert.equal(r.completedQty,0); assert.equal(r.status,'待整经');});
check(() => assert.equal(run([c1],[feedback(d1,1)]).status,'整经中'));
check(() => assert.equal(run([c1],[feedback(d1,3)]).status,'整经完成'));
check(() => assert.equal(run([c1],[{...d1,warpStatusSource:'MES',warpStatus:'整经完成'}]).status,'待整经'));
check(() => {const r=run([c1,c2],[feedback(d1,3),feedback(d2,0)]); assert.equal(r.requiredQty,5); assert.equal(r.status,'整经中');});
check(() => assert.equal(run([c1,c2],[feedback(d1,5),feedback(d2,0)]).status,'整经中'));
check(() => assert.equal(run([c1,c2],[feedback(d1,3),feedback(d2,2)]).status,'整经完成'));
check(() => assert.equal(run([c1,c2],[feedback(d1,3)]).requiredQty,3));
check(() => assert.equal(run([c1,c1],[feedback(d1,3),feedback(d1,3)]).requiredQty,3));
check(() => assert.equal(run([c1],[feedback(d1,3),feedback(d1,3)]).completedQty,3));
check(() => assert.equal(run([c1],[feedback(d1,3)],{stockReady:false,displayStatus:'缺料'}).status,'整经完成'));
check(() => {const r=run([{...c1,linkedScheduled:false}],[feedback(d1,3)]); assert.equal(r.realtime,false); assert.equal(r.timeText,'正式排产后倒算');});
for(const qty of [-1,1.5,NaN,Infinity,'',null]) check(() => {const r=run([c1],[feedback(d1,qty)]);assert.equal(r.completedQtyKnown,false);assert.equal(r.status,'待整经');});
check(() => assert.equal(run([{...c1,beamQty:0}],[feedback(d1,3)]).requiredQtyKnown,false));
check(() => assert.equal(run([{...c1,dyeIds:['D1','D3']}],[feedback(d1,3)]).requiredQtyKnown,false));
const splitChain={...c1,dyeIds:['D1','D3']};
check(() => {const r=run([splitChain],[{...feedback(d1,1),warpRequiredQty:1}]);assert.equal(r.requiredQty,1);assert.equal(r.status,'整经完成');});
check(() => {const r=run([splitChain],[{...feedback(d1,1),warpRequiredQty:2}]);assert.equal(r.status,'整经中');});
check(() => {const r=run([splitChain],[{...feedback(d1,1),warpRequiredQty:1},{...feedback({...d1,id:'D3',backendTaskId:3},0),warpRequiredQty:2}]);assert.equal(r.status,'整经中');});
check(() => {const r=run([splitChain],[{...d1,warpRequiredQty:1,status:'completed'}]);assert.equal(r.realtime,false);assert.equal(r.completedQty,null);assert.equal(r.status,'待整经');});
const shared={...d1,id:'SHARED',backendTaskId:9,mergeMembers:[{order:'PO1',batchNo:'B1'},{order:'PO1',batchNo:'B2'}]};
check(() => {const r=run([{...c1,dyeIds:['SHARED']},{...c2,dyeIds:['SHARED']}],[feedback(shared,5),feedback(shared,5)]);assert.equal(r.requiredQty,5);assert.equal(r.completedQty,5);assert.equal(r.status,'整经完成');});
check(() => {const r=run([{...c1,dyeIds:['SHARED']}],[feedback(shared,3)]);assert.equal(r.completedQtyKnown,false);assert.equal(r.realtime,false);});
const w = {batch_id:11,operation_code:'OP-105',source:'ROUTE_STANDARD_PLANNED',start_at:'2026-10-30T00:00:00Z',end_at:'2026-10-30T02:00:00Z'};
const prep={batch_id:11,dye_task_id:1,source:'CONFIRMED_PREPARATION_WINDOW',
 warping_start_at:w.start_at,warping_end_at:d1.end,preparation_start_at:'2026-10-29T00:00:00Z',
 preparation_end_at:w.start_at,dye_start_at:d1.start,dye_end_at:d1.end};
context.A=[{...d1,preparationWindows:[prep,{...prep,batch_id:12,warping_start_at:'2026-01-01T00:00:00Z'}]}];
check(() => assert.equal(context.xinlanChainWarpingWindow(c1).start,w.start_at));
check(() => assert.equal(context.xinlanChainWarpingWindow({...c1,linkedScheduled:false}).start,''));
check(() => assert.match(run([c1],[d1]).timeText,/计划交接/));
context.A=[{...shared,mergeMembers:[{order:'PO1',batchNo:'B2',batchId:12}],preparationWindows:[{...prep,batch_id:12,dye_task_id:9}]}];
check(() => assert.equal(context.xinlanChainWarpingWindow({...c2,dyeIds:['SHARED'],weaveIds:[]}).start,w.start_at));
context.A=[d1];
check(() => {const r=context.xinlanChainWarpingWindow(c1);assert.equal(r.start,'');assert.equal(r.end,'');});
check(() => assert.equal(run([c1],[d1]).timeText,'整经计划窗口待同步'));
check(() => assert.doesNotMatch(pick('xinlanOverviewPreparationTasks','xinlanOverviewTaskLine'), /rows\[0\]\[1\]\[field\]/));
vm.runInContext(pick('xinlanPlannedMomentText','xinlanBeamLedgerType'), context);
check(() => assert.match(context.xinlanPlannedMomentText('2026-10-29T23:30:00Z'), /2026\/10\/30 07:30/));
context.A=[{...d1,backendPlanStatus:'CONFIRMED',backendLockState:'LOCKED',start:'2026-10-24T08:00:00+08:00'}];
check(() => {const r=context.xinlanChainWarpingWindow(c1);assert.equal(r.start,'');assert.equal(r.end,'');});
context.A=[{...d1,backendPlanStatus:'CONFIRMED',backendLockState:'UNLOCKED',start:'2026-10-24T08:00:00+08:00'}];
check(() => assert.equal(context.xinlanChainWarpingWindow(c1).start,''));
vm.runInContext(pick('xinlanChainBeamWindow','xinlanChainPreparationTasks'),context);
context.A=[{id:'W1',beamReservationWindows:[{reserved_from:w.start_at,reserved_to:w.end_at}]}];
check(() => assert.equal(context.xinlanChainBeamWindow(c1).start,w.start_at));
check(() => assert.equal(context.xinlanChainBeamWindow({...c1,linkedScheduled:false}).start,''));
context.A=[];
check(() => assert.equal(context.xinlanChainBeamWindow(c1).start,''));
context.St = () => ({ known:true, preShortage:0, demandKg:100, displayStatus:'现货满足' });
context.xinlanYarnPrepFeedback = () => ({ realtime:false });
context.xinlanChainBatchNo = chain => chain.batchNo;
vm.runInContext(pick('xinlanChainPreparationTasks','xinlanConclusionPrerequisiteTaskHtml'), context);
check(() => {const r=context.xinlanChainPreparationTasks({...c1,dyeIds:[],linkedScheduled:false});assert.equal(r.warping.quantity,'3轴');assert.match(r.warping.window,/正式排产后生成/);assert.equal(r.warping.progressText,'');});
context.A=[shared];
check(() => {const r=context.xinlanChainPreparationTasks({...c1,dyeIds:['SHARED']});assert.equal(r.warping.quantity,'3轴');assert.equal(r.warping.progressText,'');});
check(() => assert.equal(context.xinlanChainPreparationTasks({...c2,dyeIds:['SHARED']}).warping.quantity,'2轴'));
check(() => assert.equal(context.xinlanChainPreparationTasks({...c1,dyeIds:[],beamQty:1}).warping.quantity,'1轴'));
check(() => assert.equal(context.xinlanChainPreparationTasks({...c1,dyeIds:[],beamQty:0}).warping.quantity,'需求轴数待核对'));
check(() => assert.equal(context.xinlanChainPreparationTasks({...c1,dyeIds:[],beamQty:1.5}).warping.quantity,'需求轴数待核对'));
console.log(`PASS: ${count} warping demand, feedback, split/merge and planned-window checks`);
