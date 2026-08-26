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
  window.XinlanAPSPolicy?.bindSettings(root);

(function(){
  const qs=(s,p=document)=>p.querySelector(s), qsa=(s,p=document)=>[...p.querySelectorAll(s)];
  const toast=qs('#toast');
  let dirty=false, modalMode='', editRow=null;
  const erpDefaults={
    name:'鑫兰 ERP 生产系统',enabled:false,interfaceType:'rest',timeout:10,companyCode:'XL01',timezone:'Asia/Shanghai',
    rest:{baseUrl:'',apiPrefix:'/api/v1',healthPath:'/api/health',sslVerify:true,authType:'appkey',appKey:'',appSecret:'',bearerToken:'',username:'',password:''},
    webservice:{wsdlUrl:'',soapVersion:'1.2',namespace:'http://tempuri.org/',serviceName:'ErpDataService',bindingName:'ErpDataServiceSoap12',testMethod:'Ping',sslVerify:true,authType:'basic',username:'',password:'',certificate:'',certificatePassword:''},
    database:{dbType:'sqlserver',host:'',port:1433,dbName:'',schema:'dbo',maxConnections:5,username:'',password:'',charset:'UTF-8',ssl:false,readonly:true},
    syncDirection:'erpToAps',syncMode:'scheduleTrigger',syncModes:{rest:'scheduleTrigger',webservice:'schedule',database:'dbIncremental'},syncInterval:30,retryCount:3,incrementField:'LASTUPD',pageSize:500,initialDays:90,
    objects:{orders:true,bom:true,material:true,inventory:true,workOrder:true,customer:false},
    sources:{
      rest:{orders:'/orders',bom:'/bom',material:'/materials',inventory:'/inventory',workOrder:'/work-orders'},
      webservice:{orders:'GetOrders',bom:'GetProductBom',material:'GetMaterials',inventory:'GetInventory',workOrder:'GetWorkOrders'},
      database:{orders:'V_APS_SALES_ORDER',bom:'V_APS_PRODUCT_BOM',material:'V_APS_MATERIAL',inventory:'V_APS_INVENTORY',workOrder:'V_APS_WORK_ORDER'}
    },
    scopeEnabled:{orders:true,bom:true,material:true,inventory:true,workOrder:true},lastTestAt:'',lastLatency:'',connectionOk:true
  };
  function normalizeErpConfig(raw={}){
    const cfg=JSON.parse(JSON.stringify(erpDefaults));
    const common=['name','enabled','interfaceType','timeout','companyCode','timezone','syncDirection','syncMode','syncInterval','retryCount','incrementField','pageSize','initialDays','lastTestAt','lastLatency','connectionOk'];
    common.forEach(k=>{if(raw[k]!==undefined)cfg[k]=raw[k]});
    cfg.syncModes={...cfg.syncModes,...(raw.syncModes||{})};
    if(raw.syncMode!==undefined&&!raw.syncModes)cfg.syncModes[cfg.interfaceType||'rest']=raw.syncMode;
    cfg.rest={...cfg.rest,...(raw.rest||{})};
    cfg.webservice={...cfg.webservice,...(raw.webservice||{})};
    cfg.database={...cfg.database,...(raw.database||{})};
    cfg.objects={...cfg.objects,...(raw.objects||{})};
    cfg.scopeEnabled={...cfg.scopeEnabled,...(raw.scopeEnabled||{})};
    cfg.sources={
      rest:{...cfg.sources.rest,...(raw.sources?.rest||{})},
      webservice:{...cfg.sources.webservice,...(raw.sources?.webservice||{})},
      database:{...cfg.sources.database,...(raw.sources?.database||{})}
    };
    // 兼容旧版配置结构
    if(raw.baseUrl!==undefined)cfg.rest.baseUrl=raw.baseUrl;
    if(raw.apiPrefix!==undefined)cfg.rest.apiPrefix=raw.apiPrefix;
    if(raw.healthPath!==undefined)cfg.rest.healthPath=raw.healthPath;
    if(raw.sslVerify!==undefined)cfg.rest.sslVerify=raw.sslVerify;
    if(raw.authType!==undefined)cfg.rest.authType=raw.authType;
    ['appKey','appSecret','bearerToken','username','password'].forEach(k=>{if(raw[k]!==undefined)cfg.rest[k]=raw[k]});
    if(raw.endpoints)cfg.sources.rest={...cfg.sources.rest,...raw.endpoints};
    return cfg;
  }
  let erpConfig=normalizeErpConfig(erpDefaults);

  function showToast(text,type='success'){
    qs('#toastText').textContent=text;
    qs('#toastIcon').textContent=type==='success'?'✓':'!';
    toast.className='toast show '+type;
    clearTimeout(showToast.timer); showToast.timer=setTimeout(()=>toast.className='toast',2200);
  }
  function setDirty(value=true){
    dirty=value;
    qs('#dirtyState').classList.toggle('changed',dirty);
    qs('#dirtyText').textContent=dirty?'有未保存的更改':'配置已保存';
  }

  // 左侧设置导航
  qsa('.setting-nav-item').forEach(item=>item.addEventListener('click',()=>{
    qsa('.setting-nav-item').forEach(x=>x.classList.remove('active'));
    item.classList.add('active');
    qsa('.setting-panel').forEach(x=>x.classList.remove('active'));
    qs('#panel-'+item.dataset.panel).classList.add('active');
    qs('.content').scrollTop=0;
  }));

  // 搜索设置项
  qs('#settingsSearch').addEventListener('input',e=>{
    const kw=e.target.value.trim().toLowerCase();
    if(!kw){qsa('.setting-nav-item').forEach(x=>x.style.display='');return;}
    qsa('.setting-nav-item').forEach(item=>{
      const panel=qs('#panel-'+item.dataset.panel);
      const text=(item.textContent+' '+(panel?.dataset.search||'')+' '+(panel?.innerText||'')).toLowerCase();
      item.style.display=text.includes(kw)?'flex':'none';
    });
  });

  // 交互控件脏状态
  document.addEventListener('input',e=>{
    if(e.target.matches('.config-input, input[type="checkbox"], input[type="radio"]')){setDirty(true);updateWeight();}
  });
  qsa('.config-switch').forEach(sw=>sw.addEventListener('click',()=>{
    sw.classList.toggle('on');
    const label=sw.nextElementSibling;
    if(label) label.textContent=sw.classList.contains('on')?(label.textContent==='严格校验'?'严格校验':'启用'):'停用';
    setDirty(true);
  }));

  function updateWeight(){
    let total=0;
    qsa('.weight-row').forEach(row=>{
      const val=Math.max(0,Math.min(100,Number(qs('.weight-input',row).value)||0));
      total+=val; qs('.weight-fill',row).style.width=val+'%';
    });
    const box=qs('#weightTotal');
    qs('strong',box).textContent=total+'%';
    box.classList.toggle('invalid',total!==100);
  }
  updateWeight();

  // ERP 集成配置
  const erpMask=qs('#erpModalMask');
  const erpCommonFieldIds={
    name:'erpName',interfaceType:'erpInterfaceType',timeout:'erpTimeout',companyCode:'erpCompanyCode',timezone:'erpTimezone',
    syncDirection:'erpSyncDirection',syncInterval:'erpSyncInterval',retryCount:'erpRetryCount',incrementField:'erpIncrementField',pageSize:'erpPageSize',initialDays:'erpInitialDays'
  };
  const erpRestFieldIds={baseUrl:'erpRestBaseUrl',apiPrefix:'erpRestApiPrefix',healthPath:'erpRestHealthPath',authType:'erpRestAuthType',appKey:'erpRestAppKey',appSecret:'erpRestAppSecret',bearerToken:'erpRestBearerToken',username:'erpRestUsername',password:'erpRestPassword'};
  const erpWsFieldIds={wsdlUrl:'erpWsdlUrl',soapVersion:'erpSoapVersion',namespace:'erpWsNamespace',serviceName:'erpWsServiceName',bindingName:'erpWsBindingName',testMethod:'erpWsTestMethod',authType:'erpWsAuthType',username:'erpWsUsername',password:'erpWsPassword',certificate:'erpWsCertificate',certificatePassword:'erpWsCertificatePassword'};
  const erpDbFieldIds={dbType:'erpDbType',host:'erpDbHost',port:'erpDbPort',dbName:'erpDbName',schema:'erpDbSchema',maxConnections:'erpDbMaxConnections',username:'erpDbUsername',password:'erpDbPassword',charset:'erpDbCharset'};
  const erpObjectIds={orders:'erpObjOrders',bom:'erpObjBom',material:'erpObjMaterial',inventory:'erpObjInventory',workOrder:'erpObjWorkOrder',customer:'erpObjCustomer'};
  const erpSyncOptions={
    rest:[['scheduleTrigger','定时 + 事件触发'],['schedule','仅定时'],['trigger','仅事件触发']],
    webservice:[['schedule','定时同步'],['scheduleCallback','定时 + ERP 回调']],
    database:[['dbIncremental','定时增量同步'],['dbFullCheck','定时增量 + 全量校验'],['cdc','数据库变更捕获（CDC）']]
  };
  const erpSourceUi={
    rest:{header:'ERP 接口地址',title:'接口与主键映射',tip:'维护各业务对象的相对接口路径',notice:'ⓘ REST API 测试会验证服务地址、身份认证、健康检查接口及订单接口返回结构。'},
    webservice:{header:'WebService 方法',title:'方法与主键映射',tip:'维护各业务对象对应的 SOAP 方法名称',notice:'ⓘ WebService 测试会解析 WSDL，并验证服务、绑定、认证、测试方法及返回结构。'},
    database:{header:'源表、视图或查询',title:'数据源与主键映射',tip:'建议使用只读视图，不直接读取复杂业务表',notice:'ⓘ 数据库直连测试会验证网络、登录、Schema、只读权限、测试查询及增量字段。'}
  };
  let erpUiType='rest';
  let erpDraftSources=JSON.parse(JSON.stringify(erpDefaults.sources));
  let erpDraftSyncModes={...erpDefaults.syncModes};

  function setSwitch(el,on,label){
    if(!el)return;el.classList.toggle('on',!!on);
    if(label)label.textContent=on?'启用':'停用';
  }
  function setFieldValues(map,data){
    Object.entries(map).forEach(([key,id])=>{const el=qs('#'+id);if(el)el.value=data?.[key]??''});
  }
  function readFieldValues(map,target){
    Object.entries(map).forEach(([key,id])=>{const el=qs('#'+id);if(!el)return;target[key]=el.type==='number'?Number(el.value||0):el.value.trim()});
  }
  function updateErpAuthRows(){
    const restType=qs('#erpRestAuthType')?.value||'none';
    qsa('.erp-rest-auth-row').forEach(el=>el.style.display=(el.dataset.auth||'').split(/\s+/).includes(restType)?'':'none');
    const wsType=qs('#erpWsAuthType')?.value||'none';
    qsa('.erp-ws-auth-row').forEach(el=>el.style.display=(el.dataset.auth||'').split(/\s+/).includes(wsType)?'':'none');
  }
  function captureErpSourceDraft(type=erpUiType){
    if(!type)return;
    erpDraftSources[type]=erpDraftSources[type]||{};
    qsa('.erp-source').forEach(el=>erpDraftSources[type][el.dataset.key]=el.value.trim());
    const mode=qs('#erpSyncMode')?.value;
    if(mode)erpDraftSyncModes[type]=mode;
  }
  function renderErpSources(type){
    const values=erpDraftSources[type]||{};
    qsa('.erp-source').forEach(el=>el.value=values[el.dataset.key]??'');
    const ui=erpSourceUi[type];
    qs('#erpSourceHeader').textContent=ui.header;
    qs('#erpMappingTitle').textContent=ui.title;
    qs('#erpMappingTip').textContent=ui.tip;
    qs('#erpScopeNotice').textContent=ui.notice;
  }
  function renderErpSyncOptions(type){
    const select=qs('#erpSyncMode');
    const options=erpSyncOptions[type]||erpSyncOptions.rest;
    select.innerHTML=options.map(([v,t])=>`<option value="${v}">${t}</option>`).join('');
    const preferred=erpDraftSyncModes[type];
    select.value=options.some(([v])=>v===preferred)?preferred:options[0][0];
    erpDraftSyncModes[type]=select.value;
    const direction=qs('#erpSyncDirection');
    if(type==='database'){
      direction.value='erpToAps';direction.disabled=true;
      qs('#erpSyncModeNotice').textContent='数据库直连默认仅允许 ERP → 辅助排程的只读同步。需要写回时，应单独配置写回账号、目标存储过程、事务控制和失败回滚。';
      qs('#erpSyncSectionTip').textContent='建议使用定时增量同步，并定期执行全量一致性校验';
      qs('#erpPageSizeLabel').textContent='单批读取数量';
    }else if(type==='webservice'){
      direction.disabled=false;
      qs('#erpSyncModeNotice').textContent='WebService 通常以定时同步为主；只有 ERP 明确提供回调服务时，才启用“定时 + ERP 回调”。';
      qs('#erpSyncSectionTip').textContent='建议优先采用定时同步，避免高频 SOAP 调用影响 ERP';
      qs('#erpPageSizeLabel').textContent='单次返回数量';
    }else{
      direction.disabled=false;
      qs('#erpSyncModeNotice').textContent='REST API 可采用定时同步、事件触发或两者组合。事件触发需由 ERP 提供可靠的回调或消息机制。';
      qs('#erpSyncSectionTip').textContent='建议以增量同步为主，定时全量校验为辅';
      qs('#erpPageSizeLabel').textContent='单页数据量';
    }
  }
  function updateErpInterfaceUI(type=qs('#erpInterfaceType').value,options={}){
    if(!options.skipCapture)captureErpSourceDraft(erpUiType);
    erpUiType=type;
    qsa('.erp-interface-block').forEach(el=>el.classList.toggle('active',el.dataset.interface===type));
    renderErpSyncOptions(type);
    renderErpSources(type);
    updateErpAuthRows();
    resetErpTestBox();
  }
  function fillErpForm(){
    erpConfig=normalizeErpConfig(erpConfig);
    setFieldValues(erpCommonFieldIds,erpConfig);
    setFieldValues(erpRestFieldIds,erpConfig.rest);
    setFieldValues(erpWsFieldIds,erpConfig.webservice);
    setFieldValues(erpDbFieldIds,erpConfig.database);
    Object.entries(erpObjectIds).forEach(([key,id])=>{const el=qs('#'+id);if(el)el.checked=!!erpConfig.objects[key]});
    qsa('.erp-scope-enable').forEach(el=>el.checked=erpConfig.scopeEnabled[el.dataset.key]!==false);
    setSwitch(qs('#erpEnabledSwitch'),erpConfig.enabled,qs('#erpEnabledLabel'));
    setSwitch(qs('#erpRestSslSwitch'),erpConfig.rest.sslVerify,qs('#erpRestSslLabel'));
    setSwitch(qs('#erpWsSslSwitch'),erpConfig.webservice.sslVerify,qs('#erpWsSslLabel'));
    setSwitch(qs('#erpDbSslSwitch'),erpConfig.database.ssl,qs('#erpDbSslLabel'));
    setSwitch(qs('#erpDbReadonlySwitch'),erpConfig.database.readonly,qs('#erpDbReadonlyLabel'));
    erpDraftSources=JSON.parse(JSON.stringify(erpConfig.sources));
    erpDraftSyncModes={...erpDefaults.syncModes,...(erpConfig.syncModes||{})};
    erpUiType=erpConfig.interfaceType||'rest';
    qs('#erpInterfaceType').value=erpUiType;
    updateErpInterfaceUI(erpUiType,{skipCapture:true});
    resetErpTestBox();
  }
  function readErpForm(){
    captureErpSourceDraft(erpUiType);
    const next=normalizeErpConfig(erpConfig);
    readFieldValues(erpCommonFieldIds,next);
    next.interfaceType=qs('#erpInterfaceType').value;
    next.enabled=qs('#erpEnabledSwitch').classList.contains('on');
    readFieldValues(erpRestFieldIds,next.rest);
    readFieldValues(erpWsFieldIds,next.webservice);
    readFieldValues(erpDbFieldIds,next.database);
    next.rest.sslVerify=qs('#erpRestSslSwitch').classList.contains('on');
    next.webservice.sslVerify=qs('#erpWsSslSwitch').classList.contains('on');
    next.database.ssl=qs('#erpDbSslSwitch').classList.contains('on');
    next.database.readonly=qs('#erpDbReadonlySwitch').classList.contains('on');
    next.objects={};Object.entries(erpObjectIds).forEach(([key,id])=>next.objects[key]=qs('#'+id).checked);
    next.sources=JSON.parse(JSON.stringify(erpDraftSources));
    next.syncModes={...erpDraftSyncModes};
    next.syncMode=next.syncModes[next.interfaceType]||qs('#erpSyncMode').value;
    next.scopeEnabled={};qsa('.erp-scope-enable').forEach(el=>next.scopeEnabled[el.dataset.key]=el.checked);
    return next;
  }
  function validateErpConfig(cfg,show=true){
    let msg='';
    const type=cfg.interfaceType;
    if(!cfg.name)msg='请填写连接名称';
    else if(cfg.timeout<1)msg='连接超时必须大于 0 秒';
    else if(type==='rest'){
      const c=cfg.rest;
      if(!c.baseUrl)msg='请填写 REST API 服务地址';
      else if(!/^https?:\/\//i.test(c.baseUrl))msg='REST API 服务地址必须以 http:// 或 https:// 开头';
      else if(c.authType==='appkey'&&(!c.appKey||!c.appSecret))msg='请填写 AppKey 和 AppSecret';
      else if(c.authType==='bearer'&&!c.bearerToken)msg='请填写 Bearer Token';
      else if(c.authType==='basic'&&(!c.username||!c.password))msg='请填写 REST API 用户名和密码';
    }else if(type==='webservice'){
      const c=cfg.webservice;
      if(!c.wsdlUrl)msg='请填写 WSDL 地址';
      else if(!/^https?:\/\//i.test(c.wsdlUrl))msg='WSDL 地址必须以 http:// 或 https:// 开头';
      else if(!c.namespace)msg='请填写 WebService 命名空间';
      else if(!c.testMethod)msg='请填写测试方法';
      else if(['basic','wssecurity'].includes(c.authType)&&(!c.username||!c.password))msg='请填写 WebService 用户名和密码';
      else if(c.authType==='certificate'&&!c.certificate)msg='请填写客户端证书';
    }else if(type==='database'){
      const c=cfg.database;
      if(!c.host)msg='请填写数据库服务器地址';
      else if(!c.port||c.port<1||c.port>65535)msg='请填写有效的数据库端口';
      else if(!c.dbName)msg='请填写数据库或服务名';
      else if(!c.username||!c.password)msg='请填写数据库用户名和密码';
      else if(!c.readonly)msg='数据库直连必须启用只读连接';
    }
    if(!msg&&cfg.syncInterval<1)msg='同步频率必须大于 0 分钟';
    const enabledSources=Object.keys(cfg.scopeEnabled||{}).filter(k=>cfg.scopeEnabled[k]);
    if(!msg&&enabledSources.some(k=>!(cfg.sources?.[type]?.[k]||'').trim()))msg='请为已启用的数据对象填写数据来源';
    if(msg&&show)showToast(msg,'error');
    return !msg;
  }
  function connectionSignature(cfg){
    const type=cfg.interfaceType;
    return JSON.stringify({type,timeout:cfg.timeout,companyCode:cfg.companyCode,profile:cfg[type==='webservice'?'webservice':type]});
  }
  function updateErpCard(){
    const card=qs('#erpIntegrationCard');if(!card)return;
    const pill=qs('#erpStatusPill');
    if(!erpConfig.enabled){pill.className='pill gray status-pill';pill.textContent='已停用'}
    else if(erpConfig.connectionOk){pill.className='pill green status-pill';pill.textContent='已连接'}
    else{pill.className='pill yellow status-pill';pill.textContent='待测试'}
    const type=erpConfig.interfaceType||'rest';
    const mode=erpConfig.syncModes?.[type]||erpConfig.syncMode;
    const modeMap={scheduleTrigger:'定时 + 事件触发',schedule:'定时同步',trigger:'事件触发',scheduleCallback:'定时 + ERP 回调',dbIncremental:'定时增量',dbFullCheck:'增量 + 全量校验',cdc:'CDC 变更捕获'};
    qs('#erpSyncMeta').textContent=(type==='rest'?'REST API':type==='webservice'?'WebService':'数据库直连')+' · '+(modeMap[mode]||mode)+' · '+erpConfig.syncInterval+' 分钟';
    qs('#erpLastSyncMeta').textContent=erpConfig.lastTestAt?'最近测试：'+erpConfig.lastTestAt:'上次同步：08:30';
    const modalStatus=qs('#erpModalStatus');
    if(modalStatus){modalStatus.className=pill.className.replace('status-pill','').trim();modalStatus.textContent=pill.textContent}
  }
  function resetErpTestBox(){
    const box=qs('#erpTestBox');if(!box)return;box.className='erp-test-box';qs('#erpTestSummary').textContent='等待测试';qs('#erpTestList').innerHTML='';qs('#erpTestResult').innerHTML='';
  }
  function selectErpTab(name){
    qsa('.erp-tab').forEach(el=>el.classList.toggle('active',el.dataset.erpTab===name));
    qsa('.erp-pane').forEach(el=>el.classList.toggle('active',el.dataset.erpPane===name));
  }
  function openErpModal(tab='connection'){fillErpForm();selectErpTab(tab);erpMask.classList.add('open')}
  function closeErpModal(){erpMask.classList.remove('open')}
  function getErpTestPlan(cfg){
    const type=cfg.interfaceType;
    if(type==='webservice'){
      const c=cfg.webservice;
      return {failKey:c.wsdlUrl,status:'SOAP OK',steps:[
        ['WSDL 地址可访问',c.wsdlUrl],['服务定义解析成功',(c.serviceName||'默认服务')+' · SOAP '+c.soapVersion],['身份认证通过',c.authType==='none'?'内网免认证':c.authType],['测试方法调用成功',c.testMethod],['返回数据结构校验通过','订单对象字段完整']
      ]};
    }
    if(type==='database'){
      const c=cfg.database;
      return {failKey:c.host,status:'SQL OK',steps:[
        ['服务器和端口可达',c.host+':'+c.port],['数据库登录成功',c.username],['数据库或 Schema 可访问',c.dbName+(c.schema?'.'+c.schema:'')],['只读权限校验通过',c.readonly?'只读账号':'权限异常'],['测试查询执行成功',cfg.sources.database.orders],['增量字段存在',cfg.incrementField]
      ]};
    }
    const c=cfg.rest;
    return {failKey:c.baseUrl,status:'HTTP 200',steps:[
      ['服务地址可达',c.baseUrl],['身份认证通过',c.authType==='none'?'内网免认证':c.authType.toUpperCase()],['健康检查接口正常',(c.healthPath||'/api/health')+' · HTTP 200'],['订单接口结构校验通过',(c.apiPrefix||'')+(cfg.sources.rest.orders||'/orders')]
    ]};
  }
  function runErpConnectionTest(fromCard=false){
    const cfg=fromCard?normalizeErpConfig(erpConfig):readErpForm();
    if(!validateErpConfig(cfg,true)){if(!fromCard)selectErpTab('connection');return}
    if(fromCard){openErpModal('connection');fillErpForm()}
    const box=qs('#erpTestBox'),summary=qs('#erpTestSummary'),list=qs('#erpTestList'),result=qs('#erpTestResult');
    const plan=getErpTestPlan(cfg);
    box.className='erp-test-box show testing';summary.textContent='正在验证 ERP 连接，请稍候…';result.innerHTML='';
    list.innerHTML=plan.steps.map((x,i)=>`<div class="erp-test-step" data-step="${i}"><span class="mark">${i+1}</span><span>${x[0]}：${x[1]}</span></div>`).join('');
    const cardBtn=qs('#erpQuickTestBtn'),modalBtn=qs('#erpModalTestBtn');
    [cardBtn,modalBtn].forEach(b=>{if(b){b.disabled=true;b.textContent='测试中...'}});
    let i=0;const fail=/fail|invalid/i.test(plan.failKey||'');
    const timer=setInterval(()=>{
      const row=qs(`[data-step="${i}"]`,list);
      if(row){row.classList.add(fail&&i===0?'error':'ok');qs('.mark',row).textContent=fail&&i===0?'!':'✓'}
      if(fail&&i===0){
        clearInterval(timer);box.className='erp-test-box show';summary.textContent='连接测试失败';result.innerHTML='<span><strong>原因：</strong>连接地址不可达或被拒绝</span><span><strong>建议：</strong>检查地址、端口、账号及网络策略</span>';erpConfig.connectionOk=false;updateErpCard();[cardBtn,modalBtn].forEach(b=>{if(b){b.disabled=false;b.textContent='测试连接'}});showToast('ERP 连接测试失败','error');return;
      }
      i++;
      if(i>=plan.steps.length){
        clearInterval(timer);const latency=80+Math.floor(Math.random()*120);const now=new Date();const time=now.toLocaleTimeString('zh-CN',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'});
        box.className='erp-test-box show';summary.textContent='连接测试成功';result.innerHTML=`<span><strong>状态：</strong>${plan.status}</span><span><strong>响应：</strong>${latency} ms</span><span><strong>测试时间：</strong>${time}</span>`;
        erpConfig={...cfg,connectionOk:true,lastTestAt:time,lastLatency:latency};updateErpCard();
        const card=qs('#erpIntegrationCard');card.classList.remove('erp-card-updated');void card.offsetWidth;card.classList.add('erp-card-updated');
        [cardBtn,modalBtn].forEach(b=>{if(b){b.disabled=false;b.textContent='测试连接'}});showToast('ERP 连接测试成功');
      }
    },300);
  }

  // 保存/恢复/导入导出：使用稳定配置键，避免页面增删设置项后按序号错位回填
  const SETTINGS_STORAGE_KEY='xinlan-system-settings-v3';
  const LEGACY_SETTINGS_STORAGE_KEY='xinlan-system-settings-v2';

  function cleanKeyText(value){
    return String(value||'').replace(/\s+/g,' ').trim().slice(0,80);
  }
  function getConfigElementKey(el,kind){
    if(el.id)return `${kind}:id:${el.id}`;
    const panel=el.closest('.setting-panel');
    const panelKey=panel&&panel.id?panel.id:'global';
    const card=el.closest('.section-card');
    const sectionTitle=card?cleanKeyText((card.querySelector('.section-title')||{}).textContent):'';
    const row=el.closest('.setting-row');
    if(row){
      const label=cleanKeyText((row.querySelector('.setting-name')||{}).textContent)||'setting-row';
      const peers=[...row.querySelectorAll('.config-input,.config-switch,input[type="checkbox"],input[type="radio"]')];
      return `${kind}:${panelKey}:${sectionTitle}:${label}:${Math.max(0,peers.indexOf(el))}`;
    }
    const tr=el.closest('tr');
    if(tr){
      const table=tr.closest('table');
      const cells=[...tr.children];
      const td=el.closest('td');
      const col=Math.max(0,cells.indexOf(td));
      const headers=table?[...table.querySelectorAll('thead th')].map(th=>cleanKeyText(th.textContent)):[];
      const rowName=cleanKeyText((cells[0]||{}).textContent)||`row-${[...tr.parentElement.children].indexOf(tr)}`;
      const peers=td?[...td.querySelectorAll('.config-input,.config-switch,input[type="checkbox"],input[type="radio"]')]:[el];
      return `${kind}:${panelKey}:${sectionTitle}:${rowName}:${headers[col]||col}:${Math.max(0,peers.indexOf(el))}`;
    }
    return `${kind}:${panelKey}:${sectionTitle}:${el.tagName}:${el.getAttribute('name')||el.className||'item'}`;
  }
  function buildConfigMap(selector,kind){
    const map=new Map();
    qsa(selector).forEach(el=>map.set(getConfigElementKey(el,kind),el));
    return map;
  }
  function collectConfig(){
    return {
      version:'3.2',savedAt:new Date().toISOString(),
      inputs:qsa('.config-input').map(el=>({key:getConfigElementKey(el,'input'),value:el.value})),
      switches:qsa('.config-switch').map(el=>({key:getConfigElementKey(el,'switch'),on:el.classList.contains('on')})),
      checks:qsa('input[type="checkbox"],input[type="radio"]').map(el=>({key:getConfigElementKey(el,'check'),checked:el.checked})),
      erp:JSON.parse(JSON.stringify(erpConfig))
    };
  }
  function applyConfig(data){
    // 旧版按数组序号保存的配置会在页面结构变化后错位，因此不再导入其普通表单字段。
    const keyed=Array.isArray(data.inputs)&&data.inputs.every(x=>x&&typeof x.key==='string');
    if(keyed){
      const inputMap=buildConfigMap('.config-input','input');
      const switchMap=buildConfigMap('.config-switch','switch');
      const checkMap=buildConfigMap('input[type="checkbox"],input[type="radio"]','check');
      (data.inputs||[]).forEach(x=>{const el=inputMap.get(x.key);if(el)el.value=x.value});
      (data.switches||[]).forEach(x=>{const el=switchMap.get(x.key);if(el)el.classList.toggle('on',!!x.on)});
      (data.checks||[]).forEach(x=>{const el=checkMap.get(x.key);if(el)el.checked=!!x.checked});
    }
    if(data.erp){erpConfig=normalizeErpConfig(data.erp)}
    updateErpCard();updateWeight();
    window.XinlanAPSPolicy?.captureFromSettings(root,{silent:true});
    setDirty(false);
  }
  qs('#saveBtn').addEventListener('click',()=>{
    const total=Number(qs('#weightTotal strong').textContent.replace('%',''));
    if(total!==100){showToast('优先级权重合计必须为 100%','error');return;}
    localStorage.setItem(SETTINGS_STORAGE_KEY,JSON.stringify(collectConfig()));
    localStorage.removeItem(LEGACY_SETTINGS_STORAGE_KEY);
    window.XinlanAPSPolicy?.captureFromSettings(root);
    setDirty(false);showToast('系统设置已保存，新的排产规则将在下一次运算中生效');
  });
  qs('#restoreBtn').addEventListener('click',()=>{
    if(!confirm('确认恢复页面默认配置？当前未保存修改将丢失。'))return;
    localStorage.removeItem(SETTINGS_STORAGE_KEY);
    localStorage.removeItem(LEGACY_SETTINGS_STORAGE_KEY);
    localStorage.removeItem(window.XinlanAPSPolicy?.STORAGE_KEY||'xinlan-aps-policy-v1');
    location.reload();
  });
  qs('#exportBtn').addEventListener('click',()=>{
    const blob=new Blob([JSON.stringify(collectConfig(),null,2)],{type:'application/json'});
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='鑫兰辅助排程系统_系统设置配置.json';a.click();URL.revokeObjectURL(a.href);
    showToast('配置文件已导出');
  });
  qs('#importBtn').addEventListener('click',()=>qs('#importFile').click());
  qs('#importFile').addEventListener('change',e=>{
    const f=e.target.files[0];if(!f)return;
    const r=new FileReader();r.onload=()=>{try{applyConfig(JSON.parse(r.result));setDirty(true);showToast('配置已导入，请保存');}catch(err){showToast('配置文件格式不正确','error')}};r.readAsText(f,'utf-8');e.target.value='';
  });
  // 清理会造成字段错位的旧版本地缓存，只加载稳定键格式的新配置。
  if(localStorage.getItem(LEGACY_SETTINGS_STORAGE_KEY))localStorage.removeItem(LEGACY_SETTINGS_STORAGE_KEY);
  const saved=localStorage.getItem(SETTINGS_STORAGE_KEY);
  if(saved){try{applyConfig(JSON.parse(saved))}catch(e){localStorage.removeItem(SETTINGS_STORAGE_KEY)}}
  else window.XinlanAPSPolicy?.captureFromSettings(root,{silent:true});
  window.XinlanAPSPolicy?.applyToSettings(root);
  updateWeight();

  // 集成测试与 ERP 配置
  updateErpCard();
  qs('#erpConfigBtn').addEventListener('click',()=>openErpModal('connection'));
  qs('#erpQuickTestBtn').addEventListener('click',()=>runErpConnectionTest(true));
  qs('#erpModalTestBtn').addEventListener('click',()=>runErpConnectionTest(false));
  qs('#erpModalClose').addEventListener('click',closeErpModal);
  qs('#erpModalCancel').addEventListener('click',closeErpModal);
  erpMask.addEventListener('click',e=>{if(e.target===erpMask)closeErpModal()});
  qsa('.erp-tab').forEach(tab=>tab.addEventListener('click',()=>selectErpTab(tab.dataset.erpTab)));
  qs('#erpInterfaceType').addEventListener('change',e=>updateErpInterfaceUI(e.target.value));
  qs('#erpRestAuthType').addEventListener('change',updateErpAuthRows);
  qs('#erpWsAuthType').addEventListener('change',updateErpAuthRows);
  qs('#erpSyncMode').addEventListener('change',()=>{erpDraftSyncModes[erpUiType]=qs('#erpSyncMode').value;resetErpTestBox()});
  qs('#erpEnabledSwitch').addEventListener('click',()=>setSwitch(qs('#erpEnabledSwitch'),!qs('#erpEnabledSwitch').classList.contains('on'),qs('#erpEnabledLabel')));
  qs('#erpRestSslSwitch').addEventListener('click',()=>setSwitch(qs('#erpRestSslSwitch'),!qs('#erpRestSslSwitch').classList.contains('on'),qs('#erpRestSslLabel')));
  qs('#erpWsSslSwitch').addEventListener('click',()=>setSwitch(qs('#erpWsSslSwitch'),!qs('#erpWsSslSwitch').classList.contains('on'),qs('#erpWsSslLabel')));
  qs('#erpDbSslSwitch').addEventListener('click',()=>setSwitch(qs('#erpDbSslSwitch'),!qs('#erpDbSslSwitch').classList.contains('on'),qs('#erpDbSslLabel')));
  qs('#erpDbReadonlySwitch').addEventListener('click',()=>setSwitch(qs('#erpDbReadonlySwitch'),!qs('#erpDbReadonlySwitch').classList.contains('on'),qs('#erpDbReadonlyLabel')));
  qsa('.erp-secret-toggle').forEach(btn=>btn.addEventListener('click',()=>{const el=qs('#'+btn.dataset.secretTarget);if(!el)return;const show=el.type==='password';el.type=show?'text':'password';btn.classList.toggle('is-visible',show);const label=show?'隐藏内容':'显示内容';btn.setAttribute('aria-label',label);btn.title=label;}));
  qs('#erpRestoreDefaultsBtn').addEventListener('click',()=>{if(confirm('确认恢复 ERP 默认连接配置？')){erpConfig=normalizeErpConfig(erpDefaults);fillErpForm();showToast('ERP 默认配置已恢复，请保存')}});
  qs('#erpModalSave').addEventListener('click',()=>{
    const cfg=readErpForm();if(!validateErpConfig(cfg,true))return;
    const connectionChanged=connectionSignature(cfg)!==connectionSignature(erpConfig);
    erpConfig={...cfg,connectionOk:connectionChanged?false:erpConfig.connectionOk,lastTestAt:connectionChanged?'':erpConfig.lastTestAt,lastLatency:connectionChanged?'':erpConfig.lastLatency};
    updateErpCard();setDirty(true);closeErpModal();showToast('ERP 配置已更新，请保存系统设置');
  });
  qsa('.test-connection').forEach(btn=>btn.addEventListener('click',()=>{
    const card=btn.closest('.integration-card'),pill=qs('.status-pill',card);
    btn.disabled=true;btn.textContent='测试中...';pill.className='pill gray status-pill';pill.textContent='检测中';
    setTimeout(()=>{btn.disabled=false;btn.textContent='测试连接';pill.className='pill green status-pill';pill.textContent='连接正常';showToast(qs('.integration-title',card).childNodes[0].textContent.trim()+' 连接测试成功')},700);
  }));

  // 弹窗
  const mask=qs('#modalMask');
  function openModal(mode,row=null){
    modalMode=mode;editRow=row;mask.classList.add('open');
    if(mode==='mapping'){
      qs('#modalTitle').textContent=row?'编辑固定工艺映射':'新增固定工艺映射';
      qs('#modalForm').innerHTML=`
        <div class="form-label">产品/规格</div><div class="form-control"><input class="input" id="fProduct" value="${row?row.cells[0].textContent:''}" placeholder="请输入产品编码或规格"></div>
        <div class="form-label">染色工艺</div><div class="form-control"><select class="select" id="fProcess"><option>束染</option><option>片染</option><option>委外</option></select></div>
        <div class="form-label">固定产线</div><div class="form-control"><input class="input" id="fLine" value="${row?row.cells[2].textContent:''}" placeholder="例如：束染 1 线"></div>
        <div class="form-label">织机/机型</div><div class="form-control"><input class="input" id="fMachine" value="${row?row.cells[3].textContent:''}" placeholder="设备编号范围或机型"></div>
        <div class="form-label">优先级</div><div class="form-control"><input class="input" id="fPriority" type="number" value="${row?row.cells[4].textContent:'90'}"></div>`;
    }else{
      qs('#modalTitle').textContent=row?'编辑停机时段':'新增停机时段';
      qs('#modalForm').innerHTML=`
        <div class="form-label">设备/范围</div><div class="form-control"><input class="input" id="fDevice" value="${row?row.cells[0].textContent:''}" placeholder="选择车间、产线或设备"></div>
        <div class="form-label">停机类型</div><div class="form-control"><select class="select" id="fType"><option>计划保养</option><option>设备故障</option><option>节假日</option><option>临时停机</option></select></div>
        <div class="form-label">开始时间</div><div class="form-control"><input class="input" id="fStart" type="datetime-local" value="2026-07-10T08:00"></div>
        <div class="form-label">预计恢复</div><div class="form-control"><input class="input" id="fEnd" type="datetime-local" value="2026-07-10T18:00"></div>
        <div class="form-label">处理方式</div><div class="form-control"><select class="select" id="fAction"><option>排程避让</option><option>任务后移待确认</option><option>整线停排</option></select></div>`;
    }
  }
  function closeModal(){mask.classList.remove('open');editRow=null}
  qs('#modalClose').onclick=qs('#modalCancel').onclick=closeModal;
  mask.addEventListener('click',e=>{if(e.target===mask)closeModal()});
  qs('#addMappingBtn').addEventListener('click',()=>openModal('mapping'));
  qs('#addCalendarBtn')?.addEventListener('click',()=>openModal('calendar'));
  document.addEventListener('click',e=>{
    if(e.target.classList.contains('delete-row')){
      if(confirm('确认删除该配置？')){const table=e.target.closest('table');e.target.closest('tr').remove();setDirty(true);updateBadges();showToast('已删除配置')}
    }
    if(e.target.classList.contains('edit-row')){
      const row=e.target.closest('tr');openModal(row.closest('table').id==='mappingTable'?'mapping':'calendar',row)
    }
    if(e.target.classList.contains('calendar-maintain-btn')){
      const workshop=e.target.dataset.workshop||'当前车间';
      const type=e.target.dataset.type||'日历';
      showToast(`${workshop}：进入${type}维护`);
    }
  });
  qs('#modalConfirm').addEventListener('click',()=>{
    if(modalMode==='mapping'){
      const vals=[qs('#fProduct').value,qs('#fProcess').value,qs('#fLine').value,qs('#fMachine').value,qs('#fPriority').value];
      if(!vals[0]||!vals[2]){showToast('请填写产品和固定产线','error');return}
      const html=`<td>${vals[0]}</td><td>${vals[1]}</td><td>${vals[2]}</td><td>${vals[3]}</td><td>${vals[4]}</td><td><span class="pill green">启用</span></td><td><span class="link edit-row">编辑</span><span class="link danger delete-row">删除</span></td>`;
      if(editRow)editRow.innerHTML=html;else{const tr=document.createElement('tr');tr.innerHTML=html;qs('#mappingTable tbody').appendChild(tr)}
    }else{
      const device=qs('#fDevice').value;if(!device){showToast('请填写设备或范围','error');return}
      const type=qs('#fType').value,cls=type==='设备故障'?'red':type==='计划保养'?'yellow':'blue';
      const fmt=v=>v? v.replace('T',' ').replaceAll('-','/') : '';
      const html=`<td>${device}</td><td><span class="pill ${cls}">${type}</span></td><td>${fmt(qs('#fStart').value)}</td><td>${fmt(qs('#fEnd').value)}</td><td>${qs('#fAction').value}</td><td><span class="link edit-row">编辑</span><span class="link danger delete-row">删除</span></td>`;
      if(editRow)editRow.innerHTML=html;else{const tr=document.createElement('tr');tr.innerHTML=html;qs('#calendarTable tbody').appendChild(tr)}
    }
    closeModal();setDirty(true);updateBadges();showToast('配置已更新');
  });
  function updateBadges(){qs('#mappingBadge').textContent=qsa('#mappingTable tbody tr').length}

  // 离开提醒
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
})();



(function(){
  const menu=document.getElementById('workshopCalendarMenu');
  const settingsMenu=document.getElementById('systemSettingsMenu');
  const calendarView=document.getElementById('workshopCalendarView');
  const settingsParts=[document.getElementById('systemSettingsTabs'),document.getElementById('systemSettingsActions'),document.getElementById('systemSettingsContent')].filter(Boolean);
  if(!menu||!calendarView)return;

  const $=id=>document.getElementById(id);
  const esc=value=>String(value??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const pad=n=>String(n).padStart(2,'0');
  const dateKey=d=>`${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  const typeLabel={normal:'正常生产',special:'特殊班次',stop:'停产',holiday:'节假日'};
  const state={panel:'calendar',month:new Date(2026,6,1),workshop:'片染一车间',status:'',query:'',selected:new Set(),modalAction:'',editingId:null};

  const shiftTemplates=[
    {id:'SHIFT-PD-2',name:'片染两班制',scope:'片染一车间、片染二车间',shifts:[{name:'白班',start:'08:00',end:'20:00',break:60},{name:'夜班',start:'20:00',end:'08:00',break:60}],hours:22,overnight:true,effective:'2026-01-01 — 长期',active:true},
    {id:'SHIFT-SD-3',name:'束染连续三班制',scope:'束染车间',shifts:[{name:'早班',start:'08:00',end:'16:00',break:30},{name:'中班',start:'16:00',end:'00:00',break:30},{name:'夜班',start:'00:00',end:'08:00',break:30}],hours:22.5,overnight:true,effective:'2026-01-01 — 长期',active:true},
    {id:'SHIFT-WV-3',name:'织造连续三班制',scope:'织造车间',shifts:[{name:'早班',start:'08:00',end:'16:00',break:30},{name:'中班',start:'16:00',end:'00:00',break:30},{name:'夜班',start:'00:00',end:'08:00',break:30}],hours:22.5,overnight:true,effective:'2026-01-01 — 长期',active:true},
    {id:'SHIFT-OT',name:'临时加班班',scope:'全部车间',shifts:[{name:'加班班',start:'08:00',end:'18:00',break:60}],hours:9,overnight:false,effective:'按特殊日期启用',active:true}
  ];

  let exceptions={
    '片染一车间':{'2026-07-05':{type:'holiday',label:'休息日',shifts:['无生产班次'],remark:'周日休息'},'2026-07-12':{type:'stop',label:'停产清洗',shifts:['全部班次停产'],remark:'染色线集中清洗'},'2026-07-18':{type:'special',label:'仅白班',shifts:['白班 08:00—20:00'],remark:'夜班停开'},'2026-07-26':{type:'holiday',label:'休息日',shifts:['无生产班次'],remark:'周日休息'}},
    '片染二车间':{'2026-07-11':{type:'special',label:'周六加班',shifts:['加班班 08:00—18:00'],remark:'交期保障'},'2026-07-19':{type:'stop',label:'半日停产',shifts:['20:00后停产'],remark:'槽体维护'}},
    '束染车间':{'2026-07-10':{type:'special',label:'夜班加开',shifts:['夜班 00:00—08:00'],remark:'连续生产'},'2026-07-25':{type:'stop',label:'停产保养',shifts:['全部班次停产'],remark:'染色线保养'}},
    '织造车间':{'2026-07-04':{type:'special',label:'周六加班',shifts:['早班 08:00—16:00','中班 16:00—00:00'],remark:'紧急订单'},'2026-07-20':{type:'stop',label:'分组停产',shifts:['夜班停开'],remark:'车间供电切换'},'2026-07-31':{type:'special',label:'仅早中班',shifts:['早班 08:00—16:00','中班 16:00—00:00'],remark:'月末盘点'} }
  };

  let shutdownPlans=[
    {id:'STOP-DY-260712',workshop:'片染一车间',start:'2026-07-12 00:00',end:'2026-07-13 08:00',shifts:'全部班次',reason:'染色线集中清洗',affected:2,status:'待生效'},
    {id:'STOP-DY-260719',workshop:'片染二车间',start:'2026-07-19 20:00',end:'2026-07-20 08:00',shifts:'夜班',reason:'槽体维护',affected:1,status:'待生效'},
    {id:'STOP-SD-260725',workshop:'束染车间',start:'2026-07-25 08:00',end:'2026-07-26 08:00',shifts:'全部班次',reason:'染色线保养',affected:3,status:'待生效'},
    {id:'STOP-WV-260720',workshop:'织造车间',start:'2026-07-20 00:00',end:'2026-07-20 08:00',shifts:'夜班',reason:'车间供电切换',affected:4,status:'已结束'}
  ];

  const logs=[
    {time:'2026-07-29 08:32:18',type:'同步',object:'车间日历',summary:'同步4个车间、4套班次模板和特殊日期至排产引擎',user:'admin',result:'成功',trace:'TR-CAL-2932'},
    {time:'2026-07-28 16:18:42',type:'日期设置',object:'织造车间 / 07-31',summary:'设置为仅早班、中班生产，夜班用于月末盘点',user:'planner01',result:'成功',trace:'TR-CAL-2864'},
    {time:'2026-07-28 11:06:30',type:'停产计划',object:'STOP-SD-260725',summary:'新增束染车间停产保养时段，识别3条已排任务受影响',user:'planner01',result:'成功',trace:'TR-CAL-2811'},
    {time:'2026-07-27 15:42:09',type:'班次模板',object:'SHIFT-PD-2',summary:'片染夜班结束时间确认至次日08:00，有效工时22小时',user:'admin',result:'成功',trace:'TR-CAL-2746'},
    {time:'2026-07-27 09:12:35',type:'同步',object:'排产引擎',summary:'车间特殊日期同步完成，设备故障与保养时窗由设备管理叠加',user:'系统任务',result:'成功',trace:'TR-CAL-2690'}
  ];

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
  function calendarDate(value){return String(value||'').slice(0,10);}
  async function loadCalendarData(){
    try{
      const rows=await calendarApi('/xinlan/workshop-calendars');
      const nextExceptions={};
      const nextShutdowns=[];
      (Array.isArray(rows)?rows:[]).forEach(row=>{
        // 数据库既保存车间日历，也保存设备工作/保养日历；设备记录通过后端
        // 返回的 workshop_name 归属到车间，不能在这里直接过滤掉 MACHINE。
        const workshop=row.workshop_name||row.resource_code||'未指定车间',start=calendarDate(row.start_at);
        const type=String(row.calendar_type||'WORK').toLowerCase(),label=row.reason||row.shift_name||typeLabel[type]||'特殊日历';
        if(type.includes('stop')||type.includes('shutdown'))nextShutdowns.push({id:row.id,workshop,start: String(row.start_at||'').replace('T',' ').slice(0,16),end:String(row.end_at||'').replace('T',' ').slice(0,16),shifts:row.shift_name||'全部班次',reason:row.reason||'计划停产',affected:0,status:row.status==='ACTIVE'?'待生效':'已结束'});
        nextExceptions[workshop]??={};nextExceptions[workshop][start]={type:type==='holiday'?'holiday':type==='stop'?'stop':'special',label,shifts:row.shift_name?[row.shift_name]:[],remark:row.reason||''};
      });
      exceptions=nextExceptions;
      shutdownPlans=nextShutdowns;
      renderCurrent();
    }catch(error){
      exceptions={};
      shutdownPlans=[];
      renderCurrent();
      toast(`车间日历数据库数据加载失败：${error.message}`,'warn');
    }
  }

  let toastTimer=0;
  function toast(message,type='ok'){const el=$('calendarToast');if(!el)return;el.textContent=message;el.className=`xlwc-toast show ${type}`;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.className='xlwc-toast',2000);}
  function openCalendar(){settingsParts.forEach(el=>el.style.display='none');calendarView.classList.add('active');document.querySelectorAll('.sidebar .menu-item').forEach(el=>el.classList.remove('active','calendar-menu-active'));menu.classList.add('active','calendar-menu-active');renderCurrent();}
  function openSettings(){window.XinlanModuleRegistry?.show?.('system-settings');}
  menu.addEventListener('click',openCalendar);menu.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openCalendar();}});
  settingsMenu?.addEventListener('click',openSettings);settingsMenu?.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openSettings();}});

  function currentExceptions(){if(!exceptions[state.workshop])exceptions[state.workshop]={};return exceptions[state.workshop];}
  function defaultDayInfo(date){
    const day=date.getDay();
    if(day===0)return {type:'holiday',label:'休息日',shifts:['无生产班次'],remark:'默认周日休息'};
    if(state.workshop==='片染一车间'||state.workshop==='片染二车间')return {type:'normal',label:'片染两班制',shifts:['白班 08:00—20:00','夜班 20:00—次日08:00'],remark:''};
    if(state.workshop==='束染车间')return {type:'normal',label:'束染连续三班制',shifts:['早班 08:00—16:00','中班 16:00—00:00','夜班 00:00—08:00'],remark:''};
    return {type:'normal',label:'织造连续三班制',shifts:['早班 08:00—16:00','中班 16:00—00:00','夜班 00:00—08:00'],remark:''};
  }
  function setPanel(name){state.panel=name;document.querySelectorAll('.xlwc-tabs button').forEach(x=>x.classList.toggle('active',x.dataset.panel===name));document.querySelectorAll('.xlwc-panel').forEach(x=>x.classList.toggle('active',x.dataset.panel===name));renderCurrent();}
  function updateSelectedText(){const el=$('selectedDateCount');if(el)el.textContent=state.selected.size?`已选择 ${state.selected.size} 个日期`:'未选择日期';}
  function renderCalendar(){
    const y=state.month.getFullYear(),m=state.month.getMonth();$('calendarMonthTitle').textContent=`${y}年${m+1}月`;
    const first=new Date(y,m,1),mondayIndex=(first.getDay()+6)%7,start=new Date(y,m,1-mondayIndex);let html='',visible=0;
    for(let i=0;i<42;i++){
      const d=new Date(start);d.setDate(start.getDate()+i);const key=dateKey(d),inMonth=d.getMonth()===m;
      if(!inMonth){html+='<div class="xlwc-day blank" aria-hidden="true"></div>';continue;}
      const info=currentExceptions()[key]||defaultDayInfo(d),hay=`${key} ${info.label} ${info.shifts.join(' ')} ${info.remark}`.toLowerCase();
      const match=(!state.query||hay.includes(state.query.toLowerCase()))&&(!state.status||typeLabel[info.type]===state.status);if(match)visible++;
      const cls=['xlwc-day',info.type,state.selected.has(key)?'selected':'',match?'':'filtered'].filter(Boolean).join(' ');
      html+=`<button class="${cls}" data-date="${key}" type="button" title="${esc(info.remark||info.label)}"><span class="xlwc-day-number">${d.getDate()}</span><span class="xlwc-day-state">${esc(info.label)}</span><span class="xlwc-day-shifts">${info.shifts.slice(0,2).map(x=>`<i>${esc(x)}</i>`).join('')}</span></button>`;
    }
    $('calendarGrid').innerHTML=html;$('calendarSearchMeta').textContent=`${state.workshop} · ${y}年${m+1}月 · 当前显示${visible}天`;updateSelectedText();
  }
  function renderShifts(){
    const q=state.query.toLowerCase();const rows=shiftTemplates.filter(x=>(!q||JSON.stringify(x).toLowerCase().includes(q))&&(x.scope==='全部车间'||x.scope.includes(state.workshop)));
    $('shiftTemplateBody').innerHTML=rows.map(x=>`<tr><td><b>${esc(x.id)}</b><small>${esc(x.name)}</small></td><td>${esc(x.scope)}</td><td>${x.shifts.map(s=>`<div class="xlwc-shift-line"><span>${esc(s.name)}</span>${esc(s.start)}—${s.end==='00:00'?'24:00':esc(s.end)} · 休${s.break}分</div>`).join('')}</td><td>${x.hours} 小时</td><td>${x.overnight?'是':'否'}</td><td>${esc(x.effective)}</td><td><span class="xlwc-status ok">${x.active?'启用':'停用'}</span></td><td><button class="xlwc-link" data-edit-shift="${x.id}">编辑</button><button class="xlwc-link" data-copy-shift="${x.id}">复制</button></td></tr>`).join('')||'<tr><td colspan="8" class="xlwc-empty">暂无匹配班次模板</td></tr>';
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

  function openModal(title,subtitle,action,body,editingId=null){state.modalAction=action;state.editingId=editingId;$('calendarModalTitle').textContent=title;$('calendarModalSubtitle').textContent=subtitle||'';$('calendarModalBody').innerHTML=body;$('calendarModalMask').classList.add('open');$('calendarModal').classList.add('open');$('calendarModal').setAttribute('aria-hidden','false');}
  function closeModal(){$('calendarModalMask').classList.remove('open');$('calendarModal').classList.remove('open');$('calendarModal').setAttribute('aria-hidden','true');state.modalAction='';state.editingId=null;}
  function batchModal(){
    if(!state.selected.size){toast('请先选择需要设置的日期','warn');return;}
    const current=defaultDayInfo(new Date());openModal('批量设置日期',`${state.workshop} · 已选择 ${state.selected.size} 个日期`,'batch',`<div class="xlwc-form-grid"><label>日历类型<select id="xlwcBatchType"><option value="normal">正常生产</option><option value="special">特殊班次</option><option value="stop">停产</option><option value="holiday">节假日</option></select></label><label>班次模板<select id="xlwcBatchShift">${shiftTemplates.filter(x=>x.scope==='全部车间'||x.scope.includes(state.workshop)).map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select></label><label class="wide">显示名称<input id="xlwcBatchLabel" value="${esc(current.label)}" placeholder="例如：周六加班、仅白班、停产清洗"/></label><label class="wide">备注<textarea id="xlwcBatchRemark" placeholder="填写调整原因或说明"></textarea></label></div>`);
  }
  function shiftModal(id=null){const item=shiftTemplates.find(x=>x.id===id);openModal(item?'编辑班次模板':'新增班次模板',item?item.id:'定义鑫兰车间可引用的班次模板','shift',`<div class="xlwc-form-grid"><label>模板编码<input id="xlwcShiftId" value="${esc(item?.id||'SHIFT-NEW')}"/></label><label>模板名称<input id="xlwcShiftName" value="${esc(item?.name||'新班次模板')}"/></label><label>适用范围<select id="xlwcShiftScope"><option>片染一车间</option><option>片染二车间</option><option>束染车间</option><option>织造车间</option><option>全部车间</option></select></label><label>有效工时<input id="xlwcShiftHours" type="number" step="0.5" value="${item?.hours||8}"/></label><label class="wide">班次说明<textarea id="xlwcShiftDesc">${esc(item?item.shifts.map(s=>`${s.name} ${s.start}—${s.end}`).join('\n'):'白班 08:00—16:00')}</textarea></label></div>`,id);setTimeout(()=>{const s=$('xlwcShiftScope');if(s&&item)s.value=item.scope.includes('、')?'全部车间':item.scope;},0);}
  function shutdownModal(id=null){const item=shutdownPlans.find(x=>String(x.id)===String(id));openModal(item?'编辑停产计划':'新增停产计划',item?item.id:`${state.workshop}车间级停产时段`,'shutdown',`<div class="xlwc-form-grid"><label>计划编号<input id="xlwcStopId" value="${esc(item?.id||'STOP-NEW')}"/></label><label>车间<select id="xlwcStopWorkshop"><option>片染一车间</option><option>片染二车间</option><option>束染车间</option><option>织造车间</option></select></label><label>开始时间<input id="xlwcStopStart" type="datetime-local" value="${esc((item?.start||'2026-07-30 08:00').replace(' ','T'))}"/></label><label>结束时间<input id="xlwcStopEnd" type="datetime-local" value="${esc((item?.end||'2026-07-30 20:00').replace(' ','T'))}"/></label><label>影响班次<input id="xlwcStopShifts" value="${esc(item?.shifts||'全部班次')}"/></label><label>停产原因<input id="xlwcStopReason" value="${esc(item?.reason||'计划停产')}"/></label></div>`,id);setTimeout(()=>{const s=$('xlwcStopWorkshop');if(s)s.value=item?.workshop||state.workshop;},0);}

  document.querySelectorAll('.xlwc-tabs button').forEach(btn=>btn.addEventListener('click',()=>setPanel(btn.dataset.panel)));
  $('calendarSearchInput').addEventListener('input',e=>{state.query=e.target.value.trim();renderCurrent();});$('calendarClearSearch').addEventListener('click',()=>{$('calendarSearchInput').value='';state.query='';renderCurrent();});
  $('calendarWorkshopFilter').addEventListener('change',e=>{state.workshop=e.target.value;state.selected.clear();renderCurrent();});$('calendarStatusFilter').addEventListener('change',e=>{state.status=e.target.value;renderCurrent();});
  $('prevMonthBtn').addEventListener('click',()=>{state.month.setMonth(state.month.getMonth()-1);state.selected.clear();renderCalendar();});$('nextMonthBtn').addEventListener('click',()=>{state.month.setMonth(state.month.getMonth()+1);state.selected.clear();renderCalendar();});$('todayMonthBtn').addEventListener('click',()=>{state.month=new Date(2026,6,1);state.selected.clear();renderCalendar();});
  $('calendarGrid').addEventListener('click',e=>{const day=e.target.closest('[data-date]');if(!day||day.classList.contains('filtered'))return;const key=day.dataset.date;state.selected.has(key)?state.selected.delete(key):state.selected.add(key);renderCalendar();});
  $('quickBatchBtn').addEventListener('click',batchModal);document.querySelector('[data-open-shift]').addEventListener('click',()=>shiftModal());document.querySelector('[data-open-shutdown]').addEventListener('click',()=>shutdownModal());
  $('shiftTemplateBody').addEventListener('click',e=>{const edit=e.target.closest('[data-edit-shift]'),copy=e.target.closest('[data-copy-shift]');if(edit)shiftModal(edit.dataset.editShift);if(copy){const src=shiftTemplates.find(x=>x.id===copy.dataset.copyShift);if(src){shiftTemplates.push({...JSON.parse(JSON.stringify(src)),id:`${src.id}-COPY`,name:`${src.name}副本`});renderShifts();toast('已复制班次模板');}}});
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
  $('calendarSyncBtn').addEventListener('click',async()=>{try{const result=await calendarApi('/xinlan/workshop-calendars/sync',{method:'POST'});logs.unshift({time:new Date().toLocaleString('zh-CN',{hour12:false}),type:'同步',object:state.workshop,summary:`从 PostgreSQL 读取 ${result?.count||0} 条车间日历并同步至排产引擎`,user:'admin',result:'成功',trace:`TR-CAL-${Date.now().toString().slice(-4)}`});window.dispatchEvent(new CustomEvent('xinlan:calendar-synced',{detail:{workshop:state.workshop,source:'后端车间日历接口'}}));toast(`${state.workshop}日历已同步至排产引擎`);await loadCalendarData();}catch(error){toast(`同步失败：${error.message}`,'warn')}});
  $('calendarModalClose').addEventListener('click',closeModal);$('calendarModalCancel').addEventListener('click',closeModal);$('calendarModalMask').addEventListener('click',closeModal);
  $('calendarModalConfirm').addEventListener('click',async()=>{
    if(state.modalAction==='batch'){
      const type=$('xlwcBatchType').value,label=$('xlwcBatchLabel').value.trim()||typeLabel[type],remark=$('xlwcBatchRemark').value.trim(),template=shiftTemplates.find(x=>x.id===$('xlwcBatchShift').value),shifts=type==='stop'?['全部班次停产']:type==='holiday'?['无生产班次']:(template?.shifts||[]).map(s=>`${s.name} ${s.start}—${s.end==='00:00'?'24:00':s.end}`);
      try{await Promise.all([...state.selected].map(key=>calendarApi('/xinlan/workshop-calendars',{method:'POST',body:JSON.stringify({resource_type:'WORKSHOP',resource_code:state.workshop,calendar_type:type.toUpperCase(),start_at:`${key}T00:00:00`,end_at:`${key}T23:59:59`,shift_name:shifts.join('、'),reason:remark||label,status:'ACTIVE'})})));state.selected.forEach(key=>currentExceptions()[key]={type,label,shifts,remark});logs.unshift({time:new Date().toLocaleString('zh-CN',{hour12:false}),type:'日期设置',object:`${state.workshop} / ${state.selected.size}天`,summary:`批量设置为${label}`,user:'admin',result:'成功',trace:`TR-CAL-${Date.now().toString().slice(-4)}`});state.selected.clear();closeModal();renderCalendar();toast('日期设置已保存到后端');}catch(error){toast(`保存失败：${error.message}`,'warn')}return;
    }
    if(state.modalAction==='shift'){
      const data={id:$('xlwcShiftId').value.trim(),name:$('xlwcShiftName').value.trim(),scope:$('xlwcShiftScope').value,shifts:[{name:'班次',start:'08:00',end:'16:00',break:30}],hours:Number($('xlwcShiftHours').value||8),overnight:false,effective:'2026-07-29 — 长期',active:true};const index=shiftTemplates.findIndex(x=>x.id===state.editingId);if(index>=0)shiftTemplates[index]={...shiftTemplates[index],...data};else shiftTemplates.push(data);closeModal();renderShifts();toast('班次模板已保存');return;
    }
    if(state.modalAction==='shutdown'){
      const data={id:$('xlwcStopId').value.trim(),workshop:$('xlwcStopWorkshop').value,start:$('xlwcStopStart').value.replace('T',' '),end:$('xlwcStopEnd').value.replace('T',' '),shifts:$('xlwcStopShifts').value.trim(),reason:$('xlwcStopReason').value.trim(),affected:0,status:'待生效'};try{const payload={resource_type:'WORKSHOP',resource_code:data.workshop,calendar_type:'STOP',start_at:data.start.replace(' ','T')+':00',end_at:data.end.replace(' ','T')+':00',shift_name:data.shifts,reason:data.reason,status:'ACTIVE'};const saved=Number(state.editingId)?await calendarApi(`/xinlan/workshop-calendars/${state.editingId}`,{method:'PUT',body:JSON.stringify(payload)}):await calendarApi('/xinlan/workshop-calendars',{method:'POST',body:JSON.stringify(payload)});data.id=saved?.id||data.id;const index=shutdownPlans.findIndex(x=>String(x.id)===String(state.editingId));if(index>=0)shutdownPlans[index]={...shutdownPlans[index],...data};else shutdownPlans.push(data);closeModal();renderShutdowns();toast('停产计划已保存到后端');}catch(error){toast(`保存失败：${error.message}`,'warn')}return;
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
          <div class="security-row"><div><strong>最近登录时间</strong><br><span>2026/07/06 09:18:36</span></div><span>当前会话</span></div>
          <div class="security-row"><div><strong>登录设备</strong><br><span>Windows · Chrome 浏览器</span></div><span>企业内网</span></div>
          <div class="security-row"><div><strong>最近登录地址</strong><br><span>生产计划办公室</span></div><span>正常</span></div>
          <div class="security-row"><div><strong>异常登录记录</strong><br><span>近 30 天未发现异常登录</span></div><span>0 条</span></div>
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
      closeModal();notify('已执行退出登录演示');
    }
  });
})();


  root.getElementById('workshopCalendarMenu')?.click();

})();
