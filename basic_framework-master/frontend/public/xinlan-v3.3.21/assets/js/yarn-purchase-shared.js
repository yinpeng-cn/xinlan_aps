(function(){
  "use strict";
  const host = window.XinlanModuleRegistry && window.XinlanModuleRegistry.getHost("yarn-purchase");
  const root = host && host.shadowRoot;
  if(!root) return;
  const nativeDocument = window.document;
  const document = {
    getElementById: id => root.getElementById(id),
    querySelector: selector => root.querySelector(selector),
    querySelectorAll: selector => root.querySelectorAll(selector),
    addEventListener: (...args) => root.addEventListener(...args),
    createElement: (...args) => nativeDocument.createElement(...args),
    createTextNode: (...args) => nativeDocument.createTextNode(...args)
  };

(function(){
const $=id=>document.getElementById(id), fmt=n=>Number(n||0).toLocaleString('zh-CN',{maximumFractionDigits:1});
function escapeHtml(value){return String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));}
function currentOperatorLabel(){const el=nativeDocument.getElementById('currentUserName');return String(el?.textContent||'').trim()}
const typeText={warp:'经纱',weft:'纬纱',both:'经纬通用'},statusText={shortage:'紧缺',tight:'紧张',sufficient:'充足'},transitText={shipping:'采购待到',delayed:'采购延期',received:'已到货'};
// 纱线/在途演示数据已移除：列表数据全部来自后端 /xinlan/yarn/dashboard。
const materials=[];
const transits=[];
window.XinlanMasterData?.registerMaterials(materials);
window.XinlanMasterData?.registerTransits(transits);
// 供应商候选仅来自后端数据（当前纱线/在途/采购计划），不再内置演示供应商池。
function knownSuppliers(){if(!knownSuppliersCache)knownSuppliersCache=[...new Set([...materials.map(m=>m.supplier),...purchasePlans.map(p=>p.supplier)].filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'zh-CN'));return knownSuppliersCache}
function supplierOptionsHtml(m){const current=m.supplier||'';return [current,...knownSuppliers().filter(s=>s!==current)].filter(Boolean).map(s=>`<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join('')}
function bindSupplierSelectTitle(root=document){
root.querySelectorAll('.purchase-supplier-select,#modalSupplier').forEach(select=>{
const sync=()=>{select.title=select.options[select.selectedIndex]?.text||''};
sync();select.addEventListener('change',sync);
});
}
const leftovers=[];
let onlyRisk=false,currentMaterial=null,modalAction='',inventoryPage=1,inventoryPageSize=20;
let purchasePlans=[],pcOnlyUrgent=false;
// 采购待到 / 筒脚料 / 采购计划三张表复用共用翻页控件，样式与库存预警页保持一致。
const transitPager=window.XinlanPager?.create({bar:()=>$('transitPagination'),counter:()=>$('transitCount'),unit:'条',onChange:()=>renderTransits()})||{slice:rows=>rows,reset(){}};
const leftoverPager=window.XinlanPager?.create({bar:()=>$('leftoverPagination'),counter:()=>$('leftoverCount'),unit:'条',onChange:()=>renderLeftovers()})||{slice:rows=>rows,reset(){}};
const pcPager=window.XinlanPager?.create({bar:()=>$('pcPagination'),counter:()=>$('pcVisibleCount'),unit:'条',onChange:()=>renderPurchasePlans()})||{slice:rows=>rows,reset(){}};
const purchasePlanUpdating=new Set();
let purchasePlansLoadedFromBackend=false,yarnBackendLoading=false;
const DAY_MS=24*60*60*1000;
const todayStart=()=>{const d=new Date();d.setHours(0,0,0,0);return d};
const addDays=(base,n)=>{const d=new Date(base);d.setDate(d.getDate()+n);return d};
const dateText=(offset,long=false)=>{const d=addDays(todayStart(),offset);return long?`${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`:`${d.getMonth()+1}/${d.getDate()}`};
const isoDate=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const parseDateOnly=value=>{const [y,m,d]=String(value||'').split('-').map(Number);return new Date(y,m-1,d)};
const daySerial=d=>Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/DAY_MS;
// 采购待到/采购计划按物料建索引，并把「距今天数」在数据装载时算一次。
// 原实现是「每个物料 × 每行采购/待到」逐行 parseDateOnly，物料与采购行一多，
// 一次渲染要解析上百万次日期，主线程被卡住几十秒（2026-09-29 首屏白屏排查）。
let transitsByCode=new Map(),plansByCode=new Map(),knownSuppliersCache=null;
function dayOffsetOf(value){const d=parseDateOnly(value);return Math.floor(daySerial(d)-daySerial(todayStart()))}
function reindexYarnRefs(){
knownSuppliersCache=null;
transitsByCode=new Map();
transits.forEach(t=>{t.dayOffset=dayOffsetOf(t.latestDate||t.deadlineDate||t.eta);const list=transitsByCode.get(t.code);if(list)list.push(t);else transitsByCode.set(t.code,[t])});
plansByCode=new Map();
purchasePlans.forEach(p=>{p.etaOffset=dayOffsetOf(p.latestDate||p.expectedDate||p.etaDate);p.latestOffset=dayOffsetOf(p.latestDate);const list=plansByCode.get(p.code);if(list)list.push(p);else plansByCode.set(p.code,[p])});
}
const transitsOfCode=code=>transitsByCode.get(code)||[];
const plansOfCode=code=>plansByCode.get(code)||[];
function readYarnToken(storage){
const raw=storage.getItem('access_token');
if(!raw)return '';
try{
const parsed=JSON.parse(raw);
if(typeof parsed==='string')return parsed;
return parsed?.access_token||'';
}catch(_){return raw}
}
function yarnToken(){return readYarnToken(localStorage)||readYarnToken(sessionStorage)}
async function yarnApi(path,options={}){
const response=await fetch(`/api/v1/xinlan/yarn${path}`,{
...options,
credentials:'include',
headers:{
...(options.body?{'Content-Type':'application/json'}:{}),
...(yarnToken()?{Authorization:`Bearer ${yarnToken()}`}:{}) ,
...(options.headers||{})
}
});
const result=await response.json().catch(()=>({}));
if(!response.ok)throw new Error(result.detail||result.msg||`HTTP ${response.status}`);
return result.data;
}
function applyBackendYarnData(data){
// 后端返回字段已经按原页面格式整理，这里只替换数组，不改页面结构。
if(Array.isArray(data?.materials)){
// PostgreSQL NUMERIC 通常会以字符串进入 JSON。先在接口边界统一转成数字，
// 避免后面的“库存 + 筒脚料”变成字符串拼接，例如 2180 + "45" = 218045。
const numericFields=['stock','frozen','bad','customer','reserved','demand7','demand14','demand30','safety','daily','leftover','lead'];
const normalizedMaterials=data.materials.map(material=>{
const normalized={...material};
numericFields.forEach(field=>{normalized[field]=Number(normalized[field]??0)});
normalized.history=Array.isArray(normalized.history)?normalized.history.map(value=>Number(value??0)):[];
normalized.orders=Array.isArray(normalized.orders)?normalized.orders.map(order=>{
if(Array.isArray(order))return [order[0],order[1],order[2],Number(order[3]??0),order[4]];
return {...order,qty:Number(order?.qty??0)};
}):[];
// orders 来自后端时只代表已确认正式排产预占；保留独立快照，避免后面的
// 7/14/30 天预测任务生成器把正式预占覆盖掉。
normalized.formalOrders=[...normalized.orders];
return normalized;
});
materials.splice(0,materials.length,...normalizedMaterials);
window.XinlanMasterData?.registerMaterials(materials);
}
if(Array.isArray(data?.transits)){
const normalizedTransits=data.transits.map(transit=>({
...transit,
qty:Number(transit.qty??0),
received:Number(transit.received??0)
}));
transits.splice(0,transits.length,...normalizedTransits);
window.XinlanMasterData?.registerTransits(transits);
}
if(Array.isArray(data?.leftovers)){
leftovers.splice(0,leftovers.length,...data.leftovers.map(leftover=>({
...leftover,
qty:Number(leftover.qty??0),
available:Number(leftover.available??0)
})));
}
if(Array.isArray(data?.purchasePlans)){
purchasePlans=data.purchasePlans.map(plan=>({
...plan,
 demand:Number(plan.demand??0),
 gap:Number(plan.gap??0),
 qty:Number(plan.qty??0),
 received:Number(plan.received??0),
 unitPrice:Number(plan.unitPrice??0),
 amount:Number(plan.amount??0)
}));
purchasePlansLoadedFromBackend=true;
}
reindexYarnRefs();
syncSupplierFilterOptions();
}
function clearYarnViewData(){
materials.splice(0,materials.length);
transits.splice(0,transits.length);
leftovers.splice(0,leftovers.length);
purchasePlans=[];
purchasePlansLoadedFromBackend=true;
window.XinlanMasterData?.registerMaterials?.(materials);
window.XinlanMasterData?.registerTransits?.(transits);
reindexYarnRefs();
syncSupplierFilterOptions();
}
async function loadYarnFromBackend(showSuccess=false){
if(yarnBackendLoading)return;
yarnBackendLoading=true;
try{
const data=await yarnApi('/dashboard');
applyBackendYarnData(data);
renderPurchasePage();renderInventory();renderForecast();renderTransits();renderLeftovers();
if(showSuccess)toast(`纱线数据已加载：${materials.length} 条库存，${purchasePlans.length} 条采购计划`);
}catch(error){
console.error('纱线管理数据加载失败',error);
clearYarnViewData();
renderPurchasePage();renderInventory();renderForecast();renderTransits();renderLeftovers();
toast(`纱线数据加载失败：${error.message||'请检查服务连接'}`,'error');
}finally{yarnBackendLoading=false}
}
async function syncYarnScope(scope,message){
try{
await yarnApi(`/sync/${scope}`,{method:'POST'});
await loadYarnFromBackend(false);
toast(message||'纱线数据已从后端刷新');
}catch(error){
console.error('纱线数据同步失败',error);
toast(`纱线数据同步失败：${error.message||'请检查服务连接'}`,'error');
}
}
function purchasePlanPayload(plan){
const material=materials.find(m=>m.code===plan.code)||{};
return {
plan_no:plan.planNo,
material_code:plan.code,
demand:Number(plan.demand||demandOf(material,currentHorizon())||0),
available_qty:Number(availableOf(material,currentHorizon())||0),
shortage_qty:Number(plan.gap||gapOf(material,currentHorizon())||0),
suggested_purchase_qty:Number(plan.qty||0),
required_at:`${String(plan.latestDate||isoDate(todayStart())).slice(0,10)}T00:00:00Z`,
status:plan.status||'draft',
source:plan.source||'库存缺口'
};
}
async function savePurchasePlanToBackend(plan){
if(!plan?.code||!Number(plan.qty||0))return;
try{
await yarnApi('/purchase-plans',{method:'POST',body:JSON.stringify(purchasePlanPayload(plan))});
}catch(error){
console.error('采购计划保存失败',error);
toast(`采购计划保存失败：${error.message||'请检查接口'}`,'error');
}
}
async function updatePurchasePlanToBackend(plan){
if(!plan?.planNo)return false;
try{
await yarnApi(`/purchase-plans/${encodeURIComponent(plan.planNo)}`,{
method:'PUT',
body:JSON.stringify({
status:plan.status,
suggested_purchase_qty:Number(plan.qty||0),
shortage_qty:Number(plan.gap||0),
received_qty:Number(plan.received||0),
required_at:`${String(plan.latestDate||isoDate(todayStart())).slice(0,10)}T00:00:00Z`
})
});
return true;
}catch(error){
console.error('采购计划修改失败',error);
toast(`采购计划修改失败：${error.message||'请检查接口'}`,'error');
// 后端拒绝时重新加载，撤销前端内存中的乐观修改。
await loadYarnFromBackend(false);
return false;
}
}
async function receivePurchasePlanToBackend(planNo,quantity){
try{
return await yarnApi(`/purchase-plans/${encodeURIComponent(planNo)}/receipts`,{
method:'POST',
body:JSON.stringify({quantity,warehouse_code:'YARN-RECEIVING',location_code:'RECEIVING-01'})
});
}catch(error){
console.error('采购到货入库失败',error);
toast(`确认到货失败：${error.message||'请检查接口'}`,'error');
return null;
}
}
function splitReserved(total,count){
const ratios=[0.19,0.23,0.17,0.21,0.12,0.08];
const picked=ratios.slice(0,count),sum=picked.reduce((a,b)=>a+b,0);
let used=0;
return picked.map((r,i)=>{if(i===count-1)return Math.max(0,total-used);const qty=Math.max(10,Math.round(total*r/sum/10)*10);used+=qty;return qty});
}
function normalizeScheduleTasks(){
function makeTaskChunks(total,count){
total=Math.max(0,Math.round(Number(total||0)));
count=Math.max(1,Math.min(count,total?count:1));
const base=Math.floor(total/count/10)*10;
const chunks=Array.from({length:count},()=>base);
let used=chunks.reduce((a,b)=>a+b,0);
for(let i=0;used<total;i=(i+1)%count){chunks[i]+=Math.min(10,total-used);used=chunks.reduce((a,b)=>a+b,0)}
return chunks;
}
function buildGroup(total,startOffset,endOffset,materialIndex,raw,groupName){
total=Math.max(0,Number(total||0));
if(!total)return [];
const span=Math.max(1,endOffset-startOffset+1);
const count=Math.min(span,Math.max(1,Math.ceil(total/520)));
const chunks=makeTaskChunks(total,count);
return chunks.map((qty,index)=>{
const base=raw[index%Math.max(raw.length,1)]||[];
const offset=startOffset+Math.floor(index*span/count);
const use=base[2]||typeText[materials[materialIndex].type]||'生产用纱';
const status=offset<=2?'已上机':offset<=10?'已锁定':'计划排产';
const originalNo=base[0];
const generatedNo=`XL${String(todayStart().getFullYear()).slice(2)}${String(todayStart().getMonth()+1).padStart(2,'0')}${String(todayStart().getDate()).padStart(2,'0')}${String(materialIndex+1).padStart(2,'0')}${String(startOffset+index+1).padStart(2,'0')}`;
return {orderNo:originalNo&&index<raw.length?originalNo:generatedNo,product:base[1]||materials[materialIndex].name,use,qty,status,plannedUseDate:isoDate(addDays(todayStart(),offset)),groupName};
});
}
materials.forEach((m,materialIndex)=>{
const raw=Array.isArray(m.formalOrders)?m.formalOrders:[];
const d7=Number(m.demand7||Math.round(m.daily*7));
const d14=Number(m.demand14||Math.round(m.daily*14));
const d30=Number(m.demand30||Math.round(m.daily*30));
const tasks=[
...buildGroup(d7,0,6,materialIndex,raw,'7天毛需求'),
...buildGroup(Math.max(0,d14-d7),7,13,materialIndex,raw,'8-14天追加需求'),
...buildGroup(Math.max(0,d30-d14),14,29,materialIndex,raw,'15-30天追加需求')
];
m.orders=tasks;
m.reserved=d30;
});
}
normalizeScheduleTasks();
function daysUntilEta(t){const eta=parseDateOnly(t.eta);const today=todayStart();return Math.floor(daySerial(eta)-daySerial(today))}
function transitDateText(t,long=true){const d=parseDateOnly(t.eta);return long?`${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`:`${d.getMonth()+1}/${d.getDate()}`}
function transitDeadlineDaysTo(t){const d=parseDateOnly(t.latestDate||t.deadlineDate||t.eta);return Math.floor(daySerial(d)-daySerial(todayStart()))}
function effectiveTransitsOf(m,h){return transitsOfCode(m.code).filter(t=>t.status==='shipping'&&t.dayOffset>=0&&t.dayOffset<h&&Math.max(0,Number(t.qty||0)-Number(t.received||0))>0)}
function nearestTransitDaysOf(m,h){const list=effectiveTransitsOf(m,h);return list.length?Math.min(...list.map(t=>t.dayOffset)):null}
function toast(msg,type=''){const el=$('toast');el.textContent=msg;el.className=`toast ${type} show`;clearTimeout(el._t);el._t=setTimeout(()=>el.classList.remove('show'),2200)}
function qualifiedOf(m){return Math.max(0,Number(m.stock||0)-Number(m.frozen||0)-Number(m.bad||0)-Number(m.customer||0))}
// 协议 §14.1 的「初始可用库存」＝账面合格现货＋筒脚料。排产预占只在「可用库存」这一列扣一次；
// 逐日推演和缺口公式必须从未扣预占的量起算，否则同一笔毛需求会被减两遍。
function initialStockOf(m){return Math.max(0,qualifiedOf(m))+Math.max(0,Number(m.leftover||0))}
function taskOffsetOf(task){if(task.dayOffset===undefined)task.dayOffset=dayOffsetOf(task.plannedUseDate);return task.dayOffset}
function horizonOrderItems(m,h){
// 只有已确认正式排产形成的 formalOrders 才能占用现货；试排和采购需求单独展示，
// 不进入“排产预占”也不从现货可用量扣除。
return (m.formalOrders||[]).filter(task=>task&&task.phase!=='cancelled').map(task=>({task,offset:taskOffsetOf(task)})).filter(item=>item.offset>=0&&item.offset<h);
}
function horizonOrdersOf(m,h){return horizonOrderItems(m,h).sort((a,b)=>a.offset-b.offset||String(a.task.orderNo||'').localeCompare(String(b.task.orderNo||'')))}
function reservedOf(m,h=currentHorizon()){return horizonOrderItems(m,Number(h)||7).reduce((sum,item)=>sum+Number(item.task.qty||0),0)}
function availableOf(m,h=currentHorizon()){return Math.max(0,qualifiedOf(m)+Number(m.leftover||0)-reservedOf(m,h))}
function forecastOrderItems(m,h){return (m.orders||[]).filter(task=>task&&task.phase!=='cancelled').map(task=>({task,offset:taskOffsetOf(task)})).filter(item=>item.offset>=0&&item.offset<h)}
function availableDaysOf(m,h=currentHorizon()){
h=Number(h)||7;
const ds=dailySeries(m,h),as=arrivals(m,h);
let stock=initialStockOf(m);
for(let i=0;i<h;i++){
stock+=as[i];
const demand=Number(ds[i]||0);
if(demand<=0)continue;
if(stock<demand)return i+Math.max(0,stock)/demand;
stock-=demand;
}
const avg=demandOf(m,h)/h;
return avg>0?h+Math.max(0,stock)/avg:999;
}
// 紧缺/紧张/充足已改为协议 §14.1 的逐日预计库存判定，旧的固定天数阈值（7 / 4-6 / ≤3）按 §3 删除。
// 这里只保留「充足线」作为逐日推演的最小窗口长度，避免 7 天窗口把撑得更久的物料压成同一档。
const YARN_SAFETY_DAYS={sufficient:7};
let purchaseInboundUsable=true;
async function loadYarnSafetyDays(){
try{
const headers={},token=yarnToken();if(token)headers.Authorization=`Bearer ${token}`;
const response=await fetch('/api/v1/system/param/list?page_no=1&page_size=100',{headers,credentials:'include'});
if(!response.ok)return;
const body=await response.json();
const row=((body.data||{}).items||[]).find(item=>item.config_key==='xinlan_operational_rules');
if(!row||!row.config_value)return;
const rawRules=JSON.parse(row.config_value)||{},published=rawRules.published&&typeof rawRules.published==='object'?rawRules.published:rawRules;
const resource=published.resource||{};
const num=Number(resource.yarn_sufficient_days);
if(Number.isFinite(num)&&num>=0)YARN_SAFETY_DAYS.sufficient=num;
purchaseInboundUsable=resource.purchase_inbound_usable!==false&&String(resource.purchase_inbound_usable).toLowerCase()!=='false'&&String(resource.purchase_inbound_usable)!=='0';
}catch(error){console.warn('纱线推演窗口读取失败，按默认 7 天',error)}
}
// 协议 §14.1：逐日预计库存任一日 <0 → 紧缺；未断料但曾跌破安全库存 → 紧张；全程不低于安全库存 → 充足。
// 推演窗口至少取到「充足线」那么长，否则 7 天窗口会把撑得更久的物料压成同一档。
function statusOf(m,h=currentHorizon()){
const risk=riskOf(m,Math.max(Number(h)||7,YARN_SAFETY_DAYS.sufficient));
if(risk.firstShort!==null)return 'shortage';
if(risk.firstSafety!==null)return 'tight';
return 'sufficient';
}
function demandOf(m,h){return forecastOrderItems(m,Number(h)||currentHorizon()).reduce((sum,item)=>sum+Number(item.task.qty||0),0)}
function effectiveTransitOf(m,h){return purchaseInboundUsable?effectiveTransitsOf(m,h).reduce((s,t)=>s+Math.max(0,Number(t.qty||0)-Number(t.received||0)),0):0}
function purchasePlanDaysTo(plan){const d=parseDateOnly(plan.latestDate);return Math.floor(daySerial(d)-daySerial(todayStart()))}
function purchasePlanEtaDaysTo(plan){const d=parseDateOnly(plan.latestDate||plan.expectedDate||plan.etaDate);return Math.floor(daySerial(d)-daySerial(todayStart()))}
function activePurchasePlansOf(m,h,excludePlanNo=''){return plansOfCode(m.code).filter(p=>p.planNo!==excludePlanNo&&p.status!=='received'&&p.status!=='cancelled'&&Math.max(0,Number(p.qty||0)-Number(p.received||0))>0&&p.etaOffset>=0&&p.etaOffset<h)}
function pendingPurchaseOf(m,h,excludePlanNo=''){return purchaseInboundUsable?activePurchasePlansOf(m,h,excludePlanNo).reduce((s,p)=>s+Math.max(0,Number(p.qty||0)-Number(p.received||0)),0):0}
function inboundOf(m,h,excludePlanNo=''){return effectiveTransitOf(m,h)+pendingPurchaseOf(m,h,excludePlanNo)}
function gapOf(m,h,excludePlanNo=''){return Math.max(0,demandOf(m,h)+Number(m.safety||0)-initialStockOf(m)-inboundOf(m,h,excludePlanNo))}
function currentHorizon(){return Number($('horizonFilter').value)}
let apsPlanFocusContext=null;
function dailySeries(m,h){const src=Array.isArray(m.history)&&m.history.length?m.history.map(v=>Number(v||0)):[Number(m.daily||0)],arr=Array.from({length:h},(_,i)=>src[i%src.length]);const factor=demandOf(m,h)/arr.reduce((a,b)=>a+b,0);let out=arr.map(v=>Math.max(0,Math.round(v*factor)));const diff=demandOf(m,h)-out.reduce((a,b)=>a+b,0);out[out.length-1]+=diff;return out}
function arrivals(m,h){const a=Array(h).fill(0);if(!purchaseInboundUsable)return a;effectiveTransitsOf(m,h).forEach(t=>{a[t.dayOffset]+=Math.max(0,Number(t.qty||0)-Number(t.received||0))});activePurchasePlansOf(m,h).forEach(p=>{a[p.etaOffset]+=Math.max(0,Number(p.qty||0)-Number(p.received||0))});return a}
function riskOf(m,h){const ds=dailySeries(m,h),as=arrivals(m,h),safety=Number(m.safety||0);let stock=initialStockOf(m),firstSafety=null,firstShort=null;const points=ds.map((d,i)=>{stock+=as[i];stock-=d;if(firstSafety===null&&stock<safety)firstSafety=i;if(firstShort===null&&stock<0)firstShort=i;return {d,arrival:as[i],raw:stock,stock:Math.max(0,stock)}});return {points,firstSafety,firstShort}}
function purchaseDeadlineOffsetOf(m,h){h=Number(h)||currentHorizon();const r=riskOf(m,h);const buffer=Number(window.purchaseReceiptBufferDays||0);if(r.firstSafety!==null)return Math.max(0,r.firstSafety-buffer);if(r.firstShort!==null)return Math.max(0,r.firstShort-buffer);return Math.max(0,h-1)}function purchaseDeadlineDateOf(m,h){return isoDate(addDays(todayStart(),purchaseDeadlineOffsetOf(m,h)))}
function purchaseSuggestionDeadlineDateOf(m,h){return purchaseDeadlineDateOf(m,h)}
function renderSummary(){const h=currentHorizon(),totalDemandValue=materials.reduce((s,m)=>s+demandOf(m,h),0),totalInboundValue=materials.reduce((s,m)=>s+inboundOf(m,h),0),totalGapValue=materials.reduce((s,m)=>s+gapOf(m,h),0);$('totalStock').innerHTML=`${fmt(materials.reduce((s,m)=>s+m.stock,0))}<span class="summary-unit">kg</span>`;$('riskCount').innerHTML=`${materials.filter(m=>statusOf(m,h)==='shortage').length}<span class="summary-unit">项</span>`;$('totalDemand').innerHTML=`${fmt(totalDemandValue)}<span class="summary-unit">kg</span>`;$('totalDemandLabel').textContent=`${h}天毛需求量`;$('totalTransit').innerHTML=`${fmt(totalInboundValue)}<span class="summary-unit">kg</span>`;$('totalGap').innerHTML=`${fmt(totalGapValue)}<span class="summary-unit">kg</span>`;const risks=materials.filter(m=>statusOf(m,h)==='shortage');$('alertTitle').textContent=`当前存在 ${risks.length} 项紧缺纱线，预测周期为未来 ${h} 天。`;const suggestion=risks.length?`建议优先处理 ${risks.slice(0,2).map(m=>escapeHtml(m.spec)).join('、')} 的到货确认或采购补充。`:'当前库存状态正常，暂无紧缺纱线。';$('alertDesc').textContent=suggestion}
function filtered(){const h=currentHorizon(),kw=$('searchInput').value.trim().toLowerCase(),type=$('typeFilter').value,sup=$('supplierFilter').value,status=$('statusFilter').value;return materials.filter(m=>(!kw||[m.code,m.name,m.spec,m.supplier].join(' ').toLowerCase().includes(kw))&&(!type||m.type===type)&&(!sup||m.supplier===sup)&&(!status||statusOf(m,h)===status)&&(!onlyRisk||statusOf(m,h)==='shortage'))}

function purchasePlansForStatusOf(m,h){return plansOfCode(m.code).filter(p=>p.status!=='cancelled'&&p.etaOffset>=0&&p.etaOffset<h)}
const purchaseInventoryStatusText={draft:'已下计划',submitted:'已下计划',ordered:'采购待到',partial:'部分到货',received:'已入库',overdue:'采购延期'};
function procurementStatusOf(m,h){const plans=purchasePlansForStatusOf(m,h),priority=['overdue','draft','submitted','ordered','partial','received'];if(plans.length){const status=priority.find(s=>plans.some(p=>p.status===s))||plans[0].status;const label=purchaseInventoryStatusText[status]||purchaseStatusText[status]||status;return plans.length>1?`${label}等${plans.length}笔`:label}const trs=effectiveTransitsOf(m,h);if(trs.length)return trs.some(t=>t.status==='delayed')?'采购延期':'采购待到';return '无采购'}

function pageNumbers(current,total){
const pages=[];
if(total<=7){for(let i=1;i<=total;i++)pages.push(i);return pages}
pages.push(1);
if(current>4)pages.push('...');
const start=Math.max(2,current-1),end=Math.min(total-1,current+1);
for(let i=start;i<=end;i++)pages.push(i);
if(current<total-3)pages.push('...');
pages.push(total);
return pages;
}
function renderInventoryPagination(total,data){
const el=$('inventoryPagination');if(!el)return;
const h=currentHorizon(),rows=Array.isArray(data)?data:filtered(),summaryDemand=rows.reduce((s,m)=>s+demandOf(m,h),0),summaryInbound=rows.reduce((s,m)=>s+inboundOf(m,h),0),summaryGap=rows.reduce((s,m)=>s+gapOf(m,h),0);
const totalPages=Math.max(1,Math.ceil(total/inventoryPageSize));
inventoryPage=Math.min(Math.max(1,inventoryPage),totalPages);
const nums=pageNumbers(inventoryPage,totalPages).map(p=>p==='...'?`<span class="page-ellipsis">•••</span>`:`<button class="page-btn ${p===inventoryPage?'active':''}" data-page="${p}" type="button">${p}</button>`).join('');
el.innerHTML=`<span class="pagination-total">共 <b>${total}</b> 条 <span class="pagination-summary"><span>毛需求量 <b>${fmt(summaryDemand)} kg</b></span><i>｜</i><span>计划到货保障 <b class="inbound">${fmt(summaryInbound)} kg</b></span><i>｜</i><span>净需求缺口 <b class="gap">${fmt(summaryGap)} kg</b></span></span></span><button class="page-btn" data-page="${inventoryPage-1}" ${inventoryPage<=1?'disabled':''} type="button">‹</button>${nums}<button class="page-btn" data-page="${inventoryPage+1}" ${inventoryPage>=totalPages?'disabled':''} type="button">›</button><select class="page-size-select" id="inventoryPageSize"><option value="10" ${inventoryPageSize===10?'selected':''}>10 条/页</option><option value="20" ${inventoryPageSize===20?'selected':''}>20 条/页</option><option value="50" ${inventoryPageSize===50?'selected':''}>50 条/页</option><option value="100" ${inventoryPageSize===100?'selected':''}>100 条/页</option></select><label class="page-jump">跳至 <input id="inventoryPageJump" type="number" min="1" max="${totalPages}" value=""> 页</label>`;
}
function renderInventory(){const h=currentHorizon(),data=filtered(),total=data.length,totalPages=Math.max(1,Math.ceil(total/inventoryPageSize));inventoryPage=Math.min(Math.max(1,inventoryPage),totalPages);const pageData=data.slice((inventoryPage-1)*inventoryPageSize,inventoryPage*inventoryPageSize);$('reservedHeader').textContent=`${h}天排产预占`;const startIndex=total?((inventoryPage-1)*inventoryPageSize+1):0,endIndex=Math.min(inventoryPage*inventoryPageSize,total);$('visibleCount').textContent=total?`当前 ${startIndex}-${endIndex} 条 / 共 ${total} 条`:`当前 0 条`;renderInventoryPagination(total,data);$('inventoryBody').innerHTML=pageData.length?pageData.map((m,pageIndex)=>{const rowNo=(inventoryPage-1)*inventoryPageSize+pageIndex+1,av=availableOf(m,h),days=availableDaysOf(m,h),status=statusOf(m,h),gap=gapOf(m,h),inbound=inboundOf(m,h),arrivalDays=nearestTransitDaysOf(m,h),arrivalNote=arrivalDays===null?`未来${h}天无计划到货保障`:arrivalDays===0?'最迟今日到货':`最迟${arrivalDays}天后到货`,pct=Math.min(100,days/h*100);return `<tr><td class="number">${rowNo}</td><td><span class="code-link" data-action="detail" data-code="${m.code}">${m.code}</span></td><td><div class="material-name">${m.name}</div><div class="material-sub">${m.spec}</div></td><td><span class="yarn-type ${m.type}">${typeText[m.type]}</span></td><td>${m.supplier}</td><td class="number">${fmt(m.stock)} kg</td><td class="number">${fmt(m.safety)} kg</td><td class="number">${fmt(reservedOf(m,h))}</td><td class="number"><b>${fmt(av)} kg</b><div class="material-sub">含筒脚料 ${fmt(m.leftover)}</div></td><td class="number">${fmt(inbound)} kg<div class="material-sub">采购状态：${procurementStatusOf(m,h)}</div></td><td class="number ${gap?'negative':'positive'}">${gap?'- '+fmt(gap)+' kg':'无缺口'}</td><td><div class="coverage-cell"><div class="coverage-track"><div class="coverage-bar ${status}" style="width:${pct}%"></div></div><span class="number">${days.toFixed(1)}天</span></div></td><td><span class="stock-status ${status}">${statusText[status]}</span></td><td><span class="action-link primary" data-action="detail" data-code="${m.code}">详情</span><span class="action-link" data-action="adjust" data-code="${m.code}">调整</span>${gap?`<span class="action-link" data-action="purchase" data-code="${m.code}">采购</span>`:''}</td></tr>`}).join(''):'<tr><td colspan="14"><div class="empty">没有符合条件的纱线记录</div></td></tr>';renderSummary()}
function openDrawer(m){
currentMaterial=m;
const h=currentHorizon(),planContext=apsPlanFocusContext&&apsPlanFocusContext.code===m.code?apsPlanFocusContext:null,deadlineDate=planContext?.latestAt?parseDateOnly(String(planContext.latestAt).replaceAll('/','-').slice(0,10)):null,deadlineDays=deadlineDate?Math.max(0,Math.floor(daySerial(deadlineDate)-daySerial(todayStart()))):0,detailHorizon=Math.max(h,deadlineDays+1),gap=gapOf(m,h),risk=riskOf(m,h),series=dailySeries(m,h),arrive=arrivals(m,h);
const expectedClosing=risk.points.map(p=>Math.round(p.raw));
const max=Math.max(...series,...arrive,...expectedClosing.map(v=>Math.max(0,v)),m.safety,1);
const trendGrid=[25,50,75,100].map(p=>`<div class="drawer-trend-grid" style="bottom:${p}%"><span>${fmt(max*p/100)}</span></div>`).join('');
const trendBars=series.map((v,i)=>{const closing=expectedClosing[i],closingHeight=Math.max(3,Math.max(0,closing)/max*100),closingClass=closing<0?' negative':'';return `<div class="drawer-trend-day ${closing<0?'risk':''}"><div class="drawer-trend-bar demand" title="${dateText(i,true)} 需求 ${fmt(v)} kg" style="height:${Math.max(3,v/max*100)}%"><span class="drawer-trend-value">${fmt(v)}</span></div>${arrive[i]?`<div class="drawer-trend-bar arrival" title="${dateText(i,true)} 到货 ${fmt(arrive[i])} kg" style="height:${Math.max(3,arrive[i]/max*100)}%"><span class="drawer-trend-value">${fmt(arrive[i])}</span></div>`:`<div class="drawer-trend-bar arrival" title="${dateText(i,true)} 无计划到货保障" style="height:3px;opacity:.18"></div>`}<div class="drawer-trend-bar stock${closingClass}" title="${dateText(i,true)} 日末预计结存 ${fmt(closing)} kg" style="height:${closingHeight}%"><span class="drawer-trend-value">${fmt(closing)}</span></div><span class="drawer-trend-date">${dateText(i)}</span></div>`}).join('');
const endingClosing=expectedClosing.length?expectedClosing[expectedClosing.length-1]:availableOf(m,h);
const trendClass=h===30?'month-scroll':(h===14?'trend-14':'trend-7');
const horizonOrders=horizonOrdersOf(m,h);
const materialTransits=effectiveTransitsOf(m,detailHorizon),materialPurchases=activePurchasePlansOf(m,detailHorizon),materialTrackPurchases=purchasePlansForStatusOf(m,detailHorizon);
const poNoOf=p=>pcPurchaseOrderNoOf(p);
const deadlineOffset=purchaseDeadlineOffsetOf(m,h);
const transitDeadlineOf=t=>pcDateText(t.latestDate||pcPlanDate(deadlineOffset));
const purchaseTrackRows=[...materialTrackPurchases.map(p=>{const remain=Math.max(0,Number(p.qty||0)-Number(p.received||0));const shipped=(p.status==='received'||p.status==='cancelled')?0:remain;const deadline=p.latestDate||purchaseSuggestionDeadlineDateOf(m,h);const statusLabel=purchaseInventoryStatusText[p.status]||purchaseStatusText[p.status]||p.status;return {kind:'plan',risk:p.status==='overdue'?0:p.status==='draft'?1:p.status==='submitted'?2:p.status==='ordered'?3:p.status==='partial'?4:5,plan:p.planNo,planTime:pcDateText(p.generatedAt||pcPlanGeneratedAt(0)),po:poNoOf(p),purchaseTime:p.documentDate?pcDateText(p.documentDate):'—',supplier:p.supplier,qty:p.qty,transit:shipped,received:p.received,latest:pcDateText(deadline),status:statusLabel}}),...materialTransits.map(t=>{const remain=Math.max(0,Number(t.qty||0)-Number(t.received||0));return {kind:'transit',risk:t.status==='delayed'?0:6,plan:'—',planTime:'—',po:t.po,purchaseTime:'—',supplier:t.supplier,qty:t.qty,transit:t.status==='received'?0:remain,received:t.received,latest:transitDeadlineOf(t),status:transitText[t.status]||t.status}})].sort((a,b)=>a.risk-b.risk||String(a.latest).localeCompare(String(b.latest),'zh-CN')||String(a.po).localeCompare(String(b.po),'zh-CN'));
const purchaseTrackHtml=purchaseTrackRows.length?`<div class="purchase-track-wrap"><table class="mini-table purchase-track-table"><thead><tr><th>采购计划</th><th>计划时间</th><th>采购单号</th><th>采购时间</th><th>供应商</th><th>采购数量</th><th>采购待到</th><th>到货数</th><th>最迟到货</th><th>状态</th></tr></thead><tbody>${purchaseTrackRows.map(r=>`<tr><td>${escapeHtml(r.plan)}</td><td>${escapeHtml(r.planTime)}</td><td>${escapeHtml(r.po)}</td><td>${escapeHtml(r.purchaseTime)}</td><td>${escapeHtml(r.supplier)}</td><td>${fmt(r.qty)}</td><td>${fmt(r.transit)}</td><td>${fmt(r.received)}</td><td>${escapeHtml(r.latest)}</td><td>${escapeHtml(r.status)}</td></tr>`).join('')}</tbody></table></div>`:`<div style="padding:8px 0;color:#909399;font-size:12px">截至排产最迟到仓节点暂无采购计划到货记录。</div>`;
$('drawerTitle').innerHTML=`${escapeHtml(m.code)} · ${escapeHtml(m.spec)} <span class="drawer-horizon-tag">【按${h}天需求量】 ${dateText(0,true)} 至 ${dateText(h-1,true)}</span>`;
$('drawerSub').textContent=`${m.name} · ${m.supplier}`;
$('drawerBody').innerHTML=`
${planContext?`<div class="aps-plan-demand-banner"><div class="aps-plan-demand-head"><div><b>排产要求最迟实际到仓节点</b><span>来源：${escapeHtml(planContext.orderNo||'—')}${planContext.batchNo?` · ${escapeHtml(planContext.batchNo)}`:''}</span></div><em>${escapeHtml(planContext.status||'供应持续跟踪')}</em></div><div class="aps-plan-demand-grid"><div><span>生产订单</span><b>${escapeHtml(planContext.orderNo||'—')}</b></div><div><span>生产批次</span><b>${escapeHtml(planContext.batchNo||'—')}</b></div><div><span>原纱需求</span><b>${fmt(planContext.demandKg||0)} kg</b></div><div><span>最迟到仓</span><b>${escapeHtml(planContext.latestAt||'待倒算')}</b></div></div><p>该节点来自排产倒算，不受当前7/14/30天筛选窗口截断；采购单分批计划到货与实际到货明细会至少展示到此时间；未实际入库前不视为现货。</p></div>`:''}
<div class="detail-grid">
<div class="detail-label detail-code-label">纱线编码</div><div class="detail-value full-row">${m.code}</div>
<div class="detail-label">库存状态</div><div class="detail-value"><span class="stock-status ${statusOf(m,h)}">${statusText[statusOf(m,h)]}</span></div><div class="detail-label">主要厂家</div><div class="detail-value">${m.supplier}</div>
<div class="detail-label">账面库存</div><div class="detail-value">${fmt(m.stock)} kg</div>
<div class="detail-label">${h}天排产预占</div><div class="detail-value">${fmt(reservedOf(m,h))}</div>
<div class="detail-label">合格筒脚料</div><div class="detail-value">${fmt(m.leftover)} kg</div>
<div class="detail-label">可用库存</div><div class="detail-value"><b>${fmt(availableOf(m,h))} kg</b></div>
<div class="detail-label">安全库存</div><div class="detail-value">${fmt(m.safety)} kg</div>
<div class="detail-label">采购状态</div><div class="detail-value">${procurementStatusOf(m,h)}</div>
<div class="detail-label">可用天数</div><div class="detail-value"><b>${availableDaysOf(m,h).toFixed(1)} 天</b></div>
</div>
<div class="section-title">未来${h}天用量趋势</div>
<div class="drawer-trend-card">
<div class="drawer-trend-head">
<div><div class="drawer-trend-title">每日排产需求、计划到货保障与预计结存</div><div class="drawer-trend-sub">${dateText(0,true)} 至 ${dateText(h-1,true)}，单位：kg；计划到货保障按最迟到货日期计入，预计结存按日滚动计算</div></div>
<div class="drawer-trend-legend"><span><i class="demand"></i>每日需求</span><span><i class="arrival"></i>计划到货保障</span><span><i class="stock"></i>预计结存</span></div>
</div>
<div class="drawer-trend-chart ${trendClass}">${trendGrid}${trendBars}</div>
<div class="drawer-summary-row">
<div class="drawer-summary-item"><div class="drawer-summary-label">${h}天需求量</div><div class="drawer-summary-value">${fmt(demandOf(m,h))} kg</div></div>
<div class="drawer-summary-item"><div class="drawer-summary-label">周期内计划到货保障</div><div class="drawer-summary-value">${fmt(inboundOf(m,h))} kg</div></div>
<div class="drawer-summary-item"><div class="drawer-summary-label">预计缺口</div><div class="drawer-summary-value ${gap?'negative':'positive'}">${gap?fmt(gap)+' kg':'无缺口'}</div></div>
<div class="drawer-summary-item"><div class="drawer-summary-label">缺口发生日期</div><div class="drawer-summary-value ${gap?'negative':'positive'}">${gap?(risk.firstShort!==null?dateText(risk.firstShort,true):risk.firstSafety!==null?dateText(risk.firstSafety,true):dateText(h-1,true)):'无'}</div></div>
<div class="drawer-summary-item"><div class="drawer-summary-label">库存紧张日期</div><div class="drawer-summary-value ${risk.firstSafety!==null?'negative':'positive'}">${risk.firstSafety!==null?dateText(risk.firstSafety,true):'无'}</div></div>
<div class="drawer-summary-item"><div class="drawer-summary-label">期末预计结存</div><div class="drawer-summary-value ${endingClosing<0?'negative':'positive'}">${fmt(endingClosing)} kg</div></div>
</div>
</div>
<div class="section-title">未来${h}天排产预占明细（${horizonOrders.length}项）</div>
${horizonOrders.length?`<table class="mini-table"><thead><tr><th>订单</th><th>成品名</th><th>用途</th><th>预占数量</th><th>预计领用</th><th>状态</th></tr></thead><tbody>${horizonOrders.map(item=>{const t=item.task,latest=t.latestArrivalDate?`<div class="material-sub">最晚到货 ${String(t.latestArrivalDate).replaceAll('-','/')}</div>`:'';return `<tr><td>${t.orderNo}${t.batchNo?`<div class="material-sub">${escapeHtml(t.batchNo)}</div>`:''}</td><td>${escapeHtml(t.product)}</td><td>${escapeHtml(t.use)}</td><td>${fmt(t.qty)}</td><td>${String(t.plannedUseDate).replaceAll('-','/')}${latest}</td><td>${escapeHtml(t.status)}${Number(t.shortageKg||0)>0?`<div class="material-sub negative">现货缺口 ${fmt(t.shortageKg)} kg</div>`:''}</td></tr>`}).join('')}<tr><td colspan="3"><b>周期内预占合计</b></td><td><b>${fmt(reservedOf(m,h))}</b></td><td colspan="2" style="color:#909399">与主表“${h}天排产预占”一致</td></tr></tbody></table>`:`<div style="padding:8px 0;color:#909399;font-size:12px">未来${h}天内暂无排产预占明细。</div>`}
<div class="section-title">未来${h}天采购到货跟踪（${purchaseTrackRows.length}笔）</div>
${purchaseTrackHtml}
<div class="section-title">未来${h}天风险判断</div>
<div class="risk-note">预测范围：${dateText(0,true)} 至 ${dateText(h-1,true)}。${risk.firstSafety===null?' 预测周期内预计库存未低于安全库存。':` 库存紧张日期：${dateText(risk.firstSafety,true)}。`}${risk.firstShort===null?' 预测周期内暂无预计断料。':` 预计断料日期：${dateText(risk.firstShort,true)}。`}</div>
${(()=>{
const proofIndex=risk.firstSafety===null?risk.points.reduce((minIdx,p,i,arr)=>p.raw<arr[minIdx].raw?i:minIdx,0):risk.firstSafety;
const proofPoints=risk.points.slice(0,proofIndex+1);
const cumulativeDemand=proofPoints.reduce((sum,p)=>sum+p.d,0);
const cumulativeArrival=proofPoints.reduce((sum,p)=>sum+p.arrival,0);
const expectedStock=risk.points[proofIndex]?.raw??availableOf(m,h);
const belowSafety=Math.max(0,m.safety-expectedStock);
const transitRefs=materialTransits.filter(t=>transitDeadlineDaysTo(t)<=proofIndex).map(t=>t.po).join('、')||'无';
const purchaseRefs=materialPurchases.filter(p=>purchasePlanEtaDaysTo(p)<=proofIndex).map(p=>p.planNo).join('、')||'无';
const orderRefs=horizonOrders.filter(item=>item.offset<=proofIndex).map(item=>item.task.orderNo).join('、')||'无明确领用订单';
const rows=proofPoints.map((p,i)=>{
const result=p.raw<0?'<span class="risk-result-short">预计断料</span>':p.raw<m.safety?'<span class="risk-result-tight">低于安全库存</span>':'<span class="risk-result-ok">正常</span>';
const dayAvailable=Math.round(p.raw+p.d);
const safetyDiff=Math.round(p.raw-m.safety);
const safetyDiffHtml=safetyDiff<0?`<span class="negative">${fmt(safetyDiff)} kg</span>`:`<span class="positive">${fmt(safetyDiff)} kg</span>`;
return `<tr class="${i===proofIndex?'trigger-row':''}"><td>${dateText(i,true)}</td><td>${fmt(p.d)} kg</td><td>${fmt(dayAvailable)} kg</td><td>${fmt(p.arrival)} kg</td><td>${fmt(Math.round(p.raw))} kg</td><td>${fmt(m.safety)} kg</td><td>${safetyDiffHtml}</td><td>${result}</td></tr>`;
}).join('');
return `<div class="risk-evidence"><div class="risk-evidence-head"><span>${risk.firstSafety===null?'最低库存判断证据':'库存紧张日期判断证据'}</span><span class="risk-evidence-tag">逐日滚动测算</span></div><div class="risk-evidence-body"><div class="risk-evidence-summary"><div class="risk-evidence-item"><div class="risk-evidence-label">${risk.firstSafety===null?'最低库存日期':'触发日期'}</div><div class="risk-evidence-value">${dateText(proofIndex,true)}</div></div><div class="risk-evidence-item"><div class="risk-evidence-label">当日预计库存</div><div class="risk-evidence-value">${fmt(Math.round(expectedStock))} kg</div></div><div class="risk-evidence-item"><div class="risk-evidence-label">安全库存阈值</div><div class="risk-evidence-value">${fmt(m.safety)} kg</div></div></div><div class="risk-equation"><b>计算证据：</b>初始可用库存 ${fmt(availableOf(m,h))} kg ＋ 截至该日累计计划到货保障 ${fmt(cumulativeArrival)} kg － 截至该日累计毛需求 ${fmt(cumulativeDemand)} kg ＝ 当日预计库存 ${fmt(Math.round(expectedStock))} kg。${risk.firstSafety===null?`该值未低于安全库存 ${fmt(m.safety)} kg，因此预测期内不判定为库存紧张。`:`该值比安全库存 ${fmt(m.safety)} kg 低 ${fmt(Math.round(belowSafety))} kg，因此将 ${dateText(proofIndex,true)} 判定为库存紧张日期。`}</div><div class="risk-proof-table-wrap"><table class="risk-proof-table"><thead><tr><th>日期</th><th>当日需求</th><th>当日可用库存</th><th>当日采购保障</th><th>日末预计库存</th><th>安全库存</th><th>安全库存差额</th><th>判断</th></tr></thead><tbody>${rows}</tbody></table></div><div class="risk-evidence-source">关联排产单据：${orderRefs}；截至触发日计入采购保障的采购单：${transitRefs}；已下发采购计划：${purchaseRefs}。需求采用当前所选未来 ${h} 天毛需求序列，到货计入最迟到货日期距今天满足 0≤天数&lt;${h} 的采购单分批计划到货及已下发采购计划的待到数量。</div></div></div>`;
})()}`;
$('drawerMask').classList.add('open');
}
function closeDrawer(){$('drawerMask').classList.remove('open')}
function resetActionModal(){
$('actionModal').classList.remove('purchase-summary-modal');
$('modalConfirm').textContent='确定';
$('modalCancel').textContent='取消';
}
function openAdjust(m){resetActionModal();currentMaterial=m;modalAction='adjust';$('modalTitle').textContent='调整安全库存';$('modalBody').innerHTML=`<div class="form-grid"><div class="form-label">纱线</div><div class="form-control full"><input value="${m.code} · ${m.spec}" disabled></div><div class="form-label">日均需求</div><div class="form-control"><input value="${m.daily}" disabled></div><div class="form-label">采购提前期</div><div class="form-control"><input id="modalLead" type="number" min="1" value="${m.lead}"></div><div class="form-label">安全库存</div><div class="form-control"><input id="modalSafety" type="number" min="0" value="${m.safety}"></div><div class="form-label">调整原因</div><div class="form-control full"><textarea id="modalReason" placeholder="请输入调整原因"></textarea></div></div>`;$('modalMask').classList.add('open')}
function openPurchase(m){resetActionModal();currentMaterial=m;modalAction='purchase';const h=currentHorizon(),gap=gapOf(m,h);$('modalTitle').textContent='生成采购建议';$('modalBody').innerHTML=`<div class="form-grid"><div class="form-label">纱线</div><div class="form-control full"><input value="${m.code} · ${m.spec}" disabled></div><div class="form-label">预测周期</div><div class="form-control"><input value="未来${h}天" disabled></div><div class="form-label">建议供应商</div><div class="form-control"><select id="modalSupplier">${supplierOptionsHtml(m)}</select></div><div class="form-label">建议采购量</div><div class="form-control"><input id="modalQty" type="number" min="0" value="${Math.ceil(gap/100)*100}"></div><div class="form-label">最迟到货</div><div class="form-control"><input class="readonly-date" type="date" value="${purchaseSuggestionDeadlineDateOf(m,h)}" readonly aria-readonly="true"></div><div class="form-label">采购说明</div><div class="form-control full"><textarea>根据未来${h}天排产需求、安全库存及库存紧张日期测算生成；若存在库存紧张日期，最迟到货按风险日期优先带出。</textarea></div></div>`;bindSupplierSelectTitle($('modalBody'));$('modalMask').classList.add('open')}
function openPurchaseSummary(){
const h=currentHorizon();
const list=materials.filter(m=>gapOf(m,h)>0).sort((a,b)=>gapOf(b,h)-gapOf(a,h));
if(!list.length){toast(`未来${h}天暂无需要采购的纱线`);return}
resetActionModal();
modalAction='purchaseBatch';currentMaterial=null;
$('actionModal').classList.add('purchase-summary-modal');
$('modalTitle').textContent=`处理采购缺口 · 未来${h}天`;
$('modalConfirm').textContent='生成采购计划';
$('modalCancel').textContent='关闭';
const totalGap=list.reduce((s,m)=>s+gapOf(m,h),0);
const totalSuggest=list.reduce((s,m)=>s+Math.ceil(gapOf(m,h)/100)*100,0);
$('modalBody').innerHTML=`<div class="purchase-summary-top"><div class="purchase-summary-metric"><div class="purchase-summary-metric-label">建议采购纱线</div><div class="purchase-summary-metric-value">${list.length} 项</div></div><div class="purchase-summary-metric"><div class="purchase-summary-metric-label">净缺口合计</div><div class="purchase-summary-metric-value">${fmt(totalGap)} kg</div></div><div class="purchase-summary-metric"><div class="purchase-summary-metric-label">建议采购合计</div><div class="purchase-summary-metric-value" id="purchaseSuggestTotal">${fmt(totalSuggest)} kg</div></div></div><div class="purchase-summary-note">以下纱线均按当前未来${h}天毛需求、可用库存、安全库存、周期内采购保障和已下发采购计划测算。建议供应商取自该纱线采购历史排名前8名，第1名默认选中，可通过下拉框改选后生成采购计划。</div><div class="purchase-summary-table-wrap"><table class="purchase-summary-table"><colgroup><col style="width:4%"><col style="width:14%"><col style="width:6%"><col style="width:7%"><col style="width:7%"><col style="width:7%"><col style="width:7%"><col style="width:26%"><col style="width:10%"><col style="width:12%"></colgroup><thead><tr><th><input type="checkbox" id="purchaseCheckAll" checked></th><th>纱线编码 / 规格</th><th>状态</th><th>${h}天需求</th><th>可用库存</th><th>计划到货保障</th><th>净缺口</th><th>建议供应商</th><th>建议采购量</th><th>最迟到货</th></tr></thead><tbody>${list.map(m=>{const status=statusOf(m,h),gap=gapOf(m,h),suggest=Math.ceil(gap/100)*100,arrival=purchaseSuggestionDeadlineDateOf(m,h);return `<tr><td><input class="purchase-row-check" type="checkbox" data-code="${m.code}" checked></td><td><div class="purchase-summary-code">${m.code}</div><div class="purchase-summary-spec">${m.spec}</div></td><td><span class="stock-status ${status}">${statusText[status]}</span></td><td class="number">${fmt(demandOf(m,h))}</td><td class="number">${fmt(availableOf(m,h))}</td><td class="number">${fmt(inboundOf(m,h))}</td><td class="number negative">${fmt(gap)}</td><td><select class="purchase-supplier-select" data-code="${m.code}">${supplierOptionsHtml(m)}</select></td><td><input class="purchase-qty-input" data-code="${m.code}" type="number" min="0" step="100" value="${suggest}"></td><td class="purchase-summary-date">${arrival.replaceAll('-','/')}</td></tr>`}).join('')}</tbody></table></div>`;bindSupplierSelectTitle($('modalBody'));
$('modalMask').classList.add('open');
const refreshTotal=()=>{const total=[...document.querySelectorAll('.purchase-row-check:checked')].reduce((sum,check)=>{const input=document.querySelector(`.purchase-qty-input[data-code="${check.dataset.code}"]`);return sum+Math.max(0,Number(input?.value||0))},0);$('purchaseSuggestTotal').textContent=`${fmt(total)} kg`};
$('purchaseCheckAll').addEventListener('change',e=>{document.querySelectorAll('.purchase-row-check').forEach(x=>x.checked=e.target.checked);refreshTotal()});
document.querySelectorAll('.purchase-row-check,.purchase-qty-input').forEach(x=>x.addEventListener('change',refreshTotal));
}
const purchaseStatusText={draft:'待提交',submitted:'已提交',ordered:'已下单',partial:'部分到货',received:'已入库',overdue:'采购延期',cancelled:'已取消'};
function pcCurrency(v){return Number(v||0).toLocaleString('zh-CN',{style:'currency',currency:'CNY',maximumFractionDigits:0})}
function pcPlanDate(offset){return isoDate(addDays(todayStart(),offset))}
function pcPlanGeneratedAt(index=0){
const hour=9+Number(index||0)%7,minute=8+Number(index||0)*7%50;
return `${pcPlanDate(0)} ${String(hour).padStart(2,'0')}:${String(minute).padStart(2,'0')}:00`;
}
function pcDateText(value){return String(value||'').replaceAll('-','/')}
function pcDaysTo(value){const d=parseDateOnly(value);return Math.floor(daySerial(d)-daySerial(todayStart()))}
// 采购计划行优先读装载时预算好的偏移量，避免排序/逐行渲染里反复解析日期。
function pcPlanDaysTo(plan){return Number.isFinite(plan?.latestOffset)?plan.latestOffset:pcDaysTo(plan?.latestDate)}
function pcStatusClass(status){return status||'draft'}
function pcUnitPriceOf(m){const map={warp:22.8,weft:18.6,both:20.5};return Number((map[m.type]||19.8)+(m.code.charCodeAt(m.code.length-1)%7)*0.6).toFixed(2)}
function pcPlanNo(index){const d=todayStart();return `CGJH${String(d.getFullYear()).slice(2)}${String(d.getMonth()+1).padStart(2,'0')}${String(d.getDate()).padStart(2,'0')}${String(index+1).padStart(3,'0')}`}
function pcUrgencyOf(m,h){const risk=riskOf(m,h);return risk.firstShort!==null||risk.firstSafety!==null&&risk.firstSafety<=3?'urgent':'normal'}
function refreshOpenProcurementDrawer(plan){if(!$('drawerMask')?.classList.contains('open')||!plan)return;const material=materials.find(m=>m.code===plan.code);if(material&&currentMaterial&&currentMaterial.code===material.code)openDrawer(material);else if(currentMaterial&&currentMaterial.planNo===plan.planNo)openPcDetail(plan)}
function pcBuildPlan(m,index,options={}){
const h=Number(options.horizon||currentHorizon()),gap=gapOf(m,h),qty=Number(options.qty||Math.ceil(Math.max(gap,100)/100)*100),unit=Number(options.unitPrice||pcUnitPriceOf(m));
const urgency=options.urgency||pcUrgencyOf(m,h),latest=options.latestDate||purchaseSuggestionDeadlineDateOf(m,h),supplier=options.supplier||m.supplier,expected=options.expectedDate||options.etaDate||latest;
const planNo=options.planNo||pcPlanNo(index),status=options.status||'draft';
const hasPurchaseOrder=['ordered','partial','received','overdue'].includes(status);
const documentDate=options.documentDate||(hasPurchaseOrder?(options.orderDate||pcPlanDate(0)):'');
const generatedAt=options.generatedAt||pcPlanGeneratedAt(index),operator=options.operator||currentOperatorLabel();
const purchaseOrderNo=options.purchaseOrderNo||(hasPurchaseOrder?`PO${String(planNo).replace(/\D/g,'').slice(-10)}`:'');
return {planNo,purchaseOrderNo,documentDate,generatedAt,operator,code:m.code,name:m.name,spec:m.spec,type:m.type,source:options.source||'库存缺口',horizon:h,demand:demandOf(m,h),gap,qty,received:Number(options.received||0),supplier,unitPrice:unit,amount:Math.round(qty*unit),expectedDate:expected,latestDate:latest,orderDate:documentDate,status,urgency,remark:options.remark||`由未来${h}天净需求缺口自动生成，已扣除采购保障与已下发未到货采购。`}
}
function pcPurchaseOrderNoOf(plan){
if(plan.purchaseOrderNo)return plan.purchaseOrderNo;
if(['ordered','partial','received','overdue'].includes(plan.status))return `PO${String(plan.planNo||'').replace(/\D/g,'').slice(-10)}`;
return '—';
}
function renderPurchaseSummary(){const total=purchasePlans.length,urgent=purchasePlans.filter(p=>p.urgency==='urgent'&&p.status!=='received'&&p.status!=='cancelled').length,overdue=purchasePlans.filter(p=>p.status==='overdue'||(p.status!=='received'&&p.status!=='cancelled'&&pcPlanDaysTo(p)<0)).length,waiting=purchasePlans.filter(p=>p.status!=='received'&&p.status!=='cancelled').reduce((s,p)=>s+Math.max(0,p.qty-p.received),0);$('pcAlertTitle').textContent=`当前共有 ${total} 条采购计划，${urgent} 条加急，${overdue} 条逾期风险。`;$('pcAlertDesc').textContent=overdue?`待到货 ${fmt(waiting)} kg，请优先处理已逾期或最迟到货日临近的采购计划。`:`待到货 ${fmt(waiting)} kg，采购计划与库存缺口已联动，可继续提交采购或确认到货。`}
function renderPurchaseSupplierFilter(){
const select=$('pcSupplierFilter');
if(!select)return;
const current=select.value||'';
const suppliers=[...new Set(purchasePlans.map(p=>p.supplier).filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'zh-CN'));
select.innerHTML='<option value="">全部供应商</option>'+suppliers.map(s=>`<option value="${escapeHtml(s)}">${escapeHtml(s)}</option>`).join('');
select.value=suppliers.includes(current)?current:'';
}
function pcFilteredPlans(){
const kw=($('pcSearch')?.value||'').trim().toLowerCase();
const status=$('pcStatusFilter')?.value||'';
const supplier=$('pcSupplierFilter')?.value||'';
const urgency=$('pcUrgencyFilter')?.value||'';
return purchasePlans.filter(p=>{
const text=[p.planNo,pcPurchaseOrderNoOf(p),p.documentDate,p.code,p.name,p.spec,p.source,p.supplier,p.status,p.urgency].join(' ').toLowerCase();
const isUrgent=p.urgency==='urgent'||p.status==='overdue'||(p.status!=='received'&&p.status!=='cancelled'&&pcPlanDaysTo(p)<=2);
return (!kw||text.includes(kw))&&(!status||p.status===status)&&(!supplier||p.supplier===supplier)&&(!urgency||p.urgency===urgency)&&(!pcOnlyUrgent||isUrgent);
}).sort((a,b)=>{
const urgentA=(a.urgency==='urgent'||a.status==='overdue')?1:0;
const urgentB=(b.urgency==='urgent'||b.status==='overdue')?1:0;
return urgentB-urgentA||pcPlanDaysTo(a)-pcPlanDaysTo(b)||String(a.planNo).localeCompare(String(b.planNo));
});
}
function renderPurchasePlans(){
if(!$('pcPlanBody'))return;
renderPurchaseSupplierFilter();
const all=pcFilteredPlans(),data=pcPager.slice(all);
if(!data.length){
  $('pcPlanBody').innerHTML='<tr><td colspan="12"><div class="empty">没有符合条件的采购计划</div></td></tr>';
  return;
}
$('pcPlanBody').innerHTML=data.map((p)=>{
  const days=pcPlanDaysTo(p),remain=Math.max(0,p.qty-p.received),rate=p.qty?Math.min(100,Math.round(p.received/p.qty*100)):0,barClass=p.status==='overdue'||days<0?'danger':days<=2?'warn':'';
  const canCancel=p.status!=='received'&&p.status!=='cancelled';
  const canEdit=p.status!=='cancelled';
  return `<tr>
    <td class="number">${all.indexOf(p)+1}</td>
    <td><span class="code-link" data-pc-action="detail" data-plan="${p.planNo}">${p.planNo}</span><div class="pc-kpi-note">${p.urgency==='urgent'?'<span class="pc-tag red">加急</span>':'<span class="pc-tag blue">常规</span>'}</div></td>
    <td><span class="purchase-order-no">${escapeHtml(pcPurchaseOrderNoOf(p))}</span></td>
    <td>${p.documentDate?pcDateText(p.documentDate):'—'}</td>
    <td><div class="material-name">${p.code}</div><div class="material-sub">${escapeHtml(p.name)} · ${escapeHtml(p.spec)}</div></td>
    <td>${escapeHtml(p.source)}<div class="material-sub">未来${p.horizon}天 / 缺口 ${fmt(p.gap)}kg</div></td>
    <td class="number"><b>${fmt(p.qty)} kg</b><div class="material-sub">未到 ${fmt(remain)}kg</div></td>
    <td><div class="pc-progress"><div class="pc-progress-track"><div class="pc-progress-bar ${barClass}" style="width:${rate}%"></div></div><span>${rate}%</span></div><div class="material-sub">${fmt(p.received)} kg</div></td>
    <td>${escapeHtml(p.supplier)}<div class="material-sub">单价 ${pcCurrency(p.unitPrice).replace('CN¥','¥')}/kg</div></td>
    <td>${pcDateText(p.latestDate)}<div class="material-sub ${days<0?'negative':''}">${days<0?`已逾期 ${Math.abs(days)} 天`:`剩余 ${days} 天`}</div></td>
    <td><span class="pc-status ${pcStatusClass(p.status)}">${purchaseStatusText[p.status]}</span></td>
    <td>${p.status==='draft'?`<span class="action-link primary" data-pc-action="submit" data-plan="${p.planNo}">提交</span>`:''}${p.status==='submitted'?`<span class="action-link primary" data-pc-action="order" data-plan="${p.planNo}">下单</span>`:''}${p.status!=='received'&&p.status!=='cancelled'?`<span class="action-link" data-pc-action="receive" data-plan="${p.planNo}">到货</span>`:''}${canCancel?`<span class="action-link danger-link" data-pc-action="cancel" data-plan="${p.planNo}">取消</span>`:''}${canEdit?`<span class="action-link" data-pc-action="edit" data-plan="${p.planNo}">编辑</span>`:''}<span class="action-link" data-pc-action="detail" data-plan="${p.planNo}">详情</span></td>
  </tr>`;
}).join('');
}
function renderPurchaseArrival(){if(!$('pcArrivalBody'))return;const data=pcFilteredPlans().filter(p=>p.status!=='cancelled');$('pcArrivalBody').innerHTML=data.map(p=>{const remain=Math.max(0,p.qty-p.received),days=pcPlanDaysTo(p),rate=p.qty?Math.min(100,Math.round(p.received/p.qty*100)):0,status=p.status==='received'?'received':days<0?'overdue':p.status;return `<tr><td>${p.planNo}</td><td>${p.code}</td><td>${escapeHtml(p.supplier)}</td><td class="number">${fmt(p.qty)} kg</td><td class="number">${fmt(p.received)} kg</td><td class="number ${remain?'negative':'positive'}">${fmt(remain)} kg</td><td>${pcDateText(p.latestDate)}</td><td class="${days<0?'negative':''}">${days<0?`逾期 ${Math.abs(days)} 天`:`${days} 天`}</td><td><div class="pc-progress"><div class="pc-progress-track"><div class="pc-progress-bar ${days<0?'danger':days<=2?'warn':''}" style="width:${rate}%"></div></div><span>${rate}%</span></div></td><td><span class="pc-status ${status}">${purchaseStatusText[status]}</span></td></tr>`}).join('')||'<tr><td colspan="10"><div class="empty">暂无到货跟踪记录</div></td></tr>'}
function renderPurchaseSuppliers(){if(!$('pcSupplierBody'))return;const map={};purchasePlans.forEach(p=>{if(p.status==='cancelled')return;map[p.supplier]??={supplier:p.supplier,count:0,qty:0,overdue:0,received:0};map[p.supplier].count++;map[p.supplier].qty+=p.qty;map[p.supplier].overdue+=(p.status==='overdue'||(p.status!=='received'&&pcPlanDaysTo(p)<0))?1:0;map[p.supplier].received+=p.received});const rows=Object.values(map).sort((a,b)=>b.qty-a.qty);$('pcSupplierBody').innerHTML=rows.map((r,i)=>{const rate=Math.max(82,98-i*3-r.overdue*8);return `<tr><td>${escapeHtml(r.supplier)}</td><td>${r.count}</td><td>${fmt(r.qty)}</td><td>${rate}%</td><td>${r.overdue?'<span class="pc-tag red">有逾期</span>':'<span class="pc-tag green">正常</span>'}</td></tr>`}).join('')||'<tr><td colspan="5"><div class="empty">暂无供应商记录</div></td></tr>';const urgent=purchasePlans.filter(p=>p.urgency==='urgent'&&p.status!=='received').slice(0,4),overdue=purchasePlans.filter(p=>p.status==='overdue'||(p.status!=='received'&&pcPlanDaysTo(p)<0)).slice(0,4),draft=purchasePlans.filter(p=>p.status==='draft').slice(0,3);const list=[...overdue.map(p=>({title:`${p.planNo} 已逾期`,meta:`${p.code} · ${p.supplier} · 最迟 ${pcDateText(p.latestDate)}`,tag:'red'})),...urgent.map(p=>({title:`${p.planNo} 加急采购`,meta:`${p.code} · 未到 ${fmt(Math.max(0,p.qty-p.received))}kg`,tag:'orange'})),...draft.map(p=>({title:`${p.planNo} 待提交`,meta:`请确认供应商、采购数量和最迟到货日期`,tag:'blue'}))].slice(0,6);$('pcReminderList').innerHTML=list.map(x=>`<div class="pc-mini-item"><div><div class="pc-mini-title">${escapeHtml(x.title)}</div><div class="pc-mini-meta">${escapeHtml(x.meta)}</div></div><span class="pc-tag ${x.tag}">${x.tag==='red'?'高风险':x.tag==='orange'?'加急':'待处理'}</span></div>`).join('')||'<div class="empty">暂无需要提醒的采购事项</div>'}
function renderPurchasePage(){if(!$('purchasePage'))return;renderPurchaseSummary();renderPurchasePlans()}
function pcPushPlanFromMaterial(m,qty,supplier,h=currentHorizon(),source='库存缺口'){let plan=purchasePlans.find(p=>p.code===m.code&&p.status==='draft');if(plan){plan.qty=Number(qty||plan.qty);plan.supplier=supplier||plan.supplier;plan.amount=Math.round(plan.qty*plan.unitPrice);plan.horizon=h;plan.source=source;plan.gap=gapOf(m,h,plan.planNo);plan.latestDate=purchaseSuggestionDeadlineDateOf(m,h);plan.expectedDate=plan.latestDate;reindexYarnRefs();savePurchasePlanToBackend(plan);return plan}plan=pcBuildPlan(m,purchasePlans.length,{qty,supplier,horizon:h,source,status:'draft'});purchasePlans.unshift(plan);reindexYarnRefs();savePurchasePlanToBackend(plan);return plan}

function pcNowText(){
const d=new Date(),pad=n=>String(n).padStart(2,'0');
return `${d.getFullYear()}/${pad(d.getMonth()+1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
function pcAddHoursText(value,hours){
const raw=String(value||pcNowText()).replaceAll('/','-').replace(' ','T');
const d=new Date(raw);
if(Number.isNaN(d.getTime()))return pcDateText(value||pcNowText());
d.setHours(d.getHours()+Number(hours||0));
const pad=n=>String(n).padStart(2,'0');
return `${d.getFullYear()}/${pad(d.getMonth()+1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}
function pcEnsurePlanAudit(plan){
if(Array.isArray(plan.changeLogs))return plan.changeLogs;
const logs=[{
  time:pcDateText(plan.generatedAt||pcPlanGeneratedAt(0)),
  operator:plan.operator||'—',
  field:'生成采购计划',
  oldValue:'—',
  newValue:`${fmt(plan.qty)} kg`,
  reason:plan.source||'库存缺口'
}];
const rank={draft:0,submitted:1,ordered:2,overdue:2,partial:3,received:4,cancelled:0}[plan.status]||0;
if(rank>=1)logs.push({time:pcAddHoursText(plan.generatedAt,1),operator:plan.operator||'—',field:'计划状态',oldValue:'待提交',newValue:'已提交',reason:'采购计划提交审批'});
if(rank>=2)logs.push({time:pcAddHoursText(plan.generatedAt,2),operator:'采购员',field:'生成采购订单',oldValue:'—',newValue:pcPurchaseOrderNoOf(plan),reason:'采购计划已下单'});
if(Number(plan.received||0)>0)logs.push({time:pcAddHoursText(plan.generatedAt,24),operator:'仓库员',field:'确认到货',oldValue:'0 kg',newValue:`${fmt(plan.received)} kg`,reason:'采购到货入库确认'});
if(plan.status==='received')logs.push({time:pcAddHoursText(plan.generatedAt,26),operator:'仓库员',field:'计划状态',oldValue:'部分到货',newValue:'已入库',reason:'采购数量已全部到货'});
if(plan.status==='cancelled')logs.push({time:pcAddHoursText(plan.generatedAt,2),operator:plan.operator||'—',field:'计划状态',oldValue:'待处理',newValue:'已取消',reason:'采购计划取消'});
plan.changeLogs=logs;
return logs;
}
function pcAppendChange(plan,field,oldValue,newValue,reason,operator=currentOperatorLabel()){
const logs=pcEnsurePlanAudit(plan);
logs.push({time:pcNowText(),operator,field,oldValue:String(oldValue??'—'),newValue:String(newValue??'—'),reason:reason||'业务调整'});
}
function pcOrdersOf(plan){
if(Array.isArray(plan.purchaseOrders)&&plan.purchaseOrders.length){
  return plan.purchaseOrders.map((o,index)=>({
    orderNo:o.orderNo||o.purchaseOrderNo||`${pcPurchaseOrderNoOf(plan)}-${index+1}`,
    documentDate:o.documentDate||plan.documentDate||'',
    supplier:o.supplier||plan.supplier,
    qty:Number(o.qty||0),
    received:Number(o.received||0),
    expectedDate:o.expectedDate||plan.expectedDate||plan.latestDate,
    status:o.status||plan.status
  }));
}
const orderNo=pcPurchaseOrderNoOf(plan);
if(orderNo==='—')return [];
return [{
  orderNo,
  documentDate:plan.documentDate||'',
  supplier:plan.supplier,
  qty:Number(plan.qty||0),
  received:Number(plan.received||0),
  expectedDate:plan.expectedDate||plan.latestDate,
  status:plan.status
}];
}
function pcRiskBeforePlan(material,h,planNo){
const days=Number(h)||7,demand=dailySeries(material,days),arrival=Array(days).fill(0);
effectiveTransitsOf(material,days).forEach(t=>{
  const offset=transitDeadlineDaysTo(t);
  if(offset>=0&&offset<days)arrival[offset]+=Math.max(0,Number(t.qty||0)-Number(t.received||0));
});
activePurchasePlansOf(material,days,planNo).forEach(p=>{
  const offset=purchasePlanEtaDaysTo(p);
  if(offset>=0&&offset<days)arrival[offset]+=Math.max(0,Number(p.qty||0)-Number(p.received||0));
});
let stock=availableOf(material,days),firstSafety=null,firstShort=null;
const points=demand.map((qty,index)=>{
  stock+=arrival[index];
  stock-=qty;
  if(firstSafety===null&&stock<material.safety)firstSafety=index;
  if(firstShort===null&&stock<0)firstShort=index;
  return {demand:qty,arrival:arrival[index],stock};
});
return {points,firstSafety,firstShort};
}
function pcAffectedWorkOrders(plan,material){
if(!material)return [];
const customers=['金华锦澜服饰','义乌意狼服饰','浙江华纺实业','杭州云裳科技','宁波嘉禾纺织'];
return horizonOrdersOf(material,Number(plan.horizon)||7).slice(0,6).map((item,index)=>({
  orderNo:item.task.orderNo,
  product:item.task.product||material.name,
  customer:customers[(index+material.code.length)%customers.length],
  qty:Number(item.task.qty||0),
  plannedUseDate:item.task.plannedUseDate,
  status:item.task.status||'计划排产',
  effect:index<2?'高':'一般'
}));
}
function pcTimelineOf(plan){
const rank={draft:0,submitted:1,ordered:2,overdue:2,partial:3,received:4,cancelled:0}[plan.status]||0;
const generated=pcDateText(plan.generatedAt||pcPlanGeneratedAt(0));
const orderNo=pcPurchaseOrderNoOf(plan);
const steps=[
  {name:'计划生成',done:true,time:generated,operator:plan.operator||'—',desc:`根据${plan.horizon}天库存缺口生成`},
  {name:'计划提交',done:rank>=1,time:rank>=1?pcAddHoursText(plan.generatedAt,1):'待处理',operator:rank>=1?(plan.operator||'—'):'—',desc:'提交采购部门确认'},
  {name:'采购下单',done:rank>=2,time:rank>=2?pcAddHoursText(plan.generatedAt,2):'待处理',operator:rank>=2?'采购员':'—',desc:rank>=2?`生成采购单 ${orderNo}`:'等待生成采购订单'},
  {name:'到货入库',done:Number(plan.received||0)>0,time:Number(plan.received||0)>0?pcAddHoursText(plan.generatedAt,24):'待处理',operator:Number(plan.received||0)>0?'仓库员':'—',desc:Number(plan.received||0)>0?`累计到货 ${fmt(plan.received)} kg`:'尚未到货'},
  {name:'计划完成',done:plan.status==='received',time:plan.status==='received'?pcAddHoursText(plan.generatedAt,26):'待处理',operator:plan.status==='received'?'仓库员':'—',desc:plan.status==='received'?'采购数量已全部入库':'等待全部到货'}
];
if(plan.status==='cancelled')steps.splice(1,0,{name:'计划取消',done:true,time:pcAddHoursText(plan.generatedAt,2),operator:plan.operator||'—',desc:'采购计划已取消，停止后续执行',cancelled:true});
return steps;
}

function openPcDetail(plan){
const material=materials.find(m=>m.code===plan.code),h=Number(plan.horizon)||7;
const orders=pcOrdersOf(plan),hasOrder=orders.length>0;
const orderedQty=orders.reduce((sum,o)=>sum+Number(o.qty||0),0);
const receivedQty=orders.reduce((sum,o)=>sum+Number(o.received||0),0);
const unreceivedQty=Math.max(0,orderedQty-receivedQty);
const coverageRate=plan.qty?Math.min(100,Math.round(orderedQty/plan.qty*100)):0;
const arrivalRate=orderedQty?Math.min(100,Math.round(receivedQty/orderedQty*100)):0;

const grossDemand=material?demandOf(material,h):Number(plan.demand||0);
const qualifiedStock=material?qualifiedOf(material):0;
const leftoverQty=material?Number(material.leftover||0):0;
const effectiveTransit=material?effectiveTransitOf(material,h):0;
const otherPending=material?pendingPurchaseOf(material,h,plan.planNo):0;
const safetyStock=material?Number(material.safety||0):0;
const calculatedGap=Math.max(0,grossDemand+safetyStock-qualifiedStock-leftoverQty-effectiveTransit-otherPending);
const roundingQty=Math.max(0,Number(plan.qty||0)-calculatedGap);
const risk=material?pcRiskBeforePlan(material,h,plan.planNo):{firstSafety:null,firstShort:null};
const shortageDate=risk.firstShort!==null?dateText(risk.firstShort,true):'无';
const safetyDate=risk.firstSafety!==null?dateText(risk.firstSafety,true):'无';
const affected=pcAffectedWorkOrders(plan,material);
const timeline=pcTimelineOf(plan);
const logs=pcEnsurePlanAudit(plan).slice().reverse();

let riskLevel='success',riskTitle='计划覆盖正常',riskDesc='当前采购数量能够覆盖测算缺口，且未发现明显的采购执行风险。';
if(plan.status==='cancelled'){
  riskLevel='danger';riskTitle='采购计划已取消';riskDesc='该计划不再计入计划到货保障，系统将重新计算对应纱线的采购缺口。';
}else if(!hasOrder){
  riskLevel='warning';riskTitle='尚未生成采购订单';riskDesc=`采购计划当前为“${purchaseStatusText[plan.status]}”，采购数量尚未形成有效采购订单。`;
}else if(risk.firstShort!==null&&pcDaysTo(plan.expectedDate||plan.latestDate)>risk.firstShort){
  riskLevel='danger';riskTitle='计划到货晚于断料日期';riskDesc=`计划到货日期为 ${pcDateText(plan.expectedDate||plan.latestDate)}，晚于预计断料日期 ${shortageDate}，可能影响 ${affected.length} 个排产工单。`;
}else if(Number(plan.qty||0)<calculatedGap){
  riskLevel='danger';riskTitle='采购数量不足以覆盖缺口';riskDesc=`当前建议采购 ${fmt(plan.qty)} kg，测算净需求缺口为 ${fmt(calculatedGap)} kg，仍差 ${fmt(calculatedGap-plan.qty)} kg。`;
}else if(plan.urgency==='urgent'||pcDaysTo(plan.latestDate)<=2){
  riskLevel='warning';riskTitle='采购时效较紧';riskDesc=`最迟到货日期为 ${pcDateText(plan.latestDate)}，请优先确认供应商交期和到货进度。`;
}

const orderRows=orders.map((o,index)=>{
  const remain=Math.max(0,o.qty-o.received),rate=o.qty?Math.min(100,Math.round(o.received/o.qty*100)):0;
  return `<tr>
    <td>${index+1}</td>
    <td><b>${escapeHtml(o.orderNo)}</b></td>
    <td>${o.documentDate?pcDateText(o.documentDate):'—'}</td>
    <td>${escapeHtml(o.supplier)}</td>
    <td class="number">${fmt(o.qty)} kg</td>
    <td class="number">${fmt(o.received)} kg</td>
    <td class="number">${fmt(remain)} kg</td>
    <td>${pcDateText(o.expectedDate)}</td>
    <td><div class="pc-progress"><div class="pc-progress-track"><div class="pc-progress-bar ${o.status==='overdue'?'danger':''}" style="width:${rate}%"></div></div><span>${rate}%</span></div></td>
    <td><span class="pc-status ${pcStatusClass(o.status)}">${purchaseStatusText[o.status]||o.status}</span></td>
  </tr>`;
}).join('');

const affectedRows=affected.map((o,index)=>`<tr>
  <td>${index+1}</td>
  <td>${escapeHtml(o.orderNo)}</td>
  <td>${escapeHtml(o.product)}</td>
  <td>${escapeHtml(o.customer)}</td>
  <td class="number">${fmt(o.qty)} kg</td>
  <td>${pcDateText(o.plannedUseDate)}</td>
  <td><span class="pc-tag ${o.effect==='高'?'red':'blue'}">${o.effect}影响</span></td>
  <td>${escapeHtml(o.status)}</td>
</tr>`).join('');

const timelineHtml=timeline.map((step,index)=>`<div class="pc-timeline-item ${step.done?'done':'pending'} ${step.cancelled?'cancelled':''}">
  <div class="pc-timeline-rail"><span class="pc-timeline-dot">${step.done?'✓':index+1}</span></div>
  <div class="pc-timeline-content">
    <div class="pc-timeline-title">${escapeHtml(step.name)} <span>${escapeHtml(step.time)}</span></div>
    <div class="pc-timeline-desc">${escapeHtml(step.desc)} · 操作人：${escapeHtml(step.operator)}</div>
  </div>
</div>`).join('');

const logRows=logs.map(log=>`<tr>
  <td>${escapeHtml(log.time)}</td>
  <td>${escapeHtml(log.operator)}</td>
  <td>${escapeHtml(log.field)}</td>
  <td>${escapeHtml(log.oldValue)}</td>
  <td>${escapeHtml(log.newValue)}</td>
  <td>${escapeHtml(log.reason)}</td>
</tr>`).join('');

currentMaterial=plan;
$('drawerTitle').textContent='采购计划详情';
$('drawerSub').textContent=`${plan.planNo} · ${plan.code} · ${plan.name}`;
$('drawerBody').innerHTML=`
  <div class="pc-detail-sections">
    <div class="pc-detail-overview">
      <div><span>计划采购</span><b>${fmt(plan.qty)} kg</b></div>
      <div><span>测算缺口</span><b class="${calculatedGap?'negative':''}">${fmt(calculatedGap)} kg</b></div>
      <div><span>已下单</span><b>${fmt(orderedQty)} kg</b></div>
      <div><span>已到货</span><b>${fmt(receivedQty)} kg</b></div>
      <div><span>计划覆盖率</span><b>${coverageRate}%</b></div>
      <div><span>到货完成率</span><b>${arrivalRate}%</b></div>
    </div>

    <div class="pc-detail-risk ${riskLevel}">
      <div class="pc-detail-risk-icon">${riskLevel==='danger'?'!':riskLevel==='warning'?'!':'✓'}</div>
      <div>
        <div class="pc-detail-risk-title">${escapeHtml(riskTitle)}</div>
        <div class="pc-detail-risk-desc">${escapeHtml(riskDesc)}</div>
      </div>
    </div>

    <section class="pc-detail-card">
      <div class="pc-detail-section-head">
        <div>
          <div class="pc-detail-section-title">采购计划信息</div>
          <div class="pc-detail-section-subtitle">记录采购建议、计划来源和执行要求</div>
        </div>
        <span class="pc-status ${pcStatusClass(plan.status)}">${purchaseStatusText[plan.status]}</span>
      </div>
      <div class="detail-grid pc-detail-grid">
        <div class="detail-label">计划号</div>
        <div class="detail-value">${escapeHtml(plan.planNo)}</div>
        <div class="detail-label">计划来源</div>
        <div class="detail-value">${escapeHtml(plan.source)}</div>

        <div class="detail-label">生成计划时间</div>
        <div class="detail-value">${pcDateText(plan.generatedAt||pcPlanGeneratedAt(0))}</div>
        <div class="detail-label">操作人</div>
        <div class="detail-value">${escapeHtml(plan.operator||'—')}</div>

        <div class="detail-label">纱线编码</div>
        <div class="detail-value">${escapeHtml(plan.code)}</div>
        <div class="detail-label">纱线名称</div>
        <div class="detail-value">${escapeHtml(plan.name)}</div>

        <div class="detail-label">规格</div>
        <div class="detail-value">${escapeHtml(plan.spec)}</div>
        <div class="detail-label">预测周期</div>
        <div class="detail-value">未来 ${plan.horizon} 天</div>

        <div class="detail-label">建议采购数量</div>
        <div class="detail-value"><b>${fmt(plan.qty)} kg</b></div>
        <div class="detail-label">最迟到货日期</div>
        <div class="detail-value">${pcDateText(plan.latestDate)}</div>

        <div class="detail-label">建议供应商</div>
        <div class="detail-value">${escapeHtml(plan.supplier)}</div>
        <div class="detail-label">紧急程度</div>
        <div class="detail-value">${plan.urgency==='urgent'?'<span class="pc-tag red">加急</span>':'<span class="pc-tag blue">常规</span>'}</div>

        <div class="detail-label">备注</div>
        <div class="detail-value full-row">${escapeHtml(plan.remark||'—')}</div>
      </div>
    </section>

    <section class="pc-detail-card">
      <div class="pc-detail-section-head">
        <div>
          <div class="pc-detail-section-title">计划测算依据</div>
          <div class="pc-detail-section-subtitle">说明采购数量的计算来源，便于采购人员复核</div>
        </div>
        <span class="pc-tag blue">未来 ${h} 天</span>
      </div>
      <div class="pc-basis-grid">
        <div><span>毛需求量</span><b>${fmt(grossDemand)} kg</b></div>
        <div><span>合格在库库存</span><b>${fmt(qualifiedStock)} kg</b></div>
        <div><span>可用筒脚料</span><b>${fmt(leftoverQty)} kg</b></div>
        <div><span>有效采购待到</span><b>${fmt(effectiveTransit)} kg</b></div>
        <div><span>其他已下单未到货</span><b>${fmt(otherPending)} kg</b></div>
        <div><span>目标安全库存</span><b>${fmt(safetyStock)} kg</b></div>
        <div><span>净需求缺口</span><b class="negative">${fmt(calculatedGap)} kg</b></div>
        <div><span>取整/包装调整</span><b>${fmt(roundingQty)} kg</b></div>
      </div>
      <div class="pc-basis-formula">
        净需求缺口 ＝ 毛需求量 ＋ 安全库存 − 合格在库库存 − 可用筒脚料 − 有效采购待到 − 其他已下单未到货
      </div>
      <div class="pc-basis-risk-dates">
        <span>首次低于安全库存：<b>${safetyDate}</b></span>
        <span>预计断料日期：<b class="${risk.firstShort!==null?'negative':''}">${shortageDate}</b></span>
      </div>
    </section>

    <section class="pc-detail-card">
      <div class="pc-detail-section-head">
        <div>
          <div class="pc-detail-section-title">关联采购订单</div>
          <div class="pc-detail-section-subtitle">支持一条采购计划关联一张或多张采购订单</div>
        </div>
        <span class="pc-status ${hasOrder?pcStatusClass(plan.status):'draft'}">${hasOrder?`${orders.length} 张采购单`:'待生成'}</span>
      </div>
      ${hasOrder?`
      <div class="pc-order-summary">
        <span>计划采购 <b>${fmt(plan.qty)} kg</b></span>
        <span>已下单 <b>${fmt(orderedQty)} kg</b></span>
        <span>已到货 <b>${fmt(receivedQty)} kg</b></span>
        <span>未到货 <b>${fmt(unreceivedQty)} kg</b></span>
      </div>
      <div class="pc-detail-table-wrap">
        <table class="data-table pc-detail-table">
          <thead><tr><th>序号</th><th>采购单号</th><th>单据日期</th><th>供应商</th><th>采购数量</th><th>已到货</th><th>未到货</th><th>计划到货</th><th>到货进度</th><th>状态</th></tr></thead>
          <tbody>${orderRows}</tbody>
        </table>
      </div>`:`
      <div class="pc-order-empty">
        <div class="pc-order-empty-icon">单</div>
        <div class="pc-order-empty-title">尚未生成采购订单</div>
        <div class="pc-order-empty-desc">当前采购计划仍处于“${purchaseStatusText[plan.status]||'待处理'}”状态，提交并下单后将在此展示关联采购订单。</div>
      </div>`}
    </section>

    <details class="pc-detail-fold" open>
      <summary>
        <div><b>受影响订单与工单</b><span>当前纱线需求关联的排产任务</span></div>
        <em>${affected.length} 项</em>
      </summary>
      <div class="pc-detail-fold-body">
        ${affected.length?`<div class="pc-impact-summary">当前缺口可能影响 <b>${affected.length}</b> 个排产工单，最早计划用料日期为 <b>${pcDateText(affected[0].plannedUseDate)}</b>。</div>
        <div class="pc-detail-table-wrap"><table class="data-table pc-detail-table"><thead><tr><th>序号</th><th>工单号</th><th>产品</th><th>客户</th><th>用纱数量</th><th>计划用料日期</th><th>影响程度</th><th>排产状态</th></tr></thead><tbody>${affectedRows}</tbody></table></div>`:'<div class="pc-order-empty"><div class="pc-order-empty-title">暂无关联排产工单</div></div>'}
      </div>
    </details>

    <details class="pc-detail-fold">
      <summary>
        <div><b>采购执行时间轴</b><span>从计划生成到全部到货的处理过程</span></div>
        <em>${timeline.filter(x=>x.done).length}/${timeline.length}</em>
      </summary>
      <div class="pc-detail-fold-body">
        <div class="pc-timeline">${timelineHtml}</div>
      </div>
    </details>

    <details class="pc-detail-fold">
      <summary>
        <div><b>计划变更记录</b><span>记录数量、供应商、日期和状态等业务变化</span></div>
        <em>${logs.length} 条</em>
      </summary>
      <div class="pc-detail-fold-body">
        <div class="pc-detail-table-wrap"><table class="data-table pc-detail-table"><thead><tr><th>操作时间</th><th>操作人</th><th>变更内容</th><th>原值</th><th>新值</th><th>变更原因</th></tr></thead><tbody>${logRows}</tbody></table></div>
      </div>
    </details>

    
  </div>
`;
$('drawerMask').classList.add('open');
}
function openPcEdit(plan){resetActionModal();modalAction='pcEdit';currentMaterial=plan;$('modalTitle').textContent='编辑采购计划';$('modalBody').innerHTML=`<div class="pc-edit-grid"><div class="form-label">计划号</div><div class="form-control full"><input value="${plan.planNo}" disabled></div><div class="form-label">纱线</div><div class="form-control full"><input value="${plan.code} · ${plan.spec}" disabled></div><div class="form-label">供应商</div><div class="form-control"><select id="pcEditSupplier">${[...new Set([plan.supplier,...knownSuppliers()].filter(Boolean))].map(s=>`<option ${s===plan.supplier?'selected':''}>${escapeHtml(s)}</option>`).join('')}</select></div><div class="form-label">采购数量</div><div class="form-control"><input id="pcEditQty" type="number" min="0" step="100" value="${plan.qty}"></div><div class="form-label">最迟到货</div><div class="form-control"><input id="pcEditLatest" type="date" value="${plan.latestDate}"></div><div class="form-label">紧急度</div><div class="form-control"><select id="pcEditUrgency"><option value="normal" ${plan.urgency==='normal'?'selected':''}>常规</option><option value="urgent" ${plan.urgency==='urgent'?'selected':''}>加急</option></select></div><div class="form-label">备注</div><div class="form-control full"><textarea id="pcEditRemark">${escapeHtml(plan.remark)}</textarea></div></div>`;$('modalMask').classList.add('open')}
// 到货保存需要等待后端返回结果，因此这里必须声明为异步函数。
async function pcHandleAction(action,planNo){
const plan=purchasePlans.find(p=>p.planNo===planNo);
if(!plan)return;
pcEnsurePlanAudit(plan);
if(action==='detail')return openPcDetail(plan);
if(action==='edit')return openPcEdit(plan);
if(action==='cancel'){
  if(!confirm(`确认取消采购计划 ${plan.planNo} 吗？`))return;
  const oldStatus=purchaseStatusText[plan.status]||plan.status;
  plan.status='cancelled';
  pcAppendChange(plan,'计划状态',oldStatus,'已取消','用户取消采购计划');
  if(!await updatePurchasePlanToBackend(plan))return;
  toast('采购计划已取消');
}
if(action==='submit'){
  const oldStatus=purchaseStatusText[plan.status]||plan.status;
  plan.status='submitted';
  pcAppendChange(plan,'计划状态',oldStatus,'已提交','采购计划提交审批');
  if(!await updatePurchasePlanToBackend(plan))return;
  toast('已提交采购计划');
}
if(action==='order'){
  const oldStatus=purchaseStatusText[plan.status]||plan.status;
  const oldOrder=plan.purchaseOrderNo||'—';
  plan.status='ordered';
  plan.purchaseOrderNo=plan.purchaseOrderNo||`PO${String(plan.planNo||'').replace(/\D/g,'').slice(-10)}`;
  plan.documentDate=plan.documentDate||pcPlanDate(0);
  plan.orderDate=plan.documentDate;
  pcAppendChange(plan,'计划状态',oldStatus,'已下单','采购计划转采购订单');
  if(!await updatePurchasePlanToBackend(plan))return;
  if(oldOrder==='—')pcAppendChange(plan,'采购单号','—',plan.purchaseOrderNo,'系统生成采购订单');
  toast('已生成采购订单');
}
if(action==='receive'){
  if(purchasePlanUpdating.has(plan.planNo))return;
  const remain=Math.max(0,Number(plan.qty||0)-Number(plan.received||0));
  if(remain<=0){plan.received=Number(plan.qty||0);plan.status='received';renderPurchasePage();return toast('该采购计划已全部到货');}
  const qty=Math.max(0,Math.min(remain,Math.round(remain*.65/10)*10||remain));
  purchasePlanUpdating.add(plan.planNo);
  const saved=await receivePurchasePlanToBackend(plan.planNo,qty);
  purchasePlanUpdating.delete(plan.planNo);
  if(!saved)return;
  // 成功后重新从后端读取四类数据，库存和采购进度以数据库结果为准。
  await loadYarnFromBackend(false);
  toast(`已确认到货 ${fmt(qty)} kg`);
}
renderPurchasePage();
renderInventory();
renderForecast();
refreshOpenProcurementDrawer(plan);
}
function pcGenerateFromGaps(){const h=Number($('pcHorizonFilter')?.value||currentHorizon());let count=0,total=0;materials.filter(m=>gapOf(m,h)>0).forEach(m=>{const qty=Math.ceil(gapOf(m,h)/100)*100;pcPushPlanFromMaterial(m,qty,m.supplier,h,'库存缺口');count++;total+=qty});renderPurchasePage();toast(`已从库存缺口生成/更新 ${count} 条采购计划，合计 ${fmt(total)} kg`)}
function apsNormalizeDate(value){const raw=String(value||'').replaceAll('/','-');const match=raw.match(/\d{4}-\d{2}-\d{2}/);return match?match[0]:isoDate(addDays(todayStart(),Math.max(1,currentHorizon()-1)))}
function apsUpsertTrialDemands(payload={}){
  const versionNo=payload.versionNo||`TRIAL-${Date.now()}`,rows=Array.isArray(payload.demands)?payload.demands:[];
  materials.forEach(material=>{material.apsTrialDemands=(material.apsTrialDemands||[]).filter(row=>row.phase==='formal'||row.versionNo===versionNo)});
  let count=0,shortageCount=0;
  rows.forEach(row=>{
    const material=materials.find(item=>item.code===row.code);if(!material)return;
    const plannedUseDate=apsNormalizeDate(row.plannedUseDate||row.latestArrivalDate),latestArrivalDate=apsNormalizeDate(row.latestArrivalDate||row.plannedUseDate);
    const task={orderNo:row.orderNo||row.chainId||'计划需求',batchNo:row.batchNo||'',chainId:row.chainId||'',versionNo,product:row.product||material.name,use:row.use||'计划原纱需求',qty:Math.max(0,Number(row.qty||0)),shortageKg:Math.max(0,Number(row.shortageKg||0)),supplyShortageKg:Math.max(0,Number(row.supplyShortageKg||0)),plannedUseDate,latestArrivalDate,status:row.status==='现货满足'?'计划需求 · 现货满足':row.status==='采购保障'?`计划需求 · 采购保障`:`计划缺口已推送`,phase:'trial',updatedAt:new Date().toLocaleString('zh-CN',{hour12:false})};
    material.apsTrialDemands=material.apsTrialDemands||[];
    const index=material.apsTrialDemands.findIndex(item=>item.chainId===task.chainId);
    if(index>=0)material.apsTrialDemands[index]=task;else material.apsTrialDemands.push(task);
    count++;if(task.shortageKg>0){shortageCount++;const noticeId=`APS-YARN-${task.chainId}`,existing=noticeItems.find(item=>item.id===noticeId),notice={id:noticeId,type:'inventory',level:'urgent',title:`${material.spec}计划现货缺口 ${fmt(task.shortageKg)} kg`,desc:`${task.orderNo}${task.batchNo?` / ${task.batchNo}`:''} 已完成排产计算，正式排产前须在 ${task.latestArrivalDate.replaceAll('-','/')} 前采购入库并转为现货满足。`,ref:material.code,time:'刚刚',read:false,actionLabel:'查看库存预警',target:'inventory',tab:'inventory'};if(existing)Object.assign(existing,notice,{updates:Number(existing.updates||1)+1});else noticeItems.unshift(notice)}
  });
  renderInventory();renderForecast();renderNoticeCenter();
  window.dispatchEvent(new CustomEvent('xinlan:yarn-trial-demand-updated',{detail:{versionNo,count,shortageCount}}));
  return {versionNo,count,shortageCount};
}
function apsMarkFormal(versionNo,chainIds=[]){const ids=new Set(chainIds||[]);let count=0;materials.forEach(material=>(material.apsTrialDemands||[]).forEach(task=>{if(task.versionNo===versionNo&&(!ids.size||ids.has(task.chainId))){task.phase='formal';task.status='正式排产 · 已预占';task.shortageKg=0;task.supplyShortageKg=0;count++}}));renderInventory();renderForecast();return {versionNo,count}}
function apsEnsurePlanReturnBar(){
  const view=root.querySelector('.yarn-view');if(!view)return null;
  let bar=root.getElementById('apsPlanReturnBar');
  if(!bar){
    bar=nativeDocument.createElement('div');bar.id='apsPlanReturnBar';bar.className='aps-plan-return-bar';
    bar.innerHTML='<button type="button" id="apsBackToPlanBtn">← 返回排产总览</button><span id="apsPlanReturnSource"></span>';
    view.insertBefore(bar,view.firstChild);
    bar.querySelector('#apsBackToPlanBtn')?.addEventListener('click',()=>{
      const context=apsPlanFocusContext?.returnContext||{};
      apsPlanFocusContext=null;apsEnsurePlanReturnBar();
      window.XinlanPlanYarnBridge?.returnFromInventory?.(context);
    });
  }
  const source=bar.querySelector('#apsPlanReturnSource');
  const visible=!!apsPlanFocusContext?.returnContext;
  bar.classList.toggle('show',visible);
  if(source)source.textContent=visible?`来源：${apsPlanFocusContext.orderNo||'生产订单'}${apsPlanFocusContext.batchNo?` · ${apsPlanFocusContext.batchNo}`:''} · 原纱采购与到货`:'';
  return bar;
}
function apsRequiredHorizon(latestAt){
  const text=String(latestAt||'').replaceAll('/','-').slice(0,10);if(!/^\d{4}-\d{2}-\d{2}$/.test(text))return currentHorizon();
  const days=Math.max(0,Math.floor(daySerial(parseDateOnly(text))-daySerial(todayStart())))+1;
  if(days<=7)return 7;if(days<=14)return 14;return 30;
}
function apsGetSupplyDetail(payload={}){
  const code=String(payload.code||''),material=materials.find(item=>item.code===code);if(!material)return {found:false,code};
  const latestAt=String(payload.latestAt||'').replaceAll('-','/');
  const deadlineText=String(payload.latestAt||'').replaceAll('/','-').slice(0,10),deadlineDays=/^\d{4}-\d{2}-\d{2}$/.test(deadlineText)?Math.max(0,Math.floor(daySerial(parseDateOnly(deadlineText))-daySerial(todayStart()))):currentHorizon()-1;
  const detailHorizon=Math.max(currentHorizon(),deadlineDays+1);
  const task=(material.apsTrialDemands||[]).find(row=>row.chainId===payload.chainId)||(material.apsTrialDemands||[]).find(row=>row.orderNo===payload.orderNo)||null;
  const transitRows=transits.filter(row=>row.code===code&&row.status!=='received').map(row=>({type:'采购待到',no:row.po,supplier:row.supplier,qty:Number(row.qty||0),received:Number(row.received||0),remaining:Math.max(0,Number(row.qty||0)-Number(row.received||0)),eta:transitDateText(row,true),latest:pcDateText(row.latestDate||row.eta),status:transitText[row.status]||row.status}));
  const purchaseRows=(purchasePlans||[]).filter(row=>row.code===code&&row.status!=='cancelled').map(row=>({type:'采购',no:row.planNo,po:pcPurchaseOrderNoOf(row),supplier:row.supplier,qty:Number(row.qty||0),received:Number(row.received||0),remaining:Math.max(0,Number(row.qty||0)-Number(row.received||0)),eta:pcDateText(row.expectedDate||row.latestDate),latest:pcDateText(row.latestDate),status:purchaseInventoryStatusText[row.status]||purchaseStatusText[row.status]||row.status}));
  return {found:true,code,name:material.name,spec:material.spec,supplier:material.supplier,stock:Number(material.stock||0),leftover:Number(material.leftover||0),available:Number(availableOf(material,detailHorizon)||0),safety:Number(material.safety||0),demandKg:Number(payload.demandKg||task?.qty||0),latestAt:latestAt||task?.latestArrivalDate?.replaceAll('-','/')||'',status:payload.status||task?.status||'',transits:transitRows,purchases:purchaseRows};
}
function apsFocusDemand(payload={}){
  const code=String(payload.code||''),material=materials.find(item=>item.code===code);
  if(!material)return {found:false,code};
  apsPlanFocusContext={...payload,code};
  apsEnsurePlanReturnBar();
  const requiredHorizon=apsRequiredHorizon(payload.latestAt);
  if(currentHorizon()<requiredHorizon){['horizonFilter','defaultHorizon','pcHorizonFilter'].forEach(id=>{if($(id))$(id).value=String(requiredHorizon)});}
  $('searchInput').value=code;
  $('searchInputClear').classList.add('show');
  $('typeFilter').value='';$('supplierFilter').value='';$('statusFilter').value='';
  onlyRisk=false;inventoryPage=1;
  renderInventory();
  setTimeout(()=>{
    const marker=[...document.querySelectorAll('[data-code]')].find(node=>node.dataset.code===code),row=marker&&marker.closest('tr');
    if(row){row.classList.add('aps-yarn-focus-row');row.scrollIntoView({block:'center',behavior:'smooth'});}
    openDrawer(material);
    const drawer=root.getElementById('drawerBody');
    if(drawer&&payload.chainId){
      const candidates=[...drawer.querySelectorAll('tr')],target=candidates.find(node=>node.textContent.includes(payload.chainId)||node.textContent.includes(payload.orderNo||''));
      if(target){target.classList.add('aps-yarn-focus-row');setTimeout(()=>target.scrollIntoView({block:'center',behavior:'smooth'}),80);}
    }
  },40);
  return {found:true,code,chainId:payload.chainId||'',horizon:currentHorizon()};
}
window.XinlanYarnInventoryBridge={upsertTrialDemands:apsUpsertTrialDemands,markFormal:apsMarkFormal,focusDemand:apsFocusDemand,getSupplyDetail:apsGetSupplyDetail,clearPlanContext:()=>{apsPlanFocusContext=null;apsEnsurePlanReturnBar()},getDemands:()=>materials.flatMap(material=>(material.apsTrialDemands||[]).map(row=>({code:material.code,spec:material.spec,...row})))};
const inventoryTabText={inventory:'库存预警',transit:'采购待到',leftover:'筒脚料库存',rules:'预警规则'};
function setSidebarActive(page,tab='inventory'){
  document.querySelectorAll('[data-page-target]').forEach(item=>{
    const isInventoryRoot=item.dataset.inventoryRoot==='true';
    const inventoryTab=item.dataset.inventoryTab;
    let active=false;
    if(page==='inventory'){
      active=isInventoryRoot || (!!inventoryTab && inventoryTab===tab && !isInventoryRoot);
    }else{
      active=item.dataset.pageTarget===page;
    }
    item.classList.toggle('active',active);
  });
}
function showYarnInventoryTab(tab='inventory'){
  tab=tab||'inventory';
  document.querySelectorAll('.yarn-view [data-pane]').forEach(p=>p.classList.toggle('active',p.dataset.pane===tab));
  const dash=$('inventoryStickyDashboard');
  if(dash)dash.style.display=(tab==='inventory')?'':'none';
  const tag=$('yarnPageTagText');
  if(tag)tag.textContent=`纱线安全库存 / ${inventoryTabText[tab]||'库存预警'}`;

  const moduleCopy={
    inventory:{
      title:'库存预警',
      subtitle:'联动排产需求、可用库存、计划到货保障与安全库存，滚动识别紧缺、紧张和采购缺口，辅助计划与采购及时处置。'
    },
    transit:{
      title:'采购待到',
      subtitle:'采购单数量、分批计划到货和实际到货状态来源ERP同步；APS不判断运输状态，采购待到仅用于未来供应保障与风险测算。'
    },
    leftover:{
      title:'筒脚料库存',
      subtitle:'筒脚料退回、检验和可利用数量来源ERP同步；APS仅查询，并将合格数量纳入库存与采购缺口测算。'
    },
    rules:{
      title:'预警规则',
      subtitle:'维护预测周期、预警阈值及库存联动口径，统一控制库存状态、计划到货保障和采购建议的计算规则。'
    }
  };
  const copy=moduleCopy[tab]||moduleCopy.inventory;
  const title=$('inventoryModuleTitle');
  const subtitle=$('inventoryModuleSubtitle');
  if(title)title.textContent=copy.title;
  if(subtitle)subtitle.textContent=copy.subtitle;
  const sourceBadge=$('inventorySourceBadge');
  if(sourceBadge){
    const isErpReadOnly=tab==='transit'||tab==='leftover';
    sourceBadge.hidden=!isErpReadOnly;
    sourceBadge.textContent=isErpReadOnly?'ERP同步 · 只读':'';
  }
  const head=document.querySelector('.inventory-module-head');
  if(head)head.classList.toggle('actions-hidden',tab!=='inventory');

  if(tab==='inventory')renderInventory();
  if(tab==='transit')renderTransits();
  if(tab==='leftover')renderLeftovers();
}
function showModulePage(page,inventoryTab){
  const main=$('mainPanel');
  if(!main)return;
  if(page==='purchase'){
    main.classList.add('purchase-mode');
    setSidebarActive('purchase');
    renderPurchasePage();
    return;
  }
  main.classList.remove('purchase-mode');
  const tab=inventoryTab||'inventory';
  setSidebarActive('inventory',tab);
  showYarnInventoryTab(tab);
}
function applyShellMode(mode){
  const allowed=new Set(['inventory','transit','leftover','purchase']);
  const requested=mode||host?.dataset?.initialMode||'inventory';
  const resolved=allowed.has(requested)?requested:'inventory';
  if(host){
    host.dataset.initialMode=resolved;
    host.dataset.currentMode=resolved;
  }
  if(resolved==='purchase')showModulePage('purchase');
  else if(resolved==='transit')showModulePage('inventory','transit');
  else if(resolved==='leftover')showModulePage('inventory','leftover');
  else showModulePage('inventory','inventory');
}
window.XinlanYarnPurchase={
  setMode:mode=>applyShellMode(mode),
  getMode:()=>host?.dataset?.currentMode||host?.dataset?.initialMode||'inventory'
};
host?.addEventListener('xinlan:set-mode',event=>applyShellMode(event.detail?.mode));
function bindPurchaseEvents(){
if(!$('purchasePage'))return;
document.querySelectorAll('[data-page-target]').forEach(item=>item.addEventListener('click',()=>showModulePage(item.dataset.pageTarget,item.dataset.inventoryTab||'inventory')));
document.querySelectorAll('.menu-item:not([data-page-target])').forEach(item=>item.addEventListener('click',()=>toast('该功能暂未开放')));
['pcSearch','pcStatusFilter','pcSupplierFilter','pcUrgencyFilter'].forEach(id=>$(id)?.addEventListener(id==='pcSearch'?'input':'change',renderPurchasePage));
$('pcHorizonFilter')?.addEventListener('change',e=>{syncHorizon(e.target.value,'pcHorizonFilter');renderPurchasePage()});
$('pcResetBtn')?.addEventListener('click',()=>{$('pcSearch').value='';$('pcStatusFilter').value='';$('pcSupplierFilter').value='';$('pcUrgencyFilter').value='';pcOnlyUrgent=false;$('pcOnlyUrgentBtn').textContent='仅看加急';renderPurchasePage()});
$('pcOnlyUrgentBtn')?.addEventListener('click',()=>{pcOnlyUrgent=!pcOnlyUrgent;$('pcOnlyUrgentBtn').textContent=pcOnlyUrgent?'查看全部':'仅看加急';renderPurchasePage()});
$('pcGenerateBtn')?.addEventListener('click',pcGenerateFromGaps);
$('pcSyncBtn')?.addEventListener('click',()=>toast('已同步采购订单、供应商发货和到货状态'));
$('pcBatchSubmitBtn')?.addEventListener('click',()=>{const drafts=pcFilteredPlans().filter(p=>p.status==='draft');drafts.forEach(p=>{p.status='submitted'});renderPurchasePage();toast(`已批量提交 ${drafts.length} 条采购计划`)});
$('pcPlanBody')?.addEventListener('click',e=>{const a=e.target.closest('[data-pc-action]');if(a)void pcHandleAction(a.dataset.pcAction,a.dataset.plan)});
$('pcExportBtn')?.addEventListener('click',()=>downloadCsv([['计划号','采购单','单据日期','纱线编码','品名','规格','来源','周期','采购数量','已到货','供应商','最迟到货','状态'],...purchasePlans.map(p=>[p.planNo,pcPurchaseOrderNoOf(p),p.documentDate?pcDateText(p.documentDate):'',p.code,p.name,p.spec,p.source,`未来${p.horizon}天`,p.qty,p.received,p.supplier,pcDateText(p.latestDate),purchaseStatusText[p.status]])],'采购计划管理.csv'));
}
function closeModal(){$('modalMask').classList.remove('open');resetActionModal()}
function renderForecast(){}
function renderTransits(){const kw=$('transitSearch').value.trim().toLowerCase(),st=$('transitStatus').value,all=transits.filter(t=>(!kw||[t.po,t.code,t.supplier].join(' ').toLowerCase().includes(kw))&&(!st||t.status===st)),data=transitPager.slice(all);$('transitBody').innerHTML=data.length?data.map(t=>{const m=materials.find(x=>x.code===t.code);return `<tr><td class="number">${all.indexOf(t)+1}</td><td>${t.po}${t.line?`-${t.line}`:""}</td><td><span class="code-link">${t.code}</span></td><td>${m?.spec||''}</td><td>${t.supplier}</td><td>${fmt(t.qty)} kg</td><td>${fmt(t.received)} kg</td><td>${transitDateText(t,true)}</td><td>${daysUntilEta(t)} 天</td><td><span class="stock-status ${t.status==='delayed'?'shortage':t.status==='received'?'sufficient':'tight'}">${transitText[t.status]}</span></td></tr>`}).join(''):'<tr><td colspan="10"><div class="empty">没有符合条件的ERP采购待到记录</div></td></tr>'}
function leftoverDateText(x){const d=parseDateOnly(x&&x.snapshotAt);return isNaN(d.getTime())?'—':`${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')}`}
function renderLeftovers(){const q=($('leftoverSearch')?.value||'').toLowerCase();const all=leftovers.filter(x=>{const m=materials.find(m=>m.code===x.code);return !q||[x.no,x.code,m?.spec,x.order,x.result].join(' ').toLowerCase().includes(q)}),data=leftoverPager.slice(all);$('leftoverBody').innerHTML=data.length?data.map(x=>{const m=materials.find(m=>m.code===x.code);return `<tr><td class="number">${all.indexOf(x)+1}</td><td>${x.no}</td><td>${x.code}</td><td>${m?.spec||''}</td><td>${fmt(x.qty)} kg</td><td><span class="stock-status sufficient">${x.result}</span></td><td>${fmt(x.available)} kg</td><td>${leftoverDateText(x)}</td><td>${x.order||'—'}</td></tr>`}).join(''):'<tr><td colspan="9"><div class="empty">没有符合条件的ERP筒脚料记录</div></td></tr>'}
function downloadCsv(rows,name){const blob=new Blob(['\ufeff'+rows.map(r=>r.map(v=>`"${String(v??'').replaceAll('"','""')}"`).join(',')).join('\n')],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
function syncHorizon(v,source){['horizonFilter','defaultHorizon','pcHorizonFilter'].forEach(id=>{if($(id)&&id!==source)$(id).value=String(v)});renderInventory();renderForecast();if(typeof renderPurchasePage==='function')renderPurchasePage();if(currentMaterial&&$('drawerMask').classList.contains('open')&&currentMaterial.code)openDrawer(currentMaterial)}
function syncSupplierFilterOptions(){const select=$('supplierFilter');if(!select)return;select.querySelectorAll('option:not(:first-child)').forEach(el=>el.remove());knownSuppliers().forEach(s=>select.insertAdjacentHTML('beforeend',`<option>${escapeHtml(s)}</option>`))}
syncSupplierFilterOptions();
document.querySelectorAll('[data-tab]').forEach(btn=>btn.addEventListener('click',()=>{const panel=btn.closest('.panel');if(!panel)return;panel.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x===btn));panel.querySelectorAll('[data-pane]').forEach(p=>p.classList.toggle('active',p.dataset.pane===btn.dataset.tab));if(btn.dataset.tab==='forecast'&&typeof renderForecast==='function')renderForecast();if(btn.dataset.tab==='transit')renderTransits();if(btn.dataset.tab==='leftover')renderLeftovers()}));
['searchInput','typeFilter','supplierFilter','statusFilter'].forEach(id=>$(id).addEventListener(id==='searchInput'?'input':'change',()=>{inventoryPage=1;if(id==='searchInput'){$('searchInputClear').classList.toggle('show',!!$('searchInput').value.trim())}renderInventory()}));$('searchInputClear').addEventListener('click',()=>{$('searchInput').value='';$('searchInputClear').classList.remove('show');inventoryPage=1;renderInventory()});$('horizonFilter').addEventListener('change',e=>syncHorizon(e.target.value,'horizonFilter'));$('defaultHorizon').addEventListener('change',e=>syncHorizon(e.target.value,'defaultHorizon'));
$('resetBtn').addEventListener('click',()=>{$('searchInput').value='';$('typeFilter').value='';$('supplierFilter').value='';$('statusFilter').value='';onlyRisk=false;inventoryPage=1;$('onlyRiskBtn').textContent='仅看紧缺';renderInventory()});$('onlyRiskBtn').addEventListener('click',()=>{onlyRisk=!onlyRisk;inventoryPage=1;$('onlyRiskBtn').textContent=onlyRisk?'查看全部':'仅看紧缺';renderInventory()});
$('inventoryPagination').addEventListener('click',e=>{const btn=e.target.closest('[data-page]');if(!btn||btn.disabled)return;inventoryPage=Number(btn.dataset.page)||1;renderInventory()});
$('inventoryPagination').addEventListener('change',e=>{if(e.target.id==='inventoryPageSize'){inventoryPageSize=Number(e.target.value)||20;inventoryPage=1;renderInventory()}});
$('inventoryPagination').addEventListener('keydown',e=>{if(e.target.id==='inventoryPageJump'&&e.key==='Enter'){const total=filtered().length,totalPages=Math.max(1,Math.ceil(total/inventoryPageSize));inventoryPage=Math.min(Math.max(1,Number(e.target.value)||1),totalPages);renderInventory()}});
$('inventoryBody').addEventListener('click',e=>{const a=e.target.closest('[data-action]');if(!a)return;const m=materials.find(x=>x.code===a.dataset.code);if(!m)return;if(a.dataset.action==='detail')openDrawer(m);if(a.dataset.action==='adjust')openAdjust(m);if(a.dataset.action==='purchase')openPurchase(m)});
$('inventoryHelpBtn').addEventListener('click',()=>{$('inventoryHelpMask').classList.add('open')});['inventoryHelpClose','inventoryHelpConfirm'].forEach(id=>$(id).addEventListener('click',()=>$('inventoryHelpMask').classList.remove('open')));$('inventoryHelpMask').addEventListener('click',e=>{if(e.target===$('inventoryHelpMask'))$('inventoryHelpMask').classList.remove('open')});
['drawerClose','drawerCancel'].forEach(id=>$(id).addEventListener('click',closeDrawer));$('drawerMask').addEventListener('click',e=>{if(e.target===$('drawerMask'))closeDrawer()});['modalClose','modalCancel'].forEach(id=>$(id).addEventListener('click',closeModal));$('modalMask').addEventListener('click',e=>{if(e.target===$('modalMask'))closeModal()});
$('modalConfirm').addEventListener('click',()=>{if(modalAction==='adjust'&&currentMaterial){const s=Number($('modalSafety').value),l=Number($('modalLead').value);if(s<0||l<1)return toast('请输入有效参数','error');currentMaterial.safety=s;currentMaterial.lead=l;toast('安全库存参数已更新')}else if(modalAction==='purchase'){if(currentMaterial&&$('modalSupplier')){currentMaterial.supplier=$('modalSupplier').value;pcPushPlanFromMaterial(currentMaterial,Number($('modalQty')?.value||0),$('modalSupplier').value,currentHorizon(),'单项采购建议')}toast('采购建议已生成并推送至采购计划管理')}else if(modalAction==='purchaseBatch'){const selected=[...document.querySelectorAll('.purchase-row-check:checked')];if(!selected.length)return toast('请至少选择一项采购建议','error');const total=selected.reduce((sum,check)=>{const code=check.dataset.code,input=document.querySelector(`.purchase-qty-input[data-code="${code}"]`),supplierSelect=document.querySelector(`.purchase-supplier-select[data-code="${code}"]`),material=materials.find(x=>x.code===code);if(material&&supplierSelect){material.supplier=supplierSelect.value;pcPushPlanFromMaterial(material,Number(input?.value||0),supplierSelect.value,currentHorizon(),'批量采购建议')}return sum+Math.max(0,Number(input?.value||0))},0);toast(`已将 ${selected.length} 项采购建议推送至采购计划管理，合计 ${fmt(total)} kg，供应商采用当前下拉选择值`)}else if(modalAction==='pcEdit'&&currentMaterial){const plan=currentMaterial;pcEnsurePlanAudit(plan);const old={supplier:plan.supplier,qty:plan.qty,latestDate:plan.latestDate,urgency:plan.urgency,remark:plan.remark};plan.supplier=$('pcEditSupplier').value;plan.qty=Math.max(0,Number($('pcEditQty').value||0));plan.latestDate=$('pcEditLatest').value||plan.latestDate||pcPlanDate(Math.max(1,Math.min((materials.find(m=>m.code===plan.code)?.lead)||plan.horizon,plan.horizon)));plan.expectedDate=plan.expectedDate||plan.latestDate;plan.urgency=$('pcEditUrgency').value;plan.remark=$('pcEditRemark').value;plan.amount=Math.round(plan.qty*plan.unitPrice);if(old.supplier!==plan.supplier)pcAppendChange(plan,'供应商',old.supplier,plan.supplier,'编辑采购计划');if(Number(old.qty)!==Number(plan.qty))pcAppendChange(plan,'采购数量',`${fmt(old.qty)} kg`,`${fmt(plan.qty)} kg`,'编辑采购计划');if(old.latestDate!==plan.latestDate)pcAppendChange(plan,'最迟到货日期',pcDateText(old.latestDate),pcDateText(plan.latestDate),'编辑采购计划');if(old.urgency!==plan.urgency)pcAppendChange(plan,'紧急程度',old.urgency==='urgent'?'加急':'常规',plan.urgency==='urgent'?'加急':'常规','编辑采购计划');if(old.remark!==plan.remark)pcAppendChange(plan,'备注',old.remark||'—',plan.remark||'—','编辑采购计划');updatePurchasePlanToBackend(plan);reindexYarnRefs();toast('采购计划已更新');refreshOpenProcurementDrawer(plan)}closeModal();renderInventory();renderForecast();renderPurchasePage()});
$('syncBtn').addEventListener('click',()=>syncYarnScope('inventory','\u5df2\u540c\u6b65 ERP / WMS \u6700\u65b0\u5e93\u5b58\u6570\u636e'));$('calcBtn').addEventListener('click',()=>{const h=currentHorizon(),shortageCount=materials.filter(m=>statusOf(m,h)==='shortage').length,gapTotal=materials.reduce((sum,m)=>sum+gapOf(m,h),0);renderInventory();renderForecast();toast(`已按未来 ${h} 天口径重新测算：紧缺 ${shortageCount} 项 · 净需求缺口 ${fmt(gapTotal)} kg`)});$('saveRulesBtn').addEventListener('click',()=>{renderInventory();renderForecast();toast('已按当前规则重新测算，安全库存天数等预警参数请在「系统设置」维护')});document.querySelectorAll('[data-switch]').forEach(x=>x.addEventListener('click',()=>x.classList.toggle('on')));
$('riskPurchaseBtn').addEventListener('click',openPurchaseSummary);
$('exportBtn').addEventListener('click',()=>{const h=currentHorizon();downloadCsv([['纱线编码','品名','规格','用途','厂家','账面库存kg','排产预占kg','可用库存kg','采购保障kg','采购状态',`${h}天毛需求kg`,'安全库存kg','净需求缺口kg','可用天数','状态'],...materials.map(m=>[m.code,m.name,m.spec,typeText[m.type],m.supplier,m.stock,reservedOf(m,h),availableOf(m,h),inboundOf(m,h),procurementStatusOf(m,h),demandOf(m,h),m.safety,gapOf(m,h),availableDaysOf(m,h).toFixed(1),statusText[statusOf(m,h)]])],'纱线安全库存预警.csv');toast('已导出纱线安全库存预警')});
$('transitSearch').addEventListener('input',()=>{$('transitSearchClear').classList.toggle('show',!!$('transitSearch').value);renderTransits()});$('transitSearchClear').addEventListener('click',()=>{$('transitSearch').value='';$('transitSearchClear').classList.remove('show');renderTransits()});$('leftoverSearch').addEventListener('input',()=>{const c=$('leftoverSearchClear');c.classList.toggle('show',!!$('leftoverSearch').value);renderLeftovers()});$('leftoverSearchClear').addEventListener('click',()=>{$('leftoverSearch').value='';$('leftoverSearchClear').classList.remove('show');renderLeftovers()});$('transitStatus').addEventListener('change',renderTransits);$('transitSyncBtn').addEventListener('click',()=>syncYarnScope('transits','\u5df2\u4ece ERP \u540c\u6b65\u91c7\u8d2d\u5f85\u5230\u6570\u636e'));$('leftoverSyncBtn').addEventListener('click',()=>syncYarnScope('leftovers','\u5df2\u4ece ERP \u540c\u6b65\u7b52\u811a\u6599\u53f0\u8d26'));

let noticeFilter='all',noticeOnlyUnread=false;
const noticeTypeText={inventory:'库存预警',purchase:'采购待办',arrival:'到货异常',system:'系统异常'};
const noticeLevelSymbol={urgent:'!',important:'!',normal:'i',info:'✓'};
const noticeItems=[];

function noticeUnreadCount(){
  return noticeItems.filter(n=>!n.read).length;
}
function updateNoticeBadge(){
  const count=noticeUnreadCount(),badge=$('noticeBadge');
  if(!badge)return;
  badge.hidden=count===0;
  badge.textContent=count>99?'99+':String(count);
}
function filteredNoticeItems(){
  return noticeItems.filter(n=>(noticeFilter==='all'||n.type===noticeFilter)&&(!noticeOnlyUnread||!n.read));
}
function renderNoticeCenter(){
  updateNoticeBadge();
  document.querySelectorAll('[data-notice-filter]').forEach(btn=>btn.classList.toggle('active',btn.dataset.noticeFilter===noticeFilter));
  const toggle=$('noticeUnreadToggle');
  if(toggle)toggle.classList.toggle('active',noticeOnlyUnread);
  const data=filteredNoticeItems(),count=$('noticeToolbarCount');
  if(count)count.textContent=`共 ${data.length} 条 · 未读 ${noticeUnreadCount()} 条`;
  const list=$('noticeList');
  if(!list)return;
  if(!data.length){
    list.innerHTML='<div class="notice-empty"><div class="notice-empty-icon">✓</div><div>暂无符合条件的消息</div></div>';
    return;
  }
  list.innerHTML=data.map(n=>`<article class="notice-item ${n.read?'':'unread'}" data-notice-id="${n.id}">
    <div class="notice-level-icon ${n.level}">${noticeLevelSymbol[n.level]||'i'}</div>
    <div class="notice-item-main">
      <div class="notice-item-title-row">
        <div class="notice-item-title">${escapeHtml(n.title)}</div>
        ${n.updates?`<span class="notice-update-tag">已合并 ${n.updates} 条提醒</span>`:''}
      </div>
      <div class="notice-item-desc">${escapeHtml(n.desc)}</div>
      <div class="notice-item-meta">
        <span>${noticeTypeText[n.type]||'业务通知'}</span>
        <span class="notice-meta-dot"></span>
        <span>${escapeHtml(n.ref||'')}</span>
        <span class="notice-meta-dot"></span>
        <span>${escapeHtml(n.time)}</span>
      </div>
      <div class="notice-item-actions">
        <button class="notice-action-btn" data-notice-action="jump" data-notice-id="${n.id}" type="button">${escapeHtml(n.actionLabel||'查看详情')}</button>
        ${n.read?'':`<button class="notice-read-btn" data-notice-action="read" data-notice-id="${n.id}" type="button">标为已读</button>`}
      </div>
    </div>
  </article>`).join('');
}
function openNoticeCenter(){
  const mask=$('noticeMask'),bell=$('noticeBell');
  if(mask)mask.classList.add('open');
  if(bell)bell.setAttribute('aria-expanded','true');
  renderNoticeCenter();
}
function closeNoticeCenter(){
  const mask=$('noticeMask'),bell=$('noticeBell');
  if(mask)mask.classList.remove('open');
  if(bell)bell.setAttribute('aria-expanded','false');
}
function focusNoticeTarget(n){
  closeNoticeCenter();
  if(n.target==='purchase'){
    showModulePage('purchase');
    const input=$('pcSearch');
    if(input){
      input.value=n.ref&&n.ref.startsWith('CG')?n.ref:'';
      renderPurchasePage();
    }
    return;
  }
  showModulePage('inventory',n.tab||'inventory');
  if(n.tab==='inventory'){
    const input=$('searchInput');
    if(input){
      input.value=n.ref&&n.ref.startsWith('YS-')?n.ref:'';
      $('searchClear')?.classList.toggle('show',!!input.value);
      renderInventory();
    }
  }
  if(n.tab==='transit'){
    const input=$('transitSearch');
    if(input){
      input.value=n.ref&&n.ref.startsWith('PO')?n.ref:'';
      $('transitSearchClear')?.classList.toggle('show',!!input.value);
      renderTransits();
    }
  }
  if(n.tab==='leftover')renderLeftovers();
  if(n.type==='system'){
    renderInventory();
    renderForecast();
    toast('已同步 ERP / WMS 最新库存数据');
  }
}
function handleNoticeAction(action,id){
  const item=noticeItems.find(n=>n.id===id);
  if(!item)return;
  if(action==='read'){
    item.read=true;
    renderNoticeCenter();
    return;
  }
  if(action==='jump'){
    item.read=true;
    updateNoticeBadge();
    focusNoticeTarget(item);
  }
}

document.addEventListener('keydown',e=>{if(e.key==='Escape'){$('inventoryHelpMask').classList.remove('open');closeDrawer();closeModal();closeNoticeCenter()}});

$('noticeBell')?.addEventListener('click',openNoticeCenter);
$('noticeBell')?.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openNoticeCenter()}});
$('noticeCloseBtn')?.addEventListener('click',closeNoticeCenter);
$('noticeMask')?.addEventListener('click',e=>{if(e.target===$('noticeMask'))closeNoticeCenter()});
$('noticeTabs')?.addEventListener('click',e=>{const btn=e.target.closest('[data-notice-filter]');if(!btn)return;noticeFilter=btn.dataset.noticeFilter;renderNoticeCenter()});
$('noticeUnreadToggle')?.addEventListener('click',()=>{noticeOnlyUnread=!noticeOnlyUnread;renderNoticeCenter()});
$('noticeMarkAllBtn')?.addEventListener('click',()=>{noticeItems.forEach(n=>n.read=true);renderNoticeCenter();toast('全部消息已标为已读')});
$('noticeList')?.addEventListener('click',e=>{const btn=e.target.closest('[data-notice-action]');if(!btn)return;handleNoticeAction(btn.dataset.noticeAction,btn.dataset.noticeId)});
renderNoticeCenter();

clearYarnViewData();
bindPurchaseEvents();renderPurchasePage();renderInventory();renderForecast();renderTransits();renderLeftovers();applyShellMode(host?.dataset?.initialMode||'inventory');
// 页面只展示 PostgreSQL 后端返回的数据；后端不可用时保持空态，不使用原型演示数据。
// 先读系统设置「资源与预警」里的纱线安全库存天数，再拉数据，保证首屏颜色按最新阈值判定。
loadYarnSafetyDays().finally(()=>loadYarnFromBackend(false));
})();


})();
