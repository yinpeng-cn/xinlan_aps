(function(){
  "use strict";
  const host=window.XinlanModuleRegistry?.getHost("system-settings"),root=host?.shadowRoot,md=window.XinlanMasterData;
  if(!root||!md)return;
  const $=(s,p=root)=>p.querySelector(s), $$=(s,p=root)=>[...p.querySelectorAll(s)];
  const STORAGE_KEY="xinlan-p0-foundation-v1";
  const clone=value=>JSON.parse(JSON.stringify(value));
  const escapeHtml=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
  const today=()=>new Date().toISOString().slice(0,10);
  const defaults={
    processRoutes:[
      {id:"ROUTE-001",version:"V2.1",product:"高密斜纹布",spec:"C32×C32 / 128×60",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"片染",standardHours:6,minTransferQty:5000,maxBatchQty:6200,lossRate:3,waitAfterHours:8},
        {process:"织造",standardHours:4,minTransferQty:1200,maxBatchQty:6200,lossRate:1.5,waitAfterHours:0}
      ]},
      {id:"ROUTE-002",version:"V1.4",product:"工装斜纹布",spec:"C32×C32 / 128×60",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"束染",standardHours:7,minTransferQty:5000,maxBatchQty:6200,lossRate:3.2,waitAfterHours:10},
        {process:"织造",standardHours:4,minTransferQty:1200,maxBatchQty:6200,lossRate:1.6,waitAfterHours:0}
      ]},
      {id:"ROUTE-003",version:"V1.8",product:"家纺平纹布",spec:"C32×C32 / 128×60",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"片染",standardHours:6,minTransferQty:4800,maxBatchQty:7200,lossRate:2.8,waitAfterHours:8},
        {process:"织造",standardHours:5,minTransferQty:1400,maxBatchQty:7200,lossRate:1.4,waitAfterHours:0}
      ]},
      {id:"ROUTE-004",version:"V1.3",product:"轻薄面料",spec:"C40×C40 / 133×72",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"束染",standardHours:5,minTransferQty:4200,maxBatchQty:6200,lossRate:2.5,waitAfterHours:6},
        {process:"织造",standardHours:3,minTransferQty:1000,maxBatchQty:6200,lossRate:1.2,waitAfterHours:0}
      ]},
      {id:"ROUTE-005",version:"V1.1",product:"高密弹力斜纹布",spec:"C32×C32 / 128×60",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"片染",standardHours:7,minTransferQty:5000,maxBatchQty:6200,lossRate:3.5,waitAfterHours:12},
        {process:"织造",standardHours:5,minTransferQty:1200,maxBatchQty:6200,lossRate:1.8,waitAfterHours:0}
      ]},
      {id:"ROUTE-006",version:"V1.0",product:"再生棉工装布",spec:"C21×C21 / 108×58",effectiveFrom:"2026-07-01",active:true,steps:[
        {process:"片染",standardHours:7,minTransferQty:4500,maxBatchQty:5400,lossRate:4,waitAfterHours:10},
        {process:"织造",standardHours:5,minTransferQty:1000,maxBatchQty:5400,lossRate:2,waitAfterHours:0}
      ]}
    ],
    capacityMatrix:[
      ["高密斜纹布","片染","PD1-01",24000,22800,95,5000],["高密斜纹布","片染","PD1-02",22000,21600,98,5000],
      ["高密斜纹布","织造","W1-08",9000,8850,96,1200],["高密斜纹布","织造","W1-10",8800,8500,95,1200],["高密斜纹布","织造","W2-07",9200,9000,96,1200],
      ["工装斜纹布","束染","SD-01",30000,28600,95,5000],["工装斜纹布","束染","SD-02",28000,27400,98,5000],
      ["工装斜纹布","织造","W2-03",8500,8280,96,1200],["工装斜纹布","织造","W1-08",9000,8460,94,1200],
      ["家纺平纹布","片染","PD2-01",26000,25200,97,4800],["家纺平纹布","片染","PD1-02",22000,20900,95,4800],
      ["家纺平纹布","织造","W1-08",9000,8720,96,1400],["家纺平纹布","织造","W1-10",8800,8400,95,1400],
      ["轻薄面料","束染","SD-02",28000,27800,99,4200],["轻薄面料","束染","SD-01",30000,27600,92,4200],
      ["轻薄面料","织造","W2-03",8500,8420,98,1000],["轻薄面料","织造","W2-05",8200,7900,94,1000],
      ["高密弹力斜纹布","片染","PD1-02",22000,21000,96,5000],["高密弹力斜纹布","片染","PD2-01",26000,23800,94,5000],
      ["高密弹力斜纹布","织造","W1-08",9000,8600,95,1200],["高密弹力斜纹布","织造","W1-10",8800,8420,96,1200],["高密弹力斜纹布","织造","W2-07",9200,8840,96,1200],
      ["再生棉工装布","片染","PD1-01",24000,21800,94,4500],["再生棉工装布","片染","PD1-02",22000,20500,95,4500],
      ["再生棉工装布","织造","W2-03",8500,8000,94,1000],["再生棉工装布","织造","W1-08",9000,8200,93,1000]
    ].map((row,index)=>({id:`CAP-${String(index+1).padStart(3,"0")}`,product:row[0],process:row[1],machineId:row[2],standardCapacity:row[3],actualCapacity:row[4],efficiency:row[5],minRunQty:row[6],unit:"米/日",source:"临时演示；正式值读取 xinlan_product_resource_mapping / xinlan_machine.batch_capacity",effectiveFrom:"2026-07-01",active:true})),
    shiftTemplates:[
      {id:"SHIFT-1A",name:"常白班（8小时）",active:true,shifts:[{name:"白班",start:"08:00",end:"17:00",breakMinutes:60}]},
      {id:"SHIFT-2A",name:"两班制（16小时）",active:true,shifts:[{name:"早班",start:"08:00",end:"16:00",breakMinutes:0},{name:"晚班",start:"16:00",end:"00:00",breakMinutes:0}]},
      {id:"SHIFT-3A",name:"三班连续（24小时）",active:true,shifts:[{name:"早班",start:"08:00",end:"16:00",breakMinutes:0},{name:"中班",start:"16:00",end:"00:00",breakMinutes:0},{name:"夜班",start:"00:00",end:"08:00",breakMinutes:0}]}
    ],
    resourceCalendars:[
      {id:"RCAL-001",scope:"factory",resourceId:"XL-FACTORY",resourceName:"鑫兰工厂",shiftTemplateId:"SHIFT-2A",weekdays:[1,2,3,4,5,6],inherit:false,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-002",scope:"workshop",resourceId:"片染一车间",resourceName:"片染一车间",shiftTemplateId:"SHIFT-3A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-003",scope:"workshop",resourceId:"片染二车间",resourceName:"片染二车间",shiftTemplateId:"SHIFT-3A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-004",scope:"workshop",resourceId:"束染车间",resourceName:"束染车间",shiftTemplateId:"SHIFT-3A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-005",scope:"workshop",resourceId:"织造一车间",resourceName:"织造一车间",shiftTemplateId:"SHIFT-2A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-006",scope:"workshop",resourceId:"织造二车间",resourceName:"织造二车间",shiftTemplateId:"SHIFT-2A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:"2026-07-01",active:true},
      {id:"RCAL-007",scope:"machine",resourceId:"W2-05",resourceName:"织机 2-05",shiftTemplateId:"SHIFT-1A",weekdays:[1,2,3,4,5,6],inherit:false,effectiveFrom:"2026-07-01",active:true}
    ]
  };
  function load(){
    let data=null;try{data=JSON.parse(localStorage.getItem(STORAGE_KEY)||"null")}catch(_){ }
    data=data||clone(defaults);
    if(!md.state.processRoutes.length)md.registerProcessRoutes(data.processRoutes||defaults.processRoutes);
    if(!md.state.capacityMatrix.length)md.registerCapacityMatrix(data.capacityMatrix||defaults.capacityMatrix);
    if(!md.state.shiftTemplates.length)md.registerShiftTemplates(data.shiftTemplates||defaults.shiftTemplates);
    if(!md.state.resourceCalendars.length)md.registerResourceCalendars(data.resourceCalendars||defaults.resourceCalendars);
    persist();
  }
  function persist(){try{localStorage.setItem(STORAGE_KEY,JSON.stringify({processRoutes:md.state.processRoutes,capacityMatrix:md.state.capacityMatrix,shiftTemplates:md.state.shiftTemplates,resourceCalendars:md.state.resourceCalendars,savedAt:new Date().toISOString()}));}catch(_){}}
  function toast(text,type="success"){
    const t=$("#toast"),msg=$("#toastText"),icon=$("#toastIcon");if(!t)return;
    msg.textContent=text;icon.textContent=type==="success"?"✓":"!";t.className=`toast show ${type}`;clearTimeout(toast.timer);toast.timer=setTimeout(()=>t.className="toast",2400);
  }
  function markChanged(reason){persist();window.dispatchEvent(new CustomEvent("xinlan:p0-master-changed",{detail:{reason,at:new Date().toISOString()}}));toast(`${reason}已保存，将在下一次排产计算中生效`);renderAll();}
  function workingHours(template){
    return (template.shifts||[]).reduce((sum,item)=>{const [sh,sm]=item.start.split(":").map(Number),[eh,em]=item.end.split(":").map(Number);let mins=eh*60+em-sh*60-sm;if(mins<=0)mins+=1440;return sum+Math.max(0,mins-Number(item.breakMinutes||0));},0)/60;
  }
  function processIssues(){
    const issues=[];md.state.processRoutes.forEach(route=>{if(!route.product)issues.push(`${route.id}未指定产品`);if(!route.steps?.length)issues.push(`${route.id}没有工序`);route.steps?.forEach(step=>{if(!step.process)issues.push(`${route.id}存在未命名工序`);if(step.minTransferQty<=0)issues.push(`${route.id}/${step.process}未维护最小流转量`);if(step.maxBatchQty&&step.minTransferQty>step.maxBatchQty)issues.push(`${route.id}/${step.process}最小流转量大于最大批量`);});});return issues;
  }
  function capacityIssues(){
    const issues=[];md.state.capacityMatrix.forEach(row=>{if(!md.getMachine(row.machineId))issues.push(`${row.id}设备${row.machineId}不存在`);if(row.actualCapacity<=0)issues.push(`${row.id}实际产能无效`);if(row.efficiency<=0||row.efficiency>120)issues.push(`${row.id}效率系数超出合理范围`);});
    const routePairs=new Set(md.state.processRoutes.flatMap(route=>route.steps.map(step=>`${route.product}@@${step.process}`)));routePairs.forEach(pair=>{if(!md.state.capacityMatrix.some(row=>row.active&&`${row.product}@@${row.process}`===pair))issues.push(`${pair.replace("@@","/")}没有产能记录`);});return issues;
  }
  function calendarIssues(){
    const issues=[];md.state.resourceCalendars.forEach(row=>{if(!md.state.shiftTemplates.some(t=>t.id===row.shiftTemplateId))issues.push(`${row.id}引用不存在的班次模板`);if(row.scope==="machine"&&!md.getMachine(row.resourceId))issues.push(`${row.id}设备${row.resourceId}不存在`);});return issues;
  }
  function renderCapacity(){
    const rows=md.state.capacityMatrix,avg=rows.length?Math.round(rows.reduce((n,x)=>n+x.efficiency,0)/rows.length):0;
    $("#capacityMatrixBadge").textContent=rows.length;$("#p0CapacityRows").textContent=rows.length;$("#p0CapacityMachines").textContent=new Set(rows.map(x=>x.machineId)).size;$("#p0CapacityProducts").textContent=new Set(rows.map(x=>x.product)).size;$("#p0CapacityEfficiency").textContent=`${avg}%`;
    $("#p0CapacityBody").innerHTML=rows.map(row=>{const machine=md.getMachine(row.machineId),effective=Math.round(row.actualCapacity*row.efficiency/100);return `<tr><td><b>${escapeHtml(row.product)}</b></td><td>${escapeHtml(row.process)}</td><td><span class="p0-code">${escapeHtml(row.machineId)}</span><div class="p0-sub">${escapeHtml(machine?.name||"设备缺失")}</div></td><td>${row.standardCapacity.toLocaleString()} ${escapeHtml(row.unit)}</td><td>${row.actualCapacity.toLocaleString()} ${escapeHtml(row.unit)}</td><td>${row.efficiency}%</td><td><b>${effective.toLocaleString()}</b> ${escapeHtml(row.unit)}</td><td>${row.minRunQty.toLocaleString()}米</td><td>${escapeHtml(row.source)}</td><td><span class="p0-action" data-capacity-edit="${row.id}">编辑</span><span class="p0-action danger" data-capacity-delete="${row.id}">删除</span></td></tr>`}).join("")||'<tr><td colspan="10" class="empty-cell">暂无产能记录</td></tr>';
  }
  function renderCalendar(){
    const scopeName={factory:"工厂",workshop:"车间",workCenter:"工作中心",machine:"设备"},weekName=["日","一","二","三","四","五","六"];
    $("#p0ShiftBody").innerHTML=md.state.shiftTemplates.map(row=>`<tr><td><span class="p0-code">${escapeHtml(row.id)}</span><div class="p0-sub">${escapeHtml(row.name)}</div></td><td>${row.shifts.length}班</td><td>${workingHours(row)}小时/日</td><td>${row.shifts.map(s=>`${escapeHtml(s.name)} ${s.start}-${s.end}`).join("<br>")}</td><td><span class="p0-status ${row.active?'on':'off'}">${row.active?'启用':'停用'}</span></td><td><span class="p0-action" data-shift-edit="${row.id}">编辑</span><span class="p0-action danger" data-shift-delete="${row.id}">删除</span></td></tr>`).join("");
    $("#p0CalendarBody").innerHTML=md.state.resourceCalendars.map(row=>{const shift=md.state.shiftTemplates.find(x=>x.id===row.shiftTemplateId);return `<tr><td>${scopeName[row.scope]||row.scope}</td><td><span class="p0-code">${escapeHtml(row.resourceName||row.resourceId)}</span><div class="p0-sub">${escapeHtml(row.resourceId)}</div></td><td>${escapeHtml(shift?.name||row.shiftTemplateId)}</td><td>${row.weekdays.map(x=>`周${weekName[x]}`).join("、")}</td><td>${escapeHtml(row.effectiveFrom)}</td><td>${row.inherit?'继承上级例外':'独立日历'}</td><td><span class="p0-action" data-calendar-edit="${row.id}">编辑</span><span class="p0-action danger" data-calendar-delete="${row.id}">删除</span></td></tr>`}).join("");
  }
  function ensureSourceBadges(){
    const capacityPanel=$("#panel-capacity .panel-heading"), calendarPanel=$("#panel-shiftcalendar .panel-heading");
    if(capacityPanel&&!$(".p0-capacity-source",capacityPanel)){
      const badge=document.createElement("span");
      badge.className="master-source-badge p0-capacity-source";
      badge.textContent="正式字段：product_resource_mapping.max_batch_qty / machine.batch_capacity；当前无独立产能接口时保留临时演示值";
      capacityPanel.appendChild(badge);
    }
    if(calendarPanel&&!$(".p0-calendar-source",calendarPanel)){
      const badge=document.createElement("span");
      badge.className="master-source-badge p0-calendar-source";
      badge.textContent="正式字段：resource_calendar.resource_type / calendar_type / start_at / end_at / shift_name";
      calendarPanel.appendChild(badge);
    }
  }
  function renderAll(){renderCapacity();renderCalendar();ensureSourceBadges();}
  function ensureModal(){
    if($("#p0ModalMask"))return;
    const box=document.createElement("div");box.className="p0-modal-mask";box.id="p0ModalMask";box.innerHTML='<div class="p0-modal"><div class="p0-modal-head"><span id="p0ModalTitle"></span><button class="p0-modal-close" id="p0ModalClose">×</button></div><div class="p0-modal-body" id="p0ModalBody"></div><div class="p0-modal-foot"><button class="btn" id="p0ModalCancel">取消</button><button class="btn primary" id="p0ModalSave">保存</button></div></div>';root.appendChild(box);$("#p0ModalClose").onclick=$("#p0ModalCancel").onclick=()=>box.classList.remove("open");
  }
  let modalSave=null;
  function openModal(title,html,onSave){ensureModal();$("#p0ModalTitle").textContent=title;$("#p0ModalBody").innerHTML=html;modalSave=onSave;$("#p0ModalMask").classList.add("open");$("#p0ModalSave").onclick=()=>{try{if(modalSave?.()!==false)$("#p0ModalMask").classList.remove("open")}catch(err){toast(err.message||"保存失败","error")}};}
  function nextId(prefix,rows){return `${prefix}-${String(Math.max(0,...rows.map(row=>Number(String(row.id).match(/(\d+)$/)?.[1]||0)))+1).padStart(3,"0")}`;}
  function capacityForm(row){
    row=row||{id:nextId("CAP",md.state.capacityMatrix),product:"",process:"织造",machineId:"W1-08",standardCapacity:9000,actualCapacity:8800,efficiency:95,minRunQty:1200,unit:"米/日",source:"临时演示；正式值读取 xinlan_product_resource_mapping / xinlan_machine.batch_capacity",effectiveFrom:today(),active:true};
    const machines=md.getMachines().map(m=>`<option value="${m.id}" ${m.id===row.machineId?'selected':''}>${escapeHtml(m.id)} · ${escapeHtml(m.name)}</option>`).join("");
    openModal("维护产品×设备产能",`<div class="p0-form-grid"><div class="p0-form-label">记录编号</div><div class="p0-form-control"><input id="p0CapId" value="${row.id}" readonly></div><div class="p0-form-label">生效日期</div><div class="p0-form-control"><input id="p0CapEffective" type="date" value="${row.effectiveFrom}"></div><div class="p0-form-label">产品</div><div class="p0-form-control"><input id="p0CapProduct" value="${escapeHtml(row.product)}"></div><div class="p0-form-label">工序</div><div class="p0-form-control"><select id="p0CapProcess"><option ${row.process==='片染'?'selected':''}>片染</option><option ${row.process==='束染'?'selected':''}>束染</option><option ${row.process==='织造'?'selected':''}>织造</option></select></div><div class="p0-form-label">设备</div><div class="p0-form-control full"><select id="p0CapMachine">${machines}</select></div><div class="p0-form-label">标准产能</div><div class="p0-form-control"><input id="p0CapStandard" type="number" min="1" value="${row.standardCapacity}"></div><div class="p0-form-label">实际产能</div><div class="p0-form-control"><input id="p0CapActual" type="number" min="1" value="${row.actualCapacity}"></div><div class="p0-form-label">效率系数</div><div class="p0-form-control"><input id="p0CapEfficiency" type="number" min="1" max="120" value="${row.efficiency}"></div><div class="p0-form-label">最小连续量</div><div class="p0-form-control"><input id="p0CapMin" type="number" min="0" value="${row.minRunQty}"></div><div class="p0-form-label">数据来源</div><div class="p0-form-control full"><input id="p0CapSource" value="${escapeHtml(row.source)}"></div></div>`,()=>{
      const next={id:$("#p0CapId").value,product:$("#p0CapProduct").value.trim(),process:$("#p0CapProcess").value,machineId:$("#p0CapMachine").value,standardCapacity:Number($("#p0CapStandard").value),actualCapacity:Number($("#p0CapActual").value),efficiency:Number($("#p0CapEfficiency").value),minRunQty:Number($("#p0CapMin").value),unit:"米/日",source:$("#p0CapSource").value.trim(),effectiveFrom:$("#p0CapEffective").value,active:true};if(!next.product)throw new Error("请填写产品");if(next.actualCapacity<=0)throw new Error("实际产能必须大于0");md.upsertCapacityRow(next);markChanged("产能矩阵");
    });
  }
  function shiftForm(row){
    row=row||{id:`SHIFT-${String(md.state.shiftTemplates.length+1).padStart(2,"0")}`,name:"新班次模板",active:true,shifts:[{name:"白班",start:"08:00",end:"16:00",breakMinutes:0}]};
    const lines=row.shifts.map(s=>`<div class="p0-shift-line" data-shift-line><input data-f="name" value="${escapeHtml(s.name)}"><input data-f="start" type="time" value="${s.start}"><input data-f="end" type="time" value="${s.end}"><input data-f="breakMinutes" type="number" min="0" max="240" value="${s.breakMinutes}"><button type="button" class="p0-shift-remove">×</button></div>`).join("");
    openModal("维护班次模板",`<div class="p0-form-grid"><div class="p0-form-label">模板编号</div><div class="p0-form-control"><input id="p0ShiftId" value="${row.id}" readonly></div><div class="p0-form-label">模板名称</div><div class="p0-form-control"><input id="p0ShiftName" value="${escapeHtml(row.name)}"></div><div class="p0-form-label">状态</div><div class="p0-form-control"><select id="p0ShiftActive"><option value="1" ${row.active?'selected':''}>启用</option><option value="0" ${!row.active?'selected':''}>停用</option></select></div><div></div><div></div><div class="p0-shift-lines"><div class="p0-inline-note" style="margin-bottom:8px">班次名称 / 开始 / 结束 / 休息分钟</div><div id="p0ShiftLines">${lines}</div><button type="button" class="btn small" id="p0AppendShift">＋ 增加班次</button></div></div>`,()=>{const shifts=$$('[data-shift-line]',$("#p0ModalBody")).map(r=>({name:$('[data-f="name"]',r).value.trim(),start:$('[data-f="start"]',r).value,end:$('[data-f="end"]',r).value,breakMinutes:Number($('[data-f="breakMinutes"]',r).value)}));if(!shifts.length)throw new Error("至少维护一个班次");md.upsertShiftTemplate({id:$("#p0ShiftId").value,name:$("#p0ShiftName").value.trim(),active:$("#p0ShiftActive").value==="1",shifts});markChanged("班次模板");});
    $("#p0AppendShift").onclick=()=>{const line=document.createElement("div");line.className="p0-shift-line";line.dataset.shiftLine="";line.innerHTML='<input data-f="name" value="新增班"><input data-f="start" type="time" value="08:00"><input data-f="end" type="time" value="16:00"><input data-f="breakMinutes" type="number" min="0" max="240" value="0"><button type="button" class="p0-shift-remove">×</button>';$("#p0ShiftLines").appendChild(line);};
    $("#p0ModalBody").onclick=e=>{if(e.target.classList.contains("p0-shift-remove"))e.target.closest('[data-shift-line]').remove();};
  }
  function calendarForm(row){
    row=row||{id:nextId("RCAL",md.state.resourceCalendars),scope:"machine",resourceId:"W1-08",resourceName:"织机 1-08",shiftTemplateId:"SHIFT-2A",weekdays:[1,2,3,4,5,6],inherit:true,effectiveFrom:today(),active:true};
    const scopeOptions=[["factory","工厂"],["workshop","车间"],["workCenter","工作中心"],["machine","设备"]].map(x=>`<option value="${x[0]}" ${row.scope===x[0]?'selected':''}>${x[1]}</option>`).join("");const shifts=md.state.shiftTemplates.map(x=>`<option value="${x.id}" ${x.id===row.shiftTemplateId?'selected':''}>${escapeHtml(x.name)}</option>`).join("");const weekdays=[0,1,2,3,4,5,6].map((d,i)=>`<label><input type="checkbox" data-weekday="${d}" ${row.weekdays.includes(d)?'checked':''}>周${'日一二三四五六'[i]}</label>`).join("");
    openModal("维护资源日历",`<div class="p0-form-grid"><div class="p0-form-label">日历编号</div><div class="p0-form-control"><input id="p0CalId" value="${row.id}" readonly></div><div class="p0-form-label">生效日期</div><div class="p0-form-control"><input id="p0CalEffective" type="date" value="${row.effectiveFrom}"></div><div class="p0-form-label">日历层级</div><div class="p0-form-control"><select id="p0CalScope">${scopeOptions}</select></div><div class="p0-form-label">班次模板</div><div class="p0-form-control"><select id="p0CalShift">${shifts}</select></div><div class="p0-form-label">资源编码</div><div class="p0-form-control"><input id="p0CalResourceId" value="${escapeHtml(row.resourceId)}"></div><div class="p0-form-label">资源名称</div><div class="p0-form-control"><input id="p0CalResourceName" value="${escapeHtml(row.resourceName||row.resourceId)}"></div><div class="p0-form-label">生产日</div><div class="p0-form-control full"><div class="p0-weekdays">${weekdays}</div></div><div class="p0-form-label">继承规则</div><div class="p0-form-control"><select id="p0CalInherit"><option value="1" ${row.inherit?'selected':''}>继承上级例外</option><option value="0" ${!row.inherit?'selected':''}>独立日历</option></select></div><div class="p0-form-label">状态</div><div class="p0-form-control"><select id="p0CalActive"><option value="1" ${row.active?'selected':''}>启用</option><option value="0" ${!row.active?'selected':''}>停用</option></select></div></div>`,()=>{const next={id:$("#p0CalId").value,scope:$("#p0CalScope").value,resourceId:$("#p0CalResourceId").value.trim(),resourceName:$("#p0CalResourceName").value.trim(),shiftTemplateId:$("#p0CalShift").value,weekdays:$$('[data-weekday]',$("#p0ModalBody")).filter(x=>x.checked).map(x=>Number(x.dataset.weekday)),inherit:$("#p0CalInherit").value==="1",effectiveFrom:$("#p0CalEffective").value,active:$("#p0CalActive").value==="1"};if(!next.resourceId)throw new Error("请填写资源编码");if(!next.weekdays.length)throw new Error("至少选择一个生产日");md.upsertResourceCalendar(next);markChanged("资源日历");});
  }
  function showCheck(id,issues,okText){const node=$(id);node.className=`p0-check-result show ${issues.length?'error':''}`;node.innerHTML=issues.length?`<b>发现 ${issues.length} 项问题：</b><br>${issues.map(escapeHtml).join("<br>")}`:`<b>检查通过：</b>${escapeHtml(okText)}`;}
  function bind(){
    $("#p0AddCapacity").onclick=()=>capacityForm(null);$("#p0CapacityCheck").onclick=()=>showCheck("#p0CapacityCheckResult",capacityIssues(),`当前${md.state.capacityMatrix.length}条产能记录已覆盖生效工艺。`);
    $("#p0AddShift").onclick=()=>shiftForm(null);$("#p0AddCalendar").onclick=()=>calendarForm(null);$("#p0SyncCalendar").onclick=()=>{showCheck("#p0CalendarCheck",calendarIssues(),"班次模板、资源继承和设备例外已同步至排产时窗计算。 ");window.dispatchEvent(new CustomEvent("xinlan:calendar-synced",{detail:{shiftTemplates:md.state.shiftTemplates.length,resourceCalendars:md.state.resourceCalendars.length}}));toast("统一资源日历已同步至排产引擎");};
    root.addEventListener("click",e=>{
      const editCap=e.target.closest('[data-capacity-edit]'),deleteCap=e.target.closest('[data-capacity-delete]'),editShift=e.target.closest('[data-shift-edit]'),deleteShift=e.target.closest('[data-shift-delete]'),editCal=e.target.closest('[data-calendar-edit]'),deleteCal=e.target.closest('[data-calendar-delete]');
      if(editCap)capacityForm(md.state.capacityMatrix.find(x=>x.id===editCap.dataset.capacityEdit));
      if(deleteCap&&confirm(`确认删除产能记录 ${deleteCap.dataset.capacityDelete}？`)){md.removeCapacityRow(deleteCap.dataset.capacityDelete);markChanged("产能矩阵");}
      if(editShift)shiftForm(md.state.shiftTemplates.find(x=>x.id===editShift.dataset.shiftEdit));
      if(deleteShift&&confirm(`确认删除班次模板 ${deleteShift.dataset.shiftDelete}？`)){if(md.state.resourceCalendars.some(x=>x.shiftTemplateId===deleteShift.dataset.shiftDelete)){toast("该班次模板仍被资源日历引用，不能删除","error");}else{md.removeShiftTemplate(deleteShift.dataset.shiftDelete);markChanged("班次模板");}}
      if(editCal)calendarForm(md.state.resourceCalendars.find(x=>x.id===editCal.dataset.calendarEdit));
      if(deleteCal&&confirm(`确认删除资源日历 ${deleteCal.dataset.calendarDelete}？`)){md.removeResourceCalendar(deleteCal.dataset.calendarDelete);markChanged("资源日历");}
    });
    $("#saveBtn")?.addEventListener("click",()=>persist(),true);
  }
  load();renderAll();bind();
  window.XinlanP0Foundation={defaults:clone(defaults),render:renderAll,validate:()=>({process:processIssues(),capacity:capacityIssues(),calendar:calendarIssues()}),persist};
})();
