(function(){
  "use strict";
  const STORAGE_KEY="xinlan-rule-governance-v1";
  const LOCK_KEY="xinlan-lock-policy-v1";
  const host=window.XinlanModuleRegistry?.getHost?.("system-settings"),root=host?.shadowRoot;
  if(!root||!window.XinlanAPSPolicy)return;
  const clone=value=>JSON.parse(JSON.stringify(value));
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false});
  const safeStorage=(()=>{try{const x=window.localStorage,k="__xinlan_gov_probe__";x.setItem(k,"1");x.removeItem(k);return x}catch(_){const m={};return{getItem:k=>m[k]||null,setItem:(k,v)=>m[k]=String(v),removeItem:k=>delete m[k]}}})();
  function loadState(){
    try{const raw=safeStorage.getItem(STORAGE_KEY);if(raw)return JSON.parse(raw)}catch(_){}
    const active=window.XinlanAPSPolicy.getConfig();
    return {activeVersion:active.version,draft:null,versions:[{version:active.version,status:"PUBLISHED",publishedAt:active.savedAt||now(),publishedBy:"系统初始化",source:"基线规则",config:clone(active),trial:null}],seq:1};
  }
  let state=loadState();
  // 页面首次打开时不使用浏览器缓存中的旧草稿决定按钮状态，
  // 必须等后端 draft/published 状态读取完成后再开放试算和发布。
  let backendReady=false;
  function authToken(){
    for(const storage of [window.localStorage,window.sessionStorage]){const raw=storage.getItem("access_token");if(!raw)continue;try{const value=JSON.parse(raw);return typeof value==="string"?value:(value?.access_token||raw)}catch(_){return raw}}
    return "";
  }
  async function readBackendRules(){
    const headers={},token=authToken();if(token)headers.Authorization=`Bearer ${token}`;
    const response=await fetch("/api/v1/system/param/list?page_no=1&page_size=100",{headers,credentials:"include"});
    if(!response.ok)throw new Error(`读取排产规则失败（${response.status}）`);
    const body=await response.json(),row=((body.data||{}).items||[]).find(item=>item.config_key==="xinlan_operational_rules");
    if(!row?.config_value)return null;
    return {row,rules:JSON.parse(row.config_value)};
  }
  const publishedDoc=(rules)=>rules?.published&&typeof rules.published==="object"?rules.published:(rules||{});
  async function persistBackendPolicy(config,settingsPayload=null,replace=false){
    const current=await readBackendRules();
    const currentRules=current?.rules||{};
    const remoteVersion=publishedDoc(currentRules).policy?.version;
    if(remoteVersion&&remoteVersion!==state.activeVersion)throw new Error("生效规则已被其他会话修改，请重新进入系统设置后操作");
    const draftPayload=settingsPayload||{};
    const published={...(replace?{}:publishedDoc(currentRules)),...draftPayload,policy:clone(config)};
    delete published.customerRegions;
    // 系统设置表单使用驼峰字段，后端运行规则使用下划线字段；发布时统一转换，
    // 防止草稿能在页面显示但固定映射、客户等级等没有进入 published。
    if(Array.isArray(draftPayload.fixedMappings))published.fixed_mappings=clone(draftPayload.fixedMappings);
    if(Array.isArray(draftPayload.customerLevels))published.customer_levels=clone(draftPayload.customerLevels);
    if(Array.isArray(draftPayload.customerRegions))published.customer_regions=clone(draftPayload.customerRegions);
    ["batch","lock","resource","schedule"].forEach(section=>{if(draftPayload[section])published[section]=clone(draftPayload[section]);});
    // 历史快照写服务器；跨设备回滚必须恢复全部运行区段，不能只复制policy。
    const previous=publishedDoc(currentRules),history=[...(currentRules.history||[])];
    if(previous.policy&&!history.some(row=>row.version===previous.policy.version))history.push({version:previous.policy.version,config:clone(previous.policy),settingsPayload:clone(previous),publishedAt:previous.policy.savedAt||now(),publishedBy:"系统设置",source:"发布前完整快照"});
    history.push({version:config.version,config:clone(config),settingsPayload:clone(published),publishedAt:config.savedAt||now(),publishedBy:"系统管理员",source:"规则发布或回滚"});
    const rules={...currentRules,published,history:history.slice(-50)};
    delete rules.draft;
    delete rules.policy;
    const headers={"Content-Type":"application/json"},token=authToken();if(token)headers.Authorization=`Bearer ${token}`;
    const payload={config_name:"鑫兰排产运行规则",config_key:"xinlan_operational_rules",config_value:JSON.stringify(rules),config_type:false,status:"0",description:"系统设置中的拆并缸、计划锁定和资源预警规则"};
    const response=await fetch(current?.row?.id?`/api/v1/system/param/update/${current.row.id}`:"/api/v1/system/param/create",{method:current?.row?.id?"PUT":"POST",headers,credentials:"include",body:JSON.stringify(payload)});
    if(!response.ok)throw new Error("排产策略保存到服务器失败");
    return published;
  }
  async function loadBackendState(){
    try{
      const result=await readBackendRules(),raw=result?.rules||{},active=publishedDoc(raw),config=active.policy;
      backendReady=true;
      if(!config){state.draft=null;render();return;}
      if(Array.isArray(raw.history))state.versions=raw.history.filter(row=>row.config&&row.settingsPayload).map(row=>({...clone(row),status:"RETIRED"})).reverse();
      const activeConfig=window.XinlanAPSPolicy.persist(config,{commit:false,silent:true});
      state.versions.forEach(row=>{if(row.status==="PUBLISHED")row.status="RETIRED"});
      const existing=state.versions.find(row=>row.version===activeConfig.version);
      if(existing){existing.status="PUBLISHED";existing.config=clone(activeConfig);existing.settingsPayload=clone(active);existing.publishedAt=activeConfig.savedAt?new Date(activeConfig.savedAt).toLocaleString("zh-CN",{hour12:false}):now();existing.publishedBy="系统设置";}
      else state.versions.unshift({version:activeConfig.version,status:"PUBLISHED",publishedAt:activeConfig.savedAt?new Date(activeConfig.savedAt).toLocaleString("zh-CN",{hour12:false}):now(),publishedBy:"系统设置",source:"后端已发布策略",config:clone(activeConfig),settingsPayload:clone(active),trial:null});
      if(raw.draft?.policy){
        state.draft={...(raw.draft||{}),config:clone(raw.draft.policy),status:raw.draft.status||"DRAFT"};
        state.seq=Math.max(Number(state.seq||1),Number(String(state.draft.draftNo||"").split("-").pop()||0)+1);
      }else state.draft=null;
      state.activeVersion=activeConfig.version;save();window.XinlanAPSPolicy.applyToSettings(root);
      if(state.draft?.config)applyDraftToForm(state.draft.config);
    }catch(error){console.warn("[XinlanRuleGovernance] 后端策略读取失败",error)}
  }
  let lockPolicy=(()=>{try{return {...{approvalEnabled:true,approverRole:"计划主管",requestExpiryHours:24,resourceRelease:true,reasonRequired:true},...JSON.parse(safeStorage.getItem(LOCK_KEY)||"{}")}}catch(_){return {approvalEnabled:true,approverRole:"计划主管",requestExpiryHours:24,resourceRelease:true,reasonRequired:true}}})();
  function save(){safeStorage.setItem(STORAGE_KEY,JSON.stringify(state));safeStorage.setItem(LOCK_KEY,JSON.stringify(lockPolicy));render();}
  function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);}
  function activeRecord(){return state.versions.find(row=>row.status==="PUBLISHED")||state.versions[0];}
  function draftNo(){return `APS-DRAFT-${new Date().toISOString().slice(0,10).replaceAll("-","")}-${String(state.seq++).padStart(2,"0")}`;}
  function saveDraft(config,meta={}){
    const record={draftNo:draftNo(),status:"DRAFT",baseVersion:state.activeVersion,savedAt:now(),savedBy:"admin",config:clone(config),settingsPayload:meta.settingsPayload?clone(meta.settingsPayload):null,trial:null};
    state.draft=record;save();
    window.dispatchEvent(new CustomEvent("xinlan:rule-draft-saved",{detail:clone(record)}));
    return clone(record);
  }
  function discardDraft(){state.draft=null;save();}
  function trialData(){
    // 规则试算只接受已经从后端排产总览映射的链路，避免把页面演示骨架当成生产数据。
    const schemes=(window.XinlanDebug?.schemes?.()||[]).filter(row=>row.source==="backend"&&(row.chains||[]).length).slice(0,12);
    return schemes;
  }
  function rankWith(config,schemes){
    const active=window.XinlanAPSPolicy.getConfig();
    window.XinlanAPSPolicy.persist(config,{commit:false,silent:true});
    const rows=window.XinlanAPSPolicy.rankSchemes(schemes).map(row=>({id:row.scheme.id,order:row.scheme.order,score:row.trace.score,rank:row.trace.rank,reasons:row.trace.reasons}));
    window.XinlanAPSPolicy.persist(active,{commit:false,silent:true});
    return rows;
  }
  async function runTrial(){
    if(!state.draft)return dialog("规则试算","<div class='gov-empty'>请先修改规则并点击“保存草稿”。</div>");
    try{await window.XinlanScheduleApi?.sync?.(true)}catch(error){return dialog("规则试算失败",`<div class='gov-warning'>${esc(error.message||"读取真实方案失败")}</div>`)}
    const schemes=trialData();
    // 试算样本来自后端已排任务；首次排产前必然没有样本，若此时硬性要求试算，
    // 发布规则会被永久锁死（发布→才能排产→才有样本→才能试算→才能发布）。
    if(!schemes.length)return dialog("规则试算","<div class='gov-empty'>当前没有可用于试算的后端排产链路（首次排产前属正常）。试算只比对方案排序得分，不校验本次修改的参数本身，缺少样本不影响规则发布。</div>",[
      {text:"关闭"},
      {text:"继续发布",primary:true,onclick:publishWithoutTrialSample}
    ]);
    const active=rankWith(activeRecord().config,schemes),draft=rankWith(state.draft.config,schemes);
    const activeMap=new Map(active.map(row=>[row.id,row]));
    const rows=draft.map(row=>{const old=activeMap.get(row.id)||{};return {...row,oldRank:old.rank||"—",oldScore:old.score||0,rankChange:(old.rank||row.rank)-row.rank,scoreChange:Number((row.score-(old.score||0)).toFixed(2))};});
    const changed=rows.filter(row=>row.rank!==row.oldRank).length;
    state.draft.status="TESTED";state.draft.trial={testedAt:now(),sampleSize:rows.length,changed,rows};save();
    const body=rows.map(row=>`<tr><td><b>${esc(row.order)}</b></td><td>${row.oldRank}</td><td>${row.rank}</td><td>${row.oldScore}</td><td>${row.score}</td><td class='${row.rankChange>0?"good":row.rankChange<0?"bad":""}'>${row.rankChange>0?`↑${row.rankChange}`:row.rankChange<0?`↓${Math.abs(row.rankChange)}`:"—"}</td><td>${row.scoreChange>0?"+":""}${row.scoreChange}</td></tr>`).join("");
    dialog("规则试算结果",`<div class='gov-dialog-tip'>试算只比较方案优先级和综合得分，不写入计划任务、不占用资源。本次使用${rows.length}个方案样本，${changed}个方案排序发生变化。</div><div class='gov-metrics'><div><span>草稿版本</span><b>${esc(state.draft.draftNo)}</b></div><div><span>基准版本</span><b>${esc(state.draft.baseVersion)}</b></div><div><span>排序变化</span><b>${changed}</b></div><div><span>试算时间</span><b>${esc(state.draft.trial.testedAt)}</b></div></div><div class='gov-table-wrap'><table><thead><tr><th>方案/订单</th><th>原排名</th><th>新排名</th><th>原得分</th><th>新得分</th><th>排名变化</th><th>得分变化</th></tr></thead><tbody>${body}</tbody></table></div>`);
  }
  function publishWithoutTrialSample(){
    if(!state.draft)return dialog("发布规则","<div class='gov-empty'>当前没有待发布规则草稿。</div>");
    state.draft.status="TESTED";
    state.draft.trial={testedAt:now(),sampleSize:0,changed:0,skipped:true};
    save();
    return publishDraft();
  }
  async function publishDraft(){
    if(!state.draft)return dialog("发布规则","<div class='gov-empty'>当前没有待发布规则草稿。</div>");
    if(state.draft.status!=="TESTED")return dialog("发布前校验","<div class='gov-warning'>规则草稿尚未完成试算。请先执行规则试算，确认排序和设备策略影响后再发布。</div>");
    const previous=window.XinlanAPSPolicy.getConfig();
    const config=window.XinlanAPSPolicy.persist(state.draft.config,{commit:true});
    try{await persistBackendPolicy(config,state.draft.settingsPayload)}catch(error){window.XinlanAPSPolicy.persist(previous,{commit:false,silent:true});window.XinlanAPSPolicy.applyToSettings(root);dialog("规则发布失败",`<div class='gov-warning'>${esc(error.message||"服务器保存失败")}，草稿仍保留。</div>`);return;}
    state.versions.forEach(row=>{if(row.status==="PUBLISHED")row.status="RETIRED"});
    const record={version:config.version,status:"PUBLISHED",publishedAt:now(),publishedBy:"系统管理员 admin",source:`由${state.draft.draftNo}发布`,baseVersion:state.draft.baseVersion,config:clone(config),settingsPayload:clone(state.draft.settingsPayload),trial:clone(state.draft.trial)};
    state.versions.unshift(record);state.activeVersion=config.version;state.draft=null;save();
    window.XinlanAPSPolicy.applyToSettings(root);
    window.dispatchEvent(new CustomEvent("xinlan:rule-version-published",{detail:clone(record)}));
    dialog("规则发布成功",`<div class='gov-success'><b>${esc(config.version)}</b><span>已成为当前生效规则。未发布的排产计算版本会被标记为规则过期，必须重新排产。</span></div>`);
  }
  async function rollback(version){
    const source=state.versions.find(row=>row.version===version);if(!source)return;
    if(!source.settingsPayload)return dialog("无法回滚","<div class='gov-warning'>该历史版本没有完整运行规则快照，无法安全回滚。</div>");
    const previous=window.XinlanAPSPolicy.getConfig();
    const config=window.XinlanAPSPolicy.persist(source.config,{commit:true});
    try{await persistBackendPolicy(config,source.settingsPayload,true)}catch(error){window.XinlanAPSPolicy.persist(previous,{commit:false,silent:true});window.XinlanAPSPolicy.applyToSettings(root);dialog("规则回滚失败",`<div class='gov-warning'>${esc(error.message||"服务器保存失败")}。</div>`);return;}
    state.versions.forEach(row=>{if(row.status==="PUBLISHED")row.status="RETIRED"});
    const record={version:config.version,status:"PUBLISHED",publishedAt:now(),publishedBy:"系统管理员 admin",source:`回滚自${version}`,baseVersion:state.activeVersion,config:clone(config),settingsPayload:clone(source.settingsPayload),trial:null};
    state.versions.unshift(record);state.activeVersion=config.version;state.draft=null;save();window.XinlanAPSPolicy.applyToSettings(root);
    window.dispatchEvent(new CustomEvent("xinlan:rule-version-published",{detail:clone(record)}));
    dialog("规则回滚完成",`<div class='gov-success'><b>${esc(config.version)}</b><span>已按${esc(version)}的参数生成新的生效版本，历史版本未被覆盖。</span></div>`);
  }
  function showHistory(){
    const rows=state.versions.map(row=>`<tr><td><b>${esc(row.version)}</b><div class='gov-sub'>${esc(row.source||"")}</div></td><td><span class='gov-status ${row.status.toLowerCase()}'>${row.status==="PUBLISHED"?"当前生效":"历史版本"}</span></td><td>${esc(row.publishedAt)}</td><td>${esc(row.publishedBy)}</td><td>${row.trial?(row.trial.skipped?"无样本试算":`${row.trial.sampleSize}方案 / ${row.trial.changed}项排序变化`):"—"}</td><td>${row.status!=="PUBLISHED"?`<button class='btn small' data-rule-rollback='${esc(row.version)}'>回滚到此版本</button>`:"—"}</td></tr>`).join("");
    dialog("排产规则版本记录",`<div class='gov-dialog-tip'>回滚不会修改历史记录，而是复制目标版本参数并生成新的规则版本。</div><div class='gov-table-wrap'><table><thead><tr><th>规则版本</th><th>状态</th><th>发布时间</th><th>发布人</th><th>试算结果</th><th>操作</th></tr></thead><tbody>${rows}</tbody></table></div>`);
    root.querySelectorAll("[data-rule-rollback]").forEach(btn=>btn.addEventListener("click",()=>rollback(btn.dataset.ruleRollback)));
  }
  function dialog(title,html,actions=null){
    let mask=root.getElementById("govDialogMask");
    if(!mask){mask=document.createElement("div");mask.id="govDialogMask";mask.className="gov-dialog-mask";mask.innerHTML="<section class='gov-dialog'><header><b id='govDialogTitle'></b><button id='govDialogClose'>×</button></header><main id='govDialogBody'></main><footer id='govDialogFooter'></footer></section>";root.appendChild(mask);mask.querySelector("#govDialogClose").onclick=()=>mask.classList.remove("open");mask.onclick=e=>{if(e.target===mask)mask.classList.remove("open")};}
    mask.querySelector("#govDialogTitle").textContent=title;mask.querySelector("#govDialogBody").innerHTML=html;
    // 按钮按调用方传入渲染，默认只有一个“关闭”，保留原有的单按钮弹窗行为。
    const footer=mask.querySelector("#govDialogFooter");
    footer.innerHTML="";
    (Array.isArray(actions)&&actions.length?actions:[{text:"关闭"}]).forEach(action=>{
      const button=document.createElement("button");
      button.className=`btn ${action.primary?"primary":""}`.trim();button.textContent=action.text;
      button.addEventListener("click",()=>{mask.classList.remove("open");if(typeof action.onclick==="function")action.onclick()});
      footer.appendChild(button);
    });
    mask.classList.add("open");
  }
  function applyDraftToForm(config){
    if(!config)return;
    root.querySelectorAll(".weight-row[data-key]").forEach(row=>{const input=row.querySelector(".weight-input"),bucket=row.dataset.scope==="device"?config.deviceWeights:config.weights,v=bucket?.[row.dataset.key];if(input&&v!=null)input.value=v});
    const val=(id,v)=>{const el=root.getElementById(id);if(el&&v!=null)el.value=v};
    const sw=(id,v)=>{const el=root.getElementById(id);if(el)el.classList.toggle("on",!!v)};
    sw("apsHighCapacitySwitch",config.device?.highCapacity);val("apsCapacityBasis",config.device?.capacityBasis);val("apsDeviceTieBreak",config.device?.tieBreak);
    val("apsEarlyDays",config.general?.earlyDays);sw("apsSameColorSwitch",config.general?.sameColor);sw("apsContinuitySwitch",config.general?.continuity);val("apsHorizonDays",config.general?.horizonDays);
    ["apsDueFactor10","apsDueFactor30","apsDueFactor60","apsDueFactorLong"].forEach((id,i)=>val(id,config.dueSegments?.[i]?.factor));["S","A","B","C"].forEach(g=>val(`apsCustomerFactor${g}`,config.customerFactors?.[g]));
  }
  function collectLockPolicy(){
    const switchOn=id=>root.getElementById(id)?.classList.contains("on");
    lockPolicy={approvalEnabled:switchOn("govUnlockApprovalSwitch"),approverRole:root.getElementById("govUnlockApproverRole")?.value||"计划主管",requestExpiryHours:Number(root.getElementById("govUnlockExpiry")?.value||24),resourceRelease:switchOn("govResourceReleaseSwitch"),reasonRequired:true};save();window.dispatchEvent(new CustomEvent("xinlan:settings-dirty"));return lockPolicy;
  }
  function inject(){
    const actions=root.getElementById("systemSettingsActions"),saveBtn=root.getElementById("saveBtn");
    if(saveBtn)saveBtn.textContent="保存草稿";
    if(actions&&!root.getElementById("govRuleTrialBtn")){
      const holder=document.createDocumentFragment();
      [["govRuleHistoryBtn","版本记录",""],["govRuleTrialBtn","规则试算",""] ,["govRulePublishBtn","发布规则","primary"]].forEach(([id,text,cls])=>{const b=document.createElement("button");b.id=id;b.className=`btn ${cls}`.trim();b.textContent=text;holder.appendChild(b)});
      actions.insertBefore(holder,root.getElementById("restoreBtn"));
      root.getElementById("govRuleTrialBtn").onclick=runTrial;root.getElementById("govRulePublishBtn").onclick=publishDraft;root.getElementById("govRuleHistoryBtn").onclick=showHistory;
    }
    const overview=root.querySelector("#panel-schedule .aps-policy-overview");
    if(overview&&!root.getElementById("govRuleCard")){
      const card=document.createElement("div");card.id="govRuleCard";card.className="gov-rule-card";card.innerHTML=`<div><span>当前生效规则</span><b id='govActiveVersion'></b><small>只有已发布版本参与正式排产计算</small></div><div><span>待发布草稿</span><b id='govDraftVersion'></b><small id='govDraftState'></small></div><div><span>发布流程</span><b>保存草稿 → 规则试算 → 发布</b><small>发布后已有未锁定计算结果自动失效</small></div>`;overview.after(card);
    }
    const lockPanel=root.getElementById("panel-lock");
    if(lockPanel&&!root.getElementById("govUnlockControlCard")){
      const card=document.createElement("div");card.id="govUnlockControlCard";card.className="notice info";
      card.textContent="已锁定任务须先填写原因申请解锁，在消息中心经主管批准后释放资源。生产中及已完成任务不可调整，资源释放由服务端事务统一完成。";
      lockPanel.appendChild(card);
    }
    applyLockPolicy();if(state.draft)applyDraftToForm(state.draft.config);render();
  }
  function applyLockPolicy(){
    root.getElementById("govUnlockApprovalSwitch")?.classList.toggle("on",!!lockPolicy.approvalEnabled);
    root.getElementById("govResourceReleaseSwitch")?.classList.toggle("on",!!lockPolicy.resourceRelease);
    if(root.getElementById("govUnlockApproverRole"))root.getElementById("govUnlockApproverRole").value=lockPolicy.approverRole;
    if(root.getElementById("govUnlockExpiry"))root.getElementById("govUnlockExpiry").value=lockPolicy.requestExpiryHours;
  }
  function render(){
    const active=root.getElementById("govActiveVersion"),draft=root.getElementById("govDraftVersion"),draftState=root.getElementById("govDraftState");
    if(active)active.textContent=state.activeVersion||"未发布";
    if(draft)draft.textContent=state.draft?.draftNo||"无";
    if(draftState)draftState.textContent=state.draft?(state.draft.trial?.skipped?`无样本试算 · ${state.draft.trial.testedAt}`:state.draft.status==="TESTED"?`已试算 · ${state.draft.trial?.testedAt||""}`:`${state.draft.savedAt} · 待试算`):"当前没有待发布修改";
    const publish=root.getElementById("govRulePublishBtn");if(publish)publish.disabled=!(state.draft&&state.draft.status==="TESTED");
    const trial=root.getElementById("govRuleTrialBtn");if(trial)trial.disabled=!(state.draft&&["DRAFT","TESTED"].includes(state.draft.status));
    syncActionButtons();
  }
  function syncActionButtons(dirty){
    const saveBtn=root.getElementById("saveBtn");
    const trial=root.getElementById("govRuleTrialBtn");
    const publish=root.getElementById("govRulePublishBtn");
    // 按高保真页面规则，“保存草稿”始终可以点击，保存时再执行校验。
    if(saveBtn)saveBtn.disabled=false;
    if(dirty===true){
      if(trial)trial.disabled=true;
      if(publish)publish.disabled=true;
      return;
    }
    if(!backendReady){
      if(trial)trial.disabled=true;
      if(publish)publish.disabled=true;
      return;
    }
    if(trial)trial.disabled=!(state.draft&&["DRAFT","TESTED"].includes(state.draft.status));
    if(publish)publish.disabled=!(state.draft&&state.draft.status==="TESTED");
  }
  window.XinlanRuleGovernance={saveDraft,discardDraft,runTrial,publishDraft,publishWithoutTrialSample,showHistory,getState:()=>clone(state),getLockPolicy:()=>({approvalEnabled:false,resourceRelease:true,reasonRequired:true}),rollback,syncActionButtons};
  inject();
  loadBackendState();
})();
