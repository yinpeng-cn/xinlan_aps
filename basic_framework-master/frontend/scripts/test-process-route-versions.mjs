import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const root=new URL('../public/xinlan-v3.3.21/assets/js/',import.meta.url);
const master=readFileSync(new URL('master-data.js',root),'utf8');
const source=readFileSync(new URL('process-data.js',root),'utf8');
const fixture=JSON.parse(readFileSync(new URL('../../../outputs/process_route_versions_20261105/real-route-fixture.json',import.meta.url),'utf8'));
const elements=new Map();
const context={EventTarget,CustomEvent,console,Map,Date,window:{dispatchEvent(){}},
  localDate:v=>String(v||'').slice(0,10),localStamp:v=>v||'',
  $:id=>{if(!elements.has(id))elements.set(id,{innerHTML:'',classList:{add(){}}});return elements.get(id)},
  esc:v=>String(v??'').replaceAll('"','&quot;'),ensureMetadata(){},
  validateRoute:()=>({ok:true,issues:[]}),stepFlow:()=>'',
  pager:{slice:rows=>rows}};
vm.createContext(context);vm.runInContext(master,context);
context.md=context.window.XinlanMasterData;
vm.runInContext(source.slice(source.indexOf('  function productionRoutes('),source.indexOf('  const pager=')),context);
context.filteredRows=()=>context.productionRoutes();
vm.runInContext(source.slice(source.indexOf('  function routeVersionText('),source.indexOf('  function stepFlow(')),context);
vm.runInContext(source.slice(source.indexOf('  function statusTag('),source.indexOf('  function filteredRows(')),context);
vm.runInContext(source.slice(source.indexOf('  async function loadProcessRoutesFromBackend('),source.indexOf('  function installBackendImportBridge(')),context);
vm.runInContext(source.slice(source.indexOf('  function render(){'),source.indexOf('  function closeDrawer(')),context);
for(const rows of [fixture.routes,[...fixture.routes].reverse()]){
  context.authFetch=async url=>({ok:true,json:async()=>({data:url.includes('/operations')?fixture.operations:rows})});
  await context.loadProcessRoutesFromBackend();
  assert.equal(context.md.state.processRoutes.length,4,'all database versions survive registration');
  for(const [current,old] of [[805,691],[806,693]]){
    const active=context.md.state.processRoutes.find(r=>r.routeDbId===current);
    const historical=context.md.state.processRoutes.find(r=>r.routeDbId===old);
    assert.equal(active.active,true);assert.equal(historical.active,false);
    assert.match(context.statusTag(active),/生效/);assert.match(context.statusTag(historical),/已停用/);
    assert.notEqual(context.routeRowKey(active),context.routeRowKey(historical));
    assert.equal(context.md.state.processRoutes.find(r=>context.routeRowKey(r)===`db:${current}`).routeDbId,current);
  }
  context.render();
  const html=elements.get('processBody').innerHTML;
  for(const id of [805,806])assert.ok(html.includes(`data-process-view="db:${id}"`));
  for(const id of [691,693])assert.ok(!html.includes(`data-process-view="db:${id}"`));
  assert.equal(context.productionRoutes().length,2);
  context.md.registerProcessRoutes(context.md.state.processRoutes);
  assert.equal(context.md.state.processRoutes.length,4,'normalization does not collapse versions');
}
context.md.registerProcessRoutes([{id:'FILE',version:'V1'},{id:'FILE',version:'V2'}]);
assert.equal(context.md.state.processRoutes.length,2,'file routes retain separate versions');
console.log('PASS: real MW262000/MW262007 versions survive both API orders, statuses and drawer identities stay separate, file versions preserved');

context.md.registerProcessRoutes([
 {id:'R',productCode:'P',routeDbId:1,sourceSystem:'ERP',sourceVersion:'detail-a',active:true},
 {id:'R',productCode:'P',routeDbId:2,sourceSystem:'ERP',sourceVersion:'detail-b',active:false},
 {id:'R',productCode:'P',routeDbId:3,sourceSystem:'ERP',sourceVersion:'',active:false},
 {id:'R',productCode:'Q',routeDbId:4,sourceSystem:'ERP',sourceVersion:'',active:false},
 {id:'R',productCode:'P',routeDbId:5,sourceSystem:'FILE_IMPORT',sourceVersion:'',active:true}]);
assert.deepEqual(Array.from(context.productionRoutes(),r=>r.routeDbId),[1,2,4,5]);
console.log('PASS: superseded ERP legacy rows hidden only in current view; distinct source details, closed routes, other products and imported routes stay visible');
