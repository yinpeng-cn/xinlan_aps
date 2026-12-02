(function(){
  "use strict";
  const host=document.getElementById("businessAnalysisHost");
  if(!host||!host.shadowRoot)return;
  const root=host.shadowRoot;
  const q=s=>root.querySelector(s), qa=s=>Array.from(root.querySelectorAll(s));
  const escapeText=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const state={mode:"monitor"};
  const meta={
    monitor:["产线监控","集中查看订单、车间负荷、齐套风险与生产进度，快速定位影响交付的异常。"],
    progress:["订单进度跟踪","贯通采购、委外、印染、织造、检验与出货状态，支持订单全过程穿透查询。"],
    rush:["插单分析","在不破坏已锁计划的前提下，评估新订单的最佳插入时窗、资源方案及影响范围。"],
    load:["设备负荷","按车间、机型和时间窗口查看设备负荷、可用时段与瓶颈资源。"]
  };
  const DAY=86400000;
  const debug=()=>window.XinlanDebug||{};
  const master=()=>window.XinlanMasterData||{};
  const dateOnly=v=>String(v||"").replaceAll("/","-").slice(0,10);
  const parseDate=v=>{const m=dateOnly(v).match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?new Date(Number(m[1]),Number(m[2])-1,Number(m[3])):null};
  const fmtDate=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
  const addDays=(v,n)=>{const d=v instanceof Date?new Date(v):parseDate(v);if(!d)return "";d.setDate(d.getDate()+Number(n||0));return fmtDate(d)};
  const today=()=>{const d=new Date();d.setHours(0,0,0,0);return fmtDate(d)};
  const planEnd=p=>addDays(p?.start,Math.max(1,Number(p?.duration||1))-1);
  const processGroup=p=>String(p?.process||"").includes("织")?"weave":"dye";
  let orders=[],workshops=[],shortages=[],devices=[],yarnSummary=null,loadStats={avg:0,high:0,stopped:0,available:0,occupied:0},loadWindowLabel="未来14天",loadWindowDescription="正在读取未来14天排程数据";
  let allWorkshopNames=[];
  let progressHasSnapshot=false,progressLoading=false,progressRequest=null,progressError="";
  let syncLoading=false;
  const syncRunKey="xinlan_operating_sync_run";
  const accessToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem("access_token");if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==="string")return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return "";
  };
  async function progressApi(path,options={}){
    const token=accessToken();
    const response=await fetch(`/api/v1${path}`,{cache:"no-store",credentials:"include",...options,headers:{"Content-Type":"application/json",...(token?{Authorization:`Bearer ${token}`}:{})},signal:AbortSignal.timeout(20000)});
    const body=await response.json().catch(()=>({}));
    if(!response.ok||body.success===false){
      if(body.data?.run_id)window.sessionStorage.setItem(syncRunKey,body.data.run_id);
      const error=new Error(body.detail||body.msg||`请求失败（${response.status}）`);error.status=response.status;throw error;
    }
    return body.data;
  }
  async function syncOperatingData(){
    if(syncLoading||progressLoading)return;
    syncLoading=true;
    const update=text=>{const button=q("#bizSync");if(button){button.disabled=syncLoading;button.textContent=text}};
    update("正在连接同步服务…");
    let runId=window.sessionStorage.getItem(syncRunKey)||"";
    try{
      let run=runId?await progressApi(`/xinlan/integration/incremental-sync/${encodeURIComponent(runId)}`):await progressApi("/xinlan/integration/incremental-sync",{method:"POST"});
      runId=run.run_id;window.sessionStorage.setItem(syncRunKey,runId);
      const deadline=Date.now()+10*60*1000;
      while(run.status==="QUEUED"||run.status==="RUNNING"){
        if(Date.now()>=deadline){toast("同步仍在进行，请稍后再次点击查看结果");return}
        await new Promise(resolve=>setTimeout(resolve,2000));
        run=await progressApi(`/xinlan/integration/incremental-sync/${encodeURIComponent(runId)}`);
      }
      window.sessionStorage.removeItem(syncRunKey);
      if(run.status!=="SUCCESS")throw new Error(run.message||"增量同步失败，请查看数据同步记录");
      // 订单先返回并绘制；纱线摘要和设备负荷在后台补齐，避免一个慢接口
      // 把同步完成后的首屏整体卡住。
      const [ok]=await Promise.all([
        loadProgress({render:true}),
        backendMachineLoad({render:false,notify:false}),
      ]);
      if(state.mode==="progress")renderProgress();
      else if(state.mode==="monitor")renderMonitor();
      else if(state.mode==="load")renderLoad(true);
      toast(ok?"同步完成，已刷新页面":"同步完成，请刷新页面重试");
    }catch(error){
      if(error.status===404)window.sessionStorage.removeItem(syncRunKey);
      toast(error.message||"同步请求失败；再次点击可查询已有任务");
    }finally{syncLoading=false;update("同步运营数据")}
  }
  function mapProgressRow(row){
    // 计划进度和实际报工进度分开：没有报工时显示“待报工”，不能把数据缺失显示成 0%。
    const progress=Number.isFinite(Number(row.progress))?Number(row.progress):0;
    return {...row,qty:Number(row.qty||0),customerQty:Number(row.customer_qty||0),dye:Number(row.dye||0),weave:Number(row.weave||0),ship:Number(row.ship||0),progress,progressText:row.progress_text||"待报工",progressState:row.progress_state||"UNREPORTED",material:row.material||"待核验",materialState:row.material_state||row.material||"待核验",materialText:row.material_text||"",riskText:row.risk_text||"",expectedFinish:row.due};
  }
  let yarnSummaryRequest=null;
  async function loadYarnSummary({render=true}={}){
    if(yarnSummaryRequest)return yarnSummaryRequest;
    yarnSummaryRequest=(async()=>{
      const dashboard=await progressApi("/xinlan/yarn/dashboard");
      yarnSummary=dashboard?.summary?.["14"]||null;
      if(render&&state.mode==="monitor")renderMonitor();
      return true;
    })().catch(()=>false);
    try{return await yarnSummaryRequest}
    finally{yarnSummaryRequest=null}
  }
  async function loadProgress({render=true}={}){
    let request=progressRequest;
    if(!request){
      progressLoading=true;
      request=(async()=>{
        // 产线监控按销售订单一行展示，生产订单号显示在销售订单下方；
        // 顶部生产订单 KPI 单独按 production_order_count 统计。
        const view="sales";
        const rows=await progressApi(`/xinlan/order-progress?view=${view}`);
        if(!Array.isArray(rows))throw new Error("订单状态接口未返回数组");
        orders=rows.map(mapProgressRow);
        progressHasSnapshot=true;progressError="";return true;
      })().catch(error=>{
        // 失败时保留上一次成功取到的订单集合：清零会让 KPI 从真实数字变成 0，
        // 页面看起来像"没有订单"，而不是"这一次没取到"。
        progressError=error.message;return false;
      });
      progressRequest=request;
    }
    try{
      const ok=await request;
      if(render){
        if(ok){if(state.mode==="progress")renderProgress();else if(state.mode==="monitor")renderMonitor();}
        else if(state.mode==="progress")renderProgress(progressError);
        else if(state.mode==="monitor"){renderMonitor();toast(`订单状态同步失败：${progressError}`)}
      }
      // 纱线 KPI 不阻塞订单表；订单成功后再补充摘要。
      if(ok)void loadYarnSummary({render});
      return ok;
    }finally{
      if(progressRequest===request){progressRequest=null;progressLoading=false;}
    }
  }
  function taskProgress(p){return p?.status==="completed"?100:p?.status==="running"?68:p?.status==="locked"?48:["scheduled","trial"].includes(p?.status)?32:p?.start?20:8}
  function buildOrders(){
    const dbg=debug(),src=dbg.orders||[],plans=dbg.plans||[],chains=dbg.chains||[],nos=new Set([...src.map(x=>x.order),...plans.map(x=>x.order),...chains.map(x=>x.order)].filter(Boolean));
    return [...nos].map(no=>{
      const source=src.find(x=>x.order===no),chain=chains.find(x=>x.order===no),rows=plans.filter(x=>x.order===no),sample=source||chain||rows[0]||{};
      const qty=Number(source?.productionOrderQty??source?.qty??chain?.orderQty??chain?.qty??sample.sourceQty??rows.reduce((sum,x)=>sum+Number(x.qty||0),0)??0);
      const sales=source?.sales||sample.sales||"—",customer=source?.customer||sample.customer||"—",product=source?.product||sample.product||"—",spec=source?.spec||sample.spec||"",color=source?.color||sample.color||"",due=dateOnly(source?.due||sample.due||"");
      const dyeRows=rows.filter(x=>processGroup(x)==="dye"),weaveRows=rows.filter(x=>processGroup(x)==="weave");
      const avg=list=>list.length?Math.round(list.reduce((sum,x)=>sum+taskProgress(x),0)/list.length):0;
      const dye=avg(dyeRows),weave=avg(weaveRows),progress=rows.length?Math.round(dyeRows.length&&weaveRows.length?dye*.45+weave*.55:avg(rows)):source?.batchConfirmed?15:5;
      const running=rows.find(x=>x.status==="running"),next=rows.filter(x=>x.status!=="completed").sort((a,b)=>String(a.start||"9999").localeCompare(String(b.start||"9999")))[0];
      let status="待排产",stage="待排产";
      if(rows.length&&rows.every(x=>x.status==="completed")){status="待出货";stage="成品待出货"}
      else if(running){status="生产中";stage=running.process||"生产中"}
      else if(rows.some(x=>["locked","scheduled","trial"].includes(x.status))){status="排产中";stage=next?.process||"排产中"}
      else if(source?.batchConfirmed){status="领纱中";stage="领纱"}
      const material=master().getMaterialForOrder?.(no,product,spec,color)||null,need=Math.max(0,Math.round(qty*.118)),stock=material?Number(master().materialAvailable?.(material)||0):0;
      const transit=(master().state?.transits||[]).filter(x=>x.code===material?.code&&!['received','cancelled'].includes(x.status)).reduce((sum,x)=>sum+Math.max(0,Number(x.qty||0)-Number(x.received||0)),0);
      const gap=material?Math.max(0,need-stock-transit):0;
      const latest=[...rows.map(planEnd),...chains.filter(x=>x.order===no).map(x=>dateOnly(x.expectedFinish||x.plannedFinish))].filter(Boolean).sort().at(-1)||"";
      let risk="good",riskText="预计按期";
      if(gap>0){risk="danger";riskText=`缺料${gap.toLocaleString()}kg`}
      else if(latest&&due&&latest>due){risk="danger";riskText=`预计完工${latest}`}
      else{const td=parseDate(today()),dd=parseDate(due);if(status!=="待出货"&&td&&dd&&(dd-td)/DAY<=7){risk="warn";riskText="进入7天交期窗口"}}
      const materialText=!material?"主纱待挂接":gap>0?`原纱缺${gap.toLocaleString()}kg`:stock<need?`采购保障（${transit.toLocaleString()}kg）`:"齐套";
      return {order:sales,mo:no,customer,product,spec,color,qty,due,progress:Math.max(0,Math.min(100,progress)),status,risk,riskText,stage,dye,weave,ship:0,material:materialText,materialCode:material?.code||"",need,stock,transit,gap,expectedFinish:latest};
    }).sort((a,b)=>String(a.due||"9999").localeCompare(String(b.due||"9999"))||b.gap-a.gap);
  }
  function buildDevices(){
    const api=master(),machines=api.state?.machines||[],plans=debug().plans||[],start=today(),horizon=14,rows=[];
    machines.forEach(machine=>{
      let available=0,occupied=0;const daily=[];
      for(let i=0;i<horizon;i++){
        const day=addDays(start,i),hours=api.isMachineAvailableOn?.(machine,day)?Number(api.getWorkingHours?.(machine,day)||0):0;
        const active=plans.filter(p=>p.machine===machine.id&&p.start&&!['completed','cancelled','unscheduled'].includes(p.status)&&dateOnly(p.start)<=day&&planEnd(p)>=day);
        const used=active.length?hours*active.length:0;available+=hours;occupied+=used;daily.push(hours?Math.round(used/hours*100):0);
      }
      const load=available?Math.round(occupied/available*100):0,stopped=machine.currentStatus==="fault"||machine.status==="fault"||(!available&&machine.status!=="normal"),stateText=stopped?"停机":machine.status==="standby"?"待机":"运行";
      let free="未来14天无空档";for(let i=0;i<horizon;i++){const day=addDays(start,i),availableDay=api.isMachineAvailableOn?.(machine,day),has=plans.some(p=>p.machine===machine.id&&p.start&&!['completed','cancelled','unscheduled'].includes(p.status)&&dateOnly(p.start)<=day&&planEnd(p)>=day);if(availableDay&&!has){free=day;break}}
      const risk=stopped?"故障":load>=95?"高负荷":load>=85?"关注":load<=60?"可承接":"正常";
      rows.push({code:machine.id,workshop:machine.workshop,type:machine.type||machine.name||"设备",load,free,orders:new Set(plans.filter(p=>p.machine===machine.id&&!['completed','cancelled'].includes(p.status)).map(p=>p.order)).size,state:stateText,risk,available,occupied,bars:daily});
    });
    const av=rows.reduce((s,x)=>s+x.available,0),oc=rows.reduce((s,x)=>s+x.occupied,0);loadStats={avg:av?Math.round(oc/av*100):0,high:rows.filter(x=>x.load>=90&&!['停机'].includes(x.state)).length,stopped:rows.filter(x=>x.state==="停机").length,available:av,occupied:oc};
    return rows;
  }
  function buildWorkshops(){
    const groups=new Map();
    devices.forEach(d=>{
      const g=groups.get(d.workshop)||{name:d.workshop,available:0,occupied:0,count:0,daily:new Map()};
      g.available+=d.available;g.occupied+=d.occupied;g.count++;
      (d.daily||[]).forEach(day=>{
        const total=g.daily.get(day.date)||{date:day.date,available_minutes:0,planned_minutes:0};
        total.available_minutes+=Number(day.available_minutes||0);
        total.planned_minutes+=Number(day.planned_minutes||0);
        g.daily.set(day.date,total);
      });
      groups.set(d.workshop,g);
    });
    // 车间主数据里有、但本轮一台设备都没进结果的车间也要列出，
    // 否则页面只见到少数车间，会被读成"其他车间不参与排产"。
    const covered=new Set(groups.keys());
    allWorkshopNames.filter(name=>name&&!covered.has(name)).forEach(name=>groups.set(name,{name,available:0,occupied:0,count:0,daily:new Map()}));
    return [...groups.values()].map(g=>{
      const daily=[...g.daily.values()].sort((a,b)=>a.date.localeCompare(b.date)).map(day=>({...day,load_percent:day.available_minutes?Number((day.planned_minutes/day.available_minutes*100).toFixed(2)):day.planned_minutes?100:0}));
      // 有设备但窗口内一条任务都没有，和压根没录入设备是两回事，分开标注原因。
      const cap=g.count?`可用${Math.round(g.available)}工时${g.occupied?"":" · 窗口内无任务"}`:"车间未录入设备";
      return {name:g.name,sub:g.count?`${g.count}台/线`:"无设备主数据",load:g.available?Number((g.occupied/g.available*100).toFixed(2)):0,cap,daily,bars:daily.map(day=>day.load_percent)};
    }).sort((a,b)=>b.load-a.load);
  }
  function renderDailyBars(workshop){
    return (workshop.daily||[]).map(day=>{
      const load=Number(day.load_percent||0),hours=n=>Number((Number(n||0)/60).toFixed(2));
      const title=`${day.date}：负荷 ${load}%；计划 ${hours(day.planned_minutes)}小时 / 可用 ${hours(day.available_minutes)}小时`;
      return `<i class="${load>=95?'over':load>=85?'hot':''}" style="height:${load?Math.max(3,Math.min(36,load*.36)):2}px;min-height:0;opacity:${load?1:.3}" title="${esc(title)}" aria-label="${esc(title)}"></i>`;
    }).join("");
  }
  function buildShortages(){
    const rows=[];
    orders.forEach(o=>{if(!o.materialCode)return;rows.push({mo:o.mo,order:o.order,item:o.materialCode,name:master().getMaterial?.(o.materialCode)?.name||"主纱",need:o.need,stock:o.stock,transit:o.transit,gap:o.gap,date:o.due||today(),source:`${o.mo} · ${o.product}`,level:o.gap>0?"加急":o.stock<o.need?"采购保障":"可满足"})});
    (debug().chains||[]).forEach(c=>{const weave=debug().plans?.find(p=>p.id===c.weaveId),machine=master().getMachine?.(weave?.machine),type=String(machine?.type||"").includes("2.5")?"2.5米轴型":String(machine?.type||"").includes("2.2")?"2.2米轴型":"2.3米轴型",need=Math.max(1,Number(c.beamQty||1)),stock=(master().state?.beams||[]).filter(b=>b.type===type&&b.status==="空轴").length,gap=Math.max(0,need-stock);if(gap)rows.push({mo:c.order,order:orders.find(o=>o.mo===c.order)?.order||"—",item:`BEAM-${type}`,name:`${type}织轴`,need,stock,transit:0,gap,date:dateOnly(c.beamNeedAt)||c.due,source:`${c.id} · 织造资源`,level:"关注"})});
    return rows.sort((a,b)=>b.gap-a.gap||String(a.date).localeCompare(String(b.date)));
  }
  function refreshData(){orders=buildOrders();devices=buildDevices();workshops=buildWorkshops();shortages=buildShortages()}
  // 插单接口要求数据库中的数字生产批次 ID，不能再将订单号或原型示例误传给后端。
  let rushBatches=[];
  const rushBatchById=id=>rushBatches.find(batch=>Number(batch.id)===Number(id));
  const rushBatchLabel=batch=>`${batch.batch_no||`批次#${batch.id}`} · ${batch.production_order_no||"未关联生产订单"} · ${batch.product_name||"产品待维护"}`;
  function defaultInsertBatchId(){return rushBatches[0]?.id||""}
  function esc(v){return String(v??"").replace(/[&<>\"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
  function toast(msg){const el=q("#bizToast");el.textContent=msg;el.classList.add("show");clearTimeout(el._t);el._t=setTimeout(()=>el.classList.remove("show"),2200)}
  function setActions(html){q("#bizActions").innerHTML=html}
  function openDrawer(title,sub,html,primary){q("#bizDrawerTitle").textContent=title;q("#bizDrawerSub").textContent=sub||"";q("#bizDrawerBody").innerHTML=html;q("#bizDrawerPrimary").style.display=primary?"inline-flex":"none";q("#bizDrawerPrimary").textContent=primary?.label||"确定";q("#bizDrawerPrimary").onclick=primary?.action||null;q("#bizDrawerMask").classList.add("open")}
  function closeDrawer(){q("#bizDrawerMask").classList.remove("open")}
  function pctClass(n){return n>=95?"danger":n>=85?"warn":"good"}
  function metric(label,value,note,cls=""){return `<div class="metric-card ${cls}"><div class="metric-label">${label}</div><div class="metric-value">${value}</div><div class="metric-note">${note}</div></div>`}
  function formatDateTime(value){
    if(!value)return "-";
    const date=new Date(value);
    return Number.isNaN(date.getTime())?String(value):date.toLocaleString("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
  }
  function render(mode){
    state.mode=mode;host.dataset.currentMode=mode;
    const [title,sub]=meta[mode]||meta.monitor;q("#bizTitle").textContent=title;q("#bizSubtitle").textContent=sub;
    if(mode==="progress"){
      if(!progressHasSnapshot)orders=[];
      renderProgress();
      loadProgress();
      return;
    }
    if(mode==="monitor"){
      if(!progressHasSnapshot)orders=[];
      devices=[];workshops=[];shortages=[];
      renderMonitor();
      loadProgress();
      window.setTimeout(backendMachineLoad,0);
      return;
    }
    if(mode==="load"){
      orders=[];devices=[];workshops=[];shortages=[];
      renderLoad();
      window.setTimeout(backendMachineLoad,0);
      return;
    }
    if(mode==="rush"){
      renderRush();
      loadRushBatches();
      return;
    }
    refreshData();
    // 设备类页面等待后端返回真实主数据，避免先闪现原型中的虚构车间。
    if(mode==="monitor"||mode==="load"){
      devices=[];
      workshops=[];
    }
    ({monitor:renderMonitor,rush:renderRush,load:renderLoad}[mode]||renderMonitor)();
  }
  function renderMonitor(){
    setActions(`<button class="btn" id="bizSync">同步运营数据</button><button class="btn" id="bizProgress">订单进度跟踪</button><button class="btn primary" id="bizOpenPlan">进入联动排产</button>`);
    const riskOrders=orders.filter(o=>o.risk==="warn"||o.risk==="danger");
    const risk=orders.filter(o=>o.risk!=="good").length;
    const riskTodoCount=progressHasSnapshot?riskOrders.length:"—";
    const snapshotNote=progressError
      ? progressHasSnapshot?`上次成功数据；本次读取失败：${progressError}`:`读取失败：${progressError}`
      : progressHasSnapshot?"按销售订单统计":progressLoading?"正在读取销售订单":"尚未读取销售订单";
    // 当前生产订单只按生产订单表计数。接口新版本返回 production_order_count；
    // 兼容后端热重载期间的旧响应，按合并行中的生产订单号回算，绝不回退到销售订单数量。
    const productionOrderCount=orders.reduce((sum,o)=>{
      const explicit=Number(o.production_order_count);
      if(Number.isFinite(explicit)&&explicit>=0)return sum+explicit;
      return sum+String(o.mo||"").split("、").map(v=>v.trim()).filter(Boolean).length;
    },0);
    const cardValue=(value,unit)=>progressHasSnapshot?`${value}${unit}`:"—";
    const poolPlans=master().state?.plans||debug().plans||[];
    q("#bizContent").innerHTML=`
      <div class="metric-grid">${metric("当前生产订单",productionOrderCount||progressError?productionOrderCount||"—":0,progressError?`订单状态获取失败：${progressError}`:"来自统一生产订单池")}${metric("计划按期率",orders.length?Math.round(orders.filter(o=>o.risk!=="danger").length/orders.length*100)+"%":"—","按当前计划完工与物料齐套测算",orders.some(o=>o.risk==="danger")?"warn":"good")}${metric("当前风险订单",risk,`${orders.filter(o=>o.risk==="danger").length}条阻断，${orders.filter(o=>o.risk==="warn").length}条关注`,risk?"danger":"good")}${metric("资源硬锁定批次",new Set(poolPlans.filter(p=>p.status==="locked").map(p=>p.order)).size,debug().execution?.current?.()?.state==="PUBLISHED"?"当前版本已生成MES下发包":"按具体资源锁定回执统计","good")}</div>
      <div class="alert"><span>!</span><div><b>今日排产关注：</b>${orders.find(o=>o.risk==="danger")?`${orders.find(o=>o.risk==="danger").mo||"待排产"}：${orders.find(o=>o.risk==="danger").riskText}`:"当前没有硬阻断订单"}；${workshops[0]?`${workshops[0].name}未来14天加权负荷${workshops[0].load}%`:"暂无车间负荷"}；${devices.find(d=>d.state==="停机")?`${devices.find(d=>d.state==="停机").code}处于停机状态`:"设备状态正常"}。</div></div>
      <div class="split"><section class="panel"><div class="panel-head"><div><div class="panel-title">车间未来14天负荷</div></div><span class="spacer"></span><span class="count">更新于 ${new Date().toLocaleTimeString("zh-CN",{hour:"2-digit",minute:"2-digit",hour12:false})}</span></div><div class="workshop-list">${workshops.map(w=>`<div class="workshop-row"><div class="workshop-name"><strong>${w.name}</strong><span>${w.sub} · ${w.cap}</span></div><div class="progress ${pctClass(w.load)}"><i style="width:${Math.min(w.load,100)}%"></i></div><div class="load-num">${w.load}%</div><div class="mini-bars">${renderDailyBars(w)}</div></div>`).join("")}</div></section>
      <section class="panel"><div class="panel-head"><div class="panel-title">关键状态</div><span class="count">${escapeText(snapshotNote)}</span></div><div class="stage-flow">${["待排产","已建批次","领纱中","排程中","已排产","生产中","待出货"].map(label=>`<div class="stage-step ${label==="生产中"?"good":label==="领纱中"?"warn":""}"><b>${label}</b><span>${cardValue(orders.filter(o=>o.status===label).length,"单")}</span></div>`).join("")}<div class="stage-step ${riskTodoCount!=="—"&&riskTodoCount>0?"danger":"good"}"><b>风险待办</b><span>${cardValue(riskTodoCount,"项")}</span></div></div><div class="panel-head"><div class="panel-title">今日关键提醒</div></div><div style="padding:10px 16px 15px"><ul class="detail-list"><li>${cardValue(orders.filter(o=>o.risk==="warn").length,"条订单")}进入交期关注窗口</li><li>${devices.filter(d=>d.load>=90).length}台/线未来14天负荷达到90%以上</li><li>${yarnSummary?`${Number(yarnSummary.shortage_count||0)}项纱线需求存在净缺口（净缺口 ${Number(yarnSummary.total_net_gap||0).toLocaleString()}kg）`:'纱线净缺口待同步'}</li><li>${devices.filter(d=>d.state==="停机").length}台设备停机，不计入可用产能</li></ul></div></section></div>
      <section class="panel"><div class="panel-head"><div><div class="panel-title">订单交付风险</div><div class="panel-sub">按销售订单一行展示，销售订单下方显示对应生产订单；进度分母为生产订单量</div></div><span class="spacer"></span><span class="count">${orders.length}个销售订单</span></div><div class="table-wrap"><table class="data-table"><thead><tr><th style="width:12%">销售订单</th><th style="width:17%">客户 / 产品</th><th style="width:9%">生产订单量</th><th style="width:9%">客户要求量</th><th style="width:10%">交期</th><th style="width:10%">当前环节</th><th style="width:14%">进度</th><th style="width:11%">齐套情况</th><th style="width:8%">操作</th></tr></thead><tbody id="monitorRows"></tbody></table></div><div class="pagination-bar" id="monitorPagination"></div></section>`;
    const orderIndex=new Map(orders.map((o,i)=>[o,i]));
    let monitorPager=null;
    const drawMonitorRows=()=>{
      const rows=monitorPager?monitorPager.slice(orders):orders;
      q("#monitorRows").innerHTML=rows.map(o=>`<tr><td><strong>${o.order}</strong>${o.mo?`<span class="sub">${escapeText(o.mo)}</span>`:""}</td><td><strong>${o.customer}</strong><span class="sub">${o.product}</span></td><td>${o.qty.toLocaleString()}米</td><td>${o.customerQty?`${o.customerQty.toLocaleString()}米`:'—'}</td><td>${o.due}<span class="sub ${o.risk==='danger'?'risk-chip':''}">${o.riskText}</span></td><td><span class="status ${o.risk}">${o.stage}</span><span class="sub">${o.status}</span></td><td><div class="progress ${o.risk}"><i style="width:${o.progress}%"></i></div><span class="sub">${o.progressText}</span></td><td>${o.material}</td><td><button class="btn small" data-order-detail="${orderIndex.get(o)}">详情</button></td></tr>`).join("")||`<tr><td colspan="9"><div class="empty">${progressError&&!progressHasSnapshot?`订单读取失败：${escapeText(progressError)}`:"暂无订单"}</div></td></tr>`;
    };
    monitorPager=window.XinlanPager?.create({bar:q("#monitorPagination"),unit:"单",pageSize:20,onChange:drawMonitorRows})||null;
    q("#monitorRows").onclick=event=>{const btn=event.target.closest?.("[data-order-detail]");if(btn)showOrder(orders[+btn.dataset.orderDetail])};
    drawMonitorRows();
    q("#bizSync").disabled=syncLoading;q("#bizSync").textContent=syncLoading?"正在连接同步服务…":"同步运营数据";
    q("#bizSync").onclick=syncOperatingData;q("#bizProgress").onclick=()=>switchMode("progress");q("#bizOpenPlan").onclick=()=>openPlan("overview");
  }
  function renderProgress(errorMessage=""){
    setActions(`<button class="btn" id="progressSync">同步订单进度</button><button class="btn primary" id="progressExport">导出进度报表</button>`);
    q("#bizContent").innerHTML=`<div class="metric-grid">${metric("跟踪订单",orders.length,"按销售订单头统计，含未进入排产池的上游订单")}${metric("生产中",orders.filter(o=>o.status==="生产中").length,`印染/织造任务实时汇总`,"good")}${metric("风险订单",orders.filter(o=>o.risk!=="good").length,"按交期、计划完工和齐套状态测算",orders.some(o=>o.risk==="danger")?"danger":"good")}${metric("待出货",orders.filter(o=>o.status==="待出货").length,`合计 ${orders.filter(o=>o.status==="待出货").reduce((s,o)=>s+o.qty,0).toLocaleString()}米`)}</div><section class="panel"><div class="toolbar"><input id="progressSearch" placeholder="搜索订单、客户、产品或业务员"/><select id="progressState"><option value="">全部状态</option><option>领纱中</option><option>排程中</option><option>已排产</option><option>已建批次</option><option>生产中</option><option>待出货</option><option>待排产</option></select><select id="progressRisk"><option value="">全部风险</option><option value="risk">仅看风险</option></select><button class="btn small" id="progressReset">重置</button><span class="spacer"></span><span class="count" id="progressCount"></span></div><div class="table-wrap"><table class="data-table"><thead><tr><th style="width:9%">订单</th><th style="width:15%">客户 / 产品</th><th style="width:8%">生产订单量</th><th style="width:8%">客户要求量</th><th style="width:9%">交期</th><th style="width:7%">采购</th><th style="width:7%">委外</th><th style="width:7%">印染</th><th style="width:7%">织造</th><th style="width:7%">出货</th><th style="width:8%">整体进度</th><th style="width:7%">状态</th><th style="width:6%">操作</th></tr></thead><tbody id="progressBody"></tbody></table></div></section>`;
    const draw=()=>{const s=q("#progressSearch").value.trim().toLowerCase(),st=q("#progressState").value,r=q("#progressRisk").value;const list=orders.filter(o=>(!s||[o.order,o.mo,o.customer,o.product].join(" ").toLowerCase().includes(s))&&(!st||o.status===st)&&(!r||o.risk!=="good"));q("#progressCount").textContent=`当前 ${list.length} 条`;q("#progressBody").innerHTML=list.map((o)=>`<tr><td><strong>${o.order}</strong><span class="sub">${o.mo||"待排产"}</span></td><td><strong>${o.customer||"—"}</strong><span class="sub">${o.product||"—"}</span></td><td>${o.qty.toLocaleString()}米</td><td>${o.customerQty?`${o.customerQty.toLocaleString()}米`:'—'}</td><td>${o.due}<span class="sub">${o.riskText}</span></td><td><span class="status ${o.material.includes('缺')?'danger':o.material==='已齐套'?'good':'gray'}">${o.material}</span></td><td><span class="status gray">无委外</span></td><td>${o.dye}%</td><td>${o.weave}%</td><td>${o.ship.toLocaleString()}米</td><td><div class="progress ${o.risk}"><i style="width:${o.progress}%"></i></div><span class="sub">${o.progressText}</span></td><td><span class="status ${o.risk}">${o.status}</span></td><td><button class="btn small" data-progress-order="${o.mo||""}">穿透</button></td></tr>`).join("")||`<tr><td colspan="13"><div class="empty">${errorMessage||"没有符合条件的订单"}</div></td></tr>`;qa("[data-progress-order]").forEach(b=>b.onclick=()=>showOrder(orders.find(o=>o.mo===b.dataset.progressOrder))) };["#progressSearch","#progressState","#progressRisk"].forEach(s=>q(s).addEventListener(s==="#progressSearch"?"input":"change",draw));q("#progressReset").onclick=()=>{q("#progressSearch").value="";q("#progressState").value="";q("#progressRisk").value="";draw()};q("#progressSync").onclick=()=>{loadProgress()};q("#progressExport").onclick=()=>downloadCsv("订单进度跟踪.csv",[["订单","生产订单","客户","产品","生产订单量","客户要求量","交期","状态","进度"],...orders.map(o=>[o.order,o.mo,o.customer,o.product,o.qty,o.customerQty,o.due,o.status,o.progressText])]);draw();
  }
  function renderRush(){
    setActions(`<button class="btn" id="rushHistory">插单分析记录</button><button class="btn primary" id="rushAnalyzeTop">开始插单分析</button>`);
    const batchOptions=rushBatches.map(batch=>`<option value="${esc(batch.id)}">${esc(rushBatchLabel(batch))}${batch.sales_order_no?` · ${esc(batch.sales_order_no)}`:""}</option>`).join("");
    // 优先级、影响范围、委外选项
    // 优先级两档都会送到后端：GRADE 按客户等级允许延期天数放宽交期，HARD_DUE 一分不松。
    const PRIORITY_OPTIONS=`<option value="GRADE" selected>按客户等级放宽（默认）</option><option value="HARD_DUE">硬卡承诺交期（急单）</option>`;
    const OUTSOURCE_OPTIONS=`<option value="允许建议" selected>允许建议</option><option value="不允许">不允许</option>`;
    q("#bizContent").innerHTML=`<section class="panel"><div class="panel-head"><div><div class="panel-title">待分析订单</div><div class="panel-sub">只生成模拟方案，不直接移动已锁任务</div></div></div><div class="form-grid">
<div class="form-item"><label>生产批次</label><select id="rushBatch"><option value="">${rushBatches.length?"请选择生产批次":"正在加载..."}</option>${batchOptions}</select></div>
<div class="form-item"><label>客户</label><input id="rushCustomer" readonly value="—"/></div>
<div class="form-item wide"><label>产品 / 颜色 / 规格</label><input id="rushProduct" readonly value="—"/></div>
<div class="form-item"><label>数量（米）</label><input id="rushQty" type="number" min="0.001"/></div>
<div class="form-item"><label>生产订单承诺交期</label><input id="rushCommitmentDue" readonly value="未设置"/></div>
<div class="form-item"><label>优先级（交期额度）</label><select id="rushPriority">${PRIORITY_OPTIONS}</select></div>
<div class="form-item"><label>已锁计划</label><input readonly value="全部冻结避让"/></div>
<div class="form-item"><label>允许委外</label><select id="rushOutsource">${OUTSOURCE_OPTIONS}</select></div>
<div class="form-item wide"><label>业务说明</label><textarea id="rushRemark" rows="2" placeholder="如：客户活动款，首批 6000 米需提前..."></textarea></div>
<div class="form-actions"><button class="btn" id="rushClear">清空</button><button class="btn primary" id="rushAnalyze">分析最佳插入方案</button></div>
</div></section><div id="rushResult"><section class="panel"><div class="empty"><b>尚未执行插单分析</b>系统将冻结已锁计划，并比较多个资源和时窗组合。</div></section></div>`;
    const fillByBatch=()=>{
      const batch=rushBatchById(q("#rushBatch")?.value);
      if(!batch){q("#rushCustomer").value="—";q("#rushProduct").value="—";q("#rushQty").value="";q("#rushCommitmentDue").value="未设置";return;}
      q("#rushCustomer").value=batch.customer_name||"客户待维护";
      q("#rushProduct").value=batch.product_name||"产品待维护";
      q("#rushQty").value=batch.quantity??"";
      const commitmentDue=dateOnly(batch.planning_due_date);
      q("#rushCommitmentDue").value=/^\d{4}-\d{2}-\d{2}$/.test(commitmentDue)?commitmentDue:"未设置";
    };
    q("#rushBatch").onchange=fillByBatch;fillByBatch();
    q("#rushAnalyze").onclick=backendInsertAnalysis;q("#rushAnalyzeTop").onclick=backendInsertAnalysis;
    q("#rushClear").onclick=()=>{q("#rushBatch").value="";fillByBatch();q("#rushRemark").value="";q("#rushPriority").value="GRADE";q("#rushOutsource").value="允许建议"};
    q("#rushHistory").onclick=()=>toast("每次插单试算都会作为写请求记入操作日志，业务说明显示在「审计日志」页详情里，可按订单号或说明文字搜索");
  }
  async function loadRushBatches(){
    try{
      const rows=await window.XinlanBackend?.productionBatches?.list();
      rushBatches=Array.isArray(rows)?rows:[];
      if(state.mode==="rush")renderRush();
    }catch(error){rushBatches=[];if(state.mode==="rush"){renderRush();toast(`生产批次加载失败：${error.message}`)}}
  }
  function renderLoad(){
    setActions(`<button class="btn" id="loadSync">刷新设备负荷</button><button class="btn primary" id="loadExport">导出设备负荷</button>`);
    q("#bizContent").innerHTML=`<div class="metric-grid">${metric("统计设备",devices.length+"台/线","当前同步设备主数据")}${metric("加权平均负荷",loadStats.avg+"%",`占用${Math.round(loadStats.occupied)}h / 可用${Math.round(loadStats.available)}h`,loadStats.avg>=90?"warn":"good")}${metric("高负荷资源",loadStats.high+"项","负荷 ≥ 85%",loadStats.high?"warn":"good")}${metric("停机资源",loadStats.stopped+"台","停机、故障和保养时段不计可用产能",loadStats.stopped?"danger":"good")}</div><section class="panel"><div class="panel-head"><div><div class="panel-title">车间负荷概览</div><div class="panel-sub">${loadWindowDescription}；负荷仅统计正式确认方案；设备状态按设备档案显示，执行核实结果见详情；最早可用、可承接均按计划判断</div></div></div><div class="workshop-list">${workshops.map(w=>`<div class="workshop-row"><div class="workshop-name"><strong>${w.name}</strong><span>${w.sub}</span></div><div class="progress ${pctClass(w.load)}"><i style="width:${w.load}%"></i></div><div class="load-num">${w.load}%</div><div class="mini-bars">${renderDailyBars(w)}</div></div>`).join("")}</div></section><section class="panel"><div class="toolbar"><input id="loadSearch" placeholder="搜索设备、车间或机型"/><select id="loadWorkshop"><option value="">全部车间</option>${[...new Set(devices.map(d=>d.workshop))].map(x=>`<option>${x}</option>`).join("")}</select><select id="loadRisk"><option value="">全部负荷</option><option value="high">高负荷</option><option value="free">可承接</option><option value="fault">停机</option></select><button class="btn small" id="loadReset">重置</button><span class="spacer"></span><span class="count" id="loadCount"></span></div><div class="table-wrap"><table class="data-table"><thead><tr><th>设备 / 机组</th><th>车间</th><th>类型</th><th>${loadWindowLabel}负荷</th><th>计划任务</th><th>最早可用</th><th>设备状态</th><th>判断</th><th>操作</th></tr></thead><tbody id="loadBody"></tbody></table></div></section>`;
    const draw=()=>{const s=q("#loadSearch").value.trim().toLowerCase(),w=q("#loadWorkshop").value,r=q("#loadRisk").value;const list=devices.filter(d=>(!s||[d.code,d.workshop,d.type].join(" ").toLowerCase().includes(s))&&(!w||d.workshop===w)&&(!r||(r==='high'&&d.load>=85)||(r==='free'&&d.risk==='可承接')||(r==='fault'&&d.stopped)));q("#loadCount").textContent=`当前 ${list.length} 条`;q("#loadBody").innerHTML=list.map((d,i)=>`<tr><td><strong>${d.code}</strong></td><td>${d.workshop}</td><td>${esc(d.type)}</td><td><div class="progress ${d.stopped?'danger':pctClass(d.load)}"><i style="width:${Math.min(d.load,100)}%"></i></div><span class="sub">${d.load}%</span></td><td>${d.orders}条</td><td title="${esc(d.availabilityBasis)}">${esc(d.free)}</td><td><span title="${esc(d.stateBasis)}" class="status ${d.stopped?'danger':'gray'}">${esc(d.state)}</span></td><td><span class="status ${d.risk==='高负荷'||d.risk==='故障'?'danger':d.risk==='可承接'?'good':'gray'}">${d.risk}</span></td><td><button class="btn small" data-device="${d.code}">查看计划</button></td></tr>`).join("")};["#loadSearch","#loadWorkshop","#loadRisk"].forEach(s=>q(s).addEventListener(s==="#loadSearch"?"input":"change",draw));q("#loadReset").onclick=()=>{q("#loadSearch").value="";q("#loadWorkshop").value="";q("#loadRisk").value="";draw()};q("#loadExport").onclick=()=>downloadCsv("设备负荷.csv",[["设备","车间","类型","正式计划负荷","最早可用","状态","判断","依据","执行来源","同步时间"],...devices.map(d=>[d.code,d.workshop,d.type,d.load+"%",d.free,d.state,d.risk,d.availabilityBasis,d.source,d.observed])]);q("#loadBody").addEventListener("click",e=>{const b=e.target.closest("[data-device]");if(!b)return;const d=devices.find(x=>x.code===b.dataset.device);openDrawer(`${d.code} 设备计划`,`${d.workshop} · ${d.type}`,`<div class="detail-grid"><div class="detail-item"><span>${loadWindowLabel}负荷</span><b>${d.load}%</b></div><div class="detail-item"><span>最早可用</span><b>${d.free}</b></div><div class="detail-item"><span>计划任务</span><b>${d.orders}条</b></div><div class="detail-item"><span>设备状态</span><b>${d.state}</b></div></div><div class="detail-section"><h3>执行依据</h3><ul class="detail-list"><li>${esc(d.stateBasis)}</li><li>来源：${esc(d.source)}；同步时间：${esc(d.observed)}</li><li>可用时间依据：${esc(d.availabilityBasis)}</li>${d.evidence.map(e=>`<li>${esc(e.source)} / ${esc(e.source_id)}：${esc(e.source_status||"未知")}；${esc(e.reason||e.state)}</li>`).join("")}</ul></div><div class="detail-section"><h3>负荷判断</h3><ul class="detail-list"><li>最早可用按正式计划、有效预占及不可生产日历，结合已知预计执行结束时间，从当前时刻起计算计划空档候选；没有指定订单时长，不保证特定订单可以排入。</li><li>设备故障、保养及日历停机时段不计入可用产能。</li><li>负荷按窗口内任务计划工时除以日历可用工时计算；缺少班次数据时按自然时间扣减已知停机时段，不等同于实际运行率。</li></ul></div>`,{label:"进入车间排产",action:()=>openPlan(d.workshop.includes('织造')?'weaving':'dye')})});draw();
  }
  function showOrder(o){
    if(!o)return;
    const esc=v=>String(v??"—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
    const stages=Array.isArray(o.stages)?o.stages:[];
    const batches=Array.isArray(o.batches)?o.batches:[];
    const stageHtml=stages.map(s=>{
      const production=String(s.stage).includes("染")||s.stage==="织造";
      const label=production?`${Number(s.progress||0)}%`:s.status;
      const cls=s.status==="完成"?"good":String(s.status||"").includes("缺")?"danger":production&&Number(s.progress)>0?"warn":"";
      return `<div class="stage-step ${cls}"><b>${esc(s.stage)}</b><span>${esc(label)}</span></div>`;
    }).join("");
    const batchHtml=batches.length?`<div class="detail-section"><h3>生产批次 / 拆分链路（${batches.length}个批次）</h3><div class="table-wrap"><table class="data-table"><thead><tr><th>生产批次</th><th>数量</th><th>${esc(o.dye_process||"印染")}累计</th><th>织造累计</th><th>当前环节</th><th>纱线齐套</th></tr></thead><tbody>${batches.map(b=>`<tr><td>${esc(b.batch_no)}</td><td>${Number(b.quantity||0).toLocaleString()}米</td><td>${Number(b.dye_qty||0).toLocaleString()}米（${Number(b.dye||0)}%）</td><td>${Number(b.weave_qty||0).toLocaleString()}米（${Number(b.weave||0)}%）</td><td>${esc(b.stage)}${b.estimated?"<span class='sub'>时间估算</span>":""}</td><td>${esc(b.material)}</td></tr>`).join("")}</tbody></table></div></div>`:"";
    openDrawer(`${o.order} 订单进度`,`${o.customer||""} · ${o.product||""}`,
      `<div class="detail-grid"><div class="detail-item"><span>生产订单</span><b>${esc(o.mo||"待排产")}</b></div><div class="detail-item"><span>订单数量</span><b>${o.qty.toLocaleString()}米</b></div><div class="detail-item"><span>客户交期</span><b>${esc(o.due)}</b></div><div class="detail-item"><span>整体进度</span><b>${esc(o.progressText)}</b></div></div><div class="detail-section"><h3>工序进度</h3><div class="stage-flow">${stageHtml}</div></div>${batchHtml}<div class="detail-section"><h3>当前判断</h3><ul class="detail-list"><li>当前环节：${esc(o.stage)}，状态为${esc(o.status)}。</li><li>物料与资源：${esc(o.materialText||o.material)}。</li><li>${esc(o.source_note)}</li><li>${o.risk==='danger'?'存在交期风险，建议查看缺料与联动排产。':esc(o.riskText)}</li></ul></div>`,
      {label:"进入联动排产",action:()=>openPlan("overview")});
  }
  function switchMode(mode){document.querySelectorAll(".sidebar .menu-item").forEach(x=>x.classList.remove("active"));const item=document.querySelector(`.sidebar [data-app-module="business-analysis"][data-module-mode="${mode}"]`);item?.classList.add("active");render(mode)}
  function openPlan(mode,order){closeDrawer();const parent=document.getElementById("planMenuParent");document.querySelectorAll(".sidebar .menu-item").forEach(x=>x.classList.remove("active"));parent?.classList.add("active");window.XinlanModuleRegistry?.show?.("plan");setTimeout(()=>{(window.XinlanDebug||window.XinlanPlanAPI)?.openWorkshop?.(mode||"overview",order||"")},0)}
  function openPurchase(){closeDrawer();const item=document.querySelector('.sidebar [data-app-module="yarn-purchase"][data-module-mode="purchase"]');document.querySelectorAll(".sidebar .menu-item").forEach(x=>x.classList.remove("active"));item?.classList.add("active");window.XinlanModuleRegistry?.show?.("yarn-purchase","purchase")}
  function downloadCsv(name,rows){const text='\ufeff'+rows.map(r=>r.map(v=>`"${String(v??'').replace(/"/g,'""')}"`).join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);toast("已生成"+name)}
  // 兜底工序名：后端 operation_name 缺失时才按 seq_no 映射到原型图的工序名
  const PROCESS_LABELS=["领纱","整经/球经","束染","浆纱交接","织造","首批出货","后整","成品入库"];
  function processLabel(seq){return PROCESS_LABELS[Number(seq||0)-1]||`工序${seq||"-"}`}
  function processNote(step){
    const code=step.machine_code||"";
    const dur=Number(step.duration_minutes||0);
    return `${code||"未分配设备"} · 节拍 ${fmtDuration(dur)}`;
  }
  function dateMD(v){const d=v?new Date(v):null;if(!d||Number.isNaN(d.getTime()))return"-";return `${String(d.getMonth()+1).padStart(2,"0")}月${String(d.getDate()).padStart(2,"0")}日`}
  function timeHH(v){const d=v?new Date(v):null;if(!d||Number.isNaN(d.getTime()))return"";return String(d.getHours()).padStart(2,"0")+":"+String(d.getMinutes()).padStart(2,"0")}
  function dateShort(v){const d=v?new Date(v):null;if(!d||Number.isNaN(d.getTime()))return"-";return `${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`}
  function fmtDuration(minutes){
    const m=Number(minutes||0);
    if(m<=0)return "0 分钟";
    if(m<60)return `${m} 分钟`;
    const h=m/60;
    return h<48?`${h.toFixed(1)} 小时`:`${(h/24).toFixed(1)} 天`;
  }
  const DUE_SOURCE_LABELS={
    USER_INPUT:"页面填写的要求交期",
    PROMISED_DATE:"生产订单承诺交期",
    MISSING:"生产订单承诺交期未维护",
  };
  const EARLIEST_SOURCE_LABELS={
    USER_INPUT:"页面填写的最早开工",
    MATERIAL_READY:"生产批次物料齐套时间",
    MATERIAL_READY_PAST:"批次登记的齐套时间已过，按当前时间试算",
    NOW:"批次无齐套时间，按当前时间",
  };
  const RESOURCE_STATUS_TEXT={OK:"满足",BLOCKED:"不足",NO_BASIS:"无法核算",NO_REQUIREMENT:"未登记需求",NO_DATA:"无库存快照"};
  // 后端已返回工序主数据名称，只有在缺失时才退回按 seq_no 猜名。
  function stepName(step){return step?.operation_name||processLabel(step?.seq_no)}

  async function backendInsertAnalysis(){
    const quantity=Number(q("#rushQty")?.value);
    const batch=rushBatchById(q("#rushBatch")?.value);
    const batchId=batch?Number(batch.id):0;
    if(!Number.isInteger(batchId)||batchId<=0){toast("请先在下拉中选择生产批次");return}
    try{
      // 不再把 earliest_start 写死为当前时间：后端缺省会取批次物料齐套时间，
      // 硬塞当前时间会让齐套时间在未来的批次被误判成可以立即开工。
      const result=await window.XinlanScheduleApi.analyzeInsert({
        batch_id:batchId,
        quantity:quantity>0?quantity:undefined,
        priority:q("#rushPriority")?.value||"GRADE",
        remark:(q("#rushRemark")?.value||"").trim()||undefined,
      });
      const dueUnset=result.status==="DUE_UNSET";
      const dueMissing=dueUnset||result.due_source==="MISSING";
      const tone=result.status==="ON_TIME"?"good":result.status==="AT_RISK"||dueUnset?"warn":"danger";
      const steps=Array.isArray(result.steps)?result.steps:[];
      const impactedTasks=Array.isArray(result.impacted_tasks)?result.impacted_tasks:[];
      const impactedCount=impactedTasks.length;
      const maxDelayMinutes=Number(result.max_delay_minutes||0);
      const frozenCount=Number(result.frozen_task_count||0);
      const movableCount=Number(result.movable_task_count||0);
      const warnings=Array.isArray(result.resource_warnings)?result.resource_warnings:[];
      const blockReasons=Array.isArray(result.block_reasons)?result.block_reasons:[];
      const statusText=dueUnset?"资源可排，未判定按期":result.status==="ON_TIME"?"可以按期完成":result.status==="AT_RISK"?"存在交期风险":"暂不可行";
      // alert 文案：拼设备方案摘要
      const machines=[...new Set(steps.map(s=>s.machine_code).filter(Boolean))].join(" + ")||"未分配设备";
      const summary=result.status==="INFEASIBLE"
        ? `${result.message||"没有找到可用时间窗"}`
        : `采用 "${machines}"，预计 ${dateMD(result.final_end_at)} 完工；冻结 ${frozenCount} 条已锁计划，`
          +(impactedCount?`顺延 ${impactedCount} 条未锁任务，最长后移 ${fmtDuration(maxDelayMinutes)}。`:"未挤动任何未锁任务。");

      // 4 个 metric
      const onTimeDiff=(()=>{if(dueMissing||!result.final_end_at||!result.due_at)return"";try{const d1=new Date(result.final_end_at),d2=new Date(result.due_at);if(Number.isNaN(d1.getTime())||Number.isNaN(d2.getTime()))return"";const days=(d1-d2)/86400000;return days>0?`整体晚于要求${days.toFixed(1)}天`:`整体满足交期`}catch(e){return""}})();
      const dueNote=[DUE_SOURCE_LABELS[result.due_source]||"",
        dueMissing&&!result.due_source?"生产订单承诺交期未维护，无法判断是否按期":"",
        Number(result.due_delay_days)>0?`按客户等级 ${result.customer_level||"未维护"} 放宽 ${result.due_delay_days} 天`
          :result.priority==="HARD_DUE"&&result.due_source==="PROMISED_DATE"?"急单档：不动用客户等级延期额度":"",
      ].filter(Boolean).join(" · ");

      // 工序时间轴节点（原型图6个节点，后端 steps 数可能不同）
      const timelineHtml=steps.length?steps.map((step,i)=>{
        const isLast=i===steps.length-1;
        const skipped=step.status==="SKIPPED";
        const infeasible=step.status==="INFEASIBLE"||skipped;
        const dueUnsetStep=step.status==="DUE_UNSET";
        return `<div class="rush-timeline-node">
          <div class="rush-timeline-bar ${isLast?"end":""}"></div>
          <div class="rush-timeline-card">
            <div class="rush-timeline-label">${esc(stepName(step))}</div>
            <div class="rush-timeline-time">${skipped?"不占用设备":infeasible?"未排入":`${dateShort(step.start_at)} ~ ${dateShort(step.end_at)}`}</div>
            <div class="rush-timeline-note">${infeasible?esc(step.reason||"该工序无法试算"):dueUnsetStep?"无生产订单承诺交期，未判断是否按期":processNote(step)}</div>
          </div>
        </div>`;
      }).join(""):`<div class="empty">该批次没有可供试算的工艺步骤。</div>`;

      // 影响订单表：后端已按「冻结已锁计划 + 重排未锁任务」算出真实后移，逐条展示
      const impactTable=impactedCount?impactedTasks.map(t=>{
        const placed=t.status==="DELAYED";
        return `<tr>
          <td>${esc(t.operation_name||"-")}<span class="sub">${esc(t.task_no||"")}</span></td>
          <td>${esc(t.production_order_no||"-")}<span class="sub">${esc(t.sales_order_no||t.batch_no||"")}</span></td>
          <td>${esc(t.machine_code||"-")}</td>
          <td>${dateShort(t.original_start_at)} ${timeHH(t.original_start_at)}<span class="sub">~ ${dateShort(t.original_end_at)} ${timeHH(t.original_end_at)}</span></td>
          <td>${placed?`${dateShort(t.new_start_at)} ${timeHH(t.new_start_at)}<span class="sub">~ ${dateShort(t.new_end_at)} ${timeHH(t.new_end_at)}</span>`:"未找到可用时窗"}</td>
          <td>${placed?fmtDuration(t.delay_minutes):"—"}</td>
          <td><span class="status ${placed?"warn":"danger"}">${placed?"顺延":"无法安置"}</span></td>
        </tr>`}).join("")
        : `<tr><td colspan="7"><div class="empty">${movableCount?"本次插单落在设备空档内，没有挤动未锁定任务。":"当前方案内全部任务均已锁定，插单只能在已锁计划之外寻找空档。"}</div></td></tr>`;

      // 织轴 / 钢筘 / 纱线校验：协议 §10.3 按历史实际用轴折算需求，§11.2 按规格数量核算空闲，§4.5 要求同时看纱线供应。
      const beam=result.beam_check, reed=result.reed_check, yarn=result.yarn_check;
      const kg=v=>Number(v||0).toLocaleString("zh-CN",{maximumFractionDigits:2});
      const resourceRows=[];
      if(beam){
        const demand=beam.demand||{};
        const beamLedger=beam.ledger_total_count??beam.ledger_available_count;
        const beamAvailable=beam.current_available_count??beam.window_available_count;
        const beamThreshold=beam.threshold??0;
        resourceRows.push(`<tr>
          <td>织轴</td>
          <td>${esc(demand.yarn_spec||beam.preferred_beam_code||"-")}</td>
          <td>${demand.status==="OK"?`${demand.qty} 根`:"—"}</td>
          <td>${beamAvailable} 根<span class="sub">台账现有 ${beamLedger} 根 · 当前可用 ${beamAvailable} 根 · 阈值 ${beamThreshold} 根</span></td>
          <td>${beam.gap} 根</td>
          <td><span class="status ${beam.status==="OK"?"good":"warn"}">${RESOURCE_STATUS_TEXT[beam.status]||beam.status}</span></td>
          <td>${esc(demand.formula||"缺少同品种 + 同原纱规格的有效历史用轴数据")}</td>
        </tr>`);
      }
      if(reed){
        resourceRows.push(`<tr>
          <td>钢筘</td>
          <td>${esc(reed.specification||"-")}</td>
          <td>${reed.required_qty} 把</td>
          <td>${reed.available_qty} 把<span class="sub">库存 ${reed.inventory_qty} − max(在机 ${reed.in_machine_qty}, 已开工预占 ${reed.held_mounted_qty||0}) − 未开工预占 ${(reed.held_qty||0)-(reed.held_mounted_qty||0)}</span></td>
          <td>${reed.gap} 把</td>
          <td><span class="status ${reed.status==="OK"?"good":reed.status==="BLOCKED"?"danger":"warn"}">${RESOURCE_STATUS_TEXT[reed.status]||reed.status}</span></td>
          <td>占用织造时窗${result.turnover_buffer_minutes?`，下机后周转缓冲 ${result.turnover_buffer_minutes} 分钟`:""}</td>
        </tr>`);
      }
      if(yarn&&Array.isArray(yarn.items)){
        yarn.items.forEach(item=>{
          const unit=item.quantity_unit||"kg";
          resourceRows.push(`<tr>
          <td>纱线</td>
          <td>${esc(item.material_name||"原纱")}<span class="sub">${esc(item.material_code||"编码待维护")}${Array.isArray(item.roles)&&item.roles.length?` · ${esc(item.roles.join("/"))}`:""}</span></td>
          <td>${kg(item.required_qty)} ${unit}</td>
          <td>${kg(item.available_qty)} ${unit}<span class="sub">现货 ${kg(item.stock_qty)} + 筒脚 ${kg(item.leftover_qty)} + 本单已领 ${kg(item.picked_qty)} + 待到预支 ${kg(item.inbound_qty)} − 他单开放预占 ${kg(item.reserved_qty)}</span></td>
          <td>${kg(item.gap_qty)} ${unit}</td>
          <td><span class="status ${item.status==="OK"?"good":item.status==="BLOCKED"?"danger":"gray"}">${RESOURCE_STATUS_TEXT[item.status]||item.status}</span></td>
          <td>${esc(item.basis||"")}</td>
        </tr>`);
        });
      }
      const resourcePanel=`<section class="panel">
        <div class="panel-head"><div><div class="panel-title">织轴 / 钢筘 / 纱线校验</div><div class="panel-sub">${beam?`织轴自染色起占用至织造结束${result.turnover_buffer_minutes?` + ${result.turnover_buffer_minutes} 分钟周转缓冲`:""}`:"该工艺路线不含染色或织造工序，不占用织轴和钢筘"}；纱线可用量=现货+筒脚+本单已领+待到按订单顺位预支−他单开放预占</div></div></div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th>资源</th><th>规格 / 原纱</th><th>本次需求</th><th>时窗可用</th><th>缺口</th><th>结论</th><th>核算依据</th></tr></thead>
          <tbody>${resourceRows.join("")||`<tr><td colspan="7"><div class="empty">本次插单未触发织轴、钢筘与纱线校验。</div></td></tr>`}</tbody>
        </table></div>
      </section>`;

      const noticeHtml=[
        ...blockReasons.map(text=>`<div class="alert danger"><span>!</span><div><b>资源不足：</b>${esc(text)}</div></div>`),
        ...warnings.map(text=>`<div class="alert warn"><span>!</span><div><b>数据缺失：</b>${esc(text)}</div></div>`),
      ].join("");

      // 最早开工的时间依据和资源够不够是两件事：缺料时要在标签后面点明，
      // 否则读者会把「齐套时间已过」当成「纱线都备好了」。
      const resourceGapNote=[...blockReasons,...warnings].some(text=>/不足|缺口/.test(String(text)))?"资源仍有缺口，见下方校验":"";
      const earliestBasis=[EARLIEST_SOURCE_LABELS[result.earliest_start_source]||"",resourceGapNote].filter(Boolean).join(" · ");

      q("#rushResult").innerHTML=`
        <div class="alert ${tone}"><span>${tone==="good"?"✓":"!"}</span><div><b>${statusText}：</b>${esc(summary)}</div></div>
        ${noticeHtml}
        <div class="metric-grid">
          ${metric("最早开工",`${dateMD(result.earliest_start)}`,earliestBasis,tone)}
          ${metric("预计完工",`${dateMD(result.final_end_at)}`,[onTimeDiff,dueNote].filter(Boolean).join(" · "),tone)}
          ${metric("受影响任务",`${impactedCount} 条`,impactedCount?`最长后移 ${fmtDuration(maxDelayMinutes)} · 未锁任务共 ${movableCount} 条`:"未挤动任何未锁定任务",impactedCount?"warn":"good")}
          ${metric("冻结已锁计划",`${frozenCount} 项`,"已锁定与执行中任务全部避让，插单不会解锁它们","good")}
        </div>
        <section class="panel">
          <div class="panel-head">
            <div>
              <div class="panel-title">推荐插入方案</div>
              <div class="panel-sub">方案R·${esc(batch.batch_no||"当前订单")}·${esc(result.production_order_no||"-")}·${esc(result.sales_order_no||"-")}·${Number(result.quantity||0).toLocaleString()}米</div>
            </div>
            <span class="spacer"></span>
            <button class="btn small" id="rushCompare">对比备选</button>
            <button class="btn small primary" id="rushApply">引用到联动排产</button>
          </div>
          <div class="rush-timeline">${timelineHtml}</div>
        </section>
        ${resourcePanel}
        <section class="panel">
          <div class="panel-head">
            <div>
              <div class="panel-title">影响订单</div>
              <div class="panel-sub">已锁计划保持原位；下表是被本次插单挤动后需要顺延的未锁定任务，试算不会修改它们</div>
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>工序 / 任务号</th><th>生产订单</th><th>设备</th><th>原计划</th><th>调整后</th><th>后移</th><th>状态</th></tr></thead>
              <tbody>${impactTable}</tbody>
            </table>
          </div>
        </section>
      `;
      q("#rushCompare").onclick=()=>{
        const plans=Array.isArray(result.alternatives)?result.alternatives:[];
        if(plans.length<2){
          openDrawer("备选方案对比","本次试算只找到一套可行安排，没有可对比的备选方案",
            `<div class="empty">推荐方案已是唯一可行方案。若需要更多选择，可在设备主数据或产品资源映射里补充可承接该工序的机台。</div>`);
          return;
        }
        const summary=plans.map(plan=>`<tr><td><b>${esc(plan.label)}</b></td><td>${esc(plan.machine_text||"未分配设备")}</td><td>${dateMD(plan.final_end_at)}</td><td><span class="status ${plan.on_time===null?"gray":plan.on_time?"good":"warn"}">${plan.on_time===null?"未判定交期":plan.on_time?"满足交期":"晚于交期"}</span></td><td>${plan.impacted_task_count} 条</td><td>${fmtDuration(Number(plan.max_delay_minutes||0))}</td></tr>`).join("");
        const details=plans.map(plan=>`<div class="detail-section"><h3>${esc(plan.label)}</h3><ul class="detail-list">${(plan.steps||[]).map(step=>`<li>${esc(step.operation_name||"—")} · ${esc(step.machine_code||"不占设备")} · ${step.start_at?`${dateShort(step.start_at)} ${timeHH(step.start_at)} — ${dateShort(step.end_at)} ${timeHH(step.end_at)}`:esc(step.reason||"未排入")}</li>`).join("")}</ul></div>`).join("");
        openDrawer("备选方案对比","同一插单换设备的代价对比；织轴/钢筘/纱线校验按推荐方案时窗核算，备选方案未重复校验",
          `<div class="table-wrap"><table class="data-table"><thead><tr><th>方案</th><th>设备</th><th>预计完工</th><th>交期</th><th>顺延任务</th><th>最长后移</th></tr></thead><tbody>${summary}</tbody></table></div>${details}`);
      };
      q("#rushApply").onclick=()=>{
        openPlan("overview",result.sales_order_no||"");
        toast(`已跳到联动排产总览（订单 ${result.sales_order_no||"—"}）；本次试算未写入排产数据，该订单若还没有链路，请先在生产批次确认里生成链路再执行正式排产`);
      };
    }catch(error){toast(`插单分析失败：${error.message}`)}
  }
  let machineLoadRequest=null;
  async function backendMachineLoad(options={}){
    if(machineLoadRequest)return machineLoadRequest;
    const request=backendMachineLoadImpl(options);
    machineLoadRequest=request;
    try{return await request}
    finally{if(machineLoadRequest===request)machineLoadRequest=null}
  }
  async function backendMachineLoadImpl({render=true,notify=true}={}){
    try{
      const mode=state.mode;
      // Both pages show the same future fourteen Beijing calendar days, not historical scheme bounds.
      const params={};
      // 车间负荷要覆盖全部车间，先取一次车间主数据；取不到就退回只列有设备的车间。
      const workshopRequest=!allWorkshopNames.length&&window.XinlanScheduleApi?.workshops
        ? window.XinlanScheduleApi.workshops().catch(()=>[])
        : Promise.resolve([]);
      const [workshopRows,rows]=await Promise.all([
        workshopRequest,
        window.XinlanScheduleApi.machineLoad(params),
      ]);
      if(!allWorkshopNames.length){
        allWorkshopNames=(Array.isArray(workshopRows)?workshopRows:[]).map(item=>String(item?.workshop_name||"").trim()).filter(Boolean);
      }
      if(state.mode!==mode)return;
      // 后端负荷数据是权威来源；主数据只补充后端未返回的原型展示字段。
      // 这里的数据全部来自后端 machine-load 接口，不能用原型主数据补回不存在的车间。
      devices=rows.map(row=>{
        const load=Number(row.load_percent||0);
        const rawStatus=String(row.master_status||row.status||"").trim().toUpperCase();
        const displayStatus=row.status==="FAULT"?"停机":({AVAILABLE:"运行",FAULT:"停机",STOPPED:"停机",STOP:"停机",MAINTENANCE:"停机",DISABLED:"停机",INACTIVE:"停机"}[rawStatus]||"待核实");
        const calculatedFrom=Date.parse(row.availability_calculated_from||"");
        const earliest=Date.parse(row.earliest_available_at||"");
        const trusted=Number.isFinite(calculatedFrom);
        const validTime=trusted&&Number.isFinite(earliest)&&earliest>=calculatedFrom;
        const free=validTime?"预计 "+formatDateTime(row.earliest_available_at):
          (trusted&&!row.earliest_available_at?(row.availability_text||"待核实") :"待核实");
        return {code:row.machine_code,name:row.machine_name||row.machine_code,workshop:row.workshop_name||"未分配车间",type:String(row.machine_model||"").trim()||row.machine_type||"工艺未维护",load,available:Number(row.available_minutes||0)/60,occupied:Number(row.planned_minutes||0)/60,locked:Number(row.locked_minutes||0)/60,free,orders:Number(row.task_count||0),state:displayStatus,stateBasis:row.status_basis||"缺少执行依据",source:row.execution_source||"未接入",observed:row.status_updated_at?formatDateTime(row.status_updated_at):"无可信同步时间",evidence:row.execution_evidence||[],warnings:row.data_warnings||[],availabilityBasis:row.availability_basis||"仅按已知计划判断",stopped:row.risk_level==="STOPPED",risk:row.judgment_text||(row.status==="FAULT"||rawStatus==="FAULT"?"故障":displayStatus==="停机"?"不可承接":validTime?"可承接":"待核实"),daily:Array.isArray(row.daily)?row.daily:[],bars:(row.daily||[]).map(day=>Number(day.load_percent||0))};});
      const windowInfo=rows[0]?.window;
      loadWindowLabel="未来14天";
      loadWindowDescription=windowInfo?.from_at&&windowInfo?.to_at?`统计范围：${formatDateTime(windowInfo.from_at)} 至 ${formatDateTime(windowInfo.to_at)}（结束时刻不含）；正式确认方案；${rows.filter(r=>['UNKNOWN','STALE','CONFLICT'].includes(r.execution_state)).length} 台执行状态待核实；${rows[0]?.data_warnings?.length||0} 条执行记录机台未匹配`:'未来14天，北京时间';
      const available=devices.reduce((sum,row)=>sum+row.available,0),occupied=devices.reduce((sum,row)=>sum+row.occupied,0);loadStats={...loadStats,available,occupied,avg:available?Math.round(occupied/available*100):0,high:devices.filter(row=>row.load>=85).length,stopped:devices.filter(row=>row.stopped).length};
      workshops=buildWorkshops();
      if(render){if(state.mode==="load")renderLoad(true);else if(state.mode==="monitor")renderMonitor();}
      if(notify)toast(`已按${loadWindowLabel}重新计算车间负荷`);
      return true;
    }catch(error){if(notify)toast(`设备负荷查询失败：${error.message}`);return false}
  }
  root.addEventListener("click",event=>{const target=event.target.closest?.("#rushAnalyze,#rushAnalyzeTop,#loadSync");if(!target)return;event.preventDefault();event.stopImmediatePropagation();if(target.id.startsWith("rush"))backendInsertAnalysis();else backendMachineLoad()},true);
  q("#bizDrawerClose").onclick=q("#bizDrawerCancel").onclick=closeDrawer;q("#bizDrawerMask").addEventListener("click",e=>{if(e.target===q("#bizDrawerMask"))closeDrawer()});
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name!=="business-analysis")return;render(e.detail.mode||host.dataset.initialMode||"monitor")});
  render(host.dataset.initialMode||"monitor");
})();
