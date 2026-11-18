import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p0-operations.js', import.meta.url), 'utf8');
const reedPage = source.slice(source.indexOf('  async function loadApiReeds(){'), source.indexOf('  function initReeds(){'));
assert.ok(reedPage.includes('async function loadApiReeds()') && reedPage.includes('function renderReeds()'));
const create = new Function('resourceApi', `
  let apiReedRows=[];
  const plans=[];
  const elements=Object.fromEntries(['reedMetrics','reedCount','reedLedgerBody','reedForecast','reedSearch'].map(id=>[id,{}]));
  const window={XinlanMasterData:{state:{plans},registerReeds(){}}};
  const reedRows=()=>apiReedRows;
  const getReedRoot=()=>({getElementById:id=>elements[id]});
  const applyPermissions=()=>{};
  const esc=String;
  ${reedPage}
  return {load:loadApiReeds,stats:reedSpecStats,rows:()=>apiReedRows,plans,elements};
`);
const row = (id, inventory, mounted, spec='6.64-256') => ({
  id, comb_code:`GK-${id}`, specification:spec, inventory_qty:inventory,
  mounted_qty:mounted, in_machine_qty:9, status:'AVAILABLE',
});
let fixtures = [row(1,11,1),row(2,11,1),row(3,10,1),row(4,10,1),row(5,8,3,'other')];
const page = create(async () => fixtures);
await page.load();
assert.deepEqual([page.stats('6.64-256').total,page.stats('6.64-256').inMachine,page.stats('6.64-256').currentFree],[42,1,41]);
assert.equal(page.stats('other').inMachine,3,'Separate specifications keep separate mounted quantities');
await page.load();
assert.equal(page.rows().length,5,'Refreshing replaces the ledger');
assert.equal(page.stats('6.64-256').total,42,'Different physical stock records remain additive');

fixtures=[row(1,11,0),row(2,11,0)];
await page.load();
assert.equal(page.stats('6.64-256').inMachine,0,'Explicit zero overrides stale ledger quantities');
fixtures=[{...row(1,11,undefined),in_machine_qty:2},{...row(2,11,undefined),in_machine_qty:3}];
await page.load();
assert.equal(page.stats('6.64-256').inMachine,5,'Legacy per-record quantities remain additive when the specification total is absent');
assert.equal(page.stats('absent').currentFree,0);

const formalPlan = {
  process:'织造', hardReserved:true, order:'ORDER-FORMAL', batchNo:'BATCH-FORMAL',
  ganttStartAt:'2026-11-17T08:00:00', ganttEndAt:'2026-11-17T16:00:00',
};
fixtures = [
  {...row(1,10,0,'STOCK-ONLY'), formal_reserved_qty:0},
  {...row(2,10,3,'LEDGER-MOUNTED'), formal_reserved_qty:0},
  {...row(3,10,2,'SERVER-RESERVED'), formal_reserved_qty:2},
  {...row(4,10,0,'LEGACY-FORMAL')},
  {...row(5,10,0,'STALE-PLAN'), formal_reserved_qty:0},
  {...row(6,10,0,'LEGACY-OUTSOURCE')},
  {...row(7,10,0,'LEGACY-TRIAL')},
];
page.plans.push(
  {...formalPlan, reed:'LEGACY-FORMAL'},
  {...formalPlan, reed:'STALE-PLAN'},
  {...formalPlan, reed:'LEGACY-OUTSOURCE', workshop:'外协'},
  {...formalPlan, reed:'LEGACY-TRIAL', hardReserved:false, taskStage:'trialScheduled'},
);
await page.load();
const forecast = page.elements.reedForecast;
assert.match(forecast.innerHTML,/SERVER-RESERVED/);
assert.match(forecast.innerHTML,/LEGACY-FORMAL[\s\S]*<b>ORDER-FORMAL<\/b><small>BATCH-FORMAL<\/small>/);
assert.match(forecast.innerHTML,/2026\/11\/17 06:00<\/span><span>2026\/11\/17 18:00/);
assert.match(forecast.innerHTML,/暂无任务时窗明细/);
assert.doesNotMatch(forecast.innerHTML,/STOCK-ONLY|LEDGER-MOUNTED|STALE-PLAN|LEGACY-OUTSOURCE|LEGACY-TRIAL/);
assert.match(page.elements.reedLedgerBody.innerHTML,/LEDGER-MOUNTED/,'The stock tab still shows ledger-mounted reeds');
fixtures = fixtures.filter(r=>r.specification!=='LEGACY-FORMAL' && r.specification!=='SERVER-RESERVED');
page.plans.splice(0);
await page.load();
assert.match(forecast.innerHTML,/暂无排产占用数据/);
assert.doesNotMatch(forecast.innerHTML,/STOCK-ONLY|LEDGER-MOUNTED/);

fixtures=[
  {...row(8,5,3,'2.35 / 4.15 / 3'),formal_reserved_qty:3},
  {...row(9,5,3,'2.35·4.15·3'),formal_reserved_qty:3},
];
page.plans.push({...formalPlan,reed:'2.35 · 4.15 · 3'});
await page.load();
const alias=page.stats('2.35 / 4.15 / 3');
assert.deepEqual([alias.total,alias.inMachine,alias.currentFree,alias.lockedCount],[10,3,7,1]);
assert.equal((forecast.innerHTML.match(/<article class="forecast-card reed-forecast-card"/g)||[]).length,1);
assert.match(forecast.innerHTML,/ORDER-FORMAL/);

const {ganttStartAt,ganttEndAt,...undatedPlan}=formalPlan;
page.plans.push(
  {...undatedPlan,reed:'2.35·4.15·3',batchNo:'DAY-ONLY',start:'2026-11-17'},
  {...undatedPlan,reed:'2.35·4.15·3',batchNo:'PENDING'},
  {...formalPlan,reed:'2.35·4.15·3',batchNo:'FOURTH-WINDOW'},
  {...formalPlan,reed:'2.35·4.15·3',batchNo:'FIFTH-WINDOW'},
);
await page.load();
const [preview,details]=forecast.innerHTML.split('<details');
assert.match(preview,/DAY-ONLY[\s\S]*>按日<[\s\S]*PENDING[\s\S]*>时窗待定</);
assert.doesNotMatch(preview,/FOURTH-WINDOW|FIFTH-WINDOW/);
assert.match(details,/其余 2 条占用明细[\s\S]*FOURTH-WINDOW[\s\S]*FIFTH-WINDOW/);

if(process.argv[2]){
  const evidence=JSON.parse(readFileSync(process.argv[2],'utf8'));
  fixtures=evidence.results.find(r=>r.path==='/xinlan/reeds').response.data;
  await page.load();
  const specs=[...new Set(fixtures.map(r=>r.specification))];
  const totals=specs.map(spec=>page.stats(spec));
  assert.equal(totals.reduce((n,r)=>n+r.total,0),661);
  assert.equal(totals.reduce((n,r)=>n+r.inMachine,0),11);
  assert.equal(page.stats('6.64-256').inMachine,1);
  assert.equal(page.stats('5.9-240').inMachine,2);
  console.log('Captured API replay PASS: 62 stock records preserved; inventory 661, mounted 11, free 650');
}
console.log('Reed stock and occupancy PASS: repeated totals, zero, formal reservations, legacy fallback and empty occupancy');
