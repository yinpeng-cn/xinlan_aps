(function(){
  "use strict";

  const host=window.XinlanModuleRegistry?.getHost("process-data");
  const root=host?.shadowRoot;
  if(!root)return;

  const state={
    tab:"routes",
    routes:[],
    operations:[],
    precedence:[],
    mappings:[],
    routeId:"",
    productId:"",
  };
  const $=id=>root.getElementById(id);
  const esc=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const formatBusinessRouteVersion=(value,fallback=1)=>{
    const raw=String(value??"").trim();
    return /^OD-[0-9a-f]{16,}$/i.test(raw)?`V${fallback||1}`:(raw||`V${fallback||1}`);
  };
  function isDemoData(row){
    return [row.source_system,row.source].some(value=>/^(MOCK|TEST|DEMO)$/i.test(String(value||"").trim()))||
      [row.route_code,row.operation_code,row.product_code,row.resource_code,row.predecessor_operation_code,row.successor_operation_code]
        .some(value=>/^(MOCK|TEST|DEMO)[-_]/i.test(String(value||"").trim()));
  }

  // 静态 HTML 页面没有复用 Vue 的请求拦截器，因此这里补充登录令牌。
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

  function notify(message,type="success"){
    const notice=$("processNotice");
    if(notice){
      notice.className=`notice ${type}`;
      notice.textContent=message;
    }
  }

  function routeOptions(){
    return state.routes.map(route=>`<option value="${route.id}" ${String(route.id)===String(state.routeId)?"selected":""}>${esc(route.route_code)} · ${esc(formatBusinessRouteVersion(route.route_version,route.version))}</option>`).join("");
  }

  function operationOptions(selected){
    return state.operations.map(row=>`<option value="${row.id}" ${String(row.id)===String(selected)?"selected":""}>${esc(row.operation_code)} · ${esc(row.operation_name)}</option>`).join("");
  }

  function productOptions(){
    const ids=[...new Set(state.routes.map(route=>route.product_id).filter(Boolean))];
    return ids.map(id=>{
      const route=state.routes.find(row=>row.product_id===id);
      const code=route?.product_code;
      const name=route?.product_name;
      const label=code?(name&&name!==code?`${code} · ${name}`:code):`产品 ID ${id}`;
      return `<option value="${id}" ${String(id)===String(state.productId)?"selected":""}>${esc(label)}</option>`;
    }).join("");
  }

  async function loadBaseData(){
    const [routes,operations]=await Promise.all([
      api("/api/v1/xinlan/process-routes?status=ACTIVE"),
      api("/api/v1/xinlan/operation-dictionary?status=ACTIVE")
    ]);
    state.routes=(routes||[]).filter(row=>!isDemoData(row));
    state.operations=(operations||[]).filter(row=>!isDemoData(row));
    if(!state.routes.some(row=>String(row.id)===String(state.routeId)))state.routeId=state.routes[0]?.id||"";
    if(!state.routes.some(row=>String(row.product_id)===String(state.productId)))state.productId=state.routes[0]?.product_id||"";
  }

  async function loadPrecedence(){
    if(!state.routeId){state.precedence=[];return;}
    state.precedence=(await api(`/api/v1/xinlan/process-routes/${state.routeId}/precedence`)).filter(row=>!isDemoData(row));
  }

  async function loadMappings(){
    if(!state.productId){state.mappings=[];return;}
    state.mappings=(await api(`/api/v1/xinlan/process-routes/products/${state.productId}/resource-mappings`)).filter(row=>!isDemoData(row));
  }

  function panelShell(title,toolbar,body){
    return `<section class="panel process-admin-panel"><div class="detail-title">${title}</div>${toolbar}${body}</section>`;
  }

  function renderOperations(){
    const query=($("processAdminOperationSearch")?.value||"").toLowerCase();
    const rows=state.operations.filter(row=>!query||`${row.operation_code} ${row.operation_name} ${row.operation_category||""}`.toLowerCase().includes(query));
    const body=rows.map(row=>`<tr>
      <td><b class="code">${esc(row.operation_code)}</b></td>
      <td>${esc(row.operation_name)}</td>
      <td>${esc(row.operation_category||"—")}</td>
      <td>${esc(row.description||"—")}</td>
      <td><span class="tag ${row.status==="ACTIVE"?"active":"inactive"}">${row.status==="ACTIVE"?"启用":"停用"}</span></td>
      <td><button class="process-admin-action" data-operation-edit="${row.id}">编辑</button><button class="process-admin-action danger" data-operation-delete="${row.id}">停用</button></td>
    </tr>`).join("")||`<tr><td colspan="6" class="process-admin-empty">暂无工艺字典</td></tr>`;
    $("processAdminContent").innerHTML=panelShell("工艺字典",`
      <div class="process-admin-toolbar"><input id="processAdminOperationSearch" placeholder="搜索工序编码或名称" value="${esc($("processAdminOperationSearch")?.value||"")}"><span class="spacer"></span><button class="btn" id="processAdminOperationRefresh">刷新</button><button class="btn primary" id="processAdminOperationAdd">新增工序</button></div>`,
      `<div class="table-wrap"><table class="process-admin-table"><thead><tr><th>工序编码</th><th>工序名称</th><th>类别</th><th>说明</th><th>状态</th><th>操作</th></tr></thead><tbody>${body}</tbody></table></div>`);
    $("processAdminOperationSearch")?.addEventListener("input",renderOperations);
    $("processAdminOperationRefresh")?.addEventListener("click",()=>run(async()=>{state.operations=(await api("/api/v1/xinlan/operation-dictionary?status=ACTIVE")).filter(row=>!isDemoData(row));renderOperations();}));
    $("processAdminOperationAdd")?.addEventListener("click",()=>openOperationForm());
  }

  function renderPrecedence(){
    const route=state.routes.find(row=>String(row.id)===String(state.routeId));
    const body=state.precedence.map(row=>`<tr>
      <td>${esc(row.predecessor_operation_code)} · ${esc(row.predecessor_operation_name)}</td>
      <td>${esc(row.successor_operation_code)} · ${esc(row.successor_operation_name)}</td>
      <td>${row.min_lag_minutes} 分钟</td>
      <td>${row.max_lag_minutes==null?"不限":`${row.max_lag_minutes} 分钟`}</td>
      <td><button class="process-admin-action" data-precedence-edit="${row.id}">编辑</button><button class="process-admin-action danger" data-precedence-delete="${row.id}">删除</button></td>
    </tr>`).join("")||`<tr><td colspan="5" class="process-admin-empty">${state.routeId?"当前路线尚未维护前后置约束。点击“新增关系”，按实际工艺要求填写前置、后置工序及等待时间，保存后显示。":"暂无可选的非模拟路线，请先同步或导入真实工艺路线。"}</td></tr>`;
    $("processAdminContent").innerHTML=panelShell("工序前后置关系",`
      <div class="process-admin-toolbar"><select id="processAdminRouteSelect">${routeOptions()}</select><span class="spacer"></span><button class="btn" id="processAdminPrecedenceRefresh">刷新</button><button class="btn primary" id="processAdminPrecedenceAdd">新增关系</button></div>
      <div class="process-admin-note">当前路线：${route?`${esc(route.route_code)} · ${esc(formatBusinessRouteVersion(route.route_version,route.version))}`:"未选择"}。前置工序完成后，排程必须满足这里的等待时间约束。</div>`,
      `<div class="table-wrap"><table class="process-admin-table"><thead><tr><th>前置工序</th><th>后置工序</th><th>最小等待</th><th>最大等待</th><th>操作</th></tr></thead><tbody>${body}</tbody></table></div>`);
    $("processAdminRouteSelect")?.addEventListener("change",event=>run(async()=>{state.routeId=event.target.value;await loadPrecedence();renderPrecedence();}));
    $("processAdminPrecedenceRefresh")?.addEventListener("click",()=>run(async()=>{await loadPrecedence();renderPrecedence();}));
    $("processAdminPrecedenceAdd").disabled=!state.routeId;
    $("processAdminPrecedenceAdd")?.addEventListener("click",()=>openPrecedenceForm());
  }

  function renderMappings(){
    const machineStatusLabel=status=>({AVAILABLE:"可用",RUNNING:"运行中",FAULT:"故障",MAINTENANCE:"保养",STOPPED:"停机"}[String(status||"").toUpperCase()]||status||"未维护");
    const body=state.mappings.map(row=>`<tr>
      <td>${esc(row.operation_code)} · ${esc(row.operation_name)}</td>
      <td><b>${esc(row.resource_code)}</b><div class="sub">${esc(row.machine_name||row.resource_type)}${row.workshop_name?` · ${esc(row.workshop_name)}`:""}</div></td>
      <td>${esc(row.mapping_type)}</td>
      <td>${Number(row.efficiency_factor||0).toFixed(2)}</td>
      <td>${row.min_batch_qty??"—"} / ${row.max_batch_qty??"—"}</td>
      <td><span class="tag ${row.status==="ACTIVE"?"active":"inactive"}">${row.status==="ACTIVE"?"启用":"停用"}</span></td>
      <td><span class="tag ${row.resource_type!=="MACHINE"?"inactive":row.machine_status==="AVAILABLE"||row.machine_status==="RUNNING"?"active":"inactive"}">${row.resource_type!=="MACHINE"?"不适用":row.machine_exists?esc(machineStatusLabel(row.machine_status)):"设备台账不存在"}</span></td>
      <td><button class="process-admin-action" data-mapping-edit="${row.id}">编辑</button><button class="process-admin-action danger" data-mapping-delete="${row.id}">停用</button></td>
    </tr>`).join("")||`<tr><td colspan="8" class="process-admin-empty">当前产品暂无设备能力映射</td></tr>`;
    $("processAdminContent").innerHTML=panelShell("产品设备能力映射",`
      <div class="process-admin-toolbar"><select id="processAdminProductSelect">${productOptions()}</select><span class="spacer"></span><button class="btn" id="processAdminMappingRefresh">刷新</button><button class="btn primary" id="processAdminMappingAdd">新增映射</button></div>
      <div class="process-admin-note">设备能力映射用于排程筛选候选设备；只有匹配工序、产品和资源编码的设备才能进入后续排产计算。</div>`,
      `<div class="table-wrap"><table class="process-admin-table"><thead><tr><th>工序</th><th>设备资源</th><th>映射类型</th><th>效率系数</th><th>批量范围</th><th>映射状态</th><th>设备实时状态</th><th>操作</th></tr></thead><tbody>${body}</tbody></table></div>`);
    $("processAdminProductSelect")?.addEventListener("change",event=>run(async()=>{state.productId=event.target.value;await loadMappings();renderMappings();}));
    $("processAdminMappingRefresh")?.addEventListener("click",()=>run(async()=>{await loadMappings();renderMappings();}));
    $("processAdminMappingAdd").disabled=!state.productId;
    $("processAdminMappingAdd")?.addEventListener("click",()=>openMappingForm());
  }

  function render(){
    const originalBody=root.querySelector(".process-body");
    if(originalBody)originalBody.hidden=state.tab!=="routes";
    root.querySelectorAll(".process-admin-tab").forEach(tab=>tab.classList.toggle("active",tab.dataset.adminTab===state.tab));
    const content=$("processAdminContent");
    if(!content)return;
    content.hidden=state.tab==="routes";
    if(state.tab==="operations")renderOperations();
    if(state.tab==="precedence")renderPrecedence();
    if(state.tab==="mapping")renderMappings();
  }

  function openModal(title,fields,submit){
    const mask=$("processAdminModal");
    $("processAdminModalTitle").textContent=title;
    $("processAdminModalBody").innerHTML=fields.map(field=>`<label for="${field.id}">${field.label}</label>${field.html||`<input id="${field.id}" type="${field.type||"text"}" value="${esc(field.value??"")}" ${field.required?"required":""}>`}`).join("");
    mask.classList.add("open");
    $("processAdminModalCancel").onclick=()=>mask.classList.remove("open");
    $("processAdminModalClose").onclick=()=>mask.classList.remove("open");
    $("processAdminModalForm").onsubmit=async event=>{
      event.preventDefault();
      try{await submit();mask.classList.remove("open");notify("保存成功");await refreshActive();}catch(error){notify(`保存失败：${error.message}`,"warn");}
    };
  }

  function value(id){return $(id)?.value?.trim()||"";}

  function openOperationForm(row=null){
    openModal(row?"编辑工艺字典":"新增工艺字典",[
      {id:"processAdminOperationCode",label:"工序编码",value:row?.operation_code||"",required:true},
      {id:"processAdminOperationName",label:"工序名称",value:row?.operation_name||"",required:true},
      {id:"processAdminOperationCategory",label:"工序类别",value:row?.operation_category||""},
      {id:"processAdminOperationDescription",label:"说明",html:`<textarea id="processAdminOperationDescription">${esc(row?.description||"")}</textarea>`},
      {id:"processAdminOperationStatus",label:"状态",html:`<select id="processAdminOperationStatus"><option value="ACTIVE" ${row?.status!=="INACTIVE"?"selected":""}>启用</option><option value="INACTIVE" ${row?.status==="INACTIVE"?"selected":""}>停用</option></select>`}
    ],async()=>{
      const payload={operation_code:value("processAdminOperationCode"),operation_name:value("processAdminOperationName"),operation_category:value("processAdminOperationCategory")||null,description:value("processAdminOperationDescription")||null,status:value("processAdminOperationStatus")};
      await api(row?`/api/v1/xinlan/operation-dictionary/${row.id}`:"/api/v1/xinlan/operation-dictionary",{method:row?"PUT":"POST",body:JSON.stringify(payload)});
    });
  }

  function openPrecedenceForm(row=null){
    openModal(row?"编辑工序前后置关系":"新增工序前后置关系",[
      {id:"processAdminPredecessor",label:"前置工序",html:`<select id="processAdminPredecessor" required>${operationOptions(row?.predecessor_operation_id)}</select>`},
      {id:"processAdminSuccessor",label:"后置工序",html:`<select id="processAdminSuccessor" required>${operationOptions(row?.successor_operation_id)}</select>`},
      {id:"processAdminMinLag",label:"最小等待(分钟)",type:"number",value:row?.min_lag_minutes??0,required:true},
      {id:"processAdminMaxLag",label:"最大等待(分钟)",type:"number",value:row?.max_lag_minutes??""}
    ],async()=>{
      const max=value("processAdminMaxLag");
      const payload={predecessor_operation_id:Number(value("processAdminPredecessor")),successor_operation_id:Number(value("processAdminSuccessor")),min_lag_minutes:Number(value("processAdminMinLag")||0),max_lag_minutes:max===""?null:Number(max)};
      await api(row?`/api/v1/xinlan/process-routes/${state.routeId}/precedence/${row.id}`:`/api/v1/xinlan/process-routes/${state.routeId}/precedence`,{method:row?"PUT":"POST",body:JSON.stringify(payload)});
    });
  }

  function openMappingForm(row=null){
    openModal(row?"编辑设备能力映射":"新增设备能力映射",[
      {id:"processAdminMappingOperation",label:"工序",html:`<select id="processAdminMappingOperation" required>${operationOptions(row?.operation_id)}</select>`},
      {id:"processAdminMappingResourceType",label:"资源类型",value:row?.resource_type||"MACHINE",required:true},
      {id:"processAdminMappingResourceCode",label:"设备编码",value:row?.resource_code||"",required:true},
      {id:"processAdminMappingType",label:"映射类型",html:`<select id="processAdminMappingType"><option value="PREFERRED" ${row?.mapping_type==="PREFERRED"?"selected":""}>首选</option><option value="ALLOWED" ${row?.mapping_type!=="PREFERRED"?"selected":""}>允许</option></select>`},
      {id:"processAdminMappingEfficiency",label:"效率系数",type:"number",value:row?.efficiency_factor??1,required:true},
      {id:"processAdminMappingMin",label:"最小批量",type:"number",value:row?.min_batch_qty??""},
      {id:"processAdminMappingMax",label:"最大批量",type:"number",value:row?.max_batch_qty??""},
      {id:"processAdminMappingStatus",label:"状态",html:`<select id="processAdminMappingStatus"><option value="ACTIVE" ${row?.status!=="INACTIVE"?"selected":""}>启用</option><option value="INACTIVE" ${row?.status==="INACTIVE"?"selected":""}>停用</option></select>`}
    ],async()=>{
      const min=value("processAdminMappingMin"),max=value("processAdminMappingMax");
      const payload={operation_id:Number(value("processAdminMappingOperation")),resource_type:value("processAdminMappingResourceType"),resource_code:value("processAdminMappingResourceCode"),mapping_type:value("processAdminMappingType"),efficiency_factor:Number(value("processAdminMappingEfficiency")||1),min_batch_qty:min===""?null:Number(min),max_batch_qty:max===""?null:Number(max),status:value("processAdminMappingStatus")};
      await api(row?`/api/v1/xinlan/process-routes/products/${state.productId}/resource-mappings/${row.id}`:`/api/v1/xinlan/process-routes/products/${state.productId}/resource-mappings`,{method:row?"PUT":"POST",body:JSON.stringify(payload)});
    });
  }

  async function refreshActive(){
    await loadBaseData();
    if(state.tab==="precedence")await loadPrecedence();
    if(state.tab==="mapping")await loadMappings();
    render();
  }

  async function run(task){
    try{await task();notify("数据已刷新");}catch(error){notify(`操作失败：${error.message}`,"warn");}
  }

  function bind(){
    root.addEventListener("click",event=>{
      const tab=event.target.closest("[data-admin-tab]");
      if(tab){state.tab=tab.dataset.adminTab;run(async()=>{if(state.tab!=="routes")await loadBaseData();if(state.tab==="precedence")await loadPrecedence();if(state.tab==="mapping")await loadMappings();render();});return;}
      const operationEdit=event.target.closest("[data-operation-edit]");
      if(operationEdit)openOperationForm(state.operations.find(row=>String(row.id)===operationEdit.dataset.operationEdit));
      const operationDelete=event.target.closest("[data-operation-delete]");
      if(operationDelete&&confirm("确认停用这条工艺字典吗？"))run(async()=>{await api(`/api/v1/xinlan/operation-dictionary/${operationDelete.dataset.operationDelete}`,{method:"DELETE"});await refreshActive();});
      const precedenceEdit=event.target.closest("[data-precedence-edit]");
      if(precedenceEdit)openPrecedenceForm(state.precedence.find(row=>String(row.id)===precedenceEdit.dataset.precedenceEdit));
      const precedenceDelete=event.target.closest("[data-precedence-delete]");
      if(precedenceDelete&&confirm("确认删除这条工序前后置关系吗？"))run(async()=>{await api(`/api/v1/xinlan/process-routes/${state.routeId}/precedence/${precedenceDelete.dataset.precedenceDelete}`,{method:"DELETE"});await refreshActive();});
      const mappingEdit=event.target.closest("[data-mapping-edit]");
      if(mappingEdit)openMappingForm(state.mappings.find(row=>String(row.id)===mappingEdit.dataset.mappingEdit));
      const mappingDelete=event.target.closest("[data-mapping-delete]");
      if(mappingDelete&&confirm("确认停用这条设备能力映射吗？"))run(async()=>{await api(`/api/v1/xinlan/process-routes/products/${state.productId}/resource-mappings/${mappingDelete.dataset.mappingDelete}`,{method:"DELETE"});await refreshActive();});
    });
  }

  function mount(){
    const page=root.querySelector(".process-page"),head=root.querySelector(".process-head");
    if(!page||!head||$("processAdminNav"))return;
    head.insertAdjacentHTML("afterend",`<nav class="process-admin-nav" id="processAdminNav" aria-label="工艺数据管理页签">
      <button class="process-admin-tab active" data-admin-tab="routes" type="button">工艺路线</button>
      <button class="process-admin-tab" data-admin-tab="operations" type="button">工艺字典</button>
      <button class="process-admin-tab" data-admin-tab="precedence" type="button">工序约束</button>
      <button class="process-admin-tab" data-admin-tab="mapping" type="button">设备能力</button>
    </nav>
    <section class="process-admin-panel" id="processAdminContent" hidden></section>
    <div class="process-admin-modal" id="processAdminModal"><section class="process-admin-dialog"><header class="process-admin-dialog-head"><h3 id="processAdminModalTitle"></h3><button class="process-admin-dialog-close" id="processAdminModalClose" type="button">×</button></header><form class="process-admin-form" id="processAdminModalForm"><div id="processAdminModalBody" class="process-admin-modal-body"></div><footer class="process-admin-dialog-foot"><button class="btn" id="processAdminModalCancel" type="button">取消</button><button class="btn primary" type="submit">保存</button></footer></form></section></div>`);
    bind();
    render();
  }

  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",mount,{once:true});else mount();
})();
