(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("order-management"),root=host?.shadowRoot;
  if(!root)return;
  const $=id=>root.getElementById(id);
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const token=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==="string")return value;if(value?.access_token)return value.access_token}catch(_){}
      return raw;
    }
    return "";
  };
  async function api(url,options={}){
    const response=await fetch(`/api/v1${url}`,{...options,credentials:"include",headers:{"Content-Type":"application/json",...(token()?{Authorization:`Bearer ${token()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  const today=()=>new Date().toISOString().slice(0,10);
  let rows=[],editing=null;
  const pager=window.XinlanPager?.create({after:()=>$("orderBody").closest(".order-table-wrap"),counter:()=>$("orderCount"),onChange:()=>render()})||{slice:value=>value,reset(){}};
  function deliveryInput(row){
    if(!row?.promised_at)return row?.promised_date||today();
    return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(row.promised_at)).replace(' ','T');
  }
  function toast(text,type="success"){const el=$("orderToast");el.textContent=text;el.className=`order-toast show ${type}`;setTimeout(()=>el.classList.remove("show"),2000)}
  function statusText(value){return ({DRAFT:"草稿",PENDING:"待确认",CONFIRMED:"已确认",IN_PROGRESS:"生产中",COMPLETED:"已完成",CANCELLED:"已取消"})[value]||value||"未知"}
  function statusClass(value){return value==="COMPLETED"||value==="CONFIRMED"?"good":value==="CANCELLED"?"bad":""}
  function render(){
    const search=($("orderSearch").value||"").trim().toLowerCase(),status=$("orderStatusFilter").value;
    const visible=rows.filter(x=>(!search||String(x.sales_order_no).toLowerCase().includes(search))&&(!status||x.status===status));
    $("orderBody").innerHTML=pager.slice(visible).map(row=>`<tr><td><span class="order-code">${esc(row.sales_order_no)}</span><span class="order-sub">ID ${row.id}</span></td><td>${esc(row.customer_name||`客户 ID ${row.customer_id}`)}</td><td>${esc(row.order_date)}</td><td>${esc(deliveryInput(row).replace("T"," "))}</td><td>${row.priority_level}</td><td>${Number(row.line_count||0)} 条</td><td><span class="order-tag ${statusClass(row.status)}">${esc(statusText(row.status))}</span></td><td><button class="order-link" data-edit="${row.id}">编辑</button><button class="order-link danger" data-cancel="${row.id}">取消</button></td></tr>`).join("")||'<tr><td colspan="8" style="text-align:center;padding:40px;color:#909399">暂无订单数据</td></tr>';
  }
  function lineEditor(lines){
    // 已取消明细只保留在历史详情中，不放入编辑区，避免保存时被误恢复。
    const activeLines=(Array.isArray(lines)?lines:[]).filter(line=>line.status!=="CANCELLED");
    const list=activeLines.length?activeLines:[{line_no:1,product_id:"",color_code:"",quantity:"",quantity_unit:"M"}];
    $("orderLinesEditor").innerHTML=list.map((line,i)=>`<div class="order-line-row" data-line-id="${line.id||""}" data-line-status="${esc(line.status||"PENDING")}"><input data-line="line_no" value="${esc(line.line_no||i+1)}" type="number" min="1" placeholder="序号"><input data-line="product_id" value="${esc(line.product_id)}" type="number" min="1" placeholder="产品ID"><input data-line="color_code" value="${esc(line.color_code||"")}" placeholder="颜色"><input data-line="quantity" value="${esc(line.quantity)}" type="number" min="0.001" step="0.001" placeholder="数量"><input data-line="quantity_unit" value="${esc(line.quantity_unit||"M")}" placeholder="单位"><button class="order-line-remove" data-remove-line="${i}" type="button">×</button></div>`).join("");
  }
  function openDialog(row){
    editing=row||null;$("orderDialogTitle").textContent=row?"编辑订单":"新增订单";
    $("orderNoInput").value=row?.sales_order_no||"";$("orderCustomerInput").value=row?.customer_id||"";$("orderDateInput").value=row?.order_date||today();$("orderDueInput").value=deliveryInput(row);$("orderPriorityInput").value=row?.priority_level??3;$("orderPriorityInput").min=row?.priority_level===0?"0":"1";$("orderStatusInput").value=row?.status||"PENDING";$("orderRemarkInput").value=row?.remark||"";lineEditor(row?.lines||[]);$("orderDialogMask").classList.add("open");
  }
  function closeDialog(){$("orderDialogMask").classList.remove("open");editing=null}
  function collectLines(){return [...root.querySelectorAll(".order-line-row")].map(row=>{const value=name=>row.querySelector(`[data-line="${name}"]`)?.value.trim();return {id:Number(row.dataset.lineId)||null,line_no:Number(value("line_no")),product_id:Number(value("product_id")),color_code:value("color_code")||null,quantity:Number(value("quantity")),quantity_unit:value("quantity_unit")||"M",status:row.dataset.lineStatus||"PENDING"}})}
  async function load(){
    $("orderNotice").textContent="正在从 PostgreSQL 查询订单数据……";
    try{rows=await api("/xinlan/orders")||[];$("orderNotice").textContent=`订单数据已同步，共 ${rows.length} 条；`;render()}
    catch(error){$("orderNotice").textContent=`订单数据加载失败：${error.message}`;toast(error.message,"error")}
    finally{window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready",{detail:{source:"order"}}))}
  }
  async function save(){
    const payload={sales_order_no:$("orderNoInput").value.trim(),customer_id:Number($("orderCustomerInput").value),order_date:$("orderDateInput").value,promised_date:$("orderDueInput").value.slice(0,10),promised_at:$("orderDueInput").value.length>10?$("orderDueInput").value.replace(" ","T")+"+08:00":null,priority_level:Number($("orderPriorityInput").value),status:$("orderStatusInput").value,source_system:"MANUAL",source_version:"V1",remark:$("orderRemarkInput").value.trim()||null};
    const lines=collectLines();
    if(!payload.sales_order_no||!payload.customer_id||!payload.order_date||!payload.promised_date||!lines.length||lines.some(x=>!x.product_id||!x.quantity)){toast("请完整填写订单和明细","error");return}
    try{
      if(editing){
        // ERP 历史优先级 0 表示未分级；未修改时不写回，避免编辑其他字段意外改成 3。
        if(payload.priority_level===0&&editing.priority_level===0)delete payload.priority_level;
        await api(`/xinlan/orders/${editing.id}`,{method:"PUT",body:JSON.stringify(payload)});

        // 页面中被移除的旧明细，需要调用后端接口进行软删除。
        const activeOldLines=(editing.lines||[]).filter(line=>line.status!=="CANCELLED");
        const currentLineIds=new Set(lines.filter(line=>line.id).map(line=>line.id));
        for(const old of activeOldLines){
          if(!currentLineIds.has(Number(old.id))){
            await api(`/xinlan/orders/${editing.id}/lines/${old.id}`,{method:"DELETE"});
          }
        }

        // 有 ID 的明细执行修改，没有 ID 的明细执行新增。
        for(const line of lines){
          const payloadLine={...line};
          delete payloadLine.id;
          if(line.id){
            await api(`/xinlan/orders/${editing.id}/lines/${line.id}`,{method:"PUT",body:JSON.stringify(payloadLine)});
          }else{
            await api(`/xinlan/orders/${editing.id}/lines`,{method:"POST",body:JSON.stringify(payloadLine)});
          }
        }
      }else{
        const createLines=lines.map(({id,...line})=>line);
        await api("/xinlan/orders",{method:"POST",body:JSON.stringify({...payload,lines:createLines})});
      }
      closeDialog();toast("订单保存成功");await load();
    }catch(error){toast(error.message,"error")}
  }
  $("orderRefreshBtn").onclick=load;$("orderAddBtn").onclick=()=>openDialog(null);$("orderDialogClose").onclick=$("orderDialogCancel").onclick=closeDialog;$("orderDialogSave").onclick=save;$("orderSearch").oninput=()=>{pager.reset();render()};$("orderStatusFilter").onchange=()=>{pager.reset();render()};
  $("orderAddLineBtn").onclick=()=>{const lines=collectLines();lines.push({line_no:lines.length+1,product_id:"",color_code:"",quantity:"",quantity_unit:"M"});lineEditor(lines)};
  $("orderLinesEditor").onclick=e=>{const btn=e.target.closest("[data-remove-line]");if(!btn)return;const lines=collectLines();if(lines.length<=1){toast("订单至少需要一条明细","error");return}lines.splice(Number(btn.dataset.removeLine),1);lineEditor(lines)};
  $("orderBody").onclick=async e=>{
    const edit=e.target.closest("[data-edit]");
    const cancel=e.target.closest("[data-cancel]");

    if(edit){
      try{
        // 列表接口只返回明细数量；编辑前必须请求详情接口，取得每条订单明细。
        const order=await api(`/xinlan/orders/${edit.dataset.edit}`);
        openDialog(order);
      }catch(error){
        toast(`订单详情加载失败：${error.message}`,"error");
      }
    }

    if(cancel&&confirm("确认取消这个订单吗？")){
      api(`/xinlan/orders/${cancel.dataset.cancel}`,{method:"DELETE"})
        .then(()=>{toast("订单已取消");load()})
        .catch(error=>toast(error.message,"error"));
    }
  };
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="order-management")load()});
  load();
})();
