(function(){
  "use strict";
  const host = window.XinlanModuleRegistry && window.XinlanModuleRegistry.getHost("workshop-calendar");
  const root = host && host.shadowRoot;
  if(!root) return;
  const nativeDocument = window.document;
  const document = {
    getElementById: id => root.getElementById(id),
    querySelector: selector => root.querySelector(selector),
    querySelectorAll: selector => root.querySelectorAll(selector),
    addEventListener: (...args) => root.addEventListener(...args),
    createElement: (...args) => nativeDocument.createElement(...args),
    createTextNode: (...args) => nativeDocument.createTextNode(...args)
  };

(function(){
  const menu=document.getElementById('workshopCalendarMenu');
  const settingsMenu=document.getElementById('systemSettingsMenu');
  const calendarView=document.getElementById('workshopCalendarView');
  if(!menu||!calendarView)return;

  const $=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const pad=n=>String(n).padStart(2,'0');
  const localText=(offsetHours=0)=>{const d=new Date(Date.now()+offsetHours*3600*1000);return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`};
  const currentUser=()=>String(nativeDocument.getElementById('currentUserName')?.textContent||'').trim()||'—';
  const dateKey=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  const monthStart=()=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),1)};
  const state={panel:'calendar',month:monthStart(),workshop:'片染车间',status:'',query:'',selected:new Set(),modalAction:'',editingId:null};
  // 日历类型的中文文案：状态筛选下拉、批量设置的显示名称都按这套文字对齐，
  // 少一个键就会整页报 ReferenceError（日历看起来像"配置丢了"）。
  const typeLabel={normal:'正常生产',work:'正常生产',available:'正常生产',special:'特殊班次',stop:'停产',holiday:'节假日',maintenance:'保养',occupied:'占用',unknown:'未选择日期'};
  // 班次模板、特殊日期、停产计划与变更记录均来自后端；未接入前保持空列表。
  let shiftTemplates=[];
  let shiftResourceOptions;
  // 车间下拉的真实来源是主数据表，页面不再写死车间名：写死的名字（如"织造车间"）
  // 与主数据（"织造一分厂"）对不上时，后端解析不到车间，日历会静默不生效。
  let workshops=[];
  const excludedWorkshopNames=new Set([
    '未分类-仕雅达','外协-迪新','未分类-汇明','未分类-祥嘉纺织','未分类-红昇','外协-金振',
  ]);
  let exceptions={};
  let shutdownPlans=[];
  // 每个车间每一天已存在的车间级日历行（含类型与班次名），批量设置时用来改已有行而不是再插一行。
  let calendarRowsByDay={};
  const logs=[];

  // 车间日历只展示后端数据；接口失败或返回空结果时显示空状态，避免误用原型数据。
  const calendarToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem('access_token');if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==='string')return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return '';
  };
  async function calendarApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(calendarToken()?{Authorization:`Bearer ${calendarToken()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  // 后端日历时间列是带时区的 UTC ISO 串（...Z），直接截串会把 UTC 数字当本地时间显示，
  // 凌晨时段还会落到前一天。这里统一先转成浏览器本地时间再取日期/时分。
  function calendarMoment(value){
    const text=String(value||'').trim();
    if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text))return null;
    const date=new Date(text);
    return Number.isNaN(date.getTime())?null:date;
  }
  function calendarDate(value){
    const date=calendarMoment(value);
    return date?`${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}`:String(value||'').slice(0,10);
  }
  function calendarTime(value){
    if(!value)return '';
    const date=calendarMoment(value);
    if(!date)return String(value).replace('T',' ').slice(0,16);
    return `${calendarDate(value)} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  // 表单里是本地墙上时间（日历日期、datetime-local），落库前必须换算成真实瞬时。
  // 否则后端按会话时区 Etc/UTC 解释无偏移的字符串，停机时窗会整体偏 8 小时。
  function calendarInstant(value){
    const match=String(value||'').trim().replaceAll('/','-').match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?/);
    if(!match)return null;
    const date=new Date(Number(match[1]),Number(match[2])-1,Number(match[3]),Number(match[4]||0),Number(match[5]||0),Number(match[6]||0),0);
    return Number.isNaN(date.getTime())?null:date.toISOString();
  }
  function shiftDurationHours(shift){
    const parse=value=>{const m=String(value||'').match(/^(\d{1,2}):(\d{2})$/);return m?Number(m[1])*60+Number(m[2]):null;};
    const start=parse(shift?.start),end=parse(shift?.end);if(start===null||end===null)return Number(shift?.hours||0);
    const minutes=(end>=start?end:end+24*60)-start-Number(shift?.breakMinutes??shift?.break??0);
    return Math.max(0,minutes/60);
  }
  async function loadCalendarData(){
    try{
      const [rows, templates, workshopRows, resourceOptions]=await Promise.all([
        calendarApi('/xinlan/workshop-calendars'),
        calendarApi('/xinlan/shift-templates'),
        // 车间下拉取主数据；取不到时保留当前选项，不影响日历本身的展示。
        calendarApi('/xinlan/workshops').catch(()=>[]),
        calendarApi('/xinlan/shift-templates/resource-options').catch(()=>null),
      ]);
      shiftResourceOptions=Array.isArray(resourceOptions?.scope_options)&&
        Array.isArray(resourceOptions?.dye_workshops)&&Array.isArray(resourceOptions?.loom_types)
        ?resourceOptions:null;
      if(Array.isArray(workshopRows)&&workshopRows.length){
        workshops=workshopRows.filter(item=>!excludedWorkshopNames.has(String(item.workshop_name||'').trim()));
      }
      renderWorkshopFilter();
      shiftTemplates=(Array.isArray(templates)?templates:[]).map(row=>({
        ...row,
        id:row.id,
        name:row.template_name,
        scopeCode:row.scope_code||'',
        scope:row.scope_name||'未配置（旧模板）',
        dyeMachineCodes:Array.isArray(row.dye_machine_codes)?row.dye_machine_codes:[],
        dyeWorkshopCodes:Array.isArray(row.dye_workshop_codes)?row.dye_workshop_codes:[],
        loomTypeQuantities:Array.isArray(row.loom_type_quantities)?row.loom_type_quantities:[],
        hours:(row.shifts||[]).reduce((sum,item)=>sum+shiftDurationHours(item),0),
        overnight:(row.shifts||[]).some(item=>String(item.end||'')<=String(item.start||'')),
        effective:'长期',
        active:row.active!==false,
      }));
      const nextExceptions={};
      const nextShutdowns=[];
      const nextRowsByDay={};
      (Array.isArray(rows)?rows:[]).forEach(row=>{
        // 数据库既保存车间日历，也保存设备工作/保养日历；设备记录通过后端
        // 返回的 workshop_name 归属到车间，不能在这里直接过滤掉 MACHINE。
        const workshop=row.workshop_name||row.resource_code||'未指定车间',start=calendarDate(row.start_at);
        const type=String(row.calendar_type||'WORK').toLowerCase(),label=row.reason||row.shift_name||typeLabel[type]||'特殊日历';
        // 排产引擎用的设备级派生日历（后端 WSFAN: 前缀）不在停产计划列表里重复展开，
        // 否则一次车间停机会按设备数显示几十条同样的记录。
        if((type.includes('stop')||type.includes('shutdown'))&&!String(row.source_version||'').startsWith('WSFAN:'))nextShutdowns.push({id:row.id,workshop,start: calendarTime(row.start_at),end:calendarTime(row.end_at),shifts:row.shift_name||'全部班次',reason:row.reason||'计划停产',affected:0,status:row.status==='ACTIVE'?'待生效':'已结束'});
        nextExceptions[workshop]??={};nextExceptions[workshop][start]={type:type==='holiday'?'holiday':type==='stop'?'stop':'special',label,shifts:row.shift_name?[row.shift_name]:[],remark:row.reason||''};
        // 只登记车间级行（设备展开行改了会连带毁掉排产口径）：同一天再配一次必须改这一行，
        // 直接插入会撞唯一索引 ux_xinlan_resource_calendar_bk，整批日期一起报保存失败。
        if(String(row.resource_type||'').toUpperCase()==='WORKSHOP'&&!String(row.source_version||'').startsWith('WSFAN:')){
          const dayKey=`${workshop}|${start}`;
          (nextRowsByDay[dayKey]??=[]).push({id:row.id,type:String(row.calendar_type||'').toUpperCase(),shiftName:row.shift_name||''});
        }
      });
      exceptions=nextExceptions;
      shutdownPlans=nextShutdowns;
      calendarRowsByDay=nextRowsByDay;
      renderCurrent();
    }catch(error){
      exceptions={};
      shutdownPlans=[];
      calendarRowsByDay={};
      renderCurrent();
      toast(`车间日历加载失败：${error.message}`,'warn');
    }
  }

  let toastTimer=0;
  function toast(message,type='ok'){const el=$('calendarToast');if(!el)return;el.textContent=message;el.className=`xlwc-toast show ${type}`;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.className='xlwc-toast',2000);}
  function openCalendar(){calendarView.classList.add('active');document.querySelectorAll('.sidebar .menu-item').forEach(el=>el.classList.remove('active','calendar-menu-active'));menu.classList.add('active','calendar-menu-active');renderCurrent();loadCalendarData();}
  function openSettings(){window.XinlanModuleRegistry?.show?.('system-settings');}
  menu.addEventListener('click',openCalendar);menu.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openCalendar();}});
  // 系统设置页也能维护班次模板，切回本页时必须重新取数，否则看到的是打开页面时的旧快照。
  window.addEventListener('xinlan:module-changed',event=>{if(event.detail?.name==="workshop-calendar")loadCalendarData()});
  settingsMenu?.addEventListener('click',openSettings);settingsMenu?.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openSettings();}});

  function workshopNames(){
    const names=workshops.map(item=>item.workshop_name).filter(Boolean);
    return names.length?names:[state.workshop];
  }
  function workshopOptionsHtml(selected){
    const names=workshopNames();
    // 编辑历史停产计划时保留原归属，避免保存其他字段时误换车间。
    if(selected&&!names.includes(selected))names.push(selected);
    return names.map(name=>`<option value="${esc(name)}"${name===selected?' selected':''}${excludedWorkshopNames.has(name.trim())?' hidden':''}>${esc(name)}</option>`).join('');
  }
  function renderWorkshopFilter(){
    const el=$('calendarWorkshopFilter');if(!el)return;
    const names=workshopNames();
    // 之前选中的车间若不在主数据里（例如原型遗留的"织造车间"），回落到第一个真实车间。
    if(!names.includes(state.workshop)){state.workshop=names[0];state.selected.clear();}
    el.innerHTML=names.map(name=>`<option value="${esc(name)}"${name===state.workshop?' selected':''}>${esc(name)}</option>`).join('');
  }
  function currentExceptions(){if(!exceptions[state.workshop])exceptions[state.workshop]={};return exceptions[state.workshop];}
  function defaultDayInfo(date){
    // 未维护日期保持为空，等待用户按实际车间日历配置。
    return {type:'unknown',label:'',shifts:[],remark:''};
  }
  function setPanel(name){state.panel=name;document.querySelectorAll('.xlwc-tabs button').forEach(x=>x.classList.toggle('active',x.dataset.panel===name));document.querySelectorAll('.xlwc-panel').forEach(x=>x.classList.toggle('active',x.dataset.panel===name));renderCurrent();}
  // 只算当前月份里未被搜索/状态筛选隐藏的格子：整月批量设置是这个按钮的唯一用途，
  // 把筛掉的日期一起选中会让用户看不到自己改了什么。
  function visibleDayCells(){return [...document.querySelectorAll('#calendarGrid .xlwc-day[data-date]')].filter(day=>!day.classList.contains('filtered'));}
  function updateSelectedText(){
    const el=$('selectedDateCount');if(el)el.textContent=state.selected.size?`已选择 ${state.selected.size} 个日期`:'未选择日期';
    const button=$('selectMonthBtn');
    if(button){
      const days=visibleDayCells();
      button.textContent=days.length&&days.every(day=>state.selected.has(day.dataset.date))?'取消全选':'全选本月';
    }
  }
  function renderCalendar(){
    const y=state.month.getFullYear(),m=state.month.getMonth();$('calendarMonthTitle').textContent=`${y}年${m+1}月`;
    const first=new Date(y,m,1),mondayIndex=(first.getDay()+6)%7,start=new Date(y,m,1-mondayIndex);let html='',visible=0;
    for(let i=0;i<42;i++){
      const d=new Date(start);d.setDate(start.getDate()+i);const key=dateKey(d),inMonth=d.getMonth()===m;
      if(!inMonth){html+='<div class="xlwc-day blank" aria-hidden="true"></div>';continue;}
      const info=currentExceptions()[key]||defaultDayInfo(d),hay=`${key} ${info.label} ${info.shifts.join(' ')} ${info.remark}`.toLowerCase();
      const match=(!state.query||hay.includes(state.query.toLowerCase()))&&(!state.status||typeLabel[info.type]===state.status);if(match)visible++;
      const cls=['xlwc-day',info.type,state.selected.has(key)?'selected':'',match?'':'filtered'].filter(Boolean).join(' ');
      const stateHtml=info.label?`<span class="xlwc-day-state">${esc(info.label)}</span>`:'';
      const shiftsHtml=info.shifts.length?`<span class="xlwc-day-shifts">${info.shifts.slice(0,2).map(x=>`<i>${esc(x)}</i>`).join('')}</span>`:'';
      html+=`<button class="${cls}" data-date="${key}" type="button" title="${esc(info.remark||info.label||'')}"><span class="xlwc-day-number">${d.getDate()}</span>${stateHtml}${shiftsHtml}</button>`;
    }
    $('calendarGrid').innerHTML=html;$('calendarSearchMeta').textContent=`${state.workshop} · ${y}年${m+1}月 · 当前显示${visible}天`;updateSelectedText();
  }
  function shiftTemplateAppliesToWorkshop(template,workshopName){
    if(!template.scopeCode)return false;
    if(template.scopeCode==='ALL')return true;
    if(template.scopeCode==='WEAVING')return String(workshopName||'').includes('织造');
    const workshop=workshops.find(item=>item.workshop_name===workshopName);
    if(workshop?.workshop_code===template.scopeCode)return true;
    return shiftResourceOptions?.dye_workshops.some(item=>item.code===template.scopeCode&&item.name===workshopName)||false;
  }
  function renderShifts(){
    const q=state.query.toLowerCase();const rows=shiftTemplates.filter(x=>(!q||JSON.stringify(x).toLowerCase().includes(q))&&(!x.scopeCode||shiftTemplateAppliesToWorkshop(x,state.workshop)));
    $('shiftTemplateBody').innerHTML=rows.map(x=>`<tr><td><b>${esc(x.template_code)}</b><small>${esc(x.name)}</small></td><td>${esc(x.scope)}</td><td>${x.shifts.map(s=>`<div class="xlwc-shift-line"><span>${esc(s.name)}</span>${esc(s.start)}—${s.end==='00:00'?'24:00':esc(s.end)} · 休${s.breakMinutes||s.break||0}分</div>`).join('')}</td><td>${x.hours} 小时</td><td>${x.overnight?'是':'否'}</td><td>${esc(x.effective)}</td><td><span class="xlwc-status ok">${x.active?'启用':'停用'}</span></td><td><button class="xlwc-link" data-edit-shift="${x.id}">编辑</button><button class="xlwc-link" data-copy-shift="${x.id}">复制</button><button class="xlwc-link danger" data-delete-shift="${x.id}">删除</button></td></tr>`).join('')||'<tr><td colspan="8" class="xlwc-empty">暂无匹配班次模板</td></tr>';
    $('shiftActiveCount').textContent=shiftTemplates.filter(x=>x.active).length;$('shiftOvernightCount').textContent=shiftTemplates.filter(x=>x.overnight).length;$('calendarSearchMeta').textContent=`当前显示 ${rows.length} 套班次模板`;
  }
  function renderShutdowns(){
    const q=state.query.toLowerCase();const rows=shutdownPlans.filter(x=>(!q||JSON.stringify(x).toLowerCase().includes(q))&&x.workshop===state.workshop);
    $('shutdownBody').innerHTML=rows.map(x=>`<tr><td><b>${esc(x.id)}</b></td><td>${esc(x.workshop)}</td><td>${esc(x.start)}</td><td>${esc(x.end)}</td><td>${esc(x.shifts)}</td><td>${esc(x.reason)}</td><td>${x.affected?`<span class="xlwc-status warn">${x.affected}条</span>`:'0条'}</td><td><span class="xlwc-status ${x.status==='已结束'?'muted':'pending'}">${esc(x.status)}</span></td><td><button class="xlwc-link" data-edit-stop="${x.id}">编辑</button><button class="xlwc-link" data-impact-stop="${x.id}">影响任务</button><button class="xlwc-link danger" data-delete-stop="${x.id}">删除</button></td></tr>`).join('')||'<tr><td colspan="9" class="xlwc-empty">当前车间暂无停产计划</td></tr>';
    $('calendarSearchMeta').textContent=`当前显示 ${rows.length} 条停产计划`;
  }
  function renderLogs(){
    const q=state.query.toLowerCase(),type=$('logTypeFilter').value;const rows=logs.filter(x=>(!q||JSON.stringify(x).toLowerCase().includes(q))&&(!type||x.type===type));
    $('calendarLogBody').innerHTML=rows.map(x=>`<tr><td>${esc(x.time)}</td><td>${esc(x.type)}</td><td>${esc(x.object)}</td><td>${esc(x.summary)}</td><td>${esc(x.user)}</td><td><span class="xlwc-status ok">${esc(x.result)}</span></td><td>${esc(x.trace)}</td></tr>`).join('')||'<tr><td colspan="7" class="xlwc-empty">暂无匹配变更记录</td></tr>';$('calendarSearchMeta').textContent=`当前显示 ${rows.length} 条变更记录`;
  }
  function renderCurrent(){const wrap=$('calendarSearchWrap');wrap?.classList.toggle('has-value',Boolean(state.query));if(state.panel==='calendar')renderCalendar();else if(state.panel==='shift')renderShifts();else if(state.panel==='shutdown')renderShutdowns();else renderLogs();}

  function openModal(title,subtitle,action,body,editingId=null){state.modalAction=action;state.editingId=editingId;$('calendarModalTitle').textContent=title;$('calendarModalSubtitle').textContent=subtitle||'';$('calendarModalBody').innerHTML=body;$('calendarModalMask').classList.add('open');$('calendarModal').classList.toggle('shift-template-modal',action==='shift');$('calendarModal').classList.add('open');$('calendarModal').setAttribute('aria-hidden','false');}
  function closeModal(){$('calendarModalMask').classList.remove('open');$('calendarModal').classList.remove('open');$('calendarModal').setAttribute('aria-hidden','true');state.modalAction='';state.editingId=null;}
  function batchModal(){
    if(!state.selected.size){toast('请先选择需要设置的日期','warn');return;}
    const current=defaultDayInfo(new Date());openModal('批量设置日期',`${state.workshop} · 已选择 ${state.selected.size} 个日期`,'batch',`<div class="xlwc-form-grid"><label>日历类型<select id="xlwcBatchType"><option value="normal">正常生产</option><option value="special">特殊班次</option><option value="stop">停产</option><option value="holiday">节假日</option></select></label><label>班次模板<select id="xlwcBatchShift">${shiftTemplates.filter(x=>shiftTemplateAppliesToWorkshop(x,state.workshop)).map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select></label><label class="wide">显示名称<input id="xlwcBatchLabel" value="${esc(current.label)}" placeholder="例如：周六加班、仅白班、停产清洗"/></label><label class="wide">备注<textarea id="xlwcBatchRemark" placeholder="填写调整原因或说明"></textarea></label></div>`);
  }
  function shiftScopeOptionsHtml(selected=''){
    return `<option value="">请选择适用范围</option>${shiftResourceOptions.scope_options.map(option=>`<option value="${esc(option.code)}"${option.code===selected?' selected':''}>${esc(option.name)}</option>`).join('')}`;
  }
  function selectedLoomQuantities(){
    return new Map([...document.querySelectorAll('[data-loom-type]:checked')].map(input=>{
      const quantity=document.querySelector(`[data-loom-quantity="${CSS.escape(input.value)}"]`);
      return [input.value,quantity?.value??''];
    }));
  }
  function shiftScopeKind(scopeCode){
    return shiftResourceOptions.scope_options.find(option=>option.code===scopeCode)?.kind;
  }
  function shiftDyeWorkshops(scopeCode){
    return scopeCode==='ALL'?shiftResourceOptions.dye_workshops:shiftResourceOptions.dye_workshops.filter(item=>item.code===scopeCode);
  }
  function shiftDyeSelectionRequired(scopeCode){
    return shiftScopeKind(scopeCode)==='DYEING'&&shiftDyeWorkshops(scopeCode).some(item=>item.dye_lines?.length);
  }
  function renderShiftResources(scopeCode,selectedDyeCodes=new Set(),loomQuantities=new Map()){
    const dyeField=$('xlwcShiftDyeField'),loomField=$('xlwcShiftLoomField');
    const kind=shiftScopeKind(scopeCode),showDye=kind==='DYEING'||kind==='ALL';
    const dyeLines=shiftDyeWorkshops(scopeCode).flatMap(workshop=>(workshop.dye_lines||[]).map(line=>({...line,workshopName:workshop.name})));
    const dyeOptions=dyeLines.map(line=>`<label class="xlwc-choice"><input type="checkbox" data-dye-machine value="${esc(line.code)}"${selectedDyeCodes.has(line.code)?' checked':''}/><span>${esc(line.name||line.code)}${scopeCode==='ALL'?` · ${esc(line.workshopName)}`:''}</span></label>`).join('');
    dyeField.innerHTML=showDye?`<div class="xlwc-resource-field"><span class="xlwc-field-label">染色线（可多选）${shiftDyeSelectionRequired(scopeCode)?'<b>*</b>':''}</span><div class="xlwc-choice-list">${dyeOptions||'<span class="xlwc-resource-empty">当前车间暂无可用染色线</span>'}</div></div>`:'';
    dyeField.hidden=!showDye;
    const loomOptions=shiftResourceOptions.loom_types.map(option=>{
      const type=option.type,available=Number(option.available_count||0),selected=loomQuantities.has(type),quantity=loomQuantities.get(type)??1;
      return `<div class="xlwc-loom-row"><label class="xlwc-choice"><input type="checkbox" data-loom-type value="${esc(type)}"${selected?' checked':''}/><span>${esc(option.name||type)} <small>可用 ${available} 台</small></span></label><label>数量<input type="number" min="1" max="${available}" step="1" data-loom-quantity="${esc(type)}" value="${esc(quantity)}"${selected?'':' disabled'}/></label></div>`;
    }).join('');
    loomField.innerHTML=kind?`<div class="xlwc-resource-field"><span class="xlwc-field-label">织机类型（可多选）${kind==='WEAVING'?'<b>*</b>':''}</span><div class="xlwc-loom-list">${loomOptions||'<span class="xlwc-resource-empty">暂无可用织机类型</span>'}</div></div>`:'';
    loomField.hidden=!kind;
    loomField.querySelectorAll('[data-loom-type]').forEach(input=>input.addEventListener('change',()=>{const quantity=loomField.querySelector(`[data-loom-quantity="${CSS.escape(input.value)}"]`);quantity.disabled=!input.checked;}));
  }
  function shiftRowsFromDom(){
    return [...document.querySelectorAll('[data-shift-row]')].map(row=>({name:row.querySelector('[data-shift-name]').value.trim(),start:row.querySelector('[data-shift-start]').value,end:row.querySelector('[data-shift-end]').value,breakMinutes:Number(row.dataset.breakMinutes||0)}));
  }
  function renderShiftRows(rows){
    const host=$('xlwcShiftRows');if(!host)return;
    host.innerHTML=rows.map((row,index)=>`<div class="xlwc-shift-editor-row" data-shift-row data-break-minutes="${Number(row.breakMinutes||0)}"><label>班次名称<input data-shift-name maxlength="64" value="${esc(row.name||`班次${index+1}`)}"/></label><label>开始时间<input data-shift-start type="time" step="60" value="${esc(row.start||'08:00')}"/></label><label>结束时间<input data-shift-end type="time" step="60" value="${esc(row.end||'16:00')}"/></label><button type="button" class="xlwc-shift-remove" data-remove-shift>删除</button></div>`).join('');
  }
  function validateShiftRows(rows){
    if(!rows.length)return '请至少添加一个班次';
    const names=new Set(),segments=[];
    for(const [index,row] of rows.entries()){
      if(!row.name)return `第 ${index+1} 个班次名称不能为空`;
      const key=row.name.toLowerCase();if(names.has(key))return `班次名称“${row.name}”重复`;names.add(key);
      if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(row.start)||!/^([01]\d|2[0-3]):[0-5]\d$/.test(row.end))return `班次“${row.name}”的时间无效`;
      const toMinutes=value=>Number(value.slice(0,2))*60+Number(value.slice(3,5)),start=toMinutes(row.start),end=toMinutes(row.end),duration=(end-start+1440)%1440||1440,current=duration===1440?[[0,1440]]:start<end?[[start,end]]:[[start,1440],[0,end]];
      for(const segment of current){for(const previous of segments){if(Math.max(segment[0],previous[0])<Math.min(segment[1],previous[1]))return `班次“${row.name}”与“${previous[2]}”时间重叠`;}segments.push([segment[0],segment[1],row.name]);}
    }
    return '';
  }
  function shiftModal(id=null){
    if(!shiftResourceOptions){
      toast(shiftResourceOptions===null?'班次资源加载失败，请重新进入车间日历后重试':'班次资源正在加载，请稍后重试','warn');
      return;
    }
    const item=shiftTemplates.find(x=>String(x.id)===String(id)),selectedDyeCodes=new Set(item?.dyeMachineCodes||[]),loomQuantities=new Map((item?.loomTypeQuantities||[]).map(row=>[row.loom_type,Number(row.quantity||0)])),rows=item?.shifts?.length?item.shifts:[{name:'白班',start:'08:00',end:'16:00',breakMinutes:0}];
    const initialScope = item ? item.scopeCode || '' : (
      shiftResourceOptions.dye_workshops.find(workshop => workshop.name === state.workshop)?.code
      || shiftResourceOptions.dye_workshops[0]?.code || shiftResourceOptions.scope_options[0]?.code || ''
    );
    openModal(item?'编辑班次模板':'新增班次模板',item?item.template_code:'定义鑫兰车间可引用的班次模板','shift',`<div class="xlwc-form-grid"><label>模板编码<input id="xlwcShiftId" value="${esc(item?.template_code||'SHIFT-NEW')}"/></label><label>模板名称<input id="xlwcShiftName" value="${esc(item?.name||'新班次模板')}"/></label><label>适用范围<select id="xlwcShiftScope">${shiftScopeOptionsHtml(initialScope)}</select></label><div id="xlwcShiftDyeField"></div><div id="xlwcShiftLoomField" class="xlwc-shift-loom-field"></div><div class="xlwc-shift-editor wide"><div class="xlwc-shift-editor-head"><span>班次设置 <b>*</b></span><button type="button" class="xlwc-mini-btn" id="xlwcAddShift">＋ 添加班次</button></div><div id="xlwcShiftRows"></div></div></div>`,id);
    renderShiftResources(initialScope,selectedDyeCodes,loomQuantities);renderShiftRows(rows);
    $('xlwcShiftScope').addEventListener('change',event=>{
      const dyeCodes=new Set([...document.querySelectorAll('[data-dye-machine]:checked')].map(input=>input.value));
      renderShiftResources(event.target.value,dyeCodes,selectedLoomQuantities());
    });
    $('xlwcAddShift').addEventListener('click',()=>{const current=shiftRowsFromDom();current.push({name:`班次${current.length+1}`,start:'08:00',end:'16:00',breakMinutes:0});renderShiftRows(current);});
    $('xlwcShiftRows').addEventListener('click',event=>{const button=event.target.closest('[data-remove-shift]');if(!button)return;const current=shiftRowsFromDom();if(current.length<=1){toast('至少保留一个班次','warn');return;}const index=[...$('xlwcShiftRows').querySelectorAll('[data-shift-row]')].indexOf(button.closest('[data-shift-row]'));current.splice(index,1);renderShiftRows(current);});
  }
  function shutdownModal(id=null){const item=shutdownPlans.find(x=>String(x.id)===String(id));openModal(item?'编辑停产计划':'新增停产计划',item?item.id:`${state.workshop}车间级停产时段`,'shutdown',`<div class="xlwc-form-grid"><label>计划编号<input id="xlwcStopId" value="${esc(item?.id||'STOP-NEW')}"/></label><label>车间<select id="xlwcStopWorkshop">${workshopOptionsHtml(item?.workshop||state.workshop)}</select></label><label>开始时间<input id="xlwcStopStart" type="datetime-local" value="${esc((item?.start||localText()).replace(' ','T'))}"/></label><label>结束时间<input id="xlwcStopEnd" type="datetime-local" value="${esc((item?.end||localText(12)).replace(' ','T'))}"/></label><label>影响班次<input id="xlwcStopShifts" value="${esc(item?.shifts||'全部班次')}"/></label><label>停产原因<input id="xlwcStopReason" value="${esc(item?.reason||'计划停产')}"/></label></div>`,id);setTimeout(()=>{const s=$('xlwcStopWorkshop');if(s)s.value=item?.workshop||state.workshop;},0);}

  document.querySelectorAll('.xlwc-tabs button').forEach(btn=>btn.addEventListener('click',()=>setPanel(btn.dataset.panel)));
  $('calendarSearchInput').addEventListener('input',e=>{state.query=e.target.value.trim();renderCurrent();});$('calendarClearSearch').addEventListener('click',()=>{$('calendarSearchInput').value='';state.query='';renderCurrent();});
  $('calendarWorkshopFilter').addEventListener('change',e=>{state.workshop=e.target.value;state.selected.clear();renderCurrent();});$('calendarStatusFilter').addEventListener('change',e=>{state.status=e.target.value;renderCurrent();});
  $('prevMonthBtn').addEventListener('click',()=>{state.month.setMonth(state.month.getMonth()-1);state.selected.clear();renderCalendar();});$('nextMonthBtn').addEventListener('click',()=>{state.month.setMonth(state.month.getMonth()+1);state.selected.clear();renderCalendar();});$('todayMonthBtn').addEventListener('click',()=>{state.month=monthStart();state.selected.clear();renderCalendar();});
  // 一个按钮两态：本月还有未选中的日期就全选，已全部选中再点即取消全选。
  $('selectMonthBtn').addEventListener('click',()=>{
    const days=visibleDayCells();
    if(!days.length){toast('当前月份没有可选择的日期','warn');return;}
    const allSelected=days.every(day=>state.selected.has(day.dataset.date));
    days.forEach(day=>allSelected?state.selected.delete(day.dataset.date):state.selected.add(day.dataset.date));
    renderCalendar();
    toast(allSelected?`已取消 ${days.length} 个日期的选择`:`已选择 ${state.workshop} 的 ${days.length} 个日期`);
  });
  let selectingDates=false,dragSelectValue=true,ignoreCalendarClickUntil=0;
  const dragVisitedDates=new Set();
  function toggleDaySelection(day,selected){
    const key=day&&day.dataset.date;
    if(!key||day.classList.contains('filtered')||dragVisitedDates.has(key))return;
    dragVisitedDates.add(key);
    if(selected)state.selected.add(key);else state.selected.delete(key);
    day.classList.toggle('selected',selected);
  }
  function stopDateSelection(){
    if(!selectingDates)return;
    selectingDates=false;dragVisitedDates.clear();updateSelectedText();
  }
  const calendarGrid=$('calendarGrid');
  // 鼠标事件作为兼容路径：部分内嵌浏览器不会在按钮网格上连续派发 Pointer Events。
  calendarGrid.addEventListener('mousedown',e=>{
    const day=e.target.closest('.xlwc-day[data-date]');
    if(!day||day.classList.contains('filtered')||e.button!==0)return;
    e.preventDefault();selectingDates=true;dragSelectValue=!state.selected.has(day.dataset.date);dragVisitedDates.clear();
    toggleDaySelection(day,dragSelectValue);
  });
  calendarGrid.addEventListener('mouseover',e=>{
    if(!selectingDates)return;
    const day=e.target.closest('.xlwc-day[data-date]');
    if(day)toggleDaySelection(day,dragSelectValue);
  });
  document.addEventListener('mouseup',()=>{
    if(!selectingDates)return;
    ignoreCalendarClickUntil=Date.now()+250;stopDateSelection();
  });
  document.addEventListener('mousemove',e=>{
    if(!selectingDates)return;
    const hovered=document.elementFromPoint(e.clientX,e.clientY),day=hovered&&hovered.closest('.xlwc-day[data-date]');
    if(day&&calendarGrid.contains(day))toggleDaySelection(day,dragSelectValue);
  });
  calendarGrid.addEventListener('click',e=>{
    const day=e.target.closest('.xlwc-day[data-date]');if(!day||day.classList.contains('filtered'))return;
    if(Date.now()<ignoreCalendarClickUntil){e.preventDefault();return;}
    const key=day.dataset.date;state.selected.has(key)?state.selected.delete(key):state.selected.add(key);renderCalendar();
  });
  $('quickBatchBtn').addEventListener('click',batchModal);document.querySelector('[data-open-shift]').addEventListener('click',()=>shiftModal());document.querySelector('[data-open-shutdown]').addEventListener('click',()=>shutdownModal());
  $('shiftTemplateBody').addEventListener('click',async e=>{const edit=e.target.closest('[data-edit-shift]'),copy=e.target.closest('[data-copy-shift]'),remove=e.target.closest('[data-delete-shift]');if(edit)shiftModal(edit.dataset.editShift);if(copy){const src=shiftTemplates.find(x=>String(x.id)===String(copy.dataset.copyShift));if(src){if(!src.scopeCode){toast('旧模板需要先编辑并配置适用范围后才能复制','warn');return;}try{await calendarApi('/xinlan/shift-templates',{method:'POST',body:JSON.stringify({template_code:`${src.template_code}-COPY`,template_name:`${src.name}副本`,shifts:src.shifts||[],scope_code:src.scopeCode,dye_machine_codes:src.dyeMachineCodes||[],dye_workshop_codes:src.dyeWorkshopCodes||[],loom_type_quantities:src.loomTypeQuantities||[],active:true})});await loadCalendarData();toast('已复制班次模板');}catch(error){toast(`复制失败：${error.message}`,'warn')}}}if(remove){if(!confirm('确认删除该班次模板吗？'))return;try{await calendarApi(`/xinlan/shift-templates/${remove.dataset.deleteShift}`,{method:'DELETE'});await loadCalendarData();toast('班次模板已删除');}catch(error){toast(`删除失败：${error.message}`,'warn')}}});
  $('shutdownBody').addEventListener('click',async e=>{const edit=e.target.closest('[data-edit-stop]'),impact=e.target.closest('[data-impact-stop]'),remove=e.target.closest('[data-delete-stop]');if(edit)shutdownModal(edit.dataset.editStop);if(impact){const item=shutdownPlans.find(x=>x.id===impact.dataset.impactStop);openModal('受影响任务',item?.id||'', 'view',`<div class="xlwc-impact-list">${item?.affected?Array.from({length:item.affected},(_,i)=>`<div><b>${item.workshop==='织造车间'?'织造任务':'染色任务'} ${pad(i+1)}</b><span>正式排产时窗与停产计划相交，需重新计算或调整车间日历。</span></div>`).join(''):'<p>没有已排任务受影响。</p>'}</div>`);}if(remove){const id=remove.dataset.deleteStop;if(!confirm(`确认删除停产计划 ${id} 吗？`))return;try{if(Number(id))await calendarApi(`/xinlan/workshop-calendars/${id}`,{method:'DELETE'});shutdownPlans=shutdownPlans.filter(item=>String(item.id)!==String(id));renderShutdowns();toast('停产计划已删除');}catch(error){toast(`删除失败：${error.message}`,'warn')}}});
  $('logTypeFilter').addEventListener('change',renderLogs);$('exportLogBtn').addEventListener('click',()=>toast('变更记录已导出'));$('calendarExportBtn').addEventListener('click',()=>{
    const y=state.month.getFullYear(),m=state.month.getMonth();
    const rows=[['车间','日期','日历状态','班次','备注']];
    // 导出当前车间和当前月份，避免把页面外的其他车间数据混入文件。
    for(let day=1;day<=new Date(y,m+1,0).getDate();day++){
      const date=new Date(y,m,day),key=dateKey(date),info=currentExceptions()[key]||defaultDayInfo(date);
      rows.push([state.workshop,key,info.label,info.shifts.join('；'),info.remark||'']);
    }
    const csv='\ufeff'+rows.map(row=>row.map(value=>`"${String(value??'').replace(/"/g,'""')}"`).join(',')).join('\n');
    const blob=new Blob([csv],{type:'text/csv;charset=utf-8'}),link=document.createElement('a');
    link.href=URL.createObjectURL(blob);link.download=`${state.workshop}_${y}-${String(m+1).padStart(2,'0')}_车间日历.csv`;link.click();URL.revokeObjectURL(link.href);
    toast(`${state.workshop}日历已导出`);
  });
  $('calendarSyncBtn').addEventListener('click',async()=>{try{const result=await calendarApi('/xinlan/workshop-calendars/sync',{method:'POST'});logs.unshift({time:new Date().toLocaleString('zh-CN',{hour12:false}),type:'同步',object:state.workshop,summary:`从 PostgreSQL 读取 ${result?.count||0} 条车间日历并同步至排产引擎`,user:currentUser(),result:'成功',trace:`TR-CAL-${Date.now().toString().slice(-4)}`});window.dispatchEvent(new CustomEvent('xinlan:calendar-synced',{detail:{workshop:state.workshop,source:'车间日历接口'}}));toast(`${state.workshop}日历已同步至排产引擎`);await loadCalendarData();}catch(error){toast(`同步失败：${error.message}`,'warn')}});
  $('calendarModalClose').addEventListener('click',closeModal);$('calendarModalCancel').addEventListener('click',closeModal);$('calendarModalMask').addEventListener('click',closeModal);
  $('calendarModalConfirm').addEventListener('click',async()=>{
    if(state.modalAction==='batch'){
      const type=$('xlwcBatchType').value,label=$('xlwcBatchLabel').value.trim()||typeLabel[type],remark=$('xlwcBatchRemark').value.trim(),template=shiftTemplates.find(x=>String(x.id)===String($('xlwcBatchShift').value)),shifts=type==='stop'?['全部班次停产']:type==='holiday'?['无生产班次']:(template?.shifts||[]).map(s=>`${s.name} ${s.start}—${s.end==='00:00'?'24:00':s.end}`);
      const calendarType=type==='holiday'?'HOLIDAY':type==='stop'?'STOP':'WORK';
      const templateId=template?.id&&calendarType==='WORK'?Number(template.id):null;
      const shiftName=shifts.join('、');
      const days=[...state.selected];
      try{
        // 这一天已经有同类型同班次的日历行就改它，没有才新增。唯一索引把「车间+类型+班次名+起止时刻」
        // 当同一条记录，无条件 POST 会整批撞唯一约束，用户看到的就是"配好的日历再也改不了"。
        const saved=await Promise.all(days.map(key=>{
          const existing=calendarRowsByDay[`${state.workshop}|${key}`]||[];
          const target=existing.find(item=>item.type===calendarType&&item.shiftName===shiftName)||existing.slice().sort((a,b)=>b.id-a.id)[0];
          return calendarApi(target?`/xinlan/workshop-calendars/${target.id}`:'/xinlan/workshop-calendars',{method:target?'PUT':'POST',body:JSON.stringify({resource_type:'WORKSHOP',resource_code:state.workshop,calendar_type:calendarType,shift_template_id:templateId,start_at:calendarInstant(`${key}T00:00:00`),end_at:calendarInstant(`${key}T23:59:59`),shift_name:shiftName,reason:remark||label,status:'ACTIVE'})});
        }));
        days.forEach((key,index)=>{const id=saved[index]?.id;if(id)calendarRowsByDay[`${state.workshop}|${key}`]=[{id,type:calendarType,shiftName}];});
        days.forEach(key=>currentExceptions()[key]={type,label,shifts,remark});
        logs.unshift({time:new Date().toLocaleString('zh-CN',{hour12:false}),type:'日期设置',object:`${state.workshop} / ${days.length}天`,summary:`批量设置为${label}`,user:currentUser(),result:'成功',trace:`TR-CAL-${Date.now().toString().slice(-4)}`});state.selected.clear();closeModal();renderCalendar();toast('日期设置已保存成功');}catch(error){toast(`保存失败：${error.message}`,'warn')}return;
    }
    if(state.modalAction==='shift'){
      if(!shiftResourceOptions){toast('班次资源加载失败，请重新打开弹窗后重试','warn');return;}
      const templateCode=$('xlwcShiftId').value.trim(),templateName=$('xlwcShiftName').value.trim(),scopeCode=$('xlwcShiftScope').value;
      if(!templateCode||!templateName){toast('请填写模板编码和模板名称','warn');return;}
      if(!scopeCode){toast('请选择适用范围','warn');return;}
      const dyeMachineCodes=[...document.querySelectorAll('[data-dye-machine]:checked')].map(input=>input.value);
      if(shiftDyeSelectionRequired(scopeCode)&&!dyeMachineCodes.length){toast('请至少选择一条染色线','warn');return;}
      const loomTypeQuantities=[];
      for(const input of document.querySelectorAll('[data-loom-type]:checked')){
        const quantityInput=document.querySelector(`[data-loom-quantity="${CSS.escape(input.value)}"]`),quantity=Number(quantityInput?.value||0),maximum=Number(quantityInput?.max||0);
        if(!Number.isInteger(quantity)||quantity<1||quantity>maximum){toast(`${input.value} 的数量应为 1～${maximum}`,'warn');return;}
        loomTypeQuantities.push({loom_type:input.value,quantity});
      }
      if(scopeCode==='WEAVING'&&!loomTypeQuantities.length){toast('请至少选择一个织机类型','warn');return;}
      if(scopeCode==='ALL'&&!dyeMachineCodes.length&&!loomTypeQuantities.length){toast('请至少选择一项染色线或织机类型','warn');return;}
      const shifts=shiftRowsFromDom(),shiftError=validateShiftRows(shifts);if(shiftError){toast(shiftError,'warn');return;}
      const data={template_code:templateCode,template_name:templateName,shifts,scope_code:scopeCode,dye_machine_codes:dyeMachineCodes,loom_type_quantities:loomTypeQuantities};
      try{
        const path=state.editingId?`/xinlan/shift-templates/${state.editingId}`:'/xinlan/shift-templates';
        await calendarApi(path,{method:state.editingId?'PUT':'POST',body:JSON.stringify(data)});
        const template={scopeCode};
        if(!shiftTemplateAppliesToWorkshop(template,state.workshop)){
          const matchingWorkshop=workshopNames().find(name=>shiftTemplateAppliesToWorkshop(template,name));
          if(matchingWorkshop){state.workshop=matchingWorkshop;state.selected.clear();}
        }
        await loadCalendarData();closeModal();toast('班次模板已保存成功');
      }catch(error){toast(`保存失败：${error.message}`,'warn')}return;
    }
    if(state.modalAction==='shutdown'){
      const data={id:$('xlwcStopId').value.trim(),workshop:$('xlwcStopWorkshop').value,start:$('xlwcStopStart').value.replace('T',' '),end:$('xlwcStopEnd').value.replace('T',' '),shifts:$('xlwcStopShifts').value.trim(),reason:$('xlwcStopReason').value.trim(),affected:0,status:'待生效'};try{const payload={resource_type:'WORKSHOP',resource_code:data.workshop,calendar_type:'STOP',start_at:calendarInstant(data.start),end_at:calendarInstant(data.end),shift_name:data.shifts,reason:data.reason,status:'ACTIVE'};const saved=Number(state.editingId)?await calendarApi(`/xinlan/workshop-calendars/${state.editingId}`,{method:'PUT',body:JSON.stringify(payload)}):await calendarApi('/xinlan/workshop-calendars',{method:'POST',body:JSON.stringify(payload)});data.id=saved?.id||data.id;const index=shutdownPlans.findIndex(x=>String(x.id)===String(state.editingId));if(index>=0)shutdownPlans[index]={...shutdownPlans[index],...data};else shutdownPlans.push(data);closeModal();renderShutdowns();toast('停产计划已保存成功');}catch(error){toast(`保存失败：${error.message}`,'warn')}return;
    }
    closeModal();
  });
  updateSelectedText();renderCurrent();
  loadCalendarData();
})();


(function(){
  const trigger=document.getElementById('adminMenuTrigger');
  const menu=document.getElementById('adminMenu');
  const mask=document.getElementById('accountModalMask');
  const title=document.getElementById('accountModalTitle');
  const body=document.getElementById('accountModalBody');
  const closeBtn=document.getElementById('accountModalClose');
  const cancelBtn=document.getElementById('accountModalCancel');
  const confirmBtn=document.getElementById('accountModalConfirm');
  let currentAction='';

  function setMenu(open){
    trigger.classList.toggle('open',open);
    trigger.setAttribute('aria-expanded',open?'true':'false');
  }
  function notify(text,type='success'){
    const toast=document.getElementById('toast');
    const toastText=document.getElementById('toastText');
    const toastIcon=document.getElementById('toastIcon');
    toastText.textContent=text;toastIcon.textContent=type==='success'?'✓':'!';
    toast.className='toast show '+type;
    clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.className='toast',2200);
  }
  function openModal(action){
    currentAction=action;
    confirmBtn.classList.add('hidden');
    confirmBtn.textContent='确定';
    if(action==='profile'){
      title.textContent='个人信息';
      body.innerHTML=`
        <div class="account-summary"><div class="avatar">A</div><div><div class="account-summary-title">admin</div><div class="account-summary-sub">系统管理员 · 当前登录账号</div></div></div>
        <div class="account-info-grid">
          <div class="account-info-label">姓名</div><div class="account-info-value">管理员</div>
          <div class="account-info-label">登录账号</div><div class="account-info-value">admin</div>
          <div class="account-info-label">手机号</div><div class="account-info-value">138****0000</div>
          <div class="account-info-label">所属部门</div><div class="account-info-value">生产计划部</div>
          <div class="account-info-label">所属车间</div><div class="account-info-value">全部车间</div>
        </div>`;
    }else if(action==='permission'){
      title.textContent='角色与权限';
      body.innerHTML=`
        <div class="account-summary"><div class="avatar">A</div><div><div class="account-summary-title">系统管理员</div><div class="account-summary-sub">权限信息仅供查看，调整请进入系统设置</div></div></div>
        <div class="account-info-grid">
          <div class="account-info-label">当前角色</div><div class="account-info-value">系统管理员</div>
          <div class="account-info-label">数据范围</div><div class="account-info-value">全部车间及全部业务数据</div>
          <div class="account-info-label">模块权限</div><div class="permission-tags"><span class="permission-tag">计划排产</span><span class="permission-tag">资源协同</span><span class="permission-tag">基础数据</span><span class="permission-tag">系统设置</span></div>
          <div class="account-info-label">按钮权限</div><div class="permission-tags"><span class="permission-tag">新增</span><span class="permission-tag">编辑</span><span class="permission-tag">锁定/解锁</span><span class="permission-tag">导入/导出</span></div>
        </div>`;
    }else if(action==='password'){
      title.textContent='修改密码';
      confirmBtn.classList.remove('hidden');
      confirmBtn.textContent='确认修改';
      body.innerHTML=`
        <div class="form-grid">
          <div class="form-label">当前密码</div><div class="form-control"><input class="input" id="accountOldPassword" type="password" autocomplete="current-password" placeholder="请输入当前密码"></div>
          <div class="form-label">新密码</div><div class="form-control"><input class="input" id="accountNewPassword" type="password" autocomplete="new-password" placeholder="请输入新密码"></div>
          <div class="form-label">确认新密码</div><div class="form-control"><input class="input" id="accountConfirmPassword" type="password" autocomplete="new-password" placeholder="请再次输入新密码"><div class="password-hint">建议使用 8 位以上密码，并同时包含字母、数字和符号。</div></div>
        </div>`;
    }else if(action==='security'){
      title.textContent='登录与安全';
      body.innerHTML=`
        <div class="security-list">
          <div class="security-row"><div><strong>最近登录时间</strong><br><span>—</span></div><span>当前会话</span></div>
          <div class="security-row"><div><strong>登录设备</strong><br><span>—</span></div><span>—</span></div>
          <div class="security-row"><div><strong>最近登录地址</strong><br><span>—</span></div><span>—</span></div>
          <div class="security-row"><div><strong>异常登录记录</strong><br><span>暂无记录</span></div><span>—</span></div>
        </div>`;
    }else if(action==='logout'){
      title.textContent='退出登录';
      confirmBtn.classList.remove('hidden');
      confirmBtn.textContent='确认退出';
      body.innerHTML='<div style="padding:8px 2px;color:#303133;line-height:1.7">确定退出当前账号吗？退出后需要重新登录才能继续使用系统。</div>';
    }
    mask.classList.add('open');
  }
  function closeModal(){mask.classList.remove('open');currentAction=''}

  trigger.addEventListener('click',e=>{
    if(e.target.closest('.admin-menu-item'))return;
    e.stopPropagation();setMenu(!trigger.classList.contains('open'));
  });
  trigger.addEventListener('keydown',e=>{
    if(e.key==='Enter'||e.key===' '){e.preventDefault();setMenu(!trigger.classList.contains('open'))}
    if(e.key==='Escape')setMenu(false);
  });
  menu.addEventListener('click',e=>{
    const item=e.target.closest('.admin-menu-item');if(!item)return;
    e.stopPropagation();setMenu(false);openModal(item.dataset.accountAction);
  });
  document.addEventListener('click',e=>{if(!trigger.contains(e.target))setMenu(false)});
  closeBtn.addEventListener('click',closeModal);cancelBtn.addEventListener('click',closeModal);
  mask.addEventListener('click',e=>{if(e.target===mask)closeModal()});
  confirmBtn.addEventListener('click',()=>{
    if(currentAction==='password'){
      const oldPwd=document.getElementById('accountOldPassword').value;
      const newPwd=document.getElementById('accountNewPassword').value;
      const confirmPwd=document.getElementById('accountConfirmPassword').value;
      if(!oldPwd||!newPwd||!confirmPwd){notify('请完整填写密码信息','error');return}
      if(newPwd.length<8){notify('新密码不能少于 8 位','error');return}
      if(newPwd!==confirmPwd){notify('两次输入的新密码不一致','error');return}
      closeModal();notify('密码修改信息已校验');
    }else if(currentAction==='logout'){
      // 退出登录由 system-settings.js 统一处理（真实清除令牌并跳转登录页），此处只关闭弹窗
      closeModal();
    }
  });
})();


  root.getElementById('workshopCalendarMenu')?.click();

})();
