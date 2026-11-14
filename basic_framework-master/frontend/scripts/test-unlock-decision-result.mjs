import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js',import.meta.url),'utf8');
const extract=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
let calls=0,finish,refreshFails=false;
const ctx={xinlanUnlockDecisions:new Map(),xinlanShortUnlockRequestNo:value=>{const text=String(value||'');return text.length>20?`${text.slice(0,12)}…${text.slice(-6)}`:text;},window:{XinlanScheduleApi:{
 decideUnlock:async(no)=>{calls++;await new Promise(r=>finish=r);return {released:true,request:{requestNo:no,status:'APPROVED'}};},
 sync:async()=>{if(refreshFails)throw Error('network');return {};}
}},xinlanRefreshUnlockRequests:async()=>{if(refreshFails)throw Error('network');}};
vm.createContext(ctx);
vm.runInContext(extract('  async function xinlanApproveUnlock','  async function xinlanShowUnlockApprovals'),ctx);
const request={requestNo:'ULK-1',status:'PENDING'};
const first=ctx.xinlanApproveUnlock(request),second=ctx.xinlanApproveUnlock(request);
assert.equal(calls,1,'concurrent handlers share one server decision');
finish();const [a,b]=await Promise.all([first,second]);
assert(a.released&&b.released);assert.equal(request.status,'APPROVED');
assert.equal(ctx.xinlanUnlockDecisions.size,0);
refreshFails=true;
const other={requestNo:'ULK-2',status:'PENDING'};
const pending=ctx.xinlanApproveUnlock(other);finish();
const result=await pending;
assert(result.released&&result.syncWarning.includes('刷新失败'),'committed release remains success when refresh fails');
assert.equal(other.status,'APPROVED');
ctx.window.XinlanScheduleApi.decideUnlock=async()=>{throw Error('permission denied');};
const denied={requestNo:'ULK-3',status:'PENDING'};
await assert.rejects(ctx.xinlanApproveUnlock(denied),/permission denied/);
assert.equal(denied.status,'PENDING');
// Render twice against the same element: binding must replace, never stack handlers.
let timer=[],seen=[],closed=0;
const button={dataset:{unlockApprove:'ULK-4'},disabled:false,addEventListener(){throw Error('stacked listener');}};
const row={requestNo:'ULK-4',status:'PENDING',chainIds:['C'],chainNos:['PB-X'],backendTaskIds:[4]};
Object.assign(ctx,{apsUnlockRequests:[row],xinlanRefreshUnlockRequests:async()=>{},F:String,
 Je(){},e:()=>({classList:{add(){}},style:{}}),setTimeout:fn=>timer.push(fn),
 document:{querySelectorAll:selector=>selector.includes('approve')?[button]:[]},he:(...args)=>seen.push(args),Fe:()=>closed++});
vm.runInContext(extract('  async function xinlanShowUnlockApprovals','  function Ge()'),ctx);
await ctx.xinlanShowUnlockApprovals();await ctx.xinlanShowUnlockApprovals();timer.forEach(fn=>fn());
ctx.xinlanApproveUnlock=async()=>{row.status='APPROVED';return {released:true,syncWarning:'列表刷新失败'};};
await button.onclick();
assert.equal(closed,1);assert(seen.at(-1)[0].includes('解锁已成功'));
console.log('PASS: one decision per request, post-commit refresh warning, real failures preserved, handlers do not accumulate');
