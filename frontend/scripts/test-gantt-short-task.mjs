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
