(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost?.("equipment-fault");
  const root=host?.shadowRoot;
  if(!root)return;

  const q=id=>root.getElementById(id);
  const qa=selector=>[...root.querySelectorAll(selector)];
  let records=[];
  let current=null;
  let recordsMessage="正在读取停机记录…";
  let loadRequest=null;
  let recordsRequest=null;

  const token=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");
      if(!raw)continue;
      try{
        const value=JSON.parse(raw);
        if(typeof value==="string")return value;
        if(value?.access_token)return value.access_token;
      }catch(_){}
      return raw;
    }
    return "";
  };

  async function api(url,options={}){
    const response=await fetch(`/api/v1${url}`,{
      ...options,
      credentials:"include",
      headers:{
        "Content-Type":"application/json",
        ...(token()?{Authorization:`Bearer ${token()}`} : {}),
        ...(options.headers||{})
      }
    });
    const body=await response.json().catch(()=>({}));
    if(!response.ok||body.success===false)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }

  const typeText={fault:"故障停机",maintenance:"计划保养",repair:"维修检修",locked:"MES锁机"};
  const statusText={unavailable:"不可用",recovering:"待恢复",recovered:"已恢复"};
  const esc=value=>String(value??"").replace(/[&<>"']/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
  const emptyRow=(columns,message)=>`<tr><td colspan="${columns}" class="fault-empty">${esc(message)}</td></tr>`;

  function formatDateTime(value){
    if(!value)return "";
    const date=new Date(value);
    if(Number.isNaN(date.getTime()))return String(value).replace("T"," ").slice(0,16);
    return date.toLocaleString("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
  }

  function toast(text,error=false){
    const element=q("faultToast");
    element.textContent=text;
    element.className=`fault-toast show ${error?"error":"success"}`;
    clearTimeout(toast.timer);
    toast.timer=setTimeout(()=>{element.className="fault-toast"},2400);
  }

  function activeRows(){
    return records.filter(row=>row.status!=="recovered");
  }

  // 将后端读取的停机时窗继续传给原型中的排产计算模块。
  function syncToMaster(){
    const master=window.XinlanMasterData;
    if(!master)return;
    master.registerFaults(records.map(row=>({
      id:row.record_id,
      device:row.device_code,
      deviceName:row.device_name,
      workshop:row.workshop,
      desc:row.reason,
      type:typeText[row.type]||row.type,
      status:row.status==="recovered"?"recovered":row.status==="recovering"?"confirm":"repairing",
      time:row.start_at,
      expected:row.expected_recover_at,
      recovery:row.actual_recover_at,
      impact:row.affected_task_count,
      source:row.source,
      readOnly:true,
      tasks:row.affected_tasks||[]
    })));
    master.registerCalendarExceptions(activeRows().map(row=>({
      id:`SYNC-${row.record_id}`,
      machineId:row.device_code,
      machineName:row.device_name,
      workshop:row.workshop,
      type:typeText[row.type]||row.type,
      start:row.start_at,
      end:row.actual_recover_at||row.expected_recover_at,
      action:"排程避让",
      source:row.source,
      sourceDoc:row.source_no,
      active:true,
      readOnly:true
    })));
  }

  function filters(){
    return {
      keyword:q("faultSearchInput").value.trim().toLowerCase(),
      workshop:q("faultWorkshopFilter").value,
      type:q("faultTypeFilter").value,
      status:q("faultStatusFilter").value,
      source:q("faultSourceFilter").value
    };
  }

  function currentFiltered(){
    const filter=filters();
    return activeRows().filter(row=>{
      const text=[row.source_no,row.device_code,row.device_name,row.reason].join(" ").toLowerCase();
      return (!filter.keyword||text.includes(filter.keyword))
        &&(!filter.workshop||row.workshop===filter.workshop)
        &&(!filter.type||row.type===filter.type)
        &&(!filter.status||row.status===filter.status)
        &&(!filter.source||row.source===filter.source);
    });
  }

  function updateFilterOptions(){
    const workshops=[...new Set(records.map(row=>row.workshop).filter(Boolean))];
    const sources=[...new Set(records.map(row=>row.source).filter(Boolean))];
    q("faultWorkshopFilter").innerHTML=`<option value="">全部车间</option>${workshops.map(value=>`<option value="${esc(value)}">${esc(value)}</option>`).join("")}`;
    q("faultSourceFilter").innerHTML=`<option value="">全部来源</option>${sources.map(value=>`<option value="${esc(value)}">${esc(value)}</option>`).join("")}`;
  }

  function renderStats(summary){
    if(recordsMessage){
      for(const id of ["faultStatUnavailable","faultStatMaintenance","faultStatPendingRecovery","faultStatImpact"]){
        q(id).textContent="—";
      }
      q("faultLastSync").textContent=recordsMessage;
      return;
    }
    const active=activeRows();
    q("faultStatUnavailable").textContent=summary?.unavailable_device_count??new Set(active.map(row=>row.device_code)).size;
    q("faultStatMaintenance").textContent=summary?.maintenance_or_repair_count??active.filter(row=>row.type==="maintenance"||row.type==="repair").length;
    q("faultStatPendingRecovery").textContent=summary?.pending_recovery_count??active.filter(row=>row.status==="recovering").length;
    q("faultStatImpact").textContent=summary?.affected_task_count??active.reduce((total,row)=>total+Number(row.affected_task_count||0),0);
    q("faultLastSync").textContent=formatDateTime(summary?.last_sync_at||records.map(row=>row.last_sync_at).filter(Boolean).sort().at(-1))||"暂无更新时间";
  }

  function statusBadge(row){
    const className=row.status==="unavailable"?"repairing":row.status==="recovering"?"confirm":"recovered";
    return `<span class="fault-status ${className}">${statusText[row.status]||row.status}</span>`;
  }

  function renderCurrent(){
    const rows=currentFiltered();
    q("faultVisibleCount").textContent=recordsMessage?"":`当前 ${rows.length} 条`;
    q("faultCurrentBody").innerHTML=rows.map(row=>`<tr>
      <td><span class="fault-code" data-action="detail" data-id="${esc(row.record_id)}">${esc(row.source_no)}</span></td>
      <td><span class="equipment-source-badge ${esc(String(row.source||"").toLowerCase())}">${esc(row.source)}</span></td>
      <td><div class="fault-device-name">${esc(row.device_code)} · ${esc(row.device_name)}</div><div class="fault-device-sub">${esc(row.workshop)}</div></td>
      <td>${esc(typeText[row.type]||row.type)}</td>
      <td>${statusBadge(row)}</td>
      <td>${formatDateTime(row.start_at)}</td>
      <td>${formatDateTime(row.actual_recover_at||row.expected_recover_at)||"待同步"}</td>
      <td>${row.affected_task_count?`<span class="fault-impact-link" data-action="detail" data-id="${esc(row.record_id)}">${row.affected_task_count}项</span>`:'<span class="fault-no-impact">无</span>'}</td>
      <td>${formatDateTime(row.last_sync_at)}</td>
      <td><span class="fault-action-link" data-action="detail" data-id="${esc(row.record_id)}">查看详情</span><span class="fault-action-link" data-action="upstream" data-id="${esc(row.record_id)}">上游单据</span></td>
    </tr>`).join("")||emptyRow(10,recordsMessage||"暂无符合条件的设备停机记录");
  }

  function renderHistory(){
    const rows=records.filter(row=>row.status==="recovered");
    q("faultHistoryBody").innerHTML=rows.map(row=>`<tr>
      <td><span class="fault-code" data-action="detail" data-id="${esc(row.record_id)}">${esc(row.source_no)}</span></td>
      <td>${esc(row.device_code)} · ${esc(row.device_name)}</td>
      <td>${esc(typeText[row.type]||row.type)}</td>
      <td>${esc(row.reason)}</td>
      <td>${formatDateTime(row.start_at)}</td>
      <td>${formatDateTime(row.actual_recover_at||row.expected_recover_at)}</td>
      <td>${hoursBetween(row.start_at,row.actual_recover_at||row.expected_recover_at)} h</td>
      <td>${esc(row.source)}</td>
      <td><span class="fault-action-link" data-action="detail" data-id="${esc(row.record_id)}">查看</span></td>
    </tr>`).join("")||emptyRow(9,recordsMessage||"暂无已恢复的历史记录");
  }

  function hoursBetween(start,end){
    const value=(new Date(end).getTime()-new Date(start).getTime())/3600000;
    return Number.isFinite(value)&&value>=0?value.toFixed(1):"-";
  }

  function renderStatsChart(){
    if(recordsMessage){
      q("faultBarChart").textContent=recordsMessage;
      q("faultRankList").textContent=recordsMessage;
      return;
    }
    const byDay={};
    const byDevice={};
    records.forEach(row=>{
      const day=formatDateTime(row.start_at).slice(0,10)||"未知";
      const hours=Number(hoursBetween(row.start_at,row.actual_recover_at||row.expected_recover_at));
      if(Number.isFinite(hours)){
        byDay[day]=(byDay[day]||0)+hours;
        byDevice[row.device_code]=(byDevice[row.device_code]||0)+hours;
      }
    });
    const days=Object.entries(byDay).sort((a,b)=>a[0].localeCompare(b[0])).slice(-6);
    const max=Math.max(...days.map(([,hours])=>hours),1);
    q("faultBarChart").innerHTML=days.map(([day,hours])=>`<div class="fault-bar-item"><div class="fault-bar-value">${hours.toFixed(1)}</div><div class="fault-bar" style="height:${Math.max(4,hours/max*180)}px"></div><div class="fault-bar-label">${esc(day.slice(5))}</div></div>`).join("")||'<div class="fault-empty">暂无停机统计</div>';
    q("faultRankList").innerHTML=Object.entries(byDevice).sort((a,b)=>b[1]-a[1]).slice(0,6).map(([device,hours],index)=>`<div class="fault-rank-row"><span class="fault-rank-no">${index+1}</span><span class="fault-rank-name">${esc(device)}</span><span class="fault-rank-hours">${hours.toFixed(1)} h</span></div>`).join("")||'<div class="fault-empty">暂无停机排行</div>';
  }

  function render(summary){
    renderStats(summary);
    renderCurrent();
    renderHistory();
    renderStatsChart();
  }

  function detailHtml(row){
    const tasks=row.affected_tasks||[];
    return `<div class="fault-detail-grid">
      <div class="fault-detail-label">来源单号</div><div class="fault-detail-value">${esc(row.source_no)}</div>
      <div class="fault-detail-label">数据来源</div><div class="fault-detail-value"><span class="equipment-source-badge ${esc(String(row.source||"").toLowerCase())}">${esc(row.source)}</span></div>
      <div class="fault-detail-label">设备</div><div class="fault-detail-value">${esc(row.workshop)} · ${esc(row.device_code)}（${esc(row.device_name)}）</div>
      <div class="fault-detail-label">当前状态</div><div class="fault-detail-value">${statusBadge(row)}</div>
      <div class="fault-detail-label">停机类型</div><div class="fault-detail-value">${esc(typeText[row.type]||row.type)}</div>
      <div class="fault-detail-label">预计恢复</div><div class="fault-detail-value">${formatDateTime(row.actual_recover_at||row.expected_recover_at)||"待同步"}</div>
      <div class="fault-detail-label">原因/内容</div><div class="fault-detail-value" style="grid-column:2/5">${esc(row.reason)}</div>
      <div class="fault-detail-label">最近同步</div><div class="fault-detail-value">${formatDateTime(row.last_sync_at)}</div>
      <div class="fault-detail-label">APS权限</div><div class="fault-detail-value">只读；设备事实状态由 ERP/MES 或当前 PostgreSQL 快照维护</div>
    </div>
    <div class="fault-section-title">APS排产影响</div>
    ${tasks.length?`<table class="fault-impact-table"><thead><tr><th>任务</th><th>状态</th><th>计划时窗</th><th>预警</th></tr></thead><tbody>${tasks.map(task=>`<tr><td>${esc(task.task_no)}</td><td>${esc(task.status)}</td><td>${formatDateTime(task.start_at)} 至 ${formatDateTime(task.end_at)}</td><td>${esc(task.warning_text||"-")}</td></tr>`).join("")}</tbody></table>`:'<div style="color:#909399;padding:10px 0">当前未识别到受影响的已排任务。</div>'}
    <div class="fault-section-title">处理边界</div>
    <div class="equipment-readonly-note">设备故障、保养、维修和恢复状态不在 APS 页面直接修改。当前页面展示设备状态与停机记录。</div>`;
  }

  function openDrawer(row){
    current=row;
    q("faultDrawerTitle").textContent=`${row.source_no} · ${row.device_code}`;
    q("faultDrawerSub").textContent=`${row.source}同步 · ${typeText[row.type]||row.type}`;
    q("faultDrawerBody").innerHTML=detailHtml(row);
    q("faultDrawerMask").classList.add("open");
  }

  function closeDrawer(){
    q("faultDrawerMask").classList.remove("open");
    current=null;
  }

  async function loadDevices(){
    const tbody=q("faultDevicesBody");
    tbody.innerHTML=emptyRow(6,"正在读取设备台账…");
    try{
      const rows=await api("/xinlan/equipment/faults/devices");
      tbody.innerHTML=rows.map(row=>`<tr>
        <td>${esc(row.machine_code)}</td>
        <td>${esc(row.machine_name)}</td>
        <td>${esc(row.workshop_name||"未分配车间")}</td>
        <td>${esc(row.status==="AVAILABLE"?"可排":row.status||"未知")}</td>
        <td>${esc(row.source_system||"未标注")}</td>
        <td>${esc(formatDateTime(row.updated_time)||"暂无更新时间")}</td>
      </tr>`).join("")||emptyRow(6,"本地快照暂无设备台账");
      return true;
    }catch(error){
      tbody.innerHTML=emptyRow(6,`设备台账读取失败：${error.message}`);
      return false;
    }
  }

  async function loadRecords(){
    try{
      const rows=await api("/xinlan/equipment/faults");
      records=rows||[];
      recordsMessage="";
      updateFilterOptions();
      syncToMaster();
      render();
      return true;
    }catch(error){
      records=[];
      recordsMessage=`停机记录读取失败：${error.message}`;
      updateFilterOptions();
      render();
      return false;
    }
  }

  function load(){
    loadRequest ||= Promise.all([loadDevices(),ensureRecords()]).finally(()=>{loadRequest=null;});
    return loadRequest;
  }

  function ensureRecords(){
    recordsRequest ||= loadRecords().finally(()=>{recordsRequest=null;});
    return recordsRequest;
  }

  async function refreshFromBackend(url,button,loadingText,successText){
    const original=button.textContent;
    button.disabled=true;
    button.textContent=loadingText;
    try{
      const result=await api(url,{method:"POST"});
      records=result.records||[];
      recordsMessage="";
      updateFilterOptions();
      syncToMaster();
      render(result.summary);
      toast(`${successText}：当前 ${records.length} 条记录，影响任务 ${result.summary?.affected_task_count||0} 项`);
    }catch(error){
      toast(`${successText}失败：${error.message}`,true);
    }finally{
      button.disabled=false;
      button.textContent=original;
    }
  }

  root.addEventListener("click",async event=>{
    const action=event.target.closest("[data-action]");
    if(!action)return;
    const row=records.find(item=>item.record_id===action.dataset.id);
    if(!row)return;
    if(action.dataset.action==="detail"){
      try{
        const detail=await api(`/xinlan/equipment/faults/${encodeURIComponent(row.record_id)}`);
        openDrawer(detail);
      }catch(error){
        toast(`设备停机详情加载失败：${error.message}`,true);
      }
    }
    if(action.dataset.action==="upstream"){
      toast(`当前记录来自 ${row.source} 快照：${row.source_no}`);
    }
  });

  ["faultSearchInput","faultWorkshopFilter","faultTypeFilter","faultStatusFilter","faultSourceFilter"].forEach(id=>{
    q(id).addEventListener(id==="faultSearchInput"?"input":"change",renderCurrent);
  });
  q("faultResetFilter").addEventListener("click",()=>{
    q("faultSearchInput").value="";
    q("faultWorkshopFilter").value="";
    q("faultTypeFilter").value="";
    q("faultStatusFilter").value="";
    q("faultSourceFilter").value="";
    renderCurrent();
  });
  qa(".fault-subtab").forEach(button=>button.addEventListener("click",()=>{
    qa(".fault-subtab").forEach(item=>item.classList.toggle("active",item===button));
    qa(".fault-tab-pane").forEach(panel=>panel.classList.toggle("active",panel.dataset.faultPane===button.dataset.faultTab));
  }));
  q("faultDrawerClose").addEventListener("click",closeDrawer);
  q("faultDrawerCloseBtn").addEventListener("click",closeDrawer);
  q("faultDrawerMask").addEventListener("click",event=>{
    if(event.target===q("faultDrawerMask"))closeDrawer();
  });
  q("faultOpenUpstreamBtn").addEventListener("click",()=>{
    if(current)toast(`当前为 ${current.source} 快照记录：${current.source_no}`);
  });
  q("faultOpenPlanBtn").addEventListener("click",()=>{
    closeDrawer();
    window.XinlanModuleRegistry?.show?.("plan");
    window.XinlanPlanAPI?.openWorkshop?.("overview");
    toast("已返回联动排产总览");
  });
  q("faultExportBtn").addEventListener("click",()=>{
    csv(
      [["来源单号","来源","车间","设备","类型","状态","开始时间","预计/实际恢复","受影响任务","原因"],...records.map(row=>[row.source_no,row.source,row.workshop,`${row.device_code} ${row.device_name}`,typeText[row.type]||row.type,statusText[row.status]||row.status,formatDateTime(row.start_at),formatDateTime(row.actual_recover_at||row.expected_recover_at),row.affected_task_count,row.reason])],
      "设备状态与停机记录.csv"
    );
    toast("已导出设备状态与停机记录");
  });
  q("repairRecordExportBtn").addEventListener("click",()=>{
    const rows=records.filter(row=>row.status==="recovered");
    csv(
      [["来源单号","来源","设备","类型","开始时间","恢复时间","停机时长","原因"],...rows.map(row=>[row.source_no,row.source,`${row.device_code} ${row.device_name}`,typeText[row.type]||row.type,formatDateTime(row.start_at),formatDateTime(row.actual_recover_at||row.expected_recover_at),hoursBetween(row.start_at,row.actual_recover_at||row.expected_recover_at),row.reason])],
      "历史设备停机记录.csv"
    );
    toast("已导出历史记录");
  });
  q("faultSyncBtn").addEventListener("click",async event=>{
    const button=event.currentTarget;
    button.disabled=true;
    try{
      const results=await load();
      if(results.every(Boolean))toast("本地快照已刷新");
      else toast("本地快照读取失败，请查看对应列表",true);
    }finally{button.disabled=false;}
  });
  q("faultRecalculateBtn").addEventListener("click",()=>refreshFromBackend("/xinlan/equipment/faults/recalculate-impact",q("faultRecalculateBtn"),"校验中...","排产影响重新计算完成"));
  window.addEventListener("xinlan:module-changed",event=>{
    if(event.detail?.name==="equipment-fault")load();
  });

  function csv(rows,name){
    const blob=new Blob(
      ["\ufeff"+rows.map(row=>row.map(value=>`"${String(value??"").replaceAll('"','""')}"`).join(",")).join("\n")],
      {type:"text/csv;charset=utf-8"}
    );
    const link=document.createElement("a");
    link.href=URL.createObjectURL(blob);
    link.download=name;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  if (window.XinlanModuleRegistry?.current?.() === "equipment-fault") load();
  else ensureRecords();
})();
