(function(){
  "use strict";
  const host = window.XinlanModuleRegistry && window.XinlanModuleRegistry.getHost("warp-beam");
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

const beams = [
  {code:'JZ-230-0018',type:'2.3米轴型',area:'织造车间',status:'使用中',machine:'ZJ-023',order:'PO2607018-01',start:'2026/07/05 08:00',release:'2026/07/08 15:30',usage:'218 天'},
  {code:'JZ-230-0032',type:'2.3米轴型',area:'经轴库A区',status:'计划预留',machine:'ZJ-061',order:'PO2607041-02',start:'2026/07/07 08:00',release:'2026/07/10 18:00',usage:'166 天'},
  {code:'JZ-220-0116',type:'2.2米轴型',area:'维修区',status:'维修中',machine:'—',order:'—',start:'2026/07/05 16:18',release:'2026/07/07 18:00',usage:'302 天'},
  {code:'JZ-230-0065',type:'2.3米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'194 天'},
  {code:'JZ-230-0073',type:'2.3米轴型',area:'经轴库B区',status:'计划预留',machine:'ZJ-044',order:'PO2607052-01',start:'2026/07/08 08:00',release:'2026/07/11 16:00',usage:'121 天'},
  {code:'JZ-220-0084',type:'2.2米轴型',area:'织造车间',status:'使用中',machine:'ZJ-012',order:'PO2607026-02',start:'2026/07/04 13:00',release:'2026/07/07 10:30',usage:'277 天'},
  {code:'JZ-230-0091',type:'2.3米轴型',area:'织造车间',status:'使用中',machine:'ZJ-052',order:'PO2607008-01',start:'2026/07/05 06:00',release:'2026/07/07 22:00',usage:'88 天'},
  {code:'JZ-220-0046',type:'2.2米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'351 天'},
  {code:'JZ-230-0105',type:'2.3米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'56 天'},
  {code:'JZ-230-0112',type:'2.3米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'42 天'},
  {code:'JZ-230-0118',type:'2.3米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'31 天'},
  {code:'JZ-230-0124',type:'2.3米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'18 天'},
  {code:'JZ-220-0128',type:'2.2米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'25 天'},
  {code:'JZ-220-0130',type:'2.2米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'16 天'},
  {code:'JZ-220-0132',type:'2.2米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'9 天'},
  {code:'JZ-230-0136',type:'2.3米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'22 天'},
  {code:'JZ-230-0142',type:'2.3米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'15 天'},
  {code:'JZ-230-0148',type:'2.3米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'11 天'},
  {code:'JZ-230-0154',type:'2.3米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'4 天'},
  {code:'JZ-250-0122',type:'2.5米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',batchNo:'—',start:'—',release:'—',turnaroundHours:2,usage:'1 天'},
  {code:'JZ-250-0135',type:'2.5米轴型',area:'经轴库A区',status:'空闲',machine:'—',order:'—',batchNo:'—',start:'—',release:'—',turnaroundHours:2,usage:'28 天'},
  {code:'JZ-250-0138',type:'2.5米轴型',area:'经轴库B区',status:'空闲',machine:'—',order:'—',batchNo:'—',start:'—',release:'—',turnaroundHours:2,usage:'14 天'},
  {code:'JZ-250-0007',type:'2.5米轴型',area:'织造二车间',status:'使用中',machine:'W2-09',order:'MO2607018',batchNo:'PC-02',start:'2026/07/24 08:00',release:'2026/08/05 20:00',turnaroundHours:2,usage:'246 天'},
  {code:'JZ-250-0140',type:'2.5米轴型',area:'织造一车间',status:'计划预留',machine:'W1-12',order:'MO2607041',batchNo:'PC-01',start:'2026/08/06 00:00',release:'2026/08/06 12:00',turnaroundHours:2,usage:'6 天'},
  {code:'JZ-250-0142',type:'2.5米轴型',area:'织造二车间',status:'计划预留',machine:'W2-09',order:'MO2607049',batchNo:'PC-01',start:'2026/08/06 14:00',release:'2026/08/07 08:00',turnaroundHours:2,usage:'11 天'},
  {code:'JZ-250-0144',type:'2.5米轴型',area:'织造一车间',status:'计划预留',machine:'W1-12',order:'MO2607053',batchNo:'PC-01',start:'2026/08/07 10:00',release:'2026/08/08 16:00',turnaroundHours:2,usage:'19 天'},
  {code:'JZ-250-0146',type:'2.5米轴型',area:'织造二车间',status:'计划预留',machine:'W2-09',order:'MO2607058',batchNo:'PC-01',start:'2026/08/08 18:00',release:'2026/08/09 08:00',turnaroundHours:2,usage:'23 天'},
  {code:'JZ-250-0148',type:'2.5米轴型',area:'织造一车间',status:'计划预留',machine:'W1-12',order:'MO2607065',batchNo:'PC-01',start:'2026/08/09 10:00',release:'2026/08/10 12:00',turnaroundHours:2,usage:'31 天'},
  {code:'JZ-250-0150',type:'2.5米轴型',area:'织造二车间',status:'计划预留',machine:'W2-09',order:'MO2607072',batchNo:'PC-05',start:'2026/08/10 14:00',release:'2026/08/11 08:00',turnaroundHours:2,usage:'8 天'},
  {code:'JZ-250-0152',type:'2.5米轴型',area:'织造一车间',status:'计划预留',machine:'W1-12',order:'MO2607075',batchNo:'PC-01',start:'2026/08/11 10:00',release:'2026/08/12 18:00',turnaroundHours:2,usage:'17 天'},
  {code:'JZ-250-0068',type:'2.5米轴型',area:'维修区',status:'维修中',machine:'—',order:'—',batchNo:'—',start:'2026/08/01 07:40',release:'2026/08/08 17:00',turnaroundHours:4,usage:'415 天'},
  {code:'JZ-250-0154',type:'2.5米轴型',area:'封存区',status:'停用',machine:'—',order:'—',batchNo:'—',start:'—',release:'—',turnaroundHours:0,usage:'532 天'}
];

beams.forEach(item=>{
  item.machine=window.XinlanMasterData?.normalizeMachineId(item.machine)||item.machine;
  item.order=window.XinlanMasterData?.normalizeOrderNo(item.order)||item.order;
});
window.XinlanMasterData?.registerBeams(beams);

const statusClass = {'空闲':'idle','使用中':'using','计划预留':'reserved','维修中':'repair','停用':'repair'};
let filteredBeams=[...beams];

function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));}

function renderBeams(){
  const body=document.getElementById('beamTbody');
  body.innerHTML=filteredBeams.map(b=>`<tr data-code="${escapeHtml(b.code)}">
    <td><input type="checkbox" class="row-check" /></td>
    <td><span class="link detail-link">${escapeHtml(b.code)}</span></td>
    <td>${escapeHtml(b.type)}</td>
    <td>${escapeHtml(b.area)}</td>
    <td><span class="status ${statusClass[b.status]}">${escapeHtml(b.status)}</span></td>
    <td>${escapeHtml(b.machine)}</td>
    <td title="${escapeHtml(b.order)}">${escapeHtml(b.order)}</td>
    <td>${escapeHtml(b.start)}</td>
    <td>${escapeHtml(b.release)}</td>
    <td>${escapeHtml(b.usage)}</td>
    <td><div class="row-actions"><span class="row-action bind-link">绑定</span><span class="row-action detail-link">详情</span></div></td>
  </tr>`).join('');
  document.getElementById('currentCount').textContent=`当前显示 ${filteredBeams.length} 条`;
}

function applyFilters(){
  const kw=document.getElementById('searchInput').value.trim().toLowerCase();
  const type=document.getElementById('typeFilter').value;
  const status=document.getElementById('statusFilter').value;
  const area=document.getElementById('areaFilter').value;
  filteredBeams=beams.filter(b=>(!kw||[b.code,b.machine,b.order].some(v=>String(v).toLowerCase().includes(kw)))&&(!type||b.type===type)&&(!status||b.status===status)&&(!area||b.area===area));
  renderBeams();
}

const beamPageConfig = {
  ledger: {
    title:'经轴台账',
    subtitle:'统一维护经轴台账、轴型、存放区域、织机绑定及资源状态。',
    alertTitle:'未来两天存在经轴缺口',
    alertDesc:'2.3 米轴型预计需求 40 个，届时可用 30 个，预计缺口 10 个。建议优先释放低优先级预留或补充经轴。',
    alertAction:'查看需求预测',
    syncText:'同步经轴台账', exportText:'导出经轴台账', showAdd:true
  },
  plan: {
    title:'占用计划',
    subtitle:'按时间查看经轴使用、计划预留、维修和释放安排，辅助识别资源冲突。',
    alertTitle:'当前有 42 个经轴处于计划预留状态',
    alertDesc:'已锁定生产批次将形成经轴硬占用；如需调整，应先确认订单优先级和织机上机时间。',
    alertAction:'查看需求预测',
    syncText:'同步占用计划', exportText:'导出占用计划', showAdd:false
  },
  forecast: {
    title:'需求预测',
    subtitle:'结合锁定计划、待排任务、预计释放与维修状态，滚动测算未来 7、14、30 天经轴供需。',
    alertTitle:'2.3 米轴型在 07/08—07/09 存在预测缺口',
    alertDesc:'最大缺口 10 个，建议调整低优先级批次、提前释放经轴或补充对应轴型。',
    alertAction:'重新测算',
    syncText:'同步排产数据', exportText:'导出需求预测', showAdd:false
  }
};

function setButtonText(button, text){
  if(!button) return;
  const svg = button.querySelector('svg');
  button.innerHTML = '';
  if(svg) button.appendChild(svg);
  button.appendChild(document.createTextNode((svg ? ' ' : '') + text));
}

function switchTab(name){
  if(!beamPageConfig[name]) name='ledger';
  document.querySelectorAll('.beam-submenu-item').forEach(t=>t.classList.toggle('active',t.dataset.beamTab===name));
  document.querySelectorAll('.module-panel').forEach(p=>p.classList.toggle('active',p.id===`panel-${name}`));
  const cfg=beamPageConfig[name];
  document.getElementById('beamModuleTitle').textContent=cfg.title;
  document.getElementById('beamModuleSubtitle').textContent=cfg.subtitle;
  document.getElementById('beamAlertTitle').textContent=cfg.alertTitle;
  document.getElementById('beamAlertDesc').textContent=cfg.alertDesc;
  const alertBtn=document.getElementById('beamAlertAction');
  alertBtn.textContent=cfg.alertAction;
  alertBtn.dataset.openTab='forecast';
  setButtonText(document.getElementById('syncBtn'),cfg.syncText);
  setButtonText(document.getElementById('exportBtn'),cfg.exportText);
  document.getElementById('addBtn').style.display=cfg.showAdd?'inline-flex':'none';
}

document.querySelectorAll('.beam-submenu-item').forEach(t=>t.addEventListener('click',()=>switchTab(t.dataset.beamTab)));
document.querySelectorAll('[data-open-tab]').forEach(el=>el.addEventListener('click',()=>{
  if(el.id==='beamAlertAction' && document.querySelector('.beam-submenu-item.active')?.dataset.beamTab==='forecast'){
    showToast('需求预测已重新测算');
    return;
  }
  switchTab(el.dataset.openTab);
}));
['searchInput','typeFilter','statusFilter','areaFilter'].forEach(id=>document.getElementById(id).addEventListener(id==='searchInput'?'input':'change',applyFilters));
document.getElementById('resetFilter').addEventListener('click',()=>{['searchInput','typeFilter','statusFilter','areaFilter'].forEach(id=>document.getElementById(id).value='');applyFilters();});

document.getElementById('selectAll').addEventListener('change',e=>document.querySelectorAll('.row-check').forEach(c=>c.checked=e.target.checked));

document.getElementById('beamTbody').addEventListener('click',e=>{
  const tr=e.target.closest('tr'); if(!tr)return;
  const code=tr.dataset.code;
  if(e.target.closest('.detail-link')) openDrawer(code);
  if(e.target.closest('.bind-link')) openBind(code);
});


function openDrawer(code){
  const b=beams.find(x=>x.code===code)||beams[0];
  document.getElementById('drawerTitle').textContent=b.code;
  document.getElementById('detailCode').textContent=b.code;
  document.getElementById('detailType').textContent=b.type;
  document.getElementById('detailArea').textContent=b.area;
  document.getElementById('detailStatus').innerHTML=`<span class="status ${statusClass[b.status]}">${b.status}</span>`;
  document.getElementById('detailUsage').textContent=b.usage;
  document.getElementById('detailMachine').textContent=b.machine;
  document.getElementById('detailOrder').textContent=b.order;
  document.getElementById('detailStart').textContent=b.start;
  document.getElementById('detailRelease').textContent=b.release;
  document.getElementById('drawerMask').classList.add('show');
  document.getElementById('detailDrawer').classList.add('show');
}
function closeDrawer(){document.getElementById('drawerMask').classList.remove('show');document.getElementById('detailDrawer').classList.remove('show');}
document.getElementById('closeDrawer').onclick=closeDrawer;
document.getElementById('drawerCloseBtn').onclick=closeDrawer;
document.getElementById('drawerMask').onclick=closeDrawer;

function openModal(id){document.getElementById('modalMask').classList.add('show');document.getElementById(id).classList.add('show');}
function closeModals(){document.getElementById('modalMask').classList.remove('show');document.querySelectorAll('.modal').forEach(m=>m.classList.remove('show'));}
document.getElementById('addBtn').addEventListener('click',()=>openModal('addModal'));
document.querySelectorAll('[data-close-modal],[data-close-bind]').forEach(b=>b.addEventListener('click',closeModals));
document.getElementById('modalMask').addEventListener('click',closeModals);

function openBind(code){
  const b=beams.find(x=>x.code===code)||beams[0];
  document.getElementById('bindBeamCode').value=b.code;
  document.getElementById('bindOrder').value=b.order==='—'?'':b.order;
  openModal('bindModal');
}
document.getElementById('bindFromDrawer').addEventListener('click',()=>{const code=document.getElementById('detailCode').textContent;closeDrawer();openBind(code);});

document.getElementById('saveNewBeam').addEventListener('click',()=>{
  const code=document.getElementById('newCode').value.trim();
  if(!code){showToast('请填写经轴编号');return;}
  if(beams.some(b=>b.code===code)){showToast('经轴编号已存在');return;}
  const item={code,type:document.getElementById('newType').value,area:document.getElementById('newArea').value,status:'空闲',machine:'—',order:'—',start:'—',release:'—',usage:'0 天'};
  beams.unshift(item);filteredBeams=[...beams];renderBeams();closeModals();showToast('经轴已新增');
});

document.getElementById('confirmBind').addEventListener('click',()=>{
  const code=document.getElementById('bindBeamCode').value;
  const b=beams.find(x=>x.code===code);
  if(b){b.machine=document.getElementById('bindMachine').value.split('（')[0];b.order=document.getElementById('bindOrder').value||'待指定';b.status='计划预留';b.area='织造车间';b.start='2026/07/07 08:00';b.release='2026/07/09 18:00';}
  applyFilters();closeModals();showToast('织机绑定已更新');
});

const toast=document.getElementById('toast');let toastTimer;
function showToast(text){document.getElementById('toastText').textContent=text;toast.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.classList.remove('show'),2200);}

document.getElementById('syncBtn').addEventListener('click',()=>{
  const overlay=document.getElementById('syncOverlay');overlay.classList.add('show');
  setTimeout(()=>{overlay.classList.remove('show');showToast('经轴台账、织机绑定和占用状态同步完成');},1200);
});

document.getElementById('exportBtn').addEventListener('click',()=>{
  const rows=[['经轴编号','轴型','存放区域','状态','当前织机','当前订单/批次','占用开始','预计释放','累计使用'],...filteredBeams.map(b=>[b.code,b.type,b.area,b.status,b.machine,b.order,b.start,b.release,b.usage])];
  const csv='\ufeff'+rows.map(r=>r.map(v=>'"'+String(v).replace(/"/g,'""')+'"').join(',')).join('\n');
  const blob=new Blob([csv],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='经轴台账.csv';a.click();URL.revokeObjectURL(a.href);showToast('经轴台账已导出');
});

const admin=document.getElementById('adminBox');
admin.addEventListener('click',e=>{e.stopPropagation();admin.classList.toggle('open');});
document.addEventListener('click',()=>admin.classList.remove('open'));
admin.querySelector('.admin-menu').addEventListener('click',e=>e.stopPropagation());

renderBeams();
switchTab('ledger');


})();
