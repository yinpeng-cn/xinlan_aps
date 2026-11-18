(function(){
  "use strict";
  const clone=v=>JSON.parse(JSON.stringify(v));
  const now=()=>new Date().toLocaleString("zh-CN",{hour12:false}).replaceAll("/","-");
  const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const download=(name,text,type="text/csv;charset=utf-8")=>{const blob=new Blob(["\ufeff"+text],{type}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),500)};
  const safeLocal=(()=>{try{const x=window.localStorage,k="__xinlan_ops_probe__";x.setItem(k,"1");x.removeItem(k);return x}catch(_){const m={};return{getItem:k=>m[k]??null,setItem:(k,v)=>m[k]=String(v),removeItem:k=>delete m[k]}}})();
  const storage={get(k,f){try{return JSON.parse(safeLocal.getItem(k))??f}catch{return f}},set(k,v){try{safeLocal.setItem(k,JSON.stringify(v))}catch(_){}}};

  /* ===== 审计服务 ===== */
  const AUDIT_KEY="xinlan_aps_audit_logs_v4";
  let auditLogs=storage.get(AUDIT_KEY,[]);
  // 早期版本内置的演示审计记录没有 id（Audit.log 生成的记录都带 AUD- 前缀 id），加载时清除。
  {
    const persisted=auditLogs.filter(row=>row?.id);
    if(persisted.length!==auditLogs.length){auditLogs=persisted;storage.set(AUDIT_KEY,auditLogs)}
  }
  const Audit={
    // The audit table renders server data; a local entry does not change its rows.
    log(action,object="—",options={}){const role=Permissions?.roleLabel?.()||"系统管理员",row={id:`AUD-${Date.now()}-${Math.random().toString(16).slice(2,6)}`,at:now(),module:options.module||"系统",action,object,operator:options.operator||String(document.getElementById("currentUserName")?.textContent||"").trim()||"—",role,risk:options.risk||"NORMAL",result:options.result||"SUCCESS",detail:options.detail||"",before:options.before??"—",after:options.after??"—"};auditLogs.unshift(row);auditLogs=auditLogs.slice(0,2000);storage.set(AUDIT_KEY,auditLogs);window.dispatchEvent(new CustomEvent("xinlan:audit-log",{detail:row}));return row;},
    all:()=>clone(auditLogs)
  };
  window.XinlanAudit=Audit;

  /* ===== 按钮级权限：唯一数据源是后端 sys_menu + sys_role_menus ===== */
  safeLocal.removeItem("xinlan_aps_permission_matrix_v3");
  safeLocal.removeItem("xinlan_aps_current_role_v3");
  const Rbac={loaded:false,error:"",isSuper:false,username:"",accountRoles:[],serverPerms:new Set(),roles:[],buttons:[],rolePerms:new Map(),roleState:new Map(),preview:""};
  const roleName=r=>String(r?.name||r?.code||"");
  // 角色编码是权限矩阵的唯一业务键。旧库可能存在同一租户重复角色，
  // 页面只展示一列，数据库中的重复记录需通过合并脚本清理。
  const ROLE_ORDER={ADMIN:1,SYSTEM_ADMIN:1,PLAN_SUPERVISOR:2,PLANNER:3,SALES:4,WORKSHOP:5,MAINTENANCE:6};
  const uniqueRoles=roles=>{const seen=new Set();return (roles||[]).filter(role=>{const key=String(role?.code||`id:${role?.id||""}`).trim();if(!key||seen.has(key))return false;seen.add(key);return true}).sort((a,b)=>{
    const ao=Number(a?.order??ROLE_ORDER[String(a?.code||"").toUpperCase()]??999);
    const bo=Number(b?.order??ROLE_ORDER[String(b?.code||"").toUpperCase()]??999);
    return ao-bo||String(a?.code||a?.id||"").localeCompare(String(b?.code||b?.id||""));
  })};
  const Permissions={
    // 后端 AuthPermission 的判定口径：超管放行；否则权限码必须命中。
    // 权限数据未加载完成前不灰化控件，避免把「还没取到」误判成「没权限」。
    has(permission){
      if(!permission)return true;
      if(!Rbac.loaded)return true;
      if(Rbac.preview){const set=Rbac.rolePerms.get(Rbac.preview)||new Set();return set.has(permission)}
      // 后端 AuthPermission 对超级管理员直接放行。前端必须保持同一口径，
      // 否则 ADMIN 角色明细暂未同步时，超管会被错误显示为“无权限”。
      if(Rbac.isSuper)return true;
      // admin 账号按系统角色 ADMIN 的授权显示本账号权限，避免超级管理员 bypass
      // 导致“本账号”与系统管理员列永远不一致。
      if(Rbac.accountRoles.length){
        const accountPerms=new Set();
        Rbac.accountRoles.forEach(role=>(Rbac.rolePerms.get(String(role.id))||new Set()).forEach(code=>accountPerms.add(code)));
        if(accountPerms.size)return accountPerms.has(permission)||accountPerms.has("*");
      }
      return Rbac.serverPerms.has(permission)||Rbac.serverPerms.has("*");
    },
    hasFor(roleId,permission){const set=Rbac.rolePerms.get(String(roleId))||new Set();return set.has(permission)},
    role:()=>Rbac.preview||Rbac.accountRoles.map(r=>r.code).filter(Boolean).join(",")||"",
    roleLabel(){
      if(Rbac.preview){const role=Rbac.roles.find(r=>String(r.id)===Rbac.preview);return roleName(role)}
      const names=Rbac.accountRoles.map(roleName).filter(Boolean);
      if(names.length)return names.join("、");
      return Rbac.isSuper?"系统管理员":"未分配角色";
    },
    state:()=>Rbac,
    matrix(){
      const out={};
      Rbac.roles.forEach(role=>{out[role.id]=[...(Rbac.rolePerms.get(String(role.id))||[])]});
      return out;
    }
  };
  Permissions.apply=applyPermissions;
  window.XinlanPermissions=Permissions;
  function allRoots(){return [document,...["warp-beam","reed-management","customer-master","process-data","equipment-fault","workshop-calendar","system-settings","yarn-purchase","message-center"].map(n=>window.XinlanModuleRegistry?.getHost(n)?.shadowRoot).filter(Boolean)]}
  function assignPermission(root,id,permission){const el=root.getElementById?.(id)||root.querySelector?.(`#${CSS.escape(id)}`);if(el)el.dataset.permission=permission}
  function mapPermissionTargets(){
    // 码取该控件实际调用的接口所要求的 AuthPermission 码（后端 AuthPermission 是唯一闸门）。
    [[document,"autoScheduleBtn","module_xinlan:schedule:generate"],[document,"apsGenerateTrialBtn","module_xinlan:schedule:generate"],[document,"apsConfirmTrialBtn","module_xinlan:schedule:confirm"],[document,"apsDispatchMesBtn","module_xinlan:schedule:dispatch"],[document,"apsExportDispatchBtn","module_xinlan:schedule:dispatch"],[document,"apsUnlockApprovalBtn","module_xinlan:schedule:unlock"],[document,"syncBtn","module_xinlan:schedule:query"],[document,"exportBtn","module_xinlan:schedule:query"]].forEach(x=>assignPermission(...x));
    const settings=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;
    if(settings){[["saveBtn","module_system:param:update"],["restoreBtn","module_system:param:update"],["importBtn","module_system:param:update"],["govRuleTrialBtn","module_xinlan:schedule:generate"],["govRulePublishBtn","module_system:param:update"],["createBackupBtn","module_xinlan:backup:create"],["syncExportBtn","module_xinlan:sync:query"],["auditExportBtn","module_system:log:export"]].forEach(x=>assignPermission(settings,...x));}
    const fault=window.XinlanModuleRegistry?.getHost("equipment-fault")?.shadowRoot;if(fault){[["faultSyncBtn","module_xinlan:equipment_fault:query"],["faultRecalculateBtn","module_xinlan:equipment_fault:query"],["faultExportBtn","module_xinlan:equipment_fault:query"]].forEach(x=>assignPermission(fault,...x));}
    const yarn=window.XinlanModuleRegistry?.getHost("yarn-purchase")?.shadowRoot;
    if(yarn){[["syncBtn","module_xinlan:yarn:query"],["calcBtn","module_xinlan:yarn:query"],["pcGenerateBtn","module_xinlan:yarn:create"],["pcBatchSubmitBtn","module_xinlan:yarn:update"],["exportBtn","module_xinlan:yarn:query"]].forEach(x=>assignPermission(yarn,...x));}
    const process=window.XinlanModuleRegistry?.getHost("process-data")?.shadowRoot;
    if(process){[["processSyncBtn","module_xinlan:process_route:update"],["processImportBtn","module_xinlan:process_route:create"]].forEach(x=>assignPermission(process,...x));}
  }
  function applyPermissions(){
    mapPermissionTargets();
    const roleSelect=document.getElementById("currentRoleSelect");if(roleSelect)roleSelect.value=Rbac.preview;
    allRoots().forEach(root=>root.querySelectorAll?.("[data-permission]").forEach(el=>{const allowed=Permissions.has(el.dataset.permission);el.classList.toggle("permission-denied",!allowed);el.setAttribute("aria-disabled",String(!allowed));if("disabled" in el){if(!allowed)el.disabled=true;else if(!["apsConfirmTrialBtn","apsDispatchMesBtn","apsExportDispatchBtn","govRuleTrialBtn","govRulePublishBtn"].includes(el.id))el.disabled=false}el.title=allowed?(el.dataset.permissionTitle||""):`当前角色“${Permissions.roleLabel()}”无此权限：${el.dataset.permission}`}));
    renderPermissionMatrix();
    queueMicrotask(()=>{window.XinlanDebug?.execution?.refreshBar?.();window.XinlanP1Execution?.renderDispatchOverview?.()});
  }
  document.getElementById("currentRoleSelect")?.addEventListener("change",e=>setPreviewRole(e.target.value));
  document.addEventListener("click",e=>{const target=e.target.closest?.("[data-permission]");if(target&&!Permissions.has(target.dataset.permission)){e.preventDefault();e.stopImmediatePropagation();Audit.log("权限拦截",target.textContent.trim().slice(0,40)||target.dataset.permission,{module:"权限管理",risk:"HIGH",result:"DENIED",detail:`${Permissions.roleLabel()}无权限：${target.dataset.permission}`});alert(`当前角色“${Permissions.roleLabel()}”没有此操作权限。`)}},true);

  /* ===== 真实权限数据：/user/current/info + /menu/tree + /role/list + /role/detail ===== */
  const PERM_GROUPS={schedule:"排产计算与计划",beam:"织轴台账",reed:"钢筘台账",customer:"客户主数据",calendar:"车间日历",operation:"工序字典",process_route:"工艺路线",process_operation:"工艺工序",process_precedence:"工序先后",process_constraint:"排产约束",resource_mapping:"设备产能映射",yarn:"纱线",order:"订单",equipment_fault:"设备状态与停机记录",sync:"数据同步与导出",param:"系统参数",role:"角色授权",log:"操作日志",user:"账号",oauth:"OAuth认证",position:"岗位管理",task:"任务管理",dept:"部门管理",menu:"菜单管理",tenant:"租户管理",dict:"字典管理"};
  const PLATFORM_CODES=["module_system:param:query","module_system:param:update","module_system:log:query","module_system:log:export","module_system:role:query","module_system:role:detail","module_system:role:permission","module_system:user:query","module_system:user:update"];
  // 完整权限仍来自 sys_menu；页面按模块归组，父项可一次性包含该组子权限。
  const permGroup=code=>{const seg=String(code).split(":")[1]||"";return PERM_GROUPS[seg]||seg||"其他"};
  const ACTION_LABELS={create:"新增",delete:"删除",detail:"详情",export:"导出",patch:"批量修改",query:"查询",update:"修改",permission:"权限配置",reset:"重置密码",import:"导入"};
  const HIGH_FIDELITY_LABELS={
    "module_xinlan:schedule:query":"查看全部排程",
    "module_xinlan:schedule:generate":"执行排产计算",
    "module_xinlan:schedule:insert_analysis":"生成排产分析",
    "module_xinlan:schedule:load":"加载排产方案",
    "module_xinlan:schedule:confirm":"正式排产",
    "module_xinlan:schedule:adjust":"异常事件处理/局部重排",
    "module_xinlan:schedule:lock":"锁定计划",
    "module_xinlan:schedule:unlock":"提交/审批解锁",
    "module_xinlan:schedule:dispatch":"下发MES/失败重试",
    "module_xinlan:customer:query":"查看客户主数据",
    "module_xinlan:customer:update":"维护客户排产参数",
    "module_xinlan:reed:update":"维护钢筘",
    "module_xinlan:sync:query":"执行数据同步",
    "module_system:role:create":"新增角色",
    "module_system:role:update":"修改角色",
    "module_system:role:permission":"配置角色权限",
    "module_system:log:query":"查看审计日志",
    "module_system:log:export":"导出审计日志"
  };
  const permLabel=menu=>{
    const code=String(menu?.permission||"");
    const raw=String(menu?.title||menu?.name||"").trim();
    if(HIGH_FIDELITY_LABELS[code])return HIGH_FIDELITY_LABELS[code];
    // 数据库历史权限标题存在英文或 ??? 占位符时，按权限码生成稳定中文名称。
    if(raw&&!/[?]/.test(raw)&&/[\u4e00-\u9fff]/.test(raw))return raw;
    const parts=code.split(":");
    const module=parts[1]||"";
    const action=parts[2]||"";
    const moduleName=PERM_GROUPS[module]||module||"系统";
    return `${moduleName}${ACTION_LABELS[action]||"操作"}`;
  };
  const flattenMenus=(nodes,out=[])=>{(nodes||[]).forEach(node=>{out.push(node);if(node?.children?.length)flattenMenus(node.children,out)});return out};
  const canEditPermissions=()=>Rbac.isSuper||Rbac.serverPerms.has("module_system:role:permission");

  async function loadRbac(){
    try{
      const info=await resourceApi("/system/user/current/info");
      Rbac.isSuper=!!info?.is_superuser;
      Rbac.username=String(info?.username||"");
      Rbac.accountRoles=uniqueRoles((info?.roles||[]).filter(role=>role&&role.status==="0"));
      Rbac.serverPerms=new Set(info?.permissions||[]);
      const tree=await resourceApi("/system/menu/tree");
      Rbac.buttons=flattenMenus(Array.isArray(tree)?tree:tree?.items).filter(menu=>menu&&menu.type===3&&menu.permission&&menu.status!=="1")
        .sort((a,b)=>permGroup(a.permission).localeCompare(permGroup(b.permission),"zh-CN")||String(a.permission).localeCompare(String(b.permission)));
      const roleData=await resourceApi("/system/role/list?page_no=1&page_size=100");
      Rbac.roles=uniqueRoles((Array.isArray(roleData)?roleData:roleData?.items||[]).filter(role=>role&&role.status==="0"));
      await Promise.all(Rbac.roles.map(async role=>{
        const detail=await resourceApi(`/system/role/detail/${role.id}`);
        const menus=Array.isArray(detail?.menus)?detail.menus:[];
        const menuIds=menus.map(menu=>menu.id).filter(id=>Number.isInteger(id));
        Rbac.roleState.set(String(role.id),{
          data_scope:Number(detail?.data_scope??1),
          menu_ids:menuIds.slice(),
          dept_ids:(Array.isArray(detail?.depts)?detail.depts:[]).map(dept=>dept.id).filter(Boolean),
          // 该角色是本账号的角色、却读到空菜单：说明读取不可靠，禁止回写以免清空授权
          unverified:!menuIds.length&&Rbac.accountRoles.some(item=>String(item.id)===String(role.id))&&Rbac.serverPerms.size>0
        });
        Rbac.rolePerms.set(String(role.id),new Set(menus.map(menu=>menu.permission).filter(Boolean)));
      }));
      Rbac.loaded=true;Rbac.error="";
    }catch(error){
      Rbac.error=error?.message||String(error);
    }
    populateRoleSelect();applyPermissions();
    return Rbac;
  }

  function populateRoleSelect(){
    const select=document.getElementById("currentRoleSelect");if(!select)return;
    const own=Rbac.accountRoles.map(roleName).join("、");
    select.innerHTML=[`<option value="">本账号（${esc(own||(Rbac.isSuper?"系统管理员":"无角色"))}）</option>`]
      .concat(Rbac.roles.map(role=>`<option value="${role.id}">${esc(roleName(role))}</option>`)).join("");
    select.value=Rbac.preview;
    select.title="切换系统角色查看对应权限";
  }

  function setPreviewRole(roleId){
    const before=Permissions.roleLabel();
    Rbac.preview=roleId?String(roleId):"";
    applyPermissions();
    Audit.log("切换权限预览角色",Permissions.roleLabel(),{module:"权限管理",risk:"NORMAL",before,after:Permissions.roleLabel(),detail:"仅界面预览，后端仍按登录账号校验"});
    window.dispatchEvent(new CustomEvent("xinlan:permission-changed",{detail:{role:Permissions.role()}}));
  }

  async function toggleRolePermissions(role,menus,enabled){
    const state=Rbac.roleState.get(String(role.id));
    if(!state)throw new Error(`角色「${roleName(role)}」的现有授权未加载`);
    if(state.unverified)throw new Error(`角色「${roleName(role)}」的现有授权读取异常，已拒绝保存以免清空授权（请刷新重试）`);
    const ids=new Set(state.menu_ids);
    menus.forEach(menu=>enabled?ids.add(menu.id):ids.delete(menu.id));
    if(!ids.size)throw new Error("不能把角色的全部菜单授权清空，请先保留其所属页面菜单");
    await resourceApi("/system/role/permission/setting",{method:"PATCH",body:JSON.stringify({role_ids:[Number(role.id)],data_scope:state.data_scope,menu_ids:[...ids],dept_ids:state.dept_ids})});
    state.menu_ids=[...ids];
    const set=Rbac.rolePerms.get(String(role.id))||new Set();
    menus.forEach(menu=>enabled?set.add(menu.permission):set.delete(menu.permission));
    Rbac.rolePerms.set(String(role.id),set);
  }

  const toggleRolePermission=(role,menu,enabled)=>toggleRolePermissions(role,[menu],enabled);

  // 换模块时模板会重新克隆，分页条是全新节点，绑在旧节点上的翻页监听会随节点失效
  let permPager=null,permPagerBar=null;
  function permPagerFor(bar){
    if(!bar)return null;
    bar.style.display="";
    if(permPager&&permPagerBar===bar)return permPager;
    permPagerBar=bar;
    permPager=window.XinlanPager?.create({bar,unit:"个权限项",pageSize:20,onChange:()=>renderPermissionMatrix()})||null;
    return permPager;
  }
  const hidePermPager=root=>{const bar=root.getElementById("permissionPager");if(bar)bar.style.display="none"};

  function bindRoleCreate(root){
    const mask=root.getElementById("roleCreateMask"),open=root.getElementById("permissionAddRoleBtn");
    if(!mask||!open||mask.__bound)return;
    mask.__bound=true;
    const close=()=>{mask.classList.remove("open")};
    const reset=()=>{
      ["roleCreateName","roleCreateCode","roleCreateDescription"].forEach(id=>{const node=root.getElementById(id);if(node)node.value=""});
      const order=root.getElementById("roleCreateOrder");if(order)order.value="10";
      const scope=root.getElementById("roleCreateScope");if(scope)scope.value="1";
    };
    open.addEventListener("click",()=>{
      if(!canEditPermissions()||!Permissions.has("module_system:role:create")){
        alert(`当前角色“${Permissions.roleLabel()}”没有新增角色权限。`);return;
      }
      reset();mask.classList.add("open");root.getElementById("roleCreateName")?.focus();
    });
    root.getElementById("roleCreateClose")?.addEventListener("click",close);
    root.getElementById("roleCreateCancel")?.addEventListener("click",close);
    mask.addEventListener("click",event=>{if(event.target===mask)close()});
    root.getElementById("roleCreateSubmit")?.addEventListener("click",async()=>{
      const name=String(root.getElementById("roleCreateName")?.value||"").trim();
      const code=String(root.getElementById("roleCreateCode")?.value||"").trim().toUpperCase();
      const order=Math.max(1,Number(root.getElementById("roleCreateOrder")?.value||10));
      const data_scope=Number(root.getElementById("roleCreateScope")?.value||1);
      const description=String(root.getElementById("roleCreateDescription")?.value||"").trim();
      if(!name||!code){alert("请填写角色名称和角色编码。");return}
      const submit=root.getElementById("roleCreateSubmit");if(submit)submit.disabled=true;
      try{
        await resourceApi("/system/role/create",{method:"POST",body:JSON.stringify({name,code,order,data_scope,status:"0",description})});
        close();await loadRbac();
        summary(root,`角色“${name}”已创建，请在权限矩阵中配置权限。`);
      }catch(error){summary(root,`新增角色失败：${error?.message||error}`,true);alert(error?.message||"新增角色失败")}
      finally{if(submit)submit.disabled=false}
    });
  }

  const permissionTableHtml=(menus,grouped,editable,allMenus=menus)=>{
    let group="",rows="";
    menus.forEach(menu=>{
      const label=permGroup(menu.permission);
      if(grouped&&label!==group){
        group=label;
        // 父项始终操作完整权限组，不能因为表格分页而只操作当前页的子项。
        const groupMenus=allMenus.filter(item=>permGroup(item.permission)===label);
        rows+=`<tr class="perm-group-row"><td><b>${esc(group)}</b><div style="font-size:11px;color:#909399">包含 ${groupMenus.length} 项权限</div></td>`
          +Rbac.roles.map(role=>{
            const selected=groupMenus.filter(item=>Permissions.hasFor(role.id,item.permission)).length;
            return `<td><input type="checkbox" data-perm-group="${esc(group)}" data-role-id="${role.id}" data-menu-ids="${groupMenus.map(item=>item.id).join(",")}" ${selected===groupMenus.length?"checked":""} ${editable?"":"disabled"}></td>`;
          }).join("")
          +`<td><span class="tag ${groupMenus.every(item=>Permissions.has(item.permission))?"success":"denied"}">${groupMenus.every(item=>Permissions.has(item.permission))?"可用":"部分/禁止"}</span></td></tr>`;
      }
      rows+=`<tr><td>${esc(permLabel(menu))}<div style="font-size:11px;color:#909399">${esc(menu.permission)}</div></td>`
        +Rbac.roles.map(role=>`<td><input type="checkbox" ${editable?`data-perm-code data-role-id="${role.id}" data-menu-id="${menu.id}"`:""} ${Permissions.hasFor(role.id,menu.permission)?"checked":""} ${editable?"":"disabled"}></td>`).join("")
        +`<td><span class="tag ${Permissions.has(menu.permission)?"success":"denied"}">${Permissions.has(menu.permission)?"可用":"禁止"}</span></td></tr>`;
    });
    return `<div class="table-wrap"><table class="matrix"><thead><tr><th>权限项</th>${Rbac.roles.map(role=>`<th>${esc(roleName(role))}<div style="font-size:11px;color:#909399">${esc(role.code||role.id)}</div></th>`).join("")}<th>本账号</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  };

  async function handlePermissionChange(root,event){
    const cb=event.target;
    if(!cb.matches?.("input[data-perm-code],input[data-perm-group]"))return;
    const role=Rbac.roles.find(item=>String(item.id)===cb.dataset.roleId);
    const menus=cb.dataset.permGroup
      ? String(cb.dataset.menuIds||"").split(",").map(id=>Rbac.buttons.find(item=>String(item.id)===id)).filter(Boolean)
      : [Rbac.buttons.find(item=>String(item.id)===cb.dataset.menuId)].filter(Boolean);
    if(!role||!menus.length){cb.checked=!cb.checked;return}
    cb.disabled=true;
    try{
      await toggleRolePermissions(role,menus,cb.checked);
      const label=cb.dataset.permGroup||permLabel(menus[0]);
      Audit.log(cb.checked?"授予角色权限":"回收角色权限",`${roleName(role)} / ${label}`,{module:"权限管理",risk:"HIGH",before:cb.checked?"无权限":"有权限",after:cb.checked?"有权限":"无权限",detail:`${menus.length} 项子权限`});
      summary(root,`已保存：${roleName(role)} · ${label} → ${cb.checked?"允许":"禁止"}（${menus.length} 项子权限）`);
      renderPermissionMatrix();
    }catch(error){
      cb.checked=!cb.checked;
      Audit.log("修改角色权限失败",menus.map(menu=>menu.permission).join(","),{module:"权限管理",risk:"HIGH",result:"DENIED",detail:error?.message||String(error)});
      summary(root,`保存失败：${error?.message||error}`,true);
    }finally{cb.disabled=false}
  }

  function renderPermissionMatrix(){
    const root=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;
    const panel=root?.getElementById("panel-permission"),box=root?.getElementById("permissionMatrix");
    if(!panel||!box)return;
    bindRoleCreate(root);
    if(!panel.__permBound){
      panel.__permBound=true;
      box.addEventListener("change",event=>handlePermissionChange(root,event));
      root.getElementById("permissionRefreshBtn")?.addEventListener("click",()=>{permPager?.reset();loadRbac()});
      root.getElementById("permissionOnlyXinlan")?.addEventListener("change",()=>{permPager?.reset();renderPermissionMatrix()});
    }
    const buttons=Rbac.buttons;
    const onlyXinlan=root.getElementById("permissionOnlyXinlan")?.checked!==false;
    const visibleButtons=onlyXinlan?buttons.filter(menu=>String(menu.permission).startsWith("module_xinlan:")):buttons;
    permScopeCount=visibleButtons.length;
    permTotalCount=buttons.length;
    const realtime=root.getElementById("permissionRealtimeStatus");
    if(realtime)realtime.textContent=Rbac.loaded
      ? `当前账号：${Permissions.roleLabel()} · ${Permissions.has("module_xinlan:schedule:query")?"已启用按钮级权限控制":"当前账号暂无业务权限"}`
      : `权限数据加载中…`;
    if(!Rbac.loaded){
      box.innerHTML=`<div class="empty">权限数据未加载：${esc(Rbac.error||"加载中…")}</div>`;
      setSummary(root,`权限数据未加载：${Rbac.error||"加载中…"}`,true);
      hidePermPager(root);
      return;
    }
    if(!Rbac.roles.length){
      box.innerHTML='<div class="empty">后端还没有任何角色（sys_role 为空）。请先在后台「角色管理」建立角色并分配账号，本页才有可写的列。</div>';
      setSummary(root,"后端还没有任何角色",true);
      hidePermPager(root);
      return;
    }
    const editable=canEditPermissions();
    const pager=permPagerFor(root.getElementById("permissionPager"));
    const paged=pager?pager.slice(visibleButtons):visibleButtons;
    box.innerHTML=permissionTableHtml(paged,true,editable,visibleButtons);
    const liveRoot=root.getElementById("permissionLiveMatrix");
    if(liveRoot){
      const liveButtons=buttons.filter(menu=>Object.prototype.hasOwnProperty.call(HIGH_FIDELITY_LABELS,String(menu.permission)));
      liveRoot.innerHTML=permissionTableHtml(liveButtons,false,editable,buttons);
      if(!liveRoot.__permBound){
        liveRoot.__permBound=true;
        liveRoot.addEventListener("change",event=>handlePermissionChange(root,event));
      }
    }
    box.querySelectorAll("input[data-perm-group]").forEach(cb=>{
      const menus=String(cb.dataset.menuIds||"").split(",").map(id=>buttons.find(item=>String(item.id)===id)).filter(Boolean);
      const role=Rbac.roles.find(item=>String(item.id)===cb.dataset.roleId);
      const selected=menus.filter(item=>Permissions.hasFor(role?.id,item.permission)).length;
      cb.indeterminate=selected>0&&selected<menus.length;
    });
    setSummary(root,steadySummary());
  }

  // 摘要里的「权限码 N 项」必须跟表格实际渲染的那批一致，否则筛选后两个数字对不上
  let permScopeCount=0,permTotalCount=0;
  const steadySummary=()=>`权限码 ${permScopeCount} 项${permScopeCount!==permTotalCount?`（全部 ${permTotalCount} 项）`:""} · 权限组已归并 · 角色 ${Rbac.roles.length} 个`;
  function setSummary(root,text,isError){
    const node=root.getElementById("permissionSummary");
    if(!node)return;
    node.textContent=text;
    node.style.color=isError?"#f56c6c":"#606266";
  }
  function summary(root,text,isError){
    setSummary(root,text,isError);
    clearTimeout(summary.timer);
    summary.timer=setTimeout(()=>setSummary(root,steadySummary()),4000);
  }

  /* ===== 钢筘台账 ===== */
  let reedRoot=null,reedBoundRoot=null;
  function getReedRoot(){
    const root=window.XinlanModuleRegistry?.getHost("reed-management")?.shadowRoot||null;
    if(root)reedRoot=root;
    return reedRoot;
  }
  function reedToast(text){const root=getReedRoot(),el=root?.getElementById("reedToast");if(!el)return;el.textContent=text;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),1800)}
  let apiReedRows=[];
  function reedRows(){return apiReedRows}
  const resourceToken=()=>{
    for(const storage of [window.localStorage,window.sessionStorage]){
      const raw=storage.getItem('access_token');if(!raw)continue;
      try{const value=JSON.parse(raw);if(typeof value==='string')return value;if(value?.access_token)return value.access_token}catch(_){ }
      return raw;
    }
    return '';
  };
  async function resourceApi(path,options={}){
    const response=await fetch(`/api/v1${path}`,{...options,credentials:'include',headers:{'Content-Type':'application/json',...(resourceToken()?{Authorization:`Bearer ${resourceToken()}`}:{}) ,...(options.headers||{})}});
    const body=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(body.detail||body.msg||`请求失败（${response.status}）`);
    return body.data;
  }
  async function loadApiReeds(){
    const rows=await resourceApi('/xinlan/reeds');
    if(!Array.isArray(rows))return;
    apiReedRows=rows.map(row=>({
      id:row.id,code:row.comb_code,spec:row.specification||row.comb_no||'未维护规格',
      combNo:row.comb_no,width:row.width,
      endsPerDentOptions:Array.isArray(row.ends_per_dent_options)?row.ends_per_dent_options:[],
      inventoryQty:Number(row.inventory_qty||0),
      specMountedQty:row.mounted_qty==null?null:Number(row.mounted_qty),
      formalReservedQty:row.formal_reserved_qty==null?null:Number(row.formal_reserved_qty),
      inMachineQty:Number(row.in_machine_qty||0),location:row.location_code||'—',
      rawStatus:String(row.status||''),workshop:row.workshop_name||'共享工装库',
      status:row.status==='AVAILABLE'?'idle':row.status==='MAINTENANCE'?'maintenance':'inspection',
      inspectionStatus:'合格',useCount:0,maxUseCount:300
    }));
    window.XinlanMasterData?.registerReeds(apiReedRows);renderReeds();
  }
  // 后端任务映射出来的 plan 只有 reed 键（= 排产参数表里的钢筘规格）；"未提供/不适用"等占位串不能参与规格匹配。
  const reedSpecPlaceholder=/未提供|不适用|待维护|待工艺卡|缺少/;
  const reedSpecKey=value=>String(value??"").replaceAll("/","·").replace(/\s+/g,"");
  function reedPlanSpec(plan){const spec=String(plan?.techCardReedSpec||plan?.reedSpec||plan?.reed||"").trim();return reedSpecPlaceholder.test(spec)?"":spec}
  function reedIsOutsource(plan){return /外协|委外/.test([plan?.workshop,plan?.process,plan?.notes,plan?.source,plan?.supplier].filter(Boolean).join(" "))}
  function reedFormatDate(date){if(!(date instanceof Date)||Number.isNaN(date.getTime()))return "—";return `${date.getFullYear()}/${String(date.getMonth()+1).padStart(2,"0")}/${String(date.getDate()).padStart(2,"0")} ${String(date.getHours()).padStart(2,"0")}:${String(date.getMinutes()).padStart(2,"0")}`}
  function reedFormatDay(date){if(!(date instanceof Date)||Number.isNaN(date.getTime()))return "—";return `${date.getFullYear()}/${String(date.getMonth()+1).padStart(2,"0")}/${String(date.getDate()).padStart(2,"0")}`}
  function reedAddDays(date,days){const value=new Date(date);value.setDate(value.getDate()+days);return value}
  function reedReleaseText(stat){
    if(!stat?.nextRelease)return "—";
    return (stat.nextReleaseDayOnly?reedFormatDay:reedFormatDate)(stat.nextRelease);
  }
  // 只认带时刻的时窗（后端任务的 ISO 或 "YYYY-MM-DD HH:mm"）；纯日期不能当真实时窗用。
  function reedToDate(value){
    const raw=String(value??"").trim();
    if(!raw||!/T|\s\d{1,2}:\d{2}/.test(raw))return null;
    const date=new Date(raw.replace(" ","T"));
    return Number.isNaN(date.getTime())?null:date;
  }
  function reedPlanWindow(plan){
    const settings=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot,
      lead=Math.max(0,Number(settings?.getElementById("reedThreadingLeadHours")?.value||2)),
      turn=Math.max(0,Number(settings?.getElementById("reedTurnaroundHours")?.value||2));
    const realStart=reedToDate(plan?.ganttStartAt),realEnd=reedToDate(plan?.ganttEndAt);
    // 排产结果里的精确时窗优先：占用 = 织造时窗向前吃穿综提前量、向后吃下机周转缓冲。
    if(realStart){
      const useStart=new Date(realStart.getTime()-lead*3600e3);
      const release=realEnd&&realEnd>realStart?new Date(realEnd.getTime()+turn*3600e3)
        :new Date(useStart.getTime()+Math.max(1,Number(plan?.ganttDurationHours||plan?.duration||1))*3600e3);
      return {start:useStart,end:release,startText:reedFormatDate(useStart),endText:reedFormatDate(release)};
    }
    const raw=String(plan?.start||"").trim();
    if(!raw)return null;
    // 只有日期、没有精确时刻时不编造钟点：按整天粒度取边界，缓冲不足一天也占一天（宁可多算占用，不假报空闲）。
    const start=new Date(`${raw.slice(0,10)}T00:00:00`);
    if(Number.isNaN(start.getTime()))return null;
    const finish=reedAddDays(start,Math.max(0,Number(plan.duration||1)-1));
    const useStart=reedAddDays(start,-Math.ceil(lead/24)),release=reedAddDays(finish,Math.ceil(turn/24));
    return {start:useStart,end:release,dayOnly:true,startText:reedFormatDay(useStart),endText:reedFormatDay(release)};
  }
  // 钢筘规格显示口径（2026-09-22 确认）：幅宽(米) · 筘号# · 穿入数。
  // 台账只存筘号+幅宽(cm)；穿入数是订单属性，后端按筘号归并后回传，取不到就不显示这一段。
  function reedSpecLabel(item){
    const spec=String(item?.spec||"").trim(),
      parts=spec.match(/^(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)$/),
      combNo=String(item?.combNo??parts?.[1]??"").trim(),
      width=Number(item?.width??parts?.[2]),
      dents=(Array.isArray(item?.endsPerDentOptions)?item.endsPerDentOptions:[]).map(Number).filter(Number.isFinite),
      meters=Number.isFinite(width)&&width>0?`${Number((width/100).toFixed(2))}米`:"";
    return [meters,combNo?`${combNo}#`:"",dents.length?`${dents.join("/")}穿`:""].filter(Boolean).join(" · ")||spec||"未维护规格";
  }
  function reedSpecSort(a,b){
    const na=Number(a?.combNo??String(a?.spec||"").split("-")[0]),nb=Number(b?.combNo??String(b?.spec||"").split("-")[0]),
      wa=Number(a?.width??String(a?.spec||"").split("-")[1]),wb=Number(b?.width??String(b?.spec||"").split("-")[1]),
      ha=Number.isFinite(na),hb=Number.isFinite(nb);
    if(ha&&hb&&na!==nb)return na-nb;
    if(ha!==hb)return ha?-1:1;
    if(Number.isFinite(wa)&&Number.isFinite(wb)&&wa!==wb)return wa-wb;
    return String(a?.spec||"").localeCompare(String(b?.spec||""));
  }
  function reedSpecStats(spec,item){
    const key=reedSpecKey(spec),rows=reedRows().filter(r=>reedSpecKey(r?.spec)===key),plans=(window.XinlanMasterData?.state?.plans||[]).filter(Boolean),
      weaves=plans.filter(p=>p?.process==="织造"&&!reedIsOutsource(p)&&reedSpecKey(reedPlanSpec(p))===key),
      locked=weaves.filter(p=>p?.hardReserved||p?.status==="locked"||p?.taskStage==="linkedScheduled"||p?.taskStage==="running"),
      windows=locked.map(p=>reedPlanWindow(p)).filter(Boolean).sort((a,b)=>a.end-b.end),
      // 库存总量取台账实数（xinlan_comb.inventory_qty）；在机把数取后端按 COMB 预占聚合的
      // mounted_qty（HELD + 任务 LOCKED）是规格总量，会在同规格每条台账上重复返回，只取一次。
      // 旧接口未提供 mounted_qty 时才累加各台账的 in_machine_qty；空闲 = 总量 − 在机。
      total=rows.reduce((sum,r)=>sum+Math.max(0,Number(r?.inventoryQty||0)),0),
      mountedRows=rows.filter(r=>Number.isFinite(r.specMountedQty)),
      inMachine=mountedRows.length?mountedRows.reduce((qty,r)=>Math.max(qty,r.specMountedQty),0):rows.reduce((sum,r)=>sum+Math.max(0,Number(r?.inMachineQty||0)),0),
      reservedRows=rows.filter(r=>Number.isFinite(r.formalReservedQty)),
      formalReservedQty=reservedRows.length?reservedRows.reduce((qty,r)=>Math.max(qty,r.formalReservedQty),0):null,
      currentFree=Math.max(0,total-inMachine);
    return {spec,label:reedSpecLabel(item||rows[0]||{spec}),total,inMachine,currentFree,formalReservedQty,lockedCount:locked.length,nextRelease:windows[0]?.end||null,nextReleaseDayOnly:Boolean(windows[0]?.dayOnly),weaves,locked};
  }
  function reedStats(){
    const rows=reedRows(),plans=(window.XinlanMasterData?.state?.plans||[]).filter(Boolean),bySpec=new Map();
    rows.forEach(r=>{const key=reedSpecKey(r?.spec);if(key&&!bySpec.has(key))bySpec.set(key,r)});
    plans.filter(p=>p?.process==="织造").map(reedPlanSpec).filter(Boolean).forEach(spec=>{const key=reedSpecKey(spec);if(!bySpec.has(key))bySpec.set(key,{spec})});
    return [...bySpec.values()].sort(reedSpecSort).map(r=>reedSpecStats(String(r.spec||"").trim(),r));
  }
  let reedPager=null;
  function reedPagerFor(root){
    if(!reedPager)reedPager=window.XinlanPager?.create({after:()=>root.getElementById("reedLedgerBody")?.closest(".table-wrap"),onChange:()=>renderReeds()})||{slice:value=>value,reset(){}};
    return reedPager;
  }
  function reedForecastCard(stat){
    const rows=stat.locked.map(plan=>{
      const period=reedPlanWindow(plan);
      return `<li class="reed-window-row">
        <div><b>${esc(plan.order||"—")}</b><small>${esc(plan.batchNo||plan.id||"—")}</small></div>
        ${period ? `<span>${esc(period.startText)}${period.dayOnly ? '<small title="任务无精确时刻，按整天边界显示">按日</small>' : ""}</span><span>${esc(period.endText)}</span>` : '<span class="reed-window-pending">时窗待定</span>'}
      </li>`;
    });
    const previewCount=3;
    const remaining=rows.slice(previewCount);
    const windowCount=stat.lockedCount ? `${stat.lockedCount} 个任务时窗` : "正式预占";
    return `<article class="forecast-card reed-forecast-card">
      <header class="reed-forecast-head"><h3>${esc(stat.label)}</h3><span>${windowCount}</span></header>
      <dl class="reed-forecast-stats">
        <div><dt>库存总量</dt><dd>${stat.total}<small>把</small></dd></div>
        <div><dt>当前在机</dt><dd>${stat.inMachine}<small>把</small></dd></div>
        <div class="${stat.currentFree>0?'reed-stock-free':'reed-stock-empty'}"><dt>当前空闲</dt><dd>${stat.currentFree}<small>把</small></dd></div>
      </dl>
      ${rows.length ? `
        <div class="reed-window-head reed-window-row"><span>工单 / 批次</span><span>占用开始</span><span>预计释放</span></div>
        <ul class="reed-window-list">${rows.slice(0,previewCount).join("")}</ul>
        ${remaining.length ? `<details class="reed-window-more"><summary>其余 ${remaining.length} 条占用明细</summary><ul class="reed-window-list">${remaining.join("")}</ul></details>` : ""}
      ` : '<p class="reed-window-empty">暂无任务时窗明细</p>'}
    </article>`;
  }
  function renderReeds(){
    const root=getReedRoot();if(!root)return;
    const stats=reedStats(),total=stats.reduce((sum,x)=>sum+x.total,0),inMachine=stats.reduce((sum,x)=>sum+x.inMachine,0),free=Math.max(0,total-inMachine),locked=stats.reduce((sum,x)=>sum+x.lockedCount,0),
      metrics=root.getElementById("reedMetrics"),count=root.getElementById("reedCount"),body=root.getElementById("reedLedgerBody"),forecast=root.getElementById("reedForecast");
    if(!metrics||!count||!body||!forecast)return;
    const pager=reedPagerFor(root);
    metrics.innerHTML=[
      ["筘",total,"钢筘库存总量",""],["机",inMachine,"当前在机(排产预占)","orange"],["闲",free,"当前空闲","green"],["锁",locked,"正式计划预占","blue"],["规",stats.length,"钢筘规格","purple"]
    ].map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${x[1]}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");
    const q=(root.getElementById("reedSearch")?.value||"").toLowerCase(),filtered=stats.filter(x=>!q||reedSpecKey(x.spec.toLowerCase()).includes(reedSpecKey(q))||x.label.toLowerCase().includes(q));
    count.textContent=`当前 ${filtered.length} 个规格 / ${filtered.reduce((sum,x)=>sum+x.total,0)} 把库存`;
    body.innerHTML=pager.slice(filtered).map(x=>`<tr><td><b>${esc(x.label)}</b><div class="sub">台账原始规格 ${esc(x.spec)} · 按规格匹配，不展示单把编号</div></td><td><b>${x.total} 把</b></td><td>${x.inMachine} 把</td><td><b class="${x.currentFree>0?"":"bad"}">${x.currentFree} 把</b></td><td>${x.lockedCount} 个任务时窗</td><td>${esc(reedReleaseText(x))}</td><td>在机=正式排产预占把数（数采未接入钢筘）；库存总量含在机；目标时窗按规格数量动态校验</td></tr>`).join("")||`<tr><td colspan="7" class="empty">当前没有可展示的钢筘规格数据，请执行“同步钢筘数据”或检查主数据加载。</td></tr>`;
    // 服务端已区分台账在机数量与正式排产预占；旧版本接口仅能从正式织造计划中取占用依据。
    const occupied=filtered.filter(x=>x.formalReservedQty===null?x.lockedCount>0:x.formalReservedQty>0);
    forecast.innerHTML=occupied.map(reedForecastCard).join("")||`<p class="reed-forecast-empty">暂无排产占用数据</p>`;
    applyPermissions();
  }
  function initReeds(){
    const root=getReedRoot();if(!root)return;
    if(reedBoundRoot!==root){
      reedBoundRoot=root;
      root.querySelectorAll("[data-reed-tab]").forEach(btn=>btn.addEventListener("click",()=>{root.querySelectorAll("[data-reed-tab]").forEach(x=>x.classList.toggle("active",x===btn));root.querySelectorAll("[data-reed-pane]").forEach(x=>x.classList.toggle("active",x.dataset.reedPane===btn.dataset.reedTab))}));
      root.getElementById("reedSearch")?.addEventListener("input",()=>{reedPagerFor(root).reset();renderReeds()});
      const syncBtn=root.getElementById("reedSyncBtn"),exportBtn=root.getElementById("reedExportBtn");
      if(syncBtn)syncBtn.onclick=async()=>{try{await loadApiReeds();const rows=reedRows(),count=rows.length,total=rows.reduce((sum,row)=>sum+Math.max(0,Number(row.inventoryQty||0)),0);Audit.log("同步钢筘规格库存","钢筘库存/设备数采",{module:"钢筘管理",detail:`从 PostgreSQL 同步${count}个规格、${total}把库存并刷新当前在机把数`});reedToast(`已同步 ${count} 个规格 / ${total} 把库存`);}catch(error){reedToast(`同步失败：${error.message}`)}};
      if(exportBtn)exportBtn.onclick=()=>{const out=reedStats();download(`钢筘规格库存_${new Date().toISOString().slice(0,10)}.csv`,["钢筘规格,台账原始规格,库存总量,当前在机(排产预占),当前空闲,正式计划预占,最近释放",...out.map(x=>[x.label,x.spec,x.total,x.inMachine,x.currentFree,x.lockedCount,reedReleaseText(x)].map(v=>`"${String(v||"").replaceAll('"','""')}"`).join(","))].join("\n"));Audit.log("导出钢筘规格库存",`${out.length}个规格`,{module:"钢筘管理"})};
    }
    renderReeds();
    loadApiReeds().catch(error=>reedToast(`钢筘数据加载失败：${error.message}`));
  }
  window.addEventListener("xinlan:master:reeds",renderReeds);
  window.addEventListener("xinlan:master:plan",renderReeds);
  window.addEventListener("xinlan:master:plans",renderReeds);
  window.addEventListener("xinlan:module-changed",e=>{if(e.detail?.name==="reed-management")setTimeout(initReeds,0)});

  /* ===== 数据同步中心（ERP→APS 迁移，只读观测） ===== */
  const syncRoot=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;
  const syncState={sources:[],metrics:{},reconcile:{},steps:[],note:"",expanded:false,error:""};
  // 旧版本把"同步接口清单"存在浏览器里，现在改读后端 stg.etl_log，清掉历史残留。
  safeLocal.removeItem("xinlan_aps_sync_jobs_v3");
  const SYNC_STAGE_TEXT={extract:"抽取",clean:"清洗",load:"回写",load_public:"回写"};
  const SYNC_STATUS_TEXT={SUCCESS:"成功",PARTIAL:"部分成功",FAILED:"失败",RUNNING:"同步中",NEVER:"从未执行"};
  const SYNC_TAG_CLASS={SUCCESS:"success",PARTIAL:"warning",FAILED:"failed",RUNNING:"running",NEVER:"warning"};
  // 页面的状态筛选只有 成功/失败/同步中 三档，部分成功按失败归档。
  const SYNC_FILTER_CLASS={SUCCESS:"success",PARTIAL:"failed",FAILED:"failed",RUNNING:"running",NEVER:"failed"};
  function syncToast(text){const el=syncRoot?.getElementById("syncToast");if(!el)return;el.textContent=text;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),1800)}
  // last_synced_at 后端已转成本地，next_synced_at 还是裸 ISO，直接上屏会出现 "2026-09-24T03:30:00" 混在本地时间里。
  // 带 Z/偏移的按 UTC 解析再转本地，不带的按本地时间原样取值。
  function syncTime(value){
    const raw=String(value??"").trim();
    if(!raw)return "—";
    const matched=raw.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/);
    if(!matched)return raw;
    const sliced=`${matched[1]}-${matched[2]}-${matched[3]} ${matched[4]}:${matched[5]}:${matched[6]}`;
    if(!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(raw))return sliced;
    const date=new Date(raw);
    if(Number.isNaN(date.getTime()))return sliced;
    const pad=n=>String(n).padStart(2,"0");
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  }
  // shadow root 对象在模板重克隆后仍是同一个，事件只能绑一次，否则一次点击会被处理多次。
  let syncDelegated=false;
  async function loadSync(){
    if(!syncRoot||syncState.loading)return;
    syncState.loading=true;
    try{
      const [overview,etl]=await Promise.all([
        resourceApi("/xinlan/integration/sync-overview"),
        resourceApi("/xinlan/integration/etl?limit=400"),
      ]);
      syncState.sources=Array.isArray(overview?.sources)?overview.sources:[];
      syncState.metrics=overview?.metrics||{};
      syncState.reconcile=overview?.reconcile||{};
      syncState.note=overview?.trigger_note||"";
      const latestBatch=syncState.sources[0]?.batch_id;
      syncState.steps=(Array.isArray(etl?.rows)?etl.rows:[]).filter(row=>row.etl_batch_id===latestBatch);
      syncState.error="";
    }catch(error){
      syncState.sources=[];syncState.steps=[];syncState.error=error.message||"接口不可用";
    }finally{syncState.loading=false;renderSync()}
  }
  function syncStepRows(){
    if(!syncState.steps.length)return `<tr><td colspan="10" class="empty">最近批次没有明细记录</td></tr>`;
    const cells=syncState.steps.map(row=>`<tr><td><b>${esc(row.table_name||"—")}</b><div class="sub">${esc(row.src_factory||"")}${row.attempt_no>1?` · 第${row.attempt_no}次尝试`:""}</div></td><td>${esc(SYNC_STAGE_TEXT[row.stage]||row.stage||"—")}</td><td><span class="tag ${row.status==="SUCCESS"?"success":row.status==="FAILED"?"failed":"warning"}">${esc(row.status||"—")}</span></td><td>${esc(row.processed_rows??"0")}</td><td>${esc(row.rejected_rows??"0")}</td><td>${row.seconds===null||row.seconds===undefined?"—":`${Number(row.seconds).toFixed(2)}s`}</td><td class="sub" style="font-size:11px">${esc(row.error_text||"—")}</td></tr>`).join("");
    return `<tr><td colspan="10" style="padding:0"><table style="width:100%"><thead><tr><th>表</th><th>阶段</th><th>状态</th><th>处理行数</th><th>拒绝行数</th><th>耗时</th><th>错误/说明</th></tr></thead><tbody>${cells}</tbody></table></td></tr>`;
  }
  function renderSync(){
    if(!syncRoot)return;
    const metrics=syncRoot.getElementById("syncMetrics"),body=syncRoot.getElementById("syncBody"),reconcile=syncRoot.getElementById("syncReconcile");
    if(!metrics||!body||!reconcile)return;
    const m=syncState.metrics;
    metrics.innerHTML=[["接",m.interfaces??0,"同步接口",""],["成",m.healthy??0,"运行正常","green"],["败",m.failed??0,"同步失败","red"],["行",m.running??0,"正在同步","blue"],["量",m.processed_rows??0,"最近处理量","orange"]]
      .map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${esc(String(x[1]))}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");
    const q=String(syncRoot.getElementById("syncSearch")?.value||"").toLowerCase().trim();
    const status=String(syncRoot.getElementById("syncStatusFilter")?.value||"");
    const rows=syncState.sources.filter(x=>(!q||`${x.system} ${x.objects}`.toLowerCase().includes(q))&&(!status||SYNC_FILTER_CLASS[x.status]===status));
    body.innerHTML=rows.map(j=>`<tr><td><b>${esc(j.system)}</b><div class="sub">${esc(j.cron||"")}</div></td><td>${esc(j.objects)}</td><td>${esc(j.direction)}</td><td>${esc(j.mode)}</td><td>${esc(syncTime(j.last_synced_at))}</td><td>${esc(j.processed_rows??0)}行${Number(j.rejected_rows||0)?`<div class="sub">拒绝 ${esc(j.rejected_rows)} 行</div>`:""}</td><td><span class="tag ${SYNC_TAG_CLASS[j.status]||"warning"}">${SYNC_STATUS_TEXT[j.status]||esc(j.status)}</span><div class="sub">${esc(j.steps??0)} 步：成 ${esc(j.success_steps??0)} / 部 ${esc(j.partial_steps??0)} / 败 ${esc(j.failed_steps??0)}</div></td><td>${esc(j.seconds??0)}s</td><td>${esc(syncTime(j.next_synced_at))}</td><td><span class="action" data-sync-detail="${esc(j.batch_id??"")}">${syncState.expanded?"收起日志":"日志"}</span></td></tr>`).join("")
      + (rows.length&&syncState.expanded?syncStepRows():"")
      || `<tr><td colspan="10" class="empty">${syncState.error?`同步总览加载失败：${esc(syncState.error)}`:"没有符合条件的同步任务"}</tr>`;
    const r=syncState.reconcile;
    const list=items=>(items||[]).map(x=>`${x.label} ${x.count}`).join(" · ");
    reconcile.innerHTML=`<div class="reconcile-grid">
      <div class="reconcile-card${Number(r.reference_errors||0)?" danger":""}"><b>${esc(r.reference_errors??0)}</b><span>引用错误</span><div class="sub" style="margin-top:6px">${esc(list(r.reference_error_items))||"排产任务、批次与工序引用完整"}</div></div>
      <div class="reconcile-card"><b>${esc(r.to_improve??0)}</b><span>待完善</span><div class="sub" style="margin-top:6px">${esc(list(r.to_improve_items))}</div></div>
      <div class="reconcile-card"><b>${esc(r.production_orders??0)}</b><span>有效生产订单</span><div class="sub" style="margin-top:6px">有批次 ${esc(r.orders_with_batch??0)} · 批次 ${esc(r.production_batches??0)} · 排产任务 ${esc(r.schedule_tasks??0)}</div></div>
      <div class="reconcile-card"><b>${esc(r.machines??0)}/${esc(r.beams??0)}/${esc(r.combs??0)}</b><span>设备/织轴/钢筘</span></div>
    </div>${syncState.note?`<div class="sub" style="margin-top:8px">${esc(syncState.note)}</div>`:""}`;
    applyPermissions();
  }
  function bindSyncControls(){
    if(!syncRoot)return false;
    const exportBtn=syncRoot.getElementById("syncExportBtn");
    if(!exportBtn||exportBtn.__syncBound)return false;
    exportBtn.__syncBound=true;
    let timer=null;
    const reload=()=>{clearTimeout(timer);timer=setTimeout(renderSync,250)};
    syncRoot.getElementById("syncSearch")?.addEventListener("input",reload);
    syncRoot.getElementById("syncStatusFilter")?.addEventListener("change",reload);
    if(!syncDelegated){
      syncDelegated=true;
      syncRoot.addEventListener("click",event=>{
        const detail=event.target.closest?.("[data-sync-detail]");
        if(!detail)return;
        syncState.expanded=!syncState.expanded;
        renderSync();
      });
    }
    exportBtn.onclick=()=>{
      const rows=syncState.steps.length?syncState.steps.map(row=>[row.etl_batch_id,row.table_name,row.stage,row.src_factory||"",row.status,row.processed_rows,row.rejected_rows,row.seconds??"",row.error_text||""]):syncState.sources.map(j=>[j.batch_id,j.system,j.objects,j.direction,j.status,j.processed_rows,j.rejected_rows,j.seconds??"",j.last_synced_at||""]);
      const header=syncState.steps.length?["批次","表","阶段","来源工厂","状态","处理行数","拒绝行数","耗时秒","错误/说明"]:["批次","来源系统","同步对象","方向","状态","处理行数","拒绝行数","耗时秒","上次同步"];
      download(`数据同步日志_${new Date().toISOString().slice(0,10)}.csv`,[header,...rows].map(cells=>cells.map(v=>`"${String(v??"").replaceAll('"','""')}"`).join(",")).join("\n"));
      syncToast(`已导出 ${rows.length} 行`);
    };
    return true;
  }
  function initSync(){if(bindSyncControls()||!syncState.sources.length)loadSync()}
  window.XinlanSyncCenter={refresh:loadSync,render:renderSync,jobs:()=>syncState.sources.map(row=>({...row}))};
  window.addEventListener("xinlan:module-changed",event=>{if(event.detail?.name==="system-settings")setTimeout(initSync,0)});

  /* ===== 审计查询（后端聚合：sys_log + 业务对象回查 + 变更前后值） ===== */
  const auditRoot=window.XinlanModuleRegistry?.getHost("system-settings")?.shadowRoot;
  const auditState={pageNo:1,pageSize:20,total:0,rows:[],metrics:{},modules:[],hasNext:false,error:""};
  const auditVal=id=>String(auditRoot?.getElementById(id)?.value||"").trim();
  const auditFilterIds=["auditSearch","auditModuleFilter","auditRiskFilter","auditResultFilter"];
  const AUDIT_RISK_TEXT={HIGH:"高风险",MEDIUM:"中风险",NORMAL:"普通"};
  const AUDIT_RESULT_TEXT={SUCCESS:"成功",DENIED:"被拒绝",FAILED:"失败"};
  // 后端时间是不带时区的本地时间，直接截断显示，交给 Date 解析会再被浏览器时区偏移一次。
  function auditTimeText(value){
    const raw=String(value??"").trim();
    if(!raw)return "—";
    const matched=raw.match(/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?/);
    if(matched)return `${matched[1]} ${matched[2]}${matched[3]||":00"}`;
    const date=new Date(raw);
    return Number.isNaN(date.getTime())?raw:date.toLocaleString("zh-CN",{hour12:false});
  }
  function auditQuery(){
    const params=new URLSearchParams();
    params.set("page_no",String(auditState.pageNo));
    params.set("page_size",String(auditState.pageSize));
    const keyword=auditVal("auditSearch"),module=auditVal("auditModuleFilter"),risk=auditVal("auditRiskFilter"),result=auditVal("auditResultFilter");
    if(keyword)params.set("keyword",keyword);
    if(module)params.set("module",module);
    if(risk)params.set("risk",risk);
    if(result)params.set("result",result);
    return params.toString();
  }
  async function loadAudit(){
    if(!auditRoot)return;
    try{
      const page=await resourceApi(`/xinlan/integration/audit?${auditQuery()}`);
      auditState.rows=Array.isArray(page?.items)?page.items:[];
      auditState.total=Number(page?.total||0);
      auditState.modules=Array.isArray(page?.modules)?page.modules:auditState.modules;
      auditState.metrics=page?.metrics||{};
      auditState.hasNext=Boolean(page?.has_next);
      auditState.error="";
    }catch(error){
      auditState.rows=[];auditState.total=0;auditState.error=error.message||"接口不可用";
    }
    renderAudit();
  }
  function renderAudit(){
    if(!auditRoot)return;
    const metrics=auditRoot.getElementById("auditMetrics"),count=auditRoot.getElementById("auditCount"),body=auditRoot.getElementById("auditBody"),pager=auditRoot.getElementById("auditPager");
    if(!metrics||!count||!body)return;
    const m=auditState.metrics,pages=Math.max(1,Math.ceil(auditState.total/auditState.pageSize));
    metrics.innerHTML=[["日",m.today??0,"今日操作",""],["高",m.high_risk??0,"高风险操作","red"],["拒",m.denied??0,"权限拦截","orange"],["人",m.operators??0,"涉及操作人","blue"],["总",m.total??0,"日志总数","green"]]
      .map(x=>`<div class="metric-card"><div class="metric-icon ${x[3]}">${x[0]}</div><div><div class="metric-value">${esc(String(x[1]))}</div><div class="metric-label">${x[2]}</div></div></div>`).join("");
    const moduleSelect=auditRoot.getElementById("auditModuleFilter");
    if(moduleSelect&&moduleSelect.options.length<=1)auditState.modules.forEach(name=>moduleSelect.add(new Option(name,name)));
    count.textContent=`共 ${auditState.total} 条`;
    body.innerHTML=auditState.rows.map(row=>{
      const change=row.before||row.after?`${esc(row.before||"—")} → ${esc(row.after||"—")}`:"—";
      return `<tr><td>${esc(auditTimeText(row.created_time))}</td><td>${esc(row.module||"—")}</td><td><b>${esc(row.action||"—")}</b></td><td>${esc(row.object_label||"—")}</td><td>${esc(row.operator_name||"未记录")}<div class="sub">${esc(row.role_names||"—")}</div></td><td><span class="tag ${String(row.risk||"normal").toLowerCase()}">${AUDIT_RISK_TEXT[row.risk]||esc(row.risk||"—")}</span></td><td><span class="tag ${String(row.result||"failed").toLowerCase()}">${AUDIT_RESULT_TEXT[row.result]||esc(row.result||"—")}</span><div class="sub">${esc(row.response_code??"")}</div></td><td class="audit-detail">${esc(row.detail||"—")}${row.reason?`<div class="sub">原因：${esc(row.reason)}</div>`:""}</td><td class="audit-change">${change}</td></tr>`;
    }).join("")||`<tr><td colspan="9" class="empty">${auditState.error?`审计日志加载失败：${esc(auditState.error)}`:"当前筛选条件下没有操作日志。本页只记录写操作（新增/修改/删除/排产/确认/下发/同步），查询和打开页面不入表。"}</td></tr>`;
    if(pager){
      pager.innerHTML=`<span class="sub">每页</span><select id="auditPageSize">${[20,50,100].map(n=>`<option${n===auditState.pageSize?" selected":""}>${n}</option>`).join("")}</select><button class="btn small" id="auditPrevBtn"${auditState.pageNo<=1?" disabled":""}>上一页</button><button class="btn small" id="auditNextBtn"${auditState.pageNo>=pages?" disabled":""}>下一页</button><span class="sub">第 ${auditState.pageNo} / ${pages} 页</span>`;
      const pageSizeSelect=auditRoot.getElementById("auditPageSize");
      if(pageSizeSelect)pageSizeSelect.onchange=event=>{auditState.pageSize=Number(event.target.value)||20;auditState.pageNo=1;loadAudit()};
      const prevBtn=auditRoot.getElementById("auditPrevBtn");
      if(prevBtn)prevBtn.onclick=()=>{if(auditState.pageNo>1){auditState.pageNo--;loadAudit()}};
      const nextBtn=auditRoot.getElementById("auditNextBtn");
      if(nextBtn)nextBtn.onclick=()=>{if(auditState.pageNo<pages){auditState.pageNo++;loadAudit()}};
    }
    applyPermissions();
  }
  // 模块每次被打开会重新克隆模板进 shadow root，绑在旧节点上的事件会随节点一起失效，
  // 所以绑定标记写在元素上（__auditBound），发现是新节点就重新绑一次并补一次加载。
  function bindAuditControls(){
    if(!auditRoot)return false;
    const search=auditRoot.getElementById("auditSearch");
    if(!search||search.__auditBound)return false;
    search.__auditBound=true;
    let timer=null;
    const reload=()=>{clearTimeout(timer);timer=setTimeout(()=>{auditState.pageNo=1;loadAudit()},400)};
    auditFilterIds.forEach(id=>{const el=auditRoot.getElementById(id);if(el)el.addEventListener(id==="auditSearch"?"input":"change",reload)});
    const clearBtn=auditRoot.getElementById("auditClearFilterBtn");
    if(clearBtn)clearBtn.onclick=()=>{auditFilterIds.forEach(id=>{const el=auditRoot.getElementById(id);if(el)el.value=""});auditState.pageNo=1;loadAudit()};
    const exportBtn=auditRoot.getElementById("auditExportBtn");
    if(exportBtn)exportBtn.onclick=()=>{
      const header=["时间","模块","动作","业务对象","操作人","角色","风险","结果","响应码","详情","变更前","变更后"];
      const rows=auditState.rows.map(row=>[auditTimeText(row.created_time),row.module||"",row.action||"",row.object_label||"",row.operator_name||"",row.role_names||"",AUDIT_RISK_TEXT[row.risk]||row.risk||"",AUDIT_RESULT_TEXT[row.result]||row.result||"",row.response_code??"",row.detail||"",row.before||"",row.after||""]);
      download(`审计日志_第${auditState.pageNo}页_${new Date().toISOString().slice(0,10)}.csv`,[header,...rows].map(cells=>cells.map(v=>`"${String(v??"").replaceAll('"','""')}"`).join(",")).join("\n"));
      Audit.log("导出审计日志",`${auditState.rows.length}条`,{module:"审计日志",risk:"MEDIUM"});
    };
    return true;
  }
  function initAudit(){
    if(bindAuditControls()||!auditState.rows.length)loadAudit();
  }
  window.XinlanAuditOps={refresh:loadAudit};
  window.addEventListener("xinlan:module-changed",event=>{if(event.detail?.name==="system-settings")setTimeout(initAudit,0)});

  /* ===== 跨模块审计捕获 ===== */
    const knownActions={createBackupBtn:["创建整库备份","备份与恢复","MEDIUM"],saveBackupPolicyBtn:["保存备份策略","备份与恢复","MEDIUM"],runDrillBtn:["恢复演练校验归档","备份与恢复","MEDIUM"],autoScheduleBtn:["执行排产计算","计划排产","HIGH"],apsConfirmTrialBtn:["正式排产","计划排产","HIGH"],apsDispatchMesBtn:["下发MES","联动排产总览","HIGH"],apsExportDispatchBtn:["导出派工","联动排产总览","MEDIUM"],apsUnlockApprovalBtn:["查看解锁审批","计划排产","HIGH"],apsGenerateTrialBtn:["执行排产计算","计划排产","HIGH"],syncBtn:["同步数据","数据同步","MEDIUM"],saveBtn:["保存系统设置草稿","系统设置","HIGH"],govRuleTrialBtn:["规则试算","系统设置","MEDIUM"],govRulePublishBtn:["发布规则","系统设置","HIGH"]};
  function bindAuditRoot(root,moduleName){root?.addEventListener("click",e=>{const el=e.target.closest?.("button,.action-link,[data-account-action]");if(!el||el.closest?.("[data-reed-tab],[data-reed-detail],[data-reed-action],[data-sync-run],[data-sync-detail]")||el.id==="auditClearFilterBtn")return;const info=knownActions[el.id],label=(info?.[0]||el.textContent||"").trim().replace(/\s+/g," ").slice(0,50);if(!label)return;const risk=info?.[2]||(/锁定|解锁|发布|删除|恢复默认|导入/.test(label)?"HIGH":/同步|新增|修改|确认/.test(label)?"MEDIUM":"NORMAL");setTimeout(()=>Audit.log(label,el.dataset.detail||el.dataset.id||"页面操作",{module:info?.[1]||moduleName,risk,detail:`按钮操作：${label}`}),0)},true)}
  bindAuditRoot(document,"计划排产");allRoots().filter(x=>x!==document).forEach(root=>bindAuditRoot(root,root.host?.dataset?.integratedModule||"业务模块"));
  window.addEventListener("xinlan:rule-version-published",e=>Audit.log("发布规则",e.detail?.version||"新规则版本",{module:"系统设置",risk:"HIGH",detail:"规则试算完成后发布，影响下一次排产"}));
  window.addEventListener("xinlan:master:reed-flow",e=>{const r=e.detail?.row;if(r)Audit.log(r.action,r.code,{module:"钢筘管理",risk:/释放|维修/.test(r.action)?"MEDIUM":"NORMAL",detail:r.detail||""})});

  window.XinlanRbac={state:()=>Rbac,reload:loadRbac,setPreview:setPreviewRole};
  initReeds();initSync();initAudit();applyPermissions();loadRbac();
})();
