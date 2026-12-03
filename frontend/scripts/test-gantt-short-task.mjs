import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const pick = (from, to) => source.slice(source.indexOf(from), source.indexOf(to, source.indexOf(from)));
const start = new Date('2026-11-26T02:00:00Z');
const end = new Date('2026-11-26T03:00:00Z');
const task = {id:'DB-TASK-2811', machine:'P6', order:'MW262000', color:'白纬', qty:2000, status:'locked', process:'片染'};
const ctx = vm.createContext({
  Date, Math, Number, String, matchingPlans:[task], resource:{id:'P6'}, weaving:false, bars:[],
  resourceLabels:[], renderResource:()=>'', totalTimelineHeight:0,
  s:new Date('2026-11-25T16:00:00Z'), viewDays:14,
  ganttFocusedTaskId:task.id, ganttEditMode:false, ganttDraftSnapshots:new Map(), machineStops:[],
  xinlanGanttStartDate:()=>start, xinlanGanttEndDate:()=>end,
  xinlanGanttOffsetDays:d=>(d-new Date('2026-11-25T16:00:00Z'))/864e5,
  xinlanGanttVisiblePlan:()=>true, ge:()=>true,
  xinlanGanttTaskLockText:()=> '已锁定', xinlanGanttEditable:()=>false,
  be:()=>false, F:String, me:()=>({name:'片染机台P6'}),
  xinlanGanttGapSpans:()=>[], xinlanGanttNormalizedSegments:()=>[{start,end}],
  xinlanFormatGanttDateTime:d=>d.toISOString(),
});
vm.runInContext(pick('  function xinlanGanttScale()', '  function xinlanSnapHalfHour('),ctx);
vm.runInContext(pick('  function xinlanGanttClipSpans(', '  function xinlanGanttGapSpans('),ctx);
vm.runInContext('const scale=xinlanGanttScale(), dayW=scale.dayW;',ctx);
const render=`{${pick('      const rowPlans = (weaving', '      const rowAttribute = weaving')}}`;
vm.runInContext(render,ctx);
const html=ctx.bars.join('');
assert.match(html,/task-bar locked.*narrow tight/);
assert.match(html,/width:6px/,'one hour must not inflate into a padded 42px card');
assert.match(html,/class="task-seg"/,'short production segment remains visible');
assert.match(html,/task-short-label/);
assert.match(html,/MW262000 · 2,000米/);
assert.match(html,/2026-11-26T02:00:00.000Z.*2026-11-26T03:00:00.000Z/);
ctx.bars.length=0;ctx.ganttFocusedTaskId='';ctx.viewDays=0.5;vm.runInContext(render,ctx);
assert.match(ctx.bars.join(''),/task-bar locked/,'the short task remains visible at the right edge');
assert.doesNotMatch(ctx.bars.join(''),/task-short-label/,'unfocused tiny tasks use their tooltip when there is no room for a label');
console.log('PASS: one-hour Gantt geometry, production segment, focused full label and right-edge tooltip');

for (const workshop of ['weaving', 'dye']) {
  const other = workshop === 'weaving' ? 'dye' : 'weaving';
  const scope = vm.createContext({d: workshop, plan: {
    source:'backend', backendTaskId:1, workshopKind:workshop, status:'scheduled',
    start:'2026-11-26', ganttStartAt:start.toISOString(), ganttEndAt:end.toISOString(),
  }});
  for (const [from, to] of [
    ['function $e(', 'function fe('],
    ['function xinlanWorkshopVisiblePlan(', 'function ke('],
    ['function xinlanOverviewCalculatedWindow(', 'function xinlanOverviewScheduleGroup('],
    ['function xinlanGanttVisiblePlan(', 'function xinlanClearGanttFocus('],
  ]) vm.runInContext(pick(from, to), scope);
  const visible = () => vm.runInContext('$e(plan) && xinlanGanttVisiblePlan(plan)',scope);
  for (const status of ['TRIAL','CONFIRMED']) {
    scope.plan.backendPlanStatus = status;
    assert.equal(visible(),true);
  }
  scope.plan.workshopKind = other;
  assert.equal(visible(),false);
  scope.plan.workshopKind = workshop;
  scope.plan.status = 'cancelled';
  assert.equal(visible(),false);
  scope.plan.status = 'scheduled';
  scope.plan.ganttEndAt = '';
  assert.equal(visible(),false);
  scope.plan.ganttEndAt = end.toISOString();
  scope.plan.backendPlanStatus = 'TRIAL';
  scope.plan.id = 'TASK-1';
  scope.A = [scope.plan];
  scope.d = 'overview';
  scope.scheme = {chains:[{dyeIds:workshop === 'dye' ? ['TASK-1'] : []}]};
  scope.xinlanChainWeaves = () => workshop === 'weaving' ? [scope.plan] : [];
  vm.runInContext(pick('function xinlanSchemeGanttPlans(', 'function xinlanOpenSchemeGantt('), scope);
  assert.equal(vm.runInContext(`xinlanSchemeGanttPlans(scheme, '${workshop}')[0].id`,scope),'TASK-1');
  assert.equal(vm.runInContext(`xinlanSchemeGanttPlans(scheme, '${other}').length`,scope),0);
}
const safetySource = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p0-interaction-safety.js', import.meta.url), 'utf8');
const schedule = vm.createContext({
  Date, H: date => date.toISOString().slice(0, 10), Z: () => 0,
  backendTaskDate: value => new Date(value), xinlanParseGanttDateTime: value => new Date(value),
  xinlanWorkshopVisiblePlan: () => true, today: () => '2026-12-03', dateOnly: value => value.slice(0, 10),
  chains: () => [{id:'batch', dyeIds:[3842]}], chainPlanIds: chain => chain.dyeIds,
  current: () => ({successChainIds:['batch']}),
});
vm.runInContext(pick('  function xinlanGanttStartDate(', '  function xinlanGanttClipSpans('), schedule);
vm.runInContext(pick('  function xinlanPlansOverlapInTime(', '  window.XinlanTaskOccupiesMachine'), schedule);
const mapTimes = vm.runInContext('(task) => {' + pick('        const startDate = backendTaskDate(task.start_at);', '        const quantity = Number(task.batch_quantity') +
  'return {start, duration, ganttStartAt:task.start_at, ganttDurationHours:exactHours};}', schedule);
const p4Task = (id, from, to) => ({
  ...mapTimes({start_at:'2026-12-04T'+from+'Z', end_at:'2026-12-04T'+to+'Z'}),
  id, machine:'P4', status:'scheduled', source:'backend',
});
const p4 = [p4Task(3836,'10:45','15:10'), p4Task(3842,'15:10','15:22'), p4Task(3844,'15:22','15:28')];
schedule.plans = () => p4;
schedule.dbg = () => ({plansOverlapInTime:schedule.xinlanPlansOverlapInTime});
vm.runInContext(safetySource.slice(safetySource.indexOf('  function legacyHardCheck('), safetySource.indexOf('  function hardCheck(')), schedule);
assert.equal(schedule.xinlanGanttEndDate(p4[1]).toISOString(), '2026-12-04T15:22:00.000Z');
assert.equal(schedule.xinlanGanttEndDate(p4[2]).toISOString(), '2026-12-04T15:28:00.000Z');
assert.equal(schedule.legacyHardCheck().ok, true);
p4[2] = p4Task(3844,'15:21','15:28');
assert.match(schedule.legacyHardCheck().issues[0].title, /3842.*3844/);
console.log('PASS: short P4 tasks retain exact finish times and MES blocks a one-minute overlap');
