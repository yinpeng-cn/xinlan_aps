(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("customer-master"),root=host?.shadowRoot;
  if(!root)return;
  const $=id=>root.getElementById(id),clone=v=>JSON.parse(JSON.stringify(v));
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  const KEY="xinlan_aps_customer_master_v1";
  function load(){
    return [];
  }
  let customers=load(),dialogSave=null,editingCustomer=null;
  const pager=window.XinlanPager?.create({after:()=>$("customerBody").closest(".table-wrap"),counter:()=>$("customerCount"),unit:"家",onChange:()=>render()})||{slice:value=>value,reset(){}};
  const accessToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==="string")return value;if(value?.access_token)return value.access_token}catch(_){}
      return raw;
    }
    return "";
  };
  async function customerApi(path,options={}){
    const response=await fetch("/api/v1"+path,{...options,credentials:"include",headers:{"Content-Type":"application/json",...(accessToken()?{Authorization:"Bearer "+accessToken()}:{}),...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||("客户接口请求失败："+response.status));
    return body.data;
  }
  function mapBackendCustomer(row,previous){
    return {
      ...(previous||{}),
      id:row.id,
      code:row.customer_code,
      name:row.customer_name,
      // 等级留空表示「未维护」：排产对它不做交期修正，与显式维护成 B 级不是一回事，
      // 所以不再用 B 兜底显示。
      grade:row.customer_level||"",
      region:row.region_code||"",
      source:row.source_system||"MANUAL",
      sourceVersion:row.source_version||"V1",
      status:["INACTIVE","DISABLED"].includes(String(row.status||"").toUpperCase())?"disabled":"active",
      quality:row.quality_requirement||"",
      // 客户主数据仅维护客户基础资料和质量要求；拆合缸不读取客户边界参数。
    };
  }
  function customerPayload(value){
    // priority_score 页面无维护入口，不再提交，避免把库中已有分值清零。
    // 等级选「未维护」时发 null：后端只更新非空字段，等于保持原样，不会把已维护的等级清空。
    return {customer_code:value.code,customer_name:value.name,customer_level:value.grade||null,region_code:value.region||null,quality_requirement:(value.quality||"").trim(),status:value.status==="disabled"?"INACTIVE":"ACTIVE",source_system:value.source||"MANUAL",source_version:value.sourceVersion||"V1"};
  }
  // 只有人工点击客户弹窗中的“保存”才标记为 user-edit。
  // 页面初始化、切换模块等内部保存不能写入后端，避免演示数据进入 PostgreSQL。
  const save=(source="internal")=>{localStorage.setItem(KEY,JSON.stringify(customers));window.dispatchEvent(new CustomEvent("xinlan:customer-master-changed",{detail:{source,customers:clone(customers)}}));};
  const audit=(action,object,opt={})=>window.XinlanAudit?.log?.(action,object,{module:"客户主数据",...opt});
  const permitted=p=>window.XinlanPermissions?.has?.(p)!==false;
  function toast(text,type="success"){const el=$("customerToast");el.textContent=text;el.className=`toast show ${type}`;setTimeout(()=>el.classList.remove("show"),1800)}
  function requirePermission(p){if(permitted(p))return true;toast("当前角色没有此操作权限","error");return false}
  function openDialog(title,html,onSave){$("customerDialogTitle").textContent=title;$("customerDialogBody").innerHTML=html;dialogSave=onSave;$("customerDialogMask").classList.add("open")}
  function closeDialog(){$("customerDialogMask").classList.remove("open");dialogSave=null}
  function byName(name){return customers.find(x=>x.name===name)||null}
  function customerForOrder(orderNo){const rows=window.XinlanMasterData?.state?.orders||window.XinlanDebug?.orders||[];const order=rows.find(x=>x.order===orderNo);return byName(order?.customer)||null}
  function getCustomerGrade(name,orderNo=""){return (byName(name)||customerForOrder(orderNo))?.grade||""}
  function render(){
    const q=($("customerSearch").value||"").toLowerCase(),grade=$("customerGradeFilter").value;
    const rows=customers.filter(x=>(!q||`${x.code} ${x.name} ${x.region} ${x.quality}`.toLowerCase().includes(q))&&(!grade||x.grade===grade));
    $("customerBody").innerHTML=pager.slice(rows).map(x=>`<tr><td><div class="code">${esc(x.code)}</div></td><td><div class="main">${esc(x.name)}</div><div class="sub">${esc(x.region)}</div></td><td><span class="tag ${x.grade==="S"?"high":x.grade==="A"?"temporary":x.grade==="B"?"medium":""}">${esc(x.grade?x.grade+"级":"未维护")}</span></td><td>${esc(x.quality)}</td><td>${esc(x.source||"ERP")}<div class="sub">${x.status==="active"?"生效":"停用"}</div></td><td><span class="link" data-customer-edit="${esc(x.code)}">编辑APS参数</span></td></tr>`).join("")||'<tr><td colspan="6" class="empty">没有符合条件的客户</td></tr>';
  }
  function editDialog(row){
    if(!requirePermission("module_xinlan:customer:update"))return;
    editingCustomer=row||null;
    const x=row||{code:"",name:"",grade:"",region:"",quality:"",source:"ERP",status:"active"};
    openDialog(row?`编辑客户排产参数 · ${x.name}`:"新增客户规则",`<div class="form-grid"><label>客户编码</label><input id="cCode" value="${esc(x.code)}" ${row?"readonly":""}><label>客户名称</label><input id="cName" value="${esc(x.name)}"><label>客户等级</label><select id="cGrade"><option value="" ${x.grade?"":"selected"}>未维护</option><option value="S" ${x.grade==="S"?"selected":""}>S</option><option value="A" ${x.grade==="A"?"selected":""}>A</option><option value="B" ${x.grade==="B"?"selected":""}>B</option><option value="C" ${x.grade==="C"?"selected":""}>C</option></select><label>地区</label><input id="cRegion" value="${esc(x.region)}"><label>状态</label><select id="cStatus"><option value="active" ${x.status==="active"?"selected":""}>生效</option><option value="disabled" ${x.status!=="active"?"selected":""}>停用</option></select><label>特殊质量要求</label><textarea id="cQuality" class="full">${esc(x.quality)}</textarea></div>`,async()=>{
      const code=$("cCode").value.trim(),name=$("cName").value.trim();if(!code||!name){toast("请填写客户编码和名称","error");return false}
      const next={code,name,grade:$("cGrade").value,region:$("cRegion").value.trim(),quality:$("cQuality").value.trim(),source:"ERP",status:$("cStatus").value};
      const saved=editingCustomer?.id?await customerApi("/xinlan/customers/"+editingCustomer.id,{method:"PUT",body:JSON.stringify(customerPayload(next))}):await customerApi("/xinlan/customers",{method:"POST",body:JSON.stringify(customerPayload(next))});
      next.id=saved?.id;
      const i=customers.findIndex(c=>c.code===code);if(i>=0)customers[i]=next;else customers.push(next);save("user-edit");audit(row?"修改客户排产参数":"新增客户排产参数",code,{risk:"MEDIUM",detail:`${name}/${next.grade?next.grade+"级":"未维护"}`});render();toast("客户排产参数已保存");return true;
    });
  }
  function exportCsv(){const rows=["客户编码,客户名称,地区,等级,质量要求,状态",...customers.map(x=>[x.code,x.name,x.region,x.grade,x.quality,x.status].map(v=>`"${String(v??"").replaceAll('"','""')}"`).join(","))];const b=new Blob(["\ufeff"+rows.join("\n")],{type:"text/csv;charset=utf-8"}),u=URL.createObjectURL(b),a=document.createElement("a");a.href=u;a.download=`客户主数据_${new Date().toISOString().slice(0,10)}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(u),500)}
  root.addEventListener("click",e=>{const el=e.target.closest("[data-customer-edit]");if(el)editDialog(customers.find(x=>x.code===el.dataset.customerEdit))});
  $("customerSearch").addEventListener("input",()=>{pager.reset();render()});$("customerGradeFilter").addEventListener("change",()=>{pager.reset();render()});
  $("addCustomerBtn").onclick=()=>editDialog(null);$("customerExportBtn").onclick=exportCsv;
  $("customerDialogClose").onclick=$("customerDialogCancel").onclick=closeDialog;$("customerDialogConfirm").onclick=async()=>{try{if(await dialogSave?.()!==false)closeDialog()}catch(error){console.error("客户保存失败",error);toast(error.message,"error")}};
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="customer-master")render()});
  window.XinlanCustomerMaster={data:()=>clone(customers),getCustomerByName:byName,getCustomerGrade,customerForOrder};
  render();
  // Vue 页面提供 XinlanBackend 后，客户基础信息以已开发的后端接口为准。
  async function loadCustomersFromBackend(){
    try{
      const remoteCustomers=await customerApi("/xinlan/customers");
      if(Array.isArray(remoteCustomers)){
        const oldByCode=new Map(customers.map(item=>[item.code,item]));
        customers=remoteCustomers.map(item=>mapBackendCustomer(item,oldByCode.get(item.customer_code)));
        render();
        const notice=$("customerSyncNotice");
        if(notice)notice.textContent=`最近同步：${now()}。当前已从后端加载 ${customers.length} 个客户。`;
      }
    }catch(error){
      console.error("客户主数据加载失败",error);
      customers=[];
      render();
      toast("客户主数据加载失败，请检查后端服务","error");
    } finally {
      window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready", { detail: { source: "customer" } }));
    }
  }
  // 客户同步按钮：重新读取当前租户的后端客户数据。
  $("customerSyncBtn").onclick=async()=>{if(!requirePermission("module_xinlan:customer:query"))return;const btn=$("customerSyncBtn"),original=btn.textContent;btn.disabled=true;btn.textContent="同步中...";try{await loadCustomersFromBackend();toast("客户基础资料已从后端刷新")}finally{btn.disabled=false;btn.textContent=original}};
  loadCustomersFromBackend();
})();
