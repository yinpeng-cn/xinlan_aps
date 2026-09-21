(function(){
  "use strict";
  const bus=new EventTarget();
  const state={machines:[],materials:[],transits:[],plans:[],chains:[],orders:[],beams:[],reeds:[],reedFlows:[],faults:[],calendarExceptions:[],fixedMappings:[],processRoutes:[],capacityMatrix:[],shiftTemplates:[],resourceCalendars:[]};
  const maps={machines:new Map(),materials:new Map(),orders:new Map(),beams:new Map(),reeds:new Map(),faults:new Map(),calendarExceptions:new Map(),fixedMappings:new Map(),processRoutes:new Map(),capacityMatrix:new Map(),shiftTemplates:new Map(),resourceCalendars:new Map()};
  const machineAliases={
    "ZJ-023":"W2-07","ZJ-061":"W1-12","ZJ-088":"W2-09","ZJ-044":"W1-10","ZJ-012":"W2-03","ZJ-052":"W2-07",
    "ZJ-017":"W2-03","ZJ-031":"W1-12","ZJ-009":"W2-03","ZJ-045":"W1-10","ZJ-028":"W1-08",
    "RS-005":"SD-02","RS-002":"SD-02","RS-007":"SD-01","RS-004":"SD-01",
    "PD-002":"PD1-02","PD-006":"PD2-01","PD-004":"PD2-01"
  };
  const orderMaterialMap={
    MO2607018:"YS-TC32S-014",MO2607023:"YS-TC32S-014",MO2607028:"YS-C60S-063",MO2607031:"YS-R40S-033",MO2607041:"YS-JC40S2-001",MO2607044:"YS-V30S-072",MO2607048:"YS-T300D-068",MO2607049:"YS-BAM40S-076",MO2607051:"YS-REC150D-097",MO2607053:"YS-NY70D-081",MO2607058:"YS-MOD40S-085",MO2607065:"YS-PVA20S-093",
    MO2607072:"YS-C32D-101",MO2607075:"YS-JC40S-102",MO2607078:"YS-RC21S-103",MO2607080:"YS-OE16S-006",MO2607083:"YS-BAM40S-076",MO2607112:"YS-CO40S-112",MO2607118:"YS-JC50S-118",MO2607121:"YS-C21C16-121",MO2607124:"YS-C16S-124",
    // 数据库演示订单 MO-202608-003 的主纱对应 JC40S/2；前端物料主数据使用同规格编码。
    "MO-202608-003":"YS-JC40S2-001"
  };
  const productRules=[
    [/再生棉工装布|再生棉/,"YS-RC21S-103"],[/高密弹力斜纹布|弹力斜纹/,"YS-C32D-101"],[/轻薄衬衫布|轻薄面料|衬衫布/,"YS-JC40S-102"],
    [/家纺平纹布.*象牙白|家纺平纹布/,"YS-BAM40S-076"],[/工装斜纹布|高密斜纹布/,"YS-TC32S-014"],[/箱包帆布|黑色/,"YS-OE16S-006"]
  ];
  const defaultReeds=[
    {code:"REED-002",spec:"2.5米 · 128# · 2穿",reedNo:128,width:2500,dent:128,drawing:"2穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:0,maxUseCount:320,compatibleMachines:["W2-03","W2-07","W2-09"]},
    ...[216,219,224,231,238,245,252].map((n,i)=>({code:`TK-70-${n}`,spec:"2.3米 · 70# · 2穿",reedNo:70,width:2300,dent:70,drawing:"2穿",location:i<3?"织造一车间":i<5?"钢筘库A区":"织造共享区",workshop:i<3?"织造一车间":"共享工装库",status:"idle",inspectionStatus:"合格",useCount:38+i*7,maxUseCount:300,lastInspection:`2026/07/${String(2+i).padStart(2,"0")}`,compatibleMachines:["W1-08","W1-10","W1-12","W2-03","W2-07","W2-09"]})),
    {code:"TK-70-260",spec:"2.3米 · 70# · 2穿",reedNo:70,width:2300,dent:70,drawing:"2穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:86,maxUseCount:300,compatibleMachines:["W2-03","W2-07","W2-09"]},
    {code:"TK-70-268",spec:"2.3米 · 70# · 2穿",reedNo:70,width:2300,dent:70,drawing:"2穿",location:"工装维修区",workshop:"共享工装库",status:"maintenance",inspectionStatus:"维修中",useCount:242,maxUseCount:300,maintenanceReason:"边齿损伤",compatibleMachines:["W1-08","W1-10","W1-12","W2-03","W2-07","W2-09"]},
    ...[101,102,103,104,105,106].map((n,i)=>({code:`TK-68-${n}`,spec:"2.2米 · 68# · 4穿",reedNo:68,width:2200,dent:68,drawing:"4穿",location:i<3?"织造一车间":"钢筘库A区",workshop:i<3?"织造一车间":"共享工装库",status:"idle",inspectionStatus:"合格",useCount:44+i*9,maxUseCount:320,compatibleMachines:["W1-08","W1-10","W1-12","W2-03","W2-07","W2-09"]})),
    ...[101,102,103,104,105].map((n,i)=>({code:`TK-72-${n}`,spec:"2.5米 · 72# · 4穿",reedNo:72,width:2500,dent:72,drawing:"4穿",location:i<3?"织造二车间":"钢筘库B区",workshop:i<3?"织造二车间":"共享工装库",status:"idle",inspectionStatus:"合格",useCount:36+i*11,maxUseCount:320,compatibleMachines:["W1-08","W1-10","W1-12","W2-03","W2-07","W2-09"]})),
    {code:"TK-92-018",spec:"2.3米 · 92# · 4穿",reedNo:92,width:2300,dent:92,drawing:"4穿",location:"织造一车间",workshop:"织造一车间",status:"idle",inspectionStatus:"合格",useCount:94,maxUseCount:320,compatibleMachines:["W1-08","W1-10","W1-12"]},
    {code:"TK-92-021",spec:"2.3米 · 92# · 4穿",reedNo:92,width:2300,dent:92,drawing:"4穿",location:"钢筘库A区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:64,maxUseCount:320,compatibleMachines:["W1-08","W1-10","W1-12","W2-03"]},
    {code:"TK-86-011",spec:"2.3米 · 86# · 2穿",reedNo:86,width:2300,dent:86,drawing:"2穿",location:"织造一车间",workshop:"织造一车间",status:"idle",inspectionStatus:"合格",useCount:75,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W1-12"]},
    {code:"TK-86-025",spec:"2.5米 · 86# · 2穿",reedNo:86,width:2500,dent:86,drawing:"2穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:52,maxUseCount:300,lastInspection:"2026/07/22",compatibleMachines:["W2-09"]},
    {code:"TK-96-006",spec:"2.3米 · 96# · 4穿",reedNo:96,width:2300,dent:96,drawing:"4穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:110,maxUseCount:320,compatibleMachines:["W2-03","W2-07","W2-09"]},
    {code:"TK-88-039",spec:"2.3米 · 88# · 2穿",reedNo:88,width:2300,dent:88,drawing:"2穿",location:"钢筘库B区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:54,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W2-03","W2-07"]},
    {code:"TK-90-044",spec:"2.3米 · 90# · 2穿",reedNo:90,width:2300,dent:90,drawing:"2穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:142,maxUseCount:300,compatibleMachines:["W2-03","W2-07","W2-09"]},
    {code:"TK-82-017",spec:"2.3米 · 82# · 2穿",reedNo:82,width:2300,dent:82,drawing:"2穿",location:"钢筘库A区",workshop:"共享工装库",status:"inspection",inspectionStatus:"待检",useCount:268,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W1-12","W2-03"]},
    {code:"TK-96-012",spec:"2.3米 · 96# · 4穿",reedNo:96,width:2300,dent:96,drawing:"4穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:79,maxUseCount:320,compatibleMachines:["W2-03","W2-07","W2-09"]},
    {code:"TK-88-054",spec:"2.3米 · 88# · 2穿",reedNo:88,width:2300,dent:88,drawing:"2穿",location:"织造一车间",workshop:"织造一车间",status:"idle",inspectionStatus:"合格",useCount:187,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W1-12"]},
    {code:"TK-84-061",spec:"2.3米 · 84# · 2穿",reedNo:84,width:2300,dent:84,drawing:"2穿",location:"织造一车间",workshop:"织造一车间",status:"idle",inspectionStatus:"合格",useCount:38,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W1-12"]},
    {code:"TK-84-062",spec:"2.3米 · 84# · 2穿",reedNo:84,width:2300,dent:84,drawing:"2穿",location:"钢筘库A区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:51,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W1-12","W2-03"]},
    {code:"TK-90-071",spec:"2.3米 · 90# · 2穿",reedNo:90,width:2300,dent:90,drawing:"2穿",location:"钢筘库B区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:66,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W2-03","W2-07"]},
    {code:"TK-78-015",spec:"2.3米 · 78# · 2穿",reedNo:78,width:2300,dent:78,drawing:"2穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:88,maxUseCount:300,compatibleMachines:["W2-03","W2-07","W2-09"]},
    {code:"TK-80-027",spec:"2.3米 · 80# · 2穿",reedNo:80,width:2300,dent:80,drawing:"2穿",location:"钢筘库A区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:74,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W2-03","W2-07"]},
    {code:"TK-94-032",spec:"2.3米 · 94# · 4穿",reedNo:94,width:2300,dent:94,drawing:"4穿",location:"织造一车间",workshop:"织造一车间",status:"idle",inspectionStatus:"合格",useCount:42,maxUseCount:320,compatibleMachines:["W1-08","W1-10","W1-12"]},
    {code:"TK-100-008",spec:"2.5米 · 100# · 4穿",reedNo:100,width:2500,dent:100,drawing:"4穿",location:"织造二车间",workshop:"织造二车间",status:"idle",inspectionStatus:"合格",useCount:126,maxUseCount:320,compatibleMachines:["W2-09"]},
    {code:"TK-82-043",spec:"2.3米 · 82# · 2穿",reedNo:82,width:2300,dent:82,drawing:"2穿",location:"钢筘库B区",workshop:"共享工装库",status:"idle",inspectionStatus:"合格",useCount:58,maxUseCount:300,compatibleMachines:["W1-08","W1-10","W2-03","W2-07"]}
  ];
  function emit(type,detail){bus.dispatchEvent(new CustomEvent(type,{detail}));window.dispatchEvent(new CustomEvent(`xinlan:${type}`,{detail}))}
  function on(type,handler){bus.addEventListener(type,handler);return()=>bus.removeEventListener(type,handler)}
  function normalizeMachineId(id){const raw=String(id||"").trim();return machineAliases[raw]||raw}
  function normalizeOrderNo(value){
    const raw=String(value||"").trim();
    if(!raw||raw==="—")return raw||"—";
    if(/^XL\d+/.test(raw))return raw.replace(/^XL/,"MO");
    const batch=raw.match(/^PO(\d+)-(\d+)$/);if(batch)return `MO${batch[1]} / PC-${String(batch[2]).padStart(2,"0")}`;
    return raw;
  }
  function registerMachines(rows){
    (rows||[]).forEach(row=>{if(!row||!row.id)return;row.id=normalizeMachineId(row.id);row.workCenterId=row.workCenterId||(/^W/.test(row.id)?"WC-WEAVE":/^SD/.test(row.id)?"WC-ROPE-DYE":"WC-SHEET-DYE");row.calendarId=row.calendarId||`CAL-${row.id}`;const old=maps.machines.get(row.id);if(old&&old!==row)Object.assign(old,row);else maps.machines.set(row.id,row)});
    state.machines=[...maps.machines.values()];emit("master:machines",{rows:state.machines});return state.machines;
  }
  function getMachines(){return state.machines}
  function getMachine(id){return maps.machines.get(normalizeMachineId(id))||null}
  function setMachineStatus(id,patch={}){const machine=getMachine(id);if(!machine)return null;Object.assign(machine,patch);emit("machine:status",{machine,patch});return machine}
  function registerMaterials(rows){
    (rows||[]).forEach(row=>{if(!row||!row.code)return;(row.orders||[]).forEach(item=>{if(Array.isArray(item))item[0]=normalizeOrderNo(item[0])});const old=maps.materials.get(row.code);if(old&&old!==row)Object.assign(old,row);else maps.materials.set(row.code,row)});
    state.materials=[...maps.materials.values()];emit("master:materials",{rows:state.materials});return state.materials;
  }
  function registerTransits(rows){state.transits=rows||[];emit("master:transits",{rows:state.transits});return state.transits}
  function getMaterial(code){return maps.materials.get(code)||null}
  function getMaterialForOrder(order,product="",spec="",color=""){
    const normalized=normalizeOrderNo(order).split(" /")[0];let code=orderMaterialMap[normalized];
    if(!code){const text=`${product} ${spec} ${color}`;code=productRules.find(([rule])=>rule.test(text))?.[1]}
    return code?getMaterial(code):null;
  }
  function registerOrderMaterial(order,materialCode){
    const normalized=normalizeOrderNo(order).split(" /")[0];
    if(materialCode&&getMaterial(materialCode)){orderMaterialMap[normalized]=materialCode;return true}
    return false;
  }
  function materialAvailable(row){if(!row)return 0;return Math.max(0,Number(row.stock||0)-Number(row.frozen||0)-Number(row.bad||0)-Number(row.customer||0)+Number(row.leftover||0))}
  function registerPlanData(payload={}){
    if(payload.plans)state.plans=payload.plans;if(payload.chains)state.chains=payload.chains;if(payload.orders)state.orders=payload.orders;
    maps.orders.clear();state.orders.forEach(row=>row?.order&&maps.orders.set(normalizeOrderNo(row.order),row));emit("master:plan",{plans:state.plans,chains:state.chains,orders:state.orders});return payload;
  }
  function registerBeams(rows){
    (rows||[]).forEach(row=>{if(!row||!row.code)return;row.machine=normalizeMachineId(row.machine);row.order=normalizeOrderNo(row.order);row.type=String(row.type||"").trim();maps.beams.set(row.code,row)});state.beams=[...maps.beams.values()];emit("master:beams",{rows:state.beams});return state.beams
  }
  function getBeams(){return state.beams}
  function getBeam(code){return maps.beams.get(String(code||"").trim())||null}
  function reedSpecKey(value){
    const text=String(value||"").replaceAll(" ","");const no=text.match(/(\d+)#/)?.[1]||"";const width=text.match(/(\d+(?:\.\d+)?)米/)?.[1]||"";const drawing=text.match(/(\d+)穿/)?.[1]||"";return `${width}|${no}|${drawing}`;
  }
  function syncReedCurrent(row){
    // 钢筘台账保留规格库存单元；实时在机来自数采，正式排产的规格数量时窗预占由APS计划层统一计算。
    row.occupations=[];
    if(!["maintenance","inspection","scrapped"].includes(row.status))row.status="idle";
    Object.assign(row,{currentTask:"",currentOrder:"",currentBatch:"",machineId:"",occupiedStart:"",occupiedEnd:"",planVersion:""});
    return row;
  }
  function registerReeds(rows){
    (rows||[]).forEach((row,index)=>{
      if(!row)return;
      const code=row.code||`TK-AUTO-${String(index+1).padStart(3,"0")}`,
        max=Math.max(1,Number(row.maxUseCount||300)),
        used=Math.max(0,Number(row.useCount||0)),
        existing=maps.reeds.get(code),
        normalized={
          ...(existing||{}),...row,code,
          spec:String(row.spec||"").trim(),
          specKey:reedSpecKey(row.spec),
          location:row.location||existing?.location||"钢筘库A区",
          workshop:row.workshop||existing?.workshop||"共享工装库",
          status:row.status||existing?.status||"idle",
          inspectionStatus:row.inspectionStatus||existing?.inspectionStatus||"合格",
          useCount:used,maxUseCount:max,
          lifeRemaining:Math.max(0,Math.round((max-used)/max*100)),
          compatibleMachines:(row.compatibleMachines||existing?.compatibleMachines||[]).map(normalizeMachineId),
          occupations:[]
        };
      syncReedCurrent(normalized);
      maps.reeds.set(code,normalized);
    });
    state.reeds=[...maps.reeds.values()];
    emit("master:reeds",{rows:state.reeds});
    return state.reeds;
  }
  function getReeds(){return state.reeds}
  function getReed(code){return maps.reeds.get(String(code||"").trim())||null}
  function rangesOverlap(aStart,aEnd,bStart,bEnd){const as=normalizeDateTime(aStart),ae=normalizeDateTime(aEnd),bs=normalizeDateTime(bStart),be=normalizeDateTime(bEnd);if(!as||!ae||!bs||!be)return true;return as<be&&bs<ae;}
  function reedWindowAvailable(row){
    // 兼容接口：钢筘时窗容量由APS计划层按规格数量统一计算，此处只确认台账单元存在。
    return Boolean(row);
  }
  function findReeds(spec,options={}){
    const key=reedSpecKey(spec);
    return state.reeds
      .filter(row=>(!key||row.specKey===key))
      .sort((a,b)=>b.lifeRemaining-a.lifeRemaining||a.code.localeCompare(b.code));
  }
  function addReedFlow(row){const item={id:row.id||`RF-${Date.now()}-${Math.random().toString(16).slice(2,6)}`,at:row.at||new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-"),operator:row.operator||"admin",...row};state.reedFlows.unshift(item);state.reedFlows=state.reedFlows.slice(0,500);emit("master:reed-flow",{row:item,rows:state.reedFlows});return item;}
  function reserveReed(code,occupation={}){
    // 兼容旧调用：真正的钢筘预占由APS按“规格 + 数量 + 穿综/织造时窗 + 下机周转缓冲”记录。
    const row=getReed(code);if(!row)return null;
    addReedFlow({code:row.code,action:"APS时窗预占兼容记录",batch:occupation.batchNo||"",machineOrLocation:row.location,detail:`任务 ${occupation.taskId||"—"} 的钢筘容量由APS计划层按规格数量与时窗统一管理`});
    emit("master:reeds",{rows:state.reeds});return row;
  }
  function releaseReed(code,detail={}){return getReed(code)}
  function releaseReedByTask(){return []}
  function updateReed(code,patch={}){const row=getReed(code);if(!row)return null;const before={status:row.status,inspectionStatus:row.inspectionStatus,location:row.location};Object.assign(row,patch);row.lifeRemaining=Math.max(0,Math.round((Number(row.maxUseCount||300)-Number(row.useCount||0))/Math.max(1,Number(row.maxUseCount||300))*100));syncReedCurrent(row);addReedFlow({code:row.code,action:patch.flowAction||"台账更新",batch:"",machineOrLocation:row.location,detail:`${before.status}/${before.inspectionStatus}/${before.location} → ${row.status}/${row.inspectionStatus}/${row.location}`});emit("master:reeds",{rows:state.reeds});return row;}
  function registerFaults(rows){
    (rows||[]).forEach(row=>{if(!row||!row.id)return;row.device=normalizeMachineId(row.device);const machine=getMachine(row.device);if(machine){row.deviceName=machine.name;row.workshop=machine.workshop}maps.faults.set(row.id,row)});state.faults=[...maps.faults.values()];emit("master:faults",{rows:state.faults});return state.faults
  }
  function normalizeDateTime(value){return String(value||"").trim().replaceAll("/","-");}
  function registerCalendarExceptions(rows){
    (rows||[]).forEach((row,index)=>{
      if(!row)return;
      const id=row.id||`CAL-EX-${String(index+1).padStart(3,"0")}`;
      const machineId=normalizeMachineId(row.machineId||row.machine);
      const machine=getMachine(machineId);
      const normalized={...row,id,machineId,machine:machineId,machineName:machine?.name||row.machineName||machineId,workshop:machine?.workshop||row.workshop||"",start:normalizeDateTime(row.start),end:normalizeDateTime(row.end),active:row.active!==false};
      maps.calendarExceptions.set(id,normalized);
    });
    state.calendarExceptions=[...maps.calendarExceptions.values()];emit("master:calendar-exceptions",{rows:state.calendarExceptions});return state.calendarExceptions;
  }
  function upsertCalendarException(row){return registerCalendarExceptions([row]).find(item=>item.id===(row.id||item.id))||null;}
  function removeCalendarException(id){maps.calendarExceptions.delete(id);state.calendarExceptions=[...maps.calendarExceptions.values()];emit("master:calendar-exceptions",{rows:state.calendarExceptions});return true;}
  function registerFixedMappings(rows){
    (rows||[]).forEach((row,index)=>{
      if(!row)return;
      const id=row.id||`MAP-${String(index+1).padStart(3,"0")}`;
      const normalized={...row,id,product:String(row.product||"").trim(),spec:String(row.spec||"").trim(),dyeMachineId:normalizeMachineId(row.dyeMachineId||row.dyeMachine),weaveMachineId:normalizeMachineId(row.weaveMachineId||row.weaveMachine),active:row.active!==false,priority:Number(row.priority||90)};
      maps.fixedMappings.set(id,normalized);
    });
    state.fixedMappings=[...maps.fixedMappings.values()];emit("master:fixed-mappings",{rows:state.fixedMappings});return state.fixedMappings;
  }
  function upsertFixedMapping(row){registerFixedMappings([row]);return maps.fixedMappings.get(row.id)||state.fixedMappings.at(-1)||null;}
  function removeFixedMapping(id){maps.fixedMappings.delete(id);state.fixedMappings=[...maps.fixedMappings.values()];emit("master:fixed-mappings",{rows:state.fixedMappings});return true;}
  function getFixedMapping(plan){
    if(!plan)return null;
    const product=String(plan.product||"").trim(),spec=String(plan.spec||"").trim();
    return state.fixedMappings.filter(row=>row.active&&(!row.product||product===row.product||product.includes(row.product)||row.product.includes(product))&&(!row.spec||!spec||spec===row.spec)).sort((a,b)=>b.priority-a.priority)[0]||null;
  }
  function getMappedMachineId(plan){const mapping=getFixedMapping(plan);if(!mapping)return "";return plan.process==="织造"?mapping.weaveMachineId:mapping.dyeMachineId;}
  function registerProcessRoutes(rows){
    maps.processRoutes.clear();
    (rows||[]).forEach((row,index)=>{
      if(!row)return;
      const id=row.id||`ROUTE-${String(index+1).padStart(3,"0")}`;
      const normalized={...row,id,product:String(row.product||"").trim(),spec:String(row.spec||"").trim(),version:String(row.version||"V1.0"),active:row.active!==false,effectiveFrom:row.effectiveFrom||"2026-07-01",steps:(row.steps||[]).map((step,seq)=>({...step,seq:seq+1,process:String(step.process||"").trim(),standardHours:Number(step.standardHours||0),minTransferQty:Number(step.minTransferQty||0),maxBatchQty:Number(step.maxBatchQty||0),lossRate:Number(step.lossRate||0),waitAfterHours:Number(step.waitAfterHours||0)}))};
      maps.processRoutes.set(id,normalized);
    });
    state.processRoutes=[...maps.processRoutes.values()];emit("master:process-routes",{rows:state.processRoutes});return state.processRoutes;
  }
  function isProcessRouteValid(route){return !!(route&&String(route.id||"").trim()&&String(route.product||"").trim()&&String(route.version||"").trim()&&route.effectiveFrom&&Array.isArray(route.steps)&&route.steps.length&&route.steps.every(step=>String(step.process||"").trim()&&Number(step.standardHours||0)>0&&Number(step.minTransferQty||0)>0&&(!Number(step.maxBatchQty||0)||Number(step.minTransferQty||0)<=Number(step.maxBatchQty||0))));}
  function getProcessRoute(plan){
    if(!plan)return null;const product=String(plan.product||"").trim(),spec=String(plan.spec||"").trim();
    return state.processRoutes.filter(row=>row.active&&isProcessRouteValid(row)&&(!row.product||product===row.product||product.includes(row.product)||row.product.includes(product))&&(!row.spec||!spec||spec===row.spec)).sort((a,b)=>String(b.effectiveFrom).localeCompare(String(a.effectiveFrom))||String(b.version).localeCompare(String(a.version)))[0]||null;
  }
  function getProcessStep(plan){const route=getProcessRoute(plan);if(!route)return null;const process=String(plan?.process||"").trim();return route.steps.find(step=>step.process===process)||null;}
  function registerCapacityMatrix(rows){
    maps.capacityMatrix.clear();
    (rows||[]).forEach((row,index)=>{
      if(!row)return;const machineId=normalizeMachineId(row.machineId||row.machine),id=row.id||`CAP-${String(index+1).padStart(3,"0")}`;
      const normalized={...row,id,machineId,machine:machineId,product:String(row.product||"").trim(),process:String(row.process||"").trim(),standardCapacity:Number(row.standardCapacity||row.capacity||0),actualCapacity:Number(row.actualCapacity||row.standardCapacity||row.capacity||0),efficiency:Number(row.efficiency||100),minRunQty:Number(row.minRunQty||0),unit:row.unit||"米/日",source:row.source||"历史报工均值",active:row.active!==false,effectiveFrom:row.effectiveFrom||"2026-07-01"};
      maps.capacityMatrix.set(id,normalized);
    });
    state.capacityMatrix=[...maps.capacityMatrix.values()];
    state.machines.forEach(machine=>{machine.productCapacity=machine.productCapacity||{};state.capacityMatrix.filter(row=>row.active&&row.machineId===machine.id).forEach(row=>{machine.productCapacity[row.product]=Math.max(1,Math.round(row.actualCapacity*row.efficiency/100));});});
    emit("master:capacity-matrix",{rows:state.capacityMatrix});return state.capacityMatrix;
  }
  function upsertCapacityRow(row){const rows=state.capacityMatrix.filter(item=>item.id!==row.id);rows.push(row);registerCapacityMatrix(rows);return maps.capacityMatrix.get(row.id)||state.capacityMatrix.at(-1)||null;}
  function removeCapacityRow(id){registerCapacityMatrix(state.capacityMatrix.filter(item=>item.id!==id));return true;}
  function getCapacityForPlan(plan,machineOrId){
    const machine=typeof machineOrId==="string"?getMachine(machineOrId):machineOrId;if(!machine)return 0;
    const product=String(plan?.product||"").trim(),process=String(plan?.process||"").trim();
    const row=state.capacityMatrix.filter(item=>item.active&&item.machineId===machine.id&&(!item.process||item.process===process)&&(!item.product||item.product===product||product.includes(item.product)||item.product.includes(product))).sort((a,b)=>String(b.effectiveFrom).localeCompare(String(a.effectiveFrom)))[0];
    return row?Math.max(1,Math.round(row.actualCapacity*row.efficiency/100)):Number(machine.productCapacity?.[product]||machine.capacity||0);
  }
  function registerShiftTemplates(rows){
    maps.shiftTemplates.clear();(rows||[]).forEach((row,index)=>{if(!row)return;const id=row.id||`SHIFT-${String(index+1).padStart(2,"0")}`;const shifts=(row.shifts||[]).map((item,seq)=>({...item,seq:seq+1,name:item.name||`第${seq+1}班`,start:item.start||"08:00",end:item.end||"16:00",breakMinutes:Number(item.breakMinutes||0)}));const normalized={...row,id,name:row.name||id,shifts,active:row.active!==false};maps.shiftTemplates.set(id,normalized)});state.shiftTemplates=[...maps.shiftTemplates.values()];emit("master:shift-templates",{rows:state.shiftTemplates});return state.shiftTemplates;
  }
  function upsertShiftTemplate(row){const rows=state.shiftTemplates.filter(item=>item.id!==row.id);rows.push(row);registerShiftTemplates(rows);return maps.shiftTemplates.get(row.id)||state.shiftTemplates.at(-1)||null;}
  function removeShiftTemplate(id){registerShiftTemplates(state.shiftTemplates.filter(item=>item.id!==id));return true;}
  function registerResourceCalendars(rows){
    maps.resourceCalendars.clear();(rows||[]).forEach((row,index)=>{if(!row)return;const id=row.id||`RCAL-${String(index+1).padStart(3,"0")}`;const normalized={...row,id,scope:row.scope||"machine",resourceId:row.scope==="machine"?normalizeMachineId(row.resourceId):String(row.resourceId||""),shiftTemplateId:row.shiftTemplateId||"SHIFT-2A",inherit:row.inherit!==false,weekdays:Array.isArray(row.weekdays)?row.weekdays:[1,2,3,4,5,6],effectiveFrom:row.effectiveFrom||"2026-07-01",active:row.active!==false};maps.resourceCalendars.set(id,normalized)});state.resourceCalendars=[...maps.resourceCalendars.values()];emit("master:resource-calendars",{rows:state.resourceCalendars});return state.resourceCalendars;
  }
  function upsertResourceCalendar(row){const rows=state.resourceCalendars.filter(item=>item.id!==row.id);rows.push(row);registerResourceCalendars(rows);return maps.resourceCalendars.get(row.id)||state.resourceCalendars.at(-1)||null;}
  function removeResourceCalendar(id){registerResourceCalendars(state.resourceCalendars.filter(item=>item.id!==id));return true;}
  function shiftHours(template){
    if(!template)return 16;return Math.max(0,(template.shifts||[]).reduce((sum,item)=>{const [sh,sm]=String(item.start||"00:00").split(":").map(Number),[eh,em]=String(item.end||"00:00").split(":").map(Number);let mins=(eh*60+em)-(sh*60+sm);if(mins<=0)mins+=1440;return sum+Math.max(0,mins-Number(item.breakMinutes||0));},0)/60);
  }
  function getResourceCalendarForMachine(machineOrId){
    const machine=typeof machineOrId==="string"?getMachine(machineOrId):machineOrId;if(!machine)return null;
    const rows=state.resourceCalendars.filter(row=>row.active);
    return rows.find(row=>row.scope==="machine"&&row.resourceId===machine.id)||rows.find(row=>row.scope==="workshop"&&row.resourceId===machine.workshop)||rows.find(row=>row.scope==="workCenter"&&row.resourceId===machine.workCenterId)||rows.find(row=>row.scope==="factory")||null;
  }
  function getWorkingHours(machineOrId,dateValue){const cal=getResourceCalendarForMachine(machineOrId),template=maps.shiftTemplates.get(cal?.shiftTemplateId);return shiftHours(template);}
  function isMachineAvailableOn(machineOrId,dateValue){
    const machine=typeof machineOrId==="string"?getMachine(machineOrId):machineOrId;if(!machine)return false;const date=dateValue instanceof Date?dateValue:new Date(String(dateValue||"").replaceAll("/","-"));if(!Number.isFinite(date.getTime()))return false;
    const cal=getResourceCalendarForMachine(machine),day=date.getDay();if(cal&&Array.isArray(cal.weekdays)&&!cal.weekdays.includes(day))return false;
    const dayKey=`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,"0")}-${String(date.getDate()).padStart(2,"0")}`;
    return !state.calendarExceptions.some(row=>row.active!==false&&(row.machineId===machine.id||(!row.machineId&&row.workshop===machine.workshop))&&dayKey>=String(row.start||"").slice(0,10)&&dayKey<String(row.end||"").slice(0,10));
  }
  function calculateDurationDays(plan,machineOrId,qtyValue){
    const machine=typeof machineOrId==="string"?getMachine(machineOrId):machineOrId,qty=Math.max(0,Number(qtyValue??plan?.qty)||0),configuredCap=getCapacityForPlan(plan,machine)||Number(machine?.capacity||0),step=getProcessStep(plan),hours=Math.max(1,getWorkingHours(machine,new Date()));
    // 设备未维护产能时按"数量÷1"会把 1800 米算成 1800 天，整台设备被占满后
    // 误报"时间窗口不足"；此时改用后端方案已算好的工序时长（天）。
    if(!(configuredCap>0)){
      const backendDays=Math.ceil(Number(plan?.duration)||0);
      if(backendDays>0)return backendDays;
    }
    const baseCap=Math.max(1,configuredCap||1),cap=Math.max(1,baseCap*(hours/16));
    const runDays=qty/cap,setupDays=Number(step?.standardHours||0)/hours;return Math.max(1,Math.ceil(runDays+setupDays));
  }
  function getAffectedTasks(machineId){
    const id=normalizeMachineId(machineId),rows=state.plans.filter(plan=>plan&&(plan.machine===id||plan.suggestedMachine===id));
    return rows.map(plan=>[plan.id,`${plan.order||"—"} · ${plan.product||"生产任务"}`,plan.start?`原计划 ${String(plan.start).replaceAll("-","/")}`:"待联动排产",plan.start?"设备不可用，建议局部重排或切换兼容设备":"候选设备失效，重新生成候选池"]);
  }
  function validate(){
    const issues=[];
    state.plans.forEach(plan=>{if(plan.machine&&!getMachine(plan.machine))issues.push({level:"error",object:plan.id||plan.order,message:`机台 ${plan.machine} 未在设备台账中`});if(plan.suggestedMachine&&!getMachine(plan.suggestedMachine))issues.push({level:"error",object:plan.id||plan.order,message:`推荐机台 ${plan.suggestedMachine} 未在设备台账中`})});
    state.beams.forEach(beam=>{if(beam.machine&&beam.machine!=="—"&&!getMachine(beam.machine))issues.push({level:"error",object:beam.code,message:`绑定机台 ${beam.machine} 未在设备台账中`})});
    state.reeds.forEach(reed=>{if(!reed.spec)issues.push({level:"error",object:reed.code,message:"钢筘规格为空"})});
    state.faults.forEach(fault=>{if(fault.device&&!getMachine(fault.device))issues.push({level:"error",object:fault.id,message:`故障设备 ${fault.device} 未在设备台账中`})});
    state.calendarExceptions.forEach(item=>{if(item.machineId&&!getMachine(item.machineId))issues.push({level:"error",object:item.id,message:`停机设备 ${item.machineId} 未在设备台账中`});if(!item.start||!item.end)issues.push({level:"warn",object:item.id,message:"停机时段缺少开始或恢复时间"})});
    state.fixedMappings.forEach(item=>{if(item.dyeMachineId&&!getMachine(item.dyeMachineId))issues.push({level:"error",object:item.id,message:`固定染色设备 ${item.dyeMachineId} 未在设备台账中`});if(item.weaveMachineId&&!getMachine(item.weaveMachineId))issues.push({level:"error",object:item.id,message:`固定织造设备 ${item.weaveMachineId} 未在设备台账中`})});
    state.processRoutes.forEach(route=>{if(!route.product)issues.push({level:"error",object:route.id,message:"工艺路线未指定产品"});if(!route.version)issues.push({level:"error",object:route.id,message:"工艺路线缺少版本"});if(!route.effectiveFrom)issues.push({level:"error",object:route.id,message:"工艺路线缺少生效日期"});if(!route.steps?.length)issues.push({level:"error",object:route.id,message:"工艺路线没有工序"});route.steps?.forEach(step=>{if(!step.process)issues.push({level:"error",object:route.id,message:"工序名称为空"});if(Number(step.standardHours||0)<=0)issues.push({level:"error",object:route.id,message:`${step.process||"工序"}标准周期未维护`});if(Number(step.minTransferQty||0)<=0)issues.push({level:"error",object:route.id,message:`${step.process||"工序"}最小流转量未维护`});if(step.maxBatchQty&&step.minTransferQty>step.maxBatchQty)issues.push({level:"error",object:route.id,message:`${step.process}最小流转量大于最大批量`})})});
    state.capacityMatrix.forEach(row=>{if(!getMachine(row.machineId))issues.push({level:"error",object:row.id,message:`产能矩阵设备 ${row.machineId} 未在设备台账中`});if(row.actualCapacity<=0)issues.push({level:"error",object:row.id,message:"实际产能必须大于0"})});
    state.resourceCalendars.forEach(row=>{if(!maps.shiftTemplates.has(row.shiftTemplateId))issues.push({level:"error",object:row.id,message:`班次模板 ${row.shiftTemplateId} 不存在`});if(row.scope==="machine"&&!getMachine(row.resourceId))issues.push({level:"error",object:row.id,message:`日历设备 ${row.resourceId} 不存在`})});
    const activeOrders=new Set([...state.plans.map(x=>x.order),...state.chains.map(x=>x.order),...state.orders.map(x=>x.order)].filter(Boolean).map(normalizeOrderNo));
    activeOrders.forEach(order=>{const source=maps.orders.get(order)||state.chains.find(x=>normalizeOrderNo(x.order)===order)||state.plans.find(x=>normalizeOrderNo(x.order)===order);if(!getMaterialForOrder(order,source?.product,source?.spec,source?.color))issues.push({level:"warn",object:order,message:"未建立订单与主纱物料的供应挂接"})});
    return {checkedAt:new Date().toLocaleString("zh-CN",{hour12:false}),summary:{machines:state.machines.length,materials:state.materials.length,orders:activeOrders.size,plans:state.plans.length,chains:state.chains.length,beams:state.beams.length,reeds:state.reeds.length,faults:state.faults.length,transits:state.transits.length,calendarExceptions:state.calendarExceptions.length,fixedMappings:state.fixedMappings.length,processRoutes:state.processRoutes.length,capacityMatrix:state.capacityMatrix.length,shiftTemplates:state.shiftTemplates.length,resourceCalendars:state.resourceCalendars.length},issues,passed:!issues.some(x=>x.level==="error")};
  }
  registerReeds(defaultReeds);
  window.XinlanMasterData={state,on,emit,normalizeMachineId,normalizeOrderNo,registerMachines,getMachines,getMachine,setMachineStatus,registerMaterials,registerTransits,getMaterial,getMaterialForOrder,registerOrderMaterial,materialAvailable,registerPlanData,registerBeams,getBeams,getBeam,registerReeds,getReeds,getReed,findReeds,reedWindowAvailable,reserveReed,releaseReed,releaseReedByTask,updateReed,addReedFlow,registerFaults,registerCalendarExceptions,upsertCalendarException,removeCalendarException,registerFixedMappings,upsertFixedMapping,removeFixedMapping,getFixedMapping,getMappedMachineId,registerProcessRoutes,isProcessRouteValid,getProcessRoute,getProcessStep,registerCapacityMatrix,upsertCapacityRow,removeCapacityRow,getCapacityForPlan,registerShiftTemplates,upsertShiftTemplate,removeShiftTemplate,registerResourceCalendars,upsertResourceCalendar,removeResourceCalendar,getResourceCalendarForMachine,getWorkingHours,isMachineAvailableOn,calculateDurationDays,getAffectedTasks,validate};
})();
