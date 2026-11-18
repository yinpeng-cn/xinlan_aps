import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import { createRequire } from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('playwright');
const base=new URL('../public/xinlan-v3.3.21/',import.meta.url);
const index=fs.readFileSync(new URL('index.html',base),'utf8');
const template=index.match(/<template id="yarn-purchaseTemplate">([\s\S]*?)<\/template>/)[1];
const css=['yarn-inventory.css','purchase-plan.css'].map(name=>fs.readFileSync(new URL('assets/css/'+name,base),'utf8')).join('\n');
const script=fs.readFileSync(new URL('assets/js/yarn-purchase-shared.js',base),'utf8');
const sourcePlan={planNo:'REAL-REQ-1',code:'0102705',name:'测试夹具纱线',spec:'30S',type:'warp',source:'ERP采购申请',horizon:14,demand:300,gap:300,qty:300,received:0,supplier:null,unitPrice:null,amount:null,latestDate:null,expectedDate:null,status:'draft',urgency:'normal',remark:null,purchaseOrderNo:null,documentDate:null,changeLogs:[],deliverySchedules:[],receipts:[]};
let plans=[structuredClone(sourcePlan),{...structuredClone(sourcePlan),planNo:'REAL-REQ-2',code:'0201'}],stock=0,failUpdate=false;
const calls=[],errors=[];
const today=new Date();today.setHours(0,0,0,0);
const date=new Date(+today+86400000).toLocaleDateString('en-CA');
const material={code:'0102705',name:'测试夹具纱线',spec:'30S',type:'warp',stock:0,leftover:0,safety:0,orders:[{orderNo:'REAL-MO',qty:300,plannedUseDate:date,status:'待排产',planConfirmed:false}],history:[]};
const server=http.createServer((req,res)=>{res.setHeader('Content-Type','text/html');res.end('<!doctype html><body><div id="host"></div></body>')});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const browser=await chromium.launch({headless:true,channel:'msedge'});
try{
const page=await browser.newPage({viewport:{width:1600,height:1000}});page.on('pageerror',e=>{errors.push(e.message);console.error('PAGE ERROR',e.message)});page.on('console',m=>{if(m.type()==='error')console.error('BROWSER',m.text())});
await page.route('**/api/**',async route=>{
const request=route.request(),url=new URL(request.url()),body=request.postData()?request.postDataJSON():null;calls.push({path:url.pathname,method:request.method(),body});
let data={};
if(url.pathname.endsWith('/dashboard'))data={materials:[{...material,stock}],transits:[],leftovers:[],purchasePlans:plans};
else if(url.pathname.endsWith('/param/list'))data={items:[]};
else if(request.method()==='PUT'){
if(failUpdate){await route.fulfill({status:409,json:{detail:'测试：状态冲突'}});return}
const no=decodeURIComponent(url.pathname.split('/').pop()),plan=plans.find(p=>p.planNo===no);
const fields={status:'status',suggested_purchase_qty:'qty',supplier_code:'supplier',unit_price:'unitPrice',remark:'remark',purchase_order_no:'purchaseOrderNo',document_date:'documentDate',delivery_schedules:'deliverySchedules'};
for(const [key,value] of Object.entries(body)){if(key in fields)plan[fields[key]]=value}
if('required_at' in body)plan.latestDate=body.required_at?.slice(0,10)||null;data=plan;
}else if(url.pathname.endsWith('/receipts')){
const no=decodeURIComponent(url.pathname.split('/').at(-2)),plan=plans.find(p=>p.planNo===no);
plan.received+=body.quantity;stock+=body.quantity;plan.status='partial';plan.receipts.push(body);plan.deliverySchedules.find(b=>b.id===body.schedule_id).received_qty+=body.quantity;data={plan,received_qty:body.quantity};
}else if(request.method()==='POST'&&url.pathname==='/api/v1/xinlan/yarn/purchase-plans'){
data={...structuredClone(sourcePlan),planNo:'SERVER-UUID-PLAN',qty:body.suggested_purchase_qty,horizon:body.horizon};plans.push(data);
}
await route.fulfill({json:{data,msg:'ok'}});
});
await page.goto(`http://127.0.0.1:${server.address().port}`);
await page.evaluate(({template,css})=>{const host=document.getElementById('host');host.dataset.initialMode='purchase';host.attachShadow({mode:'open'}).innerHTML='<style>'+css+'</style>'+template;window.XinlanModuleRegistry={getHost:()=>host}}, {template,css});
await page.addScriptTag({content:script});
const row=no=>page.locator('#pcPlanBody tr').filter({has:page.locator(`[data-plan="${no}"]`)});
await page.locator('#pcPlanBody tr').first().waitFor();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('REAL-REQ-1'));
assert.match(await row('REAL-REQ-1').innerText(),/单价 —/);
assert.match(await row('REAL-REQ-1').innerText(),/待正式排产确认/);
await row('REAL-REQ-1').locator('[data-pc-action="detail"]').first().click();
assert.match(await page.locator('#drawerBody').textContent(),/暂无可追溯的历史事件/);
assert.doesNotMatch(await page.locator('#drawerBody').textContent(),/金华锦澜|采购员|仓库员/);
await page.locator('#drawerClose').click();
await row('REAL-REQ-1').locator('[data-pc-action="edit"]').click();
await page.locator('#pcEditSupplier').fill('SUP-REAL');await page.locator('#pcEditUnitPrice').fill('18.75');await page.locator('#pcEditRemark').fill('真实人工备注');
await page.locator('.pc-schedule-date').fill(date);await page.locator('.pc-schedule-qty').fill('100');
await page.locator('#pcAddSchedule').click();await page.locator('.pc-schedule-date').last().fill(date);await page.locator('.pc-schedule-qty').last().fill('200');
await page.locator('#modalConfirm').click();await page.locator('#modalMask').waitFor({state:'hidden'});
let last=calls.filter(c=>c.method==='PUT').at(-1);assert.equal(last.body.unit_price,18.75);assert.equal(last.body.supplier_code,'SUP-REAL');assert.equal(last.body.remark,'真实人工备注');assert.equal(last.body.delivery_schedules.length,2);assert.ok(!('required_at' in last.body));assert.ok(!('received_qty' in last.body));
failUpdate=true;await row('REAL-REQ-1').locator('[data-pc-action="submit"]').click();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('toast').textContent.includes('状态冲突'));
assert.equal(plans[0].status,'draft');assert.equal(await row('REAL-REQ-1').locator('[data-pc-action="order"]').count(),0);failUpdate=false;
await page.locator('#pcBatchSubmitBtn').click();await page.waitForFunction(()=>document.getElementById('host').shadowRoot.querySelectorAll('[data-pc-action="order"]').length===2);
assert.equal(plans.filter(p=>p.status==='submitted').length,2);
await row('REAL-REQ-1').locator('[data-pc-action="order"]').click();
assert.equal(await page.locator('#pcOrderNo').inputValue(),'');
await page.locator('#modalConfirm').click();assert.equal(plans[0].status,'submitted');
await page.locator('#pcOrderNo').fill('ERP-PO-20261102-001');await page.locator('#modalConfirm').click();await page.locator('#modalMask').waitFor({state:'hidden'});
assert.equal(plans[0].purchaseOrderNo,'ERP-PO-20261102-001');
await row('REAL-REQ-1').locator('[data-pc-action="receive"]').click();
assert.equal(await page.locator('#pcReceiptQty').inputValue(),'');const before=calls.filter(c=>c.path.endsWith('/receipts')).length;
await page.locator('#modalConfirm').click();assert.equal(calls.filter(c=>c.path.endsWith('/receipts')).length,before);
await page.locator('#pcReceiptQty').fill('30.5');await page.locator('#pcReceiptNo').fill('WMS-RCV-001');await page.locator('#pcReceiptAt').fill('2026-11-02T10:30');await page.locator('#pcReceiptWarehouse').fill('WH-01');await page.locator('#pcReceiptLocation').fill('BIN-A');await page.locator('#pcReceiptQuality').selectOption('QUALIFIED');
await page.locator('#modalConfirm').click();await page.locator('#modalMask').waitFor({state:'hidden'});
last=calls.filter(c=>c.path.endsWith('/receipts')).at(-1);assert.equal(last.body.quantity,30.5);assert.equal(last.body.quality_status,'QUALIFIED');assert.equal(last.body.receipt_no,'WMS-RCV-001');assert.equal(last.body.warehouse_code,'WH-01');assert.ok(last.body.request_id);assert.ok(last.body.schedule_id);assert.equal(stock,30.5);
await page.locator('#pcSyncBtn').click();await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('toast').textContent.includes('已刷新数据库'));
assert.ok(calls.some(c=>c.path.endsWith('/sync/purchase-plans')));
await row('REAL-REQ-1').locator('[data-pc-action="detail"]').first().click();assert.match(await page.locator('#drawerBody').textContent(),/WMS-RCV-001/);
await page.locator('#drawerClose').click();
await page.locator('#pcSearch').fill('REAL-REQ-2');
const downloadPromise=page.waitForEvent('download');await page.locator('#pcExportBtn').click();const download=await downloadPromise;
const stream=await download.createReadStream();let csv='';for await(const chunk of stream)csv+=chunk.toString('utf8');assert.match(csv,/REAL-REQ-2/);assert.doesNotMatch(csv,/REAL-REQ-1/);
// ERP projection retains source semantics and never exposes local inventory mutations.
plans=[{...structuredClone(sourcePlan),planNo:'26090121-0101901',code:'0101901',
isErpLinked:true,qty:1883.3,received:1883.3,status:'received',horizon:null,
contractNumbers:['XLC26CHA101'],documentDate:'2026-09-19',documentDateKind:'申请日期',
requirementDate:'2026-09-26',quantityKind:'申请数量',unitPrice:22,supplier:'江西卫棉',
sourceCreatedAt:'2026-09-19T09:20:00+08:00',sourceWarnings:[],
sourceDetails:[{request_no:'26090121',detail_id:'D1',material_code:'0101901',
contract_no:'XLC26CHA101',supplier:'江西卫棉',created_at:'2026-09-19',
req_qty:1883.3,notbuy:1883.3,price:22,request_status:'未处理'}],
receipts:[{receipt_no:'26090141',received_at:'2026-09-20',quantity:1883.3}]}];
await page.locator('#pcSearch').fill('');await page.locator('#pcSyncBtn').click();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('XLC26CHA101'));
assert.match(await row('26090121-0101901').innerText(),/采购合同号/);
assert.match(await row('26090121-0101901').innerText(),/申请日期/);
assert.match(await row('26090121-0101901').innerText(),/100%/);
assert.equal(await row('26090121-0101901').locator('[data-pc-action]:not([data-pc-action="detail"])').count(),0);
assert.match(await page.locator('#pcAlertTitle').textContent(),/0 条逾期/);
assert.match(await page.locator('#pcAlertDesc').textContent(),/已核实待到货 0 kg/);
await row('26090121-0101901').locator('[data-pc-action="detail"]').first().click();
const erpDetail=await page.locator('#drawerBody').textContent();
assert.match(erpDetail,/26090141/);assert.match(erpDetail,/Oracle源申请及合同明细/);
assert.match(erpDetail,/申请量实收进度100%/);
assert.match(erpDetail,/不代表历史ERP申请的生成依据/);
assert.doesNotMatch(erpDetail,/提交并登记真实采购单号/);
if(process.env.ERP_PURCHASE_SCREENSHOT)await page.screenshot({path:process.env.ERP_PURCHASE_SCREENSHOT});
await page.locator('#drawerClose').click();
plans[0]={...plans[0],status:'erp_requested',received:0,receipts:[],receiptEvidenceMissing:true};
await page.locator('#pcSyncBtn').click();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('未匹配入库单'));
await page.locator('#pcStatusFilter').selectOption('erp_requested');
assert.match(await page.locator('#pcAlertDesc').textContent(),/1 条未匹配入库凭证/);
await page.locator('#pcStatusFilter').selectOption('');
plans=[];stock=0;await page.locator('#pcSearch').fill('');await page.locator('#pcSyncBtn').click();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('没有符合条件'));
await page.locator('#pcGenerateBtn').click();await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('SERVER-UUID-PLAN'));
last=calls.filter(c=>c.method==='POST'&&c.path==='/api/v1/xinlan/yarn/purchase-plans').at(-1);
assert.equal(last.body.plan_no,null);assert.equal(last.body.required_at,null);assert.equal(last.body.unit_price,null);assert.equal(last.body.horizon,14);assert.equal(last.body.demand,300);assert.equal(last.body.suggested_purchase_qty,300);
// Fractional gaps remain exact; repeated clicks must not create two drafts.
plans=[];material.orders[0].qty=301.125;
await page.locator('#pcSyncBtn').click();
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('没有符合条件'));
const postsBefore=calls.filter(c=>c.method==='POST'&&c.path==='/api/v1/xinlan/yarn/purchase-plans').length;
await page.locator('#pcGenerateBtn').evaluate(button=>{button.click();button.click()});
await page.waitForFunction(()=>document.getElementById('host').shadowRoot.getElementById('pcPlanBody').textContent.includes('SERVER-UUID-PLAN'));
assert.equal(calls.filter(c=>c.method==='POST'&&c.path==='/api/v1/xinlan/yarn/purchase-plans').length,postsBefore+1);
assert.equal(calls.filter(c=>c.method==='POST'&&c.path==='/api/v1/xinlan/yarn/purchase-plans').at(-1).body.suggested_purchase_qty,301.125);
assert.deepEqual(errors,[]);
if(process.env.PURCHASE_CONTRACT)fs.writeFileSync(process.env.PURCHASE_CONTRACT,JSON.stringify(calls));
if(process.env.PURCHASE_SCREENSHOT){await page.locator('#pcSearch').fill('');await page.screenshot({path:process.env.PURCHASE_SCREENSHOT})}
console.log('PASS:真实字段编辑、空值、审计空态、失败反馈、批量持久化请求、真实单号、分批计划、实际收货凭证、数据库刷新与筛选CSV导出');
}finally{await browser.close();server.close()}
