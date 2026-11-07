import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const values=new Map();let downloads=0,requests=[];
const chain={id:'C1',batchNo:'PB-1'};
const window={localStorage:{getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)},
  XinlanDebug:{plans:[],chains:[chain],execution:{selectedDispatchChainIds:()=>['C1']}},
  XinlanScheduleApi:{exportMesCsv:async(nos,preview)=>{requests.push({nos,preview});return preview?{ready:true}:{export_only:true,csv:'IDKEY,批次号\r\nx,PB-1',filename:'test.csv',row_count:1,warnings:[]}}},
  dispatchEvent:()=>{},addEventListener:()=>{}};
const document={addEventListener:()=>{},getElementById:()=>null,body:{appendChild:()=>{}},
  createElement:()=>({click:()=>downloads++,remove:()=>{}})};
const context={window,document,localStorage:window.localStorage,CustomEvent:class{},URL:{createObjectURL:()=> 'blob:test',revokeObjectURL:()=>{}},Blob,setTimeout:()=>{}};
vm.runInNewContext(fs.readFileSync(new URL('../public/xinlan-v3.3.21/assets/js/p1-execution.js',import.meta.url),'utf8'),context);
const result=await window.XinlanP1Execution.dispatchCurrent();
assert.equal(result.ok,true);assert.equal(downloads,1);assert.equal(requests.length,2);
assert.equal(requests[0].preview,true);assert.equal(requests[1].preview,undefined);
assert.equal(chain.dispatchStatus,undefined);assert.equal(chain.linkedScheduled,undefined);
assert.equal(window.XinlanP1Execution.dispatches().length,0);
window.XinlanScheduleApi.exportMesCsv=async()=>{throw new Error('formal validation rejected')};
assert.equal((await window.XinlanP1Execution.dispatchCurrent()).ok,false);assert.equal(downloads,1);
// Success toast stays short; complete missing-field evidence belongs in the drawer.
const exportPanel={hidden:true,innerHTML:''};
document.getElementById=id=>id==='mesCsvExportResult'?exportPanel:null;
const warnings=Array.from({length:12},(_,i)=>`PB-1/织造工序: FIELD_${i}<缺失>，已留空`);
window.XinlanScheduleApi.exportMesCsv=async(nos,preview)=>preview?{ready:true}:{export_only:true,csv:'IDKEY,批次号',filename:'test.csv',row_count:2,warnings};
const warned=await window.XinlanP1Execution.dispatchCurrent();
assert.equal(warned.ok,true);
assert(warned.message.length<60);
assert(!warned.message.includes('FIELD_'));
assert(warned.message.includes('12项待核对'));
assert.equal(warned.warnings.length,12);
assert.equal(exportPanel.hidden,false);
assert(exportPanel.innerHTML.includes('<details>'));
assert(exportPanel.innerHTML.includes('FIELD_11&lt;缺失&gt;'));
assert(!exportPanel.innerHTML.includes('FIELD_11<缺失>'));
assert.equal(chain.dispatchStatus,undefined);
assert.equal(window.XinlanP1Execution.dispatches().length,0);
console.log('Short export summary, complete escaped drawer warnings and no fake receipts verified');
// Extractor never consumes executed task cards or finishing cards as planning inputs.
const root=new URL('../../../',import.meta.url);
const flow=JSON.parse(fs.readFileSync(new URL('node_red_aps_safe_migration/flows_latest_fixed.json',root),'utf8'));
const by=new Map(flow.map(n=>[n.id,n]));
for(const id of ['87a2e6659898af35','a8536a550c90bd0d']){
 const m=JSON.parse(by.get(id).template);
 assert.equal(m.tables.length,m.table_count);
 assert.equal(m.tables.some(t=>/\.(X_CUSTOMORDERPLAN|X_CRAFT_ZHENGLIPLANNEW|X_CRAFT_ZHENGLIPLANNEWDTL)$/i.test(t.from)),false);
 const detail=m.tables.find(t=>t.from==='ERPUSER.X_CUSTOMORDERDETAIL');
 assert.deepEqual(detail.key,['idkey']);assert(detail.cols.includes('craftcode')&&detail.cols.includes('zhizhou'));
}
const sql=fs.readFileSync(new URL('node_red_aps_safe_migration/99_all_in_one_corrected.sql',root),'utf8');
assert.equal(by.get('37ecf046deb7c0db').template.replace(/\r\n/g,'\n'),sql.replace(/\r\n/g,'\n'));
assert(!/\b(?:FROM|JOIN)\s+stg\.stg_raw_(?:x_customorderplan|x_craft_zhengliplannew\w*)\b/i.test(sql));
assert(by.get('152d930d0ad16893').func.includes('row_ids:ids'));
console.log('CSV download/no MES-state mutation, source manifests, exact row ACK and embedded SQL verified');

// Claim -> transfer -> confirm must preserve individual Oracle detail rows.
const logNode={status:()=>{},warn:()=>{},error:()=>{},log:()=>{}};
const env={get:k=>({CLOUD_URL:'https://cloud.invalid',SALES_SPLIT_SYNC_API_KEY:'test',APS_LOCAL_URL:'http://aps.invalid'})[k]};
const callFlow=(id,msg)=>new Function('msg','node','env',by.get(id).func)(msg,logNode,env);
const transfer=callFlow('ea7a3453a89ab518',{statusCode:200,payload:{success:true,data:[
 {id:101,order_no:'ORDER1',seq_no:1,order_product_no:'P1',source_detail_key:'D1',order_quantity:1000,production_quantity:1100},
 {id:102,order_no:'ORDER1',seq_no:2,order_product_no:'P2',source_detail_key:'D2',order_quantity:2000,production_quantity:2200}
]}});
assert.deepEqual(transfer._originalRowIds,[101,102]);
assert.deepEqual(transfer.payload.orders.map(r=>r.original_quantity),[1100,2200]);
assert.deepEqual(transfer.payload.orders.map(r=>r.source_detail_key),['D1','D2']);
const confirmation=callFlow('152d930d0ad16893',transfer);
assert.deepEqual(confirmation.payload,{row_ids:[101,102]});
console.log('Same order with different products: per-detail transfer and exact confirmation verified');
