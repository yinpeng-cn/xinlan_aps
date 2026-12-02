import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const base=new URL('../public/xinlan-v3.3.21/assets/js/',import.meta.url);
const scope={};vm.createContext(scope);
vm.runInContext(readFileSync(new URL('preparation-window-contract.js',base),'utf8'),scope);
const select=scope.XinlanPreparationWindows.select;
const row={batch_id:1,dye_task_id:10,source:'CONFIRMED_PREPARATION_WINDOW',
 warping_start_at:'2026-12-07T08:00:00+00:00',warping_end_at:'2026-12-08T08:00:00+00:00',
 preparation_start_at:'2026-12-06T08:00:00+00:00',preparation_end_at:'2026-12-07T08:00:00+00:00',
 dye_start_at:'2026-12-08T08:00:00+00:00',dye_end_at:'2026-12-08T14:00:00+00:00'};
assert.equal(select([{...row,warping_end_at:row.dye_end_at}],new Set(['1']),null).start,'','overlapping historical snapshot is not silently corrected');
const own=new Set(['1']),anchors=new Map([['10',{start:new Date(row.dye_start_at),end:new Date(row.dye_end_at)}]]);
assert.equal(select([row],own,anchors).end,row.dye_start_at);
assert.equal(select([row],own,anchors).preparationStart,row.preparation_start_at);
assert.equal(select([{...row,batch_id:2}],own,anchors).start,'');
assert.equal(select([],own,anchors).start,'');
assert.equal(select([{...row,source:'LOCAL_STORAGE'}],own,anchors).start,'');
assert.equal(select([{...row,preparation_end_at:'2026-12-10T08:00:00+00:00'}],own,anchors).start,'');
assert.equal(select([row],own,new Map([['10',{start:new Date('2026-12-09T08:00:00Z'),end:new Date(row.dye_end_at)}]])).start,'');
assert.equal(select([row],new Set(['2']),anchors).preparationStart,'');
const second = {...row,dye_task_id:11};
const both = new Map([...anchors, ['11',{start:new Date(row.dye_start_at),end:new Date(row.dye_end_at)}]]);
assert.equal(select([row],own,both).start,'','missing second dye must not show partial window');
assert.equal(select([row,{...second,dye_start_at:'2026-12-09T08:00:00Z'}],own,both).start,'','stale second dye must not show partial window');
assert.equal(select([row,second],own,both).start,row.warping_start_at);
assert.equal(select([row],own,new Map()).start,'');
const source=readFileSync(new URL('plan-schedule.js',base),'utf8');
assert.ok(source.includes('preparationWindows: Array.isArray(task.preparation_windows)'));
const fn=source.slice(source.indexOf('  function xinlanChainWarpingWindow('),source.indexOf('  function xinlanChainBeamWindow('));
assert.ok(!fn.includes('localStorage')&&!fn.includes('logicalOperationWindows'));
const beamFn = source.slice(source.indexOf('  function xinlanChainBeamOutput('),source.indexOf('  function xinlanChainWarpingWindow('));
const chain={batchId:1,order:'O',batchNo:'B',dyeIds:['D'],weaveIds:['W']};
const tasks=[{id:'D',backendBatchId:1,order:'O',batchNo:'B',beamProductionWindows:[]},
 {id:'W',backendBatchId:1,order:'O',batchNo:'B',beamProductionWindows:[]}];
const beamScope={A:tasks};vm.createContext(beamScope);vm.runInContext(beamFn,beamScope);
Object.assign(beamScope,{
  xinlanGanttStartDate:p=>p.start?new Date(p.start):null,
  xinlanParseGanttDateTime:s=>s?new Date(s):null,
  xinlanFormatGanttDateTime:d=>d.toISOString(),
});
vm.runInContext(source.slice(source.indexOf('  function xinlanHandoverPolicy('),source.indexOf('  function xinlanMinutesText(')),beamScope);
assert.equal(beamScope.xinlanChainBeamOutput(chain),null,'no output task means unknown, never dye end');
const output={batch_id:1,operation_code:'OP-107',start_at:'2026-12-09T08:00:00Z',end_at:'2026-12-10T08:00:00Z'};
tasks[0].beamProductionWindows=[output,{...output,batch_id:2,end_at:'2026-12-15T08:00:00Z'}];
assert.equal(beamScope.xinlanChainBeamOutput(chain).toISOString(),'2026-12-10T08:00:00.000Z','ignore other batch');
tasks[0].beamProductionWindows=[{...output,operation_code:'OP-108'}];
assert.equal(beamScope.xinlanChainBeamOutput(chain).toISOString(),'2026-12-10T08:00:00.000Z','slashing output supported');
tasks[0].beamProductionWindows=[{...output,end_at:'invalid'}];
assert.equal(beamScope.xinlanChainBeamOutput(chain),null);
const calculate=(weaves,dyes=[])=>beamScope.xinlanCalculateChainBeamHandover(chain,weaves,dyes);
const weaving={start:'2026-12-10T10:00:00Z',beamPreparationMinutes:60,operationTransferMinutes:30,backendBatchId:1};
assert.equal(calculate([weaving]).beamNeedAt,'2026-12-10T08:30:00.000Z');
assert.equal(calculate([weaving]).handover,'');
assert.equal(calculate([{...weaving,operationTransferMinutes:0}]).beamNeedAt,'2026-12-10T09:00:00.000Z');
assert.equal(calculate([weaving,{...weaving,start:'2026-12-10T11:00:00Z',beamPreparationMinutes:180}]).beamNeedAt,'2026-12-10T07:30:00.000Z');
assert.equal(calculate([{...weaving,start:''}]).beamNeedAt,'');
tasks[0].beamProductionWindows=[{...output,end_at:'2026-12-10T08:45:00Z'}];
assert.equal(calculate([weaving]).handover,'2026-12-10T08:45:00.000Z');
assert.equal(calculate([weaving]).buffer,-1,'a handover 15 minutes late remains a risk');
// The dye workshop also contains splitting/sizing tasks. Only actual dyeing
// operations belong in the preparation-window anchor completeness check.
const warpScope={A:[{id:'D',backendTaskId:10,backendBatchId:1,backendOperationCode:'OP-102',
 order:'O',batchNo:'B',preparationWindows:[row],ganttStartAt:row.dye_start_at,ganttEndAt:row.dye_end_at},
 {id:'S',backendTaskId:20,backendBatchId:1,backendOperationCode:'OP-107',order:'O',batchNo:'B'}],
 window:scope,xinlanChainPlanned:()=>true,xinlanChainWeaves:()=>[],
 xinlanGanttStartDate:p=>p.ganttStartAt?new Date(p.ganttStartAt):null,
 xinlanGanttEndDate:p=>p.ganttEndAt?new Date(p.ganttEndAt):null};
vm.createContext(warpScope);
vm.runInContext(source.slice(source.indexOf('  function xinlanChainWarpingWindow('),source.indexOf('  function xinlanChainBeamWindow(')),warpScope);
assert.equal(warpScope.xinlanChainWarpingWindow({...chain,dyeIds:['D','S']}).preparationStart,row.preparation_start_at);
const html=readFileSync(new URL('../../index.html',base),'utf8');
assert.ok(html.includes('采购计划到货需在整经前预留的仓库备纱时间，用于倒算最迟实际到仓节点。'));
assert.ok(html.includes('从染色任务开始时间向前预留整经作业时间，与备纱提前天数共同倒算纱线最迟到仓时间。'));
console.log('21 preparation window, beam output and original help-text checks passed');
