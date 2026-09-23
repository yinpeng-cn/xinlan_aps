/*
 * 设置页「真实生效」的运行参数层
 *
 * 职责：把系统设置里的安全/日志/二次确认控件接到后端 sys_param（系统参数），
 *      并展示两块只有后端才有答案的事实：登录失败锁定状态、操作日志保留情况。
 *
 * 与 system-settings.js 的分工：那套 .config-input/.config-switch 仍然属于
 * 「导出/导入配置包」的演示控件；本文件只认 [data-param] 的控件，
 * 值直接来自数据库，改一项立刻写库，不进配置包、不落 localStorage。
 */
(function () {
  "use strict";

  const PARAM_KEYS = {
    confirmHighRisk: "xinlan_confirm_high_risk_enabled",
    loginLockEnabled: "xinlan_login_lock_enabled",
    loginMaxFail: "xinlan_login_max_fail_attempts",
    loginLockMinutes: "xinlan_login_lock_minutes",
    noticeChannels: "xinlan_notice_channels"
  };

  // 参数行还没入库时的兜底值；通知渠道默认只有站内消息（唯一有投递实现的渠道）
  const PARAM_DEFAULTS = {
    [PARAM_KEYS.confirmHighRisk]: "true",
    [PARAM_KEYS.loginLockEnabled]: "true",
    [PARAM_KEYS.loginMaxFail]: "5",
    [PARAM_KEYS.loginLockMinutes]: "30",
    [PARAM_KEYS.noticeChannels]: "inapp"
  };

  // 渠道码 → 页面文案；目前后端只有站内消息（框架公告表）这一条投递链路
  const NOTICE_CHANNELS = [
    { code: "inapp", label: "站内消息", deliverable: true },
    { code: "wecom", label: "企业微信", deliverable: false },
    { code: "mail", label: "邮件", deliverable: false }
  ];

  const rows = new Map(); // config_key -> {id, config_name, config_type, status, description, config_value}
  let loadError = "";
  let loaded = false;

  function accessToken() {
    for (const storage of [window.localStorage, window.sessionStorage]) {
      const raw = storage.getItem("access_token");
      if (!raw) continue;
      try {
        const parsed = JSON.parse(raw);
        if (typeof parsed === "string") return parsed;
        if (parsed && parsed.access_token) return parsed.access_token;
      } catch (_) {
        return raw;
      }
    }
    return "";
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    const token = accessToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const response = await fetch(`/api/v1${path}`, {
      method: options.method || "GET",
      credentials: "include",
      ...options,
      headers
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(body.detail || body.msg || `请求失败（${response.status}）`);
    }
    return body.data;
  }

  function valueOf(key) {
    const row = rows.get(key);
    const raw = row && row.config_value != null ? String(row.config_value) : PARAM_DEFAULTS[key];
    return raw == null ? null : raw;
  }

  const RuntimeParams = {
    keys: PARAM_KEYS,
    get ready() {
      return loaded;
    },
    get error() {
      return loadError;
    },
    raw: valueOf,
    bool(key, fallback = true) {
      const raw = valueOf(key);
      if (raw == null) return fallback;
      const text = String(raw).trim().toLowerCase();
      if (["1", "true", "yes", "y", "on"].includes(text)) return true;
      if (["0", "false", "no", "n", "off"].includes(text)) return false;
      return fallback;
    },
    number(key, fallback = 0) {
      const raw = valueOf(key);
      const parsed = raw == null ? NaN : Number(String(raw).trim());
      return Number.isFinite(parsed) ? parsed : fallback;
    },
    label(key) {
      const row = rows.get(key);
      return row && row.config_name ? row.config_name : "";
    },
    reload: null // 赋值见下方 loadParams
  };
  window.XinlanRuntimeParams = RuntimeParams;

  async function loadParams() {
    try {
      const data = await api("/system/param/list?page_no=1&page_size=100");
      const items = (data && data.items) || [];
      rows.clear();
      items.forEach((item) => {
        if (item && item.config_key) rows.set(item.config_key, item);
      });
      loaded = true;
      loadError = "";
    } catch (error) {
      loadError = error.message || String(error);
      loaded = false;
    }
    return { loaded, loadError };
  }
  RuntimeParams.reload = loadParams;

  async function saveParam(key, value) {
    const row = rows.get(key);
    const text = String(value);
    if (row && row.id) {
      await api(`/system/param/update/${row.id}`, {
        method: "PUT",
        body: JSON.stringify({
          config_name: row.config_name || key,
          config_key: key,
          config_value: text,
          config_type: !!row.config_type,
          status: row.status || "0",
          description: row.description || null
        })
      });
      row.config_value = text;
    } else {
      await api("/system/param/create", {
        method: "POST",
        body: JSON.stringify({
          config_name: RuntimeParams.label(key) || key,
          config_key: key,
          config_value: text,
          config_type: false,
          status: "0",
          description: "由系统设置页写入"
        })
      });
      await loadParams();
    }
  }

  /* ===================== 设置页控件绑定 ===================== */

  let toastTimer = null;

  function toast(root, text, isError) {
    let node = root.getElementById("paramToast");
    if (!node) {
      node = document.createElement("div");
      node.id = "paramToast";
      root.appendChild(node);
    }
    node.textContent = text;
    node.className = `ops-toast show${isError ? " error" : ""}`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      node.className = "ops-toast";
    }, 2600);
  }

  function setSwitch(el, on) {
    el.classList.toggle("on", !!on);
    const label = el.parentElement && el.parentElement.querySelector(".switch-label");
    if (label) label.textContent = on ? "启用" : "停用";
  }

  function reflectValues(root) {
    root.querySelectorAll("[data-param]").forEach((el) => {
      const key = el.dataset.param;
      if (el.classList.contains("param-switch")) {
        setSwitch(el, RuntimeParams.bool(key));
      } else if (el.matches("input,select,textarea")) {
        el.value = valueOf(key) ?? "";
        el.disabled = false;
        el.title = loaded ? "" : "参数未加载：" + loadError;
      }
    });
    renderSummaries(root);
  }

  function bindControls(root) {
    root.querySelectorAll("[data-param]").forEach((el) => {
      if (el.__paramBound) return;
      el.__paramBound = true;

      if (el.classList.contains("param-switch")) {
        el.addEventListener("click", async () => {
          const key = el.dataset.param;
          const next = !el.classList.contains("on");
          try {
            await saveParam(key, next ? "true" : "false");
            setSwitch(el, next);
            toast(root, `${RuntimeParams.label(key) || key} 已${next ? "启用" : "停用"}，即时生效`);
            window.dispatchEvent(new CustomEvent("xinlan:params-changed", { detail: { key } }));
          } catch (error) {
            toast(root, `保存失败：${error.message}`, true);
          }
        });
        return;
      }

      if (el.matches("input,select,textarea")) {
        el.addEventListener("change", async () => {
          const key = el.dataset.param;
          try {
            await saveParam(key, el.value);
            toast(root, `${RuntimeParams.label(key) || key} 已保存为 ${el.value}`);
            window.dispatchEvent(new CustomEvent("xinlan:params-changed", { detail: { key } }));
          } catch (error) {
            toast(root, `保存失败：${error.message}`, true);
            el.value = valueOf(key) ?? "";
          }
        });
      }
    });
  }

  /* ===================== 面板事实：锁定政策、被锁账号、通知渠道 ===================== */

  function esc(text) {
    return String(text ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  }

  function codeText(code) {
    const hit = NOTICE_CHANNELS.find((item) => item.code === code);
    return hit ? hit.label : code;
  }

  function renderSummaries(root) {
    renderLoginLock(root);
    renderNoticeChannels(root);
  }

  // 说明文案按库里的真实参数拼，避免页面上写着 5 次/30 分钟而库里已是别的值
  function renderLoginLock(root) {
    const help = root.getElementById("loginLockHelp");
    if (help) {
      const maxFail = Math.max(1, Math.round(RuntimeParams.number(PARAM_KEYS.loginMaxFail, 5)));
      const minutes = Math.max(1, Math.round(RuntimeParams.number(PARAM_KEYS.loginLockMinutes, 30)));
      help.textContent = `连续失败 ${maxFail} 次后临时锁定账号 ${minutes} 分钟。`;
    }
    renderLockedAccounts(root);
  }

  async function renderLockedAccounts(root) {
    const box = root.getElementById("loginLockBox");
    if (!box) return;
    try {
      const data = await api("/system/auth/login-security");
      const accounts = data.locked_accounts || [];
      const parts = [];
      if (!data.redis_available) {
        parts.push('<div class="setting-help" style="color:#e6a23c">Redis 未启用：失败次数无法跨进程保存，锁定实际不生效。</div>');
      }
      if (accounts.length) {
        parts.push(
          `<div class="setting-row"><div><div class="setting-name">当前被锁账号 ${accounts.length} 个</div>` +
            `<div class="setting-help">${accounts.map((item) => `${esc(item.username)}（剩 ${Math.ceil(item.remain_seconds / 60)} 分钟）`).join("、")}</div></div>` +
            `<div class="control">${accounts.map((item) => `<button class="btn small" data-unlock="${esc(item.username)}">解除</button>`).join("")}</div></div>`
        );
      }
      box.innerHTML = parts.join("");
      box.querySelectorAll("[data-unlock]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const username = btn.dataset.unlock;
          btn.disabled = true;
          try {
            const result = await api(`/system/auth/login-security/lock/${encodeURIComponent(username)}`, { method: "DELETE" });
            toast(root, result.released ? `已解除 ${username} 的锁定` : `${username} 当前没有锁定`, !result.released);
            renderLockedAccounts(root);
          } catch (error) {
            toast(root, `解锁失败：${error.message}`, true);
            btn.disabled = false;
          }
        });
      });
    } catch (error) {
      box.innerHTML = `<div class="setting-help" style="color:#f56c6c">登录锁定状态读取失败：${esc(error.message)}</div>`;
    }
  }

  function renderNoticeChannels(root) {
    const group = root.getElementById("noticeChannelGroup");
    const note = root.getElementById("noticeChannelNote");
    if (!group) return;
    const selected = new Set(
      String(valueOf(PARAM_KEYS.noticeChannels) ?? "")
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean)
    );
    group.querySelectorAll("[data-notice-channel]").forEach((input) => {
      input.checked = selected.has(input.dataset.noticeChannel);
      input.disabled = !loaded;
      if (input.__channelBound) return;
      input.__channelBound = true;
      input.addEventListener("change", async () => {
        const next = [...group.querySelectorAll("[data-notice-channel]")]
          .filter((el) => el.checked)
          .map((el) => el.dataset.noticeChannel);
        try {
          await saveParam(PARAM_KEYS.noticeChannels, next.join(",") || "inapp");
          toast(root, `通知渠道已保存：${next.map(codeText).join("、") || "无"}`);
          window.dispatchEvent(new CustomEvent("xinlan:params-changed", { detail: { key: PARAM_KEYS.noticeChannels } }));
        } catch (error) {
          toast(root, `保存失败：${error.message}`, true);
          renderNoticeChannels(root);
        }
      });
    });
    if (note) {
      note.textContent = loaded
        ? "站内消息：消息中心按登录账号读取已启用公告，已读状态存库、换设备一致。企业微信 / 邮件：后端暂无投递实现，勾选只保存偏好，不会外发。"
        : `参数读取失败：${loadError || "未加载"}，渠道显示的是默认值。`;
    }
  }

  /* ===================== 启动与重挂载 ===================== */

  function settingsRoot() {
    const host = window.XinlanModuleRegistry?.getHost?.("system-settings");
    return host && host.shadowRoot ? host.shadowRoot : null;
  }

  async function init() {
    const root = settingsRoot();
    if (!root) return;
    bindControls(root);
    await loadParams();
    reflectValues(root);
  }

  window.XinlanSettingsReal = {
    refresh: async () => {
      await loadParams();
      const root = settingsRoot();
      if (root) reflectValues(root);
      return { loaded, loadError };
    },
    keys: PARAM_KEYS
  };

  window.addEventListener("xinlan:module-changed", (event) => {
    if (event.detail && event.detail.name !== "system-settings") return;
    setTimeout(init, 0);
  });

  document.addEventListener("DOMContentLoaded", () => setTimeout(init, 0));
  if (document.readyState !== "loading") setTimeout(init, 0);
})();
