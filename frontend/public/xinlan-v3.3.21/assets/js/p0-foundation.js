(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("system-settings"),root=host?.shadowRoot,md=window.XinlanMasterData;
  if(!root||!md)return;
  const $=(s,p=root)=>p.querySelector(s), $$=(s,p=root)=>[...p.querySelectorAll(s)];
  const STORAGE_KEY="xinlan-p0-foundation-v1";
  // 班次模板的唯一事实来源是后端 xinlan_shift_template（车间日历页读写同一张表），
  // 本地的 master-data 只是渲染缓存，不能再自己攒一份。
  const calendarToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==="string")return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return "";
  };
  async function shiftApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:"include",headers:{"Content-Type":"application/json",...(calendarToken()?{Authorization:`Bearer ${calendarToken()}`}:{}),...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  async function loadShiftTemplates(){
    try{
      const rows=await shiftApi("/xinlan/shift-templates");
      md.registerShiftTemplates((Array.isArray(rows)?rows:[]).map(row=>({id:row.id,code:row.template_code,name:row.template_name,active:row.active!==false,shifts:row.shifts||[]})));
      renderCalendar();
    }catch(error){
      renderCalendar();
      const body=$("#p0ShiftBody");
      if(body)body.innerHTML=`<tr><td colspan="6" class="empty-cell">班次模板加载失败：${escapeHtml(error.message)}</td></tr>`;
    }
  }
  // 产能矩阵接共用翻页控件：翻页条插在表格外层之后，行序按后端返回顺序原样保留。
  // 延迟到首次渲染才建条，避免脚本执行时影子 DOM 里还没有 .table-wrap。
  let capacityPager=null;
  function capacityPagerFor(){
    if(!capacityPager)capacityPager=window.XinlanPager?.create({after:()=>$("#p0CapacityBody")?.closest(".table-wrap"),unit:"条",onChange:()=>renderCapacity()})||{slice:rows=>rows,reset(){}};
    return capacityPager;
  }
  let backendCapacityReady=false,capacityRefreshAt=0,backendCapacityRequested=false;
  const dyeCapacity={page:1,pageSize:50,total:0,hasMore:false,rows:[],request:0};
  const dyeDisplay=value=>value==null||value===""?"—":escapeHtml(value);
  function dyeMetric(value,unit){
    if(value==null||value==="")return "—";
    const number=Number(value);
    return Number.isFinite(number)
      ? `${number.toLocaleString("zh-CN",{maximumFractionDigits:2})} ${dyeDisplay(unit)}`
      : "—";
  }
  async function loadDyeCapacity(page=dyeCapacity.page){
    const body=$("#p0DyeCapacityBody"),status=$("#p0DyeCapacityStatus");
    if(!body)return;
    const request=++dyeCapacity.request;
    dyeCapacity.page=page;
    body.innerHTML='<tr><td colspan="8" class="empty-cell">正在加载染色产能…</td></tr>';
    status.textContent="";status.style.color="";
    try{
      const result=await api(`/api/v1/xinlan/production-batches/dye-capacity?page=${page}&page_size=${dyeCapacity.pageSize}`,{cache:"no-store"});
      if(request!==dyeCapacity.request)return;
      const rows=Array.isArray(result)?result:(result.items||[]);
      dyeCapacity.rows=rows;
      dyeCapacity.page=Number(result.page||page);dyeCapacity.total=Number(result.total||0);dyeCapacity.hasMore=result.has_more===true;
      body.innerHTML=rows.length?rows.map((row,index)=>{
        const speedTime=row.speed_time_status==="not_set"?"—":row.speed_at==null||row.speed_at===""?"待补齐":dyeDisplay(String(row.speed_at).replace("T","-"));
        return `<tr data-dye-speed-row="${index}"><td>${dyeDisplay(row.dye_type)}</td><td>${dyeDisplay(row.machine)}</td><td><label><input type="number" required min="0.001" max="999999999.999" step="0.001" value="${escapeHtml(row.speed??"")}" placeholder="未设置" data-dye-speed aria-label="${dyeDisplay(row.dye_type)} ${dyeDisplay(row.machine)}车速" style="width:100px;max-width:100%"> 米/分钟</label></td><td>${speedTime}</td><td>${dyeMetric(row.theoretical_capacity,row.capacity_unit||"米/日")}</td><td>${dyeMetric(row.effective_capacity,row.capacity_unit||"米/日")}</td><td>${dyeDisplay(row.source)}</td><td><button class="btn small primary" type="button" data-dye-speed-save>保存</button></td></tr>`;
      }).join(""):'<tr><td colspan="8" class="empty-cell">暂无染色产能记录</td></tr>';
      $("#p0DyeCapacityPage").textContent=`第 ${dyeCapacity.page} 页 · 共 ${dyeCapacity.total} 条`;
      $("#p0DyeCapacityPrev").disabled=dyeCapacity.page<=1;
      $("#p0DyeCapacityNext").disabled=!dyeCapacity.hasMore;
    }catch(error){
      if(request!==dyeCapacity.request)return;
      body.innerHTML='<tr><td colspan="8" class="empty-cell">染色产能加载失败</td></tr>';
      status.textContent=`加载失败：${error.message||"请检查登录或服务状态"}`;status.style.color="#b64545";
    }
  }
  async function saveDyeSpeed(button){
    const tr=button.closest("tr"),index=Number(tr?.dataset.dyeSpeedRow),item=dyeCapacity.rows[index];
    const input=$("[data-dye-speed]",tr);
    if(!item?.dye_type||!item?.machine){toast("缺少染色类型或机台，无法保存车速","error");return;}
    if(!input?.validity.valid){
      toast("车速须为正数，整数最多九位、小数最多三位","error");input?.focus();return;
    }
    button.disabled=true;
    try{
      await api("/api/v1/xinlan/production-batches/dye-capacity/speed",{
        method:"PUT",body:JSON.stringify({dye_type:item.dye_type,machine:item.machine,speed:input.value}),
      });
      toast("染色车速已保存");
      await loadDyeCapacity(dyeCapacity.page);
    }catch(error){
      const status=$("#p0DyeCapacityStatus");
      status.textContent=`保存失败：${error.message||"请检查服务状态后重试"}`;status.style.color="#b64545";
      toast(`车速保存失败：${error.message||"请检查服务状态"}`,"error");button.disabled=false;
    }
  }
  const weavingCapacity={page:1,pageSize:50,total:0,hasMore:false,request:0};
  const workshopEfficiency={rows:[],request:0};
  const workshopTypeLabel=value=>value==="dye"?"染色":value==="weaving"?"织造":String(value||"—");
  async function loadWorkshopEfficiency(){
    const body=$("#p0WorkshopEfficiencyBody"),status=$("#p0WorkshopEfficiencyStatus");
    if(!body)return;
    const request=++workshopEfficiency.request;
    body.innerHTML='<tr><td colspan="4" class="empty-cell">正在加载车间效率…</td></tr>';
    status.textContent="";status.style.color="";
    try{
      const result=await api("/api/v1/xinlan/production-batches/capacity/workshop-efficiency",{cache:"no-store"});
      if(request!==workshopEfficiency.request)return;
      workshopEfficiency.rows=Array.isArray(result?.rows)?result.rows:[];
      body.innerHTML=workshopEfficiency.rows.length?workshopEfficiency.rows.map((row,index)=>`<tr data-workshop-efficiency-row="${index}"><td>${escapeHtml(workshopTypeLabel(row.workshop_type))}</td><td>${escapeHtml(row.workshop_name||"—")}</td><td><label><input type="number" min="1" max="120" step="0.01" value="${escapeHtml(row.efficiency??100)}" data-workshop-efficiency aria-label="${escapeHtml(row.workshop_name||"车间")}效率" style="width:88px"> %</label></td><td><button class="btn small primary" type="button" data-workshop-efficiency-save>保存</button></td></tr>`).join(""):'<tr><td colspan="4" class="empty-cell">暂无染色或织造车间</td></tr>';
    }catch(error){
      if(request!==workshopEfficiency.request)return;
      body.innerHTML='<tr><td colspan="4" class="empty-cell">车间效率加载失败</td></tr>';
      status.textContent=`加载失败：${error.message||"请检查登录或服务状态"}`;status.style.color="#b64545";
    }
  }
  async function saveWorkshopEfficiency(button){
    const row=button.closest("tr"),index=Number(row?.dataset.workshopEfficiencyRow),item=workshopEfficiency.rows[index];
    const input=$("[data-workshop-efficiency]",row),raw=input?.value,value=Number(raw);
    const status=$("#p0WorkshopEfficiencyStatus");
    if(!item?.workshop_id){toast("缺少车间编号，无法保存","error");return;}
    if(!["dye","weaving"].includes(item.workshop_type)){toast("车间类型无效，无法保存","error");return;}
    if(!Number.isFinite(value)||value<1||value>120||!input?.validity.valid){toast("效率必须在 1% 到 120% 之间，最多两位小数","error");input?.focus();return;}
    button.disabled=true;
    try{
      await api("/api/v1/xinlan/production-batches/capacity/workshop-efficiency",{method:"PUT",body:JSON.stringify({workshop_id:String(item.workshop_id),efficiency:raw})});
      item.efficiency=raw;
      status.textContent="";status.style.color="";
      toast("车间效率已保存");
      button.disabled=false;
      await loadDyeCapacity(dyeCapacity.page);
    }catch(error){
      status.textContent=`保存失败：${error.message||"请检查服务状态后重试"}`;status.style.color="#b64545";
      toast(`效率保存失败：${error.message||"请检查服务状态"}`,"error");button.disabled=false;
    }
  }
  async function loadWeavingCapacity(page=weavingCapacity.page){
    const body=$("#p0WeavingCapacityBody"),status=$("#p0WeavingCapacityStatus");
    if(!body)return;
    const request=++weavingCapacity.request;
    weavingCapacity.page=page;
    body.innerHTML='<tr><td colspan="4" class="empty-cell">正在加载织造配置…</td></tr>';
    status.textContent="";
    status.style.color="";
    try{
      const result=await api(`/api/v1/xinlan/production-batches/weaving-speeds?page=${page}&page_size=${weavingCapacity.pageSize}`,{cache:"no-store"});
      if(request!==weavingCapacity.request)return;
      const rows=Array.isArray(result)?result:(result.items||[]);
      weavingCapacity.rows=rows;
      weavingCapacity.page=Number(result.page||page);
      weavingCapacity.total=Number(result.total||0);
      weavingCapacity.hasMore=result.has_more===true;
      body.innerHTML=rows.length?rows.map((row,index)=>{
        return `<tr data-weaving-speed-row="${index}"><td>${escapeHtml(row.workshop)}</td><td>${escapeHtml(row.beam_type)}</td><td><input type="number" min="0" step="any" value="${escapeHtml(row.speed??"")}" placeholder="未设置" data-weaving-speed aria-label="${escapeHtml(row.workshop)} ${escapeHtml(row.beam_type)}车速" style="width:100px;max-width:100%"></td><td><button class="btn small primary" type="button" data-weaving-speed-save>保存</button></td></tr>`;
      }).join(""):'<tr><td colspan="4" class="empty-cell">暂无织造配置</td></tr>';
      $("#p0WeavingCapacityPage").textContent=`第 ${weavingCapacity.page} 页 · 共 ${weavingCapacity.total} 条`;
      $("#p0WeavingCapacityPrev").disabled=weavingCapacity.page<=1;
      $("#p0WeavingCapacityNext").disabled=!weavingCapacity.hasMore;
    }catch(error){
      if(request!==weavingCapacity.request)return;
      body.innerHTML='<tr><td colspan="4" class="empty-cell">织造配置加载失败</td></tr>';
      status.textContent=`加载失败：${error.message||"请检查登录或服务状态"}`;
      status.style.color="#b64545";
    }
  }
  async function saveWeavingSpeed(button){
    const row=button.closest("tr"),index=Number(row?.dataset.weavingSpeedRow),item=weavingCapacity.rows[index];
    const input=row?.querySelector("[data-weaving-speed]"),raw=input?.value.trim(),speed=Number(raw);
    const status=$("#p0WeavingCapacityStatus");
    if(!item?.workshop||!item?.beam_type){status.textContent="缺少分厂或织轴类型，无法保存";status.style.color="#b64545";return;}
    if(!raw||!Number.isFinite(speed)||speed<=0||!input.validity.valid){status.textContent="车速必须为大于 0 的数字";status.style.color="#b64545";input?.focus();return;}
    button.disabled=true;status.textContent="";status.style.color="";
    try{
      await api("/api/v1/xinlan/production-batches/weaving-speeds",{method:"PUT",body:JSON.stringify({workshop:item.workshop,beam_type:item.beam_type,speed})});
      item.speed=speed;status.textContent="车速已保存";
    }catch(error){status.textContent=`保存失败：${error.message||"请检查服务状态后重试"}`;status.style.color="#b64545";}
    finally{button.disabled=false;}
  }
  // Node-RED 迁移在另一个标签页执行；页面常驻时不会自己重取，切回本页或重新打开
  // 产能矩阵面板时按需刷新，否则显示的仍是页面加载那一刻的实绩产能。
  function refreshBackendCapacity(force=false){
    if(!backendCapacityRequested&&!force)return;
    const now=Date.now();
    if(!force&&now-capacityRefreshAt<5000)return;
    capacityRefreshAt=now;
    // fetch 层有 4 秒去重缓存；这里要的是迁移后的真值，先清掉再取。
    window.XinlanFetchCache?.clear();
    return loadBackendCapacity(false);
  }
  const escapeHtml=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
  const today=()=>new Date().toISOString().slice(0,10);
  function readToken(storage){
    const value=storage.getItem("access_token");
    if(!value)return "";
    try{
      const parsed=JSON.parse(value);
      return typeof parsed==="string"?parsed:"";
    }catch{
      return value;
    }
  }
  function authFetch(url,options={}){
    const token=readToken(localStorage)||readToken(sessionStorage);
    return fetch(url,{
      ...options,
      credentials:"include",
      headers:{
        ...(options.body?{"Content-Type":"application/json"}:{}),
        ...(options.headers||{}),
        ...(token?{Authorization:`Bearer ${token}`}:{})
      }
    });
  }
  async function api(url,options={}){
    const response=await authFetch(url,options);
    const result=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(result.msg||result.detail||`HTTP ${response.status}`);
    return result.data??result;
  }
  function load(){
    if(!md.state.processRoutes.length)md.registerProcessRoutes([]);
    if(!md.state.capacityMatrix.length)md.registerCapacityMatrix([]);
    if(!md.state.shiftTemplates.length)md.registerShiftTemplates([]);
    if(!md.state.resourceCalendars.length)md.registerResourceCalendars([]);
  }
  function persist(){try{localStorage.setItem(STORAGE_KEY,JSON.stringify({processRoutes:md.state.processRoutes,shiftTemplates:md.state.shiftTemplates,resourceCalendars:md.state.resourceCalendars,savedAt:new Date().toISOString()}));}catch(_){}}
  function normalizeBackendCapacity(row,index){
    const machineId=String(row.machine_code||row.resource_code||"").trim();
    const mappingIds=Array.isArray(row.mapping_ids)?row.mapping_ids:[];
    return {
      id:String(row.id??`PG-CAP-${index+1}`),
      // 页面按产品类别合并；mappingIds/productIds 保留用于逐条回写。
      backendId:mappingIds.length?null:row.id,
      mappingIds,
      productIds:Array.isArray(row.product_ids)?row.product_ids:[],
      productCodes:Array.isArray(row.product_codes)?row.product_codes:[],
      coverage:Number(row.product_count||0),
      productId:row.product_id,
      operationId:row.operation_id,
      mappingType:row.mapping_type||"ALLOWED",
      product:String(row.product_code||row.product_name||row.product_id||"").trim(),
      productName:String(row.product_name||"").trim(),
      category:String(row.product_category||"").trim(),
      categoryLabel:String(row.product_category||"").trim(),
      process:String(row.operation_name||row.operation_code||row.operation_id||"").trim(),
      machineId,
      machineMatched:row.machine_id!=null,
      standardCapacity:Number(row.batch_capacity||0),
      // 页面显示与正式排程统一：实际产能缺失时使用标准产能作为回退。
      actualCapacity:row.actual_capacity==null||row.actual_capacity===""?null:Number(row.actual_capacity),
      effectiveCapacity:Number(row.effective_capacity||0),
      effectiveCapacitySource:String(row.effective_capacity_source||"missing"),
      maxBatchQty:Number(row.max_batch_qty||0),
      efficiency:Math.max(0,Number(row.efficiency_factor??1)*100),
      minRunQty:Number(row.min_batch_qty||0),
      unit:row.capacity_unit||"米/日",
      source:String(row.source||"").trim(),
      effectiveFrom:String(row.effective_from||"").slice(0,10)||today(),
      active:row.status==="ACTIVE",
      machineStatus:row.machine_status||"",
      machineName:row.machine_name||machineId,
      workshopName:row.workshop_name||"",
    };
  }
  async function loadBackendCapacity(showNotice=false){
    backendCapacityRequested=true;
    try{
      const rows=await api("/api/v1/xinlan/process-routes/capacity-matrix");
      md.registerCapacityMatrix((rows||[]).filter(row=>String(row.product_category||"").trim()).map(normalizeBackendCapacity));
      backendCapacityReady=true;
      renderAll();
      if(showNotice)toast(`已从 PG 同步 ${Array.isArray(rows)?rows.length:0} 条产品×设备产能映射`);
    }catch(err){
      backendCapacityReady=false;
      if(showNotice)toast(`产能矩阵同步失败：${err.message||"请检查登录或服务状态"}`,"error");
    }
  }
  function toast(text,type="success"){
    const t=$("#toast"),msg=$("#toastText"),icon=$("#toastIcon");if(!t)return;
    msg.textContent=text;icon.textContent=type==="success"?"✓":"!";t.className=`toast show ${type}`;clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.className="toast",2400);
  }
  function markChanged(reason){persist();window.dispatchEvent(new CustomEvent("xinlan:p0-master-changed",{detail:{reason,at:new Date().toISOString()}}));toast(`${reason}已保存，将在下一次排产计算中生效`);renderAll();}
  function workingHours(template){
    return (template.shifts||[]).reduce((sum,item)=>{const [sh,sm]=item.start.split(":").map(Number),[eh,em]=item.end.split(":").map(Number);let mins=eh*60+em-sh*60-sm;if(mins<=0)mins+=1440;return sum+Math.max(0,mins-Number(item.breakMinutes||0));},0)/60;
  }
  function processIssues(){
    const issues=[];md.state.processRoutes.forEach(route=>{if(!route.product)issues.push(`${route.id}未指定产品`);if(!route.steps?.length)issues.push(`${route.id}没有工序`);route.steps?.forEach(step=>{if(!step.process)issues.push(`${route.id}存在未命名工序`);});});return issues;
  }
  const capacityHasDevice=row=>row.machineMatched??Boolean(md.getMachine(row.machineId));
  function capacityIssues(){
    const issues=[];md.state.capacityMatrix.forEach(row=>{if(!capacityHasDevice(row))issues.push(`${row.id}设备${row.machineId}不存在`);if(row.effectiveCapacity<=0)issues.push(`${row.id}有效产能缺失（实际产能和标准产能均未维护）`);if(row.maxBatchQty>0&&row.minRunQty>row.maxBatchQty)issues.push(`${row.id}最小连续量（米/批）不能大于单批上限`);if(row.efficiency<=0||row.efficiency>120)issues.push(`${row.id}效率系数超出合理范围`);});
    const routePairs=new Set(md.state.processRoutes.flatMap(route=>route.steps.map(step=>({product:String(route.product||""),process:String(step.process||"")}))));routePairs.forEach(pair=>{if(!md.state.capacityMatrix.some(row=>row.active&&capacityHasDevice(row)&&row.process===pair.process&&(row.product===pair.product||row.productCodes?.includes(pair.product))))issues.push(`${pair.product}/${pair.process}没有产能记录`);});return issues;
  }
  function calendarIssues(){
    const issues=[];
    if(backendCalendarReady){
      backendCalendars.forEach(row=>{
        const name=calendarResourceName(row);
        if(!row.templateId&&!row.shiftName)issues.push(`${name}未绑定班次模板`);
        if(!row.days.size)issues.push(`${name}没有生产日`);
        if(row.scope==="machine"&&!md.getMachine(row.resourceCode))issues.push(`设备${row.resourceCode}不在设备台账`);
      });
      return issues;
    }
    md.state.resourceCalendars.forEach(row=>{if(!md.state.shiftTemplates.some(t=>String(t.id)===String(row.shiftTemplateId)))issues.push(`${row.id}引用不存在的班次模板`);if(row.scope==="machine"&&!md.getMachine(row.resourceId))issues.push(`${row.id}设备${row.resourceId}不存在`);});
    return issues;
  }
  function renderCapacity(){
    const rows=md.state.capacityMatrix.filter(row=>String(row.category||"").trim());
    const matchedRows=rows.filter(capacityHasDevice);
    const avg=matchedRows.length?Math.round(matchedRows.reduce((total,row)=>total+row.efficiency,0)/matchedRows.length):0;
    if($("#capacityMatrixBadge"))$("#capacityMatrixBadge").textContent=rows.length;
    const body=$("#p0CapacityBody");
    if(!body)return;
    if($("#p0CapacityRows"))$("#p0CapacityRows").textContent=rows.length;
    if($("#p0CapacityMachines"))$("#p0CapacityMachines").textContent=new Set(matchedRows.map(row=>row.machineId)).size;
    if($("#p0CapacityProducts"))$("#p0CapacityProducts").textContent=new Set(matchedRows.map(row=>String(row.category).trim())).size;
    if($("#p0CapacityEfficiency"))$("#p0CapacityEfficiency").textContent=`${avg}%`;
    body.innerHTML=capacityPagerFor().slice(rows).map(row=>{
      const matched=capacityHasDevice(row);
      const machineName=matched?(md.getMachine(row.machineId)?.name||row.machineName):"设备台账缺失";
      const standard=Number(row.standardCapacity||0),actual=row.actualCapacity==null?null:Number(row.actualCapacity),efficiency=Number(row.efficiency||0),minRun=Number(row.minRunQty||0);
      const effective=matched?Number(row.effectiveCapacity||0):0;
      const unit=escapeHtml(row.unit||"米/日");
      const effectiveSource=row.effectiveCapacitySource==="standard_fallback"?"标准产能回退":row.effectiveCapacitySource==="actual"?"实际产能":"未维护";
      return `<tr><td title="${escapeHtml(row.category?`覆盖 ${row.coverage||1} 个产品`:'产品分类未维护；未使用产品编码代替')}"><b>${escapeHtml(row.category||"")}</b></td><td>${escapeHtml(row.process)}</td><td><span class="p0-code">${escapeHtml(row.machineId)}</span><div class="p0-sub">${escapeHtml(machineName)}</div></td><td>${matched?`${standard.toLocaleString()} ${unit}`:"—"}</td><td>${!matched||actual==null?"—":`${actual.toLocaleString()} ${unit}`}</td><td>${efficiency}%</td><td><b>${effective>0?effective.toLocaleString():"—"}</b>${effective>0?` ${unit}`:""}${matched?`<div class="p0-sub">${effectiveSource}</div>`:""}</td><td>${minRun>0?`${minRun.toLocaleString()} 米/批`:"—"}</td><td>${escapeHtml(row.source||"—")}</td><td><span class="p0-action" data-capacity-edit="${row.id}">编辑</span><span class="p0-action danger" data-capacity-delete="${row.id}">删除</span></td></tr>`;
    }).join("")||'<tr><td colspan="10" class="empty-cell">暂无产能记录</td></tr>';
  }
  const scopeName={factory:"工厂",workshop:"车间",work_center:"工作中心",machine:"设备"},weekName=["日","一","二","三","四","五","六"];
  // 排产判设备时窗只读 xinlan_resource_calendar 里 resource_type=MACHINE 的行；车间级日历保存时按
  // WSFAN:<车间行id> 展开到所属每台设备。本表只列人工维护的日历定义（不含展开行），
  // 同一资源按最近一次生效的定义显示；历史定义仍在库里，可到「车间日历」按日期查看。
  const calendarTypeLabel={WORK:"工作日历",MAINTENANCE:"保养日历",STOP:"停产日历",HOLIDAY:"节假日"};
  const calendarTypeOrder=["WORK","MAINTENANCE","STOP","HOLIDAY"];
  const scopeOrder={factory:0,workshop:1,work_center:2,machine:3};
  const weekdayOrder=[1,2,3,4,5,6,0];
  let backendCalendars=[],backendCalendarReady=false,backendWorkshops=[],calendarPager=null;
  const beijingDay=value=>{const date=new Date(value);return Number.isNaN(date.getTime())?null:new Date(date.getTime()+8*36e5)};
  const dayKey=date=>`${date.getUTCFullYear()}-${String(date.getUTCMonth()+1).padStart(2,"0")}-${String(date.getUTCDate()).padStart(2,"0")}`;
  function weekdayText(days){
    const set=new Set([...days].map(Number));
    return weekdayOrder.filter(day=>set.has(day)).map(day=>`周${weekName[day]}`).join("、")||"—";
  }
  function aggregateCalendars(rows){
    const resources=new Map();
    (rows||[]).forEach(row=>{
      const calendarType=String(row.calendar_type||"").toUpperCase();
      // AVAILABLE / OCCUPIED 是排产运行时的设备预占记录，不是工作日历配置，不进继承台账。
      if(!calendarTypeLabel[calendarType])return;
      const scope=String(row.resource_type||"").toLowerCase();
      if(!(scope in scopeName))return;
      const day=beijingDay(row.start_at);
      if(!day)return;
      const key=[scope,row.resource_code,calendarType].join("|");
      let resource=resources.get(key);
      if(!resource){
        resource={key,scope,resourceCode:String(row.resource_code||""),calendarType,resourceName:String(row.workshop_name||row.resource_code||""),tenantName:String(row.tenant_name||""),definitions:new Map()};
        resources.set(key,resource);
      }
      const signature=[row.shift_template_id||"",row.shift_name||"",row.inherit_parent?"1":"0"].join("|");
      let definition=resource.definitions.get(signature);
      if(!definition){
        definition={templateId:row.shift_template_id||null,shiftName:String(row.shift_name||""),inherit:row.inherit_parent!==false,days:new Set(),weekdays:new Set(),from:"",to:""};
        resource.definitions.set(signature,definition);
      }
      const text=dayKey(day);
      definition.days.add(text);
      definition.weekdays.add(day.getUTCDay());
      if(!definition.from||text<definition.from)definition.from=text;
      if(!definition.to||text>definition.to)definition.to=text;
    });
    return [...resources.values()].map(resource=>{
      // 同一资源换过班次时，取最近一次生效的定义展示，避免同一车间在表里出现两行。
      const latest=[...resource.definitions.values()].sort((a,b)=>a.from.localeCompare(b.from)).pop();
      return {...resource,...latest,dayCount:latest.days.size};
    }).sort((a,b)=>{
      const byScope=(scopeOrder[a.scope]??9)-(scopeOrder[b.scope]??9);
      if(byScope)return byScope;
      return a.resourceName.localeCompare(b.resourceName,"zh")||a.resourceCode.localeCompare(b.resourceCode)||calendarTypeOrder.indexOf(a.calendarType)-calendarTypeOrder.indexOf(b.calendarType);
    });
  }
  function calendarResourceName(row){
    if(row.scope==="workshop")return row.resourceName||row.resourceCode;
    if(row.scope==="machine")return md.getMachine(row.resourceCode)?.name||row.resourceCode;
    if(row.scope==="factory")return row.resourceCode==="XL-FACTORY"?"鑫兰工厂":(row.resourceName||row.tenantName||row.resourceCode);
    return row.resourceName||row.resourceCode;
  }
  function calendarPagerFor(){
    if(!calendarPager)calendarPager=window.XinlanPager?.create({after:()=>$("#p0CalendarBody")?.closest(".table-wrap"),unit:"条",pageSize:20,onChange:()=>renderCalendar()})||{slice:rows=>rows,reset(){}};
    return calendarPager;
  }
  function calendarLedgerRow(row){
    const template=md.state.shiftTemplates.find(item=>String(item.id)===String(row.templateId));
    const typeHint=row.calendarType==="WORK"?"":`<div class="p0-sub">${calendarTypeLabel[row.calendarType]||row.calendarType}</div>`;
    return `<tr><td>${scopeName[row.scope]||row.scope}${typeHint}</td><td><span class="p0-code">${escapeHtml(calendarResourceName(row))}</span><div class="p0-sub">${escapeHtml(row.resourceCode)}</div></td><td>${escapeHtml(template?.name||row.shiftName||"—")}</td><td>${weekdayText(row.weekdays)}</td><td>${escapeHtml(row.from||"—")}</td><td>${row.inherit?"继承上级例外":"独立日历"}</td><td><span class="p0-action" data-calendar-edit="${escapeHtml(row.key)}">编辑</span><span class="p0-action danger" data-calendar-delete="${escapeHtml(row.key)}">删除</span></td></tr>`;
  }
  function renderCalendar(){
    $("#p0ShiftBody").innerHTML=md.state.shiftTemplates.map(row=>`<tr><td><span class="p0-code">${escapeHtml(row.code||row.id)}</span><div class="p0-sub">${escapeHtml(row.name)}</div></td><td>${row.shifts.length}班</td><td>${workingHours(row)}小时/日</td><td>${row.shifts.map(s=>`${escapeHtml(s.name)} ${s.start}-${s.end}`).join("<br>")}</td><td><span class="p0-status ${row.active?'on':'off'}">${row.active?'启用':'停用'}</span></td><td><span class="p0-action" data-shift-edit="${row.id}">编辑</span><span class="p0-action danger" data-shift-delete="${row.id}">删除</span></td></tr>`).join("")||'<tr><td colspan="6" class="empty-cell">暂无班次模板</td></tr>';
    const body=$("#p0CalendarBody");
    if(backendCalendarReady){
      body.innerHTML=calendarPagerFor().slice(backendCalendars).map(calendarLedgerRow).join("")||'<tr><td colspan="7" class="empty-cell">暂无资源日历</td></tr>';
      return;
    }
    body.innerHTML=md.state.resourceCalendars.map(row=>{const shift=md.state.shiftTemplates.find(x=>String(x.id)===String(row.shiftTemplateId));return `<tr><td>${scopeName[row.scope]||row.scope}</td><td><span class="p0-code">${escapeHtml(row.resourceName||row.resourceId)}</span><div class="p0-sub">${escapeHtml(row.resourceId)}</div></td><td>${escapeHtml(shift?.name||row.shiftTemplateId)}</td><td>${row.weekdays.map(x=>`周${weekName[x]}`).join("、")}</td><td>${escapeHtml(row.effectiveFrom)}</td><td>${row.inherit?'继承上级例外':'独立日历'}</td><td><span class="p0-action" data-calendar-edit="${row.id}">编辑</span><span class="p0-action danger" data-calendar-delete="${row.id}">删除</span></td></tr>`}).join("")||'<tr><td colspan="7" class="empty-cell">暂无资源日历</td></tr>';
  }
  async function loadResourceCalendars(){
    try{
      const rows=await shiftApi("/xinlan/workshop-calendars?definitions_only=true");
      backendCalendars=aggregateCalendars(rows);
      backendCalendarReady=true;
      calendarPager?.reset();
      renderCalendar();
      return true;
    }catch(error){
      backendCalendarReady=false;
      renderCalendar();
      const body=$("#p0CalendarBody");
      if(body)body.innerHTML=`<tr><td colspan="7" class="empty-cell">资源日历加载失败：${escapeHtml(error.message)}</td></tr>`;
      return false;
    }
  }
  async function loadWorkshops(){
    try{backendWorkshops=await shiftApi("/xinlan/workshops")||[]}catch(_){backendWorkshops=[]}
    return backendWorkshops;
  }
  function ensureSourceBadges(){
    const calendarPanel=$("#panel-shiftcalendar .panel-heading");
    if(calendarPanel&&!$(".p0-calendar-source",calendarPanel)){
      const badge=document.createElement("span");
      badge.className="master-source-badge p0-calendar-source";
      badge.textContent="数据来源：资源日历与班次模板";
      calendarPanel.appendChild(badge);
    }
  }
  function renderAll(){renderCapacity();renderCalendar();ensureSourceBadges();}
  function ensureModal(){
    if($("#p0ModalMask"))return;
    const box=document.createElement("div");box.className="p0-modal-mask";box.id="p0ModalMask";box.innerHTML='<div class="p0-modal"><div class="p0-modal-head"><span id="p0ModalTitle"></span><button class="p0-modal-close" id="p0ModalClose">×</button></div><div class="p0-modal-body" id="p0ModalBody"></div><div class="p0-modal-foot"><button class="btn" id="p0ModalCancel">取消</button><button class="btn primary" id="p0ModalSave">保存</button></div></div>';root.appendChild(box);$("#p0ModalClose").onclick=$("#p0ModalCancel").onclick=()=>box.classList.remove("open");
  }
  let modalSave=null;
  function openModal(title,html,onSave){
    ensureModal();$("#p0ModalTitle").textContent=title;$("#p0ModalBody").innerHTML=html;modalSave=onSave;$("#p0ModalMask").classList.add("open");
    $("#p0ModalSave").onclick=async()=>{
      const saveButton=$("#p0ModalSave");
      try{
        saveButton.disabled=true;
        const result=modalSave?.();
        if(result&&typeof result.then==="function")await result;
        if(result!==false)$("#p0ModalMask").classList.remove("open");
      }catch(err){
        toast(err.message||"保存失败","error");
      }finally{
        saveButton.disabled=false;
      }
    };
  }
  function nextId(prefix,rows){return `${prefix}-${String(Math.max(0,...rows.map(row=>Number(String(row.id).match(/(\d+)$/)?.[1]||0)))+1).padStart(3,"0")}`;}
  function capacityForm(row){
    const backendRow=!!row?.backendId;
    const groupRow=!!row?.mappingIds?.length;
    const lockedRow=backendRow||groupRow;
    row=row||{id:nextId("CAP",md.state.capacityMatrix),product:"",process:"织造",machineId:"",standardCapacity:"",maxBatchQty:"",efficiency:100,minRunQty:0,unit:"米/日",source:"",effectiveFrom:today(),active:true};
    const machines=md.getMachines().map(m=>`<option value="${m.id}" ${m.id===row.machineId?'selected':''}>${escapeHtml(m.id)} · ${escapeHtml(m.name)}</option>`).join("");
    const processControl=lockedRow
      ? `<input id="p0CapProcess" value="${escapeHtml(row.process)}" readonly>`
      : `<select id="p0CapProcess"><option ${row.process==='片染'?'selected':''}>片染</option><option ${row.process==='束染'?'selected':''}>束染</option><option ${row.process==='织造'?'selected':''}>织造</option></select>`;
    openModal("维护产品×设备产能",`<div class="p0-form-grid"><div class="p0-form-label">记录编号</div><div class="p0-form-control"><input id="p0CapId" value="${row.id}" readonly></div><div class="p0-form-label">生效日期</div><div class="p0-form-control"><input id="p0CapEffective" type="date" value="${row.effectiveFrom}"></div><div class="p0-form-label">产品分类</div><div class="p0-form-control"><input id="p0CapCategory" value="${escapeHtml(row.category||"")}" readonly>${lockedRow?`<input id="p0CapProduct" type="hidden" value="${escapeHtml(row.product)}">`:`<input id="p0CapProduct" value="${escapeHtml(row.product)}" placeholder="产品编码；分类来自产品主数据">`}</div><div class="p0-form-label">工序</div><div class="p0-form-control">${processControl}</div><div class="p0-form-label">设备</div><div class="p0-form-control full"><select id="p0CapMachine">${machines}</select></div><div class="p0-form-label">标准产能</div><div class="p0-form-control"><input id="p0CapStandard" type="number" min="1" value="${row.standardCapacity}" ${lockedRow?"readonly":""} placeholder="来自机台理论值"></div><div class="p0-form-label">单批上限</div><div class="p0-form-control"><input id="p0CapActual" type="number" min="1" value="${row.maxBatchQty}" placeholder="米/批，拆批判定用"></div><div class="p0-form-label">效率系数</div><div class="p0-form-control"><input id="p0CapEfficiency" type="number" min="1" max="120" value="${row.efficiency}"></div><div class="p0-form-label">最小连续量（米/批）</div><div class="p0-form-control"><input id="p0CapMin" type="number" min="0" value="${row.minRunQty}" placeholder="批量约束，不是日产能"></div><div class="p0-form-label">数据来源</div><div class="p0-form-control full"><input id="p0CapSource" value="${escapeHtml(row.source||"")}" maxlength="255" placeholder="人工填写，如：近90天MES报工均值"></div></div>`,async()=>{
      const next={id:$("#p0CapId").value,product:$("#p0CapProduct").value.trim(),process:$("#p0CapProcess").value,machineId:$("#p0CapMachine").value,standardCapacity:Number($("#p0CapStandard").value),actualCapacity:row.actualCapacity==null?null:Number(row.actualCapacity),maxBatchQty:Number($("#p0CapActual").value),efficiency:Number($("#p0CapEfficiency").value),minRunQty:Number($("#p0CapMin").value),unit:row.unit||"米/日",source:$("#p0CapSource").value.trim(),effectiveFrom:$("#p0CapEffective").value,active:true};
      if(!next.product)throw new Error("请填写产品");
      if(next.maxBatchQty<=0)throw new Error("单批上限必须大于0");
      if(next.minRunQty>next.maxBatchQty)throw new Error("最小连续量不能大于单批上限");
      if(next.efficiency<=0||next.efficiency>120)throw new Error("效率系数必须在 1% 到 120% 之间");
      if(backendRow){
        const payload={operation_id:row.operationId,resource_type:"MACHINE",resource_code:next.machineId,mapping_type:row.mappingType||"ALLOWED",efficiency_factor:next.efficiency/100,min_batch_qty:next.minRunQty||null,max_batch_qty:next.maxBatchQty,source:next.source,effective_from:next.effectiveFrom?`${next.effectiveFrom}T00:00:00Z`:undefined,status:"ACTIVE"};
        await api(`/api/v1/xinlan/process-routes/products/${row.productId}/resource-mappings/${row.backendId}`,{method:"PUT",body:JSON.stringify(payload)});
        await loadBackendCapacity(false);
        toast("产能矩阵已回写 PG");
      }else if(groupRow){
        // 品类行代表一组货号 × 同一设备的映射，逐条回写，保证排产读到的值一致。
        const payload={operation_id:row.operationId,resource_type:"MACHINE",resource_code:next.machineId,mapping_type:row.mappingType||"ALLOWED",efficiency_factor:next.efficiency/100,min_batch_qty:next.minRunQty,max_batch_qty:next.maxBatchQty,source:next.source,effective_from:next.effectiveFrom?`${next.effectiveFrom}T00:00:00Z`:undefined,status:"ACTIVE"};
        for(let i=0;i<row.mappingIds.length;i+=1){
          await api(`/api/v1/xinlan/process-routes/products/${row.productIds[i]}/resource-mappings/${row.mappingIds[i]}`,{method:"PUT",body:JSON.stringify(payload)});
        }
        await loadBackendCapacity(false);
        toast(`产能矩阵已回写 PG（${row.mappingIds.length} 条映射）`);
      }else{
        md.upsertCapacityRow(next);
        markChanged("产能矩阵");
      }
    });
  }
  function shiftForm(row){
    // 后端行才有数字主键；新建行的 id 只是本地占位，保存时由后端分配。
    const backendId=Number(row?.id)>0?Number(row.id):null;
    row=row||{code:`SHIFT-${String(md.state.shiftTemplates.length+1).padStart(2,"0")}`,name:"新班次模板",active:true,shifts:[{name:"白班",start:"08:00",end:"16:00",breakMinutes:0}]};
    const lines=row.shifts.map(s=>`<div class="p0-shift-line" data-shift-line><input data-f="name" value="${escapeHtml(s.name)}"><input data-f="start" type="time" value="${s.start}"><input data-f="end" type="time" value="${s.end}"><input data-f="breakMinutes" type="number" min="0" max="240" value="${s.breakMinutes}"><button type="button" class="p0-shift-remove">×</button></div>`).join("");
    openModal("维护班次模板",`<div class="p0-form-grid"><div class="p0-form-label">模板编号</div><div class="p0-form-control"><input id="p0ShiftId" value="${escapeHtml(row.code||row.id)}" ${backendId?'readonly':''}></div><div class="p0-form-label">模板名称</div><div class="p0-form-control"><input id="p0ShiftName" value="${escapeHtml(row.name)}"></div><div class="p0-form-label">状态</div><div class="p0-form-control"><select id="p0ShiftActive"><option value="1" ${row.active?'selected':''}>启用</option><option value="0" ${!row.active?'selected':''}>停用</option></select></div><div></div><div></div><div class="p0-shift-lines"><div class="p0-inline-note" style="margin-bottom:8px">班次名称 / 开始 / 结束 / 休息分钟</div><div id="p0ShiftLines">${lines}</div><button type="button" class="btn small" id="p0AppendShift">＋ 增加班次</button></div></div>`,async()=>{
      const shifts=$$('[data-shift-line]',$("#p0ModalBody")).map(r=>({name:$('[data-f="name"]',r).value.trim(),start:$('[data-f="start"]',r).value,end:$('[data-f="end"]',r).value,breakMinutes:Number($('[data-f="breakMinutes"]',r).value)}));
      if(!shifts.length)throw new Error("至少维护一个班次");
      const payload={template_code:$("#p0ShiftId").value.trim(),template_name:$("#p0ShiftName").value.trim(),active:$("#p0ShiftActive").value==="1",shifts};
      if(!payload.template_code)throw new Error("请填写模板编号");
      if(!payload.template_name)throw new Error("请填写模板名称");
      await shiftApi(backendId?`/xinlan/shift-templates/${backendId}`:"/xinlan/shift-templates",{method:backendId?"PUT":"POST",body:JSON.stringify(payload)});
      await loadShiftTemplates();
      toast(backendId?"班次模板已更新":`班次模板 ${payload.template_code} 已新增`);
    });
    $("#p0AppendShift").onclick=()=>{const line=document.createElement("div");line.className="p0-shift-line";line.dataset.shiftLine="";line.innerHTML='<input data-f="name" value="新增班"><input data-f="start" type="time" value="08:00"><input data-f="end" type="time" value="16:00"><input data-f="breakMinutes" type="number" min="0" max="240" value="0"><button type="button" class="p0-shift-remove">×</button>';$("#p0ShiftLines").appendChild(line);};
    $("#p0ModalBody").onclick=e=>{if(e.target.classList.contains("p0-shift-remove"))e.target.closest('[data-shift-line]').remove();};
  }
  function calendarForm(row){
    const templates=md.state.shiftTemplates;
    const scope=row?.scope||"workshop";
    const weekdays=row?.weekdays?.size?[...row.weekdays]:[1,2,3,4,5,6];
    // 编辑时不能拿第一个模板兜底：没绑模板的历史行只有班次文本，兜底会把 24 小时全天静默写回去。
    const templateId=row?(row.templateId??""):(templates[0]?.id||"");
    const effectiveFrom=row?.from||today();
    const scopeOptions=[["factory","工厂"],["workshop","车间"],["machine","设备"]].map(([value,label])=>`<option value="${value}" ${scope===value?'selected':''}>${label}</option>`).join("");
    const unboundOption=row&&!row.templateId?`<option value="" selected>未绑定班次模板${row.shiftName?`（当前：${escapeHtml(row.shiftName)}）`:""}</option>`:"";
    const shiftOptions=unboundOption+templates.map(item=>`<option value="${item.id}" ${String(item.id)===String(templateId)?'selected':''}>${escapeHtml(item.name||item.code)}</option>`).join("");
    const weekdayBoxes=weekdayOrder.map(day=>`<label><input type="checkbox" data-weekday="${day}" ${weekdays.includes(day)?'checked':''}>周${weekName[day]}</label>`).join("");
    // 下拉只列当前层级可选的资源，避免选了车间还能挑到设备编码。
    const scopeResources={
      factory:[["XL-FACTORY","鑫兰工厂（工厂）"]],
      workshop:backendWorkshops.map(item=>[item.workshop_code,`${item.workshop_name}（${item.workshop_code}）`]),
      machine:md.getMachines().map(item=>[item.id,`${item.name||item.id}（${item.id}）`])
    };
    const resourceOptionsHtml=target=>scopeResources[target].map(([value,label])=>`<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`).join("");
    const resourcePlaceholder={factory:"工厂编码，如 XL-FACTORY",workshop:"车间编码，如 WS-WP-01",machine:"设备编码，如 W1-08"};
    openModal("维护资源日历",`<div class="p0-form-grid"><div class="p0-form-label">日历编号</div><div class="p0-form-control"><input id="p0CalId" value="${escapeHtml(row?`RCAL-${row.resourceCode}`:"按资源编码生成")}" readonly></div><div class="p0-form-label">生效日期</div><div class="p0-form-control"><input id="p0CalEffective" type="date" value="${escapeHtml(effectiveFrom)}"></div><div class="p0-form-label">日历层级</div><div class="p0-form-control"><select id="p0CalScope">${scopeOptions}</select></div><div class="p0-form-label">班次模板</div><div class="p0-form-control"><select id="p0CalShift">${shiftOptions}</select></div><div class="p0-form-label">资源编码</div><div class="p0-form-control"><input id="p0CalResourceId" list="p0CalResourceList" value="${escapeHtml(row?.resourceCode||"")}" placeholder="${resourcePlaceholder[scope]}"><datalist id="p0CalResourceList">${resourceOptionsHtml(scope)}</datalist></div><div class="p0-form-label">资源名称</div><div class="p0-form-control"><input id="p0CalResourceName" value="${escapeHtml(row?calendarResourceName(row):"")}" readonly></div><div class="p0-form-label">生产日</div><div class="p0-form-control full"><div class="p0-weekdays">${weekdayBoxes}</div></div><div class="p0-form-label">继承规则</div><div class="p0-form-control"><select id="p0CalInherit"><option value="1" ${row?.inherit!==false?'selected':''}>继承上级例外</option><option value="0" ${row?.inherit===false?'selected':''}>独立日历</option></select></div><div class="p0-form-label">状态</div><div class="p0-form-control"><select id="p0CalActive"><option value="1" selected>启用</option><option value="0">停用</option></select></div><div class="p0-form-label"></div><div class="p0-form-control full"><div class="p0-inline-note">保存后按所选生产日生成自生效日起 12 个月的日历，车间级日历同时展开到该车间每台设备；排产只在已维护的日期内搜索时窗。</div></div></div>`,async()=>{
      const nextScope=$("#p0CalScope").value;
      const code=$("#p0CalResourceId").value.trim();
      if(!code)throw new Error("请填写资源编码");
      if(nextScope==="factory"&&code!=="XL-FACTORY")throw new Error("工厂级日历只支持 XL-FACTORY");
      if(nextScope==="workshop"&&!backendWorkshops.some(item=>item.workshop_code===code||item.workshop_name===code))throw new Error(`车间 ${code} 不存在，请从列表选择车间编码`);
      if(nextScope==="machine"&&!md.getMachine(code))throw new Error(`设备 ${code} 不在设备台账`);
      const pickedDays=$$('[data-weekday]',$("#p0ModalBody")).filter(item=>item.checked).map(item=>Number(item.dataset.weekday));
      if(!pickedDays.length)throw new Error("请至少选择一个生产日");
      const template=$("#p0CalShift").value;
      if(!template)throw new Error("请选择班次模板");
      const result=await shiftApi("/xinlan/workshop-calendars/bulk",{method:"POST",body:JSON.stringify({resource_type:nextScope==="factory"?"FACTORY":nextScope==="machine"?"MACHINE":"WORKSHOP",resource_code:code,calendar_type:"WORK",shift_template_id:Number(template),inherit_parent:$("#p0CalInherit").value==="1",weekdays:pickedDays,effective_from:$("#p0CalEffective").value,reason:"系统设置-统一资源日历",status:$("#p0CalActive").value==="1"?"ACTIVE":"INACTIVE"})});
      await loadResourceCalendars();
      const fanout=result?.machine_calendar_rows?`，展开 ${result.machine_calendar_rows} 条设备日历`:"";
      toast(`${result?.resource_name||code} 日历已保存（${result?.calendar_days||0} 天${fanout}）`);
    });
    // 名称只用于确认选中了哪个资源，真值由后端按编码解析；切换编码时同步回填。
    const syncName=()=>{const code=$("#p0CalResourceId").value.trim();const workshop=backendWorkshops.find(item=>item.workshop_code===code||item.workshop_name===code);$("#p0CalResourceName").value=workshop?.workshop_name||(code==="XL-FACTORY"?"鑫兰工厂":md.getMachine(code)?.name||"");$("#p0CalId").value=code?`RCAL-${code}`:"按资源编码生成"};
    $("#p0CalResourceId").oninput=syncName;
    const scopeSelect=$("#p0CalScope");
    scopeSelect.onchange=()=>{
      const nextScope=scopeSelect.value;
      $("#p0CalResourceList").innerHTML=resourceOptionsHtml(nextScope);
      $("#p0CalResourceId").placeholder=resourcePlaceholder[nextScope];
      if(!scopeResources[nextScope].some(([value])=>value===$("#p0CalResourceId").value.trim())){
        $("#p0CalResourceId").value="";
        $("#p0CalResourceName").value="";
        $("#p0CalId").value="按资源编码生成";
      }
    };
  }
  function showCheck(id,issues,okText){const node=$(id);node.className=`p0-check-result show ${issues.length?'error':''}`;node.innerHTML=issues.length?`<b>发现 ${issues.length} 项问题：</b><br>${issues.map(escapeHtml).join("<br>")}`:`<b>检查通过：</b>${escapeHtml(okText)}`;}
  async function removeCapacity(row){
    if(row?.backendId){
      await api(`/api/v1/xinlan/process-routes/products/${row.productId}/resource-mappings/${row.backendId}`,{method:"DELETE"});
      await loadBackendCapacity(false);
      toast("产能映射已停用并回写 PG");
      return;
    }
    if(row?.mappingIds?.length){
      if(!confirm(`停用「${row.category||row.product} × ${row.process} × ${row.machineId}」背后 ${row.mappingIds.length} 条映射？`))return;
      for(let i=0;i<row.mappingIds.length;i+=1){
        await api(`/api/v1/xinlan/process-routes/products/${row.productIds[i]}/resource-mappings/${row.mappingIds[i]}`,{method:"DELETE"});
      }
      await loadBackendCapacity(false);
      toast(`已停用 ${row.mappingIds.length} 条产能映射`);
      return;
    }
    md.removeCapacityRow(row?.id);
    markChanged("产能矩阵");
  }
  let calendarBound=false;
  function bind(){
    const addCapacity=$("#p0AddCapacity"),addShift=$("#p0AddShift"),addCalendar=$("#p0AddCalendar"),syncCalendar=$("#p0SyncCalendar"),capacityCheck=$("#p0CapacityCheck");
    if($("#p0DyeCapacityPrev"))$("#p0DyeCapacityPrev").onclick=()=>{if(dyeCapacity.page>1)loadDyeCapacity(dyeCapacity.page-1);};
    if($("#p0DyeCapacityNext"))$("#p0DyeCapacityNext").onclick=()=>{if(dyeCapacity.hasMore)loadDyeCapacity(dyeCapacity.page+1);};
    if($("#p0DyeCapacityBody"))$("#p0DyeCapacityBody").onclick=event=>{
      const button=event.target.closest("[data-dye-speed-save]");
      if(button)saveDyeSpeed(button);
    };
    if($("#p0WeavingCapacityPrev"))$("#p0WeavingCapacityPrev").onclick=()=>{if(weavingCapacity.page>1)loadWeavingCapacity(weavingCapacity.page-1);};
    if($("#p0WeavingCapacityNext"))$("#p0WeavingCapacityNext").onclick=()=>{if(weavingCapacity.hasMore)loadWeavingCapacity(weavingCapacity.page+1);};
    if($("#p0WeavingCapacityBody"))$("#p0WeavingCapacityBody").onclick=event=>{
      const button=event.target.closest("[data-weaving-speed-save]");
      if(button)saveWeavingSpeed(button);
    };
    if($("#p0WorkshopEfficiencyBody"))$("#p0WorkshopEfficiencyBody").onclick=event=>{
      const button=event.target.closest("[data-workshop-efficiency-save]");
      if(button)saveWorkshopEfficiency(button);
    };
    if(addCapacity)addCapacity.onclick=()=>{
      if(backendCapacityReady){
        document.querySelector('[data-app-module="process-data"]')?.click();
        toast("请在工艺数据中选择产品，维护设备能力映射");
        return;
      }
      capacityForm(null);
    };
    if(capacityCheck)capacityCheck.onclick=()=>showCheck("#p0CapacityCheckResult",capacityIssues(),`当前${md.state.capacityMatrix.length}条产能记录已覆盖生效工艺。`);
    if(addShift)addShift.onclick=()=>shiftForm(null);
    // 资源日历直接在本页维护：保存后后端按车间展开到设备，排产读取的仍是逐日设备日历行。
    if(addCalendar)addCalendar.onclick=()=>calendarForm(null);
    if(syncCalendar)syncCalendar.onclick=async()=>{
      syncCalendar.disabled=true;
      try{
        const result=await shiftApi("/xinlan/workshop-calendars/sync",{method:"POST"});
        if(!await loadResourceCalendars())throw new Error("同步已执行，但刷新日历失败，请重新读取核对");
        showCheck("#p0CalendarCheck",calendarIssues(),`已展开${result.workshop_calendar_count}条车间日历，更新${result.machine_calendar_count}条设备日历。`);
        window.dispatchEvent(new CustomEvent("xinlan:calendar-synced",{detail:result}));toast("车间日历已同步至设备排产日历");
      }catch(error){toast(`日历同步失败：${error.message}`,"error");}finally{syncCalendar.disabled=false;}
    };
    if(calendarBound)return;
    calendarBound=true;
    root.addEventListener("click",e=>{
      const editCap=e.target.closest('[data-capacity-edit]'),deleteCap=e.target.closest('[data-capacity-delete]'),editShift=e.target.closest('[data-shift-edit]'),deleteShift=e.target.closest('[data-shift-delete]'),editCal=e.target.closest('[data-calendar-edit]'),deleteCal=e.target.closest('[data-calendar-delete]');
      if(editCap)capacityForm(md.state.capacityMatrix.find(x=>x.id===editCap.dataset.capacityEdit));
      if(deleteCap&&confirm(`确认停用产能记录 ${deleteCap.dataset.capacityDelete}？`)){
        const row=md.state.capacityMatrix.find(x=>x.id===deleteCap.dataset.capacityDelete);
        removeCapacity(row).catch(err=>toast(err.message||"停用失败","error"));
      }
      if(editShift)shiftForm(md.state.shiftTemplates.find(x=>String(x.id)===String(editShift.dataset.shiftEdit)));
      if(deleteShift&&confirm(`确认删除班次模板 ${deleteShift.dataset.shiftDelete}？`)){
        if(md.state.resourceCalendars.some(x=>String(x.shiftTemplateId)===String(deleteShift.dataset.shiftDelete))){toast("该班次模板仍被资源日历引用，不能删除","error");}
        else shiftApi(`/xinlan/shift-templates/${deleteShift.dataset.shiftDelete}`,{method:"DELETE"}).then(loadShiftTemplates).then(()=>toast("班次模板已删除")).catch(error=>toast(`删除失败：${error.message}`,"error"));
      }
      if(editCal){
        const row=backendCalendars.find(x=>x.key===editCal.dataset.calendarEdit);
        if(row)calendarForm(row);
        else toast("资源日历需要连接后端服务维护","error");
      }
      if(deleteCal){
        const row=backendCalendars.find(x=>x.key===deleteCal.dataset.calendarDelete);
        if(!row){toast("资源日历需要连接后端服务维护","error");return}
        const label=`${scopeName[row.scope]||row.scope}「${calendarResourceName(row)}」`;
        if(!confirm(`确认删除${label}的${calendarTypeLabel[row.calendarType]||row.calendarType}？\n将删除该资源已配置的全部日期，并按车间重新展开设备日历。`))return;
        const scopeCode=row.scope==="work_center"?"WORK_CENTER":row.scope.toUpperCase();
        shiftApi(`/xinlan/workshop-calendars/definition?resource_type=${encodeURIComponent(scopeCode)}&resource_code=${encodeURIComponent(row.resourceCode)}&calendar_type=${encodeURIComponent(row.calendarType)}`,{method:"DELETE"})
          .then(async result=>{await loadResourceCalendars();toast(`已删除 ${result?.deleted||0} 条日历${result?.machine_calendar_rows?`，重建 ${result.machine_calendar_rows} 条设备展开行`:""}`);})
          .catch(error=>toast(`删除失败：${error.message}`,"error"));
      }
    });
    // 车间日历页改完班次模板后切回来要看到最新结果；面板是模板克隆出来的，只能挂标记做幂等。
    window.addEventListener("xinlan:module-changed",event=>{if(event.detail?.name==="system-settings"){renderAll();bind();loadShiftTemplates();loadWorkshops();loadResourceCalendars();}});
    root.addEventListener("click",event=>{
      if(event.target.closest('.setting-nav-item[data-panel="shiftcalendar"]')){loadShiftTemplates();loadWorkshops();loadResourceCalendars();}
      if(event.target.closest('.setting-nav-item[data-panel="capacity"]')){refreshBackendCapacity(true);loadDyeCapacity(1);loadWeavingCapacity(1);loadWorkshopEfficiency();}
    });
    window.addEventListener("focus",()=>refreshBackendCapacity());
    document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible")refreshBackendCapacity();});
    $("#saveBtn")?.addEventListener("click",()=>persist(),true);
  }
  load();renderAll();bind();
  // 基础资料和产能矩阵只在真正进入设置或排产页面时读取。
  window.addEventListener("xinlan:module-changed",event=>{
    const name=event.detail?.name;
    if(name==="system-settings"||name==="plan"){
      loadShiftTemplates();loadWorkshops();loadResourceCalendars();loadBackendCapacity();
      if(name==="system-settings"){loadDyeCapacity(1);loadWeavingCapacity(1);loadWorkshopEfficiency();}
    }
  });
  window.XinlanP0Foundation={render:renderAll,validate:()=>({process:processIssues(),capacity:capacityIssues(),calendar:calendarIssues()}),persist};
})();
