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
  let backendCapacityReady=false,capacityRefreshAt=0;
  // Node-RED 迁移在另一个标签页执行；页面常驻时不会自己重取，切回本页或重新打开
  // 产能矩阵面板时按需刷新，否则显示的仍是页面加载那一刻的实绩产能。
  function refreshBackendCapacity(force=false){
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
    try{
      const rows=await api("/api/v1/xinlan/process-routes/capacity-matrix");
      const machines=[...new Map((rows||[]).filter(row=>row.machine_code).map(row=>[String(row.machine_code),{
        id:String(row.machine_code),
        name:row.machine_name||row.machine_code,
        workshop:row.workshop_name||"",
        type:row.machine_type||"",
        capacity:Number(row.batch_capacity||0),
        capacityUnit:row.capacity_unit||"",
        status:row.machine_status||"UNKNOWN",
        priority:Number(row.priority_no||0),
        sourceSystem:row.machine_source_system||"PG"
      }])).values()];
      md.registerMachines(machines);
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
  function capacityIssues(){
    const issues=[];md.state.capacityMatrix.forEach(row=>{if(!md.getMachine(row.machineId))issues.push(`${row.id}设备${row.machineId}不存在`);if(row.effectiveCapacity<=0)issues.push(`${row.id}有效产能缺失（实际产能和标准产能均未维护）`);if(row.maxBatchQty>0&&row.minRunQty>row.maxBatchQty)issues.push(`${row.id}最小连续量（米/批）不能大于单批上限`);if(row.efficiency<=0||row.efficiency>120)issues.push(`${row.id}效率系数超出合理范围`);});
    const routePairs=new Set(md.state.processRoutes.flatMap(route=>route.steps.map(step=>({product:String(route.product||""),process:String(step.process||"")}))));routePairs.forEach(pair=>{if(!md.state.capacityMatrix.some(row=>row.active&&row.process===pair.process&&(row.product===pair.product||row.productCodes?.includes(pair.product))))issues.push(`${pair.product}/${pair.process}没有产能记录`);});return issues;
  }
  function calendarIssues(){
    const issues=[];md.state.resourceCalendars.forEach(row=>{if(!md.state.shiftTemplates.some(t=>String(t.id)===String(row.shiftTemplateId)))issues.push(`${row.id}引用不存在的班次模板`);if(row.scope==="machine"&&!md.getMachine(row.resourceId))issues.push(`${row.id}设备${row.resourceId}不存在`);});return issues;
  }
  function renderCapacity(){
    const rows=md.state.capacityMatrix.filter(row=>String(row.category||"").trim()),avg=rows.length?Math.round(rows.reduce((n,x)=>n+x.efficiency,0)/rows.length):0;
    $("#capacityMatrixBadge").textContent=rows.length;$("#p0CapacityRows").textContent=rows.length;$("#p0CapacityMachines").textContent=new Set(rows.map(x=>x.machineId)).size;$("#p0CapacityProducts").textContent=new Set(rows.map(x=>String(x.category||"").trim()).filter(Boolean)).size;$("#p0CapacityEfficiency").textContent=`${avg}%`;
    $("#p0CapacityBody").innerHTML=capacityPagerFor().slice(rows).map(row=>{
      const machine=md.getMachine(row.machineId);
      const standard=Number(row.standardCapacity||0),actual=row.actualCapacity==null?null:Number(row.actualCapacity),efficiency=Number(row.efficiency||0),minRun=Number(row.minRunQty||0);
      const effective=Number(row.effectiveCapacity||0);
      const unit=escapeHtml(row.unit||"米/日");
      const effectiveSource=row.effectiveCapacitySource==="standard_fallback"?"标准产能回退":row.effectiveCapacitySource==="actual"?"实际产能":"未维护";
      return `<tr><td title="${escapeHtml(row.category?`覆盖 ${row.coverage||1} 个产品`:'产品分类未维护；未使用产品编码代替')}"><b>${escapeHtml(row.category||"")}</b></td><td>${escapeHtml(row.process)}</td><td><span class="p0-code">${escapeHtml(row.machineId)}</span><div class="p0-sub">${escapeHtml(machine?.name||row.machineName||"设备缺失")}</div></td><td>${standard.toLocaleString()} ${unit}</td><td>${actual==null?"—":`${actual.toLocaleString()} ${unit}`}</td><td>${efficiency}%</td><td><b>${effective>0?effective.toLocaleString():"—"}</b>${effective>0?` ${unit}`:""}<div class="p0-sub">${effectiveSource}</div></td><td>${minRun>0?`${minRun.toLocaleString()} 米/批`:"—"}</td><td>${escapeHtml(row.source||"—")}</td><td><span class="p0-action" data-capacity-edit="${row.id}">编辑</span><span class="p0-action danger" data-capacity-delete="${row.id}">删除</span></td></tr>`;
    }).join("")||'<tr><td colspan="10" class="empty-cell">暂无产能记录</td></tr>';
  }
  const scopeName={factory:"工厂",workshop:"车间",workCenter:"工作中心",machine:"设备"},weekName=["日","一","二","三","四","五","六"];
  // 排产判设备时窗只读 xinlan_resource_calendar 里 resource_type=MACHINE 的行；车间级日历保存时按
  // WSFAN:<车间行id> 展开到所属每台设备。本表把库里的真值按「车间 → 所属设备」聚合成只读台账。
  const calendarTypeLabel={WORK:"工作日历",MAINTENANCE:"保养日历",STOP:"停产日历",HOLIDAY:"节假日"};
  const calendarTypeOrder=["WORK","MAINTENANCE","STOP","HOLIDAY"];
  let backendCalendars=[],backendCalendarReady=false,calendarPager=null;
  const beijingDay=value=>{const date=new Date(value);return Number.isNaN(date.getTime())?null:new Date(date.getTime()+8*36e5)};
  const dayKey=date=>`${date.getUTCFullYear()}-${String(date.getUTCMonth()+1).padStart(2,"0")}-${String(date.getUTCDate()).padStart(2,"0")}`;
  const dayText=key=>key?key.replaceAll("-","/"):"—";
  function weekdaySummary(days){
    const list=[...days].sort((a,b)=>a-b);
    if(!list.length)return "";
    if(list.length===7)return "每日";
    const contiguous=list.every((value,index)=>index===0||value===list[index-1]+1);
    return contiguous&&list.length>1?`周${weekName[list[0]]}~周${weekName[list[list.length-1]]}`:list.map(value=>`周${weekName[value]}`).join("、");
  }
  function aggregateCalendars(rows){
    const groups=new Map();
    (rows||[]).forEach(row=>{
      const calendarType=String(row.calendar_type||"").toUpperCase();
      // AVAILABLE / OCCUPIED 是排产运行时的设备预占记录，不是工作日历配置，不进继承台账。
      if(!calendarTypeLabel[calendarType])return;
      const fanout=String(row.source_system||"").toUpperCase()==="WORKSHOP_FANOUT";
      const signature=[row.resource_type,row.resource_code,calendarType,row.shift_template_id||"",row.shift_name||"",fanout?"F":"O"].join("|");
      let group=groups.get(signature);
      if(!group){
        group={scope:String(row.resource_type||"").toLowerCase(),resourceCode:String(row.resource_code||""),workshopName:String(row.workshop_name||row.resource_code||""),calendarType,shiftTemplateId:row.shift_template_id,shiftName:row.shift_name||"",fanout,days:new Set(),weekdays:new Set(),from:"",to:""};
        groups.set(signature,group);
      }
      const day=beijingDay(row.start_at);
      if(!day)return;
      const key=dayKey(day);
      group.days.add(key);
      group.weekdays.add(day.getUTCDay());
      if(!group.from||key<group.from)group.from=key;
      if(!group.to||key>group.to)group.to=key;
    });
    return [...groups.values()].sort((a,b)=>{
      const byWorkshop=a.workshopName.localeCompare(b.workshopName,"zh");
      if(byWorkshop)return byWorkshop;
      if(a.scope!==b.scope)return a.scope==="workshop"?-1:1;
      return a.resourceCode.localeCompare(b.resourceCode)||calendarTypeOrder.indexOf(a.calendarType)-calendarTypeOrder.indexOf(b.calendarType);
    });
  }
  function calendarPagerFor(){
    if(!calendarPager)calendarPager=window.XinlanPager?.create({after:()=>$("#p0CalendarBody")?.closest(".table-wrap"),unit:"条",pageSize:20,onChange:()=>renderCalendar()})||{slice:rows=>rows,reset(){}};
    return calendarPager;
  }
  function calendarLedgerRow(row){
    const isWorkshop=row.scope==="workshop";
    const template=md.state.shiftTemplates.find(item=>String(item.id)===String(row.shiftTemplateId));
    const resourceName=isWorkshop?row.workshopName:(md.getMachine(row.resourceCode)?.name||row.resourceCode);
    const period=row.from?(row.from===row.to?dayText(row.from):`${dayText(row.from)}<div class="p0-sub">~ ${dayText(row.to)}</div>`):"—";
    const workingDays=row.days.size?`${weekdaySummary(row.weekdays)}<div class="p0-sub">共 ${row.days.size} 天</div>`:"—";
    const inherit=isWorkshop||!row.fanout?"独立日历":`继承 ${escapeHtml(row.workshopName)}`;
    return `<tr><td>${scopeName[row.scope]||row.scope}<div class="p0-sub">${calendarTypeLabel[row.calendarType]||row.calendarType}</div></td><td${isWorkshop?"":' style="padding-left:22px"'}>${isWorkshop?"":'<span class="p0-sub">└ </span>'}<span class="p0-code">${escapeHtml(resourceName)}</span><div class="p0-sub">${escapeHtml(row.resourceCode)}</div></td><td>${escapeHtml(template?.name||row.shiftName||"—")}</td><td>${workingDays}</td><td>${period}</td><td>${inherit}</td><td><span class="p0-action" data-calendar-goto="${escapeHtml(row.resourceCode)}">去车间日历维护</span></td></tr>`;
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
      const rows=await shiftApi("/xinlan/workshop-calendars");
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
  function gotoWorkshopCalendar(){
    const item=document.querySelector('.sidebar .menu-item[data-app-module="workshop-calendar"]');
    if(item){item.click();return}
    window.XinlanModuleRegistry?.show?.("workshop-calendar");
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
    row=row||{id:nextId("RCAL",md.state.resourceCalendars),scope:"machine",resourceId:"",resourceName:"",shiftTemplateId:md.state.shiftTemplates[0]?.id||"",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:today(),active:true};
    const scopeOptions=[["factory","工厂"],["workshop","车间"],["workCenter","工作中心"],["machine","设备"]].map(x=>`<option value="${x[0]}" ${row.scope===x[0]?'selected':''}>${x[1]}</option>`).join("");const shifts=md.state.shiftTemplates.map(x=>`<option value="${x.id}" ${String(x.id)===String(row.shiftTemplateId)?'selected':''}>${escapeHtml(x.name)}</option>`).join("");const weekdays=[0,1,2,3,4,5,6].map((d,i)=>`<label><input type="checkbox" data-weekday="${d}" ${row.weekdays.includes(d)?'checked':''}>周${'日一二三四五六'[i]}</label>`).join("");
    openModal("维护资源日历",`<div class="p0-form-grid"><div class="p0-form-label">日历编号</div><div class="p0-form-control"><input id="p0CalId" value="${row.id}" readonly></div><div class="p0-form-label">生效日期</div><div class="p0-form-control"><input id="p0CalEffective" type="date" value="${row.effectiveFrom}"></div><div class="p0-form-label">日历层级</div><div class="p0-form-control"><select id="p0CalScope">${scopeOptions}</select></div><div class="p0-form-label">班次模板</div><div class="p0-form-control"><select id="p0CalShift">${shifts}</select></div><div class="p0-form-label">资源编码</div><div class="p0-form-control"><input id="p0CalResourceId" value="${escapeHtml(row.resourceId)}"></div><div class="p0-form-label">资源名称</div><div class="p0-form-control"><input id="p0CalResourceName" value="${escapeHtml(row.resourceName||row.resourceId)}"></div><div class="p0-form-label">生产日</div><div class="p0-form-control full"><div class="p0-weekdays">${weekdays}</div></div><div class="p0-form-label">继承规则</div><div class="p0-form-control"><select id="p0CalInherit"><option value="1" ${row.inherit?'selected':''}>继承上级例外</option><option value="0" ${!row.inherit?'selected':''}>独立日历</option></select></div><div class="p0-form-label">状态</div><div class="p0-form-control"><select id="p0CalActive"><option value="1" ${row.active?'selected':''}>启用</option><option value="0" ${!row.active?'selected':''}>停用</option></select></div></div>`,()=>{const next={id:$("#p0CalId").value,scope:$("#p0CalScope").value,resourceId:$("#p0CalResourceId").value.trim(),resourceName:$("#p0CalResourceName").value.trim(),shiftTemplateId:$("#p0CalShift").value,weekdays:$$('[data-weekday]',$("#p0ModalBody")).filter(x=>x.checked).map(x=>Number(x.dataset.weekday)),inherit:$("#p0CalInherit").value==="1",effectiveFrom:$("#p0CalEffective").value,active:$("#p0CalActive").value==="1"};if(!next.resourceId)throw new Error("请填写资源编码");if(!next.weekdays.length)throw new Error("至少选择一个生产日");md.upsertResourceCalendar(next);markChanged("资源日历");});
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
    // 资源日历的真值在车间日历页维护（保存后按车间展开到设备），本页只做只读台账。
    if(addCalendar)addCalendar.onclick=()=>gotoWorkshopCalendar();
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
      const editCap=e.target.closest('[data-capacity-edit]'),deleteCap=e.target.closest('[data-capacity-delete]'),editShift=e.target.closest('[data-shift-edit]'),deleteShift=e.target.closest('[data-shift-delete]'),editCal=e.target.closest('[data-calendar-edit]'),deleteCal=e.target.closest('[data-calendar-delete]'),gotoCal=e.target.closest('[data-calendar-goto]');
      if(gotoCal)gotoWorkshopCalendar();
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
      if(editCal)calendarForm(md.state.resourceCalendars.find(x=>x.id===editCal.dataset.calendarEdit));
      if(deleteCal&&confirm(`确认删除资源日历 ${deleteCal.dataset.calendarDelete}？`)){md.removeResourceCalendar(deleteCal.dataset.calendarDelete);markChanged("资源日历");}
    });
    // 车间日历页改完班次模板后切回来要看到最新结果；面板是模板克隆出来的，只能挂标记做幂等。
    window.addEventListener("xinlan:module-changed",event=>{if(event.detail?.name==="system-settings"){renderAll();bind();loadShiftTemplates();loadResourceCalendars();}});
    root.addEventListener("click",event=>{
      if(event.target.closest('.setting-nav-item[data-panel="shiftcalendar"]')){loadShiftTemplates();loadResourceCalendars();}
      if(event.target.closest('.setting-nav-item[data-panel="capacity"]'))refreshBackendCapacity(true);
    });
    window.addEventListener("focus",()=>refreshBackendCapacity());
    document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible")refreshBackendCapacity();});
    $("#saveBtn")?.addEventListener("click",()=>persist(),true);
  }
  load();renderAll();bind();loadShiftTemplates();loadResourceCalendars();loadBackendCapacity();
  window.XinlanP0Foundation={render:renderAll,validate:()=>({process:processIssues(),capacity:capacityIssues(),calendar:calendarIssues()}),persist};
})();
