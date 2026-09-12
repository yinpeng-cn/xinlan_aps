(function () {
  "use strict";

  // The original page remains visually intact. This adapter makes persisted
  // backend schedule state authoritative for the important actions.
  const statusId = "scheduleBackendStatus";
  let latestOverview = null;
  let backendTasks = [];
  let latestWorkshopTasks = [];
  let overviewRequest = null;
  let latestOverviewAt = 0;
  const workshopRequests = new Map();
  let actionBound = false;
  const inFlightActions = new Set();

  function accessToken() {
    for (const storage of [window.localStorage, window.sessionStorage]) {
      const raw = storage.getItem("access_token");
      if (!raw) continue;
      try {
        const parsed = JSON.parse(raw);
        if (typeof parsed === "string") return parsed;
        if (parsed?.access_token) return parsed.access_token;
      } catch (_) {
        return raw;
      }
    }
    return "";
  }

  function statusNode() {
    const summary = document.getElementById("linkageResultSummary");
    if (!summary) return null;
    let node = document.getElementById(statusId);
    if (!node) {
      node = document.createElement("span");
      node.id = statusId;
      node.setAttribute("aria-live", "polite");
      node.style.cssText = "margin-left:12px;color:#606266;font-size:12px";
      summary.appendChild(node);
    }
    return node;
  }

  function showStatus(text, failed = false) {
    const node = statusNode();
    if (!node) return;
    node.textContent = text;
    node.style.color = failed ? "#f56c6c" : "#606266";
  }

  function localPlans() {
    return Array.isArray(window.XinlanDebug?.plans) ? window.XinlanDebug.plans : [];
  }

  function refreshPage() {
    window.XinlanDebug?.refresh?.();
    window.dispatchEvent(new CustomEvent("xinlan:schedule-backend-applied", {
      detail: latestOverview,
    }));
  }

  function applyBackendOverview(overview) {
    backendTasks = overview?.current_plan?.tasks || [];
    // 页面任务不能按数组顺序覆盖原型对象；真实任务由车间接口补齐后再统一映射。
    // 左侧“联动排产总览”按生产批次统计，不按染色/织造工序任务数统计。
    const batchCount = new Set(backendTasks.map((task) => task.batch_id).filter(Boolean)).size;
    const node = document.getElementById("overviewTabCount");
    if (node) node.textContent = String(batchCount);
  }

  function queryString(params = {}) {
    const query = new URLSearchParams(
      Object.entries(params).filter(([, value]) => value != null && value !== ""),
    );
    return query.size ? `?${query}` : "";
  }

  async function request(path, options = {}) {
    const response = await fetch(`/api/v1${path}`, {
      ...options,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(accessToken() ? { Authorization: `Bearer ${accessToken()}` } : {}),
        ...(options.headers || {}),
      },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(body.detail || body.msg || `请求失败（${response.status}）`);
    }
    return body.data;
  }

  async function syncOverview(force = false) {
    if (!force && !overviewRequest && latestOverview && Date.now() - latestOverviewAt < 1500) return latestOverview;
    if (overviewRequest) return overviewRequest;
    overviewRequest = (async () => {
      try {
       latestOverview = await request("/xinlan/schedules/overview");
       latestOverviewAt = Date.now();
      applyBackendOverview(latestOverview);
      const current = latestOverview?.current_plan;
      showStatus(
        current
          ? `后端已连接：${current.plan_no}，${current.tasks?.length || 0} 个任务`
          : "后端已连接：当前没有已持久化排产方案",
      );
      window.dispatchEvent(
        new CustomEvent("xinlan:schedule-backend-loaded", {
          detail: latestOverview,
        }),
      );
      // 总览和两个车间页都必须使用同一方案的数据库任务，不能混入其他方案。
      const planId = current?.id;
      await Promise.all([syncWorkshop("织造", planId), syncWorkshop("染色", planId)]);
      return latestOverview;
      } catch (error) {
        showStatus(`后端排产数据加载失败：${error.message}`, true);
        // 请求失败时通知页面清空已映射任务，避免继续显示初始化的原型排产数据。
        window.dispatchEvent(new CustomEvent("xinlan:schedule-backend-loaded", {
          detail: null,
        }));
        return null;
      } finally {
        window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready", { detail: { source: "schedule" } }));
        overviewRequest = null;
      }
    })();
    return overviewRequest;
  }

  async function syncWorkshop(workshop, planId = latestOverview?.current_plan?.id) {
    if (!workshop) return [];
    // 同一车间切换方案后，旧请求不能复用，否则页面会显示上一个方案的任务。
    const requestKey = `${planId || "current"}:${workshop}`;
    if (workshopRequests.has(requestKey)) return workshopRequests.get(requestKey);
    const requestPromise = (async () => {
      try {
      latestWorkshopTasks = await request("/xinlan/schedules/tasks" + queryString({ workshop, plan_id: planId }));
      if (workshop === "染色" && latestWorkshopTasks.length) {
        // 染色详情页的纱线、织轴和下游关系必须来自后端，不能继续使用原型计算值。
        latestWorkshopTasks = await Promise.all(
          latestWorkshopTasks.map(async (task) => {
            try {
              const dyeResources = await request(`/xinlan/schedules/tasks/${task.id}/dye-resources`);
              return { ...task, dye_resources: dyeResources };
            } catch (error) {
              return {
                ...task,
                dye_resources_error: error.message || "染色资源详情加载失败",
              };
            }
          }),
        );
      }
      window.dispatchEvent(new CustomEvent("xinlan:schedule-workshop-loaded", {
        detail: { workshop, plan_id: planId, plan_no: latestOverview?.current_plan?.plan_no, tasks: latestWorkshopTasks },
      }));
      return latestWorkshopTasks;
      } catch (error) {
        showStatus(`${workshop}车间排产数据加载失败：${error.message}`, true);
        // 失败也要发送空结果，让当前车间移除旧的数据库任务和原型任务。
        window.dispatchEvent(new CustomEvent("xinlan:schedule-workshop-loaded", {
          detail: { workshop, plan_id: planId, plan_no: latestOverview?.current_plan?.plan_no, tasks: [] },
        }));
        return [];
      } finally {
        workshopRequests.delete(requestKey);
      }
    })();
    workshopRequests.set(requestKey, requestPromise);
    return requestPromise;
  }

  window.XinlanScheduleApi = {
    sync: syncOverview,
    overview: () => latestOverview,
    workshopTasks: () => latestWorkshopTasks,
    syncWorkshop,
    // 原型先展示本地试算，再把同一次操作保存为可刷新读取的后端试排方案。
    generate: (planName = "开发环境试排方案") =>
      request("/xinlan/schedules/generate", {
        method: "POST",
        body: JSON.stringify({ plan_name: planName }),
      }),
    // 插单只做后端试算，不会创建方案、任务或资源锁定记录。
    analyzeInsert: (data) =>
      request("/xinlan/schedules/insert-analysis", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    // 设备负荷由后端按任务、锁定占用和停机日历实时计算。
    machineLoad: (params = {}) => {
      return request(`/xinlan/schedules/machine-load${queryString(params)}`);
    },
    // 车间页独立读取真实任务，不能再沿用总览接口的任务顺序桥接。
    tasks: (params = {}) => request(`/xinlan/schedules/tasks${queryString(params)}`),
    dyeResources: (taskId) => request(`/xinlan/schedules/tasks/${taskId}/dye-resources`),
    confirm: (planId, reason = "") =>
      request(`/xinlan/schedules/plans/${planId}/confirm`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    adjust: (taskId, data) =>
      request(`/xinlan/schedules/tasks/${taskId}`, {
        method: "PUT",
        body: JSON.stringify(data),
      }),
    lock: (taskId, reason = "") =>
      request(`/xinlan/schedules/tasks/${taskId}/lock`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    unlock: (taskId, reason = "") =>
      request(`/xinlan/schedules/tasks/${taskId}/unlock`, {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
  };

  function selectedBackendTaskIds() {
    const selected = new Set(window.XinlanDebug?.selectedTaskIds?.() || []);
    return localPlans()
      .filter((plan) => selected.has(plan.id) && Number.isInteger(plan.backendTaskId))
      .map((plan) => plan.backendTaskId);
  }

  async function runAction(key, action, successText) {
    if (inFlightActions.has(key)) return;
    inFlightActions.add(key);
    try {
      await action();
      showStatus(successText);
      await syncOverview();
    } catch (error) {
      showStatus(`后端排产操作失败：${error.message}`, true);
    } finally {
      inFlightActions.delete(key);
    }
  }

  function bindBackendActions() {
    if (actionBound) return;
    actionBound = true;

    // 在原型处理完成后再同步后端，保留既有页面演示效果。
    document.addEventListener("click", (event) => {
      const target = event.target.closest?.("#autoScheduleBtn, #apsGenerateTrialBtn, #apsConfirmTrialBtn, #lockBtn, #unlockBtn, [data-confirm-current-trial]");
      if (!target) return;
      window.setTimeout(() => {
        if (target.matches("#autoScheduleBtn, #apsGenerateTrialBtn")) {
          runAction(
            "generate",
            async () => {
              const plan = await window.XinlanScheduleApi.generate("页面执行排产计算");
              showStatus(`后端已生成试排方案：${plan.plan_no}，${plan.tasks?.length || 0} 个任务`);
            },
            "后端试排方案已生成并同步",
          );
          return;
        }
        const planId = latestOverview?.current_plan?.id;
        if (target.matches("#apsConfirmTrialBtn, [data-confirm-current-trial]")) {
          if (planId) runAction(`confirm:${planId}`, () => window.XinlanScheduleApi.confirm(planId, "页面正式排产确认"), "后端已确认排产方案");
          return;
        }
        const taskIds = selectedBackendTaskIds();
        if (!taskIds.length) {
          showStatus("当前选中的页面任务没有对应后端任务，请先同步排产数据", true);
          return;
        }
        const action = target.id === "lockBtn" ? "lock" : "unlock";
        runAction(`${action}:${taskIds.join(",")}`, async () => {
          for (const taskId of taskIds) {
            await window.XinlanScheduleApi[action](taskId, `页面${action === "lock" ? "锁定" : "解锁"}排产任务`);
          }
        }, `后端已${action === "lock" ? "锁定" : "解锁"} ${taskIds.length} 个排产任务`);
      }, 0);
    }, false);

    window.addEventListener("xinlan:gantt-adjusted", (event) => {
      const ids = new Set(event.detail?.taskIds || []);
      const changed = localPlans().filter((plan) => ids.has(plan.id) && Number.isInteger(plan.backendTaskId));
      for (const plan of changed) {
        const data = { reason: "甘特图人工调整后同步" };
        if (plan.ganttStartAt) {
          const start = new Date(String(plan.ganttStartAt).replaceAll("/", "-"));
          const hours = Math.max(0.5, Number(plan.ganttDurationHours) || 1);
          if (!Number.isNaN(start.getTime())) {
            data.start_at = start.toISOString();
            data.end_at = new Date(start.getTime() + hours * 3600000).toISOString();
          }
        }
        runAction(`adjust:${plan.backendTaskId}`, () => window.XinlanScheduleApi.adjust(plan.backendTaskId, data), "甘特图调整已同步后端");
      }
    });
  }

  document.getElementById("syncBtn")?.addEventListener("click", () => {
    syncOverview();
  });
  bindBackendActions();
  window.addEventListener("xinlan:module-changed", (event) => {
    if (event.detail?.name === "plan") {
      const mode = event.detail?.mode;
      if (mode === "weaving" || mode === "dye") {
        syncWorkshop(mode === "weaving" ? "织造" : "染色");
      } else {
        syncOverview();
      }
    }
  });
  // The workshop submenu is handled inside the prototype, so it emits its
  // own event instead of relying on the outer module navigation mode.
  window.addEventListener("xinlan:schedule-workshop-requested", (event) => {
    syncWorkshop(event.detail?.workshop);
  });
  window.setTimeout(syncOverview, 800);
})();
