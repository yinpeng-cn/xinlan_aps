import assert from 'node:assert/strict';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
const base=new URL('../public/xinlan-v3.3.21/',import.meta.url);
const index=readFileSync(new URL('index.html',base),'utf8');
const template=index.split('<template id="yarn-purchaseTemplate">')[1].split('</template>')[0];
const css=['yarn-inventory.css','purchase-plan.css'].map(n=>readFileSync(new URL('assets/css/'+n,base),'utf8')).join('\n');
const script=readFileSync(new URL('assets/js/yarn-purchase-shared.js',base),'utf8');
const pagerScript=readFileSync(new URL('assets/js/xinlan-pager.js',base),'utf8');
const dir=new URL('../../../tmp/yarn_inventory_20261102/',import.meta.url);mkdirSync(dir,{recursive:true});
const setup=`
const host=document.getElementById('host'),root=host.attachShadow({mode:'open'});host.dataset.initialMode='inventory';
root.appendChild(document.getElementById('template').content.cloneNode(true));
window.XinlanModuleRegistry={getHost:()=>host};window.XinlanMasterData={registerMaterials(){},registerTransits(){}};
window.calls=[];window.pageErrors=[];window.downloads=[];window.failRefresh=false;window.failPolicy=false;
window.addEventListener('error',e=>window.pageErrors.push(e.message));
HTMLAnchorElement.prototype.click=function(){window.downloads.push(this.download)};
const d=new Date();d.setHours(0,0,0,0);const day=n=>{const v=new Date(d);v.setDate(v.getDate()+n);return [v.getFullYear(),String(v.getMonth()+1).padStart(2,'0'),String(v.getDate()).padStart(2,'0')].join('-')};
const material=(code,supplier,stock,safety,qty,offset=0)=>({material_id:1,code,name:'原纱',spec:'32S',type:code.startsWith('01')?'warp':'weft',supplier,stock:String(stock),leftover:'0',safety:String(safety),daily:'5',lead:7,history:[],orders:qty?[{orderNo:'ORDER-'+code,product:'成品',qty:String(qty),plannedUseDate:day(offset),planConfirmed:true,phase:'confirmed',status:'正式排产'}]:[]});
const materials=[material('010TEST','大华',100,10,150),material('010NULL',null,500,600,20),material('020TEST','天虹',1000,0,20,20),...Array.from({length:22},(_,i)=>material('030'+i,'天虹',100,0,0))];
const leftovers=[{id:1,no:'RETURN-REAL',code:'010TEST',qty:20,available:20,result:'合格',order:'ORDER-A',snapshotAt:day(0)},
{id:2,no:'RETURN-PENDING',code:'010TEST',qty:10,available:0,result:'待检',order:'ORDER-B',snapshotAt:null},
{id:3,no:'RETURN-FAILED',code:'020TEST',qty:5,available:0,result:'不合格',order:'ORDER-C',snapshotAt:day(0)}];
window.fetch=async(url,options={})=>{
window.calls.push({url,options});
if(url.endsWith('/sync/inventory')&&window.failRefresh)return {ok:false,status:500,json:async()=>({msg:'数据库读取失败'})};
let data;if(url.includes('/param/list'))data={items:[]};
else if(url.endsWith('/dashboard'))data={materials,transits:[{id:1,po:'UNCONFIRMED',code:'010TEST',qty:99999,received:0,eta:day(0),status:'shipping',arrivalConfirmed:false}],leftovers,purchasePlans:[]};
else if(url.endsWith('/sync/inventory'))data={status:'SUCCESS'};
else if(url.endsWith('/sync/leftovers'))data={status:'SUCCESS'};
else if(url.endsWith('/policy')){if(window.failPolicy)return {ok:false,status:409,json:async()=>({msg:'安全库存参数已变化，请刷新后调整'})};const body=JSON.parse(options.body);Object.assign(materials[0],{safety:body.safety_stock,lead:body.purchase_lead_days,safetyOverride:body.safety_stock,policyVersion:1});data={};}
else throw Error('Unexpected API '+url);
return {ok:true,json:async()=>({data})};
};
`;
const verify=`
(async()=>{const wait=()=>new Promise(r=>setTimeout(r,50)),el=id=>root.getElementById(id),check=(v,m)=>{if(!v)throw Error(m)},change=(id,v)=>{el(id).value=v;el(id).dispatchEvent(new Event(id==='searchInput'?'input':'change'))};
try{
await wait();await wait();
check(el('inventoryBody').rows.length===20&&el('visibleCount').textContent.includes('25'),'initial page/count');
check(el('inventoryBody').rows[0].cells[4].textContent==='大华','supplier not rendered');
check(el('inventoryBody').rows[1].cells[4].textContent==='未维护','missing supplier rendered as null');
check(el('inventoryBody').rows[0].cells[12].textContent==='紧缺','shortage calculation');
check(el('inventoryBody').rows[1].cells[12].textContent==='紧张','safety warning calculation');
check(el('inventoryBody').rows[0].cells[8].textContent.includes('0 kg'),'numeric quantities/available stock');
el('inventoryPagination').querySelector('[data-page="2"]').click();check(el('inventoryBody').rows.length===5,'pagination');
change('searchInput','大华');check(el('inventoryBody').rows.length===1&&el('inventoryBody').textContent.includes('010TEST'),'supplier search/page reset');
el('searchInputClear').click();change('supplierFilter','天虹');check(!el('inventoryBody').textContent.includes('大华'),'supplier filter');
el('resetBtn').click();change('typeFilter','weft');check(el('inventoryBody').rows[0].cells[1].textContent==='020TEST','usage filter');
el('resetBtn').click();change('statusFilter','tight');check(el('inventoryBody').rows.length===1&&el('inventoryBody').textContent.includes('010NULL'),'status filter');
el('resetBtn').click();el('onlyRiskBtn').click();check(el('inventoryBody').rows.length===1&&el('inventoryBody').textContent.includes('010TEST'),'risk filter');
el('resetBtn').click();change('horizonFilter','30');check(el('reservedHeader').textContent==='30天排产预占','horizon header');
change('searchInput','020TEST');check(el('inventoryBody').rows[0].cells[7].textContent==='20','30 day demand');
change('horizonFilter','7');check(el('reservedHeader').textContent==='7天排产预占'&&el('inventoryBody').rows[0].cells[7].textContent==='0','7 day demand boundary');
change('horizonFilter','14');check(el('reservedHeader').textContent==='14天排产预占'&&el('inventoryBody').rows[0].cells[7].textContent==='0','14 day demand boundary');
el('resetBtn').click();el('inventoryBody').querySelector('[data-action="detail"]').click();
check(el('drawerMask').classList.contains('open')&&el('drawerBody').textContent.includes('大华'),'supplier in detail');
check(el('drawerBody').textContent.includes('ORDER-010TEST')&&el('drawerBody').textContent.includes('初始可用库存 100 kg'),'demand detail/calculation evidence');
el('drawerClose').click();el('calcBtn').click();check(el('toast').textContent==='库存预警已重新测算','recalculation');
check(!el('saveRulesBtn')&&!root.querySelector('[data-pane="rules"]'),'duplicate unsaved rules editor remains');
el('inventoryBody').querySelector('[data-action="adjust"]').click();el('modalConfirm').click();await wait();
check(!window.calls.some(c=>c.url.endsWith('/policy')),'blank reason was accepted');
el('modalSafety').value='12.5';el('modalLead').value='9';el('modalReason').value='人工确认';el('modalConfirm').click();el('modalConfirm').click();await wait();await wait();
check(window.calls.filter(c=>c.url.endsWith('/policy')).length===1,'double policy submission');
check(el('inventoryBody').rows[0].cells[6].textContent==='12.5 kg','saved safety did not reload');
el('inventoryBody').querySelector('[data-action="adjust"]').click();check(el('modalSafety').value==='12.5'&&el('modalLead').value==='9','adjustment not preserved');
window.failPolicy=true;el('modalReason').value='冲突检查';el('modalConfirm').click();await wait();check(el('toast').textContent.includes('参数已变化'),'version conflict hidden');el('modalCancel').click();
el('exportBtn').click();check(window.downloads.includes('纱线安全库存预警.csv'),'export');
window.XinlanYarnPurchase.setMode('leftover');check(el('leftoverBody').rows.length===3,'return lots missing');
check(el('leftoverSyncBtn').textContent==='刷新数据','PG refresh mislabeled as ERP synchronization');
check(el('leftoverBody').rows[1].cells[5].querySelector('.tight')&&el('leftoverBody').rows[1].cells[7].textContent==='—','pending result or missing date fabricated');
check(el('leftoverBody').rows[2].cells[5].querySelector('.shortage'),'unqualified result shown green');
el('leftoverSearch').value='ORDER-B';el('leftoverSearch').dispatchEvent(new Event('input'));check(el('leftoverBody').rows.length===1&&el('leftoverBody').textContent.includes('RETURN-PENDING'),'source-order search');
el('leftoverSearchClear').click();el('leftoverSyncBtn').click();await wait();await wait();check(window.calls.some(c=>c.url.endsWith('/sync/leftovers')),'leftover refresh');
window.XinlanYarnPurchase.setMode('inventory');
el('syncBtn').click();await wait();await wait();check(window.calls.some(c=>c.url.endsWith('/sync/inventory')),'refresh');
check(!window.calls.some(c=>c.url.includes('incremental-sync')||c.url.includes('aps-migrate')),'ERP synchronization unexpectedly triggered');
window.failRefresh=true;el('syncBtn').click();await wait();check(el('toast').textContent.includes('数据刷新失败'),'failed refresh presented as success');
check(window.pageErrors.length===0,window.pageErrors.join(';'));
document.getElementById('result').textContent='PASS';
}catch(e){document.getElementById('result').textContent='FAIL: '+e.message;}
})();`;
const fixture=new URL('page.html',dir);
writeFileSync(fixture,'<meta charset="utf-8"><pre id="result">RUNNING</pre><div id="host"></div><template id="template"><style>'+css+'</style>'+template+'</template><script>'+pagerScript+'</script><script>'+setup+'</script><script>'+script+'</script><script>'+verify+'</script>');
const result=spawnSync('C:/Program Files/Google/Chrome/Application/chrome.exe',['--headless','--disable-gpu','--no-first-run','--no-default-browser-check','--window-size=1900,1000','--screenshot='+fileURLToPath(new URL('page.png',dir)),'--user-data-dir='+fileURLToPath(new URL('chrome-'+Date.now(),dir)),'--virtual-time-budget=6000','--dump-dom',fixture.href],{encoding:'utf8',timeout:25000,maxBuffer:6*1024*1024});
assert.equal(result.status,0,result.stderr);writeFileSync(new URL('result.html',dir),result.stdout);
assert.equal(result.stdout.match(/<pre id="result">([^<]*)<\/pre>/)?.[1],'PASS');
console.log('PASS: supplier and missing values, search, filters, pagination, 30-day demand, risks, details/evidence, recalculation, export, PG refresh and failure handling');
