(function(){
  "use strict";
  const clone=v=>JSON.parse(JSON.stringify(v));
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const download=(name,text,type="text/csv;charset=utf-8")=>{const blob=new Blob(["\ufeff"+text],{type}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500)};
  const safeLocal=(()=>{try{const x=window.localStorage,k="__xinlan_ops_probe__";x.setItem(k,"1");x.removeItem(k);return x}catch(_){const m={};return{getItem:k=>m[k]??null,setItem:(k,v)=>m[k]=String(v),removeItem:k=>delete m[k]}}})();
  const storage={get(k,f){try{return JSON.parse(safeLocal.getItem(k))??f}catch{return f}},set(k,v){try{safeLocal.setItem(k,JSON.stringify(v))}catch(_){}}};

  /* ===== 审计服务 ===== */
  const AUDIT_KEY="xinlan_aps_audit_logs_v4";
  let auditLogs=storage.get(AUDIT_KEY,[]);
  // 早期版本内置的演示审计记录没有 id（Audit.log 生成的记录都带 AUD- 前缀 id），加载时清除。
  {
    const persisted=auditLogs.filter(row=>row?.id);
    if(persisted.length!==auditLogs.length){auditLogs=persisted;storage.set(AUDIT_KEY,auditLogs)}
  }
  const Audit={
    log(action,object="—",options={}){const role=Permissions?.roleLabel?.()||"系统管理员",row={id:`AUD-${Date.now()}-${Math.random().toString(16).slice(2,6)}`,at:now(),module:options.module||"系统",action,object,operator:options.operator||String(document.getElementById("currentUserName")?.textContent||"").trim()||"—",role,risk:options.risk||"NORMAL",result:options.result||"SUCCESS",detail:options.detail||"",before:options.before??"—",after:options.after??"—"};auditLogs.unshift(row);auditLogs=auditLogs.slice(0,2000);storage.set(AUDIT_KEY,auditLogs);window.dispatchEvent(new CustomEvent("xinlan:audit-log",{detail:row}));renderAudit();return row;},
    all:()=>clone(auditLogs)
  };
  window.XinlanAudit=Audit;

  /* ===== 按钮级权限 ===== */
  const PERM_KEY="xinlan_aps_permission_matrix_v3",ROLE_KEY="xinlan_aps_current_role_v3";
  const roleNames={SYSTEM_ADMIN:"系统管理员",PLAN_SUPERVISOR:"计划主管",PLANNER:"计划员",SALES:"销售员",WORKSHOP:"车间主任",MAINTENANCE:"维修员"};
  const defaultMatrix={
    SYSTEM_ADMIN:["*"],
    PLAN_SUPERVISOR:["plan.view","schedule.run","plan.confirm","plan.lock","unlock.request","unlock.approve","export.plan","reed.view","reed.manage","sync.view","sync.execute","audit.view","audit.export","fault.view","inventory.view","purchase.view","exception.manage","dispatch.execute","customer.view","customer.manage","backup.manage"],
    PLANNER:["plan.view","schedule.run","plan.confirm","unlock.request","export.plan","reed.view","sync.view","audit.view","fault.view","inventory.view","purchase.view","exception.manage","customer.view"],
    SALES:["plan.view","export.plan","inventory.view","customer.view"],
    WORKSHOP:["plan.view","reed.view","fault.view","customer.view"],
    MAINTENANCE:["fault.view","reed.view"]
  };
  let matrix=storage.get(PERM_KEY,defaultMatrix),currentRole=safeLocal.getItem(ROLE_KEY)||"SYSTEM_ADMIN";
  const currentPermissions=new Set(["*","plan.view","schedule.run","plan.confirm","plan.lock","unlock.request","unlock.approve","export.plan","reed.view","reed.manage","sync.view","sync.execute","audit.view","audit.export","fault.view","inventory.view","purchase.view","exception.manage","dispatch.execute","customer.view","customer.manage","backup.manage","settings.manage"]);
  Object.keys(matrix).forEach(role=>{const set=new Set((matrix[role]||[]).filter(k=>currentPermissions.has(k)));if(role!=="SYSTEM_ADMIN")set.add("customer.view");matrix[role]=[...set]});storage.set(PERM_KEY,matrix);
  const Permissions={
    has(permission,role=currentRole){const list=matrix[role]||[];return list.includes("*")||list.includes(permission)},
    role:()=>currentRole,roleLabel:()=>roleNames[currentRole]||currentRole,
    setRole(role){if(!roleNames[role])return;const before=currentRole;currentRole=role;safeLocal.setItem(ROLE_KEY,role);applyPermissions();Audit.log("切换验证角色",roleNames[role],{module:"权限管理",risk:"MEDIUM",before:roleNames[before],after:roleNames[role]});window.dispatchEvent(new CustomEvent("xinlan:permission-changed",{detail:{role}}));},
    matrix:()=>clone(matrix),
    set(role,permission,enabled){const list=new Set(matrix[role]||[]);enabled?list.add(permission):list.delete(permission);matrix[role]=[...list];storage.set(PERM_KEY,matrix);applyPermissions();Audit.log("修改按钮权限",`${roleNames[role]}/${permission}`,{module:"权限管理",risk:"HIGH",before:enabled?"无权限":"有权限",after:enabled?"有权限":"无权限"});}
  };
  window.XinlanPermissions=Permissions;
  function allRoots(){return [document,...["warp-beam","reed-management","customer-master","process-data","equipment-fault","workshop-calendar","system-settings","yarn-purchase","message-center"].map(n=>window.XinlanModuleRegistry?.getHost(n)?.shadowRoot).filter(Boolean)]}
  function assignPermission(root,id,permission){const el=root.getElementById?.(id)||root.querySelector?.(`#${CSS.escape(id)}`);if(el)el.dataset.permission=permission}
  function mapPermissionTargets(){
    [[document,"autoScheduleBtn","schedule.run"],[document,"apsGenerateTrialBtn","schedule.run"],[document,"apsConfirmTrialBtn","plan.confirm"],[document,"apsDispatchMesBtn","dispatch.execute"],[document,"apsUnlockApprovalBtn","unlock.approve"],[document,"syncBtn","sync.execute"],[document,"exportBtn","export.plan"]].forEach(x=>assignPermission(...x));
    const settings=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;if(settings){["saveBtn","settings.manage"],["restoreBtn","settings.manage"],["importBtn","settings.manage"],["govRuleTrialBtn","settings.manage"],["govRulePublishBtn","settings.manage"],["createBackupBtn","backup.manage"],["syncAllBtn","sync.execute"],["syncRetryFailedBtn","sync.execute"],["auditExportBtn","audit.export"].forEach(x=>assignPermission(settings,...x));}
    const fault=window.XinlanModuleRegistry?.getHost("equipment-fault")?.shadowRoot;if(fault){[["faultSyncBtn","sync.execute"],["faultRecalculateBtn","fault.view"],["faultExportBtn","fault.view"]].forEach(x=>assignPermission(fault,...x));}
    const yarn=window.XinlanModuleRegistry?.getHost("yarn-purchase")?.shadowRoot;if(yarn){["syncBtn","sync.execute"],["calcBtn","inventory.view"],["pcGenerateBtn","purchase.view"],["pcBatchSubmitBtn","purchase.view"].forEach(x=>assignPermission(yarn,...x));}
  }
  function applyPermissions(){
    mapPermissionTargets();
    const roleSelect=document.getElementById("currentRoleSelect");if(roleSelect)roleSelect.value=currentRole;
    allRoots().forEach(root=>root.querySelectorAll?.("[data-permission]").forEach(el=>{const allowed=Permissions.has(el.dataset.permission);el.classList.toggle("permission-denied",!allowed);el.setAttribute("aria-disabled",String(!allowed));if("disabled" in el){if(!allowed)el.disabled=true;else if(!["apsConfirmTrialBtn","apsDispatchMesBtn"].includes(el.id))el.disabled=false}el.title=allowed?(el.dataset.permissionTitle||""):`当前角色“${Permissions.roleLabel()}”无此权限：${el.dataset.permission}`}));
    injectPermissionPanel();
    queueMicrotask(()=>{window.XinlanDebug?.execution?.refreshBar?.();window.XinlanP1Execution?.renderDispatchOverview?.()});
  }
  document.getElementById("currentRoleSelect")?.addEventListener("change",e=>Permissions.setRole(e.target.value));
  document.addEventListener("click",e=>{const target=e.target.closest?.("[data-permission]");if(target&&!Permissions.has(target.dataset.permission)){e.preventDefault();e.stopImmediatePropagation();Audit.log("权限拦截",target.textContent.trim().slice(0,40)||target.dataset.permission,{module:"权限管理",risk:"HIGH",result:"DENIED",detail:`${Permissions.roleLabel()}无权限：${target.dataset.permission}`});alert(`当前角色“${Permissions.roleLabel()}”没有此操作权限。`)}},true);

  function injectPermissionPanel(){
    const root=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot,panel=root?.getElementById("panel-permission");if(!panel||root.getElementById("livePermissionCard"))return;
    const permissionDefs=[
      ["schedule.run","执行排产计算"],["plan.confirm","正式排产"],["unlock.request","提交解锁"],["unlock.approve","审批解锁"],["exception.manage","异常事件处理/局部重排"],["dispatch.execute","下发MES/失败重试"],["customer.view","查看客户主数据"],["customer.manage","维护客户排产参数"],["reed.manage","维护钢筘"],["sync.execute","执行数据同步"],["audit.view","查看审计日志"],["audit.export","导出审计日志"],["backup.manage","备份与恢复"],["settings.manage","修改系统设置"]
    ];
    const card=document.createElement("div");card.id="livePermissionCard";card.className="section-card";card.innerHTML=`<div class="section-head"><span class="section-title">按钮级权限实时控制</span><span class="section-tip">勾选后立即作用于主页面和各业务模块；当前验证角色：${esc(Permissions.roleLabel())}</span></div><div class="table-wrap"><table class="matrix"><thead><tr><th>权限项</th>${Object.values(roleNames).map(n=>`<th>${n}</th>`).join("")}</tr></thead><tbody>${permissionDefs.map(([key,label])=>`<tr><td>${label}<div style="font-size:11px;color:#909399">${key}</div></td>${Object.keys(roleNames).map(role=>`<td><input type="checkbox" data-live-perm="${key}" data-live-role="${role}" ${Permissions.has(key,role)?"checked":""} ${currentRole!=="SYSTEM_ADMIN"?"disabled":""}></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    panel.prepend(card);card.querySelectorAll("[data-live-perm]").forEach(cb=>cb.addEventListener("change",()=>Permissions.set(cb.dataset.liveRole,cb.dataset.livePerm,cb.checked)));
  }

  /* ===== 钢筘台账 ===== */
  let reedRoot=null,reedBoundRoot=null;
  function getReedRoot(){
    const root=window.XinlanModuleRegistry?.getHost("reed-management")?.shadowRoot||null;
    if(root)reedRoot=root;
    return reedRoot;
  }
  function reedToast(text){const root=getReedRoot(),el=root?.getElementById("reedToast");if(!el)return;el.textContent=text;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),1800)}
  let apiReedRows=[];
  function reedRows(){return apiReedRows}
  const resourceToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem('access_token');if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==='string')return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return '';
  };
  async function resourceApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(resourceToken()?{Authorization:`Bearer ${resourceToken()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  async function loadApiReeds(){
    const rows=await resourceApi('/xinlan/reeds');
    if(!Array.isArray(rows))return;
    apiReedRows=rows.map(row=>({id:row.id,code:row.comb_code,spec:row.specification||row.comb_no||'未维护规格',combNo:row.comb_no,width:row.width,endsPerDentOptions:Array.isArray(row.ends_per_dent_options)?row.ends_per_dent_options:[],inventoryQty:Number(row.inventory_qty||0),inMachineQty:Number(row.mounted_qty??row.in_machine_qty??0),location:row.location_code||'—',workshop:row.workshop_name||'共享工装库',status:row.status==='AVAILABLE'?'idle':row.status==='MAINTENANCE'?'maintenance':'inspection',inspectionStatus:'合格',useCount:0,maxUseCount:300}));
    window.XinlanMasterData?.registerReeds(apiReedRows);renderReeds();
  }
  // 后端任务映射出来的 plan 只有 reed 键（= 排产参数表里的钢筘规格）；"未提供/不适用"等占位串不能参与规格匹配。
  const reedSpecPlaceholder=/未提供|不适用|待维护|待工艺卡|缺少/;
  function reedPlanSpec(plan){const spec=String(plan?.techCardReedSpec||plan?.reedSpec||plan?.reed||"").trim();return reedSpecPlaceholder.test(spec)?"":spec}
  function reedIsOutsource(plan){return /外协|委外/.test([plan?.workshop,plan?.process,plan?.notes,plan?.source,plan?.supplier].filter(Boolean).join(" "))}
  function reedFormatDate(date){if(!(date instanceof Date)||Number.isNaN(date.getTime()))return "—";return `${date.getFullYear()}/${String(date.getMonth()+1).padStart(2,"0")}/${String(date.getDate()).padStart(2,"0")} ${String(date.getHours()).padStart(2,"0")}:${String(date.getMinutes()).padStart(2,"0")}`}
  // 只认带时刻的时窗（后端任务的 ISO 或 "YYYY-MM-DD HH:mm"）；纯日期不能当真实时窗用。
  function reedToDate(value){
    const raw=String(value??"").trim();
    if(!raw||!/T|\s\d{1,2}:\d{2}/.test(raw))return null;
    const date=new Date(raw.replace(" ","T"));
    return Number.isNaN(date.getTime())?null:date;
  }
  function reedPlanWindow(plan){
    const settings=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot,
      lead=Math.max(0,Number(settings?.getElementById("reedThreadingLeadHours")?.value||2)),
      turn=Math.max(0,Number(settings?.getElementById("reedTurnaroundHours")?.value||2));
    const realStart=reedToDate(plan?.ganttStartAt),realEnd=reedToDate(plan?.ganttEndAt);
    // 排产结果里的精确时窗优先：占用 = 织造时窗向前吃穿综提前量、向后吃下机周转缓冲。
    if(realStart){
      const useStart=new Date(realStart.getTime()-lead*3600e3);
      const release=realEnd&&realEnd>realStart?new Date(realEnd.getTime()+turn*3600e3)
        :new Date(useStart.getTime()+Math.max(1,Number(plan?.ganttDurationHours||plan?.duration||1))*3600e3);
      return {start:useStart,end:release,startText:reedFormatDate(useStart),endText:reedFormatDate(release)};
    }
    const raw=String(plan?.start||"").trim();
    if(!raw)return null;
    const start=/T|\s\d{1,2}:\d{2}/.test(raw)?new Date(raw.replace(" ","T")):new Date(`${raw}T08:00:00`);
    if(Number.isNaN(start.getTime()))return null;
    const finish=new Date(start);finish.setDate(finish.getDate()+Math.max(0,Number(plan.duration||1)-1));finish.setHours(18,0,0,0);
    const useStart=new Date(start.getTime()-lead*3600e3),release=new Date(finish.getTime()+turn*3600e3);
    return {start:useStart,end:release,startText:reedFormatDate(useStart),endText:reedFormatDate(release)};
  }
  // 钢筘规格显示口径（2026-09-22 确认）：幅宽(米) · 筘号# · 穿入数。
  // 台账只存筘号+幅宽(cm)；穿入数是订单属性，后端按筘号归并后回传，取不到就不显示这一段。
  function reedSpecLabel(item){
    const spec=String(item?.spec||"").trim(),
      parts=spec.match(/^(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)$/),
      combNo=String(item?.combNo??parts?.[1]??"").trim(),
      width=Number(item?.width??parts?.[2]),
      dents=(Array.isArray(item?.endsPerDentOptions)?item.endsPerDentOptions:[]).map(Number).filter(Number.isFinite),
      meters=Number.isFinite(width)&&width>0?`${Number((width/100).toFixed(2))}米`:"";
    return [meters,combNo?`${combNo}#`:"",dents.length?`${dents.join("/")}穿`:""].filter(Boolean).join(" · ")||spec||"未维护规格";
  }
  function reedSpecSort(a,b){
    const na=Number(a?.combNo??String(a?.spec||"").split("-")[0]),nb=Number(b?.combNo??String(b?.spec||"").split("-")[0]),
      wa=Number(a?.width??String(a?.spec||"").split("-")[1]),wb=Number(b?.width??String(b?.spec||"").split("-")[1]),
      ha=Number.isFinite(na),hb=Number.isFinite(nb);
    if(ha&&hb&&na!==nb)return na-nb;
    if(ha!==hb)return ha?-1:1;
    if(Number.isFinite(wa)&&Number.isFinite(wb)&&wa!==wb)return wa-wb;
    return String(a?.spec||"").localeCompare(String(b?.spec||""));
  }
  function reedSpecStats(spec,item){
    const rows=reedRows().filter(r=>String(r?.spec||"").trim()===spec),plans=(window.XinlanMasterData?.state?.plans||[]).filter(Boolean),
      weaves=plans.filter(p=>p?.process==="织造"&&!reedIsOutsource(p)&&reedPlanSpec(p)===spec),
      locked=weaves.filter(p=>p?.hardReserved||p?.status==="locked"||p?.taskStage==="linkedScheduled"||p?.taskStage==="running"),
      releases=locked.map(p=>reedPlanWindow(p)?.end).filter(Boolean).sort((a,b)=>a-b),
      // 库存总量取台账实数（xinlan_comb.inventory_qty）；在机把数取后端按 COMB 预占聚合的
      // mounted_qty（HELD + 任务 LOCKED），数采列 in_machine_qty 无来源不参与；空闲 = 总量 − 在机。
      total=rows.reduce((sum,r)=>sum+Math.max(0,Number(r?.inventoryQty||0)),0),
      inMachine=rows.reduce((sum,r)=>sum+Math.max(0,Number(r?.inMachineQty||0)),0),
      currentFree=Math.max(0,total-inMachine);
    return {spec,label:reedSpecLabel(item||rows[0]||{spec}),total,inMachine,currentFree,lockedCount:locked.length,nextRelease:releases[0]||null,weaves,locked};
  }
  function reedStats(){
    const rows=reedRows(),plans=(window.XinlanMasterData?.state?.plans||[]).filter(Boolean),bySpec=new Map();
    rows.forEach(r=>{const spec=String(r?.spec||"").trim();if(spec&&!bySpec.has(spec))bySpec.set(spec,r)});
    plans.filter(p=>p?.process==="织造").map(reedPlanSpec).filter(Boolean).forEach(spec=>{if(!bySpec.has(spec))bySpec.set(spec,{spec})});
    return [...bySpec.values()].sort(reedSpecSort).map(r=>reedSpecStats(String(r.spec||"").trim(),r));
  }
  let reedPager=null;
  function reedPagerFor(root){
    if(!reedPager)reedPager=window.XinlanPager?.create({after:()=>root.getElementById("reedLedgerBody")?.closest(".table-wrap"),onChange:()=>renderReeds()})||{slice:value=>value,reset(){}};
    return reedPager;
  }
  function renderReeds(){
    const root=getReedRoot();if(!root)return;
    const stats=reedStats(),total=stats.reduce((sum,x)=>sum+x.total,0),inMachine=stats.reduce((sum,x)=>sum+x.inMachine,0),free=Math.max(0,total-inMachine),locked=stats.reduce((sum,x)=>sum+x.lockedCount,0),
      metrics=root.getElementById("reedMetrics"),count=root.getElementById("reedCount"),body=root.getElementById("reedLedgerBody"),forecast=root.getElementById("reedForecast");
    if(!metrics||!count||!body||!forecast)return;
    const pager=reedPagerFor(root);
    metrics.innerHTML=[
      ["筘",total,"钢筘库存总量",""],["机",inMachine,"当前在机(排产预占)","orange"],["闲",free,"当前空闲","green"],["锁",locked,"正式计划预占","blue"],["规",stats.length,"钢筘规格","purple"]
    ].map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${x[1]}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");
    const q=(root.getElementById("reedSearch")?.value||"").toLowerCase(),filtered=stats.filter(x=>!q||x.spec.toLowerCase().includes(q)||x.label.toLowerCase().includes(q));
    count.textContent=`当前 ${filtered.length} 个规格 / ${filtered.reduce((sum,x)=>sum+x.total,0)} 把库存`;
    body.innerHTML=pager.slice(filtered).map(x=>`<tr><td><b>${esc(x.label)}</b><div class="sub">台账原始规格 ${esc(x.spec)} · 按规格匹配，不展示单把编号</div></td><td><b>${x.total} 把</b></td><td>${x.inMachine} 把</td><td><b class="${x.currentFree>0?"":"bad"}">${x.currentFree} 把</b></td><td>${x.lockedCount} 个任务时窗</td><td>${x.nextRelease?esc(reedFormatDate(x.nextRelease)):"—"}</td><td>在机=正式排产预占把数（数采未接入钢筘）；库存总量含在机；目标时窗按规格数量动态校验</td></tr>`).join("")||`<tr><td colspan="7" class="empty">当前没有可展示的钢筘规格数据，请执行“同步钢筘数据”或检查主数据加载。</td></tr>`;
    forecast.innerHTML=filtered.map(x=>{
      const active=x.locked.map(p=>{const w=reedPlanWindow(p);return `${esc(p?.order||"—")} / ${esc(p?.batchNo||p?.id||"—")} · ${w?`${esc(w.startText)}—${esc(w.endText)}`:"时窗待定"}`}).slice(0,4);
      return `<div class="forecast-card"><h3>${esc(x.label)}</h3><div class="forecast-line"><span>库存总量</span><b>${x.total}把</b></div><div class="forecast-line"><span>当前在机(排产预占)</span><b>${x.inMachine}把</b></div><div class="forecast-line"><span>当前空闲</span><b>${x.currentFree}把</b></div><div class="forecast-line"><span>正式计划预占</span><b>${x.lockedCount}个时窗</b></div><div class="forecast-line"><span>占用范围</span><b>穿综 → 织造 → 下机周转</b></div>${active.length?`<div class="sub" style="margin-top:8px;line-height:1.7">${active.join("<br>")}</div>`:""}</div>`;
    }).join("")||`<div class="forecast-card"><h3>暂无排产占用数据</h3><div class="sub">钢筘规格库存同步后，将在这里显示正式计划时窗占用。</div></div>`;
    applyPermissions();
  }
  function initReeds(){
    const root=getReedRoot();if(!root)return;
    if(reedBoundRoot!==root){
      reedBoundRoot=root;
      root.querySelectorAll("[data-reed-tab]").forEach(btn=>btn.addEventListener("click",()=>{root.querySelectorAll("[data-reed-tab]").forEach(x=>x.classList.toggle("active",x===btn));root.querySelectorAll("[data-reed-pane]").forEach(x=>x.classList.toggle("active",x.dataset.reedPane===btn.dataset.reedTab))}));
      root.getElementById("reedSearch")?.addEventListener("input",()=>{reedPagerFor(root).reset();renderReeds()});
      const syncBtn=root.getElementById("reedSyncBtn"),exportBtn=root.getElementById("reedExportBtn");
      if(syncBtn)syncBtn.onclick=async()=>{try{await loadApiReeds();const rows=reedRows(),count=rows.length,total=rows.reduce((sum,row)=>sum+Math.max(0,Number(row.inventoryQty||0)),0);Audit.log("同步钢筘规格库存","钢筘库存/设备数采",{module:"钢筘管理",detail:`从 PostgreSQL 同步${count}个规格、${total}把库存并刷新当前在机把数`});reedToast(`已从后端同步 ${count} 个规格 / ${total} 把库存`);}catch(error){reedToast(`同步失败：${error.message}`)}};
      if(exportBtn)exportBtn.onclick=()=>{const out=reedStats();download(`钢筘规格库存_${new Date().toISOString().slice(0,10)}.csv`,["钢筘规格,台账原始规格,库存总量,当前在机(排产预占),当前空闲,正式计划预占,最近释放",...out.map(x=>[x.label,x.spec,x.total,x.inMachine,x.currentFree,x.lockedCount,x.nextRelease?reedFormatDate(x.nextRelease):"—"].map(v=>`"${String(v||"").replaceAll('"','""')}"`).join(","))].join("\n"));Audit.log("导出钢筘规格库存",`${out.length}个规格`,{module:"钢筘管理"})};
    }
    renderReeds();
    loadApiReeds().catch(error=>reedToast(`后端钢筘数据加载失败：${error.message}`));
  }
  window.addEventListener("xinlan:master:reeds",renderReeds);
  window.addEventListener("xinlan:master:plan",renderReeds);
  window.addEventListener("xinlan:master:plans",renderReeds);
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="reed-management")setTimeout(initReeds,0)});

  /* ===== 数据同步中心 ===== */
  const syncRoot=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot,SYNC_KEY="xinlan_aps_sync_jobs_v3";
  // 数据同步中心不再内置演示接口清单：接口、状态与处理量由后端集成配置提供。
  safeLocal.removeItem(SYNC_KEY);
  let syncJobs=[];
  function syncToast(text){const el=syncRoot?.getElementById("syncToast");if(!el)return;el.textContent=text;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),1800)}
  function runSync(job){if(!Permissions.has("sync.execute"))return;job.status="running";renderSync();setTimeout(()=>{const before=job.lastAt;job.status="success";job.lastAt=now();job.count=job.id==="SCM-TRANSIT"?18:Math.max(1,job.count+Math.floor(Math.random()*5));job.duration=`${4+Math.floor(Math.random()*15)}秒`;job.nextAt=job.mode.includes("实时")?"实时":job.mode.includes("变更")?"变更触发":job.mode.includes("登录")?"下次登录":"30分钟后";job.error="";storage.set(SYNC_KEY,syncJobs);window.XinlanMasterData?.emit?.("sync:completed",clone(job));if(job.id==="ERP-ORDER"){window.dispatchEvent(new CustomEvent("xinlan:upstream-order-sync-completed",{detail:{source:"ERP",at:job.lastAt,count:job.count}}))}Audit.log("执行数据同步",`${job.system}/${job.object}`,{module:"数据同步",risk:"MEDIUM",before,after:job.lastAt,detail:`处理${job.count}条，耗时${job.duration}`});renderSync();syncToast(`${job.system} ${job.object} 同步成功`)},650)}
  function renderSync(){if(!syncRoot)return;const failed=syncJobs.filter(x=>x.status==="failed").length,running=syncJobs.filter(x=>x.status==="running").length,success=syncJobs.filter(x=>x.status==="success").length,totalCount=syncJobs.reduce((s,x)=>s+(x.count||0),0);syncRoot.getElementById("syncMetrics").innerHTML=[["接",syncJobs.length,"同步接口",""],["成",success,"运行正常","green"],["败",failed,"同步失败","red"],["行",running,"正在同步","blue"],["量",totalCount,"最近处理量","orange"]].map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${x[1]}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");const q=(syncRoot.getElementById("syncSearch")?.value||"").toLowerCase(),status=syncRoot.getElementById("syncStatusFilter")?.value||"",rows=syncJobs.filter(x=>(!q||`${x.system} ${x.object} ${x.source}`.toLowerCase().includes(q))&&(!status||x.status===status));syncRoot.getElementById("syncBody").innerHTML=rows.map(j=>`<tr><td><b>${esc(j.system)}</b><div class="sub">${esc(j.source)}</div></td><td>${esc(j.object)}</td><td>${esc(j.direction)}</td><td>${esc(j.mode)}</td><td>${esc(j.lastAt)}</td><td>${j.count}条</td><td><span class="tag ${j.status}">${j.status==="success"?"成功":j.status==="failed"?"失败":"同步中"}</span>${j.error?`<div class="sub" style="color:#f56c6c">${esc(j.error)}</div>`:""}</td><td>${esc(j.duration)}</td><td>${esc(j.nextAt)}</td><td><span class="action" data-sync-detail="${j.id}">日志</span><span class="action" data-sync-run="${j.id}" data-permission="sync.execute">${j.status==="failed"?"重试":"立即同步"}</span></td></tr>`).join("")||`<tr><td colspan="10" class="empty">没有符合条件的同步任务</td></tr>`;const result=window.XinlanMasterData?.validate?.(),summary=result?.summary||{};syncRoot.getElementById("syncReconcile").innerHTML=`<div class="reconcile-grid"><div class="reconcile-card"><b>${result?.issues?.filter(x=>x.level==="error").length||0}</b><span>引用错误</span></div><div class="reconcile-card"><b>${result?.issues?.filter(x=>x.level==="warn").length||0}</b><span>待完善</span></div><div class="reconcile-card"><b>${summary.orders||0}</b><span>有效生产订单</span></div><div class="reconcile-card"><b>${summary.machines||0}/${summary.beams||0}/${summary.reeds||0}</b><span>设备/织轴/钢筘</span></div></div>`;applyPermissions()}
  window.XinlanSyncCenter={run:id=>{const job=syncJobs.find(x=>x.id===id);if(!job)return false;runSync(job);return true;},jobs:()=>clone(syncJobs),render:renderSync};
  function initSync(){if(!syncRoot)return;["syncSearch","syncStatusFilter"].forEach(id=>syncRoot.getElementById(id)?.addEventListener(id==="syncSearch"?"input":"change",renderSync));syncRoot.addEventListener("click",e=>{const run=e.target.closest("[data-sync-run]");if(run){runSync(syncJobs.find(x=>x.id===run.dataset.syncRun));return}const detail=e.target.closest("[data-sync-detail]");if(detail){const j=syncJobs.find(x=>x.id===detail.dataset.syncDetail);alert(`${j.system} / ${j.object}\n状态：${j.status}\n上次同步：${j.lastAt}\n处理量：${j.count}条\n${j.error||"最近同步无异常"}`)}});syncRoot.getElementById("syncRetryFailedBtn").onclick=()=>syncJobs.filter(x=>x.status==="failed").forEach(runSync);syncRoot.getElementById("syncAllBtn").onclick=()=>syncJobs.forEach((j,i)=>setTimeout(()=>runSync(j),i*120));syncRoot.getElementById("syncExportBtn").onclick=()=>download(`数据同步日志_${new Date().toISOString().slice(0,10)}.csv`,["系统,同步对象,方向,方式,上次同步,处理量,状态,耗时,下次执行",...syncJobs.map(j=>[j.system,j.object,j.direction,j.mode,j.lastAt,j.count,j.status,j.duration,j.nextAt].map(v=>`"${v}"`).join(","))].join("\n"));renderSync()}

  /* ===== 审计查询 ===== */
  const auditRoot=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;
  function renderAudit(){if(!auditRoot)return;const high=auditLogs.filter(x=>x.risk==="HIGH").length,denied=auditLogs.filter(x=>x.result==="DENIED").length,today=auditLogs.filter(x=>x.at.slice(0,10)===now().slice(0,10)).length,users=new Set(auditLogs.map(x=>x.operator)).size;auditRoot.getElementById("auditMetrics").innerHTML=[["日",today,"今日操作",""],["高",high,"高风险操作","red"],["拒",denied,"权限拦截","orange"],["人",users,"涉及操作人","blue"],["总",auditLogs.length,"日志总数","green"]].map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${x[1]}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");const moduleSelect=auditRoot.getElementById("auditModuleFilter");if(moduleSelect.options.length<=1)[...new Set(auditLogs.map(x=>x.module))].sort().forEach(v=>moduleSelect.add(new Option(v,v)));const q=(auditRoot.getElementById("auditSearch")?.value||"").toLowerCase(),module=moduleSelect.value,risk=auditRoot.getElementById("auditRiskFilter").value,result=auditRoot.getElementById("auditResultFilter").value,rows=auditLogs.filter(x=>(!q||`${x.action} ${x.object} ${x.operator} ${x.detail}`.toLowerCase().includes(q))&&(!module||x.module===module)&&(!risk||x.risk===risk)&&(!result||x.result===result));auditRoot.getElementById("auditCount").textContent=`当前 ${rows.length} 条`;auditRoot.getElementById("auditBody").innerHTML=rows.slice(0,500).map(x=>`<tr><td>${esc(x.at)}</td><td>${esc(x.module)}</td><td><b>${esc(x.action)}</b></td><td>${esc(x.object)}</td><td>${esc(x.operator)}<div class="sub">${esc(x.role)}</div></td><td><span class="tag ${x.risk.toLowerCase()}">${x.risk==="HIGH"?"高风险":x.risk==="MEDIUM"?"中风险":"普通"}</span></td><td><span class="tag ${x.result.toLowerCase()}">${x.result==="SUCCESS"?"成功":x.result==="DENIED"?"被拒绝":"失败"}</span></td><td class="audit-detail">${esc(x.detail)}</td><td class="audit-change">${esc(x.before)} → ${esc(x.after)}</td></tr>`).join("")||`<tr><td colspan="9" class="empty">没有符合条件的审计日志</td></tr>`;applyPermissions()}
  function initAudit(){if(!auditRoot)return;["auditSearch","auditModuleFilter","auditRiskFilter","auditResultFilter"].forEach(id=>auditRoot.getElementById(id)?.addEventListener(id==="auditSearch"?"input":"change",renderAudit));auditRoot.getElementById("auditClearFilterBtn").onclick=()=>{["auditSearch","auditModuleFilter","auditRiskFilter","auditResultFilter"].forEach(id=>auditRoot.getElementById(id).value="");renderAudit()};auditRoot.getElementById("auditExportBtn").onclick=()=>{download(`APS审计日志_${new Date().toISOString().slice(0,10)}.csv`,["时间,模块,动作,对象,操作人,角色,风险,结果,详情,变更前,变更后",...auditLogs.map(x=>[x.at,x.module,x.action,x.object,x.operator,x.role,x.risk,x.result,x.detail,x.before,x.after].map(v=>`"${String(v||"").replaceAll('"','""')}"`).join(","))].join("\n"));Audit.log("导出审计日志",`${auditLogs.length}条`,{module:"审计日志",risk:"MEDIUM"})};renderAudit()}

  /* ===== 跨模块审计捕获 ===== */
  const knownActions={autoScheduleBtn:["执行排产计算","计划排产","HIGH"],apsConfirmTrialBtn:["正式排产","计划排产","HIGH"],apsDispatchMesBtn:["下发MES","联动排产总览","HIGH"],apsUnlockApprovalBtn:["查看解锁审批","计划排产","HIGH"],apsGenerateTrialBtn:["执行排产计算","计划排产","HIGH"],syncBtn:["同步数据","数据同步","MEDIUM"],saveBtn:["保存系统设置草稿","系统设置","HIGH"],govRuleTrialBtn:["规则试算","系统设置","MEDIUM"],govRulePublishBtn:["发布规则","系统设置","HIGH"]};
  function bindAuditRoot(root,moduleName){root?.addEventListener("click",e=>{const el=e.target.closest?.("button,.action-link,[data-account-action]");if(!el||el.closest?.("[data-reed-tab],[data-reed-detail],[data-reed-action],[data-sync-run],[data-sync-detail]")||el.id==="auditClearFilterBtn")return;const info=knownActions[el.id],label=(info?.[0]||el.textContent||"").trim().replace(/\s+/g," ").slice(0,50);if(!label)return;const risk=info?.[2]||(/锁定|解锁|发布|删除|恢复默认|导入/.test(label)?"HIGH":/同步|新增|修改|确认/.test(label)?"MEDIUM":"NORMAL");setTimeout(()=>Audit.log(label,el.dataset.detail||el.dataset.id||"页面操作",{module:info?.[1]||moduleName,risk,detail:`按钮操作：${label}`}),0)},true)}
  bindAuditRoot(document,"计划排产");allRoots().filter(x=>x!==document).forEach(root=>bindAuditRoot(root,root.host?.dataset?.integratedModule||"业务模块"));
  window.addEventListener("xinlan:rule-version-published",e=>Audit.log("发布规则",e.detail?.version||"新规则版本",{module:"系统设置",risk:"HIGH",detail:"规则试算完成后发布，影响下一次排产"}));
  window.addEventListener("xinlan:master:reed-flow",e=>{const r=e.detail?.row;if(r)Audit.log(r.action,r.code,{module:"钢筘管理",risk:/释放|维修/.test(r.action)?"MEDIUM":"NORMAL",detail:r.detail||""})});

  initReeds();initSync();initAudit();applyPermissions();
})();
