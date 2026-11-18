import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const root=new URL('../public/xinlan-v3.3.21/assets/js/',import.meta.url);
const source=readFileSync(new URL('plan-schedule.js',root),'utf8');
const messages=readFileSync(new URL('message-center.js',root),'utf8');
const take=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
let rows=[{requestNo:'ULK-EXISTING',status:'PENDING',backendTaskIds:[2807,2808],chainNos:['PB-MW262000-P02'],reason:'织轴释放待核实'}],events=0,opened=0,submits=0;
const ctx={window:{XinlanScheduleApi:{unlockRequests:async()=>rows},dispatchEvent:()=>events++},
CustomEvent:class{constructor(name){this.type=name;}},A:[],xinlanFindChainsByPlanIds:()=>[],xinlanRenderExecutionBar(){}};
vm.createContext(ctx);
// Execute the actual const declaration, rather than replacing it with a mutable mock.
vm.runInContext(take('  const apsPlanVersions = []','  let apsUnlockRequestSeq')+
take('  async function xinlanRefreshUnlockRequests()','  async function xinlanApproveUnlock'),ctx);
await ctx.xinlanRefreshUnlockRequests();
assert.equal(vm.runInContext('apsUnlockRequests.length',ctx),1);
assert.equal(vm.runInContext('apsUnlockRequests[0].chainNos[0]',ctx),'PB-MW262000-P02');
await ctx.xinlanRefreshUnlockRequests();
assert.equal(vm.runInContext('apsUnlockRequests.length',ctx),1,'refresh replaces contents without duplicates or rebinding const');
const a=messages.indexOf('  function approvals()'),b=messages.indexOf('  function notifications()',a);
Object.assign(ctx,{unlockRequests:()=>vm.runInContext('apsUnlockRequests',ctx)});
vm.runInContext(messages.slice(a,b),ctx);
assert.equal(ctx.approvals()[0].status,'PENDING');
assert(ctx.approvals()[0].detail.includes('PB-MW262000-P02'));
const plan={id:'TASK-2807',backendTaskId:2807,status:'locked'},chain={id:'CHAIN',ids:['TASK-2807']};
Object.assign(ctx,{A:[plan],M:new Set([plan.id]),xinlanFindChainsByPlanIds:()=>[chain],Ct:()=>[plan],he(){},
xinlanShowUnlockApprovals:()=>{opened++;},xinlanUnlockPolicy:()=>({}),Je:()=>{submits++;}});
vm.runInContext(take('  function Ge()','  function Ve()'),ctx);
ctx.Ge();
assert.equal(opened,1,'existing pending request routes to approval');
assert.equal(submits,0,'no duplicate submission dialog');
assert.equal(plan.status,'locked');
assert(events>=2);
rows=[];await ctx.xinlanRefreshUnlockRequests();
assert.equal(vm.runInContext('apsUnlockRequests.length',ctx),0,'server-cleared requests clear stale cache');
assert(source.includes('if (!hasKnownLocks && window.XinlanScheduleApi?.sync)'),'known locked tasks do not require a full overview reload');
console.log('PASS: const-backed refresh, existing pending message, duplicate routing, no opening refresh, locks preserved');
