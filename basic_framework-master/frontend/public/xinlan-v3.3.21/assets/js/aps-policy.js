(function(){
  "use strict";
  const STORAGE_KEY="xinlan-aps-policy-v2";
  const RATIO_MIGRATION_KEY="xinlan-aps-policy-ratio-v3";
  const BASE_DATE=(()=>{const d=new Date(),p=n=>String(n).padStart(2,"0");return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())}`;})();
  const defaults={
    version:"APS-POLICY-3.0-R000",
    revision:0,
    savedAt:"",
    weights:{due:50,color:20,customer:15,continuity:15},
    deviceWeights:{completion:35,capacity:30,setup:20,load:10,energy:5},
    dueSegments:[
      {maxDays:10,factor:1.8,label:"近期0–10天"},
      {maxDays:30,factor:1.35,label:"短期11–30天"},
      {maxDays:60,factor:1.1,label:"长期31–60天"},
      {maxDays:9999,factor:1,label:"远期60天以上"}
    ],
    customerFactors:{S:1.5,A:1.25,B:1.1,C:1},
    device:{highCapacity:true,capacityBasis:"产品 × 设备实际产能",tieBreak:"五项目标综合评分",fixedRelation:"固定映射硬约束",strictCheck:true},
    general:{earlyDays:10,reserveRatio:5,sameColor:true,continuity:true,horizonDays:90},
    hardConstraints:[
      {key:"tech",name:"工艺卡生效与工艺路线完整",source:"PLM/技术工艺卡"},
      {key:"material",name:"原纱编码、需求及供给数据完整；已知缺口转风险跟踪",source:"ERP/WMS/采购供给数据"},
      {key:"calendar",name:"车间、班次与设备日历可用",source:"统一资源日历"},
      {key:"device",name:"设备能力、幅宽和工艺兼容",source:"设备台账/工艺映射"},
      {key:"tooling",name:"织轴规格、数量及时窗可用；钢筘规格、数量及目标时窗可用",source:"织轴/钢筘台账"},
      {key:"locked",name:"不得覆盖已锁定计划和硬占用",source:"计划锁定记录"},
      {key:"precedence",name:"染色、织轴、织造工序顺序与交接满足",source:"生产批次链路"}
    ]
  };
  let config=load();
  function clone(value){return JSON.parse(JSON.stringify(value));}
  function merge(base,patch){
    const out=clone(base);
    if(!patch||typeof patch!=="object")return out;
    Object.keys(patch).forEach(key=>{
      if(patch[key]&&typeof patch[key]==="object"&&!Array.isArray(patch[key])&&out[key]&&typeof out[key]==="object"&&!Array.isArray(out[key])) out[key]=merge(out[key],patch[key]);
      else out[key]=clone(patch[key]);
    });
    return out;
  }
  // 旧版默认配比（交期50/客户等级0/等待30；设备卡 35/30/20/10 + 能耗5）换算到新版。
  // 迁移在用户真正保存/发布（commit）后才落标记：此前每次加载（含后端旧策略回填）都会换算，
  // 之后历史版本回滚与用户自定义配比都不会被改写。
  function migrateLegacyRatios(merged){
    if(ratioMigrated())return merged;
    const w=merged.weights||{},d=merged.deviceWeights||{};
    if(num(w.due,0)===50&&num(w.color,20)===20&&num(w.customer,0)===0&&num(w.continuity,0)===30){w.customer=15;w.continuity=15;}
    return merged;
  }
  function ratioMigrated(){try{return localStorage.getItem(RATIO_MIGRATION_KEY)==="1"}catch(_){return false}}
  function markRatioMigrated(commit){if(!commit)return;try{localStorage.setItem(RATIO_MIGRATION_KEY,"1")}catch(_){}}
  function normalize(next){
    const merged=merge(defaults,next||{});
    const versionRevision=Number(String(merged.version||'').match(/-R(\d+)$/)?.[1]||0);
    merged.revision=Math.max(0,num(merged.revision),versionRevision);
    // 四项目标自定义总计已为100的历史版本不擅自改配比；新增成本项为0。
    if(next?.deviceWeights&&!Object.hasOwn(next.deviceWeights,'energy')&&Object.values(next.deviceWeights).reduce((sum,v)=>sum+num(v),0)===100)merged.deviceWeights.energy=0;
    if(Object.prototype.hasOwnProperty.call(next?.weights||{},"cash"))merged.weights.due=defaults.weights.due;
    migrateLegacyRatios(merged);
    merged.weights=Object.fromEntries(Object.keys(defaults.weights).map(key=>[key,num(merged.weights?.[key],defaults.weights[key])]));
    merged.deviceWeights=Object.fromEntries(Object.keys(defaults.deviceWeights).map(key=>[key,num(merged.deviceWeights?.[key],defaults.deviceWeights[key])]));
    return merged;
  }
  function load(){
    try{const raw=localStorage.getItem(STORAGE_KEY);return raw?normalize(JSON.parse(raw)):clone(defaults);}catch(err){return clone(defaults);}
  }
  function persist(next,options={}){
    const previous=clone(config||defaults);
    config=normalize(next);
    const commit=options.commit===true||(!options.silent&&options.commit!==false);
    if(commit){
      const revision=Math.max(num(previous.revision,0),num(config.revision,0))+1;
      config.revision=revision;
      config.version=`APS-POLICY-3.0-R${String(revision).padStart(3,"0")}`;
      config.savedAt=new Date().toISOString();
    }else{
      config.revision=Math.max(0,num(config.revision,0));
      config.version=config.version||`APS-POLICY-3.0-R${String(config.revision).padStart(3,"0")}`;
      config.savedAt=config.savedAt||previous.savedAt||defaults.savedAt;
    }
    try{localStorage.setItem(STORAGE_KEY,JSON.stringify(config));markRatioMigrated(commit);}catch(err){}
    if(!options.silent)window.dispatchEvent(new CustomEvent("xinlan:aps-policy-changed",{detail:{config:clone(config)}}));
    return clone(config);
  }
  function getConfig(){return clone(config);}
  function num(value,fallback=0){const n=Number(value);return Number.isFinite(n)?n:fallback;}
  function setValue(root,id,value){const el=root.getElementById(id);if(el)el.value=value;}
  function setSwitch(root,id,on){const el=root.getElementById(id);if(el)el.classList.toggle("on",!!on);}
  function applyToSettings(root){
    if(!root)return;
    root.querySelectorAll('.weight-row[data-scope="order"][data-key]').forEach(row=>{const input=row.querySelector(".weight-input");if(input&&config.weights[row.dataset.key]!=null)input.value=config.weights[row.dataset.key];});
    root.querySelectorAll('.weight-row[data-scope="device"][data-key]').forEach(row=>{const input=row.querySelector(".weight-input");if(input&&config.deviceWeights[row.dataset.key]!=null)input.value=config.deviceWeights[row.dataset.key];});
    setSwitch(root,"apsHighCapacitySwitch",config.device.highCapacity);
    setValue(root,"apsCapacityBasis",config.device.capacityBasis);
    setValue(root,"apsDeviceTieBreak",config.device.tieBreak);
    setSwitch(root,"apsStrictDeviceCheck",config.device.strictCheck);
    setValue(root,"apsEarlyDays",config.general.earlyDays);
    setValue(root,"apsReserveRatio",config.general.reserveRatio);
    setSwitch(root,"apsSameColorSwitch",config.general.sameColor);
    setSwitch(root,"apsContinuitySwitch",config.general.continuity);
    setValue(root,"apsHorizonDays",config.general.horizonDays);
    ["apsDueFactor10","apsDueFactor30","apsDueFactor60","apsDueFactorLong"].forEach((id,index)=>setValue(root,id,config.dueSegments[index]?.factor));
    ["S","A","B","C"].forEach(grade=>setValue(root,`apsCustomerFactor${grade}`,config.customerFactors[grade]));
    const version=root.getElementById("apsPolicyVersion");if(version)version.textContent=config.version;
    const saved=root.getElementById("apsPolicySavedAt");if(saved)saved.textContent=config.savedAt?new Date(config.savedAt).toLocaleString("zh-CN",{hour12:false}):"尚未保存";
  }
  function readFromSettings(root){
    if(!root)return getConfig();
    const next=getConfig();
    root.querySelectorAll('.weight-row[data-scope="order"][data-key]').forEach(row=>{const input=row.querySelector(".weight-input");if(input)next.weights[row.dataset.key]=num(input.value,next.weights[row.dataset.key]);});
    root.querySelectorAll('.weight-row[data-scope="device"][data-key]').forEach(row=>{const input=row.querySelector(".weight-input");if(input)next.deviceWeights[row.dataset.key]=num(input.value,next.deviceWeights[row.dataset.key]);});
    const on=id=>!!root.getElementById(id)?.classList.contains("on"), value=id=>root.getElementById(id)?.value;
    if(root.getElementById("apsHighCapacitySwitch"))next.device.highCapacity=on("apsHighCapacitySwitch");
    if(value("apsCapacityBasis"))next.device.capacityBasis=value("apsCapacityBasis");
    if(value("apsDeviceTieBreak"))next.device.tieBreak=value("apsDeviceTieBreak");
    if(root.getElementById("apsStrictDeviceCheck"))next.device.strictCheck=on("apsStrictDeviceCheck");
    next.general.earlyDays=num(value("apsEarlyDays"),next.general.earlyDays);
    next.general.reserveRatio=num(value("apsReserveRatio"),next.general.reserveRatio);
    if(root.getElementById("apsSameColorSwitch"))next.general.sameColor=on("apsSameColorSwitch");
    if(root.getElementById("apsContinuitySwitch"))next.general.continuity=on("apsContinuitySwitch");
    next.general.horizonDays=num(value("apsHorizonDays"),next.general.horizonDays);
    ["apsDueFactor10","apsDueFactor30","apsDueFactor60","apsDueFactorLong"].forEach((id,index)=>{if(value(id)!=null)next.dueSegments[index].factor=num(value(id),next.dueSegments[index].factor);});
    ["S","A","B","C"].forEach(grade=>{const v=value(`apsCustomerFactor${grade}`);if(v!=null)next.customerFactors[grade]=num(v,next.customerFactors[grade]);});
    return next;
  }
  function captureFromSettings(root,options={}){return persist(readFromSettings(root),options); }
  function bindSettings(root){applyToSettings(root);}
  function dateValue(value){const d=new Date(String(value||"").replaceAll("/","-")+(/\dT|\d\s\d/.test(String(value||""))?"":"T00:00:00"));return Number.isFinite(d.getTime())?d:null;}
  function daysBetween(left,right){return Math.ceil((right-left)/86400000);}
  function taskPriority(scheme){
    const plans=[...(scheme.dyes||[]),...(scheme.weaves||[])];
    return Math.max(0,...plans.map(row=>num(row.priority,0)));
  }
  function customerGrade(scheme){
    const explicit=scheme.customerGrade||scheme.grade;
    if(["S","A","B","C"].includes(explicit))return explicit;
    const customerName=scheme.customer||window.XinlanMasterData?.state?.orders?.find(row=>row.order===scheme.order)?.customer||window.XinlanMasterData?.state?.plans?.find(row=>row.order===scheme.order)?.customer||"";
    const customerMasterGrade=window.XinlanCustomerMaster?.getCustomerGrade?.(customerName,scheme.order);
    if(["S","A","B","C"].includes(customerMasterGrade))return customerMasterGrade;
    const priority=taskPriority(scheme);
    return priority>=10?"S":priority>=8?"A":priority>=6?"B":"C";
  }
  function dueComponent(scheme,baseDate){
    const base=dateValue(baseDate||BASE_DATE)||new Date(),due=dateValue(scheme.due);
    if(!due)return {raw:0,days:9999,factor:1,label:"交期缺失",reason:"客户交期缺失，排序分按0计算"};
    const days=Math.max(0,daysBetween(base,due)),segment=config.dueSegments.find(row=>days<=row.maxDays)||config.dueSegments.at(-1);
    const urgency=Math.max(0,100-Math.min(100,days*2.5));
    const raw=Math.min(100,Math.round(urgency*segment.factor));
    return {raw,days,factor:segment.factor,label:segment.label,reason:`距交期${days}天，命中${segment.label}系数${segment.factor}`};
  }
  function continuityComponent(scheme){
    if(!config.general.continuity)return {raw:50,reason:"跨工序等待优化已停用，按中性分计算"};
    const chains=Array.isArray(scheme?.chains)?scheme.chains:[];
    const gaps=[];
    chains.forEach(chain=>{
      const dyes=(chain.dyeIds||[]).map(id=>(scheme.dyes||[]).find(row=>row.id===id)).filter(Boolean);
      const weaveIds=new Set([chain.weaveId,...(chain.weaveIds||[])].filter(Boolean));
      const weaves=(scheme.weaves||[]).filter(row=>row&&(weaveIds.size?weaveIds.has(row.id):row.chainId===chain.id));
      const dyeEnds=dyes.map(row=>{
        const explicit=dateValue(row.end||row.finish||row.finishAt);
        if(explicit)return explicit;
        const start=dateValue(row.start||row.startAt);
        return start?new Date(start.getTime()+Math.max(1,num(row.duration,1))*86400000):null;
      }).filter(Boolean);
      const weaveStarts=weaves.map(row=>dateValue(row.start||row.startAt)).filter(Boolean);
      if(dyeEnds.length&&weaveStarts.length){
        const dyeEnd=new Date(Math.max(...dyeEnds.map(row=>row.getTime())));
        const weaveStart=new Date(Math.min(...weaveStarts.map(row=>row.getTime())));
        const handoverHours=Math.max(0,num(chain.handoverHours,24));
        gaps.push(Math.max(0,(weaveStart-dyeEnd)/36e5-handoverHours));
      }else if(Number.isFinite(Number(chain.buffer))){
        gaps.push(Math.max(0,Number(chain.buffer)));
      }
    });
    if(!gaps.length)return {raw:60,reason:"正式时窗尚未生成，跨工序等待按中性基准参与首次排序"};
    const average=gaps.reduce((sum,value)=>sum+value,0)/gaps.length;
    const raw=Math.max(0,Math.min(100,Math.round(100-average*1.5)));
    return {raw,reason:`染色完成、交接准备至织造开工的平均额外等待${Math.round(average)}小时`};
  }
  function scoreScheme(scheme,context={}){
    const due=dueComponent(scheme,context.baseDate),grade=customerGrade(scheme);
    const gradeFactor=num(config.customerFactors[grade],1),gradeBoost=Math.max(0,Math.round((gradeFactor-1)*100));
    const sameColor=Boolean(context.previousColor&&scheme.color===context.previousColor),colorRaw=!config.general.sameColor?50:context.previousColor?(sameColor?100:20):55;
    const continuity=continuityComponent(scheme);
    const raw={due:due.raw,color:colorRaw,customer:Math.min(100,gradeBoost),continuity:continuity.raw};
    const weighted={};let score=0;
    Object.keys(config.weights).forEach(key=>{weighted[key]=Number((raw[key]*config.weights[key]/100).toFixed(2));score+=weighted[key];});
    const reasons=[due.reason,`客户等级${grade}，优先系数${gradeFactor}，高出基准${gradeBoost}%的幅度计入末道工序完成时刻`,continuity.reason];
    if(context.previousColor)reasons.push(sameColor?`与上一方案同为${scheme.color}，命中同色连续`:`颜色由${context.previousColor}切换为${scheme.color}`);
    if((scheme.chains?.length||0)>1)reasons.push(`同方案${scheme.chains.length}个批次按PC顺序连续安排`);
    return {score:Number(score.toFixed(2)),raw,weighted,grade,dueDays:due.days,reasons,weights:clone(config.weights)};
  }
  function rankSchemes(schemes,context={}){
    const remaining=[...(schemes||[])],result=[];let previousColor=context.previousColor||"";
    while(remaining.length){
      const scored=remaining.map(scheme=>({scheme,trace:scoreScheme(scheme,{...context,previousColor})}));
      scored.sort((a,b)=>b.trace.score-a.trace.score||String(a.scheme.due||"").localeCompare(String(b.scheme.due||""))||String(a.scheme.order||"").localeCompare(String(b.scheme.order||"")));
      const selected=scored[0];selected.trace.rank=result.length+1;selected.trace.previousColor=previousColor||"—";selected.scheme.apsPriorityTrace=selected.trace;result.push(selected);previousColor=selected.scheme.color||previousColor;
      remaining.splice(remaining.indexOf(selected.scheme),1);
    }
    return result;
  }
  function machineDecision(plan,machine,candidates=[]){
    const reasons=[];let score=0,hardBlocked=false;
    if(!machine){return {score:99999,hardBlocked:true,reasons:["设备主数据缺失"]};}
    if(machine.status==="maintain"){score+=10000;hardBlocked=true;reasons.push("设备长期停用/保养，硬约束不通过");}
    const mappedMachine=window.XinlanMasterData?.getMappedMachineId?.(plan)||"";
    const fixedMachine=plan?.deviceMode==="fixed"?(plan.machine||mappedMachine):mappedMachine;
    if(fixedMachine){
      if(fixedMachine!==machine.id){score+=10000;hardBlocked=true;reasons.push(`固定工艺要求${fixedMachine}，目标设备${machine.id}不符合当前已发布映射`);}
      else reasons.push("命中工艺卡固定设备硬约束");
    }
    const basis=config.device.capacityBasis,
      matrixCapacity=(row)=>window.XinlanMasterData?.getCapacityForPlan?.(plan,row)||num(row.productCapacity?.[plan?.product],row.capacity),
      capacityOf=(row)=>basis==="设备额定产能"?num(row.ratedCapacity,row.capacity):basis==="产品类别 × 设备平均产能"?num(row.categoryCapacity,row.capacity):matrixCapacity(row),
      cap=capacityOf(machine),candidateCaps=(candidates||[]).map(capacityOf),maxCapacity=Math.max(1,...candidateCaps),
      completionRaw=machine.currentStatus==="fault"?35:machine.status==="normal"?100:machine.status==="busy"?72:machine.status==="standby"?Math.max(45,70-num(machine.startupHours,0)*3):0,
      capacityRaw=config.device.highCapacity?Math.round(cap/maxCapacity*100):50,
      sameSetup=Boolean(plan?.color&&(machine.currentColor===plan.color||machine.lastColor===plan.color)),
      setupRaw=sameSetup?100:machine.status==="busy"?55:75,
      loadRaw=machine.status==="normal"?100:machine.status==="standby"?80:machine.status==="busy"?50:0,
      raw={completion:completionRaw,capacity:capacityRaw,setup:setupRaw,load:loadRaw},weighted={};
    const costs=config.deviceCosts||{},known=candidates.length&&candidates.some(row=>row.id===machine.id)&&candidates.every(row=>costs[row.id]!=null&&Number.isFinite(Number(costs[row.id]))&&Number(costs[row.id])>=0&&capacityOf(row)>0);
    raw.energy=50;
    // Same work quantity: cost rate × processing time, rather than rate alone.
    if(known){const estimated=row=>Number(costs[row.id])/capacityOf(row),max=Math.max(...candidates.map(estimated));raw.energy=max?Math.round(100*(1-estimated(machine)/max)):100;}
    reasons.push(known?'能耗及运行成本按已维护的同口径数据比较':'候选设备成本数据不完整，成本项不区分设备');
    Object.keys(config.deviceWeights).forEach(key=>{weighted[key]=Number((num(raw[key],50)*config.deviceWeights[key]/100).toFixed(2));score+=weighted[key];});
    if(machine.currentStatus==="fault"&&machine.unavailableUntil)reasons.push(`设备故障至${String(machine.unavailableUntil).replaceAll("-","/")}，仅恢复后的时窗可参与`);
    reasons.push(`最早完成能力${completionRaw}分`,`产品×设备实际产能${cap.toLocaleString()}，候选池比${capacityRaw}%`,sameSetup?"当前颜色一致，无需换色换型":"计入换色、换型及改机准备",`设备负荷得分${loadRaw}`);
    return {score:hardBlocked?10000:Number((100-score).toFixed(2)),performance:Number(score.toFixed(2)),raw,weighted,hardBlocked,reasons,weights:clone(config.deviceWeights),policy:{...config.device}};
  }
  function scoreMachine(plan,machine,candidates=[]){return machineDecision(plan,machine,candidates);}
  function explainMachine(plan,machine,candidates=[]){const decision=machineDecision(plan,machine,candidates);return {...decision,machineId:machine?.id||"—",machineName:machine?.name||"设备缺失",selectedAt:new Date().toISOString()};}
  window.XinlanAPSPolicy={STORAGE_KEY,defaults:clone(defaults),getConfig,persist,readFromSettings,applyToSettings,captureFromSettings,bindSettings,scoreScheme,rankSchemes,scoreMachine,explainMachine,customerGrade};
})();
