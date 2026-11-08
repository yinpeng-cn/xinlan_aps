(function () {
  "use strict";
  if (window.__xinlanAccountMenuReady) return;
  window.__xinlanAccountMenuReady = true;

  const API = "/api/v1";
  const ICONS = { profile: "♙", permission: "▣", manage: "☰", password: "⌁", security: "◇", logout: "↪" };
  const LABELS = { profile: "个人信息", permission: "角色与权限", manage: "用户与角色管理", password: "修改密码", security: "登录与安全", logout: "退出登录" };

  const style = document.createElement("style");
  style.id = "xinlanAccountMenuStyle";
  style.textContent = `
    .xl-am-panel{position:fixed;z-index:2147483000;width:244px;background:#fff;border:1px solid #e6e8eb;border-radius:8px;
      box-shadow:0 10px 28px rgba(31,45,61,.16);overflow:hidden;font-size:13px;color:#303133}
    .xl-am-panel[hidden]{display:none}
    .xl-am-head{display:flex;align-items:center;gap:11px;padding:14px 14px 12px;background:#fbfcfe}
    .xl-am-avatar{width:38px;height:38px;flex:0 0 38px;border-radius:50%;background:#e8f3ff;color:#2f7fe0;
      display:flex;align-items:center;justify-content:center;font-weight:700;font-size:15px}
    .xl-am-name{font-size:14px;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .xl-am-role{font-size:12px;color:#909399;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .xl-am-sep{height:1px;background:#ebeef5}
    .xl-am-item{height:40px;padding:0 14px;display:flex;align-items:center;gap:10px;cursor:pointer}
    .xl-am-item:hover{background:#f5f7fa;color:#2f7fe0}
    .xl-am-icon{width:18px;text-align:center;color:#909399;font-size:14px}
    .xl-am-item:hover .xl-am-icon{color:#2f7fe0}
    .xl-am-item.logout,.xl-am-item.logout .xl-am-icon{color:#f56c6c}
    .xl-am-mask{position:fixed;inset:0;z-index:2147483001;background:rgba(17,24,39,.42);display:flex;align-items:center;justify-content:center}
    .xl-am-mask[hidden]{display:none}
    .xl-am-dialog{width:min(440px,92vw);background:#fff;border-radius:10px;box-shadow:0 18px 48px rgba(31,45,61,.24);overflow:hidden}
    .xl-am-title{height:50px;padding:0 18px;display:flex;align-items:center;justify-content:space-between;font-size:15px;font-weight:650;border-bottom:1px solid #ebeef5}
    .xl-am-close{border:0;background:none;font-size:20px;line-height:1;color:#909399;cursor:pointer}
    .xl-am-body{padding:18px;max-height:60vh;overflow:auto;font-size:13px;color:#303133;line-height:1.7}
    .xl-am-row{display:flex;gap:12px;padding:6px 0;border-bottom:1px dashed #f0f2f5}
    .xl-am-row:last-child{border-bottom:0}
    .xl-am-label{flex:0 0 84px;color:#909399}
    .xl-am-value{flex:1;min-width:0;word-break:break-all}
    .xl-am-field{margin-bottom:12px}
    .xl-am-field label{display:block;margin-bottom:6px;color:#606266}
    .xl-am-field input{width:100%;height:36px;padding:0 10px;border:1px solid #dcdfe6;border-radius:4px;font-size:13px;outline:0}
    .xl-am-field input:focus{border-color:#2f7fe0}
    .xl-am-hint{font-size:12px;color:#909399;margin-top:4px}
    .xl-am-error{display:none;margin-top:4px;font-size:12px;color:#f56c6c}
    .xl-am-error.show{display:block}
    .xl-am-foot{display:flex;justify-content:flex-end;gap:10px;padding:12px 18px;border-top:1px solid #ebeef5;background:#fbfcfe}
    .xl-am-btn{height:32px;padding:0 16px;border:1px solid #dcdfe6;border-radius:4px;background:#fff;color:#606266;font-size:13px;cursor:pointer}
    .xl-am-btn.primary{border-color:#2f7fe0;background:#2f7fe0;color:#fff}
    .xl-am-btn[hidden]{display:none}
    .xl-am-btn:disabled{opacity:.6;cursor:not-allowed}
    .xl-am-empty{color:#909399}
  `;
  document.head.appendChild(style);

  const panel = document.createElement("div");
  panel.className = "xl-am-panel";
  panel.id = "xlAccountPanel";
  panel.hidden = true;
  panel.innerHTML = `
    <div class="xl-am-head">
      <span class="xl-am-avatar">A</span>
      <div style="min-width:0;flex:1">
        <div class="xl-am-name"></div>
        <div class="xl-am-role"></div>
      </div>
    </div>
    <div class="xl-am-sep"></div>
    ${["profile", "permission", "manage", "password", "security"].map(action => `
      <div class="xl-am-item" data-xl-action="${action}"><span class="xl-am-icon">${ICONS[action]}</span><span>${LABELS[action]}</span></div>
    `).join("")}
    <div class="xl-am-sep"></div>
    <div class="xl-am-item logout" data-xl-action="logout"><span class="xl-am-icon">${ICONS.logout}</span><span>${LABELS.logout}</span></div>
  `;
  document.body.appendChild(panel);

  const modal = document.createElement("div");
  modal.className = "xl-am-mask";
  modal.id = "xlAccountModal";
  modal.hidden = true;
  modal.innerHTML = `
    <div class="xl-am-dialog" role="dialog" aria-modal="true">
      <div class="xl-am-title"><span class="xl-am-title-text"></span><button class="xl-am-close" type="button" aria-label="关闭">×</button></div>
      <div class="xl-am-body"></div>
      <div class="xl-am-foot">
        <button class="xl-am-btn" type="button" data-xl-x="cancel">关闭</button>
        <button class="xl-am-btn primary" type="button" data-xl-x="ok" hidden>确定</button>
      </div>
    </div>
  `;
  document.body.appendChild(modal);

  const panelName = panel.querySelector(".xl-am-name");
  const panelRole = panel.querySelector(".xl-am-role");
  const modalTitle = modal.querySelector(".xl-am-title-text");
  const modalBody = modal.querySelector(".xl-am-body");
  const modalOk = modal.querySelector('[data-xl-x="ok"]');
  const modalCancel = modal.querySelector('[data-xl-x="cancel"]');
  let anchor = null;
  let currentAction = "";
  let infoPromise = null;

  const escapeText = value => String(value == null ? "" : value);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function accessToken() {
    for (const storage of [window.localStorage, window.sessionStorage]) {
      let raw;
      try { raw = storage.getItem("access_token"); } catch (_) { raw = null; }
      if (!raw) continue;
      try {
        const value = JSON.parse(raw);
        if (typeof value === "string") return value;
        if (value && value.access_token) return value.access_token;
      } catch (_) { /* 非 JSON 的原始令牌 */ }
      return raw;
    }
    return "";
  }

  async function api(path, options) {
    const opts = options || {};
    const headers = { "Content-Type": "application/json" };
    const token = accessToken();
    if (token) headers.Authorization = "Bearer " + token;
    const response = await fetch(API + path, Object.assign({ credentials: "include" }, opts, { headers: Object.assign(headers, opts.headers || {}) }));
    let body = {};
    try { body = await response.json(); } catch (_) { body = {}; }
    if (!response.ok || (body && body.code !== 0 && body.success === false)) {
      throw new Error(body.msg || body.detail || ("接口请求失败：" + response.status));
    }
    return body.data;
  }

  function loadInfo(force) {
    if (!force && infoPromise) return infoPromise;
    infoPromise = api("/system/user/current/info").catch(error => {
      infoPromise = null;
      throw error;
    });
    return infoPromise;
  }

  function roleLabel(info) {
    if (info && Array.isArray(info.roles) && info.roles.length) {
      return info.roles.map(role => role.name || role.code || ("角色" + role.id)).join("、");
    }
    return info && info.is_superuser ? "系统管理员" : "未分配角色";
  }

  async function refreshPanelHead() {
    panelName.textContent = "admin";
    panelRole.textContent = "系统管理员";
    try {
      const info = await loadInfo();
      if (info) {
        panelName.textContent = info.name || info.username || "admin";
        panelRole.textContent = roleLabel(info);
      }
    } catch (_) { /* 离线时保留占位 */ }
  }

  function positionPanel(target) {
    const rect = target.getBoundingClientRect();
    const width = 244;
    const left = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8));
    const top = Math.min(rect.bottom + 8, window.innerHeight - 300);
    panel.style.left = left + "px";
    panel.style.top = Math.max(8, top) + "px";
  }

  function openPanel(target) {
    anchor = target;
    positionPanel(target);
    panel.hidden = false;
    refreshPanelHead();
  }

  function closePanel() {
    panel.hidden = true;
    anchor = null;
  }

  function closeModal() {
    modal.hidden = true;
    currentAction = "";
  }

  function appendRow(label, value) {
    const row = el("div", "xl-am-row");
    row.appendChild(el("div", "xl-am-label", label));
    row.appendChild(el("div", "xl-am-value", value));
    modalBody.appendChild(row);
  }

  function showEmpty(text) {
    modalBody.appendChild(el("div", "xl-am-empty", text));
  }

  function setModalMode(title, showOk) {
    modalTitle.textContent = title;
    modal.hidden = false;
    modalOk.hidden = !showOk;
    modalCancel.textContent = showOk ? "取消" : "关闭";
    modalBody.innerHTML = "";
  }

  async function openProfile() {
    setModalMode("个人信息", false);
    showEmpty("正在读取账号信息…");
    try {
      const info = await loadInfo(true);
      modalBody.innerHTML = "";
      appendRow("姓名", info.name || "—");
      appendRow("登录账号", info.username || "—");
      appendRow("手机号", info.mobile || "—");
      appendRow("邮箱", info.email || "—");
      appendRow("所属部门", info.dept_name || "—");
      appendRow("角色", roleLabel(info));
      appendRow("最近登录", info.last_login || "—");
    } catch (error) {
      modalBody.innerHTML = "";
      showEmpty("读取失败：" + error.message);
    }
  }

  async function openPermission() {
    setModalMode("角色与权限", false);
    showEmpty("正在读取角色信息…");
    try {
      const info = await loadInfo(true);
      modalBody.innerHTML = "";
      const roles = Array.isArray(info.roles) ? info.roles : [];
      if (!roles.length) {
        showEmpty(info.is_superuser ? "本账号为超级管理员，拥有全部权限。" : "本账号暂未分配角色。");
      } else {
        roles.forEach(role => {
          const count = Array.isArray(role.menus) ? role.menus.length : 0;
          appendRow(role.name || role.code || ("角色" + role.id), `${role.code || ""}${count ? " · " + count + " 项权限" : ""}`);
        });
      }
      const note = el("div", "xl-am-hint", "权限由管理端【用户管理 / 角色管理】维护，此处仅展示当前账号的授权结果。");
      modalBody.appendChild(note);
    } catch (error) {
      modalBody.innerHTML = "";
      showEmpty("读取失败：" + error.message);
    }
  }

  function openAdminConsole() {
    // 鑫兰页作为 embedded 路由不渲染基础框架的侧边菜单，只能切路由进用户管理。
    window.location.hash = "#/system/user";
  }

  function field(labelText, inputId, placeholder) {
    const wrap = el("div", "xl-am-field");
    wrap.appendChild(el("label", "", labelText));
    const input = el("input");
    input.type = "password";
    input.id = inputId;
    input.autocomplete = inputId === "xlPwdOld" ? "current-password" : "new-password";
    input.placeholder = placeholder || "";
    wrap.appendChild(input);
    return wrap;
  }

  function openPassword() {
    setModalMode("修改密码", true);
    const error = el("div", "xl-am-error");
    modalBody.appendChild(field("当前密码", "xlPwdOld"));
    modalBody.appendChild(field("新密码", "xlPwdNew"));
    modalBody.appendChild(field("确认新密码", "xlPwdConfirm"));
    modalBody.appendChild(el("div", "xl-am-hint", "6–13 位，且同时包含小写字母、数字和特殊字符。"));
    modalBody.appendChild(error);

    modalOk.onclick = async () => {
      const oldPassword = modalBody.querySelector("#xlPwdOld").value;
      const newPassword = modalBody.querySelector("#xlPwdNew").value;
      const confirmPassword = modalBody.querySelector("#xlPwdConfirm").value;
      const fail = message => {
        error.textContent = message;
        error.classList.add("show");
      };
      error.classList.remove("show");
      if (!oldPassword || !newPassword || !confirmPassword) return fail("请完整填写三个密码框");
      if (newPassword !== confirmPassword) return fail("两次输入的新密码不一致");
      if (newPassword.length < 6 || newPassword.length > 13) return fail("密码长度必须为 6-13 位");
      if (!/[a-z]/.test(newPassword)) return fail("密码必须包含小写字母");
      if (!/\d/.test(newPassword)) return fail("密码必须包含数字");
      if (!/[^A-Za-z0-9]/.test(newPassword)) return fail("密码必须包含特殊字符");
      modalOk.disabled = true;
      modalOk.textContent = "提交中…";
      try {
        await api("/system/user/current/password/change", {
          method: "PUT",
          body: JSON.stringify({ old_password: oldPassword, new_password: newPassword })
        });
        ["access_token", "refresh_token"].forEach(key => {
          try { localStorage.removeItem(key); } catch (_) {}
          try { sessionStorage.removeItem(key); } catch (_) {}
        });
        closeModal();
        alert("密码修改成功，请重新登录。");
        window.location.href = window.location.origin + "/#/login?redirect=" + encodeURIComponent(window.location.pathname + window.location.hash);
      } catch (submitError) {
        fail(submitError.message || "修改失败");
        modalOk.disabled = false;
        modalOk.textContent = "确定";
      }
    };
  }

  async function openSecurity() {
    setModalMode("登录与安全", false);
    showEmpty("正在读取账号信息…");
    try {
      const info = await loadInfo(true);
      modalBody.innerHTML = "";
      appendRow("登录账号", info.username || "—");
      appendRow("角色", roleLabel(info));
      appendRow("最近登录", info.last_login || "—");
      appendRow("登录方式", "账号密码（浏览器会话）");
      modalBody.appendChild(el("div", "xl-am-hint", "忘记口令请联系系统管理员在管理端重置；超级管理员需直接维护数据库。"));
    } catch (error) {
      modalBody.innerHTML = "";
      showEmpty("读取失败：" + error.message);
    }
  }

  function doLogout() {
    ["access_token", "refresh_token"].forEach(key => {
      try { localStorage.removeItem(key); } catch (_) {}
      try { sessionStorage.removeItem(key); } catch (_) {}
    });
    closeModal();
    window.location.href = window.location.origin + "/#/login?redirect=" + encodeURIComponent(window.location.pathname + window.location.hash);
  }

  function runAction(action) {
    currentAction = action;
    if (action === "profile") return openProfile();
    if (action === "permission") return openPermission();
    if (action === "manage") return openAdminConsole();
    if (action === "password") return openPassword();
    if (action === "security") return openSecurity();
    if (action === "logout") {
      setModalMode("退出登录", true);
      modalBody.appendChild(el("div", "", "确定退出当前账号吗？退出后需要重新登录才能继续使用系统。"));
      modalOk.onclick = doLogout;
      return undefined;
    }
    return undefined;
  }

  panel.addEventListener("click", event => {
    const item = event.target.closest("[data-xl-action]");
    if (!item) return;
    event.stopPropagation();
    const action = item.dataset.xlAction;
    closePanel();
    runAction(action);
  });

  modal.addEventListener("click", event => {
    if (event.target === modal) closeModal();
    const closeBtn = event.target.closest(".xl-am-close");
    if (closeBtn) closeModal();
    const cancel = event.target.closest('[data-xl-x="cancel"]');
    if (cancel) closeModal();
  });

  document.addEventListener("click", event => {
    const path = typeof event.composedPath === "function" ? event.composedPath() : [];
    const chip = path.find(node => node && node.classList && (node.classList.contains("admin") || node.classList.contains("admin-static")));
    if (chip) {
      event.preventDefault();
      event.stopPropagation();
      if (anchor === chip && !panel.hidden) {
        closePanel();
      } else {
        if (chip.classList) chip.classList.remove("open");
        openPanel(chip);
      }
      return;
    }
    if (!panel.hidden && !path.includes(panel)) closePanel();
  }, true);

  window.addEventListener("resize", closePanel);
  window.addEventListener("scroll", closePanel, true);
})();
