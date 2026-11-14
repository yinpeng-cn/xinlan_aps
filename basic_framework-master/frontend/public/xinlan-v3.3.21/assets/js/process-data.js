(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("process-data"),root=host?.shadowRoot,md=window.XinlanMasterData;
  if(!root||!md)return;
  const formatBusinessRouteVersion=(value,fallback=1)=>{
    const raw=String(value??"").trim();
    return /^OD-[0-9a-f]{16,}$/i.test(raw)?`V${fallback||1}`:(raw||`V${fallback||1}`);
  };
  const $=id=>root.getElementById(id),esc=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
  // Retain all versions in shared state for historical plan references.
  // Only supersede unlinked ERP legacy rows with a matching detail-backed route.
  function productionRoutes(){
    const rows=md.state.processRoutes.filter(route=>
      ![route.sourceSystem,route.source].some(value=>/^(MOCK|TEST|DEMO)$/i.test(String(value||"").trim()))&&
      ![route.id,route.productCode].some(value=>/^(MOCK|TEST|DEMO)[-_]/i.test(String(value||"").trim())));
    const isErp=route=>String(route.sourceSystem||"").trim().toUpperCase()==="ERP";
    const identity=route=>JSON.stringify([String(route.id||""),String(route.productCode||"")]);
    const linked=new Set(rows.filter(route=>isErp(route)&&String(route.sourceVersion||"").trim()).map(identity));
    return rows.filter(route=>!(isErp(route)&&!String(route.sourceVersion||"").trim()&&linked.has(identity(route))));
  }
  const pager=window.XinlanPager?.create({
    after:()=>$("processBody").closest(".table-wrap"),
    counter:()=>$("processCount"),
    // 原页面同时给出命中条数和全部工艺条数，翻页后保留这个口径。
    counterText:(total,start,end)=>{
      const all=productionRoutes().length;
      return total===all?`当前 ${start}-${end} 条 / 共 ${total} 条`:`当前 ${start}-${end} 条 / 共 ${total} 条（全部 ${all} 条）`;
    },
    onChange:()=>render()
  })||{slice:value=>value,reset(){}};
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  // 后端 updated_time 是带时区的 UTC ISO 串，本页其余同步时间（now()）都是本地文本，
  // 直接上屏会比北京时间早 8 小时，这里统一转成本地。
  const localStamp=value=>{const raw=String(value??"").trim();if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw))return raw;const date=new Date(raw);return Number.isNaN(date.getTime())?raw:date.toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");};
  // 生效日期在后端是 timestamp，但语义只到「日」；按本地日期取，避免显示成 2026-02-01T00:00:00Z。
  const localDate=value=>{const raw=String(value??"").trim();if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw))return raw.slice(0,10);const date=new Date(raw);if(Number.isNaN(date.getTime()))return raw.slice(0,10);const pad2=n=>String(n).padStart(2,"0");return `${date.getFullYear()}-${pad2(date.getMonth()+1)}-${pad2(date.getDate())}`;};
  // 列表按生效日期倒序：生效日期是「订单×产品」在各来源里最早的时间戳，老单会到 2018 年，
  // 不排序时按路线编码升序，一打开全是历史单。
  const dateTs=value=>{const raw=String(value??"").trim();if(!raw)return -Infinity;const ms=new Date(raw).getTime();return Number.isNaN(ms)?-Infinity:ms;};
  function toast(text){const el=$("processToast");if(!el)return;el.textContent=text;el.classList.add("show");clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.classList.remove("show"),2200);}
  function download(name,text){const blob=new Blob(["\ufeff",text],{type:"text/csv;charset=utf-8"}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500);}
  function audit(action,object,detail=""){window.XinlanAudit?.log?.(action,object,{module:"工艺数据",risk:/导入|同步/.test(action)?"MEDIUM":"NORMAL",detail});}
  function validateRoute(route){
    const issues=[];
    if(!String(route.id||"").trim())issues.push("缺少工艺路线编码");
    if(!String(route.product||"").trim())issues.push("缺少适用产品");
    if(!String(route.version||"").trim())issues.push("缺少工艺版本");
    if(!route.effectiveFrom)issues.push("缺少生效日期");
    if(!Array.isArray(route.steps)||!route.steps.length)issues.push("没有工序明细");
    const seqs=new Set();
    (route.steps||[]).forEach((step,index)=>{
      const seq=Number(step.seq||index+1);if(seqs.has(seq))issues.push(`工序序号${seq}重复`);seqs.add(seq);
      if(!String(step.process||"").trim())issues.push(`第${index+1}道工序名称为空`);
      if(Number(step.standardHours||0)<=0)issues.push(`${step.process||`第${index+1}道工序`}标准周期未维护`);
      if(Number(step.lossRate||0)<0||Number(step.lossRate||0)>20)issues.push(`${step.process||`第${index+1}道工序`}损耗率超出0%—20%`);
    });
    return {ok:issues.length===0,issues,status:issues.length?"数据不完整":route.active===false?"已停用":"可用于排产"};
  }
  function decorateRoutes(rows){
    return (rows||[]).map(route=>({
      ...route,
      source:route.source||"ERP/PLM",
      sourceSystem:route.sourceSystem||(/文件/.test(route.source||"")?"文件导入":"PLM"),
      syncBatch:route.syncBatch||"—",
      syncedAt:route.syncedAt||"—",
      upstreamStatus:route.upstreamStatus|| (route.active===false?"停用":"生效")
    }));
  }
  function ensureMetadata(){
    const rows=decorateRoutes(md.state.processRoutes);
    const changed=rows.some((row,index)=>JSON.stringify(row)!==JSON.stringify(md.state.processRoutes[index]));
    if(changed)md.registerProcessRoutes(rows);
    window.XinlanP0Foundation?.persist?.();
  }
  function routeText(route){return (route.steps||[]).map(step=>step.process).join(" → ");}
  // 列表版本跟随排产方案；路线内部版本仅用于详情追溯。
  function routeVersionText(route){return route.scheduleVersion||"—";}
  function routeRowKey(route){return md.processRouteKey?md.processRouteKey(route):route.routeDbId!=null?`db:${route.routeDbId}`:JSON.stringify([String(route.id||""),String(route.version||"V1.0")]);}
  function stepFlow(route){return (route.steps||[]).map((step,index)=>`${index?'<span class="arrow">→</span>':''}<span class="step">${esc(step.process)}</span>`).join("");}
  function statusTag(route){const status=route.active===false?"已停用":route.upstreamStatus||"生效";return `<span class="tag ${status==="生效"?"active":"inactive"}">${esc(status)}</span>`;}
  function validationTag(route){const result=validateRoute(route);return `<span class="tag ${result.ok?"ok":"error"}">${result.ok?"可用于排产":`${result.issues.length}项问题`}</span>`;}
  function filteredRows(){
    const q=($("processSearch")?.value||"").trim().toLowerCase(),source=$("processSourceFilter")?.value||"",state=$("processStateFilter")?.value||"",valid=$("processValidationFilter")?.value||"";
    return productionRoutes().filter(route=>{
      const check=validateRoute(route),text=`${route.id} ${route.version} ${route.product} ${route.spec} ${routeText(route)} ${route.source} ${route.syncBatch}`.toLowerCase();
      return (!q||text.includes(q))&&(!source||route.sourceSystem===source)&&(!state||(state==="active"?route.active!==false:route.active===false))&&(!valid||(valid==="ok"?check.ok:!check.ok));
    }).sort((a,b)=>dateTs(b.effectiveFrom)-dateTs(a.effectiveFrom));
  }
  function render(){
    ensureMetadata();
    const rows=filteredRows();
    $("processBody").innerHTML=pager.slice(rows).map(route=>{
      const check=validateRoute(route);
      return `<tr><td><span class="code">${esc(route.id)}</span><div class="sub">${esc(routeVersionText(route))} · ${esc(route.effectiveFrom||"—")}</div></td><td><span class="main">${esc(route.product||"—")}</span><div class="sub">${esc(route.spec|| (route.specificationStatus==="CONFLICT"?"订单明细规格不一致":"规格未维护"))}</div></td><td><div class="route">${stepFlow(route)}</div></td><td><span class="main">${esc(route.sourceSystem||route.source||"—")}</span><div class="sub">${esc(route.syncBatch||"—")}</div></td><td>${esc(route.syncedAt||"—")}</td><td>${statusTag(route)}</td><td>${validationTag(route)}${!check.ok?`<div class="sub">${esc(check.issues[0])}</div>`:""}</td><td><span class="link" data-process-view="${esc(routeRowKey(route))}">查看</span></td></tr>`;
    }).join("")||'<tr><td colspan="8" class="empty">没有符合条件的工艺数据</td></tr>';
  }
  function openDrawer(route){
    if(!route)return;const check=validateRoute(route);
    $("processDrawerTitle").textContent=`${route.id} · ${routeVersionText(route)}`;
    $("processDrawerSub").textContent=`${route.product}${route.spec?` / ${route.spec}`:""}`;
    $("processDrawerBody").innerHTML=`
      <section class="detail-card"><div class="detail-title">基本信息</div><div class="detail-grid">
        <div class="detail-label">工艺路线</div><div>${esc(route.id)}</div><div class="detail-label">版本说明</div><div>${esc(routeVersionText(route))}</div>
        <div class="detail-label">排产版本</div><div>${esc(route.scheduleVersion||"—")}</div><div class="detail-label">路线版本原值</div><div>${esc(route.version||"—")}</div><div class="detail-label">来源明细标识（IDKEY）</div><div>${esc(route.sourceVersion||"—")}</div>
        <div class="detail-label">适用产品</div><div>${esc(route.product||"—")}</div><div class="detail-label">规格</div><div>${esc(route.spec|| (route.specificationStatus==="CONFLICT"?"订单明细规格不一致":"规格未维护"))}</div>
        <div class="detail-label">生效日期</div><div>${esc(route.effectiveFrom||"—")}</div><div class="detail-label">上游状态</div><div>${statusTag(route)}</div>
        <div class="detail-label">数据来源</div><div>${esc(route.sourceSystem||route.source||"—")}</div><div class="detail-label">最近同步</div><div>${esc(route.syncedAt||"—")}</div>
        <div class="detail-label">生产批次</div><div>${esc((route.productionBatchNos||[]).join("、")||"—")}</div><div class="detail-label">校验结论</div><div>${validationTag(route)}</div>
      </div></section>
      <section class="detail-card"><div class="detail-title">工序路线</div><div class="table-wrap"><table class="step-table"><thead><tr><th>顺序</th><th>工序</th><th>标准周期</th><th>最大批量</th><th>损耗率</th><th>工序后等待</th><th>设备能力来源</th></tr></thead><tbody>${(route.steps||[]).map((step,index)=>`<tr><td>${index+1}</td><td><b>${esc(step.process)}</b></td><td>${Number(step.standardHours||0)}小时</td><td>${Number(step.maxBatchQty||0).toLocaleString()}米</td><td>${Number(step.lossRate||0)}%</td><td>${Number(step.waitAfterHours||0)}小时</td><td>${esc(step.machineGroup||"产品×设备产能矩阵")}</td></tr>`).join("")}</tbody></table></div></section>
      <section class="detail-card"><div class="detail-title">完整性校验</div>${check.ok?'<div class="notice success">✓ 当前工艺路线、版本、工序、标准周期和流转参数完整，可进入批次确认与联动排产。</div>':`<div class="notice warn"><b>发现 ${check.issues.length} 项问题：</b><ul class="issue-list">${check.issues.map(item=>`<li>${esc(item)}</li>`).join("")}</ul></div>`}</section>`;
    $("processDrawerMask").classList.add("open");
  }
  function closeDrawer(){ $("processDrawerMask").classList.remove("open"); }
  function updateNotice(text,type="success"){const n=$("processNotice");n.className=`notice ${type}`;n.textContent=text;}
async function startSync() {
  const btn = $("processSyncBtn");

  btn.disabled = true;
  btn.textContent = "同步中...";
  updateNotice("正在刷新工艺数据...", "warn");

  try {
    // 调用后端同步接口
    const response = await authFetch(
      "/api/v1/xinlan/process-routes/sync",
      {
        method: "POST",
      },
    );

    const result = await response.json();

    if (!response.ok) {
      throw new Error(result.msg || result.detail || `HTTP ${response.status}`);
    }

    // 后端同步成功后，再重新查询路线和工艺步骤
    await loadProcessRoutesFromBackend();

    const syncInfo = result.data || {};
    updateNotice(
      `工艺数据刷新成功：当前 ${productionRoutes().length} 条非模拟路线，同步时间：${localStamp(syncInfo.sync_time) || now()}`,
      "success",
    );

    render();
  } catch (error) {
    console.error("工艺数据同步失败:", error);
    updateNotice(
      `工艺数据同步失败：${error.message || "请检查服务连接"}`,
      "warn",
    );
  } finally {
    btn.disabled = false;
    btn.textContent = "同步 ERP/PLM 工艺";
  }
}






  function csvCell(value){return `"${String(value??"").replaceAll('"','""')}"`;}
  function exportRows(rows){
    // 下载模板和导出表只保留高保真业务字段；工序资源扩展字段
    // 仍保留在 PG 和后端兼容解析中，但不再出现在文件中。
    const header=["路线编码","版本","产品","规格","工序顺序","工序","标准周期小时","工序后等待小时","生效日期","状态","数据来源"];
    const data=[header.join(",")];
    rows.forEach(route=>(route.steps||[]).forEach((step,index)=>data.push([route.id,route.scheduleVersion||"",route.productCode||route.product,route.spec||"",step.seq||index+1,step.process,step.standardHours,step.waitAfterHours,route.effectiveFrom,route.routeStatus==="DRAFT"?"草稿":route.active===false?"停用":"生效",route.sourceSystem||route.source].map(csvCell).join(","))));
    return data.join("\n");
  }
  function bind(){
    ["processSearch"].forEach(id=>$(id)?.addEventListener("input",()=>{pager.reset();render()}));["processSourceFilter","processStateFilter","processValidationFilter"].forEach(id=>$(id)?.addEventListener("change",()=>{pager.reset();render()}));
    $("processSyncBtn").addEventListener("click",startSync);
    $("processValidateBtn").addEventListener("click",()=>{const rows=productionRoutes(),issues=rows.flatMap(route=>validateRoute(route).issues.map(issue=>`${route.id}：${issue}`));updateNotice(issues.length?`工艺完整性校验完成：发现${issues.length}项问题，问题路线不能进入排产。`:`工艺完整性校验通过：当前${rows.length}条路线均可用于排产。`,issues.length?"warn":"success");audit("校验工艺数据",`${rows.length}条`,issues.length?`${issues.length}项问题`:"全部通过");render();});
    $("processDownloadTemplateBtn").addEventListener("click",()=>{
      const existing=productionRoutes().find(route=>route.productCode&&route.steps?.length);
      if(!existing){toast("请先同步工艺数据，再下载含真实产品和工序名称的模板");return;}
      const sample={...existing,id:"ROUTE-NEW-001",version:"V1",sourceSystem:"FILE_IMPORT",effectiveFrom:new Date().toISOString().slice(0,10)};
      download("工艺数据导入模板.csv",exportRows([sample]));
      toast("系统 CSV 模板已生成，工序列填写具体名称");
    });
    $("processExportBtn").addEventListener("click",()=>{const rows=productionRoutes();download(`工艺数据_${new Date().toISOString().slice(0,10)}.csv`,exportRows(rows));audit("导出工艺数据",`${rows.length}条`);});
    $("processImportBtn").addEventListener("click",()=>$("processImportFile").click());
    root.addEventListener("click",e=>{const view=e.target.closest("[data-process-view]");if(view)openDrawer(md.state.processRoutes.find(route=>routeRowKey(route)===view.dataset.processView));});
    $("processDrawerClose").addEventListener("click",closeDrawer);$("processDrawerCancel").addEventListener("click",closeDrawer);$("processDrawerMask").addEventListener("click",e=>{if(e.target===$("processDrawerMask"))closeDrawer();});
    window.addEventListener("xinlan:sync:completed",e=>{if(e.detail?.id==="PLM-ROUTE")startSync();});
    window.addEventListener("xinlan:master:process-routes",render);
  }


  // 读取项目登录时保存的访问令牌。
  // 项目使用 JSON.stringify 保存字符串，因此读取后需要先 JSON.parse。
  function readStoredToken(storage) {
    const rawValue = storage.getItem("access_token");
    if (!rawValue) return "";

    try {
      const parsedValue = JSON.parse(rawValue);
      return typeof parsedValue === "string" ? parsedValue : "";
    } catch {
      // 兼容没有经过 JSON.stringify 保存的旧令牌
      return rawValue;
    }
  }

  // 这个静态页面不能直接使用 Vue 项目的 Axios 请求拦截器，所以需要自己补充令牌。
  function getAccessToken() {
    return readStoredToken(localStorage) || readStoredToken(sessionStorage);
  }

  // 统一给后端请求添加 Authorization 请求头，避免接口返回 401 未认证。
  function authFetch(url, options = {}) {
    const token = getAccessToken();

    return fetch(url, {
      ...options,
      credentials: "include",
      headers: {
        ...(options.headers || {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
  }

  async function loadProcessRoutesFromBackend() {
  // 从后端查询当前租户的全部工艺路线（含已停用）：页面自带「全部状态 / 生效 / 已停用」筛选，
  // 这里再按 status=ACTIVE 过滤会让 ERP 已关闭或历史版本的路线整条消失。
    // 路线与步骤互不依赖，同时请求；不再等待全量路线返回后才发步骤请求。
    const [routeResponse, operationResponse] = await Promise.all([
      authFetch("/api/v1/xinlan/process-routes"),
      authFetch("/api/v1/xinlan/process-routes/operations"),
    ]);

  if (!routeResponse.ok) {
    throw new Error(`工艺路线查询失败：HTTP ${routeResponse.status}`);
  }

  const routeResult = await routeResponse.json();
  const routeRows = routeResult.data || [];

  // 步骤改为一次批量取回后在前端按 route_id 分组。
  // 迁移后路线有 1800+ 条，原先每条路线各发一次 /process-routes/{id}/operations，
  // 1800+ 个请求挤在 10 个数据库连接上排队，工艺数据页要等两三分钟才显示完整。
  if (!operationResponse.ok) {
    throw new Error(`工艺步骤批量查询失败：HTTP ${operationResponse.status}`);
  }

  const operationResult = await operationResponse.json();
  const stepsByRoute = new Map();
  (operationResult.data || []).forEach((operation) => {
    const grouped = stepsByRoute.get(operation.route_id) || [];
    grouped.push(operation);
    stepsByRoute.set(operation.route_id, grouped);
  });

  // 把后端字段转换成当前页面使用的字段
  const frontendRows = routeRows.map((route) => ({
    id: route.route_code,
    routeDbId: route.id,
    version: formatBusinessRouteVersion(route.route_version, route.version),
    product: route.product_code || `产品 ID：${route.product_id}`,
    productCode: route.product_code || "",
    spec: route.specification || "",
    specificationStatus: route.specification_status || "",
    routeStatus: route.status,
    effectiveFrom: localDate(route.effective_from),
    active: route.status !== "INACTIVE",
    source: route.source_system || "后端数据库",
    sourceSystem: route.source_system || "后端数据库",
    // source_version is Oracle IDKEY for order-detail routes, never an ETL batch.
    sourceVersion: route.source_version || "",
    scheduleVersion: route.schedule_version || "",
    productionBatchNos: Array.isArray(route.production_batch_nos) ? route.production_batch_nos : [],
    syncBatch: Array.isArray(route.production_batch_nos) ? route.production_batch_nos.join("、") : "",
    syncedAt: localStamp(route.updated_time),

    steps: (stepsByRoute.get(route.id) || []).map((operation) => ({
      seq: operation.seq_no,
      process: operation.operation_name,
      operationCode: operation.operation_code,
      durationMode: operation.duration_mode,
      standardQty: operation.standard_qty,
      quantityUnit: operation.quantity_unit,
      setupMinutes: operation.setup_minutes,
      changeoverMinutes: operation.changeover_minutes,
      canOutsource: operation.can_outsource,
      outsourceLeadMinutes: operation.outsource_lead_minutes,
      standardHours: Number(operation.standard_minutes || 0) / 60,
      minTransferQty: operation.min_transfer_qty ?? null,
      maxBatchQty: operation.max_batch_qty ?? null,
      lossRate: operation.loss_rate ?? null,
      waitAfterHours:
        Number(operation.min_transfer_minutes || 0) / 60,
      machineGroup: operation.resource_type,
    })),
  }));

  // 用后端数据替换当前页面的模拟数据
  md.registerProcessRoutes(frontendRows);
  window.XinlanP0Foundation?.persist?.();
}



  function installBackendImportBridge() {
    const input=$("processImportFile");
    if(!input)return;

    // Capture phase runs before the legacy localStorage import handler.
    input.addEventListener("change",async event=>{
      event.stopImmediatePropagation();
      const file=event.target.files?.[0];
      if(!file)return;

      try{
        if(!/\.csv$/i.test(file.name))throw new Error("请使用下载模板填写并上传 CSV 工艺文件");
        if(file.size>5*1024*1024)throw new Error("工艺文件不能超过 5 MB");
        const formData=new FormData();
        formData.append("file",file);

        const response=await authFetch("/api/v1/xinlan/process-routes/import",{
          method:"POST",
          body:formData,
        });
        const result=await response.json();
        if(!response.ok)throw new Error(result.msg||result.detail||`HTTP ${response.status}`);

        // Database write succeeded. Reload routes and operations from the backend.
        await loadProcessRoutesFromBackend();
        const imported=result.data||{};
        updateNotice(`工艺数据导入成功：${imported.imported_count||0} 条路线，${imported.operation_count||0} 个工序`,"success");
        audit("导入工艺数据",file.name,`${imported.imported_count||0} 条路线`);
        render();
      }catch(error){
        console.error("工艺数据导入失败:",error);
        updateNotice(`工艺数据导入失败：${error.message||"请检查导入文件"}`,"warn");
        toast("工艺数据导入失败");
      }finally{
        event.target.value="";
      }
    },true);
  }

  async function initProcessDataPage() {
  try {
    // 页面打开时先加载真实后端数据
    await loadProcessRoutesFromBackend();
  } catch (error) {
    console.error("加载后端工艺数据失败：", error);
    md.registerProcessRoutes([]);
    updateNotice(
      `工艺数据加载失败：${error.message}`,
      "warn",
    );
  } finally {
    window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready", { detail: { source: "process" } }));
  }

  ensureMetadata();
  bind();
  installBackendImportBridge();
  render();
}

initProcessDataPage();


  window.XinlanProcessData={render,validateRoute,sync:startSync};
})();
