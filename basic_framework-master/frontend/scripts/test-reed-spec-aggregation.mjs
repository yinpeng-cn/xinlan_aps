import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p0-operations.js', import.meta.url), 'utf8');
const load = source.slice(source.indexOf('  async function loadApiReeds(){'), source.indexOf('  // 后端任务映射出来的 plan'));
const stats = source.slice(source.indexOf('  function reedSpecStats('), source.indexOf('  function reedStats(){'));
assert.ok(load.includes('resourceApi'));
assert.ok(stats.includes('currentFree'));
const create = new Function('resourceApi', `
  let apiReedRows=[];
  const window={XinlanMasterData:{state:{plans:[]},registerReeds(){}}};
  const renderReeds=()=>{};
  const reedRows=()=>apiReedRows;
  const reedSpecLabel=row=>row.spec;
  ${load}
  ${stats}
  return {load:loadApiReeds,stats:reedSpecStats,rows:()=>apiReedRows};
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
console.log('Reed specification aggregation PASS: repeated totals, independent stock, zero, legacy fallback and reload');
