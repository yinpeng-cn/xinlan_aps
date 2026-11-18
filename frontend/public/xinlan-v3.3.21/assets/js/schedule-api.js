(function () {
  "use strict";

  // The original page remains visually intact. This adapter makes persisted
  // backend schedule state authoritative for the important actions.
  const statusId = "scheduleBackendStatus";
  let latestOverview = null;
  let latestOverviewBatchCount = null;
  let backendTasks = [];
  let latestWorkshopTasks = [];
  let overviewRequest = null;
  let overviewRequestScope = "";
  let latestOverviewAt = 0;
  let overviewGeneration = 0;
  const OVERVIEW_CACHE_TTL = 60_000;
  const loadedOverviewScopes = new Set();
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
    // 总览同步成功属于页面初始化过程，不在标题栏重复显示接口统计文本；
    // 失败提示和用户主动执行排产后的结果仍然保留。
    const isOverviewSyncMessage = !failed && /^排产数据已同步：/.test(String(text || ""));
    node.hidden = isOverviewSyncMessage;
    if (isOverviewSyncMessage) {
      node.textContent = "";
      return;
    }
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

  function overviewPlans(overview) {
    const plans = Array.isArray(overview?.plans) ? overview.plans : [];
    if (plans.length) return plans;
    return overview?.current_plan ? [overview.current_plan] : [];
  }

  // 总览展示的是"全部已建链方案"的汇总，车间任务必须按同一批方案取，
  // 否则会出现总览 8 个批次、车间页只有 1 个方案任务的对不上的情况。
  function visiblePlanIds(overview = latestOverview) {
    const ids = Array.isArray(overview?.plan_ids)
      ? overview.plan_ids
      : overviewPlans(overview).map((plan) => plan?.id);
    return [...new Set(ids.map(Number).filter((id) => Number.isInteger(id) && id > 0))];
  }

  function applyBackendOverview(overview) {
    backendTasks = Array.isArray(overview?.tasks)
      ? overview.tasks
      : overviewPlans(overview).flatMap((plan) => plan?.tasks || []);
    // 页面任务不能按数组顺序覆盖原型对象；真实任务由车间接口补齐后再统一映射。
    // 左侧“联动排产总览”按生产批次统计，不按染色/织造工序任务数统计。
    const batchIds = new Set();
    backendTasks.forEach((task) => {
      if (task?.batch_id != null) batchIds.add(String(task.batch_id));
      for (const id of task?.batch_ids || []) {
        if (id != null) batchIds.add(String(id));
      }
    });
    latestOverviewBatchCount = batchIds.size;
    const node = document.getElementById("overviewTabCount");
    if (node) node.textContent = String(latestOverviewBatchCount);
  }

  function queryString(params = {}) {
    const query = new URLSearchParams(
      Object.entries(params).filter(([, value]) => value != null && value !== ""),
    );
    return query.size ? `?${query}` : "";
  }

  async function request(path, options = {}) {
    const requestOptions = { ...options };
    // 总览/就绪性是实时资源口径，避免浏览器或反向代理复用旧的钢筘时窗结果。
    requestOptions.cache = requestOptions.cache || "no-store";
    if (!requestOptions.signal && (!requestOptions.method || requestOptions.method.toUpperCase() === "GET")) {
      requestOptions.signal = AbortSignal.timeout(30_000);
    }
    const response = await fetch(`/api/v1${path}`, {
      ...requestOptions,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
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

  async function syncOverview(force = false, options = {}) {
    const requestedWorkshop = ["织造", "染色"].includes(options?.workshop) ? options.workshop : "";
    const summaryOnly = options.summaryOnly === true;
    const scope = summaryOnly ? "summary" : requestedWorkshop;
    if (overviewRequest) {
      if (!force && (summaryOnly || overviewRequestScope === scope)) return overviewRequest;
      await overviewRequest;
      return syncOverview(force, options);
    }
    const fresh = !force && latestOverview && Date.now() - latestOverviewAt < OVERVIEW_CACHE_TTL;
    if (fresh && (summaryOnly || loadedOverviewScopes.has(requestedWorkshop)
      || (requestedWorkshop === "织造" && loadedOverviewScopes.has("")))) return latestOverview;
    overviewRequestScope = scope;
    overviewRequest = (async () => {
      try {
      let overview = latestOverview;
      if (!fresh) {
        loadedOverviewScopes.clear();
        overviewGeneration++;
      }
      overview = await (fresh ? overview : request("/xinlan/schedules/overview"));
      if (!fresh) {
        latestOverview = overview;
        latestOverviewAt = Date.now();
        applyBackendOverview(latestOverview);
      }
      if (summaryOnly) return latestOverview;
      // 染色详情可以补读现有快照。新快照必须同时包含两车间的任务，
      // 否则织造状态和合缸链路会丢失染色前置工序。
      const dyeDetailOnly = fresh && requestedWorkshop === "染色" && loadedOverviewScopes.has("");
      const workshops = dyeDetailOnly ? ["染色"] : ["织造", "染色"];
      if (!dyeDetailOnly) loadedOverviewScopes.add("");
      if (requestedWorkshop === "染色") loadedOverviewScopes.add("染色");
      const current = latestOverview?.current_plan;
      const planIds = visiblePlanIds(latestOverview);
      const taskTotal = Array.isArray(latestOverview?.tasks)
        ? latestOverview.tasks.length
        : current?.tasks?.length || 0;
      const unconfirmedPlans = overviewPlans(latestOverview).filter((plan) => plan?.status !== "CONFIRMED").length;
      showStatus(
        planIds.length
          ? `排产数据已同步：${planIds.length} 个已建链方案，共 ${taskTotal} 个任务${
              unconfirmedPlans > 0 ? `（其中 ${unconfirmedPlans} 个方案正式排产未通过）` : ""
            }`
          : "排产数据已同步：当前没有已确认建链的排产方案",
      );
      window.dispatchEvent(
        new CustomEvent("xinlan:schedule-backend-loaded", {
          detail: { ...latestOverview, __overviewGeneration: overviewGeneration,
            __requestedWorkshops: workshops },
        }),
      );
      // 当前没有已建链方案时不会产生 readiness 请求，必须在开始本轮同步后
      // 显式通知页面本轮校验已完成，否则空总览会永久停留在“正在同步”。
      if (!planIds.length) {
        window.dispatchEvent(new CustomEvent("xinlan:readiness-loaded", {
          detail: { failedPlanIds: [], failureDetails: [] },
        }));
      }
      // 两车间任务回传后才允许下一次菜单请求开始。否则染色摘要可以被误当作
      // 随后的染色详情请求已完成，提前解除本轮就绪性闸门。
      await Promise.all(workshops.map((workshop) => syncWorkshop(workshop, planIds, {
        includeResources: workshop === "染色" && requestedWorkshop === "染色" ? true : "dye_summary",
      })));
      return latestOverview;
      } catch (error) {
        if (summaryOnly) return null;
        latestOverview = null;
        latestOverviewBatchCount = null;
        loadedOverviewScopes.clear();
        showStatus(`排产数据加载失败：${error.message}`, true);
        // 请求失败时通知页面清空已映射任务，避免继续显示初始化的原型排产数据。
        window.dispatchEvent(new CustomEvent("xinlan:schedule-backend-loaded", {
          detail: { __requestError: error.message || "排产总览接口异常" },
        }));
        return null;
      } finally {
        window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready", { detail: { source: "schedule" } }));
        overviewRequest = null;
      }
    })();
    return overviewRequest;
  }

  async function syncWorkshop(workshop, planIds = visiblePlanIds(), options = {}) {
    if (!workshop) return [];
    const ids = (Array.isArray(planIds) ? planIds : [planIds])
      .map(Number)
      .filter((id) => Number.isInteger(id) && id > 0);
    // 没有方案就绝不带全库条件查询，否则历史残留方案会重新污染页面。
    if (!ids.length) {
      latestWorkshopTasks = [];
      window.dispatchEvent(new CustomEvent("xinlan:schedule-workshop-loaded", {
        detail: { workshop, plan_ids: [], plan_no: "", plan_count: 0, tasks: [] },
      }));
      return latestWorkshopTasks;
    }
    const current = latestOverview?.current_plan;
    const planNo = ids.length > 1 ? `${ids.length} 个已建链方案汇总` : current?.plan_no || "";
    // 同一车间切换方案集合后，旧请求不能复用，否则页面会显示上一个方案的任务。
    const generation = overviewGeneration;
    const include = workshop === "织造" && options.includeResources ? "dye_summary" : options.includeResources;
    const scope = `${ids.join(",")}:${workshop}:${generation}`;
    const requestKey = `${scope}:${include || ""}`;
    if (workshopRequests.has(requestKey)) return workshopRequests.get(requestKey);
    if (include === "dye_summary" && workshopRequests.has(`${scope}:true`)) {
      return workshopRequests.get(`${scope}:true`);
    }
    if (include === true && workshopRequests.has(`${scope}:dye_summary`)) {
      await workshopRequests.get(`${scope}:dye_summary`);
      if (generation !== overviewGeneration) return [];
      return syncWorkshop(workshop, ids, options);
    }
    const requestPromise = (async () => {
      try {
      // 染色详情页的纱线、织轴和下游关系必须来自后端，不能继续使用原型计算值。
      // 资源详情随任务列表一次取回，不再逐任务发请求，避免任务数增长后
      // 请求数线性膨胀、连接池排队。织造页也带同一参数，只为取回批次物料齐套率
      // （后端只回标量，不会把染色的资源负载挂到织造行上）。
      const params = { workshop, plan_ids: ids.join(",") };
      if (include === "dye_summary") params.include = "dye_summary";
      else if (include) params.include = "dye_resources";
      const tasks = await request("/xinlan/schedules/tasks" + queryString(params));
      if (generation !== overviewGeneration) return [];
      latestWorkshopTasks = tasks;
      window.dispatchEvent(new CustomEvent("xinlan:schedule-workshop-loaded", {
        detail: { workshop, plan_ids: ids, plan_no: planNo, plan_count: ids.length, tasks: latestWorkshopTasks },
      }));
      return latestWorkshopTasks;
      } catch (error) {
        if (generation !== overviewGeneration) return [];
        loadedOverviewScopes.delete("");
        loadedOverviewScopes.delete(workshop);
        showStatus(`${workshop}车间排产数据加载失败：${error.message}`, true);
        // 失败也要发送空结果，让当前车间移除旧的数据库任务和原型任务。
        window.dispatchEvent(new CustomEvent("xinlan:schedule-workshop-loaded", {
          detail: { workshop, plan_ids: ids, plan_no: planNo, plan_count: ids.length, tasks: [], error: error.message },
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
    // 联动总览按任务携带的方案号读取权威齐套结论。该接口原先只在
    // window.XinlanBackend.schedule 上被消费，但当前页面实际使用的是
    // XinlanScheduleApi，缺少这里的导出会让总览永远进入“未注册 readiness”。
    readiness: (planId) => request(`/xinlan/readiness/plans/${Number(planId)}`),
    mesDispatchHistory: (page = 1, pageSize = 20) => request(`/xinlan/schedules/mes-dispatches?page=${page}&page_size=${pageSize}`),
    mesDispatchDetail: (dispatchNo) => request(`/xinlan/schedules/mes-dispatches/${encodeURIComponent(dispatchNo)}`),
    mesPreparationStatus: (batchNos) => request("/xinlan/schedules/mes-preparation-status", {method:"POST",body:JSON.stringify({batch_nos:batchNos})}),
    retryMesCsv: (dispatchNo) => request("/xinlan/schedules/mes-dispatches/"+encodeURIComponent(dispatchNo)+"/retry",{method:"POST"}),

    exportMesCsv: (batchNos, preview = false) => request("/xinlan/schedules/mes-export?preview=" + preview, {
      method: "POST", body: JSON.stringify({batch_nos: batchNos})
    }),
    dispatchResourceReceipts: (batchNos) => request("/xinlan/schedules/dispatch-resource-receipts", {
      method: "POST", body: JSON.stringify({ batch_nos: batchNos }),
    }),
    sendMes: (batchNos) => request("/xinlan/schedules/mes-send", {
      method: "POST", body: JSON.stringify({ batch_nos: batchNos }),
    }),
    sync: syncOverview,
    overview: () => latestOverview,
    overviewBatchCount: () => latestOverviewBatchCount,
    // 其他页面（设备负荷等）必须和总览用同一批方案，避免各页口径不一致。
    planIds: () => visiblePlanIds(),
    workshopTasks: () => latestWorkshopTasks,
    syncWorkshop,
    // 原型先展示本地试算，再把同一次操作保存为可刷新读取的后端试排方案。
    generate: (productionOrderNos = [], planName = "试排方案", batchIds = []) =>
      request("/xinlan/schedules/generate", {
        method: "POST",
        body: JSON.stringify({
          plan_name: planName,
          production_order_nos: Array.isArray(productionOrderNos) ? productionOrderNos : [],
          batch_ids: Array.isArray(batchIds) ? batchIds : [],
        }),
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
    // 车间主数据清单：负荷页要用它补出没有设备的车间，不能只按有任务的设备反推车间。
    workshops: () => request("/xinlan/workshops"),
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
    adjustMany: (items, reason) => request("/xinlan/schedules/tasks/adjust-batch", {
      method: "POST", body: JSON.stringify({items, reason}),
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
    unlockRequests: () => request("/xinlan/schedules/unlock-requests"),
    requestUnlock: (taskIds,reason) => request("/xinlan/schedules/unlock-requests",{method:"POST",body:JSON.stringify({task_ids:taskIds,reason})}),
    decideUnlock: (no,approve) => request("/xinlan/schedules/unlock-requests/"+encodeURIComponent(no)+"/decision?approve="+approve,{method:"POST"}),
    unlockMany: (taskIds, reason = "") =>
      request("/xinlan/schedules/tasks/unlock-batch", {
        method: "POST",
        body: JSON.stringify({ task_ids: taskIds, reason }),
      }),
  };

  function selectedBackendTaskIds() {
    const selected = new Set(window.XinlanDebug?.selectedTaskIds?.() || []);
    return localPlans()
      .filter((plan) => selected.has(plan.id) && Number.isInteger(plan.backendTaskId))
      .map((plan) => plan.backendTaskId);
  }

  // 页面勾选的排产行各自属于某个后端方案；多方案汇总视图里的单方案操作
  // （如正式排产确认）必须按勾选行所属方案执行，不能固定打在某个方案上。
  function selectedBackendPlanIds() {
    const selected = new Set(window.XinlanDebug?.selectedTaskIds?.() || []);
    return [
      ...new Set(
        localPlans()
          .filter((plan) => selected.has(plan.id) && Number.isInteger(plan.backendPlanId))
          .map((plan) => plan.backendPlanId),
      ),
    ];
  }

  async function runAction(key, action, successText) {
    if (inFlightActions.has(key)) return;
    inFlightActions.add(key);
    try {
      const result = await action();
      // 动作可以返回更具体的文案（例如逐单确认后的成功/失败明细）。
      showStatus(typeof result === "string" ? result : successText);
      // 排产、锁定、解锁等动作已经改变数据库事实，动作完成后必须绕过页面缓存。
      await syncOverview(true);
    } catch (error) {
      showStatus(`排产操作失败：${error.message}`, true);
    } finally {
      inFlightActions.delete(key);
    }
  }

  function bindBackendActions() {
    if (actionBound) return;
    actionBound = true;

    // 在原型处理完成后再同步后端，保留既有页面演示效果。
    document.addEventListener("click", (event) => {
      const target = event.target.closest?.("#apsGenerateTrialBtn, #apsConfirmTrialBtn, #lockBtn, #unlockBtn, [data-confirm-current-trial]");
      if (!target) return;
      window.setTimeout(() => {
        if (target.matches("#apsGenerateTrialBtn")) {
          runAction(
            "generate",
            async () => {
              const plan = await window.XinlanScheduleApi.generate("页面执行排产计算");
              showStatus(`后端已生成试排方案：${plan.plan_no}，${plan.tasks?.length || 0} 个任务`);
            },
            "试排方案已生成并同步",
          );
          return;
        }
        // 总览的"正式排产"（#apsConfirmTrialBtn 与结果弹窗内的确认）由页面自己的
        // 联合排产流程负责生成与确认。桥接层再确认一次会带上用户没有勾选的历史
        // TRIAL 方案，并对同一方案重复确认报"不能重复确认"，所以这里不再介入。
        if (target.matches("#apsConfirmTrialBtn, [data-confirm-current-trial]")) return;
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

    // 甘特图由页面等待事务接口成功后提交草稿，禁止事件监听器再次逐项保存。

  }

  document.getElementById("syncBtn")?.addEventListener("click", () => {
    // “同步”必须重新读取总览、车间任务和就绪性，不得命中页面内存中的旧结论。
    syncOverview(true);
  });
  bindBackendActions();
  window.addEventListener("xinlan:readiness-loaded", (event) => {
    if (event.detail?.failedPlanIds?.length || event.detail?.failureDetails?.length) loadedOverviewScopes.clear();
  });
  window.addEventListener("xinlan:module-changed", (event) => {
    if (event.detail?.name !== "plan") return;
    // 从首页首次进入时，原型内部 mode 已是 overview，le() 会直接返回。
    // 外部模块入口必须启动查询；随后同一次点击触发的 le() 由在途请求去重。
    const mode = event.detail.mode || document.body.dataset.planMode || "overview";
    if (mode === "pending") {
      void syncOverview(false, { summaryOnly: true });
      return;
    }
    const workshop = mode === "weaving" ? "织造" : mode === "dye" ? "染色" : "";
    void syncOverview(false, workshop ? { workshop } : {});
  });
  // The workshop submenu is handled inside the prototype, so it emits its
  // own event instead of relying on the outer module navigation mode.
  window.addEventListener("xinlan:schedule-workshop-requested", (event) => {
    // 车间菜单切换由 plan-schedule.js 触发一次强制同步。
  });
  // 计划页初始化会按当前模式主动同步。这里不再在所有模块启动后盲目
  // 拉取总览和两个车间的任务，避免用户尚未进入排产页面时就占用网络、
  // 连接池和浏览器主线程。
})();
