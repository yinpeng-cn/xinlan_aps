import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/process-data.js',import.meta.url),'utf8');
const rawVersion='OD-0141eaf13f767f3437571725',idkey='26a204d4-a99f-4d46-bcc6-3208558d0233';
const rows=[{id:1,route_code:'MW262000-XF70126CK',route_version:rawVersion,source_system:'ERP',source_version:idkey,
  product_code:'XF70126CK',effective_from:'2026-11-03',status:'ACTIVE',updated_time:'2026-11-03T10:41:32Z'},
  {id:2,route_code:'MANUAL-1',route_version:'V3',source_system:'FILE_IMPORT',source_version:'CSV-V1',schedule_version:'V3',production_batch_nos:['IMPORT-42']}];
const nodes=new Map();
const context={console,Date,Map,window:{},md:{registerProcessRoutes(value){context.mapped=value;}},
  localDate:v=>v||'',localStamp:v=>v||'',authFetch:async url=>({ok:true,json:async()=>({data:url.includes('/operations')?[]:rows})}),
  $:id=>{if(!nodes.has(id))nodes.set(id,{innerHTML:'',textContent:'',classList:{add(){}}});return nodes.get(id);},
  esc:v=>String(v??'').replaceAll('<','&lt;'),ensureMetadata(){},filteredRows:()=>context.mapped,pager:{slice:r=>r},
  validateRoute:()=>({ok:true}),stepFlow:()=>'',statusTag:()=>'',validationTag:()=>''};
vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('  function routeVersionText('),source.indexOf('  function stepFlow(')),context);
vm.runInContext(source.slice(source.indexOf('  async function loadProcessRoutesFromBackend('),source.indexOf('  function installBackendImportBridge(')),context);
vm.runInContext(source.slice(source.indexOf('  function render(){'),source.indexOf('  function closeDrawer(')),context);
await context.loadProcessRoutesFromBackend();
assert.equal(context.mapped[0].version,rawVersion,'identity remains unchanged for scheduling/import/export');
assert.equal(context.mapped[0].sourceVersion,idkey);
assert.equal(context.mapped[0].syncBatch,'','source IDKEY must never be presented as synchronization batch');
assert.equal(context.mapped[1].syncBatch,'IMPORT-42');
context.render();
const table=nodes.get('processBody').innerHTML;
assert.match(table,/— · 2026-11-03/);assert.match(table,/V3/);assert.match(table,/IMPORT-42/);
assert(!table.includes(idkey)&&!table.includes(rawVersion));
context.openDrawer(context.mapped[0]);
assert(nodes.get('processDrawerBody').innerHTML.includes(idkey));
assert(nodes.get('processDrawerBody').innerHTML.includes(rawVersion));
assert.match(nodes.get('processDrawerBody').innerHTML,/来源明细标识（IDKEY）/);
console.log('PASS: internal identity kept in details, readable list version, real batches only, business versions unchanged');
