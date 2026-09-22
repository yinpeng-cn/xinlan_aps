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

  const TURNAROUND_HOURS = 2;
  // 织轴台账只接受后端接口结果，页面不再内置演示数据。
  let beams = [];
  window.XinlanMasterData?.registerBeams(beams);

  // 织轴台账以 PostgreSQL 为准；接口不可用时页面显示空态。
  const beamToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem('access_token');if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==='string')return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return '';
  };
  async function beamApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(beamToken()?{Authorization:`Bearer ${beamToken()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  function fmtBeamTime(value){
    if(!value)return '—';
    const date=new Date(value);
    if(Number.isNaN(date.getTime()))return String(value).slice(0,16).replace('T',' ');
    const pad=(n)=>String(n).padStart(2,'0');
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  function mapBeamRow(row){
    const statusMap={AVAILABLE:'空轴',OCCUPIED:'使用中',DYEING:'染色中',FULL:'满轴',MOUNTING:'上织机中',TURNAROUND:'了机待周转'};
    const spec=String(row.specification||'');
    const widthMatch=spec.match(/(\d+(?:\.\d+)?)\s*米/);
    const type=widthMatch?`${widthMatch[1]}米轴型`:(row.beam_type||spec||'未维护轴型');
    return {id:row.id,code:row.beam_code,type,workshop:row.workshop_name||'未指定车间',area:row.location_code||'—',universal:row.is_universal!==false,compatibleMachines:Array.isArray(row.compatible_machine_types)?row.compatible_machine_types:[],status:statusMap[row.status]||row.status||'空轴',machine:row.current_machine_code||'—',order:row.current_order_no||'—',batchNo:row.current_batch_no||'—',start:'—',release:fmtBeamTime(row.expected_off_machine_at),actualOffMachineAt:fmtBeamTime(row.actual_off_machine_at),nextPlan:'—',nextStart:'—',nextRelease:'—',usage:'—',capacity:row.capacity,capacityUnit:row.capacity_unit,width:row.width,workshopId:row.workshop_id};
  }
  function backendBeamStatus(value){return ({'空轴':'AVAILABLE','染色中':'DYEING','满轴':'FULL','上织机中':'MOUNTING','使用中':'OCCUPIED','了机待周转':'TURNAROUND'})[value]||'AVAILABLE';}
  async function loadBeams(){
    try{const rows=await beamApi('/xinlan/beams');if(Array.isArray(rows)){beams=rows.map(mapBeamRow);beams.forEach(item=>{item.turnaroundHours=TURNAROUND_HOURS;});filteredBeams=[...beams];window.XinlanMasterData?.registerBeams(beams);renderBeams();showToast('已从后端加载织轴台账');}}
    catch(error){
      beams=[];filteredBeams=[];window.XinlanMasterData?.registerBeams([]);
      renderBeams();showToast(`织轴接口加载失败：${error.message}`);
    }
  }

  const statusClass = {'空轴':'idle','染色中':'dyeing','满轴':'full','上织机中':'mounting','使用中':'using','了机待周转':'turnaround'};
  let filteredBeams=[...beams];
  let beamEditingId=null;

  function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));}
  function compactOrder(b){return b.order&&b.order!=='—'?`${b.order}${b.batchNo&&b.batchNo!=='—'?` / ${b.batchNo}`:''}`:'—';}
  function nextText(b){return b.nextPlan&&b.nextPlan!=='—'?`${b.nextPlan}<br><small>${b.nextStart||'—'}</small>`:'—';}
  function compatText(b){return b.compatibleMachines.length?b.compatibleMachines.join('、'):'—';}

  function renderBeams(){
    const body=document.getElementById('beamTbody');
    body.innerHTML=filteredBeams.map(b=>`<tr data-code="${escapeHtml(b.code)}">
      <td><input type="checkbox" class="row-check" /></td>
      <td><span class="link detail-link">${escapeHtml(b.code)}</span></td>
      <td>${escapeHtml(b.type)}</td>
      <td>${escapeHtml(b.workshop)}</td>
      <td>${b.universal?'<span class="beam-yes">是</span>':'否'}</td>
      <td><span class="status ${statusClass[b.status]||'idle'}">${escapeHtml(b.status)}</span></td>
      <td>${escapeHtml(b.machine)}</td>
      <td title="${escapeHtml(compactOrder(b))}">${escapeHtml(compactOrder(b))}</td>
      <td>${escapeHtml(b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?`实际 ${b.actualOffMachineAt}`:(b.release&&b.release!=='—'?`预计 ${b.release}`:'—'))}</td>
      <td>${nextText(b)}</td>
      <td title="${escapeHtml(compatText(b))}">${escapeHtml(compatText(b))}</td>
      <td><div class="row-actions"><span class="row-action bind-link">调整计划</span><span class="row-action detail-link">详情</span><span class="row-action edit-beam-link">编辑</span><span class="row-action delete-beam-link">删除</span></div></td>
    </tr>`).join('');
    document.getElementById('currentCount').textContent=`当前显示 ${filteredBeams.length} 条`;
    // 原型中的 928 是静态演示数字；真实页面以当前后端筛选结果为准。
    const total=document.getElementById('beamTotalCount');if(total)total.textContent=filteredBeams.length;
  }

  function applyFilters(){
    const kw=document.getElementById('searchInput').value.trim().toLowerCase();
    const type=document.getElementById('typeFilter').value;
    const status=document.getElementById('statusFilter').value;
    const workshop=document.getElementById('areaFilter').value;
    filteredBeams=beams.filter(b=>(!kw||[b.code,b.machine,b.order,b.batchNo,b.nextPlan,...b.compatibleMachines].some(v=>String(v||'').toLowerCase().includes(kw)))&&(!type||b.type===type)&&(!status||b.status===status)&&(!workshop||b.workshop===workshop));
    renderBeams();
  }

  const beamPageConfig = {
    ledger: {
      title:'织轴台账',
      subtitle:'按编号维护轴型、绑定车间、兼容织机、执行状态、实际了机与下一计划占用。',
      alertTitle:'织轴占用以正式排产预占为准',
      alertDesc:'织轴按编号预占；正式排产同时校验轴型、目标织机兼容、染色前空轴可用和未来了机释放，缺口属于硬约束。',
      alertAction:'查看需求预测',
      syncText:'同步织轴台账', exportText:'导出织轴台账', showAdd:true
    },
    plan: {
      title:'占用计划',
      subtitle:'按编号查看空轴→染色中→满轴→上织机中→使用中→了机待周转→空轴的全生命周期占用。',
      alertTitle:'占用计划展示正式排产的织轴预占',
      alertDesc:'染色任务开始前即锁定具体空轴编号；执行延期不自动取消正式计划，而是形成红色织轴冲突等待计划员调整。',
      alertAction:'查看需求预测',
      syncText:'同步占用计划', exportText:'导出占用计划', showAdd:false
    },
    forecast: {
      title:'需求预测',
      subtitle:'结合目标织机兼容、当前空轴、预计了机、正式预占与周转缓冲滚动测算未来可用织轴。',
      alertTitle:'需求预测按锁定计划滚动测算',
      alertDesc:'优先调整染色/织造时窗、拆批错峰或调拨通用织轴；第一阶段不生成新增织轴采购建议。',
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
      showToast('织轴需求预测已重新测算');return;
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
    if(e.target.closest('.edit-beam-link')) openBeamEditor(code);
    if(e.target.closest('.delete-beam-link')) deleteBeam(code);
  });

  function machineTypeForBeam(b){return b.type.replace('轴型','织机');}
  function openDrawer(code){
    const b=beams.find(x=>x.code===code)||beams[0];
    document.getElementById('drawerTitle').textContent=b.code;
    document.getElementById('detailCode').textContent=b.code;
    document.getElementById('detailType').textContent=b.type;
    document.getElementById('detailArea').textContent=b.workshop;
    document.getElementById('detailUniversal').textContent=b.universal?'通用，可在兼容织机间调拨':'非通用';
    document.getElementById('detailStatus').innerHTML=`<span class="status ${statusClass[b.status]||'idle'}">${escapeHtml(b.status)}</span>`;
    document.getElementById('detailUsage').textContent=b.usage;
    document.getElementById('detailMachine').textContent=b.machine;
    document.getElementById('detailOrder').textContent=compactOrder(b);
    document.getElementById('detailStart').textContent=b.start;
    document.getElementById('detailRelease').textContent=b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?`实际了机 ${b.actualOffMachineAt}；周转完成 ${b.release}`:(b.release||'—');
    document.getElementById('detailNextPlan').textContent=b.nextPlan||'—';
    document.getElementById('detailNextStart').textContent=b.nextStart||'—';
    document.getElementById('detailMachineType').textContent=machineTypeForBeam(b);
    document.getElementById('detailCompatibleMachines').textContent=compatText(b);
    document.getElementById('detailTransferRule').textContent=b.universal?'通用：允许在兼容织机间调拨':'非通用：优先且限定绑定车间';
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
  document.getElementById('addBtn').addEventListener('click',()=>{beamEditingId=null;document.getElementById('newCode').disabled=false;});
  document.querySelectorAll('[data-close-modal],[data-close-bind]').forEach(b=>b.addEventListener('click',closeModals));
  document.getElementById('modalMask').addEventListener('click',closeModals);

  function openBind(code){
    const b=beams.find(x=>x.code===code)||beams[0];
    document.getElementById('bindBeamCode').value=b.code;
    document.getElementById('bindOrder').value=compactOrder(b)==='—'?'':compactOrder(b);
    const select=document.getElementById('bindMachine');
    select.innerHTML=b.compatibleMachines.map(id=>`<option value="${escapeHtml(id)}" ${id===b.machine?'selected':''}>${escapeHtml(id)}（${escapeHtml(machineTypeForBeam(b))}，兼容）</option>`).join('');
    openModal('bindModal');
  }
  document.getElementById('bindFromDrawer').addEventListener('click',()=>{const code=document.getElementById('detailCode').textContent;closeDrawer();openBind(code);});

  // 下拉选项改为取台账真实取值：原型内置的「2.2/2.3/2.5米轴型、织造一/二车间、织轴库A区」
  // 跟 ERP 口径（必佳乐新、4/13 这类）完全不是一个词，回填时选不中 → select 变空 →
  // 一次保存就把轴型/库位写成空字符串。
  function fillBeamSelect(id, values, current){
    const el=document.getElementById(id);if(!el)return;
    const options=[...new Set([current,...(values||[])].map(value=>String(value??'').trim()).filter(Boolean))];
    el.innerHTML=options.map(value=>`<option${value===String(current??'').trim()?' selected':''}>${escapeHtml(value)}</option>`).join('');
    el.value=String(current??'').trim();
  }
  function openBeamEditor(code){
    const item=beams.find(row=>row.code===code);if(!item)return;
    beamEditingId=item.id;
    document.getElementById('newCode').value=item.code;document.getElementById('newCode').disabled=true;
    const ledgerWorkshops=[...beams.map(row=>row.workshop),...(window.XinlanMasterData?.getMachines?.()||[]).map(row=>row.workshop)];
    fillBeamSelect('newType',beams.map(row=>row.type),item.type);
    fillBeamSelect('newWorkshop',ledgerWorkshops,item.workshop);
    fillBeamSelect('newArea',beams.map(row=>row.area),item.area);
    document.getElementById('newStatus').value=item.status;openModal('addModal');
  }
  async function deleteBeam(code){
    const item=beams.find(row=>row.code===code);if(!item||!confirm(`确认删除织轴 ${code} 吗？`))return;
    try{await beamApi(`/xinlan/beams/${item.id}`,{method:'DELETE'});beams=beams.filter(row=>row.code!==code);filteredBeams=filteredBeams.filter(row=>row.code!==code);window.XinlanMasterData?.registerBeams(beams);renderBeams();showToast('织轴已删除');}catch(error){showToast(`删除失败：${error.message}`);}
  }
  document.getElementById('saveNewBeam').addEventListener('click',async()=>{
    const code=document.getElementById('newCode').value.trim();
    if(!code){showToast('请填写织轴编号');return;}
    if(!beamEditingId&&beams.some(b=>b.code===code)){showToast('织轴编号已存在');return;}
    const type=document.getElementById('newType').value, workshopName=document.getElementById('newWorkshop').value;
    const area=document.getElementById('newArea').value, status=backendBeamStatus(document.getElementById('newStatus').value);
    const workshopId=beams.find(item=>item.workshop===workshopName&&item.workshopId)?.workshopId||null;
    const editing=beamEditingId?beams.find(item=>item.id===beamEditingId):null;
    let payload;
    if(editing){
      // 只发改动过的列：后端 BeamUpdate 是 exclude_unset，未提交的列保持原值。
      // 原来固定提交 capacity/width/specification，等于每改一次状态就把容量、门幅、规格清成空值。
      payload={};
      if(String(type).trim()!==String(editing.type).trim())payload.beam_type=type;
      if(String(area).trim()!==String(editing.area).trim())payload.location_code=area;
      if(status!==editing.status)payload.status=status;
      if(workshopId!==editing.workshopId)payload.workshop_id=workshopId;
      if(!Object.keys(payload).length){closeModals();beamEditingId=null;document.getElementById('newCode').disabled=false;showToast('没有需要保存的改动');return;}
    }else{
      payload={beam_code:code,beam_type:type,specification:type,capacity:null,capacity_unit:'M',width:null,workshop_id:workshopId,location_code:area,status};
    }
    try{const row=await beamApi(beamEditingId?`/xinlan/beams/${beamEditingId}`:'/xinlan/beams',{method:beamEditingId?'PUT':'POST',body:JSON.stringify(payload)});const mapped=mapBeamRow(row);if(beamEditingId){beams=beams.map(item=>item.id===beamEditingId?mapped:item);}else{beams.unshift(mapped);}filteredBeams=[...beams];window.XinlanMasterData?.registerBeams(beams);renderBeams();closeModals();beamEditingId=null;document.getElementById('newCode').disabled=false;showToast('织轴已保存到后端');}catch(error){showToast(`织轴保存失败：${error.message}`);}
  });

  document.getElementById('confirmBind').addEventListener('click',()=>{
    const code=document.getElementById('bindBeamCode').value,b=beams.find(x=>x.code===code),machine=document.getElementById('bindMachine').value;
    if(!b)return;
    if(machine&&!b.compatibleMachines.includes(machine)){showToast('目标织机与该织轴不兼容');return;}
    const orderText=document.getElementById('bindOrder').value||'待指定';
    b.nextPlan=orderText;b.nextStart='待正式排产';b.nextRelease='待正式排产';
    applyFilters();window.XinlanMasterData?.registerBeams(beams);closeModals();showToast('下一计划预占已更新；当前执行状态未被人工改写');
  });

  const toast=document.getElementById('toast');let toastTimer;
  function showToast(text){document.getElementById('toastText').textContent=text;toast.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.classList.remove('show'),2200);}
  document.getElementById('syncBtn').addEventListener('click',async()=>{
    const overlay=document.getElementById('syncOverlay');overlay.classList.add('show');
    try{await loadBeams();overlay.classList.remove('show');showToast('织轴台账已从后端同步');}catch(error){overlay.classList.remove('show');showToast(`同步失败：${error.message}`);}
  });
  document.getElementById('exportBtn').addEventListener('click',()=>{
    const rows=[['织轴编号','轴型','绑定车间','通用属性','当前状态','当前织机','当前订单/批次','预计/实际了机','下一计划','下一计划开始','适配织机'],...filteredBeams.map(b=>[b.code,b.type,b.workshop,b.universal?'通用':'非通用',b.status,b.machine,compactOrder(b),b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?b.actualOffMachineAt:b.release,b.nextPlan,b.nextStart,compatText(b)])];
    const csv='\ufeff'+rows.map(r=>r.map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')).join('\n');
    const blob=new Blob([csv],{type:'text/csv;charset=utf-8'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='织轴台账.csv';a.click();URL.revokeObjectURL(a.href);showToast('织轴台账已导出');
  });

  const admin=document.getElementById('adminBox');
  admin.addEventListener('click',e=>{e.stopPropagation();admin.classList.toggle('open');});
  document.addEventListener('click',()=>admin.classList.remove('open'));
  admin.querySelector('.admin-menu').addEventListener('click',e=>e.stopPropagation());

  renderBeams();
  switchTab('ledger');
  loadBeams();
})();
