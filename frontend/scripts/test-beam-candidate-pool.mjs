import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const root=new URL('../public/xinlan-v3.3.21/',import.meta.url);
const source=readFileSync(new URL('assets/js/plan-schedule.js',root),'utf8');
const closed=readFileSync(new URL('assets/js/aps-closed-loop-fixes.js',root),'utf8');
let ledger=[];
const machine={model:'opti'};
const ctx={window:{XinlanMasterData:{getBeams:()=>ledger}},me:()=>machine};
vm.createContext(ctx);
vm.runInContext(source.slice(source.indexOf('  function xinlanBeamLedgerType'),source.indexOf('  function xinlanReedCandidateRows')),ctx);
const beam=(code,workshop='281',type='必佳乐新',extra={})=>({code,workshop,type,status:'空轴',...extra});
ledger=[beam('own'),beam('cross','286'),beam('universal','286','必佳乐新',{universal:true}),beam('unknown',''),beam('wrong-type','281','宽必佳乐'),beam('wrong-machine','281','必佳乐新',{compatibleMachines:['3009']}),beam('model','281','必佳乐新',{compatibleMachines:['opti']})];
assert.deepEqual(Array.from(ctx.xinlanBeamCandidateRows('必佳乐新',[],50,'281'),x=>x.code).sort(),['cross','model','own','universal','unknown','wrong-machine']);
ledger=Array.from({length:74},(_,i)=>beam(`B${i}`));
const capped=ctx.xinlanBeamCandidateRows('必佳乐新',[],50,'281');
assert.equal(capped.length,50);assert.equal(capped.totalCount,74,'display limit is not availability');
ledger=[];
assert.equal(ctx.xinlanBeamCandidateRows('必佳乐新',['old-held-code'],50,'281').length,0,'never invent a ledger row from stale codes');

// A single matching occupied beam must remain visible as a reference, not an allocation.
ctx.F=String;
vm.runInContext(
  source.slice(source.indexOf('  function xinlanPlannedMomentText'),source.indexOf('  function xinlanBeamLedgerType'))+
  source.slice(source.indexOf('  function xinlanSingleResourceSectionHtml'),source.indexOf('  function xinlanConclusionResourceGroupsHtml')),ctx);
const only=beam('512609215001','281','必佳乐新',{status:'使用中'});
const group={beamSourceText:'系统推荐',beamPrimary:only,beamBackups:[],beamCandidates:[only],beamQty:1,
  beamDemandReady:true,beamType:'必佳乐新',allocatedCodes:[],rawBeamCodes:[],beamShortage:1};
const single=ctx.xinlanSingleResourceSectionHtml('beam',group);
assert(single.includes('512609215001（使用中）'),'include the first and only ledger reference');
assert(!single.includes('编号待预占'),'occupied reference must not create a placeholder label');
assert(!single.includes('无其他台账参考'));
assert(ctx.xinlanSingleResourceSectionHtml('beam',{...group,beamCandidates:[]}).includes('无匹配台账参考'));

for(const isMergedOrder of [false,true]){
  const card={...group,batches:['PB-01'],isMergedOrder,needs:new Set()};
  assert.doesNotMatch(ctx.xinlanOverviewResourceGroupsHtml([card]),/最晚到位|single-resource-handover|<small/);
  card.needs=new Set(['2026/12/06 15:00','2026/12/05 22:00']);
  assert.match(ctx.xinlanOverviewResourceGroupsHtml([card]),/最晚到位 12\/05 22:00/);
}

// An empty beam can be used from any workshop in the tenant pool.
Object.assign(ctx,{master:()=>({getMachine:()=>machine}),parseDateTime:Date.parse,formatDateTime:String});
vm.runInContext(closed.slice(closed.indexOf('  const beamTypeFromText'),closed.indexOf('  function resolveBeamType'))+
  closed.slice(closed.indexOf('  function beamAvailability'),closed.indexOf('  function reedAvailability')),ctx);
assert.equal(ctx.beamAvailability(beam('cross','286'),'2026-11-27','MW262000','5401','281').availableByNeed,true);
assert.equal(ctx.beamAvailability(beam('own'),'2026-11-27','MW262000','5401','281').availableByNeed,true);
assert.equal(ctx.beamAvailability(beam('any','286','必佳乐新',{universal:true}),'2026-11-27','MW262000','5401','281').availableByNeed,true);
assert.equal(ctx.beamAvailability(beam('unknown',''),'2026-11-27','MW262000','5401','281').availableByNeed,true);
const reservedAcrossWorkshops=beam('reserved','286','必佳乐新',{
  nextPlan:'MW262001',nextStart:'2026-11-27T08:00:00',nextRelease:'2026-11-27T16:00:00',
});
assert.equal(ctx.beamAvailability(reservedAcrossWorkshops,'2026-11-27T09:00:00','MW262000',
  '5401','281','PB-MW262000-P02','2026-11-27T12:00:00').availableByNeed,false);
assert.equal(vm.runInContext("beamTypesCompatible('必佳乐新','宽必佳乐')",ctx),false);

// Exercise the body portal without a browser or desktop interaction.
const events={}, panels=[];
class Element {
  constructor(){this.style={setProperty(){}};this.classList={add(){},toggle(){}};this.isConnected=true;}
  contains(x){return x===this;}
  addEventListener(){}
  getBoundingClientRect(){return {width:parseFloat(this.style.width)||360,height:Math.min(400,parseFloat(this.style.maxHeight)||400)};}
  cloneNode(){return new Element();}
  removeAttribute(){}
  remove(){this.isConnected=false;}
}
const anchor=new Element();
anchor.closest=()=>anchor;
anchor.querySelector=()=>new Element();
anchor.getBoundingClientRect=()=>({left:770,right:790,top:550,bottom:570,width:20,height:20});
const ui={HTMLElement:Element,Node:Element,window:{clearTimeout,setTimeout,addEventListener(){}},
  document:{documentElement:{clientWidth:800,clientHeight:600},body:{appendChild:p=>panels.push(p)},addEventListener:(n,fn)=>{events[n]=fn;}}};
vm.createContext(ui);
const portal=source.slice(source.indexOf('/* V3.1.67：方案结论任务时窗候选浮层'),source.indexOf('/* 工艺卡类卡片文本被省略号截断时'));
vm.runInContext(portal,ui);
events.pointerover({target:anchor});
assert.equal(panels.length,1,'one portal, attached to body');
const panel=panels[0],r=panel.getBoundingClientRect();
assert(parseFloat(panel.style.left)>=8 && parseFloat(panel.style.left)+r.width<=792);
assert(parseFloat(panel.style.top)>=8 && parseFloat(panel.style.top)+r.height<=592);
events.scroll({target:panel});assert.equal(panel.isConnected,true,'scrolling the list does not close it');
events.keydown({key:'Escape'});assert.equal(panel.isConnected,false);
console.log('PASS: global pool, beam type filter, 50/74 display cap, no phantom rows, availability alignment, viewport portal and list scrolling');

// The legacy compatibility switch relaxes the reference filter; lifecycle restrictions still apply.
ctx.window.XinlanBeamStrictCheck=()=>false;
ledger=[beam('relaxed','281','宽必佳乐',{compatibleMachines:['3009']}),beam('cross','286')];
assert.deepEqual(Array.from(ctx.xinlanBeamCandidateRows('必佳乐新',[],50,'281'),x=>x.code).sort(),['cross','relaxed']);
assert.equal(ctx.beamAvailability(ledger[0],'2026-11-27','MW262000','5401','281').availableByNeed,true);
assert.equal(ctx.beamAvailability(ledger[1],'2026-11-27','MW262000','5401','281').availableByNeed,true);
assert.equal(ctx.beamAvailability(beam('busy','281','宽必佳乐',{status:'使用中'}),'2026-11-27','MW262000','5401','281').availableByNeed,false);
const settings=readFileSync(new URL('assets/js/system-settings.js',root),'utf8');
const field={section:'resource',field:'beam_type_strict_check',kind:'switch'};
let enabled=true;
Object.assign(ctx,{RUNTIME_FIELDS:[field],runtimeControl:()=>({classList:{toggle:(_,on)=>enabled=on,contains:()=>enabled}}),runtimeSwitchLabel:()=>{}});
vm.runInContext(settings.slice(settings.indexOf('  function applyRuntimeRules'),settings.indexOf('  async function readRuntimeDoc')),ctx);
ctx.applyRuntimeRules({resource:{beam_type_strict_check:false}});
assert.equal(ctx.collectRuntimeRules().resource.beam_type_strict_check,false);
ctx.applyRuntimeRules({resource:{beam_type_strict_check:true}});
assert.equal(ctx.collectRuntimeRules().resource.beam_type_strict_check,true);
const warp=readFileSync(new URL('assets/js/warp-beam.js',root),'utf8');
ctx.escapeHtml=x=>String(x).replaceAll('<','&lt;');
vm.runInContext(warp.split('\n').find(line=>line.includes('function nextText(')),ctx);
const next=ctx.nextText({nextPlan:'<PLAN>',nextStart:'2026-11-13 23:13',nextRelease:'2026-11-15 23:59'});
assert(next.includes('起 2026-11-13 23:13')&&next.includes('止 2026-11-15 23:59')&&next.includes('&lt;PLAN>'));
console.log('PASS: switch roundtrip, relaxed compatibility with safety checks, full escaped next window');

const overdue=beam('overdue','281','必佳乐新',{status:'上织机中',order:'MW262012',batchNo:'PB-MW262012-P02',release:'2020-10-30 07:13',turnaroundHours:2});
assert.equal(ctx.beamAvailability(overdue,'2030-11-27','MW262000','5401','281','PB-MW262000-P02','2030-11-28').availableByNeed,false);
assert.equal(ctx.beamAvailability({...overdue,release:'2030-11-20'},'2030-11-27','MW262000','5401','281').availableByNeed,true);
assert(!closed.includes("Object.assign(beam,{status:'空轴'"),'elapsed estimate cannot mutate execution state');
console.log('PASS: overdue estimate blocked, valid future estimate retained, no time-driven empty transition');

const allocatedBlock=source.slice(source.indexOf('        lockedBeamIds.forEach((beamId) => {'),source.indexOf('        current.beamDemandReady = current.beamDemandReady'));
function checkLockedBeam(row){
  const current={allocatedQty:0,allocatedCodes:new Set(),allocatedSpecs:new Set(),invalidAllocatedCodes:new Set(),hasMissingResource:false};
  Object.assign(ctx,{lockedBeamIds:[1131],beamLedgerById:new Map([[1131,row]]),current,
    plan:{order:'MW262000'},beamBranch:{},beamOptions:[]});
  vm.runInContext(allocatedBlock,ctx);
  return current;
}
const lockedBeam={id:1131,code:'522609132002',type:'必佳乐新',status:'使用中',order:'MW262000'};
const ownGroup=checkLockedBeam(lockedBeam);
assert.equal(ownGroup.allocatedQty,1,'an active reservation for this order still counts after the beam leaves the candidate pool');
assert.equal(ownGroup.hasMissingResource,false);
for(const row of [{...lockedBeam,order:'MW262001'},{...lockedBeam,status:'维护中'}]){
  const occupiedGroup=checkLockedBeam(row);
  assert.equal(occupiedGroup.allocatedQty,0,'another order or a retired beam cannot satisfy this reservation');
  assert(occupiedGroup.hasMissingResource&&occupiedGroup.invalidAllocatedCodes.has(lockedBeam.code));
  assert(occupiedGroup.allocatedCodes.has(lockedBeam.code),'retain the actual reservation ID for audit');
}
console.log('PASS: own reservations count, while conflicting reservations remain visible for review');

ledger=[beam('occupied','281','必佳乐新',{status:'使用中'}),beam('empty')];
assert.equal(ctx.xinlanBeamCandidateRows('必佳乐新',['occupied'],50,'281')[0].code,'empty');
const ownedPart=source.slice(source.indexOf('        const ownsBeamReservation ='),source.indexOf('        lockedBeamIds.forEach'));
ctx.plan={status:'scheduled',backendMachineReservationHeld:false,backendBeamIds:[1131]};
assert.equal(vm.runInNewContext(ownedPart+'lockedBeamIds.length',{plan:ctx.plan}),0,'released old beam IDs are not current allocations');
ctx.plan.status='locked';
assert.equal(vm.runInNewContext(ownedPart+'lockedBeamIds.length',{plan:ctx.plan}),1,'preserve genuine locked allocation');
console.log('PASS: empty beam priority, released task IDs excluded, formal lock retained');
