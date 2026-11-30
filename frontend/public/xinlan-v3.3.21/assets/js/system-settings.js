(function(){
  "use strict";
  const host = window.XinlanModuleRegistry && window.XinlanModuleRegistry.getHost("system-settings");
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
  const safeStorage=(()=>{
    try{
      const storage=window.localStorage;
      const probe='__xinlan_storage_probe__';
      storage.setItem(probe,'1');storage.removeItem(probe);
      return storage;
    }catch(error){
      const memory={};
      return {
        getItem:key=>Object.prototype.hasOwnProperty.call(memory,key)?memory[key]:null,
        setItem:(key,value)=>{memory[key]=String(value)},
        removeItem:key=>{delete memory[key]},
        clear:()=>{Object.keys(memory).forEach(key=>delete memory[key])}
      };
    }
  })();
  window.XinlanAPSPolicy?.bindSettings(root);

(function(){
  const qs=(s,p=document)=>p.querySelector(s), qsa=(s,p=document)=>[...p.querySelectorAll(s)];
  const toast=qs('#toast');
  let dirty=false, modalMode='', editRow=null;
  const erpDefaults={
    name:'鑫兰 ERP 生产系统',enabled:true,interfaceType:'rest',timeout:10,companyCode:'XL01',timezone:'Asia/Shanghai',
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
    window.XinlanRuleGovernance?.syncActionButtons?.(dirty);
  }
  window.addEventListener('xinlan:settings-dirty',()=>setDirty(true));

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
    if(sw.getAttribute('aria-disabled')==='true')return;
    sw.classList.toggle('on');
    const label=sw.nextElementSibling;
    if(label) label.textContent=sw.classList.contains('on')?(label.textContent==='严格校验'?'严格校验':'启用'):'停用';
    setDirty(true);
  }));

  function updateWeight(){
    ['order','device'].forEach(scope=>{
      let total=0;
      qsa(`.weight-row[data-scope="${scope}"]`).forEach(row=>{
        const val=Math.max(0,Math.min(100,Number(qs('.weight-input',row).value)||0));
        total+=val; qs('.weight-fill',row).style.width=val+'%';
      });
      const box=qs(scope==='order'?'#weightTotal':'#deviceWeightTotal');
      if(!box)return;
      qs('strong',box).textContent=total+'%';
      box.classList.toggle('invalid',total!==100);
    });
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
    qs('#erpLastSyncMeta').textContent=erpConfig.lastTestAt?'最近测试：'+erpConfig.lastTestAt:'上次同步：—';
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
  // 等级 → 优先系数 / 允许延期天数。允许延期是排产交期的放宽幅度（S=0 最紧），
  // 后端排产读同一份；优先系数当前只落库留痕。
  function readCustomerLevels(){
    return ['S','A','B','C'].map(grade=>{
      const factor=root.getElementById(`apsCustomerFactor${grade}`),delay=root.getElementById(`apsCustomerDelay${grade}`);
      if(!factor&&!delay)return null;
      return {grade,factor:Number(factor?.value||0),delay_days:Number(delay?.value||0)};
    }).filter(Boolean);
  }
  function readCustomerRegions(){
    return qsa('[data-customer-region]').map(row=>{
      const [due,buffer,enabled]=qsa('input',row);
      return {region:row.dataset.customerRegion,default_due_days:Number(due.value),transport_buffer_days:Number(buffer.value),enabled:enabled.checked};
    });
  }
  function applyCustomerRegions(rows){
    if(!Array.isArray(rows))return;
    qsa('[data-customer-region]').forEach(row=>{
      const rule=rows.find(item=>item?.region===row.dataset.customerRegion);
      if(!rule)return;
      const [due,buffer,enabled]=qsa('input',row);
      if(Number.isInteger(rule.default_due_days)&&rule.default_due_days>0)due.value=rule.default_due_days;
      if(Number.isInteger(rule.transport_buffer_days)&&rule.transport_buffer_days>=0)buffer.value=rule.transport_buffer_days;
      if(typeof rule.enabled==='boolean')enabled.checked=rule.enabled;
    });
  }
  function buildConfigMap(selector,kind){
    const map=new Map();
    policyControls(selector).forEach(el=>map.set(getConfigElementKey(el,kind),el));
    return map;
  }
  function policyControls(selector){return qsa(selector).filter(el=>el.closest('#panel-schedule,#panel-batch,#panel-lock,#panel-resource,#panel-customer'));}
  function collectConfig(){
    return {
      version:'3.3',savedAt:new Date().toISOString(),
      inputs:policyControls('.config-input').map(el=>({key:getConfigElementKey(el,'input'),value:el.value})),
      switches:policyControls('.config-switch').map(el=>({key:getConfigElementKey(el,'switch'),on:el.classList.contains('on')})),
      checks:policyControls('input[type="checkbox"],input[type="radio"]').map(el=>({key:getConfigElementKey(el,'check'),checked:el.checked})),
      erp:JSON.parse(JSON.stringify(erpConfig)),
      fixedMappings:JSON.parse(JSON.stringify(window.XinlanMasterData?.state?.fixedMappings||[])),
      customerLevels:readCustomerLevels(),
      customerRegions:readCustomerRegions(),
      shiftTemplates:JSON.parse(JSON.stringify(window.XinlanMasterData?.state?.shiftTemplates||[])),
      resourceCalendars:JSON.parse(JSON.stringify(window.XinlanMasterData?.state?.resourceCalendars||[])),
      policyVersion:window.XinlanAPSPolicy?.getConfig?.().version||"默认规则",
      policy:window.XinlanAPSPolicy?.readFromSettings?.(root)||window.XinlanAPSPolicy?.getConfig?.()
    };
  }
  function authToken(){
    for(const storage of [window.localStorage,window.sessionStorage]){const raw=storage.getItem('access_token');if(!raw)continue;try{const value=JSON.parse(raw);return typeof value==='string'?value:(value?.access_token||raw)}catch(_){return raw}}
    return '';
  }
  /* 拆并缸 / 计划锁定 / 资源与预警三块面板都进入统一规则草稿：
     页面修改只改变表单，点击“保存草稿”后写入 xinlan_operational_rules.draft；
     只有“发布规则”才更新 published，后端排产引擎只读取 published。
     已接消费方：后端读 batch.max_batch_qty、lock 的 freeze_days/manual_confirm/
     strict_readiness（锁定前齐套校验）、
     unlock_role/resource_release、resource 的 beam_turnaround_hours/beam_min_available
     /beam_type_strict_check（轴型与机型强校验，选轴时按台账轴型过滤）；
     织轴管理「需求预测」页读 resource 的 beam_machine_ratio/beam_forecast_days，
     纱线库存与排产资源核算读 resource 的 purchase_inbound_usable（采购待到仅作为未来供应保障，
     不计入现货；正式排产后按顺位形成 APS 内部提前预支），
     纱线库存预警页读 resource 的 yarn_safety_days/yarn_risk_factor（协议 §14.1 安全库存
     ＝日均需求量×安全天数×风险修正系数）；旧的 yarn_* 天数档已按技术协议 §3 从设置页
     移除，看板不再读取；其余字段只落库留痕，改它们不影响任何结果。 */
  const RUNTIME_RULES_KEY='xinlan_operational_rules';
  const RUNTIME_SECTIONS=['batch','lock','resource','schedule'];
  const RUNTIME_PANELS=['panel-batch','panel-lock','panel-resource','panel-schedule'];
  const RUNTIME_FIELDS=[
    {section:'schedule',field:'yarn_prep_lead_days',id:'yarnPrepLeadDays',panel:'panel-schedule',label:'领纱提前天数',kind:'number',min:0,max:15},
    {section:'schedule',field:'warping_lead_days',id:'warpingLeadDays',panel:'panel-schedule',label:'整经提前天数',kind:'number',min:0,max:15},
    {section:'schedule',field:'purchase_arrival_buffer_days',id:'purchaseArrivalBufferDays',panel:'panel-schedule',label:'采购到货安全缓冲',kind:'number',min:0,max:15},
    {section:'schedule',field:'reed_threading_lead_hours',id:'reedThreadingLeadHours',panel:'panel-schedule',label:'钢筘穿综提前时间',kind:'number',min:0,max:48},
    {section:'schedule',field:'reed_turnaround_hours',id:'reedTurnaroundHours',panel:'panel-schedule',label:'钢筘下机周转缓冲',kind:'number',min:0,max:48},
    {section:'batch',field:'max_batch_qty',panel:'panel-batch',label:'染缸最大批量',kind:'number'},
    {section:'batch',field:'auto_generate',panel:'panel-batch',label:'拆缸建议自动生成',kind:'switch'},
    {section:'batch',field:'small_qty_threshold',panel:'panel-batch',label:'小批量数量阈值',kind:'number'},
    {section:'batch',field:'max_due_date_gap_days',panel:'panel-batch',label:'最大交期差距',kind:'number',min:0,integer:true},
    {section:'batch',field:'merge_due_anchor',id:'mergeDueAnchor',panel:'panel-batch',label:'合缸交期口径',kind:'text'},
    {section:'batch',field:'color_rule',panel:'panel-batch',label:'颜色兼容要求',kind:'text'},
    {section:'batch',field:'process_check',panel:'panel-batch',label:'工艺一致性校验',kind:'switch'},
    {section:'lock',field:'freeze_days',panel:'panel-lock',label:'计划冷冻期',kind:'number'},
    {section:'lock',field:'manual_confirm',panel:'panel-lock',label:'人工确认锁定',kind:'switch'},
    {section:'lock',field:'strict_readiness',panel:'panel-lock',label:'锁定前齐套校验',kind:'switch'},
    {section:'lock',field:'unlock_role',panel:'panel-lock',label:'最低解锁角色',kind:'text'},
    {section:'lock',field:'resource_release',panel:'panel-lock',label:'资源联动释放',kind:'switch'},
    {section:'resource',field:'dye_changeover_minutes',id:'dyeChangeoverMinutes',panel:'panel-resource',label:'染线换装间隔',kind:'number',min:0,integer:true},
    {section:'resource',field:'beam_machine_ratio',panel:'panel-resource',label:'织机 : 织轴配比',kind:'number'},
    {section:'resource',field:'beam_forecast_days',panel:'panel-resource',label:'织轴需求预测窗口',kind:'number'},
    {section:'resource',field:'beam_turnaround_hours',panel:'panel-resource',label:'织轴了机周转缓冲',kind:'number'},
    {section:'resource',field:'beam_min_available',panel:'panel-resource',label:'织轴最低可用阈值',kind:'number'},
    {section:'resource',field:'beam_type_strict_check',panel:'panel-resource',label:'轴型与机型强校验',kind:'switch'},
    {section:'resource',field:'leftover_usable',panel:'panel-resource',label:'筒脚料可用性',kind:'switch'},
    {section:'resource',field:'purchase_inbound_usable',panel:'panel-resource',label:'采购计划到货参与供应保障',kind:'switch'},
    {section:'resource',field:'yarn_safety_days',id:'yarnSafetyDays',panel:'panel-resource',label:'纱线安全天数',kind:'number'},
    {section:'resource',field:'yarn_risk_factor',id:'yarnRiskFactor',panel:'panel-resource',label:'纱线风险修正系数',kind:'number'}
  ];
  function runtimeControl(field){
    // 表格里的控件没有 .setting-name 行，按 id 直接定位（纱线安全库存四档天数）。
    if(field.id){const byId=root.getElementById(field.id);if(byId)return byId}
    const panel=root.getElementById(field.panel);if(!panel)return null;
    const row=[...panel.querySelectorAll('.setting-row')].find(item=>cleanKeyText((item.querySelector('.setting-name')||{}).textContent)===field.label);
    return row?row.querySelector(field.kind==='switch'?'.config-switch':'.config-input'):null;
  }
  function runtimeSwitchLabel(el,on){
    const label=el&&el.nextElementSibling;
    if(label&&label.classList.contains('switch-label'))label.textContent=on?(label.textContent==='严格校验'?'严格校验':'启用'):'停用';
  }
  function applyRuntimeRules(doc){
    if(!doc)return;
    RUNTIME_FIELDS.forEach(field=>{
      const value=doc[field.section]?.[field.field];
      if(value===undefined||value===null)return;
      const el=runtimeControl(field);if(!el)return;
      if(field.kind==='switch'){const on=(typeof value==='string'?['true','1','on'].includes(value.toLowerCase()):Boolean(value));el.classList.toggle('on',on);runtimeSwitchLabel(el,on);}
      else el.value=String(value);
    });
  }
  function collectRuntimeRules(){
    const rules={};
    RUNTIME_FIELDS.forEach(field=>{
      const el=runtimeControl(field);if(!el)return;
      if(field.kind==='switch'){(rules[field.section]??={})[field.field]=el.classList.contains('on');return}
      if(field.kind==='number'){
        const value=Number(el.value);
        if(!el.value.trim()||!Number.isFinite(value)||(field.min!==undefined&&value<field.min)||(field.max!==undefined&&value>field.max)||(field.integer&&!Number.isInteger(value)))throw new Error(`${field.label}超出允许范围`);
        if(Number.isFinite(value))(rules[field.section]??={})[field.field]=value;
        return;
      }
      (rules[field.section]??={})[field.field]=el.value;
    });
    return rules;
  }
  async function readRuntimeDoc(){
    const headers={},token=authToken();if(token)headers.Authorization=`Bearer ${token}`;
    const response=await fetch('/api/v1/system/param/list?page_no=1&page_size=100',{headers,credentials:'include'});
    if(!response.ok)throw new Error(`读取排产运行规则失败（${response.status}）`);
    const body=await response.json(),row=((body.data||{}).items||[]).find(item=>item.config_key===RUNTIME_RULES_KEY);
    let doc={};
    if(row&&row.config_value){try{doc=JSON.parse(row.config_value)||{}}catch(_){doc={}}}
    return {row,doc};
  }
  async function postRuntimeRules(row,rules){
    const headers={'Content-Type':'application/json'},token=authToken();if(token)headers.Authorization=`Bearer ${token}`;
    const data={config_name:'鑫兰排产运行规则',config_key:RUNTIME_RULES_KEY,config_value:JSON.stringify(rules),config_type:false,status:'0',description:'系统设置中的拆并缸、计划锁定和资源预警规则'};
    const save=await fetch(row?`/api/v1/system/param/update/${row.id}`:'/api/v1/system/param/create',{method:row?'PUT':'POST',headers,credentials:'include',body:JSON.stringify(data)});
    if(!save.ok)throw new Error('排产运行规则保存失败');
    return rules;
  }
  async function writeRuntimeRules(patch){
    // 先取库里最新一份再合并，避免覆盖另一处正在写的 policy（规则发布）或 fixed_mappings。
    const {row,doc}=await readRuntimeDoc();
    const rules={...doc};
    RUNTIME_SECTIONS.forEach(section=>{if(patch[section])rules[section]={...(doc[section]||{}),...patch[section]}});
    return postRuntimeRules(row,rules);
  }
  async function persistOperationalRules(payload){
    const patch=collectRuntimeRules();
    const {row,doc}=await readRuntimeDoc();
    const currentPublished=doc.published&&typeof doc.published==='object'?doc.published:doc;
    const draft={...payload,policy:payload.policy||currentPublished.policy||null};
    delete draft.customerRegions;
    if(Array.isArray(payload.customerRegions))draft.customer_regions=payload.customerRegions;
    if(Array.isArray(payload.fixedMappings))draft.fixed_mappings=payload.fixedMappings;
    if(Array.isArray(payload.customerLevels))draft.customer_levels=payload.customerLevels;
    RUNTIME_SECTIONS.forEach(section=>{if(patch[section])draft[section]={...(currentPublished[section]||{}),...patch[section]}});
    const rules={...doc,draft:{draftNo:payload.policyDraftVersion||'',status:'DRAFT',savedAt:payload.savedAt||new Date().toISOString(),policy:draft.policy,settingsPayload:draft}};
    return postRuntimeRules(row,rules);
  }
  async function loadOperationalRules(){
    // 远端刷新只回填已保存的运行规则；用户正在编辑时保留本地表单。
    if(dirty)return;
    try{
      const {doc:raw}=await readRuntimeDoc(),rules=raw.published&&typeof raw.published==='object'?raw.published:raw;
      if(rules.policy&&window.XinlanAPSPolicy){window.XinlanAPSPolicy.persist(rules.policy,{commit:false,silent:true});window.XinlanAPSPolicy.applyToSettings(root);}
      if(Array.isArray(rules.fixed_mappings))window.XinlanMasterData?.registerFixedMappings?.(rules.fixed_mappings);
      const draftPayload=raw.draft?.settingsPayload;
      if(draftPayload)applyConfig(draftPayload);
      applyCustomerRegions(draftPayload?.customer_regions??draftPayload?.customerRegions??rules.customer_regions);
      const customerLevels=draftPayload?.customerLevels||draftPayload?.customer_levels||rules.customer_levels;
      const levelRows=Array.isArray(customerLevels)?customerLevels:[];
      levelRows.forEach(item=>{
        const grade=String(item?.grade||'').toUpperCase();
        if(!['S','A','B','C'].includes(grade))return;
        const factor=root.getElementById(`apsCustomerFactor${grade}`),delay=root.getElementById(`apsCustomerDelay${grade}`);
        if(factor&&item.factor!==undefined&&item.factor!==null)factor.value=item.factor;
        if(delay&&item.delay_days!==undefined&&item.delay_days!==null)delay.value=item.delay_days;
      });
      applyRuntimeRules(rules);
      if(draftPayload)applyRuntimeRules(draftPayload);
    }catch(_){/* 后端参数不可用时保留本地已加载策略 */}
  }
  // 已保存草稿优先显示在可编辑表单；没有草稿时显示已发布运行值。
  window.addEventListener('xinlan:module-changed',event=>{if(event.detail?.name==='system-settings')loadOperationalRules()});
  // 发布或回滚可能来自当前设置页，也可能在其他流程更新；及时把生效值回填到控件。
  window.addEventListener('xinlan:rule-version-published',()=>loadOperationalRules());
  function applyConfig(data){
    if(data.policy&&window.XinlanAPSPolicy){window.XinlanAPSPolicy.persist(data.policy,{commit:false,silent:true});window.XinlanAPSPolicy.applyToSettings(root);}
    // 旧版按数组序号保存的配置会在页面结构变化后错位，因此不再导入其普通表单字段。
    const keyed=Array.isArray(data.inputs)&&data.inputs.every(x=>x&&typeof x.key==='string');
    if(keyed){
      const inputMap=buildConfigMap('.config-input','input');
      const switchMap=buildConfigMap('.config-switch','switch');
      const checkMap=buildConfigMap('input[type="checkbox"],input[type="radio"]','check');
      (data.inputs||[]).forEach(x=>{const el=inputMap.get(x.key);if(el)el.value=x.value});
      (data.switches||[]).forEach(x=>{const el=switchMap.get(x.key);if(el)el.classList.toggle('on',el.getAttribute('aria-disabled')==='true'||!!x.on)});
      (data.checks||[]).forEach(x=>{const el=checkMap.get(x.key);if(el)el.checked=!!x.checked});
    }
    if(data.erp){erpConfig=normalizeErpConfig(data.erp)}
    applyCustomerRegions(data.customerRegions??data.customer_regions);
    if(Array.isArray(data.fixedMappings))window.XinlanMasterData?.registerFixedMappings?.(data.fixedMappings);
    if(Array.isArray(data.shiftTemplates))window.XinlanMasterData?.registerShiftTemplates?.(data.shiftTemplates);
    if(Array.isArray(data.resourceCalendars))window.XinlanMasterData?.registerResourceCalendars?.(data.resourceCalendars);
    updateErpCard();updateWeight();
    syncMasterDataViews();
    setDirty(false);
  }
  qs('#saveBtn').addEventListener('click',async()=>{
    const invalid=policyControls('input[type="number"]').find(el=>!el.checkValidity());
    if(invalid){showToast('数值超出允许范围，请检查各设置页的数值与单位','error');return;}
    const orderTotal=Number(qs('#weightTotal strong').textContent.replace('%','')),
      deviceTotal=Number(qs('#deviceWeightTotal strong').textContent.replace('%',''));
    if(orderTotal!==100){showToast('订单及链路权重合计必须为 100%','error');return;}
    if(deviceTotal!==100){showToast('候选设备权重合计必须为 100%','error');return;}
    const draftConfig=window.XinlanAPSPolicy?.readFromSettings?.(root)||window.XinlanAPSPolicy?.getConfig?.();
    const payload=collectConfig();payload.savedAt=new Date().toISOString();
    const draft=window.XinlanRuleGovernance?.saveDraft?.(draftConfig,{settingsPayload:{...payload,...collectRuntimeRules()},root});
    payload.policyVersion=window.XinlanAPSPolicy?.getConfig?.().version||payload.policyVersion;
    payload.policyDraftVersion=draft?.draftNo||'';
    try{await persistOperationalRules({...payload,policy:draft?.config||window.XinlanAPSPolicy?.getConfig?.()})}catch(error){window.XinlanRuleGovernance?.discardDraft?.();setDirty(true);showToast(error.message||'运行规则草稿保存失败','error');return}
    safeStorage.setItem(SETTINGS_STORAGE_KEY,JSON.stringify(payload));
    safeStorage.removeItem(LEGACY_SETTINGS_STORAGE_KEY);
    setDirty(false);showToast(draft?`规则草稿 ${draft.draftNo} 已保存，请先试算再发布`:'系统设置草稿已保存');
  });
  const pageDefaults={...collectConfig(),policy:window.XinlanAPSPolicy?.defaults};
  qs('#restoreBtn').addEventListener('click',()=>{
    if(!confirm('确认恢复页面默认配置？当前未保存修改将丢失。'))return;
    applyConfig(pageDefaults);setDirty(true);showToast('页面默认值已恢复，请保存草稿、试算后发布');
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
  if(safeStorage.getItem(LEGACY_SETTINGS_STORAGE_KEY))safeStorage.removeItem(LEGACY_SETTINGS_STORAGE_KEY);
  const saved=safeStorage.getItem(SETTINGS_STORAGE_KEY);
  if(saved){try{applyConfig(JSON.parse(saved))}catch(e){safeStorage.removeItem(SETTINGS_STORAGE_KEY)}}
  window.XinlanAPSPolicy?.applyToSettings(root);
  updateWeight();

  loadOperationalRules();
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
  const localDateTimeText=(offsetHours=0)=>{const d=new Date(Date.now()+offsetHours*3600*1000),p=n=>String(n).padStart(2,'0');return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`};
  function openModal(mode,row=null){
    modalMode=mode;editRow=row;mask.classList.add('open');
    const md=window.XinlanMasterData, machines=md?.state?.machines||[];
    const options=(filter,value='')=>machines.filter(filter).map(machine=>`<option value="${machine.id}" ${machine.id===value?'selected':''}>${machine.id} · ${machine.name} · ${machine.workshop}</option>`).join('');
    if(mode==='customer'){
      const grade=row?.querySelector('.pill')?.textContent.trim()||'S';
      qs('#modalTitle').textContent='维护客户等级';
      qs('#modalForm').innerHTML=`<div class="form-label">等级</div><div class="form-control"><select class="select" id="fGrade">${['S','A','B','C'].map(g=>`<option ${g===grade?'selected':''}>${g}</option>`).join('')}</select></div><div class="form-label">优先系数</div><div class="form-control"><input class="input" id="fFactor" type="number" min="0" step="0.01"></div><div class="form-label">允许延期天数</div><div class="form-control"><input class="input" id="fDelay" type="number" min="0" step="1"></div>`;
      const fill=()=>{const g=qs('#fGrade').value;qs('#fFactor').value=qs(`#apsCustomerFactor${g}`).value;qs('#fDelay').value=qs(`#apsCustomerDelay${g}`).value;};
      qs('#fGrade').onchange=fill;fill();
    }else if(mode==='mapping'){
      const mappingId=row?.dataset?.mappingId||'', mapping=md?.state?.fixedMappings?.find(item=>item.id===mappingId)||{};
      qs('#modalTitle').textContent=row?'编辑固定工艺映射':'新增固定工艺映射';
      qs('#modalForm').innerHTML=`
        <div class="form-label">产品</div><div class="form-control"><input class="input" id="fProduct" value="${mapping.product||''}" placeholder="请输入与生产订单一致的产品名称"></div>
        <div class="form-label">规格</div><div class="form-control"><input class="input" id="fSpec" value="${mapping.spec||''}" placeholder="可留空，留空表示产品级规则"></div>
        <div class="form-label">染色工艺</div><div class="form-control"><select class="select" id="fProcess"><option ${mapping.dyeProcess==='束染'?'selected':''}>束染</option><option ${mapping.dyeProcess==='片染'?'selected':''}>片染</option><option ${mapping.dyeProcess==='委外'?'selected':''}>委外</option></select></div>
        <div class="form-label">固定染色设备</div><div class="form-control"><select class="select" id="fLine"><option value="">不指定</option>${options(machine=>String(machine.type).toUpperCase()==='DYEING'||/染/.test(machine.type||'')||/^PD|^SD/.test(machine.id),mapping.dyeMachineId)}</select></div>
        <div class="form-label">固定织造设备</div><div class="form-control"><select class="select" id="fMachine"><option value="">不指定</option>${options(machine=>String(machine.workshop||'').startsWith('织造'),mapping.weaveMachineId)}</select></div>
        <div class="form-label">优先级</div><div class="form-control"><input class="input" id="fPriority" type="number" value="${mapping.priority||90}"></div>`;
    }else{
      const exceptionId=row?.dataset?.exceptionId||'', item=md?.state?.calendarExceptions?.find(x=>x.id===exceptionId)||{};
      qs('#modalTitle').textContent=row?'编辑停机时段':'新增停机时段';
      const toLocal=value=>String(value||localDateTimeText()).replace(' ','T').replaceAll('/','-').slice(0,16);
      qs('#modalForm').innerHTML=`
        <div class="form-label">设备</div><div class="form-control"><select class="select" id="fDevice"><option value="">请选择统一设备台账中的设备</option>${options(()=>true,item.machineId)}</select></div>
        <div class="form-label">停机类型</div><div class="form-control"><select class="select" id="fType"><option ${item.type==='计划保养'?'selected':''}>计划保养</option><option ${item.type==='设备故障'||item.type==='故障停机'?'selected':''}>设备故障</option><option ${item.type==='节假日'?'selected':''}>节假日</option><option ${item.type==='临时停机'?'selected':''}>临时停机</option><option ${item.type==='清缸保养'?'selected':''}>清缸保养</option></select></div>
        <div class="form-label">开始时间</div><div class="form-control"><input class="input" id="fStart" type="datetime-local" value="${toLocal(item.start)}"></div>
        <div class="form-label">预计恢复</div><div class="form-control"><input class="input" id="fEnd" type="datetime-local" value="${toLocal(item.end||localDateTimeText(8))}"></div>
        <div class="form-label">处理方式</div><div class="form-control"><select class="select" id="fAction"><option ${item.action==='排程避让'?'selected':''}>排程避让</option><option ${item.action==='任务后移待确认'?'selected':''}>任务后移待确认</option><option ${item.action==='整线停排'?'selected':''}>整线停排</option></select></div>`;
    }
  }
  function closeModal(){mask.classList.remove('open');editRow=null}
  qs('#modalClose').onclick=qs('#modalCancel').onclick=closeModal;
  mask.addEventListener('click',e=>{if(e.target===mask)closeModal()});
  qs('#addMappingBtn').addEventListener('click',()=>openModal('mapping'));
  qs('#customerLevelManageBtn')?.addEventListener('click',()=>openModal('customer'));
  qsa('[data-edit-region]').forEach(button=>button.addEventListener('click',()=>{
    const input=qs('input[type="number"]',button.closest('tr'));
    input?.focus();input?.select();
  }));
  root.querySelectorAll('#panel-customer .link').forEach(link=>link.addEventListener('click',()=>{
    const row=link.closest('tr');
    openModal('customer',row);
  }));
  document.addEventListener('click',e=>{
    if(e.target.classList.contains('delete-row')){
      if(confirm('确认删除该配置？')){
        const table=e.target.closest('table'),row=e.target.closest('tr');
        if(table.id==='mappingTable'&&row.dataset.mappingId)window.XinlanMasterData?.removeFixedMapping?.(row.dataset.mappingId);
        if(table.id==='calendarTable'&&row.dataset.exceptionId)window.XinlanMasterData?.removeCalendarException?.(row.dataset.exceptionId);
        syncMasterDataViews();setDirty(true);updateBadges();showToast('已删除配置');
      }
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
    const md=window.XinlanMasterData;
    if(modalMode==='customer'){
      const grade=qs('#fGrade').value,factor=Number(qs('#fFactor').value),delay=Number(qs('#fDelay').value);
      if(qs('#fFactor').value===''||qs('#fDelay').value===''||!Number.isFinite(factor)||factor<0||!Number.isInteger(delay)||delay<0){showToast('系数须为非负数，延期须为非负整数','error');return;}
      qs(`#apsCustomerFactor${grade}`).value=String(factor);qs(`#apsCustomerDelay${grade}`).value=String(delay);
      closeModal();setDirty(true);showToast('等级规则已更新，请保存草稿并试算发布');return;
    }
    if(modalMode==='mapping'){
      const product=qs('#fProduct').value.trim(),spec=qs('#fSpec').value.trim(),dyeMachineId=qs('#fLine').value,weaveMachineId=qs('#fMachine').value;
      if(!product||(!dyeMachineId&&!weaveMachineId)){showToast('请填写产品，并至少选择一台固定设备','error');return}
      md?.upsertFixedMapping?.({id:editRow?.dataset?.mappingId||`MAP-${Date.now()}`,product,spec,dyeProcess:qs('#fProcess').value,dyeMachineId,weaveMachineId,priority:Number(qs('#fPriority').value||90),active:true,source:'系统设置'});
    }else{
      const machineId=qs('#fDevice').value,start=qs('#fStart').value,end=qs('#fEnd').value;
      if(!machineId){showToast('请选择统一设备台账中的设备','error');return}
      if(!start||!end||new Date(end)<=new Date(start)){showToast('预计恢复时间必须晚于开始时间','error');return}
      md?.upsertCalendarException?.({id:editRow?.dataset?.exceptionId||`CAL-EX-${Date.now()}`,machineId,type:qs('#fType').value,start:start.replace('T',' '),end:end.replace('T',' '),action:qs('#fAction').value,source:'系统设置',active:true});
    }
    closeModal();syncMasterDataViews();setDirty(true);updateBadges();showToast('配置已更新，并已同步至排产主数据');
  });
  function syncMasterDataViews(){
    const md=window.XinlanMasterData;if(!md)return;
    const machines=md.state.machines||[],faults=md.state.faults||[],exceptions=md.state.calendarExceptions||[],mappings=md.state.fixedMappings||[];
    const summary=qsa('#panel-calendar .calendar-summary .summary-value');
    if(summary[0])summary[0].innerHTML=`${machines.length}<small>台</small>`;
    if(summary[1])summary[1].innerHTML=`${exceptions.filter(x=>x.active!==false).length}<small>项</small>`;
    if(summary[2])summary[2].innerHTML=`${faults.filter(x=>x.status!=='recovered').length}<small>台</small>`;
    if(summary[3])summary[3].innerHTML=`${new Set(machines.map(x=>x.workshop).filter(Boolean)).size}<small>套</small>`;
    const calendarBody=qs('#calendarTable tbody');
    if(calendarBody)calendarBody.innerHTML=exceptions.filter(x=>x.active!==false).map(item=>{
      const machine=md.getMachine?.(item.machineId)||{},type=item.type||'临时停机',cls=/故障/.test(type)?'red':/保养/.test(type)?'yellow':'blue';
      return `<tr data-exception-id="${item.id}" data-machine-id="${item.machineId}"><td><b>${item.machineId}</b> · ${machine.name||item.machineName||'未知设备'}<div class="setting-master-sub">${machine.workshop||item.workshop||'—'} · ${machine.calendarId||'未绑定日历'}</div></td><td><span class="pill ${cls}">${type}</span></td><td>${String(item.start||'—').replaceAll('-','/')}</td><td>${String(item.end||'—').replaceAll('-','/')}</td><td>${item.action||'排程避让'}</td><td><span class="link edit-row">编辑</span><span class="link danger delete-row">删除</span></td></tr>`;
    }).join('')||'<tr><td colspan="6" class="empty-cell">统一资源日历中暂无设备停机时段</td></tr>';
    const mappingBody=qs('#mappingTable tbody');
    if(mappingBody)mappingBody.innerHTML=mappings.filter(x=>x.active!==false).sort((a,b)=>b.priority-a.priority).map(item=>{
      const dye=md.getMachine?.(item.dyeMachineId),weave=md.getMachine?.(item.weaveMachineId);
      return `<tr data-mapping-id="${item.id}"><td><b>${item.product||'—'}</b><div class="setting-master-sub">${item.spec||'产品级规则'} · ${item.source||'系统设置'}</div></td><td>${item.dyeProcess||dye?.type||'—'}</td><td>${dye?`${dye.id} · ${dye.name}`:'不指定'}</td><td>${weave?`${weave.id} · ${weave.name}`:'不指定'}</td><td>${item.priority}</td><td><span class="pill green">启用</span></td><td><span class="link edit-row">编辑</span><span class="link danger delete-row">删除</span></td></tr>`;
    }).join('')||'<tr><td colspan="7" class="empty-cell">暂无固定工艺映射</td></tr>';
    const calendarPanel=qs('#panel-calendar .panel-heading');
    if(calendarPanel&&!qs('.master-source-badge',calendarPanel)){const badge=document.createElement('span');badge.className='master-source-badge';badge.textContent='统一设备台账 / 故障 / 资源日历';calendarPanel.appendChild(badge)}
    const mappingPanel=qs('#panel-mapping .panel-heading');
    if(mappingPanel&&!qs('.master-source-badge',mappingPanel)){const badge=document.createElement('span');badge.className='master-source-badge';badge.textContent='技术工艺卡 / 统一设备编码';mappingPanel.appendChild(badge)}
    updateBadges();
  }
  function updateBadges(){qs('#mappingBadge').textContent=qsa('#mappingTable tbody tr[data-mapping-id]').length}
  syncMasterDataViews();
  window.XinlanMasterData?.on?.('master:calendar-exceptions',syncMasterDataViews);
  window.XinlanMasterData?.on?.('master:fixed-mappings',syncMasterDataViews);
  window.XinlanMasterData?.on?.('master:faults',syncMasterDataViews);
  window.XinlanMasterData?.on?.('master:machines',syncMasterDataViews);

  // 离开提醒
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
})();



(function(){
  const menu=document.getElementById('workshopCalendarMenu');
  const settingsMenu=document.getElementById('systemSettingsMenu');
  const calendarView=document.getElementById('workshopCalendarView');
  const settingsParts=[
    document.getElementById('systemSettingsTabs'),
    document.getElementById('systemSettingsActions'),
    document.getElementById('systemSettingsContent')
  ].filter(Boolean);
  if(!menu || !calendarView) return;

  function openCalendar(){
    settingsParts.forEach(el=>el.style.display='none');
    calendarView.classList.add('active');
    document.querySelectorAll('.sidebar .menu-item').forEach(el=>el.classList.remove('active','calendar-menu-active'));
    menu.classList.add('active','calendar-menu-active');
    if(settingsMenu) settingsMenu.style.background='transparent';
    renderWorkshopCalendar();
  }
  function openSettings(){
    settingsParts.forEach(el=>el.style.display='');
    calendarView.classList.remove('active');
    menu.classList.remove('active','calendar-menu-active');
    if(settingsMenu) settingsMenu.style.background='rgba(255,255,255,.07)';
  }
  menu.addEventListener('click',openCalendar);
  menu.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openCalendar();}});
  if(settingsMenu){
    settingsMenu.addEventListener('click',openSettings);
    settingsMenu.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();openSettings();}});
  }

  let calendarDate=new Date(new Date().getFullYear(),new Date().getMonth(),1);
  let dragging=false;
  let dragMode='select';
  let lastDragKey='';
  const selection={dyeing:new Set(),weaving:new Set()};
  const savedCalendar={dyeing:{},weaving:{}};
  const workshopCodes={dyeing:'WS-DY-01',weaving:'WS-WV-01'};
  let persistedTemplates=[];
  let shiftResourceOptions={dye_workshops:[],loom_types:[]};
  const calendarToken=()=>{for(const storage of [window.localStorage,window.sessionStorage]){const raw=storage.getItem('access_token');if(raw){try{const v=JSON.parse(raw);return typeof v==='string'?v:(v?.access_token||raw)}catch(_){return raw}}}return ''};
  async function calendarApi(path,options={}){const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(calendarToken()?{Authorization:`Bearer ${calendarToken()}`}:{}) ,...(options.headers||{})}});const body=await response.json().catch(()=>({}));if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);return body.data;}
  async function loadUnifiedCalendar(){
    try{
      const [rows,templates,resources]=await Promise.all([calendarApi('/xinlan/workshop-calendars'),calendarApi('/xinlan/shift-templates'),calendarApi('/xinlan/shift-templates/resource-options')]);
      persistedTemplates=Array.isArray(templates)?templates:[];
      shiftResourceOptions=resources&&typeof resources==='object'?resources:{dye_workshops:[],loom_types:[]};
      Object.keys(savedCalendar).forEach(key=>{savedCalendar[key]={};});
      (Array.isArray(rows)?rows:[]).forEach(row=>{const key=String(row.resource_code||'').includes('WV')?'weaving':String(row.resource_code||'').includes('DY')?'dyeing':null;if(!key)return;const date=String(row.start_at||'').slice(0,10);if(!date)return;const type=String(row.calendar_type||'WORK').toLowerCase();savedCalendar[key][date]={type:type==='holiday'?'holiday':(type==='stop'||type==='maintenance')?'off':'work',remark:row.reason||row.shift_name||'',shifts:row.shift_name||''};});
      renderWorkshopCalendar();
    }catch(error){if(typeof showToast==='function')showToast(`车间日历加载失败：${error.message}`,'error');}
  }
  const fixedHolidays={
    '2026-10-01':'国庆节','2026-10-02':'国庆节','2026-10-03':'国庆节',
    '2026-09-25':'中秋节','2026-01-01':'元旦'
  };
  const workshopSelect=document.getElementById('calendarWorkshopSelect');
  const grid=document.getElementById('workshopCalendarGrid');
  const monthTitle=document.getElementById('calendarMonthTitle');
  const panelTitle=document.getElementById('calendarPanelTitle');
  const countEl=document.getElementById('calendarSelectedCount');
  const shiftCount=document.getElementById('calendarShiftCount');
  const shiftsEl=document.getElementById('calendarShifts');
  const impactRange=document.getElementById('calendarImpactRange');

  const lineOptions={
    dyeing:['片染一线','片染二线','束染线'],
    weaving:['2.2 米织机组','2.3 米织机组','2.5 米织机组']
  };
  const shiftTemplates={
    1:[['白班','08:00 - 20:00']],
    2:[['早班','08:00 - 16:00'],['晚班','16:00 - 00:00']],
    3:[['早班','08:00 - 16:00'],['中班','16:00 - 00:00'],['夜班','00:00 - 08:00']]
  };
  function pad(n){return String(n).padStart(2,'0')}
  function keyOf(y,m,d){return `${y}-${pad(m+1)}-${pad(d)}`}
  function activeWorkshop(){return workshopSelect.value}
  function activeSet(){return selection[activeWorkshop()]}
  function updateImpactOptions(){
    impactRange.innerHTML=lineOptions[activeWorkshop()].map((x,i)=>`<option value="${x}" ${i<2?'selected':''}>${x}</option>`).join('');
  }
  function updateShifts(){
    const items=shiftTemplates[Number(shiftCount.value)]||shiftTemplates[2];
    shiftsEl.innerHTML=items.map(([name,time])=>`<div class="calendar-shift-item"><b>${name}</b><span>${time}</span></div>`).join('');
  }
  function updatePanel(){
    const set=activeSet();
    countEl.textContent=set.size;
    if(set.size===0) panelTitle.textContent='请选择日期';
    else if(set.size===1) panelTitle.textContent=`${[...set][0]} 日期详情`;
    else panelTitle.textContent=`批量修改（${set.size} 个日期）`;
  }
  function toggleKey(key,force){
    const set=activeSet();
    if(force==='select') set.add(key);
    else if(force==='deselect') set.delete(key);
    else set.has(key)?set.delete(key):set.add(key);
  }
  function renderWorkshopCalendar(){
    const y=calendarDate.getFullYear(),m=calendarDate.getMonth();
    monthTitle.textContent=`${y} 年 ${m+1} 月`;
    const first=new Date(y,m,1).getDay();
    const days=new Date(y,m+1,0).getDate();
    const prevDays=new Date(y,m,0).getDate();
    let html='';
    for(let i=first-1;i>=0;i--){
      html+=`<div class="xl-calendar-day other-month"><span class="calendar-day-num">${prevDays-i}</span></div>`;
    }
    for(let d=1;d<=days;d++){
      const key=keyOf(y,m,d);
      const info=savedCalendar[activeWorkshop()][key];
      const holiday=fixedHolidays[key];
      const selected=activeSet().has(key);
      let cls='xl-calendar-day';
      if(holiday) cls+=' holiday';
      if(info && info.type==='holiday') cls+=' holiday';
      if(info && info.type==='off') cls+=' custom-off';
      if(selected) cls+=' selected';
      let badge='';
      if(holiday) badge=`<span class="calendar-day-status red">${holiday}</span>`;
      else if(info && info.type==='holiday') badge=`<span class="calendar-day-status red">节假日</span>`;
      else if(info && info.type==='off') badge=`<span class="calendar-day-status orange">${info.remark||'非生产时间'}</span>`;
      else if(info && info.type==='work' && info.remark) badge=`<span class="calendar-day-status blue">${info.remark}</span>`;
      html+=`<div class="${cls}" data-date="${key}"><span class="calendar-day-num">${d}</span>${badge}</div>`;
    }
    const total=first+days;
    const trailing=(7-total%7)%7;
    for(let i=1;i<=trailing;i++) html+=`<div class="xl-calendar-day other-month"><span class="calendar-day-num">${i}</span></div>`;
    grid.innerHTML=html;
    grid.querySelectorAll('.xl-calendar-day[data-date]').forEach(el=>{
      el.addEventListener('mousedown',e=>{
        e.preventDefault();dragging=true;lastDragKey=el.dataset.date;
        dragMode=activeSet().has(lastDragKey)?'deselect':'select';
        toggleKey(lastDragKey,dragMode);renderWorkshopCalendar();
      });
      el.addEventListener('mouseenter',()=>{
        const key=el.dataset.date;
        if(!dragging || key===lastDragKey) return;
        lastDragKey=key;toggleKey(key,dragMode);renderWorkshopCalendar();
      });
    });
    updatePanel();
  }
  document.addEventListener('mouseup',()=>{dragging=false;lastDragKey=''});
  document.getElementById('calendarPrevMonth').addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()-1);renderWorkshopCalendar();});
  document.getElementById('calendarNextMonth').addEventListener('click',()=>{calendarDate.setMonth(calendarDate.getMonth()+1);renderWorkshopCalendar();});
  workshopSelect.addEventListener('change',()=>{updateImpactOptions();renderWorkshopCalendar();});
  shiftCount.addEventListener('change',updateShifts);
  document.getElementById('calendarClearBtn').addEventListener('click',()=>{activeSet().clear();renderWorkshopCalendar();});
  document.getElementById('calendarApplyBtn').addEventListener('click',async()=>{
    const set=activeSet();
    if(!set.size){if(typeof showToast==='function')showToast('请先选择需要设置的日期','error');else alert('请先选择日期');return;}
    const type=document.getElementById('calendarType').value;
    const shifts=Number(shiftCount.value);
    const lines=[...impactRange.selectedOptions].map(x=>x.value);
    const nonProdHours=Number(document.getElementById('calendarNonProdHours').value||0);
    const remark=document.getElementById('calendarRemark').value.trim();
    const workshop=activeWorkshop(), calendarType=type==='holiday'?'HOLIDAY':type==='off'?'STOP':'WORK';
    const requiredScope=workshop==='dyeing'?'WS-DY-01':'WEAVING';
    let template=persistedTemplates.find(row=>row.scope_code===requiredScope&&Array.isArray(row.shifts)&&row.shifts.length===shifts);
    try{
      if(!template){
        const generated=(shiftTemplates[shifts]||shiftTemplates[2]).map(item=>{const parts=item[1].split(' - ');return {name:item[0],start:parts[0],end:parts[1],breakMinutes:0};});
        const dyeMachineCodes=workshop==='dyeing'?(shiftResourceOptions.dye_workshops||[]).find(item=>item.code==='WS-DY-01')?.dye_lines?.map(item=>item.code)||[]:[];
        const loomTypeQuantities=workshop==='weaving'?(shiftResourceOptions.loom_types||[]).map(item=>({loom_type:item.type,quantity:1})):[];
        template=await calendarApi('/xinlan/shift-templates',{method:'POST',body:JSON.stringify({template_code:`${workshop.toUpperCase()}-${shifts}SHIFT`,template_name:`${workshop==='dyeing'?'染色':'织造'}${shifts}班模板`,shifts:generated,scope_code:requiredScope,dye_machine_codes:dyeMachineCodes,loom_type_quantities:loomTypeQuantities,active:true})});
        persistedTemplates.push(template);
      }
      await Promise.all([...set].map(key=>calendarApi('/xinlan/workshop-calendars',{method:'POST',body:JSON.stringify({resource_type:'WORKSHOP',resource_code:workshopCodes[workshop],calendar_type:calendarType,shift_template_id:calendarType==='WORK'?template.id:null,start_at:`${key}T00:00:00`,end_at:`${key}T23:59:59`,shift_name:(template.shifts||[]).map(item=>`${item.name} ${item.start}—${item.end}`).join('、'),reason:remark||'系统设置维护',status:'ACTIVE'})})));
      set.forEach(key=>savedCalendar[workshop][key]={type,shifts,lines,nonProdHours,remark});
    }catch(error){if(typeof showToast==='function')showToast(`日历保存失败：${error.message}`,'error');return;}
    if(typeof showToast==='function')showToast(`已应用到 ${set.size} 个日期`);else alert(`已应用到 ${set.size} 个日期`);
    renderWorkshopCalendar();
  });
  document.getElementById('calendarSyncBtn').addEventListener('click',async()=>{
    const button=document.getElementById('calendarSyncBtn');button.disabled=true;
    try{
      await calendarApi('/xinlan/workshop-calendars/sync',{method:'POST'});
      await loadUnifiedCalendar();
      if(typeof showToast==='function')showToast(`${workshopSelect.options[workshopSelect.selectedIndex].text}日历已同步至排产引擎`);
      window.dispatchEvent(new CustomEvent('xinlan:calendar-synced'));
    }catch(error){if(typeof showToast==='function')showToast(`日历同步失败：${error.message}`,'error');}
    finally{button.disabled=false;}
  });
  updateImpactOptions();updateShifts();renderWorkshopCalendar();loadUnifiedCalendar();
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
      // 真实退出登录：清除本地令牌并跳转登录页，登录后按 redirect 回到排产原型页
      ['access_token','refresh_token'].forEach(function(key){
        try{localStorage.removeItem(key)}catch(_){}
        try{sessionStorage.removeItem(key)}catch(_){}
      });
      closeModal();notify('已退出登录，正在跳转登录页…');
      setTimeout(function(){
        window.location.href=window.location.origin+'/#/login?redirect='+encodeURIComponent('/xinlan/prototype');
        window.location.reload();
      },600);
    }
  });
})();


  root.getElementById('systemSettingsMenu')?.click();

})();
