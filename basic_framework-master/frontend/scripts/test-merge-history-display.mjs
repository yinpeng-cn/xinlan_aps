import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const functions = source.slice(source.indexOf('  function xinlanBatchLiveChainId('), source.indexOf('  function ie(', source.indexOf('  function xinlanBatchLiveChainId(')));
const context = vm.createContext({
  A: [], O: [], E: [],
  F: value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;'),
  xinlanBatchDisplay: value => String(value),
});
vm.runInContext(functions, context);
vm.runInContext(source.slice(source.indexOf('  function xinlanFormatAuditTimestamp('),source.indexOf('  function xinlanDedupeSchemeHistory(')),context);
const tail = {no:'PB-MW262018-P01',qty:1058,round:1,status:'merged',mergeId:'MERGE-MW262019-G1',mergeTotal:2058,
  chainId:'DB-LINK-491-84',sharedChainId:'DB-LINK-491-84',mergedWith:[{order:'MW262019',batch:'PB-MW262019-P01',qty:1000}]};
const order = {dbBatches:[{batch_no:tail.no,id:83,live_plan_id:491}],tailBatches:[tail],schemeHistory:[{
  round:1,id:'history',status:'有效',confirmedBy:'admin',confirmedAt:'2026/10/26',rawBefore:3500,
  requestedQty:3500,lockedQty:3500,unplannedAfter:0,capacity:2442,batches:[{...tail,status:'已合缸'}],events:[],
  tailBatches:[tail],selection:'independent',poolAdded:1058,
}]};
const html = context.ht(order);
assert(!html.includes('[object Object]'));
assert(html.includes('<b>PB-MW262018-P01、PB-MW262019-P01</b>'));
assert(!html.includes('MW262019 /'));
assert(html.includes('共享链路 DB-LINK-491-84'));
assert.equal(context.xinlanBatchLiveChainId(order,tail.no),'DB-LINK-491-84');
assert(context.mt(order).includes('DB-LINK-491-84'));
assert(!context.mt(order).includes('DB-LINK-491-83'));
assert(!context.mt(order).includes('尾量独立生产'));
assert(!context.mt(order).includes('新增候选池'));
order.dbBatches[0].live_plan_id=999;
assert.equal(context.xinlanBatchLiveChainId(order,tail.no),'DB-LINK-999-83');
assert.equal(context.xinlanMergeMemberText('MW262019 / PB-MW262019-P01',tail.no),'PB-MW262018-P01、PB-MW262019-P01');
assert.equal(context.xinlanMergeMemberText({order:'MW262019',batch:'PB-MW262019-P01'}),'PB-MW262019-P01');
assert.equal(context.xinlanMergeMemberText([null,{},'']),'');
assert.equal(context.xinlanMergeMemberText([{batch:tail.no},{batch:'PB-MW262019-P01'},{batch:'PB-MW262020-P01'}],tail.no),'PB-MW262018-P01、PB-MW262019-P01、PB-MW262020-P01');
tail.mergedWith=[{order:'hidden',batch:'<script>'}];
assert(context.ht(order).includes('&lt;script&gt;'));
const tasks = [
  {id:'dye',backendPlanId:491,backendBatchId:84,order:'MW262019',batchNo:'PB-MW262019-P01',mergeMembers:[{},{}]},
  {id:'own-weave',backendPlanId:491,backendBatchId:83,order:'MW262018',batchNo:'PB-MW262018-P01'},
  {id:'normal',backendPlanId:489,backendBatchId:77,order:'MW262018',batchNo:'PB-MW262018-P02'},
];
const mergedChain = {id:'DB-LINK-MW262018-PB-MW262018-P01',order:'MW262018',batchNo:'PB-MW262018-P01',dyeIds:['dye'],weaveIds:['own-weave']};
assert.equal(context.xinlanChainDisplayId(mergedChain,tasks,[]),'DB-LINK-491-84');
assert.equal(context.xinlanChainDisplayId({...mergedChain,order:'MW262019',batchNo:'PB-MW262019-P01'},tasks,[]),'DB-LINK-491-84');
assert.equal(context.xinlanChainDisplayId({...mergedChain,batchNo:'PB-MW262018-P02',dyeIds:['normal'],weaveIds:[]},tasks,[]),'DB-LINK-489-77');
assert.equal(context.xinlanChainDisplayId(mergedChain,[],[]),'待生成');
const cell = context.xinlanAllocationChainCell({chainId:mergedChain.id,chainDisplayId:'DB-LINK-491-84',batchNo:mergedChain.batchNo});
assert(cell.includes('<b>DB-LINK-491-84</b><span>PB-MW262018-P01</span>'));
assert(!cell.includes(mergedChain.id));
// Trial and previously cached rows do not necessarily have chainDisplayId.
// Resolve their current task identity when rendering, rather than showing a placeholder.
const cachedCell = context.xinlanAllocationChainCell({chainId:mergedChain.id,batchNo:mergedChain.batchNo},[mergedChain],tasks,[]);
assert(cachedCell.includes('<b>DB-LINK-491-84</b>'));
assert(!cachedCell.includes('待生成'));
const normalChain = {...mergedChain,id:'normal-chain',batchNo:'PB-MW262018-P02',dyeIds:['normal'],weaveIds:[]};
assert(context.xinlanAllocationChainCell({chainId:normalChain.id,batchNo:normalChain.batchNo},[normalChain],tasks,[]).includes('<b>DB-LINK-489-77</b>'));
const partnerChain = {...mergedChain,id:'partner-chain',order:'MW262019',batchNo:'PB-MW262019-P01'};
const allocationRows = [
  {chainId:partnerChain.id,schemeId:'partner',order:'MW262019',batchNo:partnerChain.batchNo,due:'2026-12-08',estimatedUseAt:'2026-11-25T02:00:00+00:00',demandKg:175,shortageKg:175,spotShortageKg:175,stockAllocatedKg:0,stockAfterKg:0,status:'缺料'},
  {chainId:mergedChain.id,schemeId:'own',order:'MW262018',batchNo:mergedChain.batchNo,due:'2026-12-03',estimatedUseAt:'2026-11-24T02:00:00+00:00',demandKg:185,shortageKg:185,spotShortageKg:185,stockAllocatedKg:0,stockAfterKg:0,status:'缺料'},
];
const originalRows = JSON.stringify(allocationRows);
const grouped = context.xinlanYarnAllocationDisplayRows(allocationRows,[mergedChain,partnerChain],tasks,[]);
assert.equal(grouped.length,1);
assert.equal(grouped[0].demandKg,360);
assert.equal(grouped[0].shortageKg,360);
assert.equal(grouped[0].due,'2026-12-03');
assert.equal(grouped[0].chainDisplayId,'DB-LINK-491-84');
assert(grouped[0].batchNo.includes(mergedChain.batchNo) && grouped[0].batchNo.includes(partnerChain.batchNo));
assert(grouped[0].schemeIds.includes('own') && grouped[0].schemeIds.includes('partner'));
assert.equal(JSON.stringify(allocationRows),originalRows);
assert.equal(context.xinlanYarnAllocationDisplayRows(allocationRows,[mergedChain,partnerChain],[],[]).length,2);
const timeHtml = context.xinlanYarnUseTimeHtml('2026-11-25T02:00:00+00:00');
assert(!timeHtml.includes('+00:00') && !timeHtml.includes('T02'));
assert(timeHtml.includes('</span><span>'));
assert(context.xinlanYarnUseTimeHtml('').includes('待排产测算'));
const savedOrder = {order:'MW262018',due:'2026-12-03',schemeHistory:[{status:'有效',tailBatches:[{
  no:mergedChain.batchNo,status:'merged',mergeId:'MERGE-MW262019-G1',sharedChainId:'DB-LINK-491-84',mergeTotal:2058,
  mergedWith:[{order:'MW262019',batch:partnerChain.batchNo,qty:1000}],
}]}]};
const savedHtml = context.xinlanConfirmedMergeSchemeHtml(savedOrder,[{order:'MW262019',due:'2026-12-08'}]);
assert(savedHtml.includes('已确认合缸方案') && savedHtml.includes('2,058米'));
assert(savedHtml.includes(mergedChain.batchNo) && savedHtml.includes(partnerChain.batchNo));
assert(savedHtml.includes('2026/12/03'));
Object.assign(context,{
  xinlanMergeDueWindowDays:()=>7,xinlanMergeColorStrict:()=>true,xinlanMergeProcessCheck:()=>true,
  Z:(left,right)=>(new Date(left)-new Date(right))/86400000,
});
vm.runInContext(source.slice(source.indexOf('  function ze('),source.indexOf('  function _e(')),context);
const matchOrder={id:'one',due:'2026-12-01',spec:'cotton',color:'blue',route:['球经','束染','织造'],techCard:{dyeMode:'束染'}};
const peerOrder={...matchOrder,id:'two',due:'2026-12-08',route:['备纱','束染','分经','织造']};
assert(context.Ue(matchOrder,peerOrder));
assert(!context.Ue(matchOrder,{...peerOrder,due:'2026-12-09'}));
assert(!context.Ue(matchOrder,{...peerOrder,color:'red'}));
assert(!context.Ue(matchOrder,{...peerOrder,spec:'other'}));
assert(!context.Ue(matchOrder,{...peerOrder,route:['球经','片染','织造'],techCard:{dyeMode:'片染'}}));
console.log('Merge history render checks passed');
