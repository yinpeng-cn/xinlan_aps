import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const cut=(start,end)=>{const a=source.indexOf(start),b=source.indexOf(end,a+start.length);assert(a>=0&&b>a);return source.slice(a,b);};
const chains=[{id:'C1',order:'O1',batchNo:'B1',qty:100,dyeIds:[],linkedScheduled:false}];
const window={addEventListener(){},setTimeout(){},clearTimeout(){}};
const ctx=vm.createContext({window,E:chains,A:[],F:v=>String(v??''),St:()=>({}),xinlanChainWeaves:()=>[],
  apsPublishedVersion:null,apsCurrentVersion:null,apsPlanVersions:[],
  Ct:()=>[],xinlanChainPlanned:c=>!!c.linkedScheduled,xinlanOrderContributionQty:c=>c.qty,
  xinlanChainBatchNo:c=>c.batchNo,
  ta:s=>({all:s.chains.every(c=>c.linkedScheduled),partial:false}),
  xinlanMergeShareRatio:()=>1,
});
vm.runInContext(cut('  const xinlanBackendReadiness = new Map();','  // 交期行只报两种事实'),ctx);
vm.runInContext(cut('  function xinlanChainPreScheduleCheck(chain)','  function xinlanSchemePreScheduleCheck(scheme)'),ctx);
vm.runInContext(cut('  function xinlanFormalBlockDigest(rawText)','  function xinlanChainFormalReadinessCheck(chain)'),ctx);
vm.runInContext(cut('  function xinlanScheduleRiskNextLabel(scheme,','  function xinlanChainFormalSelectable(chain)'),ctx);
vm.runInContext(cut('  function xinlanAuthoritativeYarn(chain)','  function St(chain)'),ctx);
const run=s=>vm.runInContext(s,ctx);
const bridge=window.XinlanReadinessBridge;
const item=(key,state,level='hard')=>({key,state,level,label:key,status:'现货缺口',detail:'缺口 457.249141732283KG'});
const row=checks=>({production_order_no:'O1',batch_no:'B1',plan_id:10,plan_status:'TRIAL',checks,blocked_by:[]});
function conclusion(){const result=run('xinlanChainPreScheduleCheck(E[0])');ctx.check={...result,rows:[{chain:chains[0],result}],warnings:result.warnings.map(item=>({chain:chains[0],item})),runnableRows:result.runnable?[{chain:chains[0],result}]:[]};return run('xinlanSchemeFormalConclusion({chains:E,qty:100},check)');}
bridge.register([row([item('yarn','warn','soft'),item('material_weave','warn','soft')])]);
let c=conclusion();assert.equal(c.stateCode,'RISK_READY');assert.equal(c.text,'有风险可排产');assert.equal(c.className,'warn');assert.equal(run('xinlanChainPreScheduleCheck(E[0]).blockingWarnings.length'),0);
// Older services missing level retain the same nonblocking material-risk compatibility.
bridge.register([row([item('material_weave','warn',undefined)])]);assert.equal(conclusion().stateCode,'RISK_READY');
bridge.register([{...row([item('yarn','bad')]),blocked_by:['yarn']}]);assert.equal(conclusion().stateCode,'BLOCKED');
bridge.register([row([item('yarn','ok')])]);assert.equal(conclusion().stateCode,'READY');assert.equal(chains[0].linkedScheduled,false,'precheck must never create formal status');
const yarns=[{material_code:'Y1',requirement_known:true,inventory_data_synced:true,required_qty:'879.216141732',net_available_qty:'421.967',shortage_qty:'457.249141732',has_shortage:true},
{material_code:'Y2',requirement_known:true,inventory_data_synced:true,required_qty:'488.4',net_available_qty:'488.4',shortage_qty:0,has_shortage:false}];
bridge.register([{...row([item('yarn','warn','soft'),item('material_weave','warn','soft')]),plan_status:'CONFIRMED',formally_scheduled:true,yarns}]);
assert.equal(chains[0].linkedScheduled,true,'committed formal fact updates row state');assert.equal(chains[0].planConfirmed,true);
c=conclusion();assert.equal(c.stateCode,'FORMAL');assert.equal(c.text,'已排产（有风险）');assert.equal(c.className,'warn');assert.equal(c.pendingQty,0);
assert.equal(c.nextLabel,'等待原纱到货');assert.equal(c.nextAction,undefined);
const supply=run('xinlanAuthoritativeYarn(E[0])');assert.equal(supply.source,'backend');assert.equal(supply.demandKg,1367.616141732);assert.equal(supply.stockAllocatedKg,910.367);assert.equal(supply.className,'warn');assert.equal(supply.shortage,457.249141732);
assert.equal(supply.materialRows.length,2);
const plannedLookup=ctx.xinlanChainPlanned;
ctx.xinlanChainPlanned=()=>{throw Error('resource-dependent lifecycle lookup recurses into yarn rendering');};
assert.equal(run('xinlanAuthoritativeYarn(E[0]).formal'),true,'stock rendering reads persisted facts without resource-candidate recursion');
ctx.xinlanChainPlanned=plannedLookup;
const covered={material_code:'Y3',requirement_known:true,inventory_data_synced:true,required_qty:10,
  net_available_qty:10,spot_available_qty:0,spot_shortage_qty:10,has_spot_shortage:true,
  inbound_qty:10,shortage_qty:0,has_shortage:false};
bridge.register([{...row([item('yarn','warn','soft')]),plan_status:'CONFIRMED',formally_scheduled:true,yarns:[covered]}]);
const future=run('xinlanAuthoritativeYarn(E[0])');
assert.equal(future.stockAllocatedKg,0,'future receipts must not become spot inventory');
assert.equal(future.availableKg,10,'future receipts counted exactly once');
assert.equal(future.status,'采购保障');assert.equal(future.shortage,10);assert.equal(future.supplyShortage,0);
bridge.register([{...row([item('yarn','bad')]),plan_status:'CONFIRMED',formally_scheduled:true,blocked_by:['yarn']}]);
assert.equal(conclusion().text,'已排产异常','current hard anomaly does not erase a committed formal plan');
// Rendered scheme totals must ignore the stale local inventory pool and count same-code stock once.
ctx.xinlanYarnBase=c=>({materialRows:(bridge.get(c.order,c.batchNo)?.yarns||[]).map(y=>({code:y.material_code,required:Number(y.required_qty)}))});
ctx.xinlanYarnSupplyPayload=()=>({materials:[{code:'Y4',demandKg:10,stockKg:0}]});
ctx.xinlanYarnPrepFeedback=()=>({});
vm.runInContext(cut('  function St(chain)','  function xinlanYarnTrialStatus(row)'),ctx);
ctx.xinlanYarnRankAllocation=(_chain,yarn)=>yarn;
ctx.xinlanMergeYarnSupplyRows=()=>[];
vm.runInContext(cut('  function zt(e)','  function xinlanYarnCardInfo(yarn,'),ctx);
const pool={material_code:'Y4',requirement_known:true,inventory_data_synced:true,required_qty:10,
  net_available_qty:20,spot_available_qty:20,spot_shortage_qty:0,has_spot_shortage:false,inbound_qty:0,shortage_qty:0,has_shortage:false};
chains.push({id:'C2',order:'O1',batchNo:'B2',qty:100,dyeIds:[],linkedScheduled:true});
bridge.register(['B1','B2'].map(batch=>({...row([item('yarn','ok')]),batch_no:batch,plan_status:'CONFIRMED',formally_scheduled:true,yarns:[pool]})));
const card=run('zt({chains:E})');
assert.equal(card.demandKg,20);assert.equal(card.stockAllocatedKg,20);assert.equal(card.shortage,0);assert.equal(card.stockReady,true);assert.equal(card.formal,true);
assert.equal(conclusion().nextLabel,'待下发MES','a formal plan with no risks is ready for dispatch');
assert.equal(run('xinlanFormalBlockDigest("原纱缺口 457.249141732283KG")'),'原纱缺口 457.249KG');
const prose=run('xinlanCheckProseClean("纱线 0101995（模拟经纱 0101995）在 xinlan_inventory_lot 中没有同步记录；状态 INACTIVE，不在 ACTIVE / EFFECTIVE")');
assert(!/模拟|xinlan_|INACTIVE|ACTIVE/.test(prose));assert(prose.includes('0101995'));assert(prose.includes('已停用'));
const long='物料 Y1 需求 879.2161kg，缺口 457.2491kg；物料 Y2 需求 488.4kg，缺口 488.4kg；'.repeat(4);
ctx.long=long;const html=run('xinlanCheckDetailBrief({state:"warn",detail:long})');assert(html.includes('Y1')&&html.includes('Y2'));assert(!html.includes('…'));assert(html.length>96,'full per-material explanation remains visible');
vm.runInContext(cut('  function xinlanChainHasCalculatedWindow(chain)','  function xinlanChainLifecycleText(chain)'),ctx);
vm.runInContext(cut('  function aa(scheme,','  // V3.2.91'),ctx);
ctx.Ct=c=>c.tasks||[];
ctx.xinlanOverviewCalculatedWindow=p=>p.backendTaskId&&p.ganttStartAt&&p.ganttEndAt&&new Date(p.ganttEndAt)>new Date(p.ganttStartAt);
ctx.xinlanSchemeRiskProfile=()=>({hasRisk:true});
ctx.xinlanSchemeFormalConclusion=()=>({stateCode:'FORMAL',nextLabel:'待下发MES',nextAction:'mes'});
ctx.formal={chains:[{linkedScheduled:true,automaticScheduleRisks:[]}]};
for (const [label,nextLabel] of [
  ['物料预计晚到','等待物料到货'],
  ['设备恢复假设','等待设备恢复'],
  ['织轴交接','处理织轴到位风险'],
  ['钢筘资源','处理钢筘到位风险'],
  ['交期风险','复核交期风险'],
]) {
  ctx.formal.chains[0].automaticScheduleRisks=[{label}];
  const risk=run('aa(formal,{})');
  assert.equal(risk.nextLabel,nextLabel);
  assert.equal(risk.nextAction,undefined);
}
ctx.xinlanSchemeFormalConclusion=()=>({stateCode:'BLOCKED',sub:'资源缺口'});
ctx.xinlanChainPlanned=()=>false;
ctx.trial={chains:[{tasks:[{backendTaskId:1,ganttStartAt:'2026-12-02T00:00:00Z',ganttEndAt:'2026-12-02T01:00:00Z'}]}]};
const displayed=run('aa(trial,{})');
assert.equal(displayed.text,'已排产（有风险）');assert.equal(displayed.stepNo,4);
assert.equal(displayed.nextLabel,'核对排产风险');
assert.equal(displayed.nextAction,undefined,'calculated windows do not create a formal lock or MES action');
ctx.xinlanGanttStartDate=p=>new Date(p.ganttStartAt);
ctx.xinlanOperationalRules={schedule:{yarn_prep_lead_days:1,warping_lead_days:0.5}};
assert.equal(run('xinlanChainResourceDeadlines(trial.chains[0]).find(d=>d.resource_type==="YARN").latest_ready_at.toISOString()'),'2026-11-30T12:00:00.000Z');
ctx.trial.chains[0].tasks[0].ganttEndAt='';
assert.equal(run('aa(trial,{}).stateCode'),'BLOCKED','missing window must not be presented as scheduled');
console.log('PASS: hard/soft consistency, risk labels, persisted formal lifecycle, authoritative multi-yarn quantities, number formatting and complete business explanations');
