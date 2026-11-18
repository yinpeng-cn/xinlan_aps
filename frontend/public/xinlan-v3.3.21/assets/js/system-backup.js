(function(){
  "use strict";
  // 本页的后端能力边界（页面文案必须与之一致）：
  //   备份是真的 —— 后端调 pg_dump --format=custom 整库归档，落在服务器 backend/backups/；
  //   恢复演练在隔离数据库真实恢复并核验，结束后清理临时库；
  //   没有一键回滚。真正恢复要停服、建空库、pg_restore 再核对，属数据库层操作。
  const host=window.XinlanModuleRegistry?.getHost("system-settings");
  const root=host?.shadowRoot;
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
  function headers(extra){return {...(extra||{}),...(token()?{Authorization:`Bearer ${token()}`}:{})}}
  async function api(path,options={}){
    const response=await fetch(`/api/v1${path}`,{method:options.method||"GET",credentials:"include",...options,headers:headers(options.body?{"Content-Type":"application/json"}:undefined)});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    if(body.success===false)throw new Error(body.msg||"操作失败");
    return body;
  }
  // sys_log 的 created_time 是裸本地时间字符串，直接被 new Date() 当 UTC 解析会差 8 小时，按字符串切分取值；
  // 表里的 started_at/drill_at 则是带 Z 的 UTC，必须转本地，否则备份时间比实际早 8 小时。
  const pad2=n=>String(n).padStart(2,"0");
  const timeText=value=>{
    if(value===null||value===undefined||value==="")return "—";
    const raw=String(value);
    const matched=raw.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/);
    if(!matched)return raw;
    const sliced=`${matched[1]}-${matched[2]}-${matched[3]} ${matched[4]}:${matched[5]}:${matched[6]}`;
    if(!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(raw))return sliced;
    const date=new Date(raw);
    if(Number.isNaN(date.getTime()))return sliced;
    return `${date.getFullYear()}-${pad2(date.getMonth()+1)}-${pad2(date.getDate())} ${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
  };
  const TYPE_TEXT={MANUAL:"手动",AUTO:"自动"};
  const STATUS_TEXT={SUCCESS:"成功",RUNNING:"进行中",FAILED:"失败",EXPIRED:"已过期"};
  const STATUS_CLASS={SUCCESS:"success",RUNNING:"running",FAILED:"failed",EXPIRED:"normal"};
  function toast(text,isError){
    const el=$("backupToast");if(!el)return;
    el.textContent=text;el.classList.add("show");
    if(isError)el.dataset.error="1";else delete el.dataset.error;
    setTimeout(()=>{el.classList.remove("show");delete el.dataset.error},3200);
  }
  let pollTimer=null;
  const state={items:[],latestSuccess:null,latestDrill:null,policy:null,loading:false,busy:false,error:""};

  async function load(){
    if(state.loading)return;
    state.loading=true;
    try{
      const body=await api("/xinlan/integration/backups?limit=100");
      const data=body.data||{};
      state.items=Array.isArray(data.items)?data.items:[];
      state.latestSuccess=data.latest_success||null;
      state.latestDrill=data.latest_drill||null;
      state.policy=data.policy||null;
      state.error="";
    }catch(error){
      state.items=[];state.latestSuccess=null;state.latestDrill=null;state.policy=null;
      state.error=error.message||"接口不可用";
    }finally{
      state.loading=false;render();clearTimeout(pollTimer);
      if(state.items.some(row=>row.drill_status==='RUNNING'))pollTimer=setTimeout(load,1500);
    }
  }

  function renderPolicy(){
    const policy=state.policy;
    const frequency=$("backupFrequency"),time=$("backupTime"),keep=$("backupKeepCount"),next=$("backupNextRunText");
    if(frequency&&policy)frequency.value=policy.frequency||"daily";
    if(time&&policy)time.value=policy.time||"02:30";
    if(keep&&policy)keep.value=String(policy.keep_count??7);
    if(next)next.textContent=policy
      ?`${policy.frequency_text} ${policy.time} 自动备份（下次 ${timeText(policy.next_run)}）；最多保留 ${policy.keep_count} 个成功归档，超出的删文件并把记录标为已过期。策略保存后自动重新登记任务。每周为周一，每月为1日，时间按北京时间。`
      :"策略读取失败，请刷新页面。";
    const drill=$("backupDrillText");
    if(drill){
      const row=state.latestDrill;
      const result=row?.drill_result;
      if(result){
        const stages={QUEUED:'排队中',PRECHECK:'校验归档',CREATING:'创建隔离数据库',RESTORING:'正在恢复数据',CHECKING:'核对恢复数据',FINISHED:'已结束'};
        drill.textContent=`${timeText(row.drill_at)} · ${row.drill_status==='RUNNING'?'进行中':row.drill_status==='OK'?'通过':'未通过'} · ${row.backup_no}\n${stages[result.stage]||result.stage}\n${(result.checks||[]).join('；')}${result.table_count!=null?`\n核验${result.table_count}张表、${result.row_count}行`:''}${result.error?`\n${result.error}`:''}${result.warnings?.length?`\n注意：${result.warnings.join('；')}`:''}\n${result.cleanup?'临时库已清理':row.drill_status==='RUNNING'?'演练完成后自动清理':'临时库清理未确认'}`;
      }else drill.textContent=row
        ?`历史归档校验（未实际恢复）\n${timeText(row.drill_at)} · ${row.drill_status==="OK"?"通过":"未通过"} · ${row.backup_no}\n${row.drill_message||""}`
        :"尚未执行恢复演练";
      drill.style.whiteSpace="pre-line";
    }
  }

  function render(){
    const body=$("backupBody");
    if(!body)return;
    renderPolicy();
    if(state.error){
      body.innerHTML=`<tr><td colspan="9" class="empty">备份档案加载失败：${esc(state.error)}</td></tr>`;
    }else if(!state.items.length){
      body.innerHTML=`<tr><td colspan="9" class="empty">${state.loading?"正在读取备份档案…":"尚未创建备份"}</td></tr>`;
    }else{
      body.innerHTML=state.items.map(row=>{
        const cls=STATUS_CLASS[row.status]||"normal";
        const canDownload=row.status==="SUCCESS"&&row.file_exists;
        const actions=[
          canDownload?`<span class="action" data-backup-download="${row.id}">下载</span>`:`<span class="sub">${row.status==="SUCCESS"?"文件已不在磁盘":"—"}</span>`,
          row.status==="SUCCESS"?`<span class="action" data-backup-drill="${row.id}">恢复演练</span>`:""
        ].filter(Boolean).join("");
        return `<tr><td class="code">${esc(row.backup_no)}<div class="sub">${esc(row.db_name||"")} · ${esc(row.object_count??"—")} 个对象 / ${esc(row.table_count??"—")} 张表</div></td>`
          +`<td>${esc(timeText(row.started_at))}<div class="sub">耗时 ${esc(row.duration_seconds??"—")}s</div></td>`
          +`<td>${esc(TYPE_TEXT[row.backup_type]||row.backup_type||"—")}</td>`
          +`<td>${esc(row.operator_name||"—")}</td>`
          +`<td class="sub">${esc(row.rule_version||"—")}</td>`
          +`<td class="sub">${esc(row.plan_version||"—")}</td>`
          +`<td>${esc(row.size_text||"—")}</td>`
          +`<td><span class="tag ${cls}">${esc(STATUS_TEXT[row.status]||row.status||"—")}</span><div class="sub">${esc(row.message||"")}</div></td>`
          +`<td>${actions||"—"}</td></tr>`;
      }).join("");
    }
    window.XinlanPermissions?.apply?.();
    const unavailable=Boolean(state.error)||!state.policy;
    for(const id of ["createBackupBtn","saveBackupPolicyBtn"]){
      const button=$(id);
      if(button)button.disabled=unavailable||state.busy;
    }
    const running=state.items.some(row=>row.drill_status==='RUNNING');
    const drillButton=$('runDrillBtn');if(drillButton)drillButton.disabled=unavailable||running||!state.latestSuccess;
    root.querySelectorAll('[data-backup-drill]').forEach(el=>{el.style.pointerEvents=running?'none':'';el.setAttribute('aria-disabled',String(running));});
  }

  async function createBackup(){
    if(state.busy)return;
    state.busy=true;
    const btn=$("createBackupBtn");
    if(btn){btn.disabled=true;btn.textContent="正在备份…"}
    toast("正在调用 pg_dump 生成整库归档，请稍候…");
    try{
      const body=await api("/xinlan/integration/backup",{method:"POST"});
      // 点按钮这一步已由 p0-operations.js 的跨模块审计捕获记入 sys_log，这里不重复记。
      toast(`${body.msg||"备份已完成"}${body.data?.size_text?`（${body.data.size_text}）`:""}`);
    }catch(error){
      toast(`备份失败：${error.message}`,true);
    }finally{
      state.busy=false;
      if(btn){btn.disabled=false;btn.textContent="创建当前备份"}
      await load();
    }
  }

  async function downloadBackup(id){
    const row=state.items.find(item=>String(item.id)===String(id));
    toast(`正在下载 ${row?.file_name||""}…`);
    try{
      const response=await fetch(`/api/v1/xinlan/integration/backup/${encodeURIComponent(id)}/download`,{credentials:"include",headers:headers()});
      if(!response.ok){const body=await response.json().catch(()=>({}));throw new Error(body.detail||body.msg||`请求失败（${response.status}）`)}
      const blob=await response.blob(),url=URL.createObjectURL(blob),a=document.createElement("a");
      a.href=url;a.download=row?.file_name||`xinlan_backup_${id}.dump`;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),800);
      window.XinlanAudit?.log?.("下载备份归档",row?.backup_no||String(id),{module:"备份与恢复",risk:"MEDIUM",detail:`${row?.size_text||""} ${row?.sha256?`SHA256 ${String(row.sha256).slice(0,12)}…`:""}`});
      toast(`${row?.file_name||"归档"} 已开始下载`);
    }catch(error){toast(`下载失败：${error.message}`,true)}
  }

  async function runDrill(id){
    const target=id??state.latestSuccess?.id;
    if(!target){toast("还没有可演练的备份：请先创建一次备份",true);return}
    const btn=$("runDrillBtn");
    if(state.items.some(row=>row.drill_status==='RUNNING')){toast('已有恢复演练正在执行',true);return}
    if(btn)btn.disabled=true;
    toast("正在启动隔离数据库真实恢复演练…");
    try{
      const body=await api(`/xinlan/integration/backup/${encodeURIComponent(target)}/verify`,{method:"POST"});
      toast(body.msg||"恢复演练已启动");
    }catch(error){
      toast(`恢复演练未通过：${error.message}`,true);
    }finally{
      if(btn)btn.disabled=false;
      await load();
    }
  }

  async function savePolicy(){
    const frequency=$("backupFrequency")?.value||"daily";
    const time=$("backupTime")?.value||"";
    const keepCount=Number($("backupKeepCount")?.value||0);
    if(!/^([01]?\d|2[0-3]):[0-5]\d$/.test(time)){toast("执行时间请填 HH:MM（24 小时制）",true);return}
    if(!(keepCount>=1&&keepCount<=365)){toast("保留版本数应在 1~365 之间",true);return}
    const btn=$("saveBackupPolicyBtn");
    if(btn)btn.disabled=true;
    try{
      const body=await api("/xinlan/integration/backup/policy",{method:"PUT",body:JSON.stringify({frequency,time,keep_count:keepCount})});
      toast(body.msg||"策略已保存");
      await load();
    }catch(error){
      toast(`保存失败：${error.message}`,true);
    }finally{
      if(btn)btn.disabled=false;
    }
  }

  // 模块每次被打开都会把模板重新克隆进 shadow root，事件绑在旧节点上会随节点失效，
  // 所以统一用根节点事件委托，并用模块级标记防止重复挂载。
  let delegated=false;
  function bind(){
    if(delegated)return;
    delegated=true;
    root.addEventListener("click",event=>{
      const download=event.target.closest?.("[data-backup-download]");
      if(download){downloadBackup(download.dataset.backupDownload);return}
      const drill=event.target.closest?.("[data-backup-drill]");
      if(drill){runDrill(drill.dataset.backupDrill);return}
      if(event.target.closest?.("#createBackupBtn")){createBackup();return}
      if(event.target.closest?.("#saveBackupPolicyBtn")){savePolicy();return}
      if(event.target.closest?.("#runDrillBtn")){runDrill();return}
    });
  }

  window.XinlanSystemBackup={refresh:load,state:()=>({...state,items:[...state.items]})};
  window.addEventListener("xinlan:module-changed",event=>{if(event.detail?.name==="system-settings")load()});
  bind();
  render();
  load();
})();
