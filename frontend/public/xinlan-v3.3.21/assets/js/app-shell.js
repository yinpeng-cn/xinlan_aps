(function(){
  "use strict";
  const defs={
    "business-analysis":{host:"businessAnalysisHost",template:"business-analysisTemplate",styles:["assets/css/business-analysis.css","assets/css/hf-responsive-overrides.css"]},
    "warp-beam":{host:"warpBeamHost",template:"warp-beamTemplate",styles:["assets/css/warp-beam.css?v=20261102-simple-add"]},
    "reed-management":{host:"reedManagementHost",template:"reed-managementTemplate",styles:["assets/css/p0-operations.css?v=20261117-reed-forecast","assets/css/hf-responsive-overrides.css"]},
    "customer-master":{host:"customerMasterHost",template:"customer-masterTemplate",styles:["assets/css/customer-master.css","assets/css/hf-responsive-overrides.css"]},
    "order-management":{host:"orderManagementHost",template:"order-managementTemplate",styles:["assets/css/order-management.css","assets/css/hf-responsive-overrides.css"]},
    "process-data":{host:"processDataHost",template:"process-dataTemplate",styles:["assets/css/process-data.css","assets/css/process-admin.css","assets/css/hf-responsive-overrides.css"]},
    "message-center":{host:"messageCenterHost",template:"message-centerTemplate",styles:["assets/css/message-center.css"]},
    "equipment-fault":{host:"equipmentFaultHost",template:"equipment-faultTemplate",styles:["assets/css/equipment-fault.css","assets/css/hf-responsive-overrides.css"]},
    "workshop-calendar":{host:"workshopCalendarHost",template:"workshop-calendarTemplate",styles:["assets/css/workshop-calendar.css"]},
    "system-settings":{host:"systemSettingsHost",template:"system-settingsTemplate",styles:["assets/css/system-settings.css","assets/css/p0-governance.css","assets/css/p0-operations.css","assets/css/system-admin.css","assets/css/hf-responsive-overrides.css"]},
    "yarn-purchase":{host:"yarnPurchaseHost",template:"yarn-purchaseTemplate",styles:["assets/css/yarn-inventory.css","assets/css/purchase-plan.css"]}
  };
  const registry={};
  function mount(name,def){
    const host=document.getElementById(def.host),template=document.getElementById(def.template);
    if(!host||!template)return;
    const root=host.attachShadow({mode:"open"});
    // 静态原型被挂载到 Vue 路由后，动态样式仍从原 V3.3.21 目录加载。
    def.styles.forEach(href=>{const link=document.createElement("link");link.rel="stylesheet";link.href=href.startsWith("assets/")?`/xinlan-v3.3.21/${href}`:href;root.appendChild(link)});
    root.appendChild(template.content.cloneNode(true));
    registry[name]=host;
  }
  Object.entries(defs).forEach(([name,def])=>mount(name,def));
  const stage=document.getElementById("integratedModuleStage"),planHead=document.getElementById("planModuleHead"),executionBar=document.getElementById("apsExecutionBar"),planBody=document.getElementById("planModuleBody");
  let currentName="plan",previousName="plan",previousMode="";
  const breadcrumbMap={
    plan:{group:"计划排产",modes:{pending:"生产批次确认",overview:"联动排产总览",weaving:"织造车间排产",dye:"染色车间排产"}},
    "business-analysis":{group:"排产工作台",modes:{monitor:"产线监控",rush:"插单分析",load:"设备负荷",progress:"订单进度跟踪"}},
    "customer-master":{group:"资源与基础资料",label:"客户主数据"},
    "process-data":{group:"资源与基础资料",label:"工艺数据"},
    "warp-beam":{group:"资源与基础资料",label:"织轴管理"},
    "reed-management":{group:"资源与基础资料",label:"钢筘管理"},
    "workshop-calendar":{group:"资源与基础资料",label:"车间日历"},
    "equipment-fault":{group:"资源与基础资料",label:"设备状态与停机记录"},
    "yarn-purchase":{group:"纱线管理",modes:{inventory:"纱线库存预警",transit:"采购待到",leftover:"筒脚料库存",purchase:"采购计划管理"}},
    "message-center":{group:"消息中心",label:"消息与待办"},
    "system-settings":{group:"系统设置",label:"系统设置"}
  };
  function updateBreadcrumb(name=currentName,mode=""){
    const node=document.getElementById("topBreadcrumb");
    if(!node)return;
    const cfg=breadcrumbMap[name]||breadcrumbMap.plan;
    const resolvedMode=mode||(name==="plan"?(document.body.dataset.planMode||"overview"):"");
    const label=cfg.modes?.[resolvedMode]||cfg.label||cfg.group;
    if(name==="plan") node.textContent=`首页 / 排产工作台 / 计划排产 / ${label}`;
    else if(name==="business-analysis") node.textContent=`首页 / ${resolvedMode==="progress"?"报表":"排产工作台"} / ${label}`;
    else if(name==="yarn-purchase") node.textContent=`首页 / 资源与基础资料 / 纱线管理 / ${label}`;
    else node.textContent=cfg.group===label?`首页 / ${label}`:`首页 / ${cfg.group} / ${label}`;
    node.title=node.textContent;
  }
  function setActiveMenu(target,subTarget){
    document.querySelectorAll(".sidebar .menu-item").forEach(item=>item.classList.remove("active"));
    document.querySelectorAll(".sidebar .plan-submenu-item").forEach(item=>item.classList.remove("active"));
    document.querySelectorAll(".sidebar .yarn-submenu-item").forEach(item=>item.classList.remove("active"));
    if(target)target.classList.add("active");
    if(subTarget)subTarget.classList.add("active");
  }
  function show(name="plan",mode=""){
    if(name!==currentName){previousName=currentName;previousMode=""}
    currentName=name;
    const external=name!=="plan";
    planHead?.classList.toggle("shell-hidden",external);
    executionBar?.classList.toggle("shell-hidden",external||((document.body.dataset.planMode||"overview")!=="overview"));
    planBody?.classList.toggle("shell-hidden",external);
    stage?.classList.toggle("active",external);
    Object.entries(registry).forEach(([moduleName,host])=>host.classList.toggle("active",external&&moduleName===name));
    if(name==="yarn-purchase"&&registry[name]){
      const yarnMode=mode||"inventory";
      registry[name].dataset.initialMode=yarnMode;
      if(window.XinlanYarnPurchase&&typeof window.XinlanYarnPurchase.setMode==="function"){
        window.XinlanYarnPurchase.setMode(yarnMode);
      }else{
        registry[name].dispatchEvent(new CustomEvent("xinlan:set-mode",{detail:{mode:yarnMode}}));
      }
    }
    if(name==="business-analysis"&&registry[name]){
      registry[name].dataset.initialMode=mode||"monitor";
    }
    window.dispatchEvent(new CustomEvent("xinlan:module-changed",{detail:{name,mode}}));
    updateBreadcrumb(name,mode);
  }
  document.querySelectorAll("[data-app-module]").forEach(item=>item.addEventListener("click",()=>{
    const name=item.dataset.appModule||"plan",mode=item.dataset.moduleMode||"";
    const yarnRoot=item.closest(".yarn-menu-root");
    const activeTarget=yarnRoot?yarnRoot.querySelector(".yarn-menu-parent"):item;
    if(yarnRoot){
      yarnRoot.classList.remove("collapsed");
      activeTarget?.setAttribute("aria-expanded","true");
    }
    setActiveMenu(activeTarget,yarnRoot?item:null);
    show(name,mode);
  }));
  const yarnMenuRoot=document.getElementById("yarnMenuRoot"),yarnMenuParent=document.getElementById("yarnMenuParent");
  function toggleYarnMenu(){
    if(!yarnMenuRoot||!yarnMenuParent)return;
    const collapsed=yarnMenuRoot.classList.toggle("collapsed");
    yarnMenuParent.setAttribute("aria-expanded",String(!collapsed));
  }
  yarnMenuParent?.addEventListener("click",toggleYarnMenu);
  yarnMenuParent?.addEventListener("keydown",event=>{
    if(event.key==="Enter"||event.key===" "){event.preventDefault();toggleYarnMenu()}
  });
  document.querySelectorAll(".plan-submenu-item").forEach(item=>item.addEventListener("click",()=>{
    setActiveMenu(document.getElementById("planMenuParent"));
    if(currentName!=="plan")show("plan",item.dataset.workshopMode||"");
  }));
  window.XinlanModuleRegistry={
    getHost:name=>registry[name]||null,
    show,
    current:()=>currentName,
    refreshBreadcrumb:(name=currentName,mode="")=>updateBreadcrumb(name,mode),
    back:()=>show(previousName||"plan",previousMode||"")
  };
  // 默认落地页为“产线监控”，静态高亮见 index.html 的 menu-item active。
  setActiveMenu(document.querySelector('.sidebar .menu-item[data-app-module="business-analysis"][data-module-mode="monitor"]'));
  show("business-analysis","monitor");
})();

// 顶栏退出登录：清除本地令牌并回到登录页（登录后按 redirect 回到排产原型页）。
// 注意：模板内的 adminMenu 下拉在 Shadow DOM 中，light DOM 顶栏只有静态头像，
// 因此退出入口必须挂在这里的 #logoutBtn 上。
(function(){
  "use strict";
  const btn=document.getElementById("logoutBtn");
  if(!btn)return;
  btn.addEventListener("click",()=>{
    if(!window.confirm("确定退出当前账号吗？退出后需要重新登录才能继续使用系统。"))return;
    ["access_token","refresh_token"].forEach(key=>{
      try{localStorage.removeItem(key)}catch(_){}
      try{sessionStorage.removeItem(key)}catch(_){}
    });
    window.location.href=window.location.origin+"/#/login?redirect="+encodeURIComponent("/xinlan/prototype");
    window.location.reload();
  });
})();
