import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

process.env.TZ = 'Asia/Shanghai';
const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const section = (from, to) => {
  const start = source.indexOf(from), end = source.indexOf(to, start);
  assert.ok(start > 0 && end > start);
  return source.slice(start, end);
};
const sandbox = vm.createContext({});
vm.runInContext(`let A = [];
  function xinlanToDate(value) { if (!value) return null; const d = new Date(value); return Number.isFinite(d.getTime()) ? d : null; }
  function R(d) { return [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-'); }
  ${section('  function xinlanChainWeaveIds(', '  function xinlanChainWeaves(')}
  ${section('  function xinlanChainTaskIds(', '  function xinlanNextGeneratedPlanId(')}
  ${section('  function Ct(', '  function xinlanMachineWidth(')}
  ${section('  function xinlanDeliveryDeadline(', '  function xinlanSchemeDeliveryTiming(')}
  ${section('  function xinlanFormalTaskForDue(', '  function xinlanChainPreScheduleCheck(')}
`, sandbox);
const chain = {dyeIds:['D'], weaveId:'W', due:'2026-10-29', linkedScheduled:true, backendPlanStatus:'CONFIRMED'};
const task = (id) => ({id, backendPlanStatus:'CONFIRMED', backendTaskStatus:'SCHEDULED',
  backendLockState:'LOCKED', status:'locked', ganttStartAt:'2026-10-29T08:00:00+08:00', ganttEndAt:'2026-10-30T00:01:00+08:00'});
const evaluate = (tasks, data=chain) => {
  sandbox.tasks=tasks; sandbox.chain=data;
  return vm.runInContext('A=tasks; xinlanChainDueVerdict(chain)', sandbox);
};
let checks=0;
const pending = (tasks, data=chain) => {
  const result=evaluate(tasks,data);
  assert.equal(result.state,'ok'); assert.equal(result.pending_formal_validation,true);
  assert.equal(result.evaluation_stage,'pending_formal_validation');
  assert.equal(result.status,'交期可行性待正式排产校验');
  assert.doesNotMatch(result.detail, /2026|超期|最晚完工/); checks++;
};
for(const changes of [
  {backendTaskStatus:'PLANNED',backendLockState:'UNLOCKED'},
  {backendTaskStatus:'PLANNED',backendLockState:'LOCKED'},
  {backendTaskStatus:'SCHEDULED',backendLockState:'UNLOCKED'},
  {backendPlanStatus:'TRIAL'}, {backendPlanStatus:'CANCELLED'},
  {backendTaskStatus:'CANCELLED'}, {backendTaskStatus:'REPLACED'},
  {backendTaskStatus:'',backendLockState:'',status:'locked'},
  {backendPlanStatus:'',status:'running'},
  {ganttEndAt:'invalid'}, {ganttEndAt:''}, {ganttStartAt:''},
  {ganttEndAt:'2026-10-28T00:00:00+08:00'},
]) pending([task('D'), {...task('W'),...changes}]);
pending([]); pending([task('W')]); // Missing shared dye member must not disappear via Ct.filter(Boolean).
pending([task('D'),task('W')],{...chain,taskComplete:false});
pending([task('D'),task('W')],{...chain,backendTaskComplete:false});
pending([task('D'),{...task('W'),backendTaskStatus:'PLANNED'}],{...chain,due:null});
for(const status of ['SCHEDULED','RUNNING','IN_PROGRESS','STARTED','COMPLETED','DONE']) {
  const result=evaluate([task('D'),{...task('W'),backendTaskStatus:status,
    backendLockState:status==='SCHEDULED'?'LOCKED':'UNLOCKED'}]);
  assert.equal(result.pending_formal_validation,false);
  assert.equal(result.evaluation_stage,'formal');
  assert.equal(result.status,'超期 2 天'); checks++;
}
let result=evaluate([task('D'),task('W')],{...chain,due:null});
assert.equal(result.state,'warn'); assert.equal(result.status,'交期缺失'); checks++;
result=evaluate([task('D'),task('W')].map(t=>({...t,ganttStartAt:'2026-10-28T08:00:00+08:00',ganttEndAt:'2026-10-29T00:00:00+08:00'})));
assert.equal(result.state,'ok'); assert.equal(result.pending_formal_validation,false); checks++;
result=evaluate([task('D'),{...task('W'),backendPlanStatus:' confirmed ',backendTaskStatus:' scheduled ',backendLockState:' locked '}]);
assert.equal(result.status,'超期 2 天'); checks++;
const mapper=section('      function mapBackendTask(', '        groups.forEach((chain) =>');
for (const name of ['backendTaskStatus','backendLockState','backendPlanStatus','ganttStartAt','ganttEndAt']) assert.ok(mapper.includes(name));
checks++;
console.log(`PASS: ${checks} per-chain formal delivery VM regression cases`);
