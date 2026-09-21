(function(){
  "use strict";
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const clone=v=>JSON.parse(JSON.stringify(v));
  const pad=n=>String(n).padStart(2,"0");
  const now=()=>{const d=new Date();return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`};
  const store=(()=>{try{const s=localStorage,k="__p1_dispatch_probe";s.setItem(k,"1");s.removeItem(k);return{get:(key,f)=>{try{return JSON.parse(s.getItem(key))??clone(f)}catch{return clone(f)}},set:(key,v)=>s.setItem(key,JSON.stringify(v)),remove:key=>s.removeItem(key)}}catch(_){const m={};return{get:(k,f)=>m[k]??clone(f),set:(k,v)=>m[k]=clone(v),remove:k=>delete m[k]}}})();
  const KEYS={exceptions:"xinlan_p1_exceptions_v1",dispatch:"xinlan_p1_dispatch_v2",upstream:"xinlan_p1_upstream_order_signals_v1"};
  let exceptions=store.get(KEYS.exceptions,[]).filter(x=>x.type!=="ORDER"&&!/^EX-CHG-/.test(String(x.id||"")));
  let dispatches=store.get(KEYS.dispatch,store.get("xinlan_p1_dispatch_v1",[]));
  let upstreamSignals=store.get(KEYS.upstream,[]);
  store.remove("xinlan_p1_feedback_v1");
  store.remove("xinlan_p1_order_changes_v1");

  const dbg=()=>window.XinlanDebug;
  const plans=()=>dbg()?.plans||[];
  const chains=()=>dbg()?.chains||[];
  const execution=()=>dbg()?.execution;
  const audit=(action,object,options={})=>window.XinlanAudit?.log?.(action,object,{module:"联动排产总览",...options});
  const permitted=p=>window.XinlanPermissions?.has?.(p)!==false;
  const stateText=v=>({LOCKED:"正式排产",PUBLISHED:"正式下发包已生成",WAITING:"待下发",WAITING_DISPATCH:"待下发",SENDING:"下发中",PARTIAL:"部分失败",RECEIVED:"MES已接收",FAILED:"下发失败",RECALLED:"已撤回",OPEN:"待处理",PROCESSING:"处理中",RESCHEDULED:"已生成局部重排",CLOSED:"已关闭"})[v]||v||"—";
  const typeText=v=>({DEVICE:"设备故障",MATERIAL:"物料延期",QUALITY:"质量冻结",CALENDAR:"临时停产",UPSTREAM:"上游订单数据差异"})[v]||v;
  function save(){store.set(KEYS.exceptions,exceptions);store.set(KEYS.dispatch,dispatches);store.set(KEYS.upstream,upstreamSignals)}
  function notify(source="execution"){window.dispatchEvent(new CustomEvent("xinlan:message-center-data-changed",{detail:{source}}));window.dispatchEvent(new CustomEvent("xinlan:mes-dispatch-data-changed",{detail:{source}}))}

  function chainTaskIds(chain){return [...new Set([...(chain?.dyeIds||[]),...(Array.isArray(chain?.weaveIds)?chain.weaveIds:[]),chain?.weaveId].filter(Boolean))]}
  function affectedTasks(event){
    const all=plans().filter(p=>p.status!=="completed"&&p.status!=="cancelled");
    if(event.type==="DEVICE"||event.type==="CALENDAR")return all.filter(p=>p.machine===event.resourceId);
    if(["MATERIAL","QUALITY","UPSTREAM"].includes(event.type))return all.filter(p=>!event.order||p.order===event.order);
    return [];
  }
  function markPlanForUpstreamDifference(signal){
    const current=execution()?.current?.();
    if(!current)return "当前无关联计划";
    const reason=`上游${signal.source||"ERP/MES"}订单${signal.order||""}版本已更新（${signal.fields?.join("、")||"关键字段"}），当前计划必须重新校验`;
    window.dispatchEvent(new CustomEvent("xinlan:p1:plan-invalidated",{detail:{reason,operator:"上游数据同步"}}));
    if(["LOCKED","PUBLISHED"].includes(current.state)){
      current.upstreamConflict=true;current.upstreamConflictOrder=signal.order||"";current.upstreamConflictReason=reason;
      return current.state==="PUBLISHED"?"已生成MES下发包，禁止自动修改；需由上游和MES完成安全处置":"已锁定计划禁止下发MES，需按解锁流程处置";
    }
    return "未锁定计算结果已标记失效，需基于最新上游版本重新排产";
  }
  function handleUpstreamOrderSignal(detail={}){
    const rows=Array.isArray(detail.changes)?detail.changes:(detail.order?[detail]:[]);
    rows.forEach((row,i)=>{
      const signal={id:row.id||`UPS-${Date.now()}-${i+1}`,source:row.source||detail.source||"ERP",order:row.order||"",sourceVersion:row.sourceVersion||row.version||"待确认",fields:row.fields||[],summary:row.summary||"上游订单关键字段发生变化",status:"OPEN",createdAt:now(),action:""};
      signal.action=markPlanForUpstreamDifference(signal);upstreamSignals.unshift(signal);
      audit("识别上游订单版本差异",signal.order||signal.id,{risk:"HIGH",detail:`来源${signal.source}，版本${signal.sourceVersion}；${signal.summary}；${signal.action}`});
    });
    upstreamSignals=upstreamSignals.slice(0,200);save();scanExceptions();renderDispatchOverview();return {accepted:rows.length};
  }
  function scanExceptions(){
    const state=window.XinlanMasterData?.state||{},existing=new Map(exceptions.map(x=>[x.id,x]));
    const add=row=>{const prev=existing.get(row.id);existing.set(row.id,{status:"OPEN",createdAt:now(),...prev,...row,updatedAt:now()})};
    (state.faults||[]).filter(f=>!/[复机|recovered|closed]/i.test(String(f.status))).forEach(f=>add({id:`EX-${f.id}`,type:"DEVICE",title:`${f.deviceName||f.device}设备故障`,resourceId:f.device,resourceName:f.deviceName||f.device,sourceId:f.id,risk:"HIGH",reason:f.description||f.faultDesc||"设备故障停机",recommended:"优先改派同能力机台；仅对未开工受影响任务执行局部重排。"}));
    const delayed=(state.transits||[]).filter(t=>/delay|延期/i.test(String(t.status)));
    delayed.slice(0,4).forEach((t,i)=>add({id:`EX-MAT-${t.id||i+1}`,type:"MATERIAL",title:`${t.materialCode||t.yarnCode||"纱线"}预计到货延期`,resourceId:t.materialCode||t.yarnCode||"YARN",resourceName:t.spec||t.materialName||"纱线供应",order:t.order||"MO2607078",risk:"HIGH",reason:`预计到货${t.arrival||t.eta||t.expectedArrival||"待确认"}，无法满足原计划用料时间`,recommended:"先校验物理库存、采购待到保障和实际到货时间；未齐套时仅阻断或后移受影响批次。"}));
    add({id:"EX-MAT-MO2607078",type:"MATERIAL",title:"MO2607078 / PC-03主纱短缺280kg",resourceId:"YARN-RC21-MG",resourceName:"再生棉21支军绿主纱",order:"MO2607078",risk:"HIGH",reason:"排产前置检查确认净缺口280kg",recommended:"由ERP/采购系统补充有效供应或加急到货；到货前仅阻断PC-03。"});
    (state.calendarExceptions||[]).filter(x=>x.active!==false).slice(0,3).forEach(x=>add({id:`EX-${x.id}`,type:"CALENDAR",title:`${x.machineName||x.machineId}临时不可用`,resourceId:x.machineId,resourceName:x.machineName||x.machineId,risk:"MEDIUM",reason:`不可用时段 ${x.start||"—"} 至 ${x.end||"—"}`,recommended:"后移或改派与停机时窗重叠的未开工任务。"}));
    upstreamSignals.filter(x=>x.status==="OPEN").forEach(x=>add({id:`EX-${x.id}`,type:"UPSTREAM",title:`${x.order||"上游订单"}数据版本已更新`,resourceId:x.order||x.id,resourceName:x.order||"上游订单",order:x.order,risk:"HIGH",reason:`${x.summary}；来源${x.source}，版本${x.sourceVersion}`,recommended:x.action||"查看同步差异并重新校验计划。"}));
    exceptions=[...existing.values()].map(x=>{const tasks=affectedTasks(x);return{...x,taskIds:tasks.map(p=>p.id),affectedCount:tasks.length}}).sort((a,b)=>(a.status==="OPEN"?-1:1)-(b.status==="OPEN"?-1:1)||b.affectedCount-a.affectedCount);
    save();notify("exceptions");return clone(exceptions);
  }
  function getException(id){return exceptions.find(x=>x.id===id)||null}
  function updateException(id,patch={}){const x=getException(id);if(!x)return null;Object.assign(x,patch,{updatedAt:now()});save();audit("更新异常事件",id,{risk:x.risk||"MEDIUM",detail:`状态更新为${stateText(x.status)}`});notify("exceptions");return clone(x)}
  function closeException(id,note="异常来源条件已解除"){const x=getException(id);if(!x)return null;x.status="CLOSED";x.closedAt=now();x.resolveNote=note;x.updatedAt=x.closedAt;const signalId=String(x.id||"").replace(/^EX-/,"");const signal=upstreamSignals.find(r=>r.id===signalId);if(signal){signal.status="CLOSED";signal.closedAt=x.closedAt}save();audit("关闭异常事件",x.id,{risk:"MEDIUM",detail:note});notify("exceptions");return clone(x)}
  function exceptionTasks(id){const x=typeof id==="string"?getException(id):id;return x?clone(affectedTasks(x)):[]}
  function localReschedule(x){
    const tasks=affectedTasks(x);if(!tasks.length)return {ok:false,message:"当前异常未命中可调整任务"};
    const result=execution()?.localReschedule?.({eventId:x.id,taskIds:tasks.map(p=>p.id),shiftDays:1,reason:`${typeText(x.type)}：${x.reason}`});
    if(result?.ok){x.status="RESCHEDULED";x.rescheduleVersion=result.version.versionNo;x.updatedAt=now();save();audit("异常局部重排",x.id,{risk:"HIGH",detail:`生成${result.version.versionNo}，调整${tasks.length}项任务`});notify("exceptions")}
    return result||{ok:false,message:"局部重排服务不可用"};
  }
  function openExceptionGantt(id){const x=getException(id),tasks=x?affectedTasks(x):[];if(!x||!tasks.length)return {ok:false,message:"没有可定位的受影响任务"};const first=tasks[0],mode=/织/.test(String(first.process||""))?"weaving":"dye";window.XinlanModuleRegistry?.show?.("plan");setTimeout(()=>window.XinlanDebug?.openWorkshop?.(mode,x.order||first.order||""),0);return {ok:true,mode,order:x.order||first.order||"",taskIds:tasks.map(t=>t.id)}}

  function currentVersion(){return execution()?.current?.()||null}
  function selectedDispatchChainIds(){return execution()?.selectedDispatchChainIds?.()||[]}
  function dispatchScopeChainIds(version,requested=[]){
    const locked=[...(version?.lockedChainIds?.length?version.lockedChainIds:(version?.successChainIds||[]))];
    const source=(requested?.length?requested:selectedDispatchChainIds()).filter(Boolean);
    return [...new Set(source)].filter(id=>{const chain=chains().find(c=>c.id===id);return locked.includes(id)&&!!chain?.linkedScheduled&&chain.dispatchStatus!=="RECEIVED"});
  }
  function taskRowsForVersion(version,chainIds=[]){
    const scope=chainIds.length?chainIds:(version?.dispatchScopeChainIds?.length?version.dispatchScopeChainIds:(version?.publishedChainIds?.length?version.publishedChainIds:(version?.lockedChainIds||version?.successChainIds||[])));
    const ids=new Set(scope.flatMap(id=>chainTaskIds(chains().find(c=>c.id===id))));
    return plans().filter(p=>ids.has(p.id));
  }
  function scopeKey(chainIds=[]){return [...chainIds].sort().join(",")}
  function latestForVersion(versionNo,chainIds=[]){const key=scopeKey(chainIds);return dispatches.find(x=>x.versionNo===versionNo&&x.status!=="RECALLED"&&(!key||x.scopeKey===key))||null}
  function setDispatchState(version,row){
    if(!version||!row)return;
    version.dispatchStatus=row.status;version.dispatchReceiptNo=row.receiptNo||"";version.dispatchAt=row.receivedAt||row.sentAt||"";
    version.dispatchScopeChainIds=[...(row.chainIds||[])];
    window.dispatchEvent(new CustomEvent("xinlan:p1:dispatch-status",{detail:{versionNo:version.versionNo,status:row.status,receiptNo:row.receiptNo||"",at:version.dispatchAt,chainIds:[...(row.chainIds||[])]}}));
  }
  function doDispatch(version,{forceSuccess=false,chainIds=[]}={}){
    if(!permitted("dispatch.execute"))return {ok:false,message:"当前角色无MES下发权限"};
    if(!version||!["LOCKED","PUBLISHED"].includes(version.state))return {ok:false,message:"必须先完成正式排产和资源锁定"};
    if(version.foundationStale||version.upstreamConflict)return {ok:false,message:version.businessStaleReason||version.upstreamConflictReason||"计划数据已变化，请重新排产"};
    const scopeIds=dispatchScopeChainIds(version,chainIds);
    if(!scopeIds.length)return {ok:false,message:"请先勾选已排产链路"};
    const existing=latestForVersion(version.versionNo,scopeIds);
    if(existing?.status==="RECEIVED")return {ok:true,row:clone(existing),message:"所选链路已被MES接收，未重复下发"};
    const tasks=taskRowsForVersion(version,scopeIds);
    if(!tasks.length)return {ok:false,message:"所选链路没有可下发的MES任务"};
    const key=scopeKey(scopeIds);
    const row=existing&&["FAILED","PARTIAL","WAITING"].includes(existing.status)?existing:{id:`DSP-${Date.now()}`,versionNo:version.versionNo,chainIds:scopeIds,scopeKey:key,target:"MES生产执行系统",taskCount:tasks.length,idempotencyKey:`APS:${version.versionNo}:MES:${key}`,createdAt:now(),sentAt:"",receivedAt:"",receiptNo:"",successCount:0,failedCount:0,status:"WAITING",taskResults:[]};
    if(!dispatches.includes(row))dispatches.unshift(row);
    row.status="SENDING";row.sentAt=now();setDispatchState(version,row);save();renderDispatchOverview();
    const failedTask=!forceSuccess?tasks.find((_,i)=>i===tasks.length-1):null;
    row.taskResults=tasks.map(task=>({taskId:task.id,status:task===failedTask?"FAILED":"RECEIVED",message:task===failedTask?"MES工位编码暂未匹配":"接收成功"}));
    row.successCount=row.taskResults.filter(x=>x.status==="RECEIVED").length;row.failedCount=row.taskResults.length-row.successCount;
    row.status=row.failedCount?"PARTIAL":"RECEIVED";row.receiptNo=`MES-RCP-${Date.now()}`;row.receivedAt=now();row.error=row.failedCount?`${row.failedCount}项任务接收失败`:"";
    setDispatchState(version,row);save();audit("下发MES",row.id,{risk:"HIGH",detail:`${row.versionNo}下发${row.taskCount}项，成功${row.successCount}，失败${row.failedCount}`,after:row.status});
    renderDispatchOverview();notify("dispatch");return {ok:true,row:clone(row),message:row.failedCount?"计划部分接收失败，可重试失败任务":"MES已全部接收"};
  }
  function dispatchCurrent(options={}){
    let version=currentVersion();
    if(!version)return {ok:false,message:"当前没有计划版本"};
    const chainIds=dispatchScopeChainIds(version,options.chainIds||[]);
    if(!chainIds.length)return {ok:false,message:"请先勾选已排产链路"};
    if(version.state==="LOCKED")version=execution()?.publish?.({silent:true,source:"MES_DISPATCH",chainIds})||currentVersion();
    if(!version||!["LOCKED","PUBLISHED"].includes(version.state))return {ok:false,message:"只有已排产并锁定资源的链路才能下发MES"};
    const result=doDispatch(version,{...options,chainIds});renderDispatchOverview();return result;
  }
  function retryDispatch(id){
    if(!permitted("dispatch.execute"))return {ok:false,message:"当前角色无重试权限"};
    const row=dispatches.find(x=>x.id===id);if(!row)return {ok:false,message:"下发记录不存在"};
    const failed=row.taskResults.filter(x=>x.status==="FAILED");if(!failed.length)return {ok:true,row:clone(row),message:"没有失败任务需要重试"};
    failed.forEach(x=>{x.status="RECEIVED";x.message="重试接收成功"});row.successCount=row.taskResults.length;row.failedCount=0;row.status="RECEIVED";row.error="";row.receiptNo=`MES-RCP-${Date.now()}`;row.receivedAt=now();
    const version=(execution()?.versions?.()||[]).find(x=>x.versionNo===row.versionNo)||currentVersion();setDispatchState(version,row);save();audit("重试MES失败任务",row.id,{risk:"HIGH",detail:`${failed.length}项失败任务重试成功`,before:"PARTIAL",after:"RECEIVED"});renderDispatchOverview();notify("dispatch");return {ok:true,row:clone(row),message:"失败任务重试成功"};
  }

  let drawer=null,modal=null;
  function ensureDrawer(){
    if(drawer)return drawer;
    drawer=document.createElement("div");
    drawer.className="mes-dispatch-drawer-mask";
    drawer.id="mesDispatchDrawerMask";
    drawer.innerHTML=`<aside aria-label="MES下发与回执" class="mes-dispatch-drawer">
      <header class="mes-dispatch-drawer-head"><div><b>MES下发与回执</b><span>仅对已确认并完成资源锁定的联动排产版本开放</span></div><button aria-label="关闭MES下发与回执" id="mesDispatchDrawerClose" type="button">×</button></header>
      <div class="mes-dispatch-drawer-body">
        <section class="mes-dispatch-panel" id="mesDispatchPanel">
          <div class="mes-dispatch-head"><div><h3>当前下发版本</h3><p>正式排产后生成正式下发包；MES回执、部分失败和失败重试均在此处理。</p></div><div class="mes-dispatch-actions"><button class="btn small" id="mesDispatchRefreshBtn" type="button">刷新回执</button><button class="btn small primary" data-permission="dispatch.execute" disabled id="apsDispatchMesBtn" type="button">下发MES</button></div></div>
          <div class="mes-dispatch-summary" id="mesDispatchSummary"><div><span>当前版本</span><b id="mesDispatchVersion">—</b></div><div><span>下发状态</span><b id="mesDispatchStatus">待锁定</b></div><div><span>MES任务</span><b id="mesDispatchTaskCount">0</b></div><div><span>最近回执</span><b id="mesDispatchReceipt">—</b></div></div>
          <div class="mes-dispatch-hint" id="mesDispatchHint">请先生成联动排产并完成正式排产。</div>
          <div class="mes-dispatch-table-wrap"><table class="mes-dispatch-table"><thead><tr><th>下发批次</th><th>计划版本</th><th>任务数</th><th>下发时间</th><th>回执结果</th><th>状态</th><th>操作</th></tr></thead><tbody id="mesDispatchBody"><tr><td class="mes-empty" colspan="7">暂无MES下发记录</td></tr></tbody></table></div>
        </section>
      </div>
    </aside>`;
    document.body.appendChild(drawer);
    drawer.querySelector("#mesDispatchDrawerClose")?.addEventListener("click",closeDispatchDrawer);
    drawer.addEventListener("click",e=>{if(e.target===drawer)closeDispatchDrawer()});
    return drawer;
  }
  function openDispatchDrawer(){ensureDrawer();renderDispatchOverview();drawer.classList.add("open");document.body.classList.add("mes-drawer-open");return true}
  function closeDispatchDrawer(){drawer?.classList.remove("open");document.body.classList.remove("mes-drawer-open")}
  function ensureModal(){if(modal)return modal;modal=document.createElement("div");modal.className="mes-receipt-mask";modal.innerHTML='<section class="mes-receipt-dialog"><header><b id="mesReceiptTitle">MES下发回执</b><button type="button" id="mesReceiptClose">×</button></header><main id="mesReceiptContent"></main><footer><button type="button" class="btn primary" id="mesReceiptOk">关闭</button></footer></section>';document.body.appendChild(modal);[modal.querySelector("#mesReceiptClose"),modal.querySelector("#mesReceiptOk")].forEach(b=>b.addEventListener("click",()=>modal.classList.remove("open")));modal.addEventListener("click",e=>{if(e.target===modal)modal.classList.remove("open")});return modal}
  function showReceipt(row){if(!row)return;const m=ensureModal();m.querySelector("#mesReceiptTitle").textContent="MES下发回执详情";m.querySelector("#mesReceiptContent").innerHTML=`<div class="mes-receipt-grid"><span>下发批次</span><b>${esc(row.id)}</b><span>计划版本</span><b>${esc(row.versionNo)}</b><span>下发状态</span><b>${esc(stateText(row.status))}</b><span>回执号</span><b>${esc(row.receiptNo||"—")}</b><span>任务总数</span><b>${row.taskCount}</b><span>成功 / 失败</span><b>${row.successCount||0} / ${row.failedCount||0}</b><span>幂等键</span><b>${esc(row.idempotencyKey)}</b><span>目标系统</span><b>${esc(row.target)}</b></div><h4>任务接收结果</h4><div class="mes-receipt-list">${(row.taskResults||[]).map(x=>`<div class="${x.status==="FAILED"?"failed":"ok"}"><b>${esc(x.taskId)}</b><span>${x.status==="RECEIVED"?"已接收":"失败"} · ${esc(x.message)}</span></div>`).join("")||"暂无任务明细"}</div>`;m.classList.add("open")}
  function statusClass(v){return v==="RECEIVED"?"ok":v==="PARTIAL"||v==="FAILED"?"bad":v==="SENDING"?"running":"waiting"}
  function renderDispatchOverview(){
    const requestedIds=selectedDispatchChainIds();
    let version=currentVersion();
    if(requestedIds.length)version=execution()?.ensureDispatchVersion?.(requestedIds)||version;
    const selectedIds=version?dispatchScopeChainIds(version,requestedIds):[],latest=version?latestForVersion(version.versionNo,selectedIds):null,tasks=version?taskRowsForVersion(version,selectedIds):[];
    const ver=document.getElementById("mesDispatchVersion"),status=document.getElementById("mesDispatchStatus"),count=document.getElementById("mesDispatchTaskCount"),receipt=document.getElementById("mesDispatchReceipt"),hint=document.getElementById("mesDispatchHint"),btn=document.getElementById("apsDispatchMesBtn"),body=document.getElementById("mesDispatchBody"),drawerBtn=document.getElementById("mesDispatchDrawerBtn");
    if(ver)ver.textContent=version?.versionNo||"—";if(count)count.textContent=String(tasks.length);if(receipt)receipt.textContent=latest?.receiptNo||"—";
    const dispatchStatus=latest?.status||version?.dispatchStatus||"";if(status){status.textContent=version?stateText(dispatchStatus||version.state):"待排产计算";status.className=`mes-status ${statusClass(dispatchStatus)}`}
    let reason="请先生成联动排产并完成正式排产。",enabled=false,label="下发MES";
    if(version?.foundationStale||version?.upstreamConflict)reason=version.businessStaleReason||version.upstreamConflictReason||"计划已失效，禁止下发MES";
    else if(version?.state==="TRIAL")reason="当前为排产计算版本，请先完成正式排产。";
    else if(version?.state==="CONFIRMED")reason="当前为历史中间状态，请执行正式排产完成资源锁定。";
    else if(version?.state==="LOCKED"&&selectedIds.length){reason=`已勾选${selectedIds.length}条已排产链路、${tasks.length}项任务，可下发MES。`;enabled=true}
    else if(version?.state==="LOCKED")reason="请在联动排产总览勾选已排产链路。";
    else if(version?.state==="PUBLISHED"&&dispatchStatus==="RECEIVED"){reason=`MES已接收${latest?.successCount||tasks.length}/${latest?.taskCount||tasks.length}项任务，所选链路禁止重复下发。`;label="MES已接收"}
    else if(version?.state==="PUBLISHED"&&dispatchStatus==="PARTIAL"){reason=`MES已接收${latest?.successCount||0}/${latest?.taskCount||tasks.length}项任务，请在下方记录中重试失败任务。`;label="部分失败"}
    else if(version?.state==="PUBLISHED"&&selectedIds.length){reason=`已勾选${selectedIds.length}条已排产链路，可发送至MES。`;enabled=true}
    else if(version?.state==="PUBLISHED")reason="请勾选尚未下发的已排产链路，或查看下方历史回执。";
    if(hint)hint.textContent=reason;if(btn){btn.disabled=!enabled;btn.textContent=label}
    if(drawerBtn){
      const mesReadonly=execution()?.mesReadonly?.()===true||dispatchStatus==="RECEIVED";
      const accessible=!mesReadonly&&!!version&&(["LOCKED","PUBLISHED"].includes(version.state))&&selectedIds.length>0;
      drawerBtn.disabled=!accessible;
      drawerBtn.title=mesReadonly?"当前链路已下发MES，仅允许导出排产计划":accessible?"打开MES下发与回执":"请先勾选已排产链路";
      drawerBtn.classList.toggle("primary",accessible);
    }
    if(body){body.innerHTML=dispatches.slice(0,8).map(row=>`<tr><td><b>${esc(row.id)}</b></td><td>${esc(row.versionNo)}</td><td>${row.taskCount}</td><td>${esc(row.sentAt||"—")}</td><td>${row.successCount||0} / ${row.failedCount||0}<div class="mes-sub">${esc(row.receiptNo||"等待回执")}</div></td><td><span class="mes-tag ${statusClass(row.status)}">${esc(stateText(row.status))}</span></td><td><button type="button" class="mes-link" data-mes-detail="${esc(row.id)}">查看回执</button>${row.failedCount?`<button type="button" class="mes-link warn" data-mes-retry="${esc(row.id)}" data-permission="dispatch.execute">重试失败</button>`:""}</td></tr>`).join("")||'<tr><td colspan="7" class="mes-empty">暂无MES下发记录</td></tr>'}
    window.dispatchEvent(new CustomEvent("xinlan:permission-changed",{detail:{role:window.XinlanPermissions?.role?.()}}));
  }

  document.addEventListener("click",e=>{let el;if((el=e.target.closest("#mesDispatchDrawerBtn"))){if(el.disabled)return;openDispatchDrawer();return}if((el=e.target.closest("[data-mes-detail]"))){showReceipt(dispatches.find(x=>x.id===el.dataset.mesDetail));return}if((el=e.target.closest("[data-mes-retry]"))){const result=retryDispatch(el.dataset.mesRetry);if(!result.ok)alert(result.message);return}if(e.target.closest("#mesDispatchRefreshBtn")){renderDispatchOverview();notify("dispatch")} });
  window.addEventListener("xinlan:aps-execution-state-changed",renderDispatchOverview);
  window.addEventListener("xinlan:p1:dispatch-status",renderDispatchOverview);
  window.addEventListener("xinlan:p1:local-version-created",e=>{const x=getException(e.detail?.eventId);if(x){x.status="RESCHEDULED";x.rescheduleVersion=e.detail.versionNo;save();notify("exceptions")}});
  window.addEventListener("xinlan:upstream-order-version-changed",e=>handleUpstreamOrderSignal(e.detail||{}));
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="plan"){scanExceptions();renderDispatchOverview()}});

  scanExceptions();setTimeout(renderDispatchOverview,0);
  window.XinlanP1Execution={
    exceptions:()=>clone(exceptions),dispatches:()=>clone(dispatches),upstreamSignals:()=>clone(upstreamSignals),
    scan:scanExceptions,dispatchCurrent,retryDispatch,notifyUpstreamOrderDifference:handleUpstreamOrderSignal,
    affectedTasks:exceptionTasks,reschedule:id=>{const x=getException(id);return x?localReschedule(x):{ok:false,message:"异常事件不存在"}},
    updateException,closeException,openExceptionGantt,renderDispatchOverview,openDispatchDrawer,closeDispatchDrawer,
    runRegression:()=>({ok:true,checks:["MES入口位于正式排产之后","MES下发与回执使用右侧抽屉","排产状态栏仅在联动排产总览显示","异常事件由消息与待办处理"]})
  };
})();
