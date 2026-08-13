(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("message-center"),root=host?.shadowRoot;
  if(!root)return;
  const $=id=>root.getElementById(id),$$=sel=>[...root.querySelectorAll(sel)];
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const exec=()=>window.XinlanP1Execution;
  const unlockRequests=()=>window.XinlanDebug?.execution?.unlockRequests?.()||[];
  const READ_KEY="xinlan_message_notice_reads_v1";
  let readIds;try{readIds=new Set(JSON.parse(localStorage.getItem(READ_KEY)||"[]"))}catch(_){readIds=new Set()}
  const saveReads=()=>localStorage.setItem(READ_KEY,JSON.stringify([...readIds]));
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  let activeTab="todo",selectedKey="",dialogSave=null;

  function toast(text,type="success"){
    const el=$("msgToast");el.textContent=text;el.className=`msg-toast show ${type}`;
    setTimeout(()=>el.className="msg-toast",1900);
  }
  function openDialog(title,html,onSave,confirm="确定"){
    $("msgDialogTitle").textContent=title;$("msgDialogBody").innerHTML=html;
    $("msgDialogConfirm").textContent=confirm;$("msgDialogConfirm").style.display=onSave?"inline-flex":"none";
    dialogSave=onSave||null;$("msgDialogMask").classList.add("open");
  }
  function closeDialog(){dialogSave=null;$("msgDialogMask").classList.remove("open")}
  $("msgDialogClose").onclick=$("msgDialogCancel").onclick=closeDialog;
  $("msgDialogMask").addEventListener("click",e=>{if(e.target===$("msgDialogMask"))closeDialog()});
  $("msgDialogConfirm").onclick=()=>{if(!dialogSave)return closeDialog();const fn=dialogSave;const ok=fn();if(ok!==false)closeDialog()};

  function statusText(v){return({OPEN:"待处理",PROCESSING:"处理中",RESCHEDULED:"待确认局部重排",UNREAD:"未读",READ:"已读",RESOLVED:"已解决",CLOSED:"已关闭",PENDING:"待审批",APPROVED:"已批准",REJECTED:"已拒绝"})[v]||v||"—"}
  function riskText(v){return v==="HIGH"?"高风险":v==="MEDIUM"?"中风险":"低风险"}
  function typeText(v){return({DEVICE:"设备故障",MATERIAL:"物料延期",QUALITY:"质量冻结",CALENDAR:"临时停产",UPSTREAM:"上游订单差异",APPROVAL:"审批待办",DISPATCH:"MES下发"})[v]||v||"系统事项"}
  function exceptions(){return exec()?.exceptions?.()||[]}
  function approvals(){
    return unlockRequests().map(x=>({
      id:x.requestNo||x.id||"UNLOCK",type:"APPROVAL",title:`计划解锁申请 ${x.requestNo||""}`,source:"计划锁定",
      object:x.versionNo||"当前计划",level:"HIGH",owner:x.approver||"计划主管",status:x.status||"PENDING",
      updatedAt:x.approvedAt||x.rejectedAt||x.requestedAt||"—",detail:`${(x.chainNos||[]).join("、")||"关联计划"}；原因：${x.reason||"未填写"}`,
      suggestion:"前往联动排产总览审核解锁申请；审批前资源继续保持锁定。",raw:x
    }));
  }
  function notifications(){
    const dispatches=exec()?.dispatches?.()||[];
    return dispatches.slice(0,30).map(x=>{
      const id=`NOTICE-${x.id}`,failed=Number(x.failedCount||0),status=readIds.has(id)?"READ":"UNREAD";
      return {id,type:"DISPATCH",title:failed?`MES下发存在${failed}项失败任务`:`MES已接收计划 ${x.versionNo||""}`,source:"联动排产总览",object:x.versionNo||x.id,level:failed?"HIGH":"LOW",status,createdAt:x.receivedAt||x.sentAt||"—",text:failed?`下发批次${x.id}已成功${x.successCount||0}项、失败${failed}项，可返回联动排产总览重试失败任务。`:`下发批次${x.id}已由MES接收，共${x.taskCount||0}项任务。`,raw:x};
    });
  }
  function isDoneStatus(v){return ["CLOSED","RESOLVED","READ","APPROVED","REJECTED"].includes(v)}
  function actionableStatus(v){return ["OPEN","PROCESSING","RESCHEDULED","PENDING"].includes(v)}

  function normalizeException(x){return {key:`EX:${x.id}`,kind:"EXCEPTION",id:x.id,title:x.title,category:typeText(x.type),source:"生产异常",object:x.order||x.resourceName||x.resourceId||x.id,risk:x.risk||"MEDIUM",owner:x.owner||"待指派",status:x.status||"OPEN",time:x.updatedAt||x.createdAt||"—",detail:x.reason||"",suggestion:x.recommended||"",raw:x}}
  function normalizeApproval(x){return {key:`AP:${x.id}`,kind:"APPROVAL",id:x.id,title:x.title,category:"解锁审批",source:x.source,object:x.object,risk:x.level||"HIGH",owner:x.owner||"计划主管",status:x.status||"PENDING",time:x.updatedAt||"—",detail:x.detail||"",suggestion:x.suggestion||"",raw:x}}
  function normalizeNotice(x){return {key:`NT:${x.id}`,kind:"NOTICE",id:x.id,title:x.title,category:"系统通知",source:x.source||"系统",object:x.object||"—",risk:x.level||"LOW",owner:"—",status:x.status||"UNREAD",time:x.createdAt||"—",detail:x.text||"",suggestion:"通知用于告知MES下发结果；失败事项请返回联动排产总览处理。",raw:x}}
  function allRows(){return [...exceptions().map(normalizeException),...approvals().map(normalizeApproval),...notifications().map(normalizeNotice)]}
  function rowsForTab(){
    const all=allRows();
    if(activeTab==="exceptions")return all.filter(x=>x.kind==="EXCEPTION"&&!isDoneStatus(x.status));
    if(activeTab==="approvals")return all.filter(x=>x.kind==="APPROVAL"&&!isDoneStatus(x.status));
    if(activeTab==="notifications")return all.filter(x=>x.kind==="NOTICE"&&!isDoneStatus(x.status));
    if(activeTab==="done")return all.filter(x=>isDoneStatus(x.status));
    return all.filter(x=>x.kind!=="NOTICE"&&actionableStatus(x.status));
  }
  function filteredRows(){
    const q=($("msgSearch").value||"").trim().toLowerCase(),risk=$("msgRiskFilter").value,status=$("msgStatusFilter").value;
    return rowsForTab().filter(x=>(!q||`${x.id} ${x.title} ${x.category} ${x.source} ${x.object} ${x.detail}`.toLowerCase().includes(q))&&(!risk||x.risk===risk)&&(!status||x.status===status));
  }
  function counts(){
    const ex=exceptions(),aps=approvals(),ns=notifications();
    return {exceptions:ex.filter(x=>!isDoneStatus(x.status)).length,approvals:aps.filter(x=>!isDoneStatus(x.status)).length,high:[...ex.map(normalizeException),...aps.map(normalizeApproval)].filter(x=>actionableStatus(x.status)&&x.risk==="HIGH").length,unread:ns.filter(x=>x.status==="UNREAD").length,todo:[...ex.map(normalizeException),...aps.map(normalizeApproval)].filter(x=>actionableStatus(x.status)).length};
  }
  function updateBadge(){const c=counts(),total=c.todo+c.unread,badge=document.querySelector(".topbar .notice-count");if(badge){badge.textContent=String(total);badge.style.display=total?"":"none";badge.title=`待处理${c.todo}项，未读通知${c.unread}条`}}
  function renderMetrics(){
    const c=counts();
    $("msgMetrics").innerHTML=[["办",c.todo,"待处理事项","orange"],["高",c.high,"高风险待办","red"],["审",c.approvals,"待审批事项",c.approvals?"orange":"green"],["信",c.unread,"未读通知",c.unread?"":"green"]].map(x=>`<div class="metric"><i class="${x[3]}">${x[0]}</i><div><b>${x[1]}</b><span>${x[2]}</span></div></div>`).join("");
    $("msgTodoCount").textContent=c.todo;$("msgExceptionCount").textContent=c.exceptions;$("msgApprovalCount").textContent=c.approvals;$("msgNoticeCount").textContent=c.unread;updateBadge();
  }
  function renderTable(){
    const rows=filteredRows();$("msgVisibleCount").textContent=`当前 ${rows.length} 条`;
    $("msgBody").innerHTML=rows.map(x=>`<tr class="${selectedKey===x.key?"selected":""}" data-msg-row="${esc(x.key)}"><td><div class="main">${esc(x.title)}</div><div class="sub">${esc(x.id)}</div></td><td>${esc(x.category)}<div class="sub">${esc(x.source)}</div></td><td>${esc(x.object)}</td><td><span class="tag ${x.risk.toLowerCase()}">${riskText(x.risk)}</span></td><td>${esc(x.owner)}</td><td><span class="tag ${x.status.toLowerCase()}">${statusText(x.status)}</span></td><td>${esc(x.time)}</td><td><span class="link" data-msg-view="${esc(x.key)}">详情</span>${x.kind==="EXCEPTION"&&actionableStatus(x.status)?`<span class="link warn" data-msg-gantt="${esc(x.id)}">甘特定位</span>`:""}${x.kind==="NOTICE"&&x.status==="UNREAD"?`<span class="link" data-msg-read="${esc(x.id)}">标为已读</span>`:""}</td></tr>`).join("")||`<tr><td colspan="8" class="empty-row">当前没有符合条件的消息或待办</td></tr>`;
    renderSide();
  }
  function findRow(key){return allRows().find(x=>x.key===key)||null}
  function taskRows(x){return x.kind==="EXCEPTION"?(exec()?.affectedTasks?.(x.id)||[]):[]}
  function routeRow(row){
    if(row.kind==="APPROVAL"){window.XinlanModuleRegistry?.show?.("plan");setTimeout(()=>window.XinlanDebug?.execution?.showUnlockApprovals?.(),0);return}
    if(row.kind==="NOTICE"){window.XinlanModuleRegistry?.show?.("plan");setTimeout(()=>{window.XinlanDebug?.openWorkshop?.("overview");setTimeout(()=>document.getElementById("mesDispatchDrawerBtn")?.click(),0)},0);return}
    window.XinlanModuleRegistry?.show?.("system-settings");
  }
  function renderSide(){
    const x=findRow(selectedKey);if(!x){$("msgSide").innerHTML='<div class="msg-empty">选择一条消息或待办查看详情</div>';return}
    const tasks=taskRows(x);let actions="";
    if(x.kind==="EXCEPTION")actions=`${x.status==="OPEN"?`<button class="btn" data-msg-start="${esc(x.id)}">开始处理</button>`:""}${tasks.length?`<button class="btn" data-msg-gantt="${esc(x.id)}">进入甘特调整</button><button class="btn primary" data-msg-reschedule="${esc(x.id)}">生成局部重排</button>`:""}${!isDoneStatus(x.status)?`<button class="btn" data-msg-resolve-ex="${esc(x.id)}">标记已解决</button>`:""}`;
    else if(x.kind==="APPROVAL")actions=`<button class="btn primary" data-msg-route="${esc(x.key)}">前往解锁审批</button>`;
    else if(x.kind==="NOTICE")actions=`${x.status==="UNREAD"?`<button class="btn" data-msg-read="${esc(x.id)}">标为已读</button>`:""}<button class="btn primary" data-msg-route="${esc(x.key)}">查看MES下发</button>`;
    $("msgSide").innerHTML=`<div class="side-title">${esc(x.title)}</div><div class="side-meta">${esc(x.id)} · ${esc(x.category)} · ${riskText(x.risk)}</div><div class="side-card"><b>业务对象与来源</b><p>${esc(x.object)} · ${esc(x.source)}</p></div><div class="side-card"><b>事项说明</b><p>${esc(x.detail||"暂无补充说明")}</p></div><div class="side-card"><b>系统处理建议</b><p>${esc(x.suggestion||"请按业务流程处理并记录结果。")}</p></div>${tasks.length?`<div class="side-card"><b>受影响任务（${tasks.length}项）</b><div class="task-list">${tasks.map(t=>`<div class="task-item"><b>${esc(t.id)} · ${esc(t.order||"")} / ${esc(t.batchNo||"")}</b><span>${esc(t.process||"")} · ${esc(t.machine||"未分配")} · ${esc(t.start||"待排")}</span></div>`).join("")}</div></div>`:""}<div class="side-card"><b>责任与状态</b><p>${esc(x.owner)} · ${statusText(x.status)} · ${esc(x.time)}</p></div><div class="side-actions">${actions}</div>`;
  }
  function renderAll(){renderMetrics();renderTable()}
  function select(key){selectedKey=key;renderTable()}
  function startException(id){exec()?.updateException?.(id,{status:"PROCESSING",owner:"计划员01",startedAt:now()});toast("异常已进入处理中");renderAll()}
  function openGantt(id){const r=exec()?.openExceptionGantt?.(id);if(!r?.ok)return toast(r?.message||"无法定位甘特任务","error");toast(`已定位${r.taskIds.length}项受影响任务`)}
  function reschedule(id){
    const x=exceptions().find(e=>e.id===id),tasks=exec()?.affectedTasks?.(id)||[];
    openDialog("生成异常局部重排",`<div class="dialog-grid"><span>异常事件</span><b>${esc(id)}</b><span>异常事项</span><b>${esc(x?.title||"")}</b><span>受影响任务</span><b>${tasks.length}项</b><span>调整原则</span><b>只调整受影响且未完工任务</b></div><div class="dialog-note">生成后进入新的局部重排版本，不直接覆盖已锁定或已下发计划；仍需完成甘特检查、正式排产与MES下发。</div>`,()=>{const r=exec()?.reschedule?.(id);if(!r?.ok){toast(r?.message||"局部重排失败","error");return false}toast(`已生成局部重排 ${r.version?.versionNo||""}`);renderAll();return true},"确认生成");
  }
  function resolveException(id){openDialog("关闭异常事件",`<p>请确认异常来源条件已经解除，并填写处理结果。</p><textarea id="msgResolveNote" style="width:100%;height:88px;border:1px solid #dcdfe6;border-radius:5px;padding:8px" placeholder="例如：故障设备已复机，受影响任务已生成局部重排"></textarea>`,()=>{const note=$("msgResolveNote").value.trim();if(!note){toast("请填写处理结果","error");return false}exec()?.closeException?.(id,note);toast("异常事件已关闭");renderAll();return true},"确认关闭")}
  function readNotice(id){readIds.add(id);saveReads();toast("通知已标为已读");renderAll()}

  root.addEventListener("click",e=>{
    const tab=e.target.closest("[data-msg-tab]");if(tab){activeTab=tab.dataset.msgTab;$$('[data-msg-tab]').forEach(x=>x.classList.toggle("active",x===tab));selectedKey="";return renderAll()}
    let el;if((el=e.target.closest("[data-msg-row]")))return select(el.dataset.msgRow);if((el=e.target.closest("[data-msg-view]")))return select(el.dataset.msgView);if((el=e.target.closest("[data-msg-start]")))return startException(el.dataset.msgStart);if((el=e.target.closest("[data-msg-gantt]")))return openGantt(el.dataset.msgGantt);if((el=e.target.closest("[data-msg-reschedule]")))return reschedule(el.dataset.msgReschedule);if((el=e.target.closest("[data-msg-resolve-ex]")))return resolveException(el.dataset.msgResolveEx);if((el=e.target.closest("[data-msg-route]"))){const row=findRow(el.dataset.msgRoute);if(row)routeRow(row);return}if((el=e.target.closest("[data-msg-read]")))return readNotice(el.dataset.msgRead);
  });
  $("msgSearch").addEventListener("input",renderAll);["msgRiskFilter","msgStatusFilter"].forEach(id=>$(id).addEventListener("change",renderAll));
  $("msgBackBtn").onclick=()=>window.XinlanModuleRegistry?.back?.();
  $("msgReadAllBtn").onclick=()=>{const rows=notifications().filter(x=>x.status==="UNREAD");rows.forEach(x=>readIds.add(x.id));saveReads();toast(`已处理${rows.length}条通知`);renderAll()};
  $("msgRefreshBtn").onclick=()=>{exec()?.scan?.();toast("消息与待办已刷新");renderAll()};
  const bell=document.getElementById("noticeBell");
  bell?.addEventListener("click",e=>{e.preventDefault();e.stopImmediatePropagation();window.XinlanModuleRegistry?.show?.("message-center");exec()?.scan?.();renderAll()},true);
  bell?.setAttribute("title","消息与待办");
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="message-center"){exec()?.scan?.();renderAll()}});
  ["xinlan:message-center-data-changed","xinlan:audit-log","xinlan:customer-master-changed","xinlan:permission-changed","xinlan:mes-dispatch-data-changed"].forEach(name=>window.addEventListener(name,()=>setTimeout(renderAll,30)));
  renderAll();window.XinlanMessageCenter={open:()=>window.XinlanModuleRegistry?.show?.("message-center"),refresh:renderAll,counts};
})();
