import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const evidence=new URL('../../../outputs/conclusion_merge_review_20261105/',import.meta.url);
const readiness=JSON.parse(fs.readFileSync(new URL('readiness.json',evidence),'utf8')).data;
const backendTasks=JSON.parse(fs.readFileSync(new URL('tasks.json',evidence),'utf8')).data;
const F=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[ch]);
const ctx=vm.createContext({F});
vm.runInContext(source.slice(source.indexOf('  const XINLAN_CHECK_TASK_CODE ='),source.indexOf('  function xinlanChainFormalReadinessCheck(')),ctx);
const tasks=backendTasks.map(task=>({id:`DB-TASK-${task.id}`,process:task.machine_code==='S1'?'染色':/^\d+$/.test(task.machine_code)?'织造':'后整理'}));
const rows=readiness.chains.map(row=>({chain:{id:`chain-${row.batch_id}`,batchNo:row.batch_no,order:row.production_order_no,qty:row.quantity,
  due:row.batch_id===83?'2026-12-03':'2026-12-08',
  dyeIds:backendTasks.filter(task=>task.batch_ids.includes(row.batch_id)&&task.machine_code==='S1').map(task=>`DB-TASK-${task.id}`),
  weaveIds:backendTasks.filter(task=>task.batch_ids.includes(row.batch_id)&&/^\d+$/.test(task.machine_code)).map(task=>`DB-TASK-${task.id}`)},
  result:{checks:row.checks,ready:row.ready,runnable:!row.blocked_by.length}}));
const before=JSON.stringify(rows),groups=ctx.xinlanConclusionChainGroups(rows,tasks);
assert.equal(groups.length,2,'three backend batch records form one normal and one merged conclusion');
const merged=groups.find(row=>row.chain.conclusionMembers?.length===2);
assert(merged);assert.equal(merged.chain.executionQty,2058);assert.equal(merged.chain.due,'2026-12-03');
const display=ctx.xinlanConclusionDisplayChecks(merged.result.checks);
const weaves=display.filter(row=>/^织造资源/.test(row.label));
assert.equal(weaves.length,2);assert(weaves.some(row=>String(row.status).includes('3028')));assert(weaves.some(row=>String(row.status).includes('3009')));
const yarn=display.find(row=>row.key==='yarn'),yarnHtml=ctx.xinlanConclusionCheckDetailHtml(yarn);
assert.equal((yarnHtml.match(/021209/g)||[]).length,1,yarnHtml);
assert.equal((yarnHtml.match(/0102707/g)||[]).length,1,yarnHtml);
assert.equal((yarnHtml.match(/开工前须实际齐套/g)||[]).length,1,yarnHtml);
assert.equal(JSON.stringify(rows),before,'live snapshot remains immutable');
const report={backendBatchCount:rows.length,displayGroupCount:groups.length,mergedTitle:merged.chain.conclusionTitle,sharedExecutionQty:merged.chain.executionQty,
  independentWeavingRows:weaves.map(row=>({label:row.label,status:row.status})),yarnDescriptionHtml:yarnHtml,
  displayedChecks:display.map(row=>({key:row.key,label:row.label,state:row.state,status:ctx.xinlanConclusionCheckPresentation(row).status,detail:ctx.xinlanConclusionCheckDetailHtml(row)}))};
fs.writeFileSync(new URL('display-verification.json',evidence),JSON.stringify(report,null,2));
console.log('PASS live API snapshot: merged 2058m conclusion, two independent weaving resources, unique material facts, preserved original records');
