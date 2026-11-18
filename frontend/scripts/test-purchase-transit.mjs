import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const base = new URL('../public/xinlan-v3.3.21/', import.meta.url);
const index = readFileSync(new URL('index.html', base), 'utf8');
const yarn = index.split('<template id="yarn-purchaseTemplate">')[1].split('</template>')[0];
const headers = yarn.match(/<thead><tr>(.*?)<\/tr><\/thead><tbody id="transitBody">/s)[1];
assert.equal([...headers.matchAll(/<th>(.*?)<\/th>/g)].map(m=>m[1]).slice(-11).join('|'),
  '序号|采购单号|纱线编码|规格|供应商|采购待到|已到货|计划到货|距今天|状态|操作');

const source=readFileSync(new URL('assets/js/yarn-purchase-shared.js', base),'utf8');
const nodes=new Map();
const $=id=>{
  if(!nodes.has(id)) nodes.set(id,{value:'',classList:{add:name=>{nodes.get(id).state=name;}}});
  return nodes.get(id);
};
const calls=[];
const transits=[
  {id:1,po:'PO-REAL',code:'Y1',supplier:'供应商',qty:100,received:20,status:'partial',delayed:true},
  {id:2,po:'PO-WAIT',code:'Y1',qty:100,received:0,status:'shipping'},
  {id:3,po:'PO-DONE',code:'Y1',qty:100,received:100,status:'received'},
];
const detail={...transits[0],remaining:80,batches:[{eta:'2026-11-16',qty:100}],
  receipts:[{receipt_no:'WMS-1',received_at:'2026-11-15',quantity:20}]};
const errors=[];
const ctx=vm.createContext({$,transits,currentMaterial:null,materials:[{code:'Y1',spec:'32S'}],
  transitPager:{slice:x=>x}, daysUntilEta:()=>-2, transitDateText:()=>'2026/11/16',
  escapeHtml:x=>String(x??''), fmt:x=>String(x),
  yarnApi:async(path,opts)=>{calls.push({path,opts});return detail;},
  toast:message=>errors.push(message),
});
const slice=(start,end)=>source.slice(source.indexOf(start),source.indexOf(end,source.indexOf(start)));
vm.runInContext(slice('const typeText=', 'const materials=').split('\n').slice(0,2).join('\n'),ctx);
vm.runInContext(slice('function renderTransits()', "$('transitBody').addEventListener"),ctx);
ctx.renderTransits();
assert.match($('transitBody').innerHTML,/80 kg.*20 kg.*部分到货/);
assert.match($('transitBody').innerHTML,/PO-WAIT.*采购待到/);
assert.match($('transitBody').innerHTML,/PO-DONE.*已到货/);
$('transitSearch').value='32S';
$('transitStatus').value='delayed';
ctx.renderTransits();
assert.match($('transitBody').innerHTML,/PO-REAL/);
assert.doesNotMatch($('transitBody').innerHTML,/PO-WAIT|PO-DONE/);
await ctx.openTransitDetail(1);
assert.deepEqual(calls,[{path:'/transits/1',opts:undefined}]);
assert.equal($('drawerMask').state,'open');
assert.match($('drawerBody').innerHTML,/采购数量 100 kg.*累计到货 20 kg.*待到 80 kg/);
assert.match($('drawerBody').innerHTML,/WMS-1/);
assert.doesNotMatch($('drawerBody').innerHTML,/<input|arrivalSave|arrivalAdd|arrival-remove/);
assert.deepEqual(errors,[]);
console.log('PASS: purchase headers, receipt quantities and filters, read-only delivery plan and WMS evidence');
