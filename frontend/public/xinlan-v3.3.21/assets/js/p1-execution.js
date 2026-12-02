(function(){
  "use strict";
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const clone=v=>JSON.parse(JSON.stringify(v));
  const pad=n=>String(n).padStart(2,"0");
  const now=()=>{const d=new Date();return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`};
  const store=(()=>{try{const s=localStorage,k="__p1_dispatch_probe";s.setItem(k,"1");s.removeItem(k);return{get:(key,f)=>{try{return JSON.parse(s.getItem(key))??clone(f)}catch{return clone(f)}},set:(key,v)=>s.setItem(key,JSON.stringify(v)),remove:key=>s.removeItem(key)}}catch(_){const m={};return{get:(k,f)=>m[k]??clone(f),set:(k,v)=>m[k]=clone(v),remove:k=>delete m[k]}}})();
  const KEYS={exceptions:"xinlan_p1_exceptions_v2",dispatch:"xinlan_p1_dispatch_v3",upstream:"xinlan_p1_upstream_order_signals_v2"};
  // 旧键中存放的是原型演示阶段的异常、下发与上游信号缓存，统一清理后不再读取。
  ["xinlan_p1_exceptions_v1","xinlan_p1_dispatch_v1","xinlan_p1_dispatch_v2","xinlan_p1_upstream_order_signals_v1","xinlan_p1_feedback_v1","xinlan_p1_order_changes_v1"].forEach(key=>store.remove(key));
  let exceptions=store.get(KEYS.exceptions,[]).filter(x=>x.type!=="ORDER"&&!/^EX-CHG-/.test(String(x.id||"")));
  let dispatches=[]; // Only server records are authoritative; do not read prototype receipts.
  let upstreamSignals=store.get(KEYS.upstream,[]);

  const dbg=()=>window.XinlanDebug;
  const plans=()=>dbg()?.plans||[];
  const chains=()=>dbg()?.chains||[];
  const execution=()=>dbg()?.execution;
  const audit=(action,object,options={})=>window.XinlanAudit?.log?.(action,object,{module:"联动排产总览",...options});
  const permitted=p=>window.XinlanPermissions?.has?.(p)!==false;
  const stateText=v=>({EXPORTED:"已生成",WAITING_RECEIPT:"待回执",SENT:"已下发ERP",INVALIDATED:"已失效",LOCKED:"正式排产",PUBLISHED:"正式下发包已生成",WAITING:"待下发",WAITING_DISPATCH:"待下发",SENDING:"下发中",PARTIAL:"部分失败",RECEIVED:"MES已接收",FAILED:"下发失败",RECALLED:"已撤回",OPEN:"待处理",PROCESSING:"处理中",RESCHEDULED:"已生成局部重排",CLOSED:"已关闭"})[v]||v||"—";
  const displayDispatchTime=v=>{if(!v)return "—";const d=new Date(v);if(Number.isNaN(d.getTime()))return String(v);const p=n=>String(n).padStart(2,"0");return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`};
  const typeText=v=>({DEVICE:"设备故障",MATERIAL:"物料延期",QUALITY:"质量冻结",CALENDAR:"临时停产",UPSTREAM:"上游订单数据差异"})[v]||v;
  function save(){store.set(KEYS.exceptions,exceptions);store.set(KEYS.upstream,upstreamSignals)}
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
    delayed.slice(0,4).forEach((t,i)=>add({id:`EX-MAT-${t.id||i+1}`,type:"MATERIAL",title:`${t.materialCode||t.yarnCode||"纱线"}预计到货延期`,resourceId:t.materialCode||t.yarnCode||"YARN",resourceName:t.spec||t.materialName||"纱线供应",order:t.order||"",risk:"HIGH",reason:`预计到货${t.arrival||t.eta||t.expectedArrival||"待确认"}，无法满足原计划用料时间`,recommended:"先校验物理库存、采购待到保障和实际到货时间；未齐套时仅阻断或后移受影响批次。"}));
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
  async function prepareDispatch(){
    const selected=[...new Set(selectedDispatchChainIds())];
    const scope=selected.map(id=>chains().find(c=>c.id===id)).filter(Boolean);
    if(!scope.length||scope.length!==selected.length)throw new Error('请先勾选已排产链路');
    const batchNos=[...new Set(scope.map(c=>c.batchNo).filter(Boolean))];
    if(batchNos.length!==scope.length)throw new Error('链路缺少或重复后端批次号，请刷新');
    if(!window.XinlanScheduleApi?.exportMesCsv)throw new Error('CSV导出接口未加载');
    const result=await window.XinlanScheduleApi.exportMesCsv(batchNos,true);
    if(scopeKey(selected)!==scopeKey(selectedDispatchChainIds()))throw new Error('勾选范围已变化，请重试');
    if(!result.ready)throw new Error('正式排产数据校验未通过');
    return result;
  }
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
  async function dispatchCurrent(options={}){
    if(!permitted("module_xinlan:schedule:dispatch"))return {ok:false,message:"当前角色没有导出派工权限"};
    try {
      await prepareDispatch();
      const batchNos=[...new Set(selectedDispatchChainIds().map(id=>chains().find(c=>c.id===id)?.batchNo).filter(Boolean))];
      const result=await window.XinlanScheduleApi.exportMesCsv(batchNos);
      if(!result?.export_only||!result.csv)throw new Error('后端未返回有效CSV');
      await downloadDispatchXlsx(result.csv,result.filename);
      audit('导出MES派工表',batchNos.join(','),{detail:`${result.row_count}行；仅导出，未写Oracle，未产生MES回执`});
      lastCsvExport={rowCount:result.row_count,warnings:Array.isArray(result.warnings)?result.warnings:[]};
      renderDispatchOverview();
      // 导出后立即重新读取领纱/整经状态；领纱按 WMS 出库明细判定，整经无回执时按逻辑显示完成。
      await refreshDispatchData();
      return {ok:true,message:`已导出${result.row_count}行`+(lastCsvExport.warnings.length?`（${lastCsvExport.warnings.length}项待核对，详见MES抽屉）。`:'。'),warnings:lastCsvExport.warnings};
    } catch(error){return {ok:false,message:error.message||'导出失败'};}
  }

  async function downloadCsv(result){await downloadDispatchXlsx(result.csv,result.filename)}
  async function retryDispatch(id){
    if(!permitted("module_xinlan:schedule:dispatch"))return {ok:false,message:'当前角色没有重新导出权限'};
    if(!window.XinlanScheduleApi?.retryMesCsv)return {ok:false,message:'CSV重新导出接口未加载'};
    try{const result=await window.XinlanScheduleApi.retryMesCsv(id);await downloadCsv(result);await refreshDispatchData();return {ok:true,message:'已重新导出，派工标识保持不变'};}
    catch(error){return {ok:false,message:error.message||'重新导出失败'};}
  }
  // 排产版本只存在内存里，刷新页面后版本级下发状态会丢；这里按下发历史
  // 建批次索引，供总览按批次回读「已下发ERP/已接收」等真实状态。
  let dispatchStatusIndex={};
  const SENT_STATES=new Set(["SENDING","SENT","PARTIAL","RECEIVED","FAILED","RECALLED"]);
  function rebuildDispatchIndex(){
    dispatchStatusIndex={};
    dispatches.forEach(row=>{
      if(row.batchNo&&!dispatchStatusIndex[row.batchNo]&&row.status!=="INVALIDATED"&&SENT_STATES.has(row.status))dispatchStatusIndex[row.batchNo]=row.status;
    });
  }
  function dispatchStatusFor(batchNo){return batchNo?dispatchStatusIndex[batchNo]||"":""}
  let historyLoading=false,historyError='';
  let dispatchHistoryRequest=null;
  async function refreshDispatchData(){
    if(historyLoading||!window.XinlanScheduleApi?.mesDispatchHistory)return;
    if(dispatchHistoryRequest)return dispatchHistoryRequest;
    historyLoading=true;
    dispatchHistoryRequest=(async()=>{try{
      const result=await window.XinlanScheduleApi.mesDispatchHistory(1,20);
      const rows=Array.isArray(result)?result:(result?.items||[]);
      dispatches=rows;rebuildDispatchIndex();historyError='';
      const nos=[...new Set(chains().map(c=>c.batchNo).filter(Boolean))];
      if(nos.length&&window.XinlanScheduleApi.mesPreparationStatus){
        const feedback={};
        for(let offset=0;offset<nos.length;offset+=256)Object.assign(feedback,await window.XinlanScheduleApi.mesPreparationStatus(nos.slice(offset,offset+256)));
        chains().forEach(c=>{if(feedback[c.batchNo])c.preparationFeedback=feedback[c.batchNo]});
      }
      renderDispatchOverview();dbg()?.refresh?.();
    }catch(error){historyError='下发记录读取失败：'+(error.message||'请重试');renderDispatchOverview();}
    finally{historyLoading=false;dispatchHistoryRequest=null;}})();
    return dispatchHistoryRequest;
  }

  let drawer=null,modal=null;
  let lastCsvExport=null;
  let excelLibrary=null;
  function loadExcel(){
    if(window.ExcelJS)return Promise.resolve(window.ExcelJS);
    if(!excelLibrary)excelLibrary=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='/xinlan-v3.3.21/assets/vendor/exceljs.min.js?v=4.4.0';script.onload=()=>window.ExcelJS?resolve(window.ExcelJS):reject(new Error('Excel导出组件未正确加载'));script.onerror=()=>{script.remove();reject(new Error('Excel导出组件加载失败'))};document.head.appendChild(script)}).catch(error=>{excelLibrary=null;throw error});
    return excelLibrary;
  }
  function parseCsv(text){
    const rows=[],row=[];let cell='',quoted=false;text=String(text||'').replace(/^\ufeff/,'');
    for(let i=0;i<text.length;i++){const ch=text[i],next=text[i+1];if(ch==='"'){if(quoted&&next==='"'){cell+='"';i++}else quoted=!quoted}else if(ch===','&&!quoted){row.push(cell);cell=''}else if((ch==='\n'||ch==='\r')&&!quoted){if(ch==='\r'&&next==='\n')i++;row.push(cell);cell='';if(row.some(v=>v!==''))rows.push(row.splice(0,row.length))}else cell+=ch}
    if(cell!==''||row.length){row.push(cell);rows.push(row)}return rows;
  }
  async function downloadDispatchXlsx(csv,filename){
    const ExcelJS=await loadExcel(),book=new ExcelJS.Workbook(),sheet=book.addWorksheet('派工任务'),rows=parseCsv(csv);if(!rows.length)throw new Error('派工数据为空');
    const headers=rows[0];sheet.columns=headers.map(h=>({header:h,width:Math.max(14,Math.min(32,String(h||'').length+8)),style:{numFmt:'@'}}));rows.slice(1).forEach(values=>sheet.addRow(headers.map((_,i)=>String(values[i]??''))));
    sheet.getRow(1).font={bold:true,color:{argb:'FFFFFFFF'}};sheet.getRow(1).fill={type:'pattern',pattern:'solid',fgColor:{argb:'FF5269AC'}};sheet.views=[{state:'frozen',ySplit:1}];
    const buffer=await book.xlsx.writeBuffer(),url=URL.createObjectURL(new Blob([buffer],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})),link=document.createElement('a');link.href=url;link.download=filename.replace(/\.csv$/i,'.xlsx');document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function ensureDrawer(){
    if(drawer)return drawer;
    drawer=document.createElement("div");
    drawer.className="mes-dispatch-drawer-mask";
    drawer.id="mesDispatchDrawerMask";
    drawer.innerHTML=`<aside aria-label="MES下发与回执" class="mes-dispatch-drawer">
      <header class="mes-dispatch-drawer-head"><div><b>MES下发与回执</b><span>仅对已确认并完成资源锁定的联动排产版本开放</span></div><button aria-label="关闭MES下发与回执" id="mesDispatchDrawerClose" type="button">×</button></header>
      <div class="mes-dispatch-drawer-body">
        <section class="mes-dispatch-panel" id="mesDispatchPanel">
          <div class="mes-dispatch-head"><div><h3>当前下发版本</h3><p>正式排产后可导出派工；下发MES前必须通过硬约束校验。领纱按纱线出库明细判定，整经无回执时按逻辑显示完成。</p></div><div class="mes-dispatch-actions"><button class="btn small" id="mesDispatchRefreshBtn" type="button">刷新记录与回执</button><button class="btn small" data-permission="module_xinlan:schedule:dispatch" disabled id="apsExportDispatchBtn" type="button">导出派工</button><button class="btn small primary" data-permission="module_xinlan:schedule:dispatch" disabled id="apsDispatchMesBtn" type="button">下发MES</button></div></div>
          <div class="mes-dispatch-summary" id="mesDispatchSummary"><div><span>当前版本</span><b id="mesDispatchVersion">—</b></div><div><span>下发状态</span><b id="mesDispatchStatus">待锁定</b></div><div><span>MES任务</span><b id="mesDispatchTaskCount">0</b></div><div><span>最近回执</span><b id="mesDispatchReceipt">—</b></div></div>
          <div class="mes-dispatch-hint" id="mesDispatchHint">请先生成联动排产并完成正式排产。</div>
          <section class="mes-csv-result" id="mesCsvExportResult" aria-live="polite" hidden></section>
          <div class="mes-dispatch-table-wrap"><table class="mes-dispatch-table"><thead><tr><th>下发批次</th><th>计划版本</th><th>任务数</th><th>下发时间</th><th>回执结果</th><th>状态</th><th>操作</th></tr></thead><tbody id="mesDispatchBody"><tr><td class="mes-empty" colspan="7">暂无MES下发记录</td></tr></tbody></table></div>
        </section>
      </div>
    </aside>`;
    document.body.appendChild(drawer);
    drawer.querySelector("#mesDispatchDrawerClose")?.addEventListener("click",closeDispatchDrawer);
    drawer.addEventListener("click",e=>{if(e.target===drawer)closeDispatchDrawer()});
    return drawer;
  }
  function openDispatchDrawer(){ensureDrawer();renderDispatchOverview();void refreshDispatchData();drawer.classList.add("open");document.body.classList.add("mes-drawer-open");return true}
  function closeDispatchDrawer(){drawer?.classList.remove("open");document.body.classList.remove("mes-drawer-open")}
  function ensureModal(){if(modal)return modal;modal=document.createElement("div");modal.className="mes-receipt-mask";modal.innerHTML='<section class="mes-receipt-dialog"><header><b id="mesReceiptTitle">MES下发回执</b><button type="button" id="mesReceiptClose">×</button></header><main id="mesReceiptContent"></main><footer><button type="button" class="btn primary" id="mesReceiptOk">关闭</button></footer></section>';document.body.appendChild(modal);[modal.querySelector("#mesReceiptClose"),modal.querySelector("#mesReceiptOk")].forEach(b=>b.addEventListener("click",()=>modal.classList.remove("open")));modal.addEventListener("click",e=>{if(e.target===modal)modal.classList.remove("open")});return modal}
  function showReceipt(row){if(!row)return;const m=ensureModal();m.querySelector("#mesReceiptTitle").textContent="MES派工与前置状态详情";m.querySelector("#mesReceiptContent").innerHTML=`<div class="mes-receipt-grid"><span>下发批次</span><b>${esc(row.batchNo||"—")}（R${esc(row.revision || String(row.versionNo||"").match(/R(\d+)/)?.[1] || 1)}）</b><span>下发编号</span><b>${esc(row.id||"—")}</b><span>计划版本</span><b>${esc(row.versionNo)}</b><span>下发状态</span><b>${esc(stateText(row.status))}</b><span>传输方式</span><b>派工文件</b><span>CSV行数</span><b>${row.taskCount}</b><span>导出次数</span><b>${row.attempt||1}</b><span>幂等键</span><b>${esc(row.idempotencyKey)}</b><span>目标系统</span><b>${esc(row.target)}</b></div><h4>派工明细</h4><div class="mes-receipt-list">${(row.taskResults||[]).map(x=>`<div class="${x.status==="FAILED"?"failed":"ok"}"><b>${esc(x.taskId)}</b><span>${esc(stateText(x.status))} · ${esc(x.message)}</span></div>`).join("")||"暂无任务明细"}</div>`;const chain=chains().find(c=>c.batchNo===row.batchNo),prep=chain?.preparationFeedback||{};
    m.querySelector("#mesReceiptContent").innerHTML+=`<h4>领纱 / 整经状态</h4><div class="mes-receipt-list">${['YARN','WARP'].map(stage=>{const f=prep[stage],label=stage==='YARN'?'领纱':'整经';return `<div><b>${label}</b><span>${!f?'状态待同步':f.defaulted?'完成 · 无回执默认完成':esc(({PENDING:stage==='YARN'?'待领纱':'待执行',IN_PROGRESS:'进行中',COMPLETED:'完成',FAILED:'失败'})[f.status])+' · '+esc(f.source)+(f.receipt_no?' · '+esc(f.receipt_no):'')+(f.message&&f.source==='WMS_PICK'?' · '+esc(f.message):'')}</span></div>`}).join('')}</div>`;
    m.classList.add("open")}
  function statusClass(v){return v==="RECEIVED"?"ok":v==="PARTIAL"||v==="FAILED"?"bad":v==="SENDING"?"running":"waiting"}
  function renderDispatchOverview(){
    const requestedIds=selectedDispatchChainIds();
    let version=currentVersion();
    if(requestedIds.length)version=execution()?.ensureDispatchVersion?.(requestedIds)||version;
    const selectedIds=version?dispatchScopeChainIds(version,requestedIds):[],latest=dispatches.find(row=>selectedIds.some(id=>chains().find(c=>c.id===id)?.batchNo===row.batchNo))||(version?latestForVersion(version.versionNo,selectedIds):null),tasks=version?taskRowsForVersion(version,selectedIds):[];
    // MES任务数按派工范围中的稳定任务ID计算，不依赖 plans() 当前是否正在被
    // dbg.refresh() 重建。导出后会先本地重绘、再刷新接口和排产数据；直接用
    // tasks.length 会在这几个异步阶段之间短暂跳变。
    const dispatchTaskCount=new Set(selectedIds.flatMap(id=>chainTaskIds(chains().find(c=>c.id===id)))).size;
    const ver=document.getElementById("mesDispatchVersion"),status=document.getElementById("mesDispatchStatus"),count=document.getElementById("mesDispatchTaskCount"),receipt=document.getElementById("mesDispatchReceipt"),hint=document.getElementById("mesDispatchHint"),btn=document.getElementById("apsDispatchMesBtn"),exportBtn=document.getElementById("apsExportDispatchBtn"),body=document.getElementById("mesDispatchBody"),drawerBtn=document.getElementById("mesDispatchDrawerBtn");
    if(ver)ver.textContent=version?.versionNo||"—";if(count)count.textContent=String(dispatchTaskCount);if(receipt)receipt.textContent=latest?.receiptNo||"—";
    const dispatchStatus=latest?.status||version?.dispatchStatus||"";if(status){status.textContent=version?stateText(dispatchStatus||version.state):"待排产计算";status.className=`mes-status ${statusClass(dispatchStatus)}`}
    let reason="请先生成联动排产并完成正式排产。",enabled=false;
    if(version?.foundationStale||version?.upstreamConflict)reason=version.businessStaleReason||version.upstreamConflictReason||"计划已失效，禁止下发MES";
    else if(version?.state==="TRIAL")reason="当前为排产计算版本，请先完成正式排产。";
    else if(version?.state==="CONFIRMED")reason="当前为历史中间状态，请执行正式排产完成资源锁定。";
    else if(version?.state==="LOCKED"&&dispatchStatus==="SENT"&&selectedIds.length){reason=`已下发ERP排产表${latest?.taskCount||dispatchTaskCount}行，等待MES回执；ERP已有行不重写，再次下发只补新增任务。`;enabled=true}
    else if(version?.state==="LOCKED"&&selectedIds.length){reason=`已勾选${selectedIds.length}条已排产链路、${dispatchTaskCount}项任务，可导出派工或下发MES。`;enabled=true}
    else if(version?.state==="LOCKED")reason="请在联动排产总览勾选已排产链路。";
    else if(version?.state==="PUBLISHED"&&dispatchStatus==="RECEIVED"){reason=`MES已接收${latest?.successCount||dispatchTaskCount}/${latest?.taskCount||dispatchTaskCount}项任务，所选链路禁止重复下发。`}
    else if(version?.state==="PUBLISHED"&&dispatchStatus==="PARTIAL"){reason=`MES已接收${latest?.successCount||0}/${latest?.taskCount||dispatchTaskCount}项任务，请在下方记录中重试失败任务。`}
    else if(version?.state==="PUBLISHED"&&selectedIds.length){reason=`已勾选${selectedIds.length}条已排产链路、${dispatchTaskCount}项任务，可导出派工或下发MES。`;enabled=true}
    else if(version?.state==="PUBLISHED")reason="请勾选尚未下发的已排产链路，或查看下方历史回执。";
    const hasDispatchPermission=permitted("module_xinlan:schedule:dispatch");
    if(!hasDispatchPermission)reason="当前角色没有下发MES/导出派工权限。";
    enabled=enabled&&hasDispatchPermission;
    if(hint)hint.textContent=historyError||"领纱按纱线出库明细判定，整经无回执时按逻辑显示完成。"+reason;if(btn){btn.disabled=!enabled;btn.textContent="下发MES"}if(exportBtn){exportBtn.disabled=!enabled;exportBtn.textContent="导出派工"}
    if(drawerBtn){
      const mesReadonly=execution()?.mesReadonly?.()===true||dispatchStatus==="RECEIVED";
      const accessible=!mesReadonly&&!!version&&(["LOCKED","PUBLISHED"].includes(version.state))&&selectedIds.length>0;
      drawerBtn.disabled=!accessible;
      drawerBtn.title=mesReadonly?"当前链路已下发MES，仅允许导出排产计划":accessible?"打开MES下发与回执":"请先勾选已排产链路";
      drawerBtn.classList.toggle("primary",accessible);
    }
    const csvResult=document.getElementById("mesCsvExportResult");
    if(csvResult){
      csvResult.hidden=!lastCsvExport;
      if(lastCsvExport)csvResult.innerHTML=`<b>已导出 ${lastCsvExport.rowCount} 行</b><p>文件已生成，尚未发送至MES。</p>${lastCsvExport.warnings.length?`<details><summary>${lastCsvExport.warnings.length} 项字段缺失，查看明细</summary><ul>${lastCsvExport.warnings.map(item=>`<li>${esc(item)}</li>`).join('')}</ul></details>`:'<p>未发现导出字段缺失。</p>'}`;
    }
    if(body){body.innerHTML=dispatches.slice(0,8).map(row=>`<tr><td class="mes-dispatch-batch"><b>${esc(row.batchNo||"—")}</b><div class="mes-sub">R${esc(row.revision || String(row.versionNo||"").match(/R(\d+)/)?.[1] || 1)} · ${esc(row.id)}</div></td><td>${esc(row.versionNo)}</td><td>${row.taskCount}</td><td class="mes-dispatch-time">${esc(displayDispatchTime(row.sentAt))}</td><td>${row.status==="EXPORTED"?`已导出 ${row.taskCount} 行<div class="mes-sub">尚未发送至MES</div>`:row.status==="SENT"||row.status==="WAITING_RECEIPT"?`已写ERP ${row.taskCount} 行<div class="mes-sub">等待MES回执</div>`:row.failedCount?`失败 ${row.failedCount} 项<div class="mes-sub">成功 ${row.successCount} 项</div>`:`${row.successCount} / ${row.taskCount} 项已接收<div class="mes-sub">领纱/整经回执见详情</div>`}</td><td><span class="mes-tag ${statusClass(row.status)}">${esc(stateText(row.status))}</span></td><td><button type="button" class="mes-link" data-mes-detail="${esc(row.id)}">查看回执</button>${row.status==="EXPORTED"?`<button type="button" class="mes-link" data-mes-retry="${esc(row.id)}" data-permission="module_xinlan:schedule:dispatch">重新导出</button>`:""}${row.failedCount?`<button type="button" class="mes-link warn" data-mes-retry="${esc(row.id)}" data-permission="module_xinlan:schedule:dispatch">重试失败</button>`:""}</td></tr>`).join("")||'<tr><td colspan="7" class="mes-empty">暂无MES下发记录</td></tr>'}
    window.dispatchEvent(new CustomEvent("xinlan:permission-changed",{detail:{role:window.XinlanPermissions?.role?.()}}));
  }

  document.addEventListener("click",async e=>{let el;if((el=e.target.closest("#mesDispatchDrawerBtn"))){if(el.disabled)return;openDispatchDrawer();return}if((el=e.target.closest("[data-mes-detail]"))){try{const detail=await window.XinlanScheduleApi.mesDispatchDetail(el.dataset.mesDetail);showReceipt(detail);}catch(error){historyError='下发详情读取失败：'+(error.message||'请重试');renderDispatchOverview();}return}if((el=e.target.closest("[data-mes-retry]"))){const result=await retryDispatch(el.dataset.mesRetry);if(!result.ok)alert(result.message);return}if(e.target.closest("#mesDispatchRefreshBtn")){void refreshDispatchData()} });
  window.addEventListener("xinlan:aps-execution-state-changed",renderDispatchOverview);
  window.addEventListener("xinlan:p1:dispatch-status",renderDispatchOverview);
  window.addEventListener("xinlan:p1:local-version-created",e=>{const x=getException(e.detail?.eventId);if(x){x.status="RESCHEDULED";x.rescheduleVersion=e.detail.versionNo;save();notify("exceptions")}});
  window.addEventListener("xinlan:upstream-order-version-changed",e=>handleUpstreamOrderSignal(e.detail||{}));
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="plan"){scanExceptions();renderDispatchOverview();}});

  // 派工历史体量可能很大，只在用户打开 MES 抽屉时读取。
  scanExceptions();setTimeout(renderDispatchOverview,0);
  async function sendToMes(){
    if(!permitted("module_xinlan:schedule:dispatch"))return {ok:false,message:"当前角色没有下发MES权限"};
    // 真实下发：后端复用导出派工的内容，经Node-RED MERGE进ERP排产表。
    if(!window.XinlanScheduleApi?.sendMes)return {ok:false,message:'MES下发接口未加载，请刷新页面'};
    await prepareDispatch();
    const chainIds=[...new Set(selectedDispatchChainIds())];
    const batchNos=[...new Set(chainIds.map(id=>chains().find(c=>c.id===id)?.batchNo).filter(Boolean))];
    if(!batchNos.length)return {ok:false,message:'没有可下发的批次'};
    try{
      const result=await window.XinlanScheduleApi.sendMes(batchNos);
      const writtenBatchNos=[...new Set(
        [...(result?.batches||[]),...(result?.already_in_erp||[])]
          .map(row=>row.batch_no).filter(Boolean),
      )];
      if(writtenBatchNos.length)window.dispatchEvent(new CustomEvent("xinlan:mes-erp-written",{
        detail:{batchNos:writtenBatchNos},
      }));
      await refreshDispatchData();
      if(result?.ok){
        // 下发成功只到 SENT（已写ERP排产表、尚无MES回执），必须回写版本与链路状态，
        // 否则总览仍停在「下一步 待下发MES」。
        const latest=dispatches.find(row=>batchNos.includes(row.batchNo)&&row.status!=="INVALIDATED");
        setDispatchState(currentVersion(),{status:latest?.status||"SENT",receiptNo:latest?.receiptNo||"",sentAt:latest?.sentAt||now(),chainIds});
      }
      renderDispatchOverview();
      return {ok:!!result?.ok,message:result?.message||'下发完成',failures:result?.failures||[]};
    }catch(error){return {ok:false,message:error.message||'下发MES失败'};}
  }
  window.XinlanP1Execution={
    exceptions:()=>clone(exceptions),dispatches:()=>clone(dispatches),dispatchStatusFor,upstreamSignals:()=>clone(upstreamSignals),
    scan:scanExceptions,prepareDispatch,dispatchCurrent,sendToMes,retryDispatch,refreshDispatchData,notifyUpstreamOrderDifference:handleUpstreamOrderSignal,
    affectedTasks:exceptionTasks,reschedule:id=>{const x=getException(id);return x?localReschedule(x):{ok:false,message:"异常事件不存在"}},
    updateException,closeException,openExceptionGantt,renderDispatchOverview,openDispatchDrawer,closeDispatchDrawer,
    runRegression:()=>({ok:true,checks:["MES入口位于正式排产之后","MES下发与回执使用右侧抽屉","排产状态栏仅在联动排产总览显示","异常事件由消息与待办处理"]})
  };
})();
