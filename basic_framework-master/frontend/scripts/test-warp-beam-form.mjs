import assert from 'node:assert/strict';
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';

const base = new URL('../public/xinlan-v3.3.21/', import.meta.url);
const index = readFileSync(new URL('index.html', base), 'utf8');
const template = index.split('<template id="warp-beamTemplate">')[1].split('</template>')[0];
const css = readFileSync(new URL('assets/css/warp-beam.css', base), 'utf8');
const code = readFileSync(new URL('assets/js/warp-beam.js', base), 'utf8');
const directory = new URL('../../../tmp/beam_form_20261102/', import.meta.url);
mkdirSync(directory, {recursive: true});
const setup = `
const host=document.getElementById('host'),root=host.attachShadow({mode:'open'});
root.appendChild(document.getElementById('template').content.cloneNode(true));
window.XinlanModuleRegistry={getHost:()=>host};
window.XinlanMasterData={registerBeams(){},getMachines:()=>[]};
window.requests=[];window.savedRows=[];
window.fetch=async(url,options={})=>{
 let data;
 if(url.endsWith('/form-options'))data={beam_types:['必佳乐','新轴型'],current_workshops:[{id:99,workshop_name:'织造测试车间'},{id:88,workshop_name:'片染现场车间'}],workshops:[{id:99,workshop_name:'织造测试车间'}],machines:[{code:'W1-TEST',name:'测试织机',model:'必佳乐',workshop_id:99,workshop_name:'织造测试车间'}]};
 else if(options.method==='POST'||options.method==='PUT'){
  const payload=JSON.parse(options.body);window.requests.push({url,payload,method:options.method});
  data={...window.savedRows[0],...payload,id:1,workshop_name:'织造测试车间',current_workshop_name:'片染现场车间'};window.savedRows=[data];
 }else if(url.endsWith('/beams'))data=window.savedRows;
 else throw Error('Unexpected request: '+url);
 return {ok:true,json:async()=>({data})};
};
`;
const verify = `
(async()=>{
 const wait=()=>new Promise(resolve=>setTimeout(resolve,30)),el=id=>root.getElementById(id);
 function check(value,message){if(!value)throw Error(message);}
 try{
  el('addBtn').click();await wait();
  check(el('newMachineType').options.length===2,'machines unavailable without another module');
  check(!el('newStatus').disabled&&el('newStatus').value==='空轴','initial status unavailable');
  check(JSON.stringify([...el('newStatus').options].map(x=>x.value))===JSON.stringify(['空轴','染色中','满轴','上织机中','使用中','了机待周转']),'six prototype states unavailable');
  check(el('newType').tagName==='SELECT'&&el('newArea').tagName==='SELECT','inconsistent field control styles');
  check([...root.querySelectorAll('[data-beam-archive]')].every(e=>getComputedStyle(e).display==='none'),'archive visible in compact creation');
  el('newCode').value='FORM-TEST';el('saveNewBeam').click();await wait();
  check(window.requests.length===0,'required workshop not validated');
  el('newType').value='新轴型';el('newArea').value='88';el('newWorkshop').value='99';
  el('newAssetCode').value='0000-ASSET';el('newMachineType').value='W1-TEST';
  el('newRemark').value='备注回显';el('newUniversal').value='1';
  el('saveNewBeam').click();el('saveNewBeam').click();await wait();
  check(window.requests.length===1,'duplicate save admitted');
  const sent=window.requests[0].payload;
  check(sent.asset_code==='0000-ASSET'&&sent.workshop_id===99&&sent.status==='AVAILABLE','form fields missing');
  check(sent.beam_type==='新轴型'&&sent.current_workshop_id===88&&sent.location_code===undefined&&sent.is_universal,'physical location conflated with ERP shelf or bound workshop');
  check(sent.compatible_machine_types[0]==='W1-TEST','machine missing');
  root.querySelector('.edit-beam-link').click();await wait();
  check(el('newAssetCode').value==='0000-ASSET'&&el('newWorkshop').value==='99','edit round trip missing');
  check(el('newArea').value==='88','physical workshop round trip missing');
  check(el('newRemark').value==='备注回显'&&el('newStatus').disabled,'edit lifecycle protection missing');
  check([...root.querySelectorAll('[data-beam-archive]')].every(e=>getComputedStyle(e).display!=='none'),'edit archive hidden');
  el('newAssetCode').value='UPDATED';el('saveNewBeam').click();await wait();
  check(window.requests[1].method==='PUT'&&window.requests[1].payload.asset_code==='UPDATED','edit asset not submitted');
  root.querySelector('.edit-beam-link').click();await wait();
  el('newAssetCode').value='000123';el('saveNewBeam').click();await wait();
  root.querySelector('.edit-beam-link').click();await wait();
  el('newAssetCode').value='123';el('saveNewBeam').click();await wait();
  check(window.requests[3].payload.asset_code==='123','asset identifiers compared as numbers');
  el('addBtn').click();await wait();
  check(el('newAssetCode').value===''&&el('newRemark').value===''&&!el('newStatus').disabled,'new form retains previous values');
  el('newStatus').value='满轴';el('newCode').value='INITIAL-FULL-TEST';el('newWorkshop').value='99';el('newType').value='必佳乐';el('newArea').value='88';
  el('saveNewBeam').click();await wait();
  check(window.requests[4].payload.status==='FULL','initial full status not submitted');
  document.getElementById('result').textContent='PASS';
 }catch(error){document.getElementById('result').textContent='FAIL: '+error.message;}
})();`;
const html = '<meta charset="utf-8"><pre id="result">RUNNING</pre><div id="host"></div><template id="template"><style>'+css+'</style>'+template+'</template><script>'+setup+'</script><script>'+code+'</script><script>'+verify+'</script>';
const fixture = new URL('form.html', directory);
writeFileSync(fixture, html);
const chrome = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const run = spawnSync(chrome, ['--headless','--disable-gpu','--no-first-run','--no-default-browser-check',
  '--user-data-dir='+fileURLToPath(new URL('chrome-'+Date.now(), directory)), '--virtual-time-budget=3000','--dump-dom',fixture.href],
  {encoding:'utf8',timeout:20000,maxBuffer:4*1024*1024});
assert.equal(run.status, 0, run.error?.message || run.stderr);
const result = run.stdout.match(/<pre id="result">([^<]*)<\/pre>/)?.[1];
assert.equal(result, 'PASS');
console.log('PASS: browser create/edit form; independent options; required fields; exact payload; asset round trip; initial status; duplicate-click protection; compact layout and reset');
