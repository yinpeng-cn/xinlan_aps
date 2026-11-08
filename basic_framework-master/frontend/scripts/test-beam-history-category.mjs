import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/plan-schedule.js', import.meta.url), 'utf8');
const start = source.indexOf('  function xinlanBeamHistoryKey(');
const end = source.indexOf('  function xinlanSyncChainBeamDemand(', start);
assert.ok(start > 0 && end > start);
const sandbox = vm.createContext({});
vm.runInContext(`let O = []; let xinlanBeamMetersBaseline = null;\n${source.slice(start, end)}`, sandbox);
const evaluate = (input, baseline, orders = []) => {
  sandbox.input = input; sandbox.baseline = baseline; sandbox.orders = orders;
  return vm.runInContext('O = orders; xinlanBeamMetersBaseline = baseline; xinlanBeamDemandFromHistory(input)', sandbox);
};
const group = {product_category: '牛仔布', yarn_spec: 'C32/2', meters: 8000/3,
  meters_decimal: '2666.666666666666666666666667', meters_numerator: 8000,
  meters_denominator: 3, sample_count: 3, sample_ids: [1,2,3]};
const baseline = {groups: [group], plant: {meters: 1000}, types: [{beam_type: '2.3', meters: 1000}]};
const input = {productCategory: '牛仔布', yarnSpec: ' c３２ / ２ ', qty: 5000};
let checks = 0;
let result = evaluate(input, baseline);
assert.equal(result.qty, 2); assert.equal(result.ready, true);
assert.equal(result.historyCount, 3); assert.match(result.formula, /同产品分类同原纱逐批均值，3批样本/); checks++;
// Exact rational arithmetic prevents an 8000/3 recurring mean producing 4 axes.
assert.equal(evaluate({...input, qty:8000}, baseline).qty, 3); checks++;
assert.equal(evaluate({...input, qty:8000.0001}, baseline).qty, 4); checks++;
for (const change of [{productCategory:''}, {productCategory:null}, {productCategory:'其它分类'},
  {yarnSpec:''}, {yarnSpec:'C32·2'}, {yarnSpec:'C40/2'}]) {
  result = evaluate({...input, product:'MODEL1', beamType:'2.3', ...change}, baseline);
  assert.equal(result.qty, 0); assert.equal(result.status, 'NO_HISTORY'); checks++;
}
for (const data of [null, {plant:{meters:1000}}, {groups:[]},
  {groups:[{...group, product_category:undefined, product_code:'牛仔布'}]},
  {groups:[{...group, sample_count:0}]}, {groups:[{...group, meters_decimal:'NaN'}]},
  {groups:[group, group]}]) {
  result = evaluate(input, data);
  assert.equal(result.ready, false); assert.equal(result.qty, 0); checks++;
}
for (const qty of [0, -1, Infinity, NaN]) {
  assert.equal(evaluate({...input, qty}, baseline).ready, false); checks++;
}
const order = {order:'PO1', productCategory:'牛仔布', warpYarnSpecification:'C32/2'};
result = evaluate({order:'PO1', yarnSpec:'display text with material code', qty:5000}, baseline, [order]);
assert.equal(result.qty, 2); checks++;
result = evaluate({order:'PO1', productCategory:'', yarnSpec:'C32/2', qty:5000}, baseline, [order]);
assert.equal(result.status, 'NO_HISTORY'); checks++;
result = evaluate({productCategory:'牛仔布', product:'MODEL', spec:'C32/2', qty:5000}, baseline);
assert.equal(result.ready, false); checks++;
assert.equal(evaluate(input, {groups:[{...group, meters_numerator:'invalid'}]}).ready, false); checks++;
const loader = source.slice(source.indexOf('  function xinlanLoadBeamMetersBaseline()'), source.indexOf('function xinlanRegisterBeamLedger('));
assert.match(loader, /Array\.isArray\(baseline\?\.groups\)/);
assert.doesNotMatch(loader, /baseline\?\.plant\?\.meters/); checks++;
assert.doesNotMatch(source, /同轴类 \+ 同规格 → 同轴类 → 全厂|台账单轴中位|中位数，向上取整/); checks++;
assert.doesNotMatch(source, /beamDemand\.qty \|\| 1/); checks++;
const syncEnd = source.indexOf('  window.XinlanBeamDemandBridge', end);
vm.runInContext(`let A = []; function xinlanIsExecutionFactPlan(p) { return p.status === 'locked'; }\n${source.slice(end, syncEnd)}`, sandbox);
vm.runInContext(`xinlanBeamMetersBaseline = {groups:[]};
  A = [{id:'W',beamQty:7,qty:5000}, {id:'D',beamOutputQty:7,qty:5000}];
  xinlanSyncChainBeamDemand({weaveId:'W',dyeIds:['D'],beamQty:7,qty:5000});`, sandbox);
assert.equal(vm.runInContext('A[0].beamQty', sandbox), 0);
assert.equal(vm.runInContext('A[1].beamOutputQty', sandbox), 0); checks++;
const ledgerMean={meters:8000/3,meters_decimal:'2666.666666666666666666666667',
  meters_numerator:8000,meters_denominator:3,sample_count:3,sample_ids:[11,12,13],
  compatibility_fallback:true,level_label:'台账算术均值兼容'};
const compat={groups:[],ledger_compatibility:{plant:ledgerMean,types:[],specs:[]}};
result=evaluate(input,compat);
assert.equal(result.qty,2);assert.equal(result.compatibilityFallback,true);
assert.match(result.source,/台账算术均值兼容/);checks++;
assert.equal(evaluate({...input,qty:8000},compat).qty,3);checks++;
result=evaluate(input,{...compat,groups:[group]});
assert.equal(result.compatibilityFallback,false);assert.equal(result.historyCount,3);checks++;
result=evaluate({...input,beamType:'A',beamSpecification:'S'},
  {groups:[],ledger_compatibility:{plant:ledgerMean,types:[],
    specs:[{...ledgerMean,beam_type:'A',specification:'S',meters:1000,meters_decimal:'1000',meters_numerator:1000,meters_denominator:1}]}});
assert.equal(result.qty,5);checks++;
assert.equal(evaluate(input,{groups:[],ledger_compatibility:{plant:{meters:null}}}).ready,false);checks++;
sandbox.compat=compat;
vm.runInContext(`xinlanBeamMetersBaseline=compat;
 A=[{id:'W',status:'locked',beamQty:7,qty:5000},{id:'D',status:'locked',beamOutputQty:7,qty:5000}];
 xinlanSyncChainBeamDemand({weaveId:'W',dyeIds:['D'],beamQty:7,qty:5000});`,sandbox);
assert.equal(vm.runInContext('A[0].beamQty',sandbox),7);
assert.equal(vm.runInContext('A[1].beamOutputQty',sandbox),7);checks++;
// A generated backend task must retain its demand while the baseline is pending.
sandbox.savedWeave={id:'W',backendTaskId:99,backendBeamDemandQty:2,beamQty:2,qty:5000};
result=vm.runInContext('xinlanBeamMetersBaseline=null; xinlanWeaveBeamDemand(savedWeave,{},5000)',sandbox);
assert.equal(result.qty,2);assert.equal(result.ready,true);assert.equal(result.backendSnapshot,true);checks++;
result=vm.runInContext('xinlanWeaveBeamDemand(savedWeave,{},6000)',sandbox);
assert.equal(result.ready,false);checks++;
for(const qty of [0,-1,1.5]){
 sandbox.invalid={...sandbox.savedWeave,backendBeamDemandQty:qty};
 assert.equal(vm.runInContext('xinlanWeaveBeamDemand(invalid,{},5000)',sandbox).ready,false);checks++;
}
vm.runInContext('A=[savedWeave]; xinlanSyncChainBeamDemand({weaveId:"W",dyeIds:[],beamQty:2,qty:5000})',sandbox);
assert.equal(vm.runInContext('A[0].beamQty',sandbox),2);checks++;
console.log(`PASS: ${checks} category/yarn history, ledger compatibility and backend-demand snapshot VM regression cases`);
