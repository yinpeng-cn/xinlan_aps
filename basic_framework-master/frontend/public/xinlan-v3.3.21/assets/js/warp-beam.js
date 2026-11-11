(function(){
  "use strict";
  const host = window.XinlanModuleRegistry && window.XinlanModuleRegistry.getHost("warp-beam");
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

  const TURNAROUND_HOURS = 2;
  // 织轴台账只接受后端接口结果，页面不再内置演示数据。
  let beams = [];
  window.XinlanMasterData?.registerBeams(beams);

  // 织轴台账以 PostgreSQL 为准；接口不可用时页面显示空态。
  const beamToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem('access_token');if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==='string')return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return '';
  };
  async function beamApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(beamToken()?{Authorization:`Bearer ${beamToken()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  function fmtBeamTime(value){
    if(!value)return '—';
    const date=new Date(value);
    if(Number.isNaN(date.getTime()))return String(value).slice(0,16).replace('T',' ');
    const pad=(n)=>String(n).padStart(2,'0');
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  function dash(value){return value===null||value===undefined||value===''?'—':String(value);}
  // datetime-local 只认本地时区的 'YYYY-MM-DDTHH:mm'，后端给的是带时区 ISO，必须转一次再回填。
  function toLocalInput(value){
    if(!value)return '';
    const date=new Date(value);if(Number.isNaN(date.getTime()))return '';
    const pad=(n)=>String(n).padStart(2,'0');
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  // 编辑保存只提交改动过的字段：时间比时间戳、数值比数值（后端 Decimal 回来可能是 "200.0000"
  // 这种字符串），其余比文本，避免把没动过的 ERP 档案列按「字符串不等」误判成改动。
  function fieldChanged(current,next){
    const blank=(v)=>v===null||v===undefined||v==='';
    if(blank(current)&&blank(next))return false;
    if(blank(current)!==blank(next))return true;
    const looksDate=(v)=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}T/.test(v);
    if(looksDate(current)||looksDate(next)){
      const dc=new Date(current),dn=new Date(next);
      if(!Number.isNaN(dc.getTime())&&!Number.isNaN(dn.getTime()))return dc.getTime()!==dn.getTime();
    }
    const nc=Number(current),nn=Number(next);
    if(Number.isFinite(nc)&&Number.isFinite(nn))return nc!==nn;
    return String(current)!==String(next);
  }
  const beamStatusMap={AVAILABLE:'空轴',OCCUPIED:'使用中',DYEING:'染色中',FULL:'满轴',MOUNTING:'上织机中',TURNAROUND:'了机待周转',UNKNOWN:'待核实',MAINTENANCE:'维护中',SCRAPPED:'已报废'};
  function beamStatusLabel(value){return beamStatusMap[value]||value||'待核实';}
  // 轴型的识别口径全模块统一：规格里写了「x.x米」就按米数轴型，否则回落到 ERP 的轴型词
  // （必佳乐新 / 必佳乐 / 宽必佳乐）。台账与占用计划必须同一套词，否则筛选项对不上号。
  function beamTypeLabel(specification,beamType){
    const spec=String(specification||'');
    const widthMatch=spec.match(/(\d+(?:\.\d+)?)\s*米/);
    return widthMatch?`${widthMatch[1]}米轴型`:(beamType||spec||'未维护轴型');
  }
  function mapBeamRow(row){
    const spec=String(row.specification||'');
    const type=beamTypeLabel(row.specification,row.beam_type);
    const nextPlan=row.next_order_no||row.next_batch_no?`${dash(row.next_order_no)}${row.next_batch_no&&row.next_batch_no!==row.next_order_no?` / ${row.next_batch_no}`:''}`:'—';
    return {id:row.id,code:row.beam_code,assetCode:row.asset_code||'',type,workshop:row.workshop_name||'未指定车间',area:row.current_workshop_name||'待核实',currentWorkshopId:row.current_workshop_id||null,universal:row.is_universal===true,compatibleMachines:Array.isArray(row.compatible_machine_types)?row.compatible_machine_types:[],status:beamStatusLabel(row.status),machine:row.current_machine_code||'—',order:row.current_order_no||'—',batchNo:row.current_batch_no||'—',start:fmtBeamTime(row.current_on_machine_at),release:fmtBeamTime(row.expected_off_machine_at),actualOffMachineAt:fmtBeamTime(row.actual_off_machine_at),nextPlan,nextStart:fmtBeamTime(row.next_start_at),nextRelease:fmtBeamTime(row.next_release_at),nextWeavingStart:fmtBeamTime(row.next_weaving_start_at),usage:'—',capacity:row.capacity,capacityUnit:row.capacity_unit,width:row.width,workshopId:row.workshop_id,specification:spec,beamNo:row.beam_no||'',dyeLotNo:row.dye_lot_no||'',productNo:row.product_no||'',totalWarpEnds:row.total_warp_ends,dyeType:row.dye_type||'',businessPerson:row.business_person_name||'',sourceOrderNo:row.source_order_no||'',contractNo:row.contract_no||'',inboundAt:row.inbound_at||null,outboundAt:row.outbound_at||null,remark:row.remark||'',
      // 占用计划要把「预计/实际了机」「周转缓冲」落到具体某一天，必须保留原始时刻，不能用格式化后的文本反解。
      outsourced:row.occupancy_is_outsourced===true,
      offAt:(row.occupancy_is_outsourced?row.expected_return_at:row.expected_off_machine_at)||null,
      actualOffAt:(row.occupancy_is_outsourced?row.actual_return_at:row.actual_off_machine_at)||null,
      onMachineAt:row.current_on_machine_at||null,turnaroundMinutes:Number(row.turnover_buffer_minutes||0)};
  }
  function backendBeamStatus(value){return ({'空轴':'AVAILABLE','染色中':'DYEING','满轴':'FULL','上织机中':'MOUNTING','使用中':'OCCUPIED','了机待周转':'TURNAROUND','待核实':'UNKNOWN','维护中':'MAINTENANCE','已报废':'SCRAPPED'})[value]||'UNKNOWN';}
  async function loadBeams(){
    try{const rows=await beamApi('/xinlan/beams');if(Array.isArray(rows)){beams=rows.map(mapBeamRow);beams.forEach(item=>{item.turnaroundHours=TURNAROUND_HOURS;});filteredBeams=[...beams];window.XinlanMasterData?.registerBeams(beams);syncFilterOptions();renderBeams();renderOccupancy();showToast('织轴台账已加载');}}
    catch(error){
      beams=[];filteredBeams=[];window.XinlanMasterData?.registerBeams([]);syncFilterOptions();
      renderBeams();renderOccupancy();showToast(`织轴接口加载失败：${error.message}`);
    }
  }

  // 轴型/绑定车间筛选项不再写死原型里的「2.2米轴型、织造一车间」：ERP 口径是
  // 必佳乐新/必佳乐/宽必佳乐 与 织造一分厂/二分厂(未来工厂)/三分厂，写死会导致永远筛不出结果。
  function fillFilterSelect(id,placeholder,values,keep){
    const el=document.getElementById(id);if(!el)return;
    const options=[...new Set((values||[]).map(v=>String(v??'').trim()).filter(Boolean))];
    el.innerHTML=`<option value="">${placeholder}</option>`+options.map(v=>`<option>${escapeHtml(v)}</option>`).join('');
    el.value=options.includes(keep)?keep:'';
  }
  function syncFilterOptions(){
    const types=beams.map(b=>b.type);
    fillFilterSelect('typeFilter','全部轴型',types,document.getElementById('typeFilter').value);
    fillFilterSelect('areaFilter','全部绑定车间',beams.map(b=>b.workshop),document.getElementById('areaFilter').value);
    // 占用计划的轴型选项还要带上预占里的轴（台账可能还没收录这根轴），否则筛不出这类轴。
    fillFilterSelect('planTypeFilter','全部轴型',[...types,...occupancyRows.map(row=>beamTypeLabel(row.specification,row.beam_type))],document.getElementById('planTypeFilter')?.value);
  }

  const statusClass = {'空轴':'idle','染色中':'dyeing','满轴':'full','上织机中':'mounting','使用中':'using','了机待周转':'turnaround'};
  let filteredBeams=[...beams];
  let beamEditingId=null;
  let beamFormOptions={workshops:[],current_workshops:[],beam_types:[],machines:[]};
  async function loadBeamFormOptions(){beamFormOptions=await beamApi('/xinlan/beams/form-options');}
  // 台账模板里已有一条空翻页条，直接交给共用插件接管，避免出现两条。
  const pager=window.XinlanPager?.create({
    bar:()=>document.getElementById('beamTotalCount')?.closest('.pagination'),
    counter:()=>document.getElementById('currentCount'),
    totalText:total=>`共 <b>${total}</b> 条 <span class="sub">织轴台账按当前筛选结果显示</span>`,
    onChange:()=>renderBeams()
  })||{slice:value=>value,reset(){}};

  function escapeHtml(v){return String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));}
  function compactOrder(b){return b.order&&b.order!=='—'?`${b.order}${b.batchNo&&b.batchNo!=='—'?` / ${b.batchNo}`:''}`:'—';}
  function nextText(b){return b.nextPlan&&b.nextPlan!=='—'?`${escapeHtml(b.nextPlan)}<br><small>起 ${escapeHtml(b.nextStart||'—')}<br>止 ${escapeHtml(b.nextRelease||'—')}</small>`:'—';}
  function compatText(b){return b.compatibleMachines.length?b.compatibleMachines.join('、'):'—';}

  function renderBeams(){
    const body=document.getElementById('beamTbody');
    body.innerHTML=pager.slice(filteredBeams).map(b=>`<tr data-code="${escapeHtml(b.code)}">
      <td><input type="checkbox" class="row-check" /></td>
      <td><span class="link detail-link">${escapeHtml(b.code)}</span></td>
      <td>${escapeHtml(b.type)}</td>
      <td>${escapeHtml(b.workshop)}</td>
      <td>${b.universal?'<span class="beam-yes">是</span>':'否'}</td>
      <td><span class="status ${statusClass[b.status]||'idle'}">${escapeHtml(b.status)}</span></td>
      <td>${escapeHtml(b.machine)}</td>
      <td title="${escapeHtml(compactOrder(b))}">${escapeHtml(compactOrder(b))}</td>
      <td>${escapeHtml(b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?`实际 ${b.actualOffMachineAt}`:(b.release&&b.release!=='—'?`预计 ${b.release}`:'—'))}</td>
      <td>${nextText(b)}</td>
      <td title="${escapeHtml(compatText(b))}">${escapeHtml(compatText(b))}</td>
      <td><div class="row-actions"><span class="row-action bind-link">调整计划</span><span class="row-action detail-link">详情</span><span class="row-action edit-beam-link">编辑</span><span class="row-action delete-beam-link">删除</span></div></td>
    </tr>`).join('');
  }

  const forecastStateMeta={
    ok:{tag:'正常',border:'#67c23a',badge:'#f0f9eb',text:'#529b2e'},
    bad:{tag:'需关注',border:'#f56c6c',badge:'#fef0f0',text:'#c45656'},
    skip:{tag:'未配置',border:'#dcdfe6',badge:'#f4f4f5',text:'#909399'},
    info:{tag:'统计',border:'#409eff',badge:'#ecf5ff',text:'#337ecc'}
  };
  // 需求预测按系统设置「资源与预警」的口径核对：织机×配比、当前可用轴对阈值、
  // 预测窗口内的上机与了机释放；台账总数作为并列说明。每次进入该页重新拉取，改完设置不必刷浏览器。
  let forecastData=null;
  function forecastRows(){
    const kind=document.getElementById('beamForecastType')?.value||'';
    return (forecastData?.daily_rows||[]).filter(row=>!kind||row.beam_type===kind);
  }
  function renderForecast(data){
    forecastData=data;
    const body=document.getElementById('beamForecastBody');
    if(!body)return;
    const select=document.getElementById('beamForecastType'),chosen=select?.value||'';
    const types=[...new Set((data.daily_rows||[]).map(row=>row.beam_type))];
    if(select){select.innerHTML='<option value="">全部轴型</option>'+types.map(type=>`<option value="${escapeHtml(type)}">${escapeHtml(type)}</option>`).join('');select.value=types.includes(chosen)?chosen:'';}
    const rows=forecastRows(),days=new Map();
    rows.forEach(row=>{
      if(!days.has(row.date))days.set(row.date,{date:row.date,demand:0,available:0,gap:0});
      const day=days.get(row.date);day.demand+=row.locked_demand+row.pending_demand;day.available+=row.expected_available;day.gap+=row.gap||0;
    });
    const values=[...days.values()],peak=Math.max(0,...values.map(x=>x.demand)),maxGap=Math.max(0,...values.map(x=>x.gap));
    const minSupply=values.length?Math.min(...values.map(x=>x.available)):0;
    const unknown=Math.max(0,...(data.daily_rows||[]).filter(x=>x.beam_type==='未指定轴型').map(x=>x.locked_demand+x.pending_demand));
    const max=Math.max(1,...values.flatMap(x=>[x.demand,x.available]));
    const width=Math.max(600,values.length*75+60),plot=width-70;
    const chart=`<svg viewBox="0 0 ${width} 285" style="min-width:${width}px;width:100%;height:285px" role="img" aria-label="织轴每日预计需求与预计可用数量">`+
      Array.from({length:5},(_,i)=>{const y=230-i*50;return `<line x1="45" y1="${y}" x2="${width-15}" y2="${y}" stroke="#eef1f5"/><text x="35" y="${y+4}" text-anchor="end" fill="#909399" font-size="11">${Math.ceil(max*i/4)}</text>`;}).join('')+
      values.map((x,i)=>{const cx=55+(i+.5)*plot/values.length;return [['demand',x.demand,'#6d78b9',-20],['available',x.available,'#7ec9ab',3]].map(([key,n,color,dx])=>{const h=n/max*200;return `<rect x="${cx+dx}" y="${230-h}" width="18" height="${h}" rx="3" fill="${color}"/><text x="${cx+dx+9}" y="${223-h}" text-anchor="middle" font-size="11" fill="#606266">${n}</text>`;}).join('')+`<text x="${cx}" y="255" text-anchor="middle" fill="#606266" font-size="12">${escapeHtml(x.date.slice(5))}</text>`;}).join('')+'</svg>';
    const metrics=[['未来 '+data.forecast_days+' 天峰值需求',peak],['最低预计可用数量',minSupply],['最大预测数量缺口',data.unquantified_batches||rows.some(r=>r.gap==null)?'待确认':maxGap],['预计释放织轴',rows.reduce((n,x)=>n+x.expected_release,0)],['待确认需求',`${data.unquantified_batches||0} 批 / ${unknown} 根轴型未定`]];
    const checks=Array.isArray(data.checks)?data.checks:[];
    const checksHtml=checks.length?`<div style="display:grid;gap:12px;margin-bottom:12px;">${checks.map(item=>{
      const meta=forecastStateMeta[item.state]||forecastStateMeta.info;
      const resourceMetrics=Number.isFinite(Number(item.ledger_total))?`<div style="display:flex;gap:18px;flex-wrap:wrap;margin:8px 0 4px;color:#303133;font-size:13px;"><span>台账现有 <b>${escapeHtml(item.ledger_total)}</b> 根</span><span>当前可用 <b>${escapeHtml(item.current_available)}</b> 根</span><span>阈值 <b>${escapeHtml(item.threshold)}</b> 根</span></div>`:"";
      return `<div style="border:1px solid ${meta.border};border-radius:8px;background:#fff;padding:14px 16px;">
        <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;"><span style="display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;background:${meta.badge};color:${meta.text};">${meta.tag}</span><b>${escapeHtml(item.label||'')}</b></div>
        ${resourceMetrics}<div style="color:#606266;line-height:1.7;font-size:13px;">${escapeHtml(item.main||'')}</div>
      </div>`;
    }).join('')}</div>`:'';
    body.innerHTML=checksHtml+`<div class="forecast-top"><section class="forecast-card"><div class="card-head">未来 ${Number(data.forecast_days)||0} 天织轴供需趋势<span class="sub">按登记任务和预计释放滚动估算</span></div><div style="overflow:auto">${chart}</div><div class="forecast-chart-legend"><span style="color:#6d78b9">■ 预计需求</span><span style="color:#7ec9ab">■ 预计可用</span></div></section><section class="forecast-card"><div class="card-head">预测摘要</div><div class="forecast-metrics">${metrics.map(([name,value])=>`<div class="metric-row"><span class="metric-name">${escapeHtml(name)}</span><b class="metric-value">${escapeHtml(value)}</b></div>`).join('')}</div></section></div>
      <div class="forecast-table table-wrap"><table><thead><tr>${['日期','轴型','期初空闲','预计释放','锁定任务需求','待排任务需求','预计可用','预测缺口','建议'].map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr title="数量压力时点：${escapeHtml(fmtBeamTime(row.critical_at))}"><td>${escapeHtml(row.date)}</td><td>${escapeHtml(row.beam_type)}</td><td>${row.opening_available}</td><td>${row.expected_release}</td><td>${row.locked_demand}</td><td>${row.pending_demand}</td><td>${row.expected_available}</td><td style="color:${row.gap==null?'#e6a23c':row.gap?'#f56c6c':'#20a67a'}">${row.gap??'待确认'}</td><td title="${escapeHtml(row.suggestion)}">${escapeHtml(row.suggestion)}</td></tr>`).join('')||'<tr><td colspan="9">暂无可测算数据，请配置预测窗口并同步任务。</td></tr>'}</tbody></table></div><div class="lifecycle-note">${escapeHtml(data.methodology||'')} 未登记需求根数：${Number(data.unquantified_batches)||0}批；兼容关系须另行确认。各轴型按日独立测算，趋势图汇总为数量参考。</div>`;
    const windowEl=document.getElementById('beamForecastWindow');
    if(windowEl)windowEl.textContent=Number(data.forecast_days)>0?`预测窗口：未来 ${Number(data.forecast_days)} 天（${document.getElementById('beamForecastDays')?.value?'页面选择':'系统设置'}）`:'系统设置里未填预测窗口天数';
  }
  async function loadForecast(){
    const body=document.getElementById('beamForecastBody');
    if(body)body.innerHTML='<div style="border:1px dashed #dcdfe6;border-radius:6px;background:#fff;padding:36px 20px;text-align:center;color:#909399">正在读取织轴需求预测…</div>';
    try{
      const days=document.getElementById('beamForecastDays')?.value||'';
      renderForecast(await beamApi('/xinlan/beams/forecast'+(days?`?days=${encodeURIComponent(days)}`:''))||{});
    }catch(error){
      if(body)body.innerHTML=`<div style="border:1px dashed #dcdfe6;border-radius:6px;background:#fff;padding:36px 20px;text-align:center;color:#f56c6c">读取失败：${escapeHtml(error.message)}</div>`;
    }
  }

  // Weekly plans come from held reservations; actual states require physical lifecycle events.
  function startOfWeek(value){const d=new Date(value);d.setHours(0,0,0,0);d.setDate(d.getDate()-((d.getDay()+6)%7));return d;}
  function shiftDays(value,days){const d=new Date(value);d.setDate(d.getDate()+days);return d;}
  function fmtDay(value){const pad=n=>String(n).padStart(2,'0');return `${value.getFullYear()}-${pad(value.getMonth()+1)}-${pad(value.getDate())}`;}
  function fmtMonthDay(value){const pad=n=>String(n).padStart(2,'0');return `${pad(value.getMonth()+1)}/${pad(value.getDate())}`;}
  function fmtClock(value){const pad=n=>String(n).padStart(2,'0');return `${pad(value.getHours())}:${pad(value.getMinutes())}`;}
  function parseOccupancyMoment(value){if(!value)return null;const d=new Date(value);return Number.isNaN(d.getTime())?null:d;}
  function fmtMoment(value){const d=parseOccupancyMoment(value);return d?`${fmtDay(d)} ${fmtClock(d)}`:'—';}
  let occupancyWeekStart=startOfWeek(new Date());
  let occupancyRows=[];
  let occupancyLifecycle=[];
  let occupancyHeldTotal=0;
  function weekRangeText(){return `${fmtDay(occupancyWeekStart)} ~ ${fmtDay(shiftDays(occupancyWeekStart,6))}`;}
  // 计数文案跟着窗口走：翻到别的周还说「本周」会让人误以为是当周数据。
  function weekLabelText(){return fmtDay(occupancyWeekStart)===fmtDay(startOfWeek(new Date()))?'本周':'该周';}
  function occupancySpanNote(from,to){
    const start=parseOccupancyMoment(from),end=parseOccupancyMoment(to);
    if(!start||!end)return '';
    const hours=(end-start)/36e5;
    return hours>=48?`共 ${(hours/24).toFixed(1)} 天`:`共 ${hours.toFixed(1)} 小时`;
  }
  function occupancyOrderText(row){
    if(row.order_no&&row.batch_no)return `${row.order_no} / ${row.batch_no}`;
    return row.order_no||row.batch_no||'—';
  }
  function occupancyTypeValue(row){return beamTypeLabel(row.specification,row.beam_type);}
  function occupancyFilterValue(){return document.getElementById('planTypeFilter')?.value||'';}
  function occupancyFiltered(){
    const type=occupancyFilterValue();
    return occupancyRows.filter(row=>!type||occupancyTypeValue(row)===type);
  }
  // 成行口径：本周有正式预占，或本周落了预计/实际了机。只有能落到具体某一天的织轴才进网格；
  // 台账里状态写着使用中/空轴、却没有任何时窗的轴（ERP 出库映射来的）不编造本周位置。
  function occupancyGridRows(){
    const start=occupancyWeekStart,end=shiftDays(start,7);
    const map=new Map();
    const touch=code=>{
      if(!map.has(code))map.set(code,{code,reservations:[],events:[],beam:beams.find(item=>item.code===code)||null});
      return map.get(code);
    };
    occupancyRows.forEach(row=>touch(row.beam_code).reservations.push(row));
    occupancyLifecycle.forEach(row=>touch(row.beam_code).events.push(row));
    beams.forEach(beam=>{
      const off=parseOccupancyMoment(beam.actualOffAt)||parseOccupancyMoment(beam.offAt);
      if(off&&off>=start&&off<end)touch(beam.code);
    });
    const type=occupancyFilterValue();
    return [...map.values()]
      .filter(item=>!type||(item.beam?item.beam.type:occupancyTypeValue(item.reservations[0]||item.events[0]||{}))===type)
      .sort((a,b)=>(occupancySortKey(a)-occupancySortKey(b))||String(a.code).localeCompare(String(b.code)));
  }
  function occupancySortKey(item){
    const times=item.reservations.map(row=>parseOccupancyMoment(row.reserved_from)).filter(Boolean);
    (item.events||[]).forEach(row=>{const at=parseOccupancyMoment(row.actual_from);if(at)times.push(at);});
    const off=parseOccupancyMoment(item.beam?.actualOffAt)||parseOccupancyMoment(item.beam?.offAt);
    if(off)times.push(off);
    return times.length?Math.min(...times.map(d=>d.getTime())):Infinity;
  }
  // Lifecycle colors are shared by plans and physical events; labels preserve evidence.
  function occupancyCell(item,day){
    const dayStart=new Date(day),dayEnd=shiftDays(day,1),now=new Date();
    const states={AVAILABLE:['free','空轴'],DYEING:['dyeing','染色中'],FULL:['dyeing','满轴'],
      MOUNTING:['mounting','上织机中'],OCCUPIED:['using','使用中'],TURNAROUND:['repair','了机待周转']};
    const segments=[];
    const add=(state,basis,from,to,title,extra='')=>{
      if(!from||!to||from>=to||from>=dayEnd||to<=dayStart)return;
      const [cls,label]=states[state]||['unknown','阶段待核实'];
      segments.push({cls,basis,from,text:`${basis==='计划'?'':basis+' · '}${label}${extra}`,title:`${basis}｜${title}｜${fmtMoment(from)} ~ ${fmtMoment(to)}`});
    };
    (item.events||[]).forEach(row=>{
      const from=parseOccupancyMoment(row.actual_from),end=parseOccupancyMoment(row.actual_to);
      const to=end&&new Date(Math.min(end.getTime(),now.getTime()));
      add(row.lifecycle_status,'实际',from,to,`${row.event_type} · ${row.source_system||'执行回执'}`);
    });
    item.reservations.forEach(row=>{
      const code=String(row.operation_code||'').toUpperCase(),name=String(row.operation_name||'');
      let state=null;
      if(['OP-101','OP-102'].includes(code)||/片染|束染|染色/.test(name))state='DYEING';
      else if(['OP-108','OP-107'].includes(code)||/浆纱|分经/.test(name))state='FULL';
      else if(['OP-109','OP-110'].includes(code)||/穿综|上机|上轴/.test(name))state='MOUNTING';
      else if(code==='OP-001'||/织造/.test(name))state='OCCUPIED';
      add(state,'计划',parseOccupancyMoment(row.reserved_from),parseOccupancyMoment(row.reserved_to),
        `${row.lock_state==='LOCKED'?'正式排产':'预占计划'} · ${row.operation_name||'未知工序'} · ${occupancyOrderText(row)} · ${row.machine_code||'未指定机台'}`,
        state==='FULL'?`（${name||code}）`:'');
    });
    const beam=item.beam;
    const off=parseOccupancyMoment(beam?.offAt),buffer=Number(beam?.turnaroundMinutes||0);
    if(off&&buffer>0&&!beam.actualOffAt)add('TURNAROUND','计划',off,new Date(off.getTime()+buffer*60000),
      `预计${beam.outsourced?'返厂':'了机'}后周转；需执行回执确认`);
    segments.sort((a,b)=>a.from-b.from||a.basis.localeCompare(b.basis));
    return {segments,cls:'free',basis:'计划',text:'空轴',title:'该时段无已登记预占或执行记录，仅表示计划空闲；实际空轴未确认，不据此增加可用供给'};
  }
  function occupancyTurnoverText(minutes){return minutes%60===0?`${minutes/60}h`:`${minutes}分钟`;}
  function occupancyHoverText(row,from,to){
    return [`${row.operation_name||'预占'} · ${row.machine_code||'未指定机台'}`,occupancyOrderText(row),`${fmtMoment(from)} ~ ${fmtMoment(to)}`].join('｜');
  }
  function occupancyEmptyHtml(){
    const box='border:1px dashed #dcdfe6;border-radius:6px;background:#fff;padding:36px 20px;text-align:center;color:#909399';
    const type=document.getElementById('planTypeFilter')?.value||'';
    if(!occupancyRows.length&&!occupancyHeldTotal)
      return `<div style="${box}">当前窗口没有织轴计划或可确认的执行状态区间；排产预占和实际执行回执将分别显示。</div>`;
    if(!occupancyRows.length)
      return `<div style="${box}">${weekRangeText()} 这一周没有织轴预占；该周之外还有 ${occupancyHeldTotal} 条正式排产的预占，可用「上一周 / 下一周」查看。</div>`;
    return `<div style="${box}">所选轴型（${escapeHtml(type)}）在 ${weekRangeText()} 没有预占或了机事件；该周共 ${occupancyRows.length} 条预占。</div>`;
  }
  function renderOccupancy(){
    const head=document.getElementById('planGanttHead');
    const body=document.getElementById('planGanttBody');
    if(!head||!body)return;
    const range=document.getElementById('planRange');
    if(range)range.textContent=weekRangeText();
    const rows=occupancyGridRows();
    const count=document.getElementById('planCount');
    if(count)count.textContent=`${weekLabelText()} ${rows.length} 根轴 · 预占 ${occupancyFiltered().length} 条`;
    const weekdays=['周一','周二','周三','周四','周五','周六','周日'];
    const todayKey=fmtDay(new Date());
    head.innerHTML='<div>织轴</div>'+weekdays.map((label,index)=>{
      const day=shiftDays(occupancyWeekStart,index);
      return `<div${fmtDay(day)===todayKey?' style="color:#2f7bff"':''}>${fmtMonthDay(day)} ${label}</div>`;
    }).join('');
    if(!rows.length){body.innerHTML=occupancyEmptyHtml();return;}
    body.innerHTML=rows.map(item=>{
      const beam=item.beam,first=item.reservations[0]||item.events[0]||{};
      const type=beam?beam.type:occupancyTypeValue(first);
      const workshop=beam?beam.workshop:(first.workshop_name||'未指定车间');
      const cells=weekdays.map((label,index)=>{
        const cell=occupancyCell(item,shiftDays(occupancyWeekStart,index));
        const segments=cell.segments.length?cell.segments:[cell];
        return `<div class="lifecycle-cell">${segments.map(part=>`<span class="task-bar ${part.cls} ${part.basis==='计划'?'planned':'observed'} detail-link" title="${escapeHtml(part.title)}">${escapeHtml(part.text)}</span>`).join('')}</div>`;
      }).join('');
      return `<div class="gantt-row" data-code="${escapeHtml(item.code)}"><div class="gantt-label"><span class="gantt-code detail-link">${escapeHtml(item.code)}</span><span class="gantt-type">${escapeHtml(type)} · ${escapeHtml(workshop)}</span></div>${cells}</div>`;
    }).join('');
  }
  async function loadOccupancy(){
    const body=document.getElementById('planGanttBody');
    const info=(text,color)=>`<div style="border:1px dashed #dcdfe6;border-radius:6px;background:#fff;padding:36px 20px;text-align:center;color:${color}">${text}</div>`;
    if(body)body.innerHTML=info('正在读取占用计划…','#909399');
    try{
      const data=await beamApi(`/xinlan/beams/occupancy?week_start=${fmtDay(occupancyWeekStart)}`)||{};
      occupancyRows=Array.isArray(data.rows)?data.rows:[];
      occupancyLifecycle=Array.isArray(data.lifecycle_rows)?data.lifecycle_rows:[];
      occupancyHeldTotal=Number(data.held_total||0);
      syncFilterOptions();
      renderOccupancy();
      return true;
    }catch(error){
      occupancyRows=[];occupancyLifecycle=[];occupancyHeldTotal=0;
      if(body)body.innerHTML=info(`读取失败：${escapeHtml(error.message)}`,'#f56c6c');
      const count=document.getElementById('planCount');if(count)count.textContent='占用计划读取失败';
      return false;
    }
  }
  document.getElementById('planPrevWeek').addEventListener('click',()=>{occupancyWeekStart=shiftDays(occupancyWeekStart,-7);loadOccupancy();});
  document.getElementById('planNextWeek').addEventListener('click',()=>{occupancyWeekStart=shiftDays(occupancyWeekStart,7);loadOccupancy();});
  document.getElementById('planThisWeek').addEventListener('click',()=>{occupancyWeekStart=startOfWeek(new Date());loadOccupancy();});
  document.getElementById('planTypeFilter').addEventListener('change',renderOccupancy);
  document.getElementById('planGanttBody').addEventListener('click',e=>{
    const row=e.target.closest('.gantt-row');
    if(!row||!e.target.closest('.detail-link'))return;
    if(beams.some(item=>item.code===row.dataset.code))openDrawer(row.dataset.code);
    else showToast('台账里没有这个织轴编号，无法打开详情');
  });
  function downloadCsvFile(name,rows){
    const csv='\ufeff'+rows.map(r=>r.map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')).join('\n');
    const blob=new Blob([csv],{type:'text/csv;charset=utf-8'}),a=document.createElement('a');
    a.href=URL.createObjectURL(blob);a.download=name;a.click();URL.revokeObjectURL(a.href);
  }
  function exportOccupancy(){
    const rows=occupancyFiltered();
    const csvTime=value=>fmtBeamTime(value)==='—'?'':fmtBeamTime(value);
    downloadCsvFile(`织轴占用计划_${fmtDay(occupancyWeekStart)}.csv`,[
      ['织轴编号','轴型','绑定车间','当前状态','工序','机台','预占开始','预占结束','预占时长','关联订单','批次','预计了机'],
      ...rows.map(row=>[row.beam_code,occupancyTypeValue(row),row.workshop_name||'',
        row.status?beamStatusLabel(row.status):'',row.operation_name||'',row.machine_code||'',
        csvTime(row.reserved_from),csvTime(row.reserved_to),occupancySpanNote(row.reserved_from,row.reserved_to),
        row.order_no||'',row.batch_no||'',csvTime(row.expected_off_machine_at)])
    ]);
    showToast(`已导出 ${weekRangeText()} 的 ${rows.length} 条织轴预占`);
  }

  function applyFilters(){
    const kw=document.getElementById('searchInput').value.trim().toLowerCase();
    const type=document.getElementById('typeFilter').value;
    const status=document.getElementById('statusFilter').value;
    const workshop=document.getElementById('areaFilter').value;
    // 现场按 ERP 档案找轴：缸号、产品号、来源订单、合同号、织轴号、业务员都要能搜到。
    filteredBeams=beams.filter(b=>(!kw||[b.code,b.assetCode,b.machine,b.order,b.batchNo,b.nextPlan,b.beamNo,b.dyeLotNo,b.productNo,b.sourceOrderNo,b.contractNo,b.businessPerson,b.specification,...b.compatibleMachines].some(v=>String(v||'').toLowerCase().includes(kw)))&&(!type||b.type===type)&&(!status||b.status===status)&&(!workshop||b.workshop===workshop));
    pager.reset();
    renderBeams();
  }

  const beamPageConfig = {
    ledger: {
      title:'织轴台账',
      subtitle:'按编号维护轴型、绑定车间、兼容织机、执行状态、实际了机与下一计划占用。',
      alertTitle:'织轴占用以正式排产预占为准',
      alertDesc:'织轴按编号预占；正式排产同时校验轴型、目标织机兼容、染色前空轴可用和未来了机释放，缺口属于硬约束。',
      alertAction:'查看需求预测',
      syncText:'同步织轴台账', exportText:'导出织轴台账', showAdd:true
    },
    plan: {
      title:'占用计划',
      subtitle:'按编号查看空轴→染色中→满轴→上织机中→使用中→了机待周转→空轴的全生命周期占用。',
      alertTitle:'占用计划分别展示计划与实际执行状态',
      alertDesc:'染色任务开始前即锁定具体空轴编号；执行延期不自动取消正式计划，而是形成红色织轴冲突等待计划员调整。',
      alertAction:'查看需求预测',
      syncText:'同步占用计划', exportText:'导出占用计划', showAdd:false
    },
    forecast: {
      title:'需求预测',
      subtitle:'结合目标织机兼容、当前空轴、预计了机、正式预占与周转缓冲滚动测算未来可用织轴。',
      alertTitle:'需求预测按锁定计划滚动测算',
      alertDesc:'优先调整染色/织造时窗、拆批错峰或调拨通用织轴；第一阶段不生成新增织轴采购建议。',
      alertAction:'重新测算',
      syncText:'同步排产数据', exportText:'导出需求预测', showAdd:false
    }
  };

  function setButtonText(button, text){
    if(!button) return;
    const svg = button.querySelector('svg');
    button.innerHTML = '';
    if(svg) button.appendChild(svg);
    button.appendChild(document.createTextNode((svg ? ' ' : '') + text));
  }
  // 同步与导出按钮是三个页签共用的，按当前页签决定拉什么数据、导什么表。
  let beamActiveTab='ledger';
  function switchTab(name){
    if(!beamPageConfig[name]) name='ledger';
    beamActiveTab=name;
    document.querySelectorAll('.beam-submenu-item').forEach(t=>t.classList.toggle('active',t.dataset.beamTab===name));
    document.querySelectorAll('.module-panel').forEach(p=>p.classList.toggle('active',p.id===`panel-${name}`));
    const cfg=beamPageConfig[name];
    document.getElementById('beamModuleTitle').textContent=cfg.title;
    document.getElementById('beamModuleSubtitle').textContent=cfg.subtitle;
    document.getElementById('beamAlertTitle').textContent=cfg.alertTitle;
    document.getElementById('beamAlertDesc').textContent=cfg.alertDesc;
    const alertBtn=document.getElementById('beamAlertAction');
    alertBtn.textContent=cfg.alertAction;
    alertBtn.dataset.openTab='forecast';
    setButtonText(document.getElementById('syncBtn'),cfg.syncText);
    setButtonText(document.getElementById('exportBtn'),cfg.exportText);
    document.getElementById('addBtn').style.display=cfg.showAdd?'inline-flex':'none';
    if(name==='forecast')loadForecast();
    if(name==='plan'){syncFilterOptions();loadOccupancy();}
  }

  document.querySelectorAll('.beam-submenu-item').forEach(t=>t.addEventListener('click',()=>switchTab(t.dataset.beamTab)));
  document.querySelectorAll('[data-open-tab]').forEach(el=>el.addEventListener('click',()=>{
    if(el.id==='beamAlertAction' && document.querySelector('.beam-submenu-item.active')?.dataset.beamTab==='forecast'){
      loadForecast();loadBeams();return;
    }
    switchTab(el.dataset.openTab);
  }));
  document.getElementById('beamForecastRefresh')?.addEventListener('click',()=>{loadBeams();loadForecast();});
  document.getElementById('beamForecastDays')?.addEventListener('change',loadForecast);
  document.getElementById('beamForecastType')?.addEventListener('change',()=>{if(forecastData)renderForecast(forecastData);});
  ['searchInput','typeFilter','statusFilter','areaFilter'].forEach(id=>document.getElementById(id).addEventListener(id==='searchInput'?'input':'change',applyFilters));
  document.getElementById('resetFilter').addEventListener('click',()=>{['searchInput','typeFilter','statusFilter','areaFilter'].forEach(id=>document.getElementById(id).value='');applyFilters();});
  document.getElementById('selectAll').addEventListener('change',e=>document.querySelectorAll('.row-check').forEach(c=>c.checked=e.target.checked));
  document.getElementById('beamTbody').addEventListener('click',e=>{
    const tr=e.target.closest('tr'); if(!tr)return;
    const code=tr.dataset.code;
    if(e.target.closest('.detail-link')) openDrawer(code);
    if(e.target.closest('.bind-link')) openBind(code);
    if(e.target.closest('.edit-beam-link')) openBeamEditor(code);
    if(e.target.closest('.delete-beam-link')) deleteBeam(code);
  });

  function machineTypeForBeam(b){return b.type.replace('轴型','织机');}
  function openDrawer(code){
    const b=beams.find(x=>x.code===code)||beams[0];
    document.getElementById('drawerTitle').textContent=b.code;
    document.getElementById('detailCode').textContent=b.code;
    document.getElementById('detailType').textContent=b.type;
    document.getElementById('detailArea').textContent=b.workshop;
    document.getElementById('detailCurrentArea').textContent=b.area;
    document.getElementById('detailUniversal').textContent=b.universal?'通用，可在兼容织机间调拨':'非通用';
    document.getElementById('detailStatus').innerHTML=`<span class="status ${statusClass[b.status]||'idle'}">${escapeHtml(b.status)}</span>`;
    document.getElementById('detailUsage').textContent=b.usage;
    document.getElementById('detailMachine').textContent=b.machine;
    document.getElementById('detailOrder').textContent=compactOrder(b);
    document.getElementById('detailStart').textContent=b.start;
    document.getElementById('detailRelease').textContent=b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?`实际了机 ${b.actualOffMachineAt}；周转完成 ${b.release}`:(b.release||'—');
    document.getElementById('detailNextPlan').textContent=b.nextPlan||'—';
    document.getElementById('detailNextStart').textContent=`${b.nextStart||'—'} ～ ${b.nextRelease||'—'}`;
    document.getElementById('detailMachineType').textContent=machineTypeForBeam(b);
    document.getElementById('detailCompatibleMachines').textContent=compatText(b);
    document.getElementById('detailTransferRule').textContent=b.universal?'通用：允许在兼容织机间调拨':'非通用：优先且限定绑定车间';
    document.getElementById('detailSpecification').textContent=dash(b.specification);
    document.getElementById('detailBeamNo').textContent=dash(b.beamNo);
    document.getElementById('detailDyeLotNo').textContent=dash(b.dyeLotNo);
    document.getElementById('detailProductNo').textContent=dash(b.productNo);
    document.getElementById('detailTotalWarpEnds').textContent=b.totalWarpEnds===null||b.totalWarpEnds===undefined?'—':String(b.totalWarpEnds);
    document.getElementById('detailWidth').textContent=b.width===null||b.width===undefined||b.width===''?'—':`${Number(b.width)} cm`;
    document.getElementById('detailDyeType').textContent=dash(b.dyeType);
    document.getElementById('detailBusinessPerson').textContent=dash(b.businessPerson);
    document.getElementById('detailSourceOrderNo').textContent=dash(b.sourceOrderNo);
    document.getElementById('detailContractNo').textContent=dash(b.contractNo);
    document.getElementById('detailInboundAt').textContent=fmtBeamTime(b.inboundAt);
    document.getElementById('detailOutboundAt').textContent=fmtBeamTime(b.outboundAt);
    document.getElementById('detailRemark').textContent=dash(b.remark);
    document.getElementById('drawerMask').classList.add('show');
    document.getElementById('detailDrawer').classList.add('show');
  }
  function closeDrawer(){document.getElementById('drawerMask').classList.remove('show');document.getElementById('detailDrawer').classList.remove('show');}
  document.getElementById('closeDrawer').onclick=closeDrawer;
  document.getElementById('drawerCloseBtn').onclick=closeDrawer;
  document.getElementById('drawerMask').onclick=closeDrawer;

  function openModal(id){document.getElementById('modalMask').classList.add('show');document.getElementById(id).classList.add('show');}
  function closeModals(){document.getElementById('modalMask').classList.remove('show');document.querySelectorAll('.modal').forEach(m=>m.classList.remove('show'));}

  // 轴型/绑定车间/区域/适配织机都取台账真实取值。原型内置的「2.2/2.3/2.5米轴型、
  // 织造一/二车间、织轴库A区」跟 ERP 口径（必佳乐新、4/13 这类）完全不是一个词，
  // 回填时选不中 → select 变空 → 一次保存就把轴型/库位写成空字符串。
  function fillBeamSelect(id, values, current, placeholder){
    const el=document.getElementById(id);if(!el)return;
    const options=[...new Set([current,...(values||[])].map(value=>String(value??'').trim()).filter(Boolean))];
    const text=String(current??'').trim();
    el.innerHTML=(placeholder?`<option value="">${escapeHtml(placeholder)}</option>`:'')+
      options.map(value=>`<option value="${escapeHtml(value)}"${value===text?' selected':''}>${escapeHtml(value)}</option>`).join('');
    // 新增场景 current 为空：此时不能把 value 置成空串——select 里没有空选项会变成
    // 「未选中」，select.value 变 ''，保存时 beam_type 提交空串被后端 422 打回。
    // 有占位选项时保持空（由占位项承担），否则落到第一项。
    el.value=options.includes(text)?text:(placeholder?'':options[0]||'');
  }
  // 适配织机列在各处都按「机台编码数组」消费（绑定弹窗、排产兼容校验），
  // 所以选项取设备台账机台编码，不要往里塞机型词。
  function ledgerMachineCodes(){
    return beamFormOptions.machines.map(row=>row.code);
  }
  function fillAdaptiveSelects(current){
    fillBeamSelect('newType',beamFormOptions.beam_types,current?.type,'请选择轴型');
    const workshopSelect=document.getElementById('newWorkshop');
    workshopSelect.innerHTML='<option value="">请选择车间</option>'+beamFormOptions.workshops.map(row=>`<option value="${row.id}">${escapeHtml(row.workshop_name)}</option>`).join('');
    workshopSelect.value=current?.workshopId?String(current.workshopId):'';
    const areaSelect=document.getElementById('newArea');
    areaSelect.innerHTML='<option value="">请选择当前所在车间</option>'+beamFormOptions.current_workshops.map(row=>`<option value="${row.id}">${escapeHtml(row.workshop_name)}</option>`).join('');
    areaSelect.value=current?.currentWorkshopId?String(current.currentWorkshopId):'';
    const machines=ledgerMachineCodes();
    // 适配织机默认「不指定」：空选项兜底，否则新增会默默把第一台机器写成兼容织机。
    fillBeamSelect('newMachineType',machines,(current?.compatibleMachines||[])[0],machines.length?'（不指定）':'（设备台账未加载）');
    for(const option of document.getElementById('newMachineType').options){
      const machine=beamFormOptions.machines.find(row=>row.code===option.value);
      if(machine)option.textContent=[machine.code,machine.model,machine.workshop_name].filter(Boolean).join(' · ');
    }
    if(!machines.length)document.getElementById('newMachineType').disabled=true;
    else document.getElementById('newMachineType').disabled=false;
  }
  // 新增与编辑共用同一个弹窗，切换时必须清干净，否则会把上一轴的值当默认值提交。
  function resetBeamForm(){
    document.getElementById('addModal').classList.toggle('beam-editing',!!beamEditingId);
    document.getElementById('beamFormTitle').textContent=beamEditingId?'编辑织轴':'新增织轴';
    document.getElementById('newRemark').placeholder=beamEditingId?'ERP 备注；验收、规格或固定绑定说明也写这里':'填写验收、规格或固定绑定说明';
    ['newAssetCode','newBeamNo','newDyeLotNo','newProductNo','newTotalWarpEnds','newWidth','newBusinessPerson',
     'newSpecification','newSourceOrderNo','newContractNo','newInboundAt','newOutboundAt','newRemark']
      .forEach(id=>{const el=document.getElementById(id);if(el)el.value='';});
    document.getElementById('newDyeType').value='';
    document.getElementById('newUniversal').value='1';
    const statusSelect=document.getElementById('newStatus');
    statusSelect.innerHTML='';
    (beamEditingId?Object.values(beamStatusMap):['空轴','染色中','满轴','上织机中','使用中','了机待周转']).forEach(label=>{
      if(!Array.from(statusSelect.options).some(option=>option.value===label)){
        const option=document.createElement('option');option.value=label;option.textContent=label;statusSelect.appendChild(option);
      }
    });
    statusSelect.value=beamEditingId?'待核实':'空轴';
    statusSelect.disabled=!!beamEditingId;
    statusSelect.title=beamEditingId?'实际状态随染色、上机、了机及回空业务事件更新':'登记织轴当前的实际初始状态';
  }
  document.getElementById('addBtn').addEventListener('click',async()=>{const button=document.getElementById('addBtn');if(button.disabled)return;button.disabled=true;try{await loadBeamFormOptions();beamEditingId=null;document.getElementById('newCode').value='';document.getElementById('newCode').disabled=false;resetBeamForm();fillAdaptiveSelects(null);openModal('addModal');}catch(error){showToast(`表单加载失败：${error.message}`);}finally{button.disabled=false;}});
  document.querySelectorAll('[data-close-modal],[data-close-bind]').forEach(b=>b.addEventListener('click',closeModals));
  document.getElementById('modalMask').addEventListener('click',closeModals);

  function openBind(code){
    const b=beams.find(x=>x.code===code)||beams[0];
    document.getElementById('bindBeamCode').value=b.code;
    document.getElementById('bindOrder').value=compactOrder(b)==='—'?'':compactOrder(b);
    const select=document.getElementById('bindMachine');
    select.innerHTML=b.compatibleMachines.map(id=>`<option value="${escapeHtml(id)}" ${id===b.machine?'selected':''}>${escapeHtml(id)}（${escapeHtml(machineTypeForBeam(b))}，兼容）</option>`).join('');
    openModal('bindModal');
  }
  document.getElementById('bindFromDrawer').addEventListener('click',()=>{const code=document.getElementById('detailCode').textContent;closeDrawer();openBind(code);});

  async function openBeamEditor(code){
    const item=beams.find(row=>row.code===code);if(!item)return;
    try{await loadBeamFormOptions();}catch(error){showToast(`表单加载失败：${error.message}`);return;}
    beamEditingId=item.id;
    document.getElementById('newCode').value=item.code;document.getElementById('newCode').disabled=true;
    resetBeamForm();
    fillAdaptiveSelects(item);
    document.getElementById('newStatus').value=item.status;
    document.getElementById('newUniversal').value=item.universal?'1':'0';
    document.getElementById('newAssetCode').value=item.assetCode||'';
    document.getElementById('newBeamNo').value=item.beamNo;
    document.getElementById('newDyeLotNo').value=item.dyeLotNo;
    document.getElementById('newProductNo').value=item.productNo;
    document.getElementById('newTotalWarpEnds').value=item.totalWarpEnds??'';
    document.getElementById('newWidth').value=item.width??'';
    document.getElementById('newDyeType').value=item.dyeType||'';
    document.getElementById('newBusinessPerson').value=item.businessPerson;
    document.getElementById('newSpecification').value=item.specification;
    document.getElementById('newSourceOrderNo').value=item.sourceOrderNo;
    document.getElementById('newContractNo').value=item.contractNo;
    document.getElementById('newInboundAt').value=toLocalInput(item.inboundAt);
    document.getElementById('newOutboundAt').value=toLocalInput(item.outboundAt);
    document.getElementById('newRemark').value=item.remark;
    openModal('addModal');
  }
  async function deleteBeam(code){
    const item=beams.find(row=>row.code===code);if(!item||!confirm(`确认删除织轴 ${code} 吗？`))return;
    try{await beamApi(`/xinlan/beams/${item.id}`,{method:'DELETE'});beams=beams.filter(row=>row.code!==code);filteredBeams=filteredBeams.filter(row=>row.code!==code);window.XinlanMasterData?.registerBeams(beams);renderBeams();showToast('织轴已删除');}catch(error){showToast(`删除失败：${error.message}`);}
  }
  // 弹窗里 ERP 档案区的取值：文本空串一律落 NULL，数值/时间做类型转换，避免把 '' 写进数值列。
  function readBeamText(id){const v=document.getElementById(id).value.trim();return v||null;}
  function readBeamNumber(id){const v=document.getElementById(id).value.trim();if(!v)return null;const n=Number(v);return Number.isFinite(n)?n:null;}
  function readBeamTime(id){const v=document.getElementById(id).value.trim();if(!v)return null;const d=new Date(v);return Number.isNaN(d.getTime())?null:d.toISOString();}
  function readBeamArchive(){
    return {beam_no:readBeamText('newBeamNo'),dye_lot_no:readBeamText('newDyeLotNo'),product_no:readBeamText('newProductNo'),
            total_warp_ends:readBeamNumber('newTotalWarpEnds'),width:readBeamNumber('newWidth'),dye_type:readBeamText('newDyeType'),
            business_person_name:readBeamText('newBusinessPerson'),specification:readBeamText('newSpecification'),
            source_order_no:readBeamText('newSourceOrderNo'),contract_no:readBeamText('newContractNo'),
            inbound_at:readBeamTime('newInboundAt'),outbound_at:readBeamTime('newOutboundAt'),remark:readBeamText('newRemark')};
  }
  document.getElementById('saveNewBeam').addEventListener('click',async()=>{
    const saveButton=document.getElementById('saveNewBeam');
    if(saveButton.disabled)return;
    const code=document.getElementById('newCode').value.trim();
    if(!code){showToast('请填写织轴编号');return;}
    if(!beamEditingId&&beams.some(b=>b.code===code)){showToast('织轴编号已存在');return;}
    const type=document.getElementById('newType').value.trim();
    const currentWorkshopId=Number(document.getElementById('newArea').value)||null, status=backendBeamStatus(document.getElementById('newStatus').value);
    const workshopId=Number(document.getElementById('newWorkshop').value)||null;
    if(!type){showToast('请选择或填写轴型');return;}
    if(!workshopId){showToast('请选择绑定车间');return;}
    if(!currentWorkshopId){showToast('请选择当前所在车间');return;}
    const assetCode=readBeamText('newAssetCode');
    const universal=document.getElementById('newUniversal').value==='1';
    const machineSel=document.getElementById('newMachineType').value;
    const compatible=machineSel?[machineSel]:[];
    const editing=beamEditingId?beams.find(item=>item.id===beamEditingId):null;
    let payload;
    if(editing){
      // 只发改动过的列：后端 BeamUpdate 是 exclude_unset，未提交的列保持原值。
      // 原来固定提交 capacity/width/specification，等于每改一次状态就把容量、门幅、规格清成空值。
      payload={};
      if(String(editing.assetCode||'')!==String(assetCode||''))payload.asset_code=assetCode;
      if(String(type).trim()!==String(editing.type).trim())payload.beam_type=type;
      if(currentWorkshopId!==editing.currentWorkshopId)payload.current_workshop_id=currentWorkshopId;
      // 档案编辑不推进实际生命周期，状态由真实业务事件接口更新。
      if(workshopId!==editing.workshopId)payload.workshop_id=workshopId;
      if(universal!==editing.universal)payload.is_universal=universal;
      if(machineSel!==(editing.compatibleMachines[0]||''))payload.compatible_machine_types=compatible;
      const archived=readBeamArchive(),current={beam_no:editing.beamNo,dye_lot_no:editing.dyeLotNo,product_no:editing.productNo,
        total_warp_ends:editing.totalWarpEnds,width:editing.width,dye_type:editing.dyeType,
        business_person_name:editing.businessPerson,specification:editing.specification,
        source_order_no:editing.sourceOrderNo,contract_no:editing.contractNo,
        inbound_at:editing.inboundAt,outbound_at:editing.outboundAt,remark:editing.remark};
      Object.keys(archived).forEach(key=>{if(fieldChanged(current[key],archived[key]))payload[key]=archived[key];});
      if(!Object.keys(payload).length){closeModals();beamEditingId=null;document.getElementById('newCode').disabled=false;showToast('没有需要保存的改动');return;}
    }else{
      payload={beam_code:code,beam_type:type,asset_code:assetCode,capacity:null,capacity_unit:'M',workshop_id:workshopId,
               current_workshop_id:currentWorkshopId,status,is_universal:universal,compatible_machine_types:compatible,
               ...readBeamArchive()};
    }
    saveButton.disabled=true;
    try{const row=await beamApi(beamEditingId?`/xinlan/beams/${beamEditingId}`:'/xinlan/beams',{method:beamEditingId?'PUT':'POST',body:JSON.stringify(payload)});const mapped=mapBeamRow(row);if(beamEditingId){beams=beams.map(item=>item.id===beamEditingId?mapped:item);}else{beams.unshift(mapped);}filteredBeams=[...beams];window.XinlanMasterData?.registerBeams(beams);syncFilterOptions();renderBeams();closeModals();beamEditingId=null;document.getElementById('newCode').disabled=false;showToast('织轴已保存成功');}catch(error){showToast(`织轴保存失败：${error.message}`);}finally{saveButton.disabled=false;}
  });

  document.getElementById('confirmBind').addEventListener('click',()=>{
    const code=document.getElementById('bindBeamCode').value,b=beams.find(x=>x.code===code),machine=document.getElementById('bindMachine').value;
    if(!b)return;
    if(machine&&!b.compatibleMachines.includes(machine)){showToast('目标织机与该织轴不兼容');return;}
    const orderText=document.getElementById('bindOrder').value||'待指定';
    b.nextPlan=orderText;b.nextStart='待正式排产';b.nextRelease='待正式排产';
    applyFilters();window.XinlanMasterData?.registerBeams(beams);closeModals();showToast('下一计划预占已更新；当前执行状态未被人工改写');
  });

  const toast=document.getElementById('toast');let toastTimer;
  function showToast(text){document.getElementById('toastText').textContent=text;toast.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.classList.remove('show'),2200);}
  document.getElementById('syncBtn').addEventListener('click',async()=>{
    const overlay=document.getElementById('syncOverlay');overlay.classList.add('show');
    try{
      if(beamActiveTab==='plan'){
        const ok=await loadOccupancy();
        overlay.classList.remove('show');
        showToast(ok?'占用计划已同步':'占用计划同步失败');
        return;
      }
      await loadBeams();overlay.classList.remove('show');showToast('织轴台账已从后端同步');
    }catch(error){overlay.classList.remove('show');showToast(`同步失败：${error.message}`);}
  });
  document.getElementById('exportBtn').addEventListener('click',async()=>{
    if(beamActiveTab==='plan'){exportOccupancy();return;}
    if(beamActiveTab==='forecast'){
      if(!forecastData){showToast('请先读取需求预测');return;}
      downloadCsvFile('织轴需求预测.csv',[
        ['日期','轴型','期初空闲','预计释放','锁定任务需求','待排任务需求','预计可用','预测缺口','建议'],
        ...forecastRows().map(r=>[r.date,r.beam_type,r.opening_available,r.expected_release,r.locked_demand,r.pending_demand,r.expected_available,r.gap??'待确认',r.suggestion]),
        ['测算说明',forecastData.methodology],['需求根数未登记批次',forecastData.unquantified_batches||0]
      ]);return;
    }
    const button=document.getElementById('exportBtn');
    if(button.disabled)return;
    button.disabled=true;
    try{
      const rows=filteredBeams.map(b=>[b.code,b.type,b.workshop,b.universal?'通用':'非通用',b.status,b.machine,compactOrder(b),b.actualOffMachineAt&&b.actualOffMachineAt!=='—'?b.actualOffMachineAt:b.release,b.nextPlan,`${b.nextStart} ～ ${b.nextRelease}`,compatText(b)]);
      await window.XinlanBeamExport.downloadLedger(rows);
      showToast('织轴台账已导出');
    }catch(error){showToast(`导出失败：${error.message}`);}
    finally{button.disabled=false;}
  });

  const admin=document.getElementById('adminBox');
  admin.addEventListener('click',e=>{e.stopPropagation();admin.classList.toggle('open');});
  document.addEventListener('click',()=>admin.classList.remove('open'));
  admin.querySelector('.admin-menu').addEventListener('click',e=>e.stopPropagation());

  renderBeams();
  switchTab('ledger');
  // 台账全量（线上 1.4 万根轴 × 41 列约 17.7MB）不在脚本求值时拉取：登录落地页是产线监控，
  // 在启动并发波里拉这份数据会明显拖慢首屏。改为织轴管理首次激活时再请求，页面内搜索/导出/编辑仍用全量。
  let beamLedgerRequested=false;
  function requestBeamLedger(){if(beamLedgerRequested)return;beamLedgerRequested=true;loadBeams();}
  window.addEventListener('xinlan:module-changed',event=>{if(event.detail?.name==='warp-beam')requestBeamLedger();});
})();
