(function(){
  'use strict';
  const DAY=86400000;
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dateOnly=v=>{if(!v)return '';const d=new Date(v);if(isNaN(d.getTime()))return String(v).replaceAll('/','-').slice(0,10);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
  const parseDate=v=>{const s=dateOnly(v);const m=s.match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?new Date(Number(m[1]),Number(m[2])-1,Number(m[3])):null};
  const fmtDate=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  const addDays=(v,n)=>{const d=v instanceof Date?new Date(v):parseDate(v);if(!d)return '';d.setDate(d.getDate()+Number(n||0));return fmtDate(d)};
  const today=()=>{const d=new Date();d.setHours(0,0,0,0);return fmtDate(d)};
  const endExclusive=p=>addDays(p.start,Math.max(1,Number(p.duration||1)));
  const endInclusive=p=>addDays(p.start,Math.max(1,Number(p.duration||1))-1);
  const dbg=()=>window.XinlanDebug;
  const plans=()=>dbg()?.plans||[];
  const chains=()=>dbg()?.chains||[];
  const orders=()=>dbg()?.orders||[];
  const master=()=>window.XinlanMasterData;
  const chainWeaveIds=c=>[...new Set([...(Array.isArray(c?.weaveIds)?c.weaveIds:[]),c?.weaveId].filter(Boolean))];
  const chainWeaves=c=>chainWeaveIds(c).map(id=>plans().find(p=>p.id===id)).filter(Boolean);
  const chainPlans=c=>[...(c?.dyeIds||[]).map(id=>plans().find(p=>p.id===id)).filter(Boolean),...chainWeaves(c)].filter(Boolean);
  const chainDyes=c=>(c?.dyeIds||[]).map(id=>plans().find(p=>p.id===id)).filter(Boolean);
  // 合缸共享任务由后端 merge_members 扇出到多条链路，每条链路只承担自己的份额数量；
  // 拿整任务数量做数量闭合或回写 plan.qty，会让共享任务在两个批次之间来回被改写。
  const mergedTaskShare=(chain,plan)=>Number(chain?.mergedTaskShares?.[plan?.id]);
  const chainPlanQty=(chain,plan)=>{const share=mergedTaskShare(chain,plan);return Number.isFinite(share)?Math.max(0,share):Math.max(0,Number(plan?.qty||0))};
  // 片染、浆纱这类同批次前后道工序各自带同一个批次数量，按任务累加会把 6,000 米的批次算成
  // 12,000（原纱需求量与染色量两处已改成按批次计一次，见 plan-schedule.js）。链路某一段的
  // 数量闭合同样只能按批次计一次；合缸共享任务仍按链级份额（mergedTaskShares）计入。
  const batchQtyKey=plan=>{const text=String(plan?.batchNo||plan?.split||'').trim();return !text||text.startsWith('数据库')?`#${plan?.id??''}`:text};
  // 合缸共享任务的 batchNo 是主批次号，但在本链路里它服务的是本链路的批次；
  // 去重键必须换成本链路批次号，否则同一段会被算成「本批任务 + 共享任务」两次量，
  // 625 米的尾量批次会报出「染色1250米 数量不闭合」并挡住正式排产。
  const legQty=(chain,rows)=>{const seen=new Set();let sum=0,chainBatch=String(chain?.batchNo||'').trim();(rows||[]).forEach(plan=>{const key=chainBatch&&Number.isFinite(mergedTaskShare(chain,plan))?chainBatch:batchQtyKey(plan);if(seen.has(key))return;seen.add(key);sum+=chainPlanQty(chain,plan)});return sum};
  const chainWeave=c=>chainWeaves(c)[0]||null;
  // 工序先后必须以工艺路线的 seq 为准：覆盖层原先写死“染色先于织造”，但路线可能是
  // 织造→片染→预缩，此时织造本就在前。先按 routeCode 命中路线，再依次用 operation
  // 与 process 匹配步骤名（染色任务 process 是“染色”，路线里写的是“片染”）。
  function routeStepsOf(plan){
    const cs=master()?.state?.processRoutes;
    if(!plan||!Array.isArray(cs))return null;
    const code=String(plan.routeCode||'').split('/')[0].trim();
    let route=code?cs.find(row=>String(row.id||'').split('/')[0].trim()===code):null;
    if(!route)route=master()?.getProcessRoute?.(plan)||null;
    return Array.isArray(route?.steps)&&route.steps.length?route.steps:null;
  }
  function routeStepOf(plan){
    const steps=routeStepsOf(plan);if(!steps)return null;
    const names=[plan?.operation,plan?.process].map(v=>String(v||'').trim()).filter(Boolean);
    for(const name of names){const step=steps.find(row=>String(row.process||'').trim()===name);if(step)return step}
    return null;
  }
  // 取不到路线（纯演示数据）时按“染色在前”沿用原有口径，不用本地推断替代未知的路线。
  function isDyeBeforeWeave(chain){
    const dyeSeq=Number(routeStepOf(chainDyes(chain)[0])?.seq),weaveSeq=Number(routeStepOf(chainWeaves(chain)[0])?.seq);
    if(!Number.isFinite(dyeSeq)||!Number.isFinite(weaveSeq))return true;
    return dyeSeq<weaveSeq;
  }
  const isOutsourcePlan=plan=>{
    if(!plan)return false;
    const machine=plan.machine?master()?.getMachine?.(plan.machine):null,text=[plan.workshop,plan.process,plan.notes,plan.source,plan.supplier,plan.machine,machine?.name,machine?.workshop].filter(Boolean).join(' ');
    return /外协|委外|OUTSOURCE/i.test(text);
  };
  const isUnstarted=p=>p&&!['running','completed','locked'].includes(p.status);
  const overlap=(a,b)=>{
    if(!a?.start||!b?.start||!a.machine||a.machine!==b.machine||a.id===b.id)return false;
    const as=parseDate(a.start),ae=parseDate(endExclusive(a)),bs=parseDate(b.start),be=parseDate(endExclusive(b));
    return !!(as&&ae&&bs&&be&&as<be&&bs<ae);
  };
  const preciseTime=v=>{const t=Date.parse(String(v||''));return Number.isFinite(t)?t:null};
  // 后端任务同时带有精确到分钟的 gantt 起止，而 start/duration 只到“天”。按天比对会把
  // 首尾相接的相邻任务（如 03:00 结束、03:43 开始）误判成时窗冲突，因此双方都有精确
  // 时间戳时以它为准；只有本地演示数据没有精确时间戳时才退回按天比对。
  const overlapPrecise=(a,b)=>{
    if(!a?.start||!b?.start||!a.machine||a.machine!==b.machine||a.id===b.id)return false;
    const as=preciseTime(a.ganttStartAt),ae=preciseTime(a.ganttEndAt),bs=preciseTime(b.ganttStartAt),be=preciseTime(b.ganttEndAt);
    if(as===null||ae===null||bs===null||be===null)return overlap(a,b);
    return as<be&&bs<ae;
  };
  const activeForConflict=p=>p&&p.start&&p.machine&&!['unscheduled','completed','cancelled'].includes(p.status)
    && (window.XinlanTaskOccupiesMachine ? window.XinlanTaskOccupiesMachine(p)
      : !(p.source==='backend' && p.backendMachineReservationHeld===false));
  // 本地按天重排后必须清掉后端精确甘特时间戳，冲突判定才会回到与排产同源的按天口径
  // （与 plan-schedule.js 的 xinlanApplyDaySlot 是同一约定）。
  const clearPreciseGantt=plan=>{if(!plan)return plan;delete plan.ganttStartAt;delete plan.ganttEndAt;delete plan.ganttDurationHours;return plan};
  function machineAvailable(plan,start){
    const api=master();
    if(!api?.isMachineAvailableOn)return true;
    for(let i=0;i<Math.max(1,Number(plan.duration||1));i++){
      if(!api.isMachineAvailableOn(plan.machine,addDays(start,i)))return false;
    }
    return true;
  }
  function findSlot(plan,earliest,ignoreIds=new Set()){
    if(!plan?.machine)return '';
    let candidate=dateOnly(earliest)||today();
    if(candidate<today())candidate=today();
    for(let guard=0;guard<180;guard++){
      const test={...plan,start:candidate};
      const conflict=plans().some(other=>!ignoreIds.has(other.id)&&activeForConflict(other)&&overlap(test,other));
      if(!conflict&&machineAvailable(test,candidate))return candidate;
      candidate=addDays(candidate,1);
    }
    return '';
  }
  function findChain(id){return chains().find(c=>c.id===id)||null}
  function orderSource(no){return orders().find(o=>o.order===no)||null}
  function normalizeOrderReferences(){
    chains().forEach(chain=>{
      const source=orderSource(chain.order);if(!source)return;
      ['sales','customer','product','color','spec','due'].forEach(k=>{if(source[k]!=null&&source[k]!=='')chain[k]=source[k]});
      chain.orderQty=Number(source.productionOrderQty??source.qty??chain.orderQty??0);
      chainPlans(chain).forEach(plan=>{
        const planSource=orderSource(plan.order||chain.order)||source;
        ['sales','customer','product','color','spec','due'].forEach(k=>{if(planSource[k]!=null&&planSource[k]!=='')plan[k]=planSource[k]});
        plan.sourceQty=Number(planSource.productionOrderQty??planSource.qty??plan.sourceQty??0);
      });
    });
  }
  function distributeQty(rows,target){
    if(!rows.length)return;
    const current=rows.map(r=>Math.max(0,Number(r.qty||0))),sum=current.reduce((a,b)=>a+b,0);
    if(sum===target)return;
    let remain=target;
    rows.forEach((row,index)=>{
      const value=index===rows.length-1?remain:Math.max(0,Math.round(target*(sum?current[index]/sum:1/rows.length)));
      row.qty=value;remain-=value;
    });
  }
  function closeQuantities(chain){
    const target=Math.max(0,Number(chain.executionQty??chain.qty)||0),dyes=chainDyes(chain),weaves=chainWeaves(chain),
      shares=chain?.mergedTaskShares||{},
      mergedQty=rows=>rows.reduce((sum,plan)=>sum+(Number(shares[plan.id])||0),0),
      writable=rows=>rows.filter(plan=>shares[plan.id]==null);
    // 后端链路的计划量由数据库任务自己承载（每道工序都带完整批次量），页面不得按链级目标把它
    // 重分摊：分摊后片染/浆纱各变成 3,000 米，库里的量、页面显示和数量闭合闸门会同时对不上。
    if(chain?.source!=='backend'){
      const dyeWritable=writable(dyes),dyeRest=Math.max(0,target-mergedQty(dyes));
      distributeQty(dyeWritable,dyeRest);
      const weaveWritable=writable(weaves),weaveRest=Math.max(0,target-mergedQty(weaves));
      if(weaveWritable.length===1)weaveWritable[0].qty=weaveRest;
      else if(weaveWritable.length){
        const branchRows=Array.isArray(chain.weaveBranches)?chain.weaveBranches:[];
        weaveWritable.forEach(plan=>{const row=branchRows.find(item=>item.weaveId===plan.id);if(row&&Number(row.qty)>=0)plan.qty=Number(row.qty)});
        const weaveTotal=weaveWritable.reduce((sum,plan)=>sum+Math.max(0,Number(plan.qty||0)),0);
        if(weaveTotal!==weaveRest)distributeQty(weaveWritable,weaveRest);
      }
    }
    chain.executionQty=target;
    chain.quantityClosure={target,dyeQty:legQty(chain,dyes),weaveQty:legQty(chain,weaves),weaveTaskCount:weaves.length,checkedAt:new Date().toLocaleString('zh-CN',{hour12:false})};
    return chain.quantityClosure;
  }
  function mappedMachine(plan){return master()?.getMappedMachineId?.(plan)||''}
  function applyFixedMappings(chain,version){
    const rows=chainPlans(chain);
    rows.forEach((plan,index)=>{
      const mapped=mappedMachine(plan);
      if(!mapped||!isUnstarted(plan))return;
      plan.machine=mapped;
      plan.workshop=master()?.getMachine?.(mapped)?.workshop||plan.workshop;
      plan.deviceMode='fixed';
      plan.deviceConfirmed=true;
      plan.deviceSource='统一主数据固定工艺映射';
      plan.candidateMachineIds=[mapped];
      // V3.2.85：同一链路多任务命中同一固定设备时必须逐条错峰。
      // 只忽略当前任务和尚未重算任务的旧时窗，已经完成重算的兄弟任务继续参与占用校验。
      const ignoreIds=new Set([plan.id,...rows.slice(index+1).map(row=>row.id)]);
      const slot=findSlot(plan,plan.start||today(),ignoreIds);
      if(slot){plan.start=slot;plan.conflict=false;delete plan.fixedMappingError;plan.fixedMappingApplied=true;clearPreciseGantt(plan);}
      else{plan.conflict=true;plan.fixedMappingError=`固定设备${mapped}未来180天无完整可用时窗`;}
    });
  }
  function recalcChain(chain){
    const dyes=chainDyes(chain),weaves=chainWeaves(chain);if(!dyes.length||!weaves.length)return;
    const dyeEnds=dyes.filter(p=>p.start).map(p=>endInclusive(p)).sort();
    if(!dyeEnds.length)return;
    const dyeEnd=dyeEnds.at(-1),handoverDate=addDays(dyeEnd,1),ignore=new Set(chainPlans(chain).map(p=>p.id));
    // 工序先后以工艺路线 seq 为准：织造→片染→预缩 这类路线织造本就在染色之前，
    // 不能被“染色完成后才交接、织造才开工”的规则推到染色之后。
    const dyeFirst=isDyeBeforeWeave(chain);
    weaves.forEach(weave=>{
      if(dyeFirst&&isUnstarted(weave)&&(!weave.start||dateOnly(weave.start)<handoverDate)){
        const slot=findSlot(weave,handoverDate,ignore);
        if(slot){weave.start=slot;weave.conflict=false;clearPreciseGantt(weave);}else{weave.conflict=true;}
      }
      weave.beamNeedAt=weave.start?`${addDays(dateOnly(weave.start),-1)} 20:00`:'待织造时窗确定';
    });
    const starts=weaves.map(weave=>dateOnly(weave.start)).filter(Boolean).sort(),finishes=weaves.filter(weave=>weave.start).map(endInclusive).sort();
    // 织造在前时交接锚点改为织造开工日，且不存在“染色完成后交接”的等待缓冲。
    const earliestWeaveStart=starts[0]||'',anchorDate=dyeFirst?handoverDate:earliestWeaveStart;
    const hand=parseDate(anchorDate),ws=parseDate(earliestWeaveStart);
    chain.handover=anchorDate?`${anchorDate.replaceAll('-','/')} 08:00`:'待织造时窗确定';
    chain.beamNeedAt=earliestWeaveStart?`${addDays(earliestWeaveStart,-1)} 20:00`:'待织造时窗确定';
    chain.expectedFinish=finishes.at(-1)||'待排产';
    chain.plannedFinish=chain.expectedFinish;
    chain.buffer=dyeFirst&&hand&&ws?Math.round((ws-hand)/3600000):null;
    chain.precedenceCheckedAt=new Date().toLocaleString('zh-CN',{hour12:false});
  }
  function normalizePastPlans(){
    const t=today(),affected=plans().filter(p=>isUnstarted(p)&&p.start&&dateOnly(p.start)<t).sort((a,b)=>Number(b.priority||0)-Number(a.priority||0)||String(a.due||'').localeCompare(String(b.due||'')));
    affected.forEach(plan=>{
      const chain=chains().find(c=>chainPlans(c).some(p=>p.id===plan.id));
      const ignore=new Set(chain?chainPlans(chain).map(p=>p.id):[plan.id]);
      const start=findSlot(plan,t,ignore);
      if(start){plan.start=start;plan.conflict=false;plan.autoShiftReason='未开工任务不得排入过去时段';clearPreciseGantt(plan);}
    });
    chains().forEach(c=>{closeQuantities(c);recalcChain(c)});
    return affected.length;
  }
  function normalizeCurrentTrial(force=false){
    const version=dbg()?.execution?.current?.();
    if(!version||version.state!=='TRIAL')return;
    const normalizationKey=`${version.versionNo||''}|${version.runId||''}`;
    if(!force&&version.closedLoopNormalizationKey===normalizationKey)return;
    (version.successChainIds||[]).forEach(id=>{
      const chain=findChain(id);if(!chain)return;
      normalizeOrderReferences();
      applyFixedMappings(chain,version);
      closeQuantities(chain);
      chainPlans(chain).forEach(plan=>{
        if(isUnstarted(plan)&&plan.start&&dateOnly(plan.start)<today()){
          const slot=findSlot(plan,today(),new Set(chainPlans(chain).map(p=>p.id)));
          if(slot){plan.start=slot;plan.conflict=false;clearPreciseGantt(plan);}
        }
      });
      recalcChain(chain);
    });
    version.schedule=JSON.parse(JSON.stringify(plans()));
    version.closedLoopNormalizationKey=normalizationKey;
    version.closedLoopNormalizedAt=new Date().toLocaleString('zh-CN',{hour12:false});
  }
  const parseDateTime=value=>{
    const text=String(value||'').trim().replaceAll('/','-');
    if(!text||text==='—')return NaN;
    const normalized=text.length<=10?`${text}T00:00:00`:text.replace(' ','T');
    const parsed=Date.parse(normalized);
    return Number.isFinite(parsed)?parsed:NaN;
  };
  const formatDateTime=value=>{
    const ms=typeof value==='number'?value:parseDateTime(value);
    if(!Number.isFinite(ms))return '—';
    const d=new Date(ms);
    return `${d.getFullYear()}/${String(d.getMonth()+1).padStart(2,'0')}/${String(d.getDate()).padStart(2,'0')} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
  };
  const beamTypeFromText=value=>{
    const text=String(value||'');
    if(/Φ800×2200|Φ800x2200|JZ-230|2\.3米|2300/i.test(text))return '2.3米轴型';
    if(/JZ-250|2\.5米|2500/.test(text))return '2.5米轴型';
    if(/JZ-220|2\.2米|2200/.test(text))return '2.2米轴型';
    if(/JZ-230|2\.3米|2300/.test(text))return '2.3米轴型';
    return '';
  };
  // 台账轴型是「必佳乐新 / 宽必佳乐」这类机型名，候选池要的是「2.x米轴型」。两套口径换算不到
  // 一起时不做轴型过滤，否则任何织轴都匹配不上，卡片恒报「目标时窗可用 0 轴」的假缺口。
  const beamTypesCompatible=(ledgerType,requiredType)=>{
    const left=String(ledgerType||'').trim(),right=String(requiredType||'').trim();
    if(!left||!right||left===right)return true;
    const ledgerMeters=beamTypeFromText(left),requiredMeters=beamTypeFromText(right);
    return Boolean(ledgerMeters)!==Boolean(requiredMeters)||Boolean(ledgerMeters&&ledgerMeters===requiredMeters);
  };
  // 「未指定车间」只是空值的展示写法，不能当成一个真实车间名参与匹配：台账 workshop_id 全空时，
  // 这样判定会让每一只轴都判为车间不兼容。
  const knownWorkshopName=value=>{
    const text=String(value??'').trim();
    return text&&!/^(未指定车间|未指定|待维护|未维护|—|-|\/)$/.test(text)?text:'';
  };
  function resolveBeamType(chain,weave,branch){
    const explicit=beamTypeFromText(branch?.beamType||weave?.beamType||chain?.beamType);
    if(explicit)return explicit;
    // 已分配轴号必须回主数据台账查真实轴型：台账用的是“必佳乐/必佳乐新/宽必佳乐”
    // 这类实际口径，不是演示用的“2.3米轴型”，只按正则猜文本会全部落到兜底值，
    // 结果任何一轴都匹配不上，织轴校验恒报“可分配0轴”的假缺口。
    const beamCodes=[String(weave?.beam||''),...chainDyes(chain).map(plan=>String(plan?.beam||''))].flatMap(text=>text.split('/')).map(x=>x.trim()).filter(Boolean);
    const fromMaster=beamCodes.map(code=>(master()?.state?.beams||[]).find(beam=>String(beam.code)===code)?.type).find(Boolean);
    if(fromMaster)return fromMaster;
    const assigned=beamTypeFromText(beamCodes.join('/'));
    if(assigned)return assigned;
    const machine=master()?.getMachine?.(weave?.machine),machineType=beamTypeFromText(machine?.type);
    return machineType||'2.3米轴型';
  }
  function beamAvailability(beam,startAt,order,machineId='',workshop='',batchNo='',endAt=''){
    const status=String(beam?.status||'').trim(),beamOrder=String(beam?.order||''),beamBatch=String(beam?.batchNo||''),
      sameOrder=Boolean(order&&beamOrder.includes(String(order))),sameBatch=Boolean(batchNo&&beamBatch&&beamBatch===String(batchNo)),ownedByCurrent=Boolean(sameOrder&&(!batchNo||sameBatch)),
      compatibleMachines=Array.isArray(beam?.compatibleMachines)?beam.compatibleMachines.filter(Boolean):[],machine=master()?.getMachine?.(machineId),
      externalTarget=/外协|委外|OUTSOURCE/i.test([machineId,workshop,machine?.name,machine?.workshop].filter(Boolean).join(' ')),
      machineCompatible=externalTarget||!machineId||!compatibleMachines.length||compatibleMachines.some(value=>[String(machineId),String(machine?.model||'')].includes(String(value))),
      machineBeamType=beamTypeFromText(machine?.type),
      typeCompatible=!machine?.type||!beam?.type||!machineBeamType||machineBeamType===String(beam.type||''),
      targetWorkshopName=knownWorkshopName(workshop),ledgerWorkshopName=knownWorkshopName(beam?.workshop),
      // 与服务端一致：非通用织轴不得跨车间计入可用数量。空归属也不能冒充本车间。
      workshopCompatible=Boolean(beam?.universal)||Boolean(targetWorkshopName&&ledgerWorkshopName===targetWorkshopName),crossWorkshop=!workshopCompatible,compatible=(window.XinlanBeamStrictCheck?.()===false||(machineCompatible&&typeCompatible))&&workshopCompatible,
      startMs=parseDateTime(startAt),requestedEndMs=parseDateTime(endAt),turnaroundHours=Math.max(0,Number(beam?.turnaroundHours??2)),
      actualReturnMs=parseDateTime(beam?.actualReturnAt),actualOffMs=parseDateTime(beam?.actualOffMachineAt),plannedReleaseMs=parseDateTime(beam?.release),
      releaseMs=Number.isFinite(actualReturnMs)?actualReturnMs:Number.isFinite(actualOffMs)?actualOffMs:plannedReleaseMs,
      expectedMs=Number.isFinite(releaseMs)?releaseMs+turnaroundHours*3600000:NaN,
      overdueRelease=Number.isFinite(plannedReleaseMs)&&plannedReleaseMs<Date.now()&&!Number.isFinite(actualReturnMs)&&!Number.isFinite(actualOffMs)&&status!=='空轴',
      currentOwned=['染色中','满轴','上织机中','使用中','外协染色中','外协织造中','外协返厂中'].includes(status)&&ownedByCurrent,
      immediate=compatible&&(status==='空轴'||currentOwned),releasedBeforeStart=compatible&&!overdueRelease&&!immediate&&Number.isFinite(expectedMs)&&Number.isFinite(startMs)&&expectedMs<=startMs,
      nextStartMs=parseDateTime(beam?.nextStart),nextEndMs=parseDateTime(beam?.nextRelease),nextPlan=String(beam?.nextPlan||''),nextOwned=Boolean(order&&nextPlan.includes(String(order))&&(!batchNo||nextPlan.includes(String(batchNo)))),
      candidateEndMs=Number.isFinite(requestedEndMs)?requestedEndMs+turnaroundHours*3600000:requestedEndMs,
      nextEndWithTurnaroundMs=Number.isFinite(nextEndMs)?nextEndMs+turnaroundHours*3600000:nextEndMs,
      nextConflict=!nextOwned&&Number.isFinite(nextStartMs)&&Number.isFinite(startMs)&&(!Number.isFinite(candidateEndMs)||!Number.isFinite(nextEndWithTurnaroundMs)?startMs<nextStartMs:(startMs<nextEndWithTurnaroundMs&&candidateEndMs>nextStartMs)),
      blockedStatus=!compatible||(overdueRelease&&!currentOwned)||((status!=='空轴'&&!currentOwned&&!Number.isFinite(expectedMs)))||nextConflict,
      availableByNeed=compatible&&(immediate||releasedBeforeStart)&&!nextConflict,
      lateHours=!availableByNeed&&Number.isFinite(expectedMs)&&Number.isFinite(startMs)?Math.max(0,Math.ceil((expectedMs-startMs)/3600000)):null;
    return {immediate,currentOwned,compatible,machineCompatible,typeCompatible,workshopCompatible,crossWorkshop,externalTarget,nextConflict,overdueRelease,blockedStatus,releaseMs,turnaroundHours,expectedMs,needMs:startMs,startMs,requestedEndMs,availableByNeed,lateHours,expectedAt:formatDateTime(expectedMs),needAt:formatDateTime(startMs),startAt:formatDateTime(startMs),endAt:formatDateTime(requestedEndMs)};
  }

  function reedAvailability(reed,start,end,taskId='',machineId=''){
    const exists=Boolean(reed?.code&&reed?.spec);
    return {
      compatible:true,
      blockedStatus:false,
      conflicts:[],
      turnaroundHours:0,
      releaseMs:NaN,
      expectedMs:NaN,
      startMs:parseDateTime(start),
      endMs:parseDateTime(end),
      immediate:exists,
      availableByNeed:exists,
      lateHours:null,
      expectedAt:'不计算',
      needAt:'不计算',
      checkMode:'spec-only'
    };
  }
  function machineAvailability(plan){
    const state=master()?.state||{},machine=master()?.getMachine?.(plan?.machine),start=dateOnly(plan?.start),requestedStartMs=parseDateTime(start),
      requestedEnd=endExclusive(plan),ignoreIds=new Set([plan?.id].filter(Boolean)),
      conflicts=plans().filter(other=>other?.id!==plan?.id&&activeForConflict(other)&&overlap(plan,other)),
      calendarBlocked=Boolean(plan?.start&&plan?.machine&&!machineAvailable(plan,plan.start)),
      nextOnSelected=plan?.machine?findSlot(plan,addDays(start||today(),calendarBlocked||conflicts.length?1:0),ignoreIds):'',
      pool=(state.machines||[]).filter(row=>row?.id&&row.id!==plan?.machine&&(!machine?.workCenterId||row.workCenterId===machine.workCenterId)&&(!machine?.type||!row.type||row.type===machine.type)),
      candidates=pool.map(row=>{
        const test={...plan,machine:row.id,workshop:row.workshop||plan?.workshop},slot=findSlot(test,start||today(),ignoreIds);
        return {machine:row,slot,slotMs:parseDateTime(slot)};
      }).filter(row=>row.slot).sort((a,b)=>a.slotMs-b.slotMs||String(a.machine.id).localeCompare(String(b.machine.id))),
      nearest=candidates[0]||null;
    return {machine,conflicts,calendarBlocked,requestedStart:start,requestedEnd,nextOnSelected,nearest,candidates};
  }
  // 后端链路的主纱需求与库存以染色任务 dye-resources 接口（BOM 定额 + 批次净库存）为准，
  // 不能回退到仅覆盖原型订单的静态 orderMaterialMap，否则数据库订单会被误判为“主纱挂接缺失”。
  // 合缸共享染色任务的 dye_resources 按主批次批次量报需求，这条任务却同时服务缸内每条链路。
  // 与总览 xinlanBackendYarnBase 同一口径：按本链路在缸内的份额（merge_members.share_quantity）
  // 折算需求量，否则两个面板对同一条链路会给出不同的纱线需求。
  function mergeShareRatio(plan,chain){
    const members=Array.isArray(plan?.mergeMembers)?plan.mergeMembers:[];
    if(members.length<2||!chain)return 1;
    const total=members.reduce((sum,member)=>sum+(Number(member?.shareQuantity)||0),0);
    const own=Number(chain?.mergedTaskShares?.[plan?.id])
      ||Number(members.find(member=>member?.batchNo&&String(member.batchNo)===String(chain?.batchNo||''))?.shareQuantity)||0;
    if(!(total>0)||!(own>0)||own>=total)return 1;
    return own/total;
  }
  function backendChainYarnRows(chain){
    if(chain?.source!=='backend')return [];
    const merged=new Map(),countedRequirements=new Set();
    chainDyes(chain).forEach(plan=>{
      // 需求量是批次级定额，同一批次的多条任务（片染、浆纱……）上报同一个数字，
      // 只能按批次计一次，否则需求会随任务数翻倍；不同批次仍要累加。
      const batchText=String(plan?.batchNo||plan?.split||'').trim();
      const batchKey=!batchText||batchText.startsWith('数据库')?('#'+(plan?.id??'')):batchText;
      const shareRatio=mergeShareRatio(plan,chain);
      (Array.isArray(plan?.dyeResources?.yarns)?plan.dyeResources.yarns:[]).forEach(y=>{
        if(!y||y.requirement_known!==true||!Number.isFinite(Number(y.required_qty)))return;
        const code=String(y.material_code||'');
        const cur=merged.get(code)||{code,name:'',spec:'',required:0,stock:0,leftover:0,picked:0,inbound:0,reserved:0};
        // 库存/回用纱/在途/预占是物料级口径，同一物料在多个任务里会重复上报同一个数字，只能取一次。
        const countedKey=batchKey+'@@'+code;
        if(!countedRequirements.has(countedKey)){countedRequirements.add(countedKey);cur.required+=(Number(y.required_qty)||0)*shareRatio;}
        cur.stock=Math.max(cur.stock,Number(y.stock_qty)||0);
        cur.leftover=Math.max(cur.leftover,Number(y.leftover_qty)||0);
        cur.picked=Math.max(cur.picked,Number(y.picked_qty)||0);
        cur.inbound=Math.max(cur.inbound,Number(y.inbound_qty)||0);
        cur.reserved=Math.max(cur.reserved,Number(y.reserved_qty)||0);
        if(!cur.name&&y.material_name)cur.name=String(y.material_name);
        if(!cur.spec&&y.specification)cur.spec=String(y.specification);
        merged.set(code,cur);
      });
    });
    const rows=[...merged.values()];
    rows.sort((a,b)=>b.required-a.required);
    // 净可用口径与后端 net_available_qty 保持一致：合格库存 + 回用纱 + 本单已领料 + 节点前在途 - 他单开放预占。
    return rows.map(row=>{
      const demandKg=Math.max(1,Math.round(row.required)),
        stockQty=Math.max(0,Math.round(row.stock+row.leftover+row.picked+row.inbound-row.reserved));
      return {code:row.code,name:row.name,spec:row.spec,demandKg,stockQty,shortage:Math.max(0,demandKg-stockQty)};
    });
  }
  function backendChainPrimaryYarn(chain,materialCode){
    const rows=backendChainYarnRows(chain);
    if(!rows.length)return null;
    return rows.find(row=>row.code===String(materialCode||''))||rows[0];
  }
  function yarnAvailability(chain,materialCode){
    const state=master()?.state||{},
      backendYarn=backendChainPrimaryYarn(chain,materialCode),
      backendMaterial=backendYarn?{code:backendYarn.code,name:backendYarn.name,spec:backendYarn.spec,stock:backendYarn.stockQty}:null,
      material=backendMaterial||master()?.getMaterialForOrder?.(chain?.order,chain?.product,chain?.spec,chain?.color)||null,
      yarn=window.XinlanPlanYarnBridge?.getState?.(chain?.id)||{},
      demandKg=backendYarn?backendYarn.demandKg:Math.max(1,Number(yarn.demandKg||Math.round(Number((chain?.executionQty??chain?.qty)||0)*0.118))),
      latestAt=yarn.latestAt||yarn.estimatedUseAt||chain?.yarnLatestAt||'',
      latestMs=parseDateTime(latestAt),
      stockQty=backendYarn?backendYarn.stockQty:(material?Math.max(0,Number(master()?.materialAvailable?.(material)||0)):0),
      rows=backendYarn?[]:(state.transits||[]).filter(row=>material&&row.code===material.code).map(row=>{
        const qty=Math.max(0,Number(row.qty||0)-Number(row.received||0)),eta=row.eta||row.latestDate||'',etaMs=parseDateTime(eta),
          confirmed=!['delayed','cancelled','received','已延期','已取消','已收货'].includes(String(row.status||'').toLowerCase())&&qty>0,
          beforeLatest=confirmed&&Number.isFinite(etaMs)&&Number.isFinite(latestMs)&&etaMs<=latestMs;
        return {...row,remainingQty:qty,etaMs,confirmed,beforeLatest};
      }).sort((a,b)=>(a.etaMs||Infinity)-(b.etaMs||Infinity)||String(a.po||'').localeCompare(String(b.po||''))),
      confirmedBefore=rows.filter(row=>row.beforeLatest).reduce((sum,row)=>sum+row.remainingQty,0),
      coveredQty=stockQty+confirmedBefore,shortage=backendYarn?backendYarn.shortage:Math.max(0,demandKg-coveredQty),
      nearest=rows.find(row=>row.remainingQty>0&&Number.isFinite(row.etaMs))||null,
      lateHours=nearest&&Number.isFinite(latestMs)?Math.max(0,Math.ceil((nearest.etaMs-latestMs)/3600000)):null,
      knownLate=Boolean(!backendYarn&&shortage&&nearest&&Number.isFinite(latestMs)&&nearest.etaMs>latestMs),
      // 后端链路的净库存已扣除预占并计入节点前在途，不足即硬阻断；原型链路仍按在途 ETA 判定。
      hardBlocked=backendYarn?shortage>0:(!material||knownLate),
      riskOnly=backendYarn?false:Boolean(material&&shortage&&!knownLate);
    return {material,yarn,demandKg,latestAt,latestMs,stockQty,rows,confirmedBefore,coveredQty,shortage,nearest,lateHours,hardBlocked,riskOnly,status:!material?'主纱挂接缺失':!shortage?'节点前供应满足':knownLate?'确认到货晚于最晚备齐':'供应待落实，可风险排产'};
  }
  // 阻断明细要列全部缺口物料，与卡片「净缺口」的多物料求和同口径；只取需求最大一档会漏报。
  function yarnShortages(chain){
    const rows=backendChainYarnRows(chain);
    if(rows.length)return rows.filter(row=>row.shortage>0).map(row=>({...yarnAvailability(chain,row.code),materialCode:row.code}));
    const diag=yarnAvailability(chain);
    return diag.hardBlocked?[{...diag,materialCode:diag.material?.code||''}]:[];
  }
  function normalizeVirtualResourceData(){
    const api=master(),state=api?.state||{},now=Date.now(),todayMs=parseDateTime(today());
    (state.beams||[]).forEach(beam=>{
      const inferred=beamTypeFromText(beam.code);
      if(inferred)beam.type=inferred;
      beam.machine=api?.normalizeMachineId?.(beam.machine)||beam.machine;
      beam.order=api?.normalizeOrderNo?.(beam.order)||beam.order;
      beam.turnaroundHours=Math.max(0,Number(beam.turnaroundHours??2));
      // Actual execution state must only change through execution events, never elapsed estimates.
      if(beam.status==='空闲')beam.status='空轴';
      if(beam.status==='计划预留')beam.status='空轴';
    });
    if(state.beams?.length)api?.registerBeams?.(state.beams);
    (state.reeds||[]).forEach(reed=>{
      reed.turnaroundHours=0;
      reed.occupations=[];
      if(['reserved','using','已预留','使用中'].includes(String(reed.status||'')))reed.status='idle';
      ['currentTask','currentOrder','currentBatch','machineId','occupiedStart','occupiedEnd','planVersion'].forEach(key=>delete reed[key]);
    });
    if(state.reeds?.length)api?.registerReeds?.(state.reeds);
    (state.transits||[]).forEach(row=>{
      const qty=Number(row.qty||0),received=Number(row.received||0),latestMs=parseDateTime(row.latestDate||row.eta);
      if(received>=qty&&qty>0)row.status='received';
      else if(Number.isFinite(latestMs)&&latestMs<todayMs)row.status='delayed';
      else if(!['cancelled','received'].includes(String(row.status||'').toLowerCase()))row.status='shipping';
    });
    if(state.transits?.length)api?.registerTransits?.(state.transits);
    chains().forEach(chain=>{
      window.XinlanBeamDemandBridge?.syncChain?.(chain);
      const branchRows=Array.isArray(chain.weaveBranches)?chain.weaveBranches:[];
      chainWeaves(chain).forEach(weave=>{
        weave.machine=api?.normalizeMachineId?.(weave.machine)||weave.machine;
        const branch=branchRows.find(row=>row.weaveId===weave.id),type=resolveBeamType(chain,weave,branch);
        weave.beamType=type;
        if(branch)branch.beamType=type;
      });
      const types=[...new Set(chainWeaves(chain).map(weave=>weave.beamType).filter(Boolean))];
      if(types.length===1)chain.beamType=types[0];
    });
    return api?.validate?.()||null;
  }
  function resourceCandidates(chain){
    window.XinlanBeamDemandBridge?.syncChain?.(chain);
    const weaves=chainWeaves(chain),state=master()?.state||{},primary=weaves[0]||null,selectedBeamCodes=new Set(),dyes=chainDyes(chain),
      dyeStartRaw=dyes.map(plan=>plan?.start).filter(Boolean).sort()[0]||chain?.suggestedDyeStart||'',
      defaultReserveAt=dyeStartRaw?`${dateOnly(dyeStartRaw)} 08:00`:(chain?.beamNeedAt||'');
    const branchRows=weaves.map(weave=>{
      const branch=Array.isArray(chain.weaveBranches)?chain.weaveBranches.find(row=>row.weaveId===weave.id):null,
        type=resolveBeamType(chain,weave,branch),
        demand=window.XinlanBeamDemandBridge?.calculate?.({order:weave.order||chain.order,product:weave.product||branch?.product||chain.product,spec:weave.spec||chain.spec,qty:Number(branch?.qty??weave.qty??0)})||{},
        // 缺少历史用轴数据只影响「按历史倒算轴数」，不作为硬阻断。与后端 readiness
        // _check_beam 同口径：按排产参数织轴选出可用编号并预占，每个织造分支至少 1 轴。
        beamCount=demand.ready?Number(demand.qty||0):(Number(branch?.qty??weave.qty??0)>0?1:0),
        reedCheck=window.XinlanReedCapacityCheck?.(weave,chain)||null,
        spec=branch?.techCardReedSpec||chain.techCardReedSpec||weave.techCardReedSpec||weave.reedSpec||weave.reed||(reedCheck?.specKnown?reedCheck.spec:''),
        needAt=weave.beamNeedAt||chain.beamNeedAt||(weave.start?`${addDays(dateOnly(weave.start),-1)} 20:00`:''),
        reserveAt=defaultReserveAt||needAt,
        weaveEnd=endExclusive(weave),external=isOutsourcePlan(weave),externalExpectedReturnAt=weave.externalBeamExpectedReturnAt||branch?.externalBeamExpectedReturnAt||chain.externalBeamExpectedReturnAt||'',releaseAt=external?externalExpectedReturnAt:(weave.start?`${weaveEnd} 20:00`:''),
        targetWorkshop=external?'外协/委外':(master()?.getMachine?.(weave.machine)?.workshop||weave.workshop||''),
      // 织轴台账编号并不固定使用 JZ- 前缀，ERP/WMS 常见纯数字轴号。
      // 只按 JZ- 过滤会丢掉当前链路已经绑定的数字织轴，随后被重新当成未认领资源。
      assignedCodes=new Set([String(weave?.beam||''),...dyes.map(plan=>String(plan?.beam||''))]
        .flatMap(text=>text.split('/')).map(x=>x.trim()).filter(Boolean));
      // 正式排产任务保存的是 beam_id/beam_ids，补充通过台账 id 还原的真实编号。
      const assignedIds=[...(weave?.backendBeamIds||[])];
      if(weave?.backendBeamId!=null)assignedIds.push(weave.backendBeamId);
      assignedIds.forEach(id=>{
        const ledgerBeam=(state.beams||[]).find(beam=>String(beam?.id)===String(id));
        if(ledgerBeam?.code)assignedCodes.add(String(ledgerBeam.code));
      });
      const reedPool=(master()?.findReeds?.(spec,{includeUnavailable:true})||[])
        .map(reed=>({reed,availability:reedAvailability(reed,weave.start,weaveEnd,weave.id,weave.machine)}))
        .sort((a,b)=>String(a.reed.code).localeCompare(String(b.reed.code)));
      const exact=master()?.getReed?.(weave.reed);
      let reed=exact&&exact.spec===spec?exact:(reedPool[0]?.reed||null);
      const beamOptions=(state.beams||[]).filter(beam=>window.XinlanBeamStrictCheck?.()===false||beamTypesCompatible(beam.type,type)).map(beam=>({beam,assigned:assignedCodes.has(beam.code),availability:beamAvailability(beam,reserveAt,chain.order,weave.machine,targetWorkshop,weave.batchNo||chain.batchNo,releaseAt)})).filter(row=>row.availability.availableByNeed).sort((a,b)=>Number(b.availability.immediate)-Number(a.availability.immediate)||Number(b.assigned)-Number(a.assigned)||Number(a.availability.crossWorkshop)-Number(b.availability.crossWorkshop)||Number(b.availability.currentOwned)-Number(a.availability.currentOwned)||(a.availability.expectedMs||0)-(b.availability.expectedMs||0)||String(a.beam.code).localeCompare(String(b.beam.code)));
      return {weave,type,beamCount,demand,reed,reedPool,spec,needAt,reserveAt,releaseAt,targetWorkshop,external,externalExpectedReturnAt,assignedCodes:[...assignedCodes],beamOptions};
    });
    const beams=[];
    branchRows.forEach(row=>{
      row.beamOptions.filter(item=>!selectedBeamCodes.has(item.beam.code)).slice(0,row.beamCount).forEach(item=>{selectedBeamCodes.add(item.beam.code);beams.push(item.beam)});
    });
    const beamCount=branchRows.reduce((sum,row)=>sum+row.beamCount,0),type=branchRows[0]?.type||'2.3米轴型';
    const backendYarn=backendChainPrimaryYarn(chain);
    const material=backendYarn?{code:backendYarn.code,name:backendYarn.name,spec:backendYarn.spec,stock:backendYarn.stockQty}:(master()?.getMaterialForOrder?.(chain.order,chain.product,chain.spec,chain.color)||null);
    const yarnQty=backendYarn?backendYarn.demandKg:Math.max(1,Math.round(Number((chain.executionQty??chain.qty) || 0)*0.118));
    const available=backendYarn?backendYarn.stockQty:(material?master().materialAvailable(material):0);
    const yarnState=window.XinlanPlanYarnBridge?.getState?.(chain.id)||null, yarnShortageDiags=yarnShortages(chain), yarnDiagnostic=yarnAvailability(chain, yarnShortageDiags[0]?.materialCode);
    return {weave:primary,weaves,branchRows,type,beamCount,beams,reed:branchRows[0]?.reed||null,reeds:branchRows.map(row=>row.reed).filter(Boolean),material,yarnQty,available,yarnState,yarnDiagnostic,yarnShortages:yarnShortageDiags};
  }
  function buildResourceAllocation(version){
    const allocations=new Map(),usedBeams=new Set(),materialUsed=new Map();
    (version?.successChainIds||[]).forEach(id=>{
      const chain=findChain(id);if(!chain)return;
      const base=resourceCandidates(chain),chosen=[];
      (base.branchRows||[]).forEach(row=>{
        const eligible=(row.beamOptions||[]).filter(item=>!usedBeams.has(item.beam.code));
        eligible.slice(0,row.beamCount).forEach(item=>{chosen.push(item.beam);usedBeams.add(item.beam.code)});
      });
      const code=base.material?.code||'',otherReservations=(base.material?.apsReservations||[]).filter(x=>x.versionNo!==version.versionNo).reduce((sum,x)=>sum+Number(x.qty||0),0),already=materialUsed.get(code)||0,remaining=Math.max(0,Number(base.available||0)-otherReservations-already);
      const stockQty=Math.min(base.yarnQty,remaining),supplyQty=Math.max(0,base.yarnQty-stockQty),supplyShortage=Number(base.yarnState?.supplyShortage||0),supplyReady=Boolean(base.material)&&(base.yarnState?base.yarnState.finalReady:supplyQty===0);
      materialUsed.set(code,already+stockQty);
      allocations.set(id,{...base,beams:chosen,materialRemaining:remaining,stockQty,supplyQty,supplyShortage,supplyReady,materialEnough:!!base.material,supplyStatus:supplyQty===0?'现货齐套':supplyReady?'到货保障':'采购待落实',latestAt:base.yarnState?.latestAt||base.yarnState?.estimatedUseAt||'—'});
    });
    return allocations;
  }
  // 下发前向数据库只读核对机台/织轴/钢筘/纱线的实际 HELD 预占事实；
  // 结果挂在链上供 validateLifecycle 使用，并提供后端返回的具体缺口原因。
  async function hydrateDispatchReceipts(chainIds=[]){
    const rows=(chainIds||[]).map(id=>findChain(id)).filter(Boolean),
      batchNos=[...new Set(rows.map(chain=>chain.batchNo||chain.id).filter(Boolean))];
    if(!batchNos.length||!window.XinlanScheduleApi?.dispatchResourceReceipts){
      const detail=!batchNos.length?'未取得待下发批次号。':'只读资源回执接口未加载。';
      rows.forEach(chain=>{delete chain.resourceReservations;delete chain.databaseResourceCheckedAt;chain.databaseResourceIssues=[detail]});
      return {ready:false,issues:[{level:'bad',title:'资源锁定回执未校验',detail}]};
    }
    let result;
    try{result=await window.XinlanScheduleApi.dispatchResourceReceipts(batchNos)}
    catch(error){
      // 校验失败必须同时作废旧回执，否则 60 秒内的旧结果会让终检误通过。
      const detail=error?.message||'数据库回执接口不可用。';
      rows.forEach(chain=>{
        delete chain.resourceReservations;delete chain.databaseResourceCheckedAt;chain.databaseResourceIssues=[detail];
      });
      return {ready:false,issues:[{level:'bad',title:'资源锁定回执校验失败',detail}]};
    }
    const stamp=Date.now(),answered=new Set();
    (result?.batches||[]).forEach(batch=>{
      answered.add(batch.batch_no);
      rows.filter(chain=>(chain.batchNo||chain.id)===batch.batch_no).forEach(chain=>{
        if(batch.ready&&batch.receipt){
          chain.resourceReservations=batch.receipt;chain.databaseResourceCheckedAt=stamp;
          delete chain.databaseResourceIssues;
        }else{
          delete chain.resourceReservations;delete chain.databaseResourceCheckedAt;
          chain.databaseResourceIssues=(batch.issues||[]).map(issue=>issue.detail).filter(Boolean);
        }
      });
    });
    rows.filter(chain=>!answered.has(chain.batchNo||chain.id)).forEach(chain=>{
      delete chain.resourceReservations;delete chain.databaseResourceCheckedAt;
      chain.databaseResourceIssues=['数据库未返回该批次的资源锁定回执。'];
    });
    return result;
  }
  function validateLifecycle(version,stage='confirm'){
    const issues=[],allocation=(stage==='lock'||stage==='dispatch')?buildResourceAllocation(version):new Map();
    if(!version)return {ok:false,issues:[{level:'bad',title:'没有可校验的排产计算版本',detail:'请先执行排产计算。'}]};
    const ids=new Set(version.successChainIds||[]),versionTaskIds=new Set();
    ids.forEach(id=>chainPlans(findChain(id)).forEach(p=>versionTaskIds.add(p.id)));
    ids.forEach(id=>{
      const chain=findChain(id);if(!chain){issues.push({level:'bad',title:`链路${id}不存在`,detail:'链路主数据已变化，请重新排产。'});return;}
      const source=orderSource(chain.order),dyes=chainDyes(chain),weaves=chainWeaves(chain),rows=chainPlans(chain),target=Math.max(0,Number(chain.executionQty??chain.qty)||0);
      if(source){
        ['product','due'].forEach(k=>{if(source[k]&&chain[k]!==source[k])issues.push({level:'bad',title:`${chain.order}跨模块主数据不一致`,detail:`${k==='product'?'产品':'交期'}应为${source[k]}，当前链路为${chain[k]||'空'}`})});
      }
      if(!dyes.length||!weaves.length)issues.push({level:'bad',title:`${chain.order}/${id}任务链不完整`,detail:'共享染色任务和各生产订单的独立织造任务必须同时存在。'});
      const dyeQty=legQty(chain,dyes),weaveQty=legQty(chain,weaves);
      if(dyeQty!==target||weaveQty!==target)issues.push({level:'bad',title:`${chain.order}/${id}数量不闭合`,detail:`链路${target}米，染色${dyeQty}米，织造${weaveQty}米。`});
      rows.forEach(plan=>{
        const machine=master()?.getMachine?.(plan.machine);
        if(!plan.machine||!machine)issues.push({level:'bad',title:`${plan.id}设备主数据缺失`,detail:`设备编码${plan.machine||'空'}未在统一设备台账中。`});
        if(!plan.start)issues.push({level:'bad',title:`${plan.id}时窗不完整`,detail:'必须明确计划开始日期。'});
        if(isUnstarted(plan)&&dateOnly(plan.start)<today())issues.push({level:'bad',title:`${plan.id}被安排在过去时段`,detail:`开始日期${dateOnly(plan.start)}早于当前日期${today()}。`});
        const mapped=mappedMachine(plan);
        if(mapped&&plan.machine!==mapped)issues.push({level:'bad',title:`${plan.id}偏离固定工艺映射`,detail:`已发布工艺要求${mapped}，当前为${plan.machine||'未分配'}。`});
        if(plan.start&&!machineAvailable(plan,plan.start))issues.push({level:'bad',title:`${plan.id}落入设备不可用日历`,detail:`${plan.machine}在${plan.start}至${endInclusive(plan)}存在停机、保养或非工作日。`});
        const conflict=plans().find(other=>other.id!==plan.id&&activeForConflict(other)&&overlapPrecise(plan,other));
        if(conflict){
          const diag=machineAvailability(plan),nearestText=diag.nearest?`；最近兼容设备${diag.nearest.machine.id}可从${diag.nearest.slot.replaceAll('-','/')}开始`:(diag.nextOnSelected?`；当前设备最早可从${diag.nextOnSelected.replaceAll('-','/')}开始`:'；未找到未来180天可用时窗');
          issues.push({level:'bad',title:`${plan.id}与${conflict.id}设备时窗冲突`,detail:`设备${plan.machine}在${plan.start}至${endInclusive(plan)}被${conflict.order||'其他订单'}/${conflict.id}占用${nearestText}。`});
        }
        if(plan.conflict)issues.push({level:'bad',title:`${plan.id}仍标记资源冲突`,detail:plan.fixedMappingError||'请重新计算合法设备时窗。'});
      });
      // 只有工艺路线把染色工序排在织造之前时，才要求织造晚于染色完成并预留交接。
      // 织造→片染→预缩这类路线织造本来就在前，套用该规则会把后端已按真实路线生成的
      // 合法时窗误报成“工序前后关系错误”；无法取得路线时不作本地推断。
      // 比较必须按真实时刻：按“日”比会把「浆纱 09-27 09:23 完工、织造同日 09:23 开工」与
      // 「织造同日 23:00 开工、中间还有 14 小时」判成同一结果，且报错文案里两个日期一模一样，
      // 看不出实际差多少。允许的最小间隔取织造这一步的 waitAfterHours——它就是后端的
      // min_transfer_minutes，且挂在后继工序上（schedule/service.py:1509
      // `start >= previous_end + min_transfer_minutes`）。主数据填 0 时就只拦真正的倒挂。
      if(dyes.length&&weaves.length){
        const dyeStep=routeStepOf(dyes[0]);
        if(dyeStep&&Number.isFinite(Number(dyeStep.seq))){
          const dyeEnds=dyes.map(plan=>parseDateTime(plan?.ganttEndAt)).filter(Number.isFinite),
            maxDyeEndMs=dyeEnds.length?Math.max(...dyeEnds):NaN;
          weaves.forEach(weave=>{
            const weaveStep=routeStepOf(weave),weaveStartMs=parseDateTime(weave?.ganttStartAt);
            if(!weaveStep||Number(dyeStep.seq)>=Number(weaveStep.seq))return;
            if(!Number.isFinite(maxDyeEndMs)||!Number.isFinite(weaveStartMs))return;
            const budgetMinutes=Math.max(0,Math.round((Number(weaveStep.waitAfterHours)||0)*60)),
              gapMinutes=Math.round((weaveStartMs-maxDyeEndMs)/6e4);
            if(gapMinutes<budgetMinutes)issues.push({level:'bad',title:`${weave.order||chain.order}/${weave.id}工序前后关系错误`,detail:`共享染色最晚完成${formatDateTime(maxDyeEndMs)}，织造${formatDateTime(weaveStartMs)}开工，间隔${gapMinutes}分钟，不足交接时间${budgetMinutes}分钟。`});
          });
        }
      }
      const pre=dbg()?.precheckChain?.(id);
      if(pre&&!pre.runnable){
        const candidates=[...(pre.blockers||[]),...(pre.blockingWarnings||[])],yarnBlocked=yarnShortages(chain).length>0,
          r=candidates.find(row=>!/纱线|原纱|现货|库存|在途|采购/.test(`${row?.status||''} ${row?.detail||''}`)||yarnBlocked);
        if(r)issues.push({level:'bad',title:`${chain.order}/${id}前置条件未通过`,detail:r?.status||r?.detail||'工艺、物料或资源前置条件发生变化。'});
      }
      if(stage==='lock'||stage==='dispatch'){
        const rc=allocation.get(id)||resourceCandidates(chain);
        const beamDemandRows=(rc.branchRows||[]).filter(row=>Number(row.beamCount||0)<=0);
        if(beamDemandRows.length){
          issues.push({level:'bad',title:`${chain.order}/${id}织轴需求无法确定`,detail:`${beamDemandRows.map(row=>row.weave?.id||'织造分支').join('、')}缺少有效织造数量或轴型主数据，无法形成织轴预占；请核对批次数量与织轴类型。缺少历史用轴数据本身不阻断正式排产。`});
        }
        if(rc.beams.length<rc.beamCount){
          const shortageRow=(rc.branchRows||[]).find(row=>(row.beamOptions||[]).length<row.beamCount)||(rc.branchRows||[])[0],needAt=shortageRow?.reserveAt||shortageRow?.needAt||chain.beamNeedAt||'—',sameType=(master()?.state?.beams||[]).filter(beam=>window.XinlanBeamStrictCheck?.()===false||beamTypesCompatible(beam.type,shortageRow?.type)),nearest=sameType.map(beam=>({beam,availability:beamAvailability(beam,needAt,chain.order,shortageRow?.weave?.machine,shortageRow?.targetWorkshop,shortageRow?.weave?.batchNo||chain.batchNo,shortageRow?.releaseAt)})).filter(row=>!row.availability.availableByNeed&&!row.availability.blockedStatus&&Number.isFinite(row.availability.expectedMs)).sort((a,b)=>a.availability.expectedMs-b.availability.expectedMs)[0];
          const nearestText=nearest?`；最近可用${nearest.beam.code}，预计${nearest.availability.expectedAt}可用${nearest.availability.lateHours?`，晚于需求${nearest.availability.lateHours}小时`:''}`:'；当前没有可确认且与目标织机兼容的后续释放织轴';
          issues.push({level:'bad',title:`${chain.order}/${id}织轴不足`,detail:`需要${rc.beamCount}轴${shortageRow?.type||rc.type}，染色预占时点${String(needAt).replaceAll('-','/')}，按目标织机${shortageRow?.weave?.machine||'待分配'}兼容与未来释放校验（跨分厂已放宽为软约束，其他分厂空轴计入可用量）后可分配${rc.beams.length}轴，缺口${Math.max(0,rc.beamCount-rc.beams.length)}轴${nearestText}。`});
        }
        (rc.branchRows||[]).forEach(row=>{
          const weave=row.weave;
          if(row.external&&!row.externalExpectedReturnAt){
            issues.push({level:'bad',title:`${chain.order}/${weave?.id||id}外协织造缺少织轴预计返厂时间`,detail:'外协织造仍占用厂内具体织轴编号；计划阶段必须维护预计织轴返厂时间，实际返厂后再以实际时间纠偏释放。'});
          }
          const check=window.XinlanReedCapacityCheck?.(weave,chain);
          if(check&&check.external)return;
          if(check&&!check.ready){
            issues.push({level:'bad',title:`${chain.order}/${id}钢筘时窗容量不足`,detail:`${weave?.id||'织造分支'}需要${check.spec||row.spec||'未识别规格'} ${check.requiredQty||1}把；库存总量${check.total||0}把、数采在机${check.inMachine||0}把、目标时窗其他正式预占${check.plannedOccupied||0}把，时窗可用${check.windowAvailable||0}把，缺口${check.shortage||0}把。钢筘属于硬约束；可调整织造时窗、拆批错峰或建议采购${Math.max(1,check.shortage||1)}把，建议最晚到货${check.purchaseLatestAt||'待织造时窗确定'}。`});
          }else if(!check&&!row.reed){
            issues.push({level:'bad',title:`${chain.order}/${id}钢筘规格数据缺失`,detail:`${weave?.id||'织造分支'}未取得有效钢筘规格库存数据，无法执行正式排产终检。`});
          }
        });
        const yarnDiags=rc.yarnShortages?.length?rc.yarnShortages:yarnShortages(chain);
        if(!rc.material)issues.push({level:'bad',title:`${chain.order}/${id}主纱挂接缺失`,detail:'无法识别主纱规格、需求数量和最晚备齐约束。'});
        else yarnDiags.forEach(diag=>{
          // latestAt 来自后端，是带 T/时区的 ISO 串，直接拼进文案会被误读成本地时间；
          // 无在途供应时 nearest 为空，也不能留“最近供应—预计—到货”这种半截话。
          const nearest=diag.nearest,
            supplyText=nearest?`最近供应${nearest.po||'（未记采购单号）'}预计${formatDateTime(nearest.etaMs)}到货`:'当前没有可覆盖缺口的在途供应',
            readyText=Number.isFinite(diag.latestMs)?formatDateTime(diag.latestMs):(diag.latestAt||'—'),
            materialText=diag.materialCode?`${diag.materialCode}${diag.material?.name?` ${diag.material.name}`:''}${diag.material?.spec?` · ${diag.material.spec}`:''}，`:'';
          issues.push({level:'bad',materialCode:diag.materialCode||'',title:`${chain.order}/${id}原纱无法在最晚备齐前满足`,detail:`${materialText}需求${diag.demandKg}kg，现货${diag.stockQty}kg，节点前确认供应${diag.confirmedBefore}kg，缺口${diag.shortage}kg；${supplyText}；最晚备齐${readyText}${diag.lateHours?`，晚于${diag.lateHours}小时`:''}。`});
        });
        if(stage==='dispatch'&&!(chain.resourceReservations?.source==='database'&&Date.now()-Number(chain.databaseResourceCheckedAt||0)<60000)){
          const reasons=(chain.databaseResourceIssues||[]).filter(Boolean);
          issues.push(reasons.length
            ?{level:'bad',title:`${chain.order}/${id}资源锁定回执未通过`,detail:reasons.slice(0,5).join('；')}
            :{level:'bad',title:`${chain.order}/${id}缺少资源锁定回执`,detail:'必须先形成机台、织轴、钢筘规格数量时窗和纱线的具体锁定明细。'});
        }
      }
    });
    return {ok:issues.length===0,issues};
  }
  function afterLock(version){
    if(!version||version.state!=='LOCKED')return null;
    const receipt={receiptNo:version.lockReceiptNo||`LCK-${Date.now()}`,versionNo:version.versionNo,lockedAt:version.lockedAt||new Date().toLocaleString('zh-CN',{hour12:false}),operator:version.lockedBy||'计划主管',chains:[]};
    const allocation=buildResourceAllocation(version);
    (version.successChainIds||[]).forEach(id=>{
      const chain=findChain(id);if(!chain)return;
      const rc=allocation.get(id)||resourceCandidates(chain),weaves=rc.weaves||[];
      let beamOffset=0;
      (rc.branchRows||[]).forEach(row=>{
        const branchBeams=rc.beams.slice(beamOffset,beamOffset+row.beamCount);beamOffset+=row.beamCount;
        branchBeams.forEach(beam=>Object.assign(beam,{nextPlan:`${row.weave?.order||chain.order} / ${row.weave?.batchNo||chain.batchNo||chain.id}`,nextStart:row.reserveAt||chain.suggestedDyeStart||chain.beamNeedAt||'—',nextRelease:row.releaseAt||'—',planVersion:version.versionNo,lockedTask:row.weave?.id||''}));
      });
      const reedReservations=[];
      (rc.branchRows||[]).forEach(row=>{
        const weave=row.weave,check=window.XinlanReedCapacityCheck?.(weave,chain);
        if(!weave||check?.external)return;
        if(check?.ready){
          const reservation={taskId:weave.id,order:weave.order||chain.order,batchNo:weave.batchNo||chain.batchNo||chain.id,spec:check.spec,qty:check.requiredQty||1,start:check.usageWindow?.startText||'待确定',end:check.usageWindow?.releaseText||'待确定',turnaroundHours:check.usageWindow?.policy?.turnaroundHours||0};
          reedReservations.push(reservation);
          weave.reedSpecReserved=check.spec;weave.reedReservedQty=reservation.qty;weave.reedReservedStart=reservation.start;weave.reedReservedEnd=reservation.end;
        }
      });
      if(rc.material){
        rc.material.apsReservations=rc.material.apsReservations||[];
        if(rc.stockQty>0&&!rc.material.apsReservations.some(x=>x.versionNo===version.versionNo&&x.chainId===chain.id))rc.material.apsReservations.push({versionNo:version.versionNo,chainId:chain.id,order:chain.order,qty:rc.stockQty,type:'现货预占',lockedAt:receipt.lockedAt});
        rc.material.apsSupplyReservations=rc.material.apsSupplyReservations||[];
        if(rc.supplyQty>0&&!rc.material.apsSupplyReservations.some(x=>x.versionNo===version.versionNo&&x.chainId===chain.id))rc.material.apsSupplyReservations.push({versionNo:version.versionNo,chainId:chain.id,order:chain.order,qty:rc.supplyQty,type:'供应约束',latestAt:rc.latestAt,status:rc.supplyStatus,lockedAt:receipt.lockedAt});
      }
      const reedCode=rc.reed?.code||rc.reeds?.[0]?.code||reedReservations[0]?.spec||'';
      const machineRows=chainPlans(chain).map(p=>({taskId:p.id,order:p.order,machineId:p.machine,start:p.start,end:endExclusive(p)}));
      chain.resourceReservations={receiptNo:receipt.receiptNo,versionNo:version.versionNo,reed:reedCode,machines:machineRows,beams:rc.beams.map(b=>b.code),beamReservations:(rc.branchRows||[]).flatMap(row=>(row.beamOptions||[]).filter(item=>rc.beams.includes(item.beam)).slice(0,row.beamCount).map(item=>({code:item.beam.code,type:item.beam.type,workshop:item.beam.workshop,machineId:row.weave?.machine||'—',reserveAt:row.reserveAt||'—',releaseAt:row.releaseAt||'—',external:!!row.external,expectedReturnAt:row.externalExpectedReturnAt||'—'}))),reedReservations,reeds:[...new Set(reedReservations.map(r=>r.spec))],yarn:{code:rc.material?.code||'—',qty:rc.yarnQty,stockQty:rc.stockQty||0,supplyQty:rc.supplyQty||0,supplyStatus:rc.supplyStatus||'采购待落实',latestAt:rc.latestAt||'—',unit:'kg'},lockedAt:receipt.lockedAt};
      receipt.chains.push({chainId:chain.id,order:chain.order,batchNo:chain.batchNo||chain.id,weaveTaskCount:weaves.length,...chain.resourceReservations});
    });
    version.resourceReceipt=receipt;
    version.schedule=JSON.parse(JSON.stringify(plans()));
    return receipt;
  }
  function showResourceReceipt(){
    const version=dbg()?.execution?.current?.(),receipt=version?.resourceReceipt;
    if(!receipt)return alert('当前版本尚未形成具体资源锁定与钢筘时窗明细');
    let mask=document.getElementById('apsResourceReceiptMask');
    if(!mask){mask=document.createElement('div');mask.id='apsResourceReceiptMask';mask.className='aps-resource-mask';mask.innerHTML='<section class="aps-resource-dialog"><header><div><b>资源锁定与钢筘时窗明细</b><span id="apsResourceReceiptSub"></span></div><button type="button" id="apsResourceReceiptClose">×</button></header><main id="apsResourceReceiptBody"></main><footer><button type="button" class="btn primary" id="apsResourceReceiptOk">关闭</button></footer></section>';document.body.appendChild(mask);['apsResourceReceiptClose','apsResourceReceiptOk'].forEach(id=>document.getElementById(id).onclick=()=>mask.classList.remove('open'));mask.addEventListener('click',e=>{if(e.target===mask)mask.classList.remove('open')});}
    document.getElementById('apsResourceReceiptSub').textContent=`${receipt.versionNo} · ${receipt.receiptNo} · ${receipt.lockedAt}`;
    document.getElementById('apsResourceReceiptBody').innerHTML=`<div class="aps-resource-summary"><span>生产批次 <b>${receipt.chains.length}</b></span><span>机台占用 <b>${receipt.chains.reduce((s,c)=>s+c.machines.length,0)}</b></span><span>织轴 <b>${receipt.chains.reduce((s,c)=>s+c.beams.length,0)}</b></span><span>钢筘时窗 <b>${receipt.chains.reduce((sum,c)=>sum+(c.reedReservations?.length||0),0)}</b></span></div>${receipt.chains.map(c=>`<article class="aps-resource-chain"><h4>${esc(c.order)} · ${esc(c.batchNo)}</h4><div class="aps-resource-grid"><span>机台时窗</span><b>${c.machines.map(m=>`${esc(m.machineId)} ${esc(m.start)}~${esc(m.end)}`).join('<br>')}</b><span>织轴编号级预占</span><b>${(c.beamReservations||[]).map(r=>`${esc(r.code)} · ${esc(r.machineId)}<br>${esc(r.reserveAt)} ~ ${esc(r.releaseAt)}${r.external?`<br>外协预计返厂 ${esc(r.expectedReturnAt||'—')}`:''}`).join('<br>')||c.beams.map(esc).join('、')||'—'}</b><span>钢筘规格数量时窗</span><b>${(c.reedReservations||[]).map(r=>`${esc(r.spec)} × ${r.qty}把<br>${esc(r.start)} ~ ${esc(r.end)}`).join('<br>')||'—'}</b><span>原纱供应保障</span><b>${esc(c.yarn.code)} / 需求${c.yarn.qty}kg<br>现货预占${Number(c.yarn.stockQty||0)}kg · ${esc(c.yarn.supplyStatus||'供应待落实')} ${Number(c.yarn.supplyQty||0)}kg<br>最晚备齐 ${esc(c.yarn.latestAt||'—')}</b></div></article>`).join('')}`;
    mask.classList.add('open');
  }
  function createBottomBar(){
    const bar=document.getElementById('apsBottomBar');
    if(bar)bar.remove();
  }
  function updateBottomBar(){
    createBottomBar();
  }
  function refreshViews(){
    try{window.dispatchEvent(new Event('resize'));dbg()?.execution?.refreshBar?.();}catch(_){ }
    updateBottomBar();
  }
  function init(){
    if(!dbg())return setTimeout(init,80);
    normalizeOrderReferences();
    normalizeVirtualResourceData();
    normalizePastPlans();
    refreshViews();
    setTimeout(()=>{normalizeVirtualResourceData();refreshViews();},220);
    window.addEventListener('xinlan:aps-execution-state-changed',()=>{setTimeout(()=>{normalizeCurrentTrial(false);updateBottomBar();},0)});
    window.addEventListener('xinlan:module-changed',()=>setTimeout(updateBottomBar,0));
    let pending=false;const observer=new MutationObserver(()=>{if(pending)return;pending=true;requestAnimationFrame(()=>{pending=false;updateBottomBar();});});observer.observe(document.body,{childList:true,subtree:true});
  }
  window.XinlanAPSClosedLoop={today,normalizeOrderReferences,normalizeVirtualResourceData,normalizePastPlans,normalizeCurrentTrial,closeQuantities,recalcChain,validateLifecycle,hydrateDispatchReceipts,resourceCandidates,buildResourceAllocation,beamAvailability,reedAvailability,machineAvailability,yarnAvailability,yarnShortages,resolveBeamType,formatDateTime,afterLock,showResourceReceipt,updateBottomBar};
  document.addEventListener('DOMContentLoaded',init);
})();
