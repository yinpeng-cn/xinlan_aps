import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/yarn-purchase-shared.js',import.meta.url),'utf8');
let plans=[],transits=[];
const dayOffsetOf=v=>({'2026-11-02':0,'2026-11-03':1,'2026-12-01':29}[v]??NaN);
const sandbox={Number,Boolean,Math,Date,JSON,purchaseInboundUsable:true,dayOffsetOf,
 plansOfCode:code=>plans.filter(p=>p.code===code),transitsOfCode:code=>transits.filter(t=>t.code===code),
 forecastOrderItems:(m,h)=>m.orders.map(task=>({task,offset:dayOffsetOf(task.plannedUseDate)})).filter(r=>r.offset>=0&&r.offset<h),
 effectiveTransitsOf:(m,h)=>transits.filter(t=>t.code===m.code&&t.status==='shipping'&&t.dayOffset>=0&&t.dayOffset<h),
 effectiveTransitOf:(m,h)=>sandbox.effectiveTransitsOf(m,h).reduce((sum,t)=>sum+t.qty-t.received,0),
 initialStockOf:m=>m.stock+m.leftover,
 pickedOf:()=>0,
 demandOf:(m,h)=>sandbox.forecastOrderItems(m,h).reduce((sum,r)=>sum+r.task.qty,0)};
vm.createContext(sandbox);
for(const [a,b] of [['function activePurchasePlansOf(', 'function currentHorizon('],['function dailySeries(', 'function riskOf(']]){
 vm.runInContext(source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a))),sandbox);
}
const m={code:'Y1',stock:10,leftover:0,safety:20,orders:[{plannedUseDate:'2026-11-02',qty:100},{plannedUseDate:'2026-11-03',qty:50}]};
const batch=(date,qty,received_qty=0)=>({date,qty,received_qty});
plans=[{code:'Y1',planNo:'DRAFT',status:'draft',qty:200,deliverySchedules:[batch('2026-11-02',200)]},
 {code:'Y1',planNo:'REAL',qty:250,received:40,status:'ordered',purchaseOrderNo:'ERP-1',deliverySchedules:[batch('2026-11-02',100,40),batch('2026-11-03',50),batch('2026-12-01',100)]}];
assert.deepEqual(Array.from(sandbox.dailySeries(m,3)),[100,50,0]);
assert.equal(sandbox.pendingPurchaseOf(m,7),110,'draft and out-of-window supply must not cover demand');
assert.equal(sandbox.gapOf(m,7),50);
plans.push({...plans[1],planNo:'DUPLICATE'});assert.equal(sandbox.pendingPurchaseOf(m,7),0,'ambiguous duplicate local PO must not count');plans.pop();
assert.equal(sandbox.pendingPurchaseOf(m,7,'REAL'),0);
assert.deepEqual(Array.from(sandbox.arrivals(m,3)),[60,50,0]);
transits=[{code:'Y1',po:'ERP-1',status:'shipping',dayOffset:0,qty:110,received:0}];
assert.equal(sandbox.pendingPurchaseOf(m,7),0,'ERP same PO/material replaces local coverage');
assert.equal(sandbox.inboundOf(m,7),110,'same PO/material is counted once');
transits[0].status='received';assert.equal(sandbox.pendingPurchaseOf(m,7),0,'fully received ERP order must not revive stale local coverage');
sandbox.purchaseInboundUsable=false;assert.equal(sandbox.pendingPurchaseOf(m,7),0);assert.deepEqual(Array.from(sandbox.arrivals(m,3)),[0,0,0]);
console.log('PASS: dated demand, draft exclusion, per-batch outstanding supply, horizon boundaries, own-plan exclusion, ERP duplicate protection, configured supply switch');

const planSource = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const drawerNodes = Object.fromEntries(['#planYarnSupplyBody', '#planYarnSupplySub', '#planYarnSupplyEnter'].map(id => [id, {}]));
const availableMaterials = [
  {code:'Y-SHORT', demandKg:109.06, stockKg:108},
  {code:'Y-COVERED', demandKg:3, stockKg:1},
  {code:'Y-LATE', demandKg:3, stockKg:1},
];
const drawerScope = {
  F: String,
  xinlanYarnSupplyPayload: () => ({materials:availableMaterials, latestAt:'2026-11-03', status:'缺料'}),
  xinlanEnsureYarnSupplyDrawer: () => ({querySelector:id => drawerNodes[id], classList:{add(){}}}),
  xinlanMergeYarnSupplyRows: detail => detail.rows || [],
  window: {XinlanYarnInventoryBridge:{getSupplyDetail: material => (
    material.code === 'Y-SHORT' ? {} : {rows:[{remaining:2, latest:material.code === 'Y-LATE' ? '2026-11-04' : '2026-11-03'}]}
  )}},
};
vm.createContext(drawerScope);
vm.runInContext(planSource.slice(
  planSource.indexOf('  function xinlanRenderYarnSupplyDrawer('),
  planSource.indexOf('  function xinlanOpenYarnInventory('),
), drawerScope);
drawerScope.xinlanRenderYarnSupplyDrawer({});
const [short, covered, late] = [...drawerNodes['#planYarnSupplyBody'].innerHTML.matchAll(/<section class="plan-yarn-track[^"]*">[\s\S]*?<\/section>/g)].map(match => match[0]);
assert.match(short, /plan-yarn-track has-shortage[\s\S]*Y-SHORT[\s\S]*class="plan-yarn-shortage">缺料 · 待落实 1\.06 kg<\/strong>/);
assert.match(covered, /Y-COVERED[\s\S]*待落实 0 kg/);
assert.doesNotMatch(covered, /has-shortage|plan-yarn-shortage/);
assert.match(late, /plan-yarn-track has-shortage[\s\S]*Y-LATE[\s\S]*待落实 2 kg[\s\S]*晚于最迟到仓/);
console.log('PASS: material-level shortage, on-time and late purchase protection');
