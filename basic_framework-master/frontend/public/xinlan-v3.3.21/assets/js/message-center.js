(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("message-center"),root=host?.shadowRoot;
  if(!root)return;
  const $=id=>root.getElementById(id),$$=sel=>[...root.querySelectorAll(sel)];
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const exec=()=>window.XinlanP1Execution;
  const unlockRequests=()=>window.XinlanDebug?.execution?.unlockRequests?.()||[];
  try{localStorage.removeItem("xinlan_message_notice_reads_v1")}catch(_){}
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  /* ===== 站内公告：数据源为后端 sys_notice，已读状态存 sys_notice_read ===== */
  const token=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==="string")return value;if(value?.access_token)return value.access_token}catch(_){return raw}
    }
    return "";
  };
  async function api(path,options={}){
    const bearer=token();
    const response=await fetch(`/api/v1${path}`,{...options,credentials:"include",headers:{"Content-Type":"application/json",...(bearer?{Authorization:`Bearer ${bearer}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  // 公告正文由后台「公告管理」富文本编辑器写入，是 HTML；渲染前去掉脚本与事件属性。
  function sanitizeHtml(html){
    return String(html??"")
      .replace(/<\s*(script|style|iframe|object|embed)[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi,"")
      .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi,"")
      .replace(/(href|src)\s*=\s*("|')?\s*javascript:[^"'>\s]*/gi,"$1=\"#");
  }
  const plainText=html=>String(html??"").replace(/<[^>]*>/g," ").replace(/\s+/g," ").trim();
  let notices=[],readIds=new Set(),noticeError="",noticeLoading=false;
  async function loadNotices(){
    if(noticeLoading)return;
    noticeLoading=true;
    // Reload approvals even if the supervisor opens messages before the plan page.
    window.XinlanDebug?.execution?.refreshUnlockRequests?.().catch(error=>toast(`解锁审批读取失败：${error.message}`,"error"));
    try{
      const [page,reads]=await Promise.all([
        api("/system/notice/available?page_no=1&page_size=100"),
        api("/system/notice/read/ids").catch(()=>[])
      ]);
      notices=(page?.items)||[];
      readIds=new Set((reads||[]).map(Number));
      noticeError="";
    }catch(error){
      noticeError=error?.message||String(error);
      notices=[];
    }finally{
      noticeLoading=false;
      renderAll();
    }
  }
  async function markRead(noticeId){
    try{
      await api(`/system/notice/read/${noticeId}`,{method:"POST"});
      readIds.add(Number(noticeId));
      toast("公告已标为已读（记录在服务器，换设备一致）");
      renderAll();
      return true;
    }catch(error){toast(`标记失败：${error.message||error}`,"error");return false}
  }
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

  function formatMessageTime(value){
    if(!value||value==='—')return '—';
    const raw=String(value).trim();
    // Offset/Z timestamps are absolute instants. Legacy local strings mean Shanghai time.
    const iso=raw.replaceAll('/','-').replace(' ','T');
    if(!/^\d{4}-\d{2}-\d{2}(?:T|$)/.test(iso))return raw;
    const stamp=/^\d{4}-\d{2}-\d{2}$/.test(iso)?`${iso}T00:00:00+08:00`:
      /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso)?iso:`${iso}+08:00`;
    const date=new Date(stamp);
    if(!Number.isFinite(date.getTime()))return raw;
    return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(date);
  }
  function statusText(v){return({OPEN:"待处理",PROCESSING:"处理中",RESCHEDULED:"待确认局部重排",UNREAD:"未读",READ:"已读",RESOLVED:"已解决",CLOSED:"已关闭",PENDING:"待审批",APPROVED:"已批准",REJECTED:"已拒绝"})[v]||v||"—"}
  function riskText(v){return v==="HIGH"?"高风险":v==="MEDIUM"?"中风险":"低风险"}
  function typeText(v){return({DEVICE:"设备故障",MATERIAL:"物料延期",QUALITY:"质量冻结",CALENDAR:"临时停产",UPSTREAM:"上游订单差异",APPROVAL:"审批待办",DISPATCH:"MES下发",NOTICE:"站内通知",BULLETIN:"站内公告"})[v]||v||"系统事项"}
  function exceptions(){return exec()?.exceptions?.()||[]}
  function approvals(){
    return unlockRequests().map(x=>({
      id:x.requestNo||x.id||"UNLOCK",type:"APPROVAL",title:"计划解锁申请",source:"计划锁定",
      object:(x.chainNos||[]).join("、")||x.versionNo||"当前计划",level:"HIGH",owner:x.approver||"计划主管",status:x.status||"PENDING",
      updatedAt:x.approvedAt||x.rejectedAt||x.requestedAt||"—",detail:`${(x.chainNos||[]).join("、")||"关联计划"}；原因：${x.reason||"未填写"}`,
      suggestion:"前往联动排产总览审核解锁申请；审批前资源继续保持锁定。",raw:x
    }));
  }
  function notifications(){
    return notices.map(x=>{
      const bulletin=x.notice_type==="2";
      return {id:`NTC-${x.id}`,type:bulletin?"BULLETIN":"NOTICE",title:x.notice_title||"（无标题公告）",source:"公告管理（sys_notice）",object:`${bulletin?"公告":"通知"} #${x.id}`,level:bulletin?"MEDIUM":"LOW",status:readIds.has(Number(x.id))?"READ":"UNREAD",createdAt:x.updated_time||x.created_time||"—",text:plainText(x.notice_content||x.description),html:sanitizeHtml(x.notice_content||""),raw:x};
    });
  }
  function isDoneStatus(v){return ["CLOSED","RESOLVED","READ","APPROVED","REJECTED"].includes(v)}
  function actionableStatus(v){return ["OPEN","PROCESSING","RESCHEDULED","PENDING"].includes(v)}

  function normalizeException(x){return {key:`EX:${x.id}`,kind:"EXCEPTION",id:x.id,title:x.title,category:typeText(x.type),source:"生产异常",object:x.order||x.resourceName||x.resourceId||x.id,risk:x.risk||"MEDIUM",owner:x.owner||"待指派",status:x.status||"OPEN",time:x.updatedAt||x.createdAt||"—",detail:x.reason||"",suggestion:x.recommended||"",raw:x}}
  function normalizeApproval(x){return {key:`AP:${x.id}`,kind:"APPROVAL",id:x.id,title:x.title,subtitle:(x.raw?.chainNos||[]).join("、")||"关联计划待核对",category:"解锁审批",source:x.source,object:x.object,risk:x.level||"HIGH",owner:x.owner||"计划主管",status:x.status||"PENDING",time:x.updatedAt||"—",detail:x.detail||"",suggestion:x.suggestion||"",raw:x}}
  function normalizeNotice(x){return {key:`NT:${x.id}`,kind:"NOTICE",id:x.id,title:x.title,category:typeText(x.type),source:x.source||"公告管理",object:x.object||"—",risk:x.level||"LOW",owner:"—",status:x.status||"UNREAD",time:x.createdAt||"—",detail:x.text||"",html:x.html||"",suggestion:"公告内容由后台「公告管理」维护；本页只读，已读状态记录在服务器。",raw:x}}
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
    const errorRow=activeTab==="notifications"&&noticeError?`<tr><td colspan="8" class="empty-row">公告读取失败：${esc(noticeError)}</td></tr>`:"";
    const bodyHtml=rows.map(x=>`<tr class="${selectedKey===x.key?"selected":""}" data-msg-row="${esc(x.key)}"><td><div class="main">${esc(x.title)}</div><div class="sub" title="${esc(x.id)}">${esc(x.subtitle||x.id)}</div></td><td>${esc(x.category)}<div class="sub">${esc(x.source)}</div></td><td>${esc(x.object)}</td><td><span class="tag ${x.risk.toLowerCase()}">${riskText(x.risk)}</span></td><td>${esc(x.owner)}</td><td><span class="tag ${x.status.toLowerCase()}">${statusText(x.status)}</span></td><td title="北京时间">${esc(formatMessageTime(x.time))}</td><td><span class="link" data-msg-view="${esc(x.key)}">详情</span>${x.kind==="EXCEPTION"&&actionableStatus(x.status)?`<span class="link warn" data-msg-gantt="${esc(x.id)}">甘特定位</span>`:""}${x.kind==="NOTICE"&&x.status==="UNREAD"?`<span class="link" data-msg-read="${esc(x.id)}">标为已读</span>`:""}</td></tr>`).join("")||`<tr><td colspan="8" class="empty-row">当前没有符合条件的消息或待办</td></tr>`;
    $("msgBody").innerHTML=bodyHtml+errorRow;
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
    else if(x.kind==="NOTICE")actions=`${x.status==="UNREAD"?`<button class="btn primary" data-msg-read="${esc(x.id)}">标为已读</button>`:""}`;
    const detailBlock=x.kind==="NOTICE"&&x.html?`<div class="side-card"><b>公告正文</b><div class="notice-body">${x.html}</div></div>`:`<div class="side-card"><b>事项说明</b><p>${esc(x.detail||"暂无补充说明")}</p></div>`;
    $("msgSide").innerHTML=`<div class="side-title">${esc(x.title)}</div><div class="side-meta">${esc(x.id)} · ${esc(x.category)} · ${riskText(x.risk)}</div><div class="side-card"><b>业务对象与来源</b><p>${esc(x.object)} · ${esc(x.source)}</p></div>${detailBlock}<div class="side-card"><b>系统处理建议</b><p>${esc(x.suggestion||"请按业务流程处理并记录结果。")}</p></div>${tasks.length?`<div class="side-card"><b>受影响任务（${tasks.length}项）</b><div class="task-list">${tasks.map(t=>`<div class="task-item"><b>${esc(t.id)} · ${esc(t.order||"")} / ${esc(t.batchNo||"")}</b><span>${esc(t.process||"")} · ${esc(t.machine||"未分配")} · ${esc(t.start||"待排")}</span></div>`).join("")}</div></div>`:""}<div class="side-card"><b>责任与状态</b><p>${esc(x.owner)} · ${statusText(x.status)} · ${esc(formatMessageTime(x.time))}（北京时间）</p></div><div class="side-actions">${actions}</div>`;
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
  function readNotice(id){const raw=String(id||"").replace(/^NTC-/,"");if(!/^\d+$/.test(raw))return toast("公告编号无效","error");return markRead(raw)}

  root.addEventListener("click",e=>{
    const tab=e.target.closest("[data-msg-tab]");if(tab){activeTab=tab.dataset.msgTab;$$('[data-msg-tab]').forEach(x=>x.classList.toggle("active",x===tab));selectedKey="";return renderAll()}
    let el;if((el=e.target.closest("[data-msg-row]")))return select(el.dataset.msgRow);if((el=e.target.closest("[data-msg-view]")))return select(el.dataset.msgView);if((el=e.target.closest("[data-msg-start]")))return startException(el.dataset.msgStart);if((el=e.target.closest("[data-msg-gantt]")))return openGantt(el.dataset.msgGantt);if((el=e.target.closest("[data-msg-reschedule]")))return reschedule(el.dataset.msgReschedule);if((el=e.target.closest("[data-msg-resolve-ex]")))return resolveException(el.dataset.msgResolveEx);if((el=e.target.closest("[data-msg-route]"))){const row=findRow(el.dataset.msgRoute);if(row)routeRow(row);return}if((el=e.target.closest("[data-msg-read]")))return readNotice(el.dataset.msgRead);
  });
  $("msgSearch").addEventListener("input",renderAll);["msgRiskFilter","msgStatusFilter"].forEach(id=>$(id).addEventListener("change",renderAll));
  $("msgBackBtn").onclick=()=>window.XinlanModuleRegistry?.back?.();
  $("msgReadAllBtn").onclick=async()=>{
    const unread=notifications().filter(x=>x.status==="UNREAD");
    if(!unread.length)return toast("当前没有未读公告");
    let done=0;
    for(const row of unread){if(await markRead(String(row.id).replace(/^NTC-/,"")))done++}
    toast(`已标为已读 ${done}/${unread.length} 条公告`);
  };
  $("msgRefreshBtn").onclick=()=>{exec()?.scan?.();loadNotices();toast("消息与待办已刷新（公告取自后端）");renderAll()};
  const bell=document.getElementById("noticeBell");
  bell?.addEventListener("click",e=>{e.preventDefault();e.stopImmediatePropagation();window.XinlanModuleRegistry?.show?.("message-center");exec()?.scan?.();loadNotices();renderAll()},true);
  bell?.setAttribute("title","消息与待办");
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="message-center"){exec()?.scan?.();loadNotices();renderAll()}});
  ["xinlan:message-center-data-changed","xinlan:audit-log","xinlan:customer-master-changed","xinlan:permission-changed","xinlan:mes-dispatch-data-changed"].forEach(name=>window.addEventListener(name,()=>setTimeout(renderAll,30)));
  renderAll();loadNotices();window.XinlanMessageCenter={open:()=>window.XinlanModuleRegistry?.show?.("message-center"),refresh:renderAll,reload:loadNotices,counts};
})();
