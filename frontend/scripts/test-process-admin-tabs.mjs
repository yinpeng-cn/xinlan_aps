import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)('playwright');
const assets=new URL('../public/xinlan-v3.3.21/assets/',import.meta.url);
const [dataCss,adminCss,script]=await Promise.all([
  fs.readFile(new URL('css/process-data.css',assets),'utf8'),
  fs.readFile(new URL('css/process-admin.css',assets),'utf8'),
  fs.readFile(new URL('js/process-admin.js',assets),'utf8')
]);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHANNEL?{channel:process.env.PLAYWRIGHT_CHANNEL}:{})});
try{
  const page=await browser.newPage();
  await page.route('http://process.test/**',route=>route.fulfill({contentType:'text/html',body:'<div id="host"></div>'}));
  await page.goto('http://process.test/');
  await page.evaluate(({dataCss,adminCss})=>{
    const host=document.querySelector('#host');
    const root=host.attachShadow({mode:'open'});
    root.innerHTML=`<style>${dataCss}\n${adminCss}</style><main class="process-page" style="height:650px"><header class="process-head"></header><section class="process-body"><div class="panel"><div id="processNotice"></div><div id="routeList">ROUTE LIST</div></div></section></main>`;
    window.XinlanModuleRegistry={getHost:()=>host};
    window.fetch=async url=>({ok:true,json:async()=>({data:
      url.includes('operation-dictionary')?[{id:99,operation_code:'DEMO-OP',operation_name:'模拟工序',status:'ACTIVE'},{id:1,operation_code:'OP-001',operation_name:'织造',status:'ACTIVE'}]:
      url.includes('/precedence')?[{id:99,predecessor_operation_code:'TEST-OP',successor_operation_code:'OP-001'}]:
      url.includes('/resource-mappings')?[{id:99,source:'MOCK',resource_code:'P1'}]:
      [{id:99,product_id:99,route_code:'MOCK-ROUTE',source_system:'MOCK'},
       {id:10,product_id:4122,product_code:'XF70126CK',product_name:'XF70126CK',route_code:'MW262000-XF70126CK',route_version:'V1'}]
    })});
  },{dataCss,adminCss});
  await page.addScriptTag({content:script});
  const routeBody=page.locator('.process-body');
  const admin=page.locator('#processAdminContent');
  assert(await routeBody.isVisible());
  assert(!(await admin.isVisible()));
  for(const tab of ['operations','precedence','mapping','routes','mapping','operations','routes']){
    await page.locator(`[data-admin-tab="${tab}"]`).click();
    await page.waitForFunction(tab=>{
      const root=document.querySelector('#host').shadowRoot;
      return root.querySelector(`[data-admin-tab="${tab}"]`).classList.contains('active');
    },tab);
    assert.equal(await routeBody.isVisible(),tab==='routes',tab);
    assert.equal(await admin.isVisible(),tab!=='routes',tab);
    if(tab==='mapping')assert.equal(await page.locator('#processAdminProductSelect option').textContent(),'XF70126CK');
    if(tab==='precedence'){
      assert.equal(await page.locator('#processAdminRouteSelect option').count(),1);
      assert.match(await admin.textContent(),/尚未维护前后置约束/);
    }
    if(tab!=='routes')assert.doesNotMatch(await admin.textContent(),/MOCK-ROUTE|模拟工序|TEST-OP/);
    if(tab!=='routes'){
      const dims=await admin.boundingBox();
      assert(dims.height>0 && dims.height<650,'active panel stays inside page');
    }
  }
  console.log('PASS: real Chromium computed visibility across all four tabs; no route overlay; product code label');
}finally{await browser.close();}
