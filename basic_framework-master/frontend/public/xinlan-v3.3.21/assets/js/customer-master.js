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
      grade:row.customer_level||"B",
      region:row.region_code||"",
      source:row.source_system||"MANUAL",
      sourceVersion:row.source_version||"V1",
      status:["INACTIVE","DISABLED"].includes(String(row.status||"").toUpperCase())?"disabled":"active",
      quality:row.quality_requirement||"",
      // 合缸开关、状态与质量要求均已落库，以数据库为准。
      allowCrossOrderCombine:row.allow_cross_order_combine ?? previous?.allowCrossOrderCombine ?? true,
      allowCrossCustomerCombine:row.allow_cross_customer_combine ?? previous?.allowCrossCustomerCombine ?? false
    };
  }
  function customerPayload(value){
    // priority_score 页面无维护入口，不再提交，避免把库中已有分值清零。
    return {customer_code:value.code,customer_name:value.name,customer_level:value.grade||null,region_code:value.region||null,quality_requirement:(value.quality||"").trim(),status:value.status==="disabled"?"INACTIVE":"ACTIVE",allow_cross_order_combine:!!value.allowCrossOrderCombine,allow_cross_customer_combine:!!value.allowCrossCustomerCombine,source_system:value.source||"MANUAL",source_version:value.sourceVersion||"V1"};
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
  function canCombineOrders(leftOrder,rightOrder){
    const left=customerForOrder(leftOrder),right=customerForOrder(rightOrder);
    if(!left||!right)return {allowed:true,requiresReview:true,reason:"客户排产规则未完整，同步ERP客户后复核"};
    if(left.name===right.name)return {allowed:left.allowCrossOrderCombine,reason:left.allowCrossOrderCombine?"同客户允许跨订单合缸":"客户规则禁止跨订单合缸"};
    const allowed=left.allowCrossCustomerCombine&&right.allowCrossCustomerCombine;
    return {allowed,reason:allowed?"双方客户均允许跨客户合缸":"至少一方客户禁止跨客户合缸"};
  }
  function render(){
    const q=($("customerSearch").value||"").toLowerCase(),grade=$("customerGradeFilter").value;
    const rows=customers.filter(x=>(!q||`${x.code} ${x.name} ${x.region} ${x.quality}`.toLowerCase().includes(q))&&(!grade||x.grade===grade));
    $("customerBody").innerHTML=pager.slice(rows).map(x=>`<tr><td><div class="code">${esc(x.code)}</div></td><td><div class="main">${esc(x.name)}</div><div class="sub">${esc(x.region)}</div></td><td><span class="tag ${x.grade==="S"?"high":x.grade==="A"?"temporary":x.grade==="B"?"medium":""}">${x.grade}级</span></td><td>${x.allowCrossOrderCombine?"允许":"不允许"}<div class="sub">跨客户：${x.allowCrossCustomerCombine?"允许":"不允许"}</div></td><td>${esc(x.quality)}</td><td>${esc(x.source||"ERP")}<div class="sub">${x.status==="active"?"生效":"停用"}</div></td><td><span class="link" data-customer-edit="${esc(x.code)}">编辑APS参数</span></td></tr>`).join("")||'<tr><td colspan="7" class="empty">没有符合条件的客户</td></tr>';
  }
  function editDialog(row){
    if(!requirePermission("customer.manage"))return;
    editingCustomer=row||null;
    const x=row||{code:"",name:"",grade:"B",region:"",allowCrossOrderCombine:true,allowCrossCustomerCombine:false,quality:"",source:"ERP",status:"active"};
    openDialog(row?`编辑客户排产参数 · ${x.name}`:"新增客户规则",`<div class="form-grid"><label>客户编码</label><input id="cCode" value="${esc(x.code)}" ${row?"readonly":""}><label>客户名称</label><input id="cName" value="${esc(x.name)}"><label>客户等级</label><select id="cGrade"><option ${x.grade==="S"?"selected":""}>S</option><option ${x.grade==="A"?"selected":""}>A</option><option ${x.grade==="B"?"selected":""}>B</option><option ${x.grade==="C"?"selected":""}>C</option></select><label>地区</label><input id="cRegion" value="${esc(x.region)}"><label>允许同客户跨订单合缸</label><select id="cCrossOrder"><option value="1" ${x.allowCrossOrderCombine?"selected":""}>允许</option><option value="0" ${!x.allowCrossOrderCombine?"selected":""}>不允许</option></select><label>允许跨客户合缸</label><select id="cCrossCustomer"><option value="1" ${x.allowCrossCustomerCombine?"selected":""}>允许</option><option value="0" ${!x.allowCrossCustomerCombine?"selected":""}>不允许</option></select><label>状态</label><select id="cStatus"><option value="active" ${x.status==="active"?"selected":""}>生效</option><option value="disabled" ${x.status!=="active"?"selected":""}>停用</option></select><label>特殊质量要求</label><textarea id="cQuality" class="full">${esc(x.quality)}</textarea></div>`,async()=>{
      const code=$("cCode").value.trim(),name=$("cName").value.trim();if(!code||!name){toast("请填写客户编码和名称","error");return false}
      const next={code,name,grade:$("cGrade").value,region:$("cRegion").value.trim(),allowCrossOrderCombine:$("cCrossOrder").value==="1",allowCrossCustomerCombine:$("cCrossCustomer").value==="1",quality:$("cQuality").value.trim(),source:"ERP",status:$("cStatus").value};
      const saved=editingCustomer?.id?await customerApi("/xinlan/customers/"+editingCustomer.id,{method:"PUT",body:JSON.stringify(customerPayload(next))}):await customerApi("/xinlan/customers",{method:"POST",body:JSON.stringify(customerPayload(next))});
      next.id=saved?.id;
      const i=customers.findIndex(c=>c.code===code);if(i>=0)customers[i]=next;else customers.push(next);save("user-edit");audit(row?"修改客户排产参数":"新增客户排产参数",code,{risk:"MEDIUM",detail:`${name}/${next.grade}级`});render();toast("客户排产参数已保存");return true;
    });
  }
  function exportCsv(){const rows=["客户编码,客户名称,地区,等级,允许跨订单合缸,允许跨客户合缸,质量要求,状态",...customers.map(x=>[x.code,x.name,x.region,x.grade,x.allowCrossOrderCombine?"是":"否",x.allowCrossCustomerCombine?"是":"否",x.quality,x.status].map(v=>`"${String(v??"").replaceAll('"','""')}"`).join(","))];const b=new Blob(["\ufeff"+rows.join("\n")],{type:"text/csv;charset=utf-8"}),u=URL.createObjectURL(b),a=document.createElement("a");a.href=u;a.download=`客户主数据_${new Date().toISOString().slice(0,10)}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(u),500)}
  root.addEventListener("click",e=>{const el=e.target.closest("[data-customer-edit]");if(el)editDialog(customers.find(x=>x.code===el.dataset.customerEdit))});
  $("customerSearch").addEventListener("input",()=>{pager.reset();render()});$("customerGradeFilter").addEventListener("change",()=>{pager.reset();render()});
  $("addCustomerBtn").onclick=()=>editDialog(null);$("customerExportBtn").onclick=exportCsv;
  $("customerDialogClose").onclick=$("customerDialogCancel").onclick=closeDialog;$("customerDialogConfirm").onclick=async()=>{try{if(await dialogSave?.()!==false)closeDialog()}catch(error){console.error("客户保存失败",error);toast(error.message,"error")}};
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="customer-master")render()});
  window.XinlanCustomerMaster={data:()=>clone(customers),getCustomerByName:byName,getCustomerGrade,customerForOrder,canCombineOrders};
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
  $("customerSyncBtn").onclick=async()=>{if(!requirePermission("sync.execute"))return;const btn=$("customerSyncBtn"),original=btn.textContent;btn.disabled=true;btn.textContent="同步中...";try{await loadCustomersFromBackend();toast("客户基础资料已从后端刷新")}finally{btn.disabled=false;btn.textContent=original}};
  loadCustomersFromBackend();
})();
