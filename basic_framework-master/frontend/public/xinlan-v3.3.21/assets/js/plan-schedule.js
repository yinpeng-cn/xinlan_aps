!(async function () {
  const e = (e) => document.getElementById(e),
    t = 864e5,
    a = (() => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; })();
  let s = new Date(a),
    i = 14,
    n = "gantt",
    d = "overview",
    r = "linkage",
    c = "pending",
    overviewPendingStage = "all",
    overviewAdjustMode = !1,
    overviewManualOrder = [],
    overviewDraftOrder = [],
    overviewOrderDirty = !1,
    overviewOrderSaving = !1,
    overviewDraggedSchemeId = "",
    o = null,
    l = null;
  // 左侧菜单数字统一使用后端业务统计，避免把“订单数、链路数、任务数”混为一谈。
  let xinlanBackendOrderCount = null,
    xinlanBackendPendingOrderCount = null,
    xinlanBackendBatchCount = null;
  const xinlanBackendWorkshopTaskCounts = { weaving: null, dye: null };
  const u = Object.create(null);
  let p = "",
    v = "text",
    h = "",
    m = "",
    $ = "",
    f = !1,
    g = null,
    y = null;
  const OVERVIEW_VIRTUAL_ROW_HEIGHT = 164,
    OVERVIEW_VIRTUAL_OVERSCAN = 8;
  let overviewVirtualStart = 0,
    overviewVirtualEnd = 0,
    overviewVirtualRenderQueued = !1,
    overviewInlineAdjustSchemeId = "",
    overviewInlineAdjustBefore = null,
    overviewInlineAdjustDraft = null,
    overviewInlineAdjustSubmitting = !1,
    overviewOrderRecalculating = !1,
    overviewPager = null,
    overviewPagerFilterKey = "";
  let xinlanCandidateCache = new WeakMap();

  const xinlanFiniteNumber = (value, fallback = 0) => {
    const normalized = typeof value === "string" ? value.replaceAll(",", "").trim() : value;
    const parsed = Number(normalized);
    return Number.isFinite(parsed) ? parsed : fallback;
  };

  function xinlanInvalidateCandidateCache() {
    xinlanCandidateCache = new WeakMap();
  }

  function xinlanSyncOverviewAdjustUi() {
    const pane = e("linkageStagePane"),
      adjustButton = e("overviewOrderAdjustBtn"),
      cancelButton = e("overviewOrderCancelBtn"),
      state = e("overviewOrderAdjustState");
    pane?.classList.toggle("overview-adjust-mode", overviewAdjustMode);
    if (adjustButton) {
      adjustButton.textContent = overviewAdjustMode ? "保存顺序" : "开始调整";
      adjustButton.setAttribute("aria-pressed", String(overviewAdjustMode));
      adjustButton.disabled = overviewOrderSaving || (!overviewAdjustMode && c !== "pending");
      adjustButton.title = overviewAdjustMode
        ? "保存当前临时顺序并重新计算联动结果"
        : c === "pending"
          ? "进入未排订单顺序调整模式"
          : "已排链路只能进入染色或织造甘特图调整";
    }
    if (cancelButton) {
      cancelButton.classList.toggle("hidden", !overviewAdjustMode);
      cancelButton.disabled = overviewOrderSaving;
    }
    if (state) {
      state.textContent = overviewOrderSaving
        ? "正在重新计算联动结果"
        : overviewAdjustMode
          ? overviewOrderDirty
            ? "调整中：请保存顺序"
            : "调整中：拖动订单后保存"
          : "当前为浏览模式";
    }
  }

  function xinlanOverviewActiveOrder() {
    return overviewAdjustMode && overviewDraftOrder.length
      ? overviewDraftOrder
      : overviewManualOrder;
  }

  function xinlanOverviewOrderedSchemes(schemes) {
    const rows = Array.isArray(schemes) ? [...schemes] : [];
    const activeOrder = xinlanOverviewActiveOrder();
    if (!activeOrder.length) return rows;
    const rank = new Map(activeOrder.map((id, index) => [id, index]));
    return rows.sort((left, right) => {
      const leftRank = rank.get(left.id),
        rightRank = rank.get(right.id);
      if (leftRank == null && rightRank == null) return 0;
      if (leftRank == null) return 1;
      if (rightRank == null) return -1;
      return leftRank - rightRank;
    });
  }

  function xinlanClearOverviewDragState(list) {
    list?.querySelectorAll(".overview-dragging, .overview-drop-target, .overview-drop-after").forEach((row) => {
      row.classList.remove("overview-dragging", "overview-drop-target", "overview-drop-after");
    });
    overviewDraggedSchemeId = "";
  }

  function xinlanMoveOverviewScheme(sourceId, targetId, insertAfter) {
    if (!overviewAdjustMode || c !== "pending" || overviewOrderSaving) return false;
    const order = (overviewDraftOrder.length
      ? [...overviewDraftOrder]
      : xinlanOverviewOrderedSchemes(Gt()).map((scheme) => scheme.id)),
      sourceIndex = order.indexOf(sourceId);
    if (sourceIndex < 0 || sourceId === targetId) return false;
    order.splice(sourceIndex, 1);
    let targetIndex = order.indexOf(targetId);
    if (targetIndex < 0) return false;
    if (insertAfter) targetIndex += 1;
    order.splice(targetIndex, 0, sourceId);
    overviewDraftOrder = order;
    overviewOrderDirty = true;
    return true;
  }

  function xinlanBindOverviewOrderDrag(list) {
    if (!list || !overviewAdjustMode || c !== "pending" || overviewOrderSaving) return;
    list.querySelectorAll(".linkage-row[data-scheme-row]").forEach((row) => {
      row.draggable = true;
      row.addEventListener("dragstart", (event) => {
        if (
          !overviewAdjustMode ||
          c !== "pending" ||
          overviewOrderSaving ||
          event.target?.closest?.("button, input, select, textarea, a, [data-scheme-node], [data-scheme-yarn-warning]")
        ) {
          event.preventDefault();
          return;
        }
        overviewDraggedSchemeId = row.dataset.schemeRow || "";
        row.classList.add("overview-dragging");
        event.dataTransfer?.setData("text/plain", overviewDraggedSchemeId);
        if (event.dataTransfer) event.dataTransfer.effectAllowed = "move";
      });
      row.addEventListener("dragover", (event) => {
        if (!overviewAdjustMode || c !== "pending" || overviewOrderSaving || !overviewDraggedSchemeId || overviewDraggedSchemeId === row.dataset.schemeRow) return;
        event.preventDefault();
        const bounds = row.getBoundingClientRect(),
          insertAfter = event.clientY > bounds.top + bounds.height / 2;
        row.classList.add("overview-drop-target");
        row.classList.toggle("overview-drop-after", insertAfter);
        if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
      });
      row.addEventListener("dragleave", (event) => {
        if (!event.relatedTarget || !row.contains(event.relatedTarget)) {
          row.classList.remove("overview-drop-target", "overview-drop-after");
        }
      });
      row.addEventListener("drop", (event) => {
        event.preventDefault();
        const sourceId =
          overviewDraggedSchemeId ||
          (event.dataTransfer ? event.dataTransfer.getData("text/plain") : ""),
          targetId = row.dataset.schemeRow || "",
          bounds = row.getBoundingClientRect(),
          insertAfter = event.clientY > bounds.top + bounds.height / 2;
        const moved = xinlanMoveOverviewScheme(sourceId, targetId, insertAfter);
        xinlanClearOverviewDragState(list);
        if (!moved) return;
        ce();
        xinlanSyncOverviewAdjustUi();
      });
      row.addEventListener("dragend", () => xinlanClearOverviewDragState(list));
    });
  }

  function xinlanBeginOverviewOrderAdjust() {
    if (c !== "pending") {
      he("已排链路只能进入染色或织造甘特图调整", "danger");
      xinlanSyncOverviewAdjustUi();
      return;
    }
    overviewAdjustMode = !0;
    overviewDraftOrder = xinlanOverviewOrderedSchemes(Gt()).map((scheme) => scheme.id);
    overviewOrderDirty = !1;
    xinlanSyncOverviewAdjustUi();
    ce();
  }

  function xinlanCancelOverviewOrderAdjust() {
    overviewAdjustMode = !1;
    overviewDraftOrder = [];
    overviewOrderDirty = !1;
    overviewDraggedSchemeId = "";
    xinlanSyncOverviewAdjustUi();
    ce();
  }

  function xinlanSaveOverviewOrder() {
    if (!overviewAdjustMode || overviewOrderSaving) return;
    if (!overviewOrderDirty) {
      xinlanCancelOverviewOrderAdjust();
      he("订单顺序未调整", "info");
      return;
    }
    overviewOrderSaving = !0;
    xinlanSyncOverviewAdjustUi();
    const previousOrder = overviewManualOrder.length
      ? [...overviewManualOrder]
      : xinlanOverviewOrderedSchemes(Gt()).map((scheme) => scheme.id);
    const nextOrder = [...overviewDraftOrder];
    const changedPositions = nextOrder
      .map((schemeId, index) => ({ schemeId, index }))
      .filter(({ schemeId, index }) => previousOrder[index] !== schemeId);
    const movedRange = changedPositions.length
      ? [
          Math.min(...changedPositions.map((row) => row.index)),
          Math.max(...changedPositions.map((row) => row.index)),
        ]
      : [0, -1];
    // 顺序调整影响的是新旧位置发生变化区间内的未排方案，并且包含被移动方案本身。
    // 已正式排产链路不参与顺序重算。
    const orderImpactSchemeIds = nextOrder
      .slice(movedRange[0], movedRange[1] + 1)
      .filter((schemeId) => {
        const scheme = Vt(schemeId);
        return scheme?.chains?.some((chain) => !chain.linkedScheduled && "locked" !== gt(chain));
      });
    overviewManualOrder = nextOrder;
    overviewDraftOrder = [];
    overviewOrderDirty = !1;
    overviewAdjustMode = !1;
    // 顺序是原纱滚动分配、资源排序和交期风险的实际输入（使用说明 V3.3.36：
    // 保存顺序后按新顺序重新计算原纱、资源与交期）。这里必须走一遍带遮罩的
    // 重算流程，只 ce() 重绘等于把旧顺序算出来的结果换个位置显示。
    return xinlanRunOverviewOrderRecalculation(nextOrder, orderImpactSchemeIds).then(() => {
      overviewOrderSaving = !1;
      xinlanSyncOverviewAdjustUi();
      he("订单顺序已保存，联动结果已重新计算", "success");
    });
  }

  function xinlanSyncOverviewPendingStageUi() {
    const group = e("linkagePendingStageGroup");
    group?.toggleAttribute("hidden", c !== "pending");
    document
      .querySelectorAll("[data-pending-stage]")
      .forEach((node) => node.classList.toggle("active", node.dataset.pendingStage === overviewPendingStage));
  }

  function xinlanOverviewVirtualWindow(count, list) {
    if (!count) return { start: 0, end: 0 };
    const viewportHeight = list.clientHeight || 720;
    const visibleCount = Math.ceil(viewportHeight / OVERVIEW_VIRTUAL_ROW_HEIGHT) + OVERVIEW_VIRTUAL_OVERSCAN * 2;
    const start = Math.max(
      0,
      Math.min(
        Math.max(0, count - 1),
        Math.floor(list.scrollTop / OVERVIEW_VIRTUAL_ROW_HEIGHT) - OVERVIEW_VIRTUAL_OVERSCAN,
      ),
    );
    return { start, end: Math.min(count, start + visibleCount) };
  }

  function xinlanApplyOverviewVirtualSpacers(count, list) {
    if (!list || !count) return;
    const top = document.createElement("div");
    top.className = "overview-virtual-spacer";
    top.style.height = `${overviewVirtualStart * OVERVIEW_VIRTUAL_ROW_HEIGHT}px`;
    top.setAttribute("aria-hidden", "true");
    const bottom = document.createElement("div");
    bottom.className = "overview-virtual-spacer";
    bottom.style.height = `${Math.max(0, (count - overviewVirtualEnd) * OVERVIEW_VIRTUAL_ROW_HEIGHT - 10)}px`;
    bottom.setAttribute("aria-hidden", "true");
    list.prepend(top);
    list.append(bottom);
  }

  function xinlanBindOverviewVirtualScroll(list) {
    if (!list || list.dataset.overviewVirtualBound === "1") return;
    list.dataset.overviewVirtualBound = "1";
    // 当前总览按分页完整绘制当前页链路，滚动只交给浏览器处理。
    // 这里暂不绑定 scroll -> ce()，否则每次滚动结束都会销毁并重建整页 DOM，
    // 导致滚动位置轻微跳动。链路数量真正超过分页可承载范围后，再在这里
    // 按可视窗口启用虚拟滚动，而不是提前用“整页重绘”模拟虚拟滚动。
  }
  function xinlanBindOverviewLinkageActions(list) {
    if (!list || list.dataset.overviewActionsBound === "1") return;
    list.dataset.overviewActionsBound = "1";
    list.addEventListener("click", (event) => {
      const button = event.target?.closest?.("[data-scheme-adjust]");
      if (!button || !list.contains(button)) return;
      event.preventDefault();
      event.stopPropagation();
      if (button.disabled) return;
      xinlanOpenOverviewChainAdjustDialog(button.dataset.schemeAdjust);
    });
  }
  // 表头在滚动容器之外，本身不会随列表横向滚动；列表纵向滚动条与行的内边距还会让两行
  // 可用宽度相差十几像素，所以表头列宽直接取行的实际值，再跟随 scrollLeft 平移，
  // 否则「操作」等右侧列被裁在可视区外，表头与行也对不上。
  function xinlanSyncOverviewHead(list) {
    const head = list?.parentElement?.querySelector?.(".linkage-table-head");
    if (!head) return;
    const row = list.querySelector(".linkage-row");
    const tracks = row ? getComputedStyle(row).gridTemplateColumns : "";
    if (tracks && "none" !== tracks) head.style.setProperty("grid-template-columns", tracks, "important");
    head.style.transform = list.scrollLeft ? `translateX(${-list.scrollLeft}px)` : "";
  }
  function xinlanBindOverviewHeadScroll(list) {
    if (!list || list.dataset.overviewHeadBound === "1") return;
    if (!list.parentElement?.querySelector?.(".linkage-table-head")) return;
    list.dataset.overviewHeadBound = "1";
    const sync = () => xinlanSyncOverviewHead(list);
    list.addEventListener("scroll", sync, { passive: !0 });
    window.addEventListener("resize", sync, { passive: !0 });
    "function" == typeof ResizeObserver && new ResizeObserver(sync).observe(list);
  }

  function k(e, t) {
    try {
      const a = localStorage.getItem(e);
      return null === a ? t : a;
    } catch (e) {
      return t;
    }
  }
  function w(e, t) {
    try {
      localStorage.setItem(e, t);
    } catch (e) {}
  }
  let C = (() => { const mode = k("xinlanPlanPoolMode", "standard"); return mode === "wide" ? "standard" : mode; })(),
    S = Number(k("xinlanPlanPoolWidth", "400")),
    x = null;
  function L(t = !0) {
    const a = e("scheduleWorkspace");
    if (!a) return;
    window.innerWidth <= 1080 && (C = "collapsed");
    const s = Math.max(360, Math.min(620, 0.48 * a.clientWidth));
    ((S = Math.max(330, Math.min(s, S || 400))),
      a.style.setProperty("--pool-w", S + "px"),
      a.classList.toggle("pool-collapsed", "collapsed" === C),
      a.classList.remove("pool-wide"),
      e("poolLayoutHint") && (e("poolLayoutHint").textContent = ""),
      t &&
        (w("xinlanPlanPoolMode", C),
        w("xinlanPlanPoolWidth", String(Math.round(S)))),
      setTimeout(() => {
        xe();
      }, 210));
  }
  let q = null,
    ganttFocusedTaskId = null,
    ganttEditMode = false,
    ganttPointerSession = null;
  const ganttDraftSnapshots = new Map(),
    ganttAdjustedTaskIds = new Set(),
    ganttUnlockedMesChainIds = new Set(),
    ganttEditOwnedChainIds = new Set(),
    ganttAdjustmentHistory = [];
  const ganttUndoStack = [],
    ganttRedoStack = [];
  let apsVersionSeq = 1,
    apsSnapshotSeq = 1,
    apsCurrentVersion = null,
    apsPublishedVersion = null,
    apsRunToken = null;
  const xinlanUnlockDecisions = new Map();
  const apsPlanVersions = [],
    apsExecutionAudit = [],
    apsUnlockRequests = [];
  let apsUnlockRequestSeq = 1;
  let xinlanBackendSchedulePlans = [];
  const M = new Set(),
    D = [];
  window.XinlanMasterData?.registerMachines(D);
  let A = [];
  const E = [];
  const O = [];
  let P = "";
  let B = [], T = [], N = [];

  // 拆并缸规则的权威来源是系统设置里的 xinlan_operational_rules（batch 段）。
  // 「单批参考容量」默认值、并缸推荐阈值、合缸兼容判定都读这同一份口径，否则
  // 设置页显示 4000 而拆合缸界面仍按订单整量拆缸，口径会分裂。
  // 每次加载订单前重读一遍：改完设置不必刷浏览器就能按新值重算。
  const xinlanOperationalRules = { batch: {}, resource: {} };
  window.XinlanBeamStrictCheck = () => {
    const value=xinlanOperationalRules.resource.beam_type_strict_check;
    return value==null ? true : (typeof value==='string'?['true','1','on'].includes(value.toLowerCase()):Boolean(value));
  };
  async function xinlanFetchOperationalRules() {
    const readToken = () => {
      for (const storage of [window.localStorage, window.sessionStorage]) {
        const raw = storage.getItem("access_token");
        if (!raw) continue;
        try {
          const value = JSON.parse(raw);
          if (typeof value === "string") return value;
          if (value?.access_token) return value.access_token;
        } catch (_) {
          return raw;
        }
      }
      return "";
    };
    const token = readToken();
    try {
      const response = await fetch("/api/v1/system/param/list?page_no=1&page_size=100", {
        credentials: "include",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) return xinlanOperationalRules;
      const body = await response.json();
      const row = ((body?.data || {}).items || []).find(
        (item) => item.config_key === "xinlan_operational_rules",
      );
      let doc = {};
      if (row?.config_value) {
        try {
          doc = JSON.parse(row.config_value) || {};
        } catch (_) {
          doc = {};
        }
      }
      if (doc.published && typeof doc.published === "object") doc = doc.published;
      xinlanOperationalRules.resource = doc.resource || {};
      xinlanOperationalRules.batch =
        doc.batch && typeof doc.batch === "object" ? doc.batch : {};
    } catch (error) {
      console.warn("拆并缸规则读取失败，本次按未配置口径计算", error);
    }
    return xinlanOperationalRules;
  }
  window.addEventListener('xinlan:rule-version-published',()=>{void xinlanFetchOperationalRules().then(()=>{if(!xinlanOverviewSyncActive)Pt()})});
  window.addEventListener('xinlan:module-changed',event=>{if(event.detail?.name==='plan')void xinlanFetchOperationalRules().then(()=>{if(!xinlanOverviewSyncActive)Pt()})});
  const xinlanPositiveNumber = (value, fallback) => {
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
  };
  // 染缸最大批量：单批参考容量的默认值，也是计划员改大时的提示线。
  const xinlanBatchMaxQty = () =>
    xinlanPositiveNumber(xinlanOperationalRules.batch.max_batch_qty, 4000);
  // 小批量数量阈值：低于该数量的工单才进入并缸候选。
  const xinlanSmallQtyThreshold = () =>
    xinlanPositiveNumber(xinlanOperationalRules.batch.small_qty_threshold, 3000);
  // 最大交期差距：两个订单交期相差超过该值不推荐并缸。
  const xinlanMergeDueWindowDays = () =>
    xinlanPositiveNumber(xinlanOperationalRules.batch.max_due_date_gap_days, 7);
  // 颜色兼容要求：只有明确选「不限制颜色」才放开同色判定。
  // 「允许同色系」目前没有颜色族主数据，按必须同色处理——宁严不宽，不放开错合缸。
  const xinlanMergeColorStrict = () =>
    String(xinlanOperationalRules.batch.color_rule || "").trim() !== "不限制颜色";
  // 工艺一致性校验：关闭后不再要求同首道工艺路线与同染色方式。
  const xinlanMergeProcessCheck = () =>
    xinlanOperationalRules.batch.process_check !== false;
  // 拆缸建议自动生成：关闭后不再自动请求后端重算，改由计划员点「重新计算方案」。
  const xinlanSplitAutoGenerate = () =>
    xinlanOperationalRules.batch.auto_generate !== false;

  // 织轴需求：仅匹配同产品分类、同原纱规格的有效历史逐批算术均值。
  // 后端 history groups 提供样本与精确均值；缺分类/原纱/历史不回退轴型、全厂或一根。
  /**
   * 从后端加载生产批次页面的真实订单上下文。
   * 页面没有可用后端数据时保持空列表，避免把原型订单当成数据库订单。
   */
  let xinlanProductionLoadGeneration = 0;
  const xinlanOrderDetailRequests = new Map();
  let pendingOrderPager = null;
  let pendingOrderPagerFilterKey = "";

  // 限制独立 HTTP 调用并发数，避免打满数据库连接池。就绪性按方案逐个请求，
  // 首批总览要拉十几个方案，4 并发会把「正在同步排产数据」拖到 8 秒以上；
  // 连接池为 20+30，8 并发仍在安全范围内。
  async function xinlanMapLimited(items, limit, mapper) {
    const results = new Array(items.length);
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(limit, items.length) }, async () => {
      while (next < items.length) {
        const index = next++;
        results[index] = await mapper(items[index], index);
      }
    }));
    return results;
  }

  async function xinlanEnsureOrderDetail(order) {
    if (!order || order.backendDetailLoaded !== false) return order;
    const generation = xinlanProductionLoadGeneration;
    const key = `${generation}:${order.order}`;
    if (xinlanOrderDetailRequests.has(key)) return xinlanOrderDetailRequests.get(key);
    const pending = (async () => {
      const context = await window.XinlanBackend.productionBatches.context(order.order);
      if (!context) throw new Error("订单详情不存在，请同步后重试");
      if (generation !== xinlanProductionLoadGeneration) return null;
      await xinlanLoadBackendProductionOrders([context], true);
      return O.find((row) => row.order === order.order);
    })();
    xinlanOrderDetailRequests.set(key, pending);
    try { return await pending; }
    finally { xinlanOrderDetailRequests.delete(key); }
  }

  async function xinlanLoadBackendProductionOrders(providedContexts = null, merge = false) {
    const bridge = window.XinlanBackend?.productionBatches;
    if (!bridge?.context) return false;
    let contexts = providedContexts;
    if (!contexts) {
      const generation = ++xinlanProductionLoadGeneration;
      await xinlanFetchOperationalRules();
      if (!bridge.summaries) throw new Error("订单摘要接口未就绪，请更新管理端页面后重试");
      contexts = [];
      for (let page = 1; ; page++) {
        const result = await bridge.summaries(page, 200);
        if (generation !== xinlanProductionLoadGeneration) return false;
        contexts.push(...result.items);
        if (!result.has_more) break;
        if (!result.items.length) throw new Error("订单摘要分页返回异常，请重新同步");
      }
    }
    const normalizeDate = (value) => String(value || "").slice(0, 10).replaceAll("/", "-");
    // 接口中的 Numeric 可能序列化为字符串；异常字符串不能继续进入
    // Math.max/toLocaleString，否则一个 NaN 会把整块批次建议全部污染。
    const numberValue = (value, fallback = 0) => {
      const normalized = typeof value === "string" ? value.replaceAll(",", "").trim() : value;
      const parsed = Number(normalized);
      return Number.isFinite(parsed) ? parsed : fallback;
    };
    const statusText = (rows) => {
      const statuses = new Set((rows || []).map((row) => row.status));
      // 原型导航的待确认计数只识别 pending；后端 MATERIAL_WAIT 对应这个业务状态。
      if (statuses.has("MATERIAL_WAIT")) return "pending";
      if (statuses.has("READY")) return "ready";
      if (statuses.has("SCHEDULED")) return "scheduled";
      if (statuses.has("COMPLETED")) return "completed";
      return "pending";
    };

    const backendOrders = contexts.filter(Boolean).map((context, index) => {
      const order = context.production_order || {};
      const productionOrderNo = String(
        context.production_order_no
          || order.production_order_no
          || order.order_no
          || context.order_no
          || "",
      ).trim();
      const sales = context.sales_order || {};
      const customer = context.customer || {};
      const product = context.product || {};
      const detail = context.order_detail || {};
      const processCard = context.process_card || {};
      const processBinding = context.process_binding || {};
      const scheduling = context.scheduling_parameters || {};
      const resources = Array.isArray(context.resource_candidates) ? context.resource_candidates : [];
      const operations = Array.isArray(processCard.operations) ? processCard.operations : [];
      // 部分路线（如整经-后整理-包装）本来就不经过染色或织造。
      // 这类场景应明确标记为“不涉及”，不能误报为基础资料“待维护”。
      const hasDyeOperation = operations.some((operation) => String(operation.operation_name || "").includes("染"));
      const hasWeaveOperation = operations.some((operation) => String(operation.operation_name || "").includes("织"));
      const route = operations
        .slice()
        .sort((left, right) => numberValue(left.seq_no) - numberValue(right.seq_no))
        .map((operation) => operation.operation_name || operation.operation_code || operation.resource_type)
        .filter(Boolean);
      const batches = Array.isArray(context.batches) ? context.batches : [];
      const backendTailBatches = Array.isArray(context.tail_batches)
        ? context.tail_batches.map((row) => ({
          ...row,
          no: row.no || row.batch_no || "—",
          qty: numberValue(row.qty ?? row.quantity),
          status: row.status || "waiting",
          round: Number(row.round || 1),
          enteredAt: xinlanFormatAuditTimestamp(row.enteredAt || row.entered_at || ""),
          confirmedAt: xinlanFormatAuditTimestamp(row.confirmedAt || row.confirmed_at || ""),
        }))
        : [];
      const backendSchemeHistory = Array.isArray(context.scheme_history)
        ? xinlanDedupeSchemeHistory(context.scheme_history).map((snapshot) =>
            snapshot
              ? {
                  ...snapshot,
                  confirmedAt: xinlanFormatAuditTimestamp(snapshot.confirmedAt ?? snapshot.confirmed_at ?? ""),
                  events: (Array.isArray(snapshot.events) ? snapshot.events : []).map((event) =>
                    event ? { ...event, at: xinlanFormatAuditTimestamp(event.at ?? "") } : event,
                  ),
                }
              : snapshot,
          )
        : [];
      const latestScheme = [...backendSchemeHistory]
        .reverse()
        .find((snapshot) => snapshot && snapshot.status !== "已撤销");
      const hasPersistedScheme = Boolean(latestScheme);
      const productionQty = numberValue(order.quantity || batches.reduce((sum, row) => sum + numberValue(row.quantity), 0));
      const databaseBatchQty = batches
        .filter((row) => String(row.status || "").toUpperCase() !== "CANCELLED")
        .reduce((sum, row) => sum + numberValue(row.quantity), 0);
      // 单批容量以产品资源映射中的 max_batch_qty 为准；数据库已有批次只是当前拆分结果，不能反向抬高上限。
      // 映射没维护时取系统设置的「染缸最大批量」，最后才退回订单整量——
      // 之前的整量兜底会让页面直接拆出比染缸上限还大的一缸。
      const configuredBatchCapacity = numberValue(context.batch_capacity);
      // 有效方案快照中的容量是本轮确认时的业务参数，优先于产品资源
      // 映射的默认值；重新计算回滚后该快照会由后端移除，再恢复默认容量。
      const persistedBatchCapacity = [...backendSchemeHistory]
        .reverse()
        .map((snapshot) => numberValue(snapshot?.capacity))
        .find((capacity) => capacity > 0) || 0;
      // 用户本轮手填的容量优先级最高：方案快照要确认后才写入，产品资源映射
      // 对演示数据为空，重载时若不先取这里，手填值会被默认容量覆盖。
      const draftedBatchCapacity = xinlanBatchCapacityDraft(
        context.production_order_no || order.production_order_no || "",
      );
      const batchCapacity = draftedBatchCapacity > 0
        ? draftedBatchCapacity
        : persistedBatchCapacity > 0
          ? persistedBatchCapacity
        : configuredBatchCapacity > 0
          ? configuredBatchCapacity
        : xinlanBatchMaxQty();
      // READY 只表示物料已备齐，尚未进入排产；不能计入已排/已锁数量。
      // 只有已排产或已完成的批次才会从订单未排数量中扣除。
      const confirmedQty = batches
        .filter((row) => ["SCHEDULED", "COMPLETED"].includes(row.status))
        .reduce((sum, row) => sum + numberValue(row.quantity), 0);
      // 拆合缸确认会先生成 TRIAL 链路，批次状态仍为 READY；此时不能
      // 继续把整单算作未排。按有效方案快照的“本轮实际建链”与
      // “确认后未排”恢复高保真页面的数量守恒口径。
      const persistedRoundLockedQty = hasPersistedScheme
        ? numberValue(latestScheme.lockedQty)
        : 0;
      const persistedBaselineLockedQty = hasPersistedScheme
        ? Math.max(0, productionQty - numberValue(latestScheme.rawBefore))
        : 0;
      const logicalLockedQty = hasPersistedScheme
        ? Math.max(confirmedQty, persistedBaselineLockedQty + persistedRoundLockedQty)
        : confirmedQty;
      const logicalUnplannedQty = hasPersistedScheme
        ? Math.max(0, numberValue(latestScheme.unplannedAfter))
        : Math.max(0, productionQty - confirmedQty);
      const pendingBatchQty = batches
        .filter((row) => String(row.status || "").toUpperCase() === "MATERIAL_WAIT")
        .reduce((sum, row) => sum + numberValue(row.quantity), 0);
      const readyBatchQty = batches
        .filter((row) => String(row.status || "").toUpperCase() === "READY")
        .reduce((sum, row) => sum + numberValue(row.quantity), 0);
      const databaseUnassignedQty = Math.max(0, productionQty - databaseBatchQty);
      // 页面“无批次号未排”沿用业务口径，表示尚未正式排产/完成的数量；
      // 数据库真正没有批次覆盖的数量单独用于初次方案计算，避免 READY 批次被重复拆缸。
      // 生产批次确认中的“规格”必须是订单产品的成品规格。
      // ITEM_C_SPEC 已通过 order_process_card.product_spec 返回，优先于
      // 产品主档 specification；后者在历史迁移数据中可能存的是纱线成分
      // （例如“棉”），不能拿来替代订单产品规格。
      const spec = String(
        context.order_process_card?.product_spec || product.specification || "",
      ).trim();
      const routeNames = route.length ? route : [String(processCard.route_code || "工艺路线待维护")];
      const workshopHint = [...new Set(resources.map((resource) => String(resource.workshop_name || "").trim()).filter(Boolean))].join(" / ") || "未维护候选车间";
      const dyeResources = resources.filter((resource) => String(resource.operation_name || "").includes("染"));
      const weaveResources = resources.filter((resource) => String(resource.operation_name || "").includes("织"));
      const dyeLine = dyeResources.map((resource) => resource.machine_name || resource.resource_code).filter(Boolean).join(" / ");
      // 染色适配规则只描述染色工序的落点，不能沿用整条路线（含织造/后整理）的车间并集。
      const dyeWorkshopHint = [...new Set(dyeResources.map((resource) => String(resource.workshop_name || "").trim()).filter(Boolean))].join(" / ");
      const loomCodes = weaveResources.map((resource) => resource.machine_code || resource.resource_code).filter(Boolean).join(" / ");
      // 卡片显示口径（2026-09-22 修正，均取 Oracle 原值，不加字段名前缀）：
      //   纱线 = ERP 订单明细 1~4 位纱线明细（JINGSHAZHI/JLEIXING/JSHACHENGF/CHANDIBATCHNO/
      //         JGUIGE/JYANSE/JINSHAMEMO 系列），每位按「纱支 · 类型 · 成分 · 厂家 · 代号 · 颜色 · 编码」
      //         的取值顺序展开、多位各占一行；product_spec（ITEM_C_SPEC）是成品规格不是经纬纱规格，只作末位兜底。
      //   织轴 = 台账 GEIGE 规格 · 轴类 · 配布门幅；钢筘 = 幅宽(米) · 筘号# · 穿入数，对齐「2.3米 · 70# · 2穿」样式。
      //   宽度源列是 cm（钢筘档案 LENGTH / 织轴台账 PEIBUMENFU），穿入数来自订单工艺卡。
      const yarnRows = (value) => {
        if (Array.isArray(value)) return value;
        if (typeof value === "string" && value.trim()) {
          try {
            const parsed = JSON.parse(value);
            return Array.isArray(parsed) ? parsed : [];
          } catch {
            return [];
          }
        }
        return [];
      };
      const yarnSpecText = (value) => {
        const lines = yarnRows(value)
          .map((row) => [
            row?.yarn_count,
            row?.yarn_type,
            row?.fiber,
            row?.brand,
            row?.yarn_code,
            row?.color,
            row?.yarn_material_code,
          ]
            .map((item) => String(item ?? "").trim())
            .filter(Boolean)
            .join(" · "))
          .filter(Boolean);
        return [...new Set(lines)].join("\n");
      };
      const warpYarnSpec = yarnSpecText(context.order_process_card?.warp_yarns);
      const weftYarnSpec = yarnSpecText(context.order_process_card?.weft_yarns);
      const yarnLabel = (code, count) => [code, count]
        .map((value) => String(value ?? "").trim())
        .filter(Boolean)
        .join(" · ");
      const metersLabel = (cm) => (numberValue(cm) > 0 ? `${(numberValue(cm) / 100).toFixed(2)}米` : "");
      const endsPerDent = context.order_process_card?.ends_per_dent ?? "";
      // 织轴规格：台账 GEIGE（织轴工艺规格，迁移自 X_ZHIZAOZHIZHOUGUANLI.GEIGE）+ 轴类 + 配布门幅（单位米）
      const beamSpecText = [
        String(scheduling.beam_specification || "").trim(),
        String(scheduling.beam_type || "").trim(),
        metersLabel(scheduling.beam_width),
      ].filter(Boolean).join(" · ");
      // 钢筘台账兜底：排产参数表（psp）只有 12 行，多数订单取不到 comb_no/comb_width，
      // 只靠 psp 会让卡片只剩「N穿」；这里按 comb_code / 规格串回查钢筘台账补筘号与幅宽。
      const combSpec = String(scheduling.comb_specification || scheduling.comb_code || "").trim();
      const combParts = combSpec.match(/^(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)$/);
      const combLedger = (() => {
        const code = String(scheduling.comb_code || "").trim(),
          rows = window.XinlanMasterData?.getReeds?.() || [];
        return (code && window.XinlanMasterData?.getReed?.(code))
          || (combSpec && rows.find((row) => String(row?.spec || "").trim() === combSpec))
          || null;
      })();
      const combNoText = String(scheduling.comb_no || combLedger?.combNo || combParts?.[1] || "").trim();
      const combWidth = numberValue(scheduling.comb_width) || Number(combLedger?.width ?? combParts?.[2]) || 0;
      const combDents = (Array.isArray(combLedger?.endsPerDentOptions) ? combLedger.endsPerDentOptions : []).map(Number).filter(Number.isFinite);
      const dentValue = numberValue(endsPerDent) > 0 ? String(numberValue(endsPerDent)) : combDents.join("/");
      // 筘号与幅宽都取不到时（psp 没有该「产品 × 路线」行）不能只显示「4穿」这种片段，
      // 否则「钢筘规格」一栏看起来就是错的；改为标注待维护、把订单穿入数放进括号。
      const reedSpecText = combNoText || combWidth
        ? [metersLabel(combWidth), combNoText ? `${combNoText}#` : "", dentValue ? `${dentValue}穿` : ""].filter(Boolean).join(" · ")
        : dentValue ? `待维护（穿入数 ${dentValue}）` : "";

      return {
        id: `DB-${order.id || context.production_order_id || index + 1}`,
        backendDetailLoaded: context.detail_loaded !== false,
        order: productionOrderNo,
        sales: String(sales.sales_order_no || ""),
        colorNumber: String(sales.color_number || "").trim(),
        customer: String(customer.customer_name || customer.customer_code || ""),
        product: String(product.product_name || product.product_code || ""),
        productCode: String(product.product_code || ""),
        productCategory: String(product.product_category || ""),
        warpYarnSpecification: String(scheduling.warp_material_specification ?? scheduling.warp_specification ?? scheduling.yarn_spec ?? ""),
        spec,
        color: String(detail.color_code || product.default_color || ""),
        // Order cards display ERP JCOLOR (warp_color), never WCOLOR as a fallback.
        displayColor: String(context.order_process_card?.warp_color || "").trim() || "经色待同步",
        qty: logicalUnplannedQty,
        productionOrderQty: productionQty,
        due: sales.promised_at || normalizeDate(sales.promised_date),
        route: routeNames,
        processType: routeNames.join(" -> "),
        priority: numberValue(sales.priority_level),
        workshopHint,
        status: statusText(batches),
        orderDetail: {
          orderDate: normalizeDate(sales.order_date),
          releaseDate: normalizeDate(order.confirmed_at),
          orderQty: numberValue(detail.sales_order_quantity || productionQty),
          completedQty: batches.filter((row) => row.status === "COMPLETED").reduce((sum, row) => sum + numberValue(row.quantity), 0),
          scheduledQty: logicalLockedQty,
          unit: String(detail.quantity_unit || order.quantity_unit || "米"),
          salesperson: String(sales.salesperson_name || "待维护"),
          deliveryMode: String(sales.delivery_mode || "待维护"),
          customerNote: "",
        },
        techCard: {
          cardNo: String(processCard.route_code || ""),
          version: String(processCard.route_version || ""),
          status: ["ACTIVE", "EFFECTIVE", "生效", "已生效"].includes(String(processCard.route_status || "").toUpperCase())
            ? "已生效"
            : String(processCard.route_status || ""),
          techOwner: String(processBinding.technical_owner_name || "待维护"),
          bindAt: xinlanFormatAuditTimestamp(processBinding.bound_at) || "待维护",
          processCode: String(processCard.route_code || ""),
          processName: String(processCard.route_code || ""),
          isFixedProcess: false,
          processType: processBinding.route_id ? "生产订单已绑定路线" : "未绑定（技术部待登记）",
          processJudgeBasis: "生产订单关联的工艺路线",
          // 非固定工艺没有预先指定具体资源，正式排产时再由资源能力和日历计算。
          candidateDyeLines: dyeLine || (hasDyeOperation ? "待维护候选染色设备" : "本路线不涉及染色工序"),
          candidateLoomCodes: loomCodes || (hasWeaveOperation ? "待维护候选织机" : "本路线不涉及织造工序"),
          // 0 工序时 routeNames 会退化成路线编码（订单号-品号），不能再冒充工序步骤
          routeReady: route.length > 0,
          route: routeNames,
          // 纱线显示口径（2026-09-22 修正）：逐位展开「纱支 · 类型 · 成分 · 厂家 · 代号 · 颜色 · 编码」；
          // 无纱线明细才退回编码 + 支数
          warpYarn: warpYarnSpec || yarnLabel(scheduling.warp_material_code, scheduling.warp_density)
            || String(scheduling.warp_material_name || spec.split("/")[0]?.trim() || "待维护"),
          weftYarn: weftYarnSpec || yarnLabel(scheduling.weft_material_code, scheduling.weft_density)
            || String(scheduling.weft_material_name || "待维护"),
          warpDensity: String(scheduling.warp_density || "待维护"),
          weftDensity: String(scheduling.weft_density || "待维护"),
          dyeMode: String(scheduling.dye_mode || (hasDyeOperation ? "待维护" : "不涉及染色")),
          colorStandard: String(scheduling.color_standard || "待维护"),
          dyeLine: dyeLine || (hasDyeOperation ? "待维护候选染色设备" : "本路线不涉及染色工序"),
          // beamType 参与「织轴台账轴型兼容」判定，取台账轴类（必佳乐新/宽必佳乐…）；无轴类才退回规格/编号
          beamType: String(scheduling.beam_type || scheduling.beam_specification || scheduling.beam_code || "待维护"),
          // 织轴规格原值（台账 GEIGE）：单轴米数基准按「同轴类+同规格」择优时的匹配键
          beamSpecification: String(scheduling.beam_specification || "").trim(),
          // 卡片「织轴规格」显示口径（2026-09-22 修正）：台账 GEIGE 规格 · 轴类 · 配布门幅（不加字段名前缀）
          beamSpecText: beamSpecText || String(scheduling.beam_specification || scheduling.beam_code || "待维护"),
          beamRule: "按生产订单数量及实际批次数量计算",
          fixedDyeWorkshop: dyeWorkshopHint || (hasDyeOperation ? "未维护候选车间" : "本路线不涉及染色工序"),
          fixedRouteScope: "非固定工艺",
          fixedRoutePolicy: "排产时根据资源能力、日历与交期自动推荐资源。",
          // 单批参考容量来自产品资源映射；无配置时才使用订单批次作为兼容回退。
          beamCapacity: batchCapacity,
          reedSpec: combSpec || "待维护",
          // 卡片「钢筘规格」显示口径（2026-09-22 修正）：幅宽(米) + 筘号# + 穿入数；reedSpec 仍保留台账规格串给资源匹配用
          reedSpecText: reedSpecText || combSpec || "待维护",
          loomType: String(scheduling.preferred_loom_type || (hasWeaveOperation ? "待维护" : "不涉及织造")),
          fixedLoomType: String(scheduling.preferred_loom_type || (hasWeaveOperation ? "待维护" : "不涉及织造")),
          loomSpeed: "",
          finishedWidth: product.standard_width ? `${product.standard_width}${product.width_unit || ""}` : "",
          gramWeight: "",
          shrinkage: "",
          prepTime: scheduling.preparation_minutes ? `${scheduling.preparation_minutes} 分钟` : "待维护",
          quality: String(scheduling.quality_requirement || "待维护"),
          notes: String(scheduling.remark || `数据来源：生产订单 ${String(context.production_order_no || "")} 及其关联工艺路线`),
        },
        // 保留真实批次号、数量、状态；后续批次表优先显示这组数据。
        dbBatches: batches,
        databasePendingQty: pendingBatchQty,
        databaseReadyQty: readyBatchQty,
        databaseUnassignedQty,
        noBatchQty: logicalUnplannedQty,
        splitProposals: Array.isArray(context.split_proposals) ? context.split_proposals : [],
        mergeProposals: Array.isArray(context.merge_proposals) ? context.merge_proposals : [],
        batchHistory: Array.isArray(context.history) ? context.history : [],
        poolBatches: backendTailBatches.filter((row) => ["waiting", "reserved"].includes(row.status)),
        tailBatches: backendTailBatches,
        schemeHistory: backendSchemeHistory,
        batchCapacityOverride: draftedBatchCapacity > 0
          ? draftedBatchCapacity
          : persistedBatchCapacity > 0
            ? persistedBatchCapacity
            : null,
        batchDecision: null,
        lockedQtyTotal: logicalLockedQty,
        unplannedQty: logicalUnplannedQty,
      };
    });

    if (merge) {
      backendOrders.forEach((order) => {
        const index = O.findIndex((row) => row.order === order.order);
        if (index >= 0) O[index] = order;
      });
    } else {
      O.splice(0, O.length, ...backendOrders);
    }
    xinlanBackendOrderCount = O.length;
    xinlanBackendPendingOrderCount = O.filter((order) => order.status === "pending").length;
    xinlanBackendBatchCount = O.length;
    // 初次加载和点击“同步”共用这段初始化，确保详情页读取的是刚拉取的数据库批次。
    backendOrders.forEach((order) => {
      // READY 仅表示已备料，尚未确认拆/合缸方案；确认后批次才会进入排产状态。
      const activeBatches = xinlanActiveDatabaseBatches(order);
      order.batchConfirmed = activeBatches.length > 0 && activeBatches.every(
        (batch) => ["SCHEDULED", "COMPLETED"].includes(String(batch.status || "").toUpperCase()),
      );
      // 方案确认后尾量进入未排数时，尾量批次可能已经被后端撤销，
      // 当前活动批次里只剩 P01。确认状态必须依据有效方案历史判断，
      // 不能因为尾量批次被撤销就退回“确认方案并生成排产链路”。
      order.splitMergeConfirmed = order.schemeHistory.length > 0;
      order.batchDecision = tt(order);
      if (order.batchDecision?.recalculatedFromCapacity) order.splitMergeConfirmed = false;
      dt(order);
    });
    return true;
  }

  // 合缸判定的权威口径是页面上的“单批参考容量”。后端只在收到该值时才按它重算，
  // 因此这里把页面的 batchDecision.capacity 透传给生成接口，避免出现
  // “页面按 1000 拆缸、后端按 1200 找候选”的口径分裂。
  // 每个「订单@容量」组合只自动尝试一次，防止重算后仍无候选时反复请求。
  const xinlanMergeSyncAttempted = new Set();

  // 用户手工填写的单批参考容量按订单号记住。改容量后会用新容量重算合缸候选，
  // 重算末尾会整表重载订单；若重载时不恢复这个值，页面会静默退回默认容量，
  // 用户看到的“已改为 1,000 米”在确认时又变回旧值。
  const xinlanBatchCapacityDrafts = new Map();

  function xinlanBatchCapacityDraft(orderNo) {
    return Number(xinlanBatchCapacityDrafts.get(String(orderNo || "")) || 0) || 0;
  }

  function xinlanMergeCapacity(order) {
    return Number(order?.batchDecision?.capacity || 0) || 0;
  }

  function xinlanMergeTail(order) {
    const capacity = xinlanMergeCapacity(order);
    const batches = order?.batchDecision?.batches || [];
    const explicit = batches.find((batch) => batch.kind === "tail");
    if (explicit && Number(explicit.qty) > 0) return explicit;
    return batches.find(
      (batch) => capacity > 0 && Number(batch.qty) > 0 && Number(batch.qty) < capacity,
    );
  }

  function xinlanMergeGeneratable(order) {
    if (!order) return false;
    if (!window.XinlanBackend?.productionBatches?.generateSplitMergeProposals) return false;
    if (!order.batchDecision?.databaseBacked) return false;
    if (!xinlanMergeTail(order)) return false;
    return (order.dbBatches || []).some((batch) =>
      ["MATERIAL_WAIT", "READY"].includes(String(batch.status || "").toUpperCase()));
  }

  // 打开待确认订单时补齐合缸候选；返回是否真的发起了生成（调用方据此决定刷新）。
  async function xinlanEnsureMergeProposals(order) {
    if (!xinlanMergeGeneratable(order)) return false;
    // 系统设置里关掉「拆缸建议自动生成」后不再自动请求重算，
    // 改由计划员在方案页点「重新计算方案」显式触发。
    if (!xinlanSplitAutoGenerate()) return false;
    if ((order.mergeProposals || []).length > 0) return false;
    const capacity = xinlanMergeCapacity(order);
    const attemptKey = `${order.order}@${capacity}`;
    if (xinlanMergeSyncAttempted.has(attemptKey)) return false;
    xinlanMergeSyncAttempted.add(attemptKey);
    try {
      await window.XinlanBackend.productionBatches.generateSplitMergeProposals(
        order.order,
        capacity > 0 ? capacity : undefined,
      );
      return true;
    } catch (error) {
      console.warn("合缸候选自动生成失败", error);
      return false;
    }
  }

  // 容量被手工修改后必须立即用新容量重算，否则页面与后端口径不一致。
  async function xinlanRecalculateMergeProposals(order) {
    if (!xinlanMergeGeneratable(order)) return false;
    const capacity = xinlanMergeCapacity(order);
    try {
      await window.XinlanBackend.productionBatches.generateSplitMergeProposals(
        order.order,
        capacity > 0 ? capacity : undefined,
      );
    } catch (error) {
      console.warn("按页面容量重算合缸候选失败", error);
      return false;
    }
    await xinlanReloadProductionOrdersKeepSelection(order.order);
    return true;
  }

  // 重新读取数据库订单时，tt(order) 会重新建立系统推荐方案。
  // 人工选中的方案必须用候选内容的稳定键恢复，不能用数组下标：候选池
  // 重排后同一个下标可能已经代表另一套合缸方案。
  function xinlanCaptureManualBatchSelections() {
    const selections = new Map();
    O.forEach((order) => {
      const decision = order?.batchDecision;
      if (!order?.order || decision?.selectionSource !== "manual") return;
      const selectedCandidate =
        decision.selectedOption === "merge" && Number.isInteger(decision.selectedCandidate)
          ? (decision.candidates || decision.allCandidates || [])[decision.selectedCandidate]
          : null;
      selections.set(String(order.order), {
        selectedOption: decision.selectedOption || null,
        candidateKey: selectedCandidate ? Ae(selectedCandidate) : "",
      });
    });
    return selections;
  }

  function xinlanRestoreManualBatchSelection(order, snapshot) {
    if (!order || !snapshot || !order.batchDecision) return;
    const decision = order.batchDecision;
    decision.selectionSource = "manual";
    decision.selectedOption = snapshot.selectedOption || null;
    decision.selectedCandidate = null;
    decision.selectionRestoreWarning = "";
    if (decision.selectedOption !== "merge") return;

    const candidates = decision.candidates || decision.allCandidates || [];
    const index = snapshot.candidateKey
      ? candidates.findIndex((candidate) => Ae(candidate) === snapshot.candidateKey)
      : -1;
    if (index >= 0) {
      decision.selectedCandidate = index;
      return;
    }

    // 原方案已经不在候选池时禁止自动换成 A 或其他方案；清空选择，
    // 由页面提示计划员重新选择，避免刷新/同步产生业务上的静默改选。
    decision.selectedOption = null;
    decision.selectionRestoreWarning = "原手工合缸方案已失效，请重新选择";
  }

  async function xinlanReloadProductionOrdersKeepSelection(orderNo) {
    const selectedOrderNo = orderNo || O.find((order) => order.id === l)?.order || "";
    const manualSelections = xinlanCaptureManualBatchSelections();
    const loaded = await xinlanLoadBackendProductionOrders();
    await xinlanMapLimited(O.filter((order) => order.order === selectedOrderNo || manualSelections.has(order.order)), 4,
      (order) => xinlanEnsureOrderDetail(order));
    O.forEach((order) => xinlanRestoreManualBatchSelection(
      order,
      manualSelections.get(String(order.order || "")),
    ));
    if (O.some((order) => order.batchDecision?.selectionRestoreWarning)) {
      he("原手工合缸方案已失效，页面未自动改选，请重新选择方案", "error");
    }
    // 批次域变了（撤销/重算/新建批次）就意味着后端方案集合变了：不强制重拉任务，
    // 总览会继续用上一轮已作废方案的任务建链，就绪性拿去判就成片报「找不到任务」。
    try {
      await window.XinlanScheduleApi?.sync?.(true);
    } catch (error) {
      console.warn("批次变更后重拉排产任务失败", error);
    }
    if (loaded && selectedOrderNo) {
      const selectedOrder = O.find((order) => order.order === selectedOrderNo);
      l = selectedOrder?.id || null;
      // 后端按页面容量重算后，候选要重新读一次才会出现在合缸建议里。
      if (await xinlanEnsureMergeProposals(selectedOrder)) {
        await xinlanLoadBackendProductionOrders();
        await xinlanMapLimited(O.filter((order) => order.order === selectedOrderNo || manualSelections.has(order.order)), 4,
          (order) => xinlanEnsureOrderDetail(order));
        O.forEach((order) => xinlanRestoreManualBatchSelection(
          order,
          manualSelections.get(String(order.order || "")),
        ));
        if (O.some((order) => order.batchDecision?.selectionRestoreWarning)) {
          he("原手工合缸方案已失效，页面未自动改选，请重新选择方案", "error");
        }
        l = O.find((order) => order.order === selectedOrderNo)?.id || l;
      }
    }
    ce();
    return loaded;
  }

  // 生产批次状态由后端维护；原型页面只负责展示，避免重新计算后产生不一致的状态文案。
  function xinlanBatchStatusText(status) {
    return {
      MATERIAL_WAIT: "待备料",
      READY: "已备料",
      SCHEDULED: "已排产",
      COMPLETED: "已完成",
    }[status] || String(status || "状态待维护");
  }

  await xinlanLoadBackendProductionOrders().catch((error) => {
    console.warn("生产批次页面加载数据库数据失败，当前无可展示的数据库订单", error);
  }).finally(() => {
    // 首屏懒加载完数据库订单后，侧栏角标仍停留在静态 HTML 的 0，
    // 与列表里的订单数不一致；这里按刚拉取的订单数补一次角标。
    const pendingTabCount = document.getElementById("pendingTabCount");
    if (pendingTabCount && xinlanBackendBatchCount !== null) {
      pendingTabCount.textContent = xinlanBackendBatchCount;
    }
    window.dispatchEvent(new CustomEvent("xinlan:initial-data-ready", { detail: { source: "production" } }));
  });
  // 首屏只读取数据库现状，不在后台自动生成合缸候选。
  // 旧逻辑会在首屏绘制后写入候选方案，再重新读取订单并重绘一次，
  // 导致用户看到“刚进入页面一版、随后自动变成另一版”。
  // 合缸候选改由用户明确执行“重新计算方案”时生成，避免进入总览产生隐式写入。
  // 同步弹窗与生产批次列表使用同一份后端订单，未接入外部系统时不伪造变更和跳过记录。
  B = O.map((order) => ({
    order: order.order,
    product: order.product,
    qty: order.qty,
    due: order.due || "交期待同步",
    route: order.route.join("→"),
    status: order.status === "pending" ? "待建链" : "已存在",
  }));
  T.splice(0, T.length);
  N.splice(0, N.length);

  function xinlanReadAccessToken() {
    for (const storage of [window.localStorage, window.sessionStorage]) {
      const raw = storage.getItem("access_token");
      if (!raw) continue;
      try {
        const value = JSON.parse(raw);
        if (typeof value === "string") return value;
        if (value?.access_token) return value.access_token;
      } catch (_) {
        return raw;
      }
    }
    return "";
  }
  // 首页监控不依赖织轴基准；进入排产视图才加载，共用一次在途请求。
  let xinlanBeamMetersBaseline = null;
  let xinlanBeamMetersBaselineRequest = null;
  function xinlanLoadBeamMetersBaseline() {
    if (xinlanBeamMetersBaseline) return Promise.resolve(xinlanBeamMetersBaseline);
    if (xinlanBeamMetersBaselineRequest) return xinlanBeamMetersBaselineRequest;
    const token = xinlanReadAccessToken();
    xinlanBeamMetersBaselineRequest = fetch("/api/v1/xinlan/beams/meters-baseline", {
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((body) => {
        const baseline = body?.data;
        if (!Array.isArray(baseline?.groups)) throw new Error("织轴基准响应不完整");
        xinlanBeamMetersBaseline = baseline;
        try {
          if (window.XinlanModuleRegistry?.current?.() === "plan" && d !== "pending") Pt();
        } catch (error) {
          console.warn("织轴单轴米数基准加载后重绘失败", error);
        }
        return baseline;
      })
      .catch((error) => { console.warn("织轴单轴米数基准加载失败", error); return null; })
      .finally(() => { xinlanBeamMetersBaselineRequest = null; });
    return xinlanBeamMetersBaselineRequest;
  }
  window.addEventListener("xinlan:module-changed", (event) => {
    if (event.detail?.name === "plan" && (event.detail.mode || d) !== "pending") {
      void xinlanLoadBeamMetersBaseline();
    }
  });
  // 正式排产在任务上只写织轴数字 id（task.beam_id），把 id 还原成编号必须查织轴台账。
  // 台账原本只在织轴管理页加载，原型页的资源面板会一直解析不出编号，这里补一个入口。
  // 字段口径与织轴管理页 mapBeamRow 保持一致：缺 release/actualOffMachineAt 这类字段时，
  // 闭环层把「已过期占用」还原成空轴、可预占候选的判断都会失效。
  function xinlanRegisterBeamLedger(rows = []) {
    const statusMap = { AVAILABLE: "空轴", OCCUPIED: "使用中", DYEING: "染色中", FULL: "满轴", MOUNTING: "上织机中", TURNAROUND: "了机待周转" },
      fmtTime = (value) => {
        if (!value) return "—";
        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return String(value).slice(0, 16).replace("T", " ");
        const pad = (n) => String(n).padStart(2, "0");
        return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
      },
      mapped = rows
        .map((row) => {
          const spec = String(row?.specification || ""), widthMatch = spec.match(/(\d+(?:\.\d+)?)\s*米/);
          return {
            id: row?.id,
            code: row?.beam_code,
            type: widthMatch ? `${widthMatch[1]}米轴型` : row?.beam_type || spec || "未维护轴型",
            workshop: row?.workshop_name || "未指定车间",
            area: row?.location_code || "—",
            universal: row?.is_universal === true,
            compatibleMachines: Array.isArray(row?.compatible_machine_types) ? row.compatible_machine_types : [],
            status: statusMap[row?.status] || row?.status || "空轴",
            machine: row?.current_machine_code || "—",
            order: row?.current_order_no || "—",
            batchNo: row?.current_batch_no || "—",
            start: "—",
            release: fmtTime(row?.expected_off_machine_at),
            actualOffMachineAt: fmtTime(row?.actual_off_machine_at),
            actualReturnAt: fmtTime(row?.actual_return_at),
            nextPlan: "—",
            nextStart: "—",
            nextRelease: "—",
            usage: "—",
            capacity: row?.capacity,
            capacityUnit: row?.capacity_unit,
            width: row?.width,
            workshopId: row?.workshop_id,
            specification: spec,
            turnaroundHours: 2,
          };
        })
        .filter((row) => row?.code);
    if (mapped.length) window.XinlanMasterData?.registerBeams(mapped);
  }
  const xinlanBeamLedgerRequests = new Map();
  function xinlanLoadBeamLedgerForTasks(tasks = [], force = false) {
    const ids = [...new Set((Array.isArray(tasks) ? tasks : [])
      .flatMap((task) => [task?.beam_id, ...(Array.isArray(task?.beam_ids) ? task.beam_ids : [])])
      .map((value) => Number(value))
      .filter((value) => Number.isInteger(value) && value > 0))].sort((left, right) => left - right);
    // 总览中的未排链路没有已分配织轴，不需要为了显示一条“待分配”去拉全库台账。
    if (!ids.length) return Promise.resolve([]);
    const loaded = window.XinlanMasterData?.getBeams?.() || [];
    const loadedIds = new Set(loaded.map((row) => Number(row?.id)).filter((id) => id > 0));
    const missing = force ? ids : ids.filter((id) => !loadedIds.has(id));
    if (!missing.length) return Promise.resolve(loaded);
    const requestKey = missing.join(",");
    if (xinlanBeamLedgerRequests.has(requestKey)) return xinlanBeamLedgerRequests.get(requestKey);
    const token = xinlanReadAccessToken();
    // 只按当前车间任务已经使用的织轴 ID 查询；总览初始化不再拉取 1.4 万根全量台账。
    const request = fetch(`/api/v1/xinlan/beams?view=slim&beam_ids=${encodeURIComponent(missing.join(","))}`, {
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        const rows = Array.isArray(body?.data) ? body.data : [];
        if (!rows.length) return;
        xinlanRegisterBeamLedger(rows);
        try {
          Pt();
        } catch (error) {
          console.warn("织轴台账加载后重绘失败", error);
        }
      })
      .catch((error) => console.warn("当前链路织轴台账加载失败", error))
      .finally(() => xinlanBeamLedgerRequests.delete(requestKey));
    xinlanBeamLedgerRequests.set(requestKey, request);
    return request;
  }
  // 建链/正式排产会改写台账占用（status、current_batch_no），一次性加载的缓存会给出
  // 上一轮方案的编号归属，失败面板的证据表就会把别人的轴算到本链路头上。这里强制重拉。
  function xinlanRefreshBeamLedger(tasks = []) {
    const ids = [...new Set((Array.isArray(tasks) ? tasks : [])
      .flatMap((task) => [task?.beam_id, ...(Array.isArray(task?.beam_ids) ? task.beam_ids : [])])
      .map((value) => Number(value))
      .filter((value) => Number.isInteger(value) && value > 0))];
    if (!ids.length) return Promise.resolve([]);
    const token = xinlanReadAccessToken();
    return fetch(`/api/v1/xinlan/beams?view=slim&beam_ids=${encodeURIComponent(ids.join(","))}`, {
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        const rows = Array.isArray(body?.data) ? body.data : [];
        if (rows.length) xinlanRegisterBeamLedger(rows);
      })
      .catch((error) => console.warn("织轴台账刷新失败", error));
  }
  function xinlanBeamHistoryKey(value, compact = false) {
    const text = String(value ?? "").normalize("NFKC").toUpperCase();
    return compact ? text.replace(/\s+/gu, "") : text.trim();
  }
  function xinlanBeamDemandContext(input = {}) {
    const orderNo = String(input.order || input.orderNo || "").trim(),
      sourceOrder = O.find((row) => row.order === orderNo) || null,
      product = String(input.product || sourceOrder?.product || "").trim(),
      productCategory = xinlanBeamHistoryKey(input.product_category ?? input.productCategory ?? sourceOrder?.productCategory),
      // Raw material specification is a matching key; display prose and finished
      // product spec are not valid replacements for a missing warp specification.
      yarnSpec = xinlanBeamHistoryKey(input.warp_specification ?? input.warpYarnSpecification
        ?? sourceOrder?.warpYarnSpecification ?? input.yarn_spec ?? input.yarnSpec, true),
      qty = Number(input.qty ?? input.meters ?? 0);
    return { orderNo, sourceOrder, product, productCategory, yarnSpec, qty,
      beamType: String(input.beamType ?? sourceOrder?.beamType ?? "").trim(),
      beamSpecification: String(input.beamSpecification ?? sourceOrder?.beamSpecification ?? "").trim() };
  }
  function xinlanBeamMetersPick(ctx = {}) {
    const category = xinlanBeamHistoryKey(ctx.productCategory ?? ctx.product_category),
      yarn = xinlanBeamHistoryKey(ctx.yarnSpec ?? ctx.yarn_spec, true);
    const matches = (xinlanBeamMetersBaseline?.groups || []).filter((row) =>
      category && yarn && xinlanBeamHistoryKey(row.product_category) === category &&
      xinlanBeamHistoryKey(row.yarn_spec, true) === yarn);
    // Ambiguous/invalid backend groups cannot become a plausible local basis.
    if (matches.length > 1) return null;
    let row = matches[0];
    if (!row || row.reason || !(Number(row.sample_count)>0) || !(Number(row.meters_decimal ?? row.meters)>0)) {
      const compat = xinlanBeamMetersBaseline?.ledger_compatibility;
      row = (compat?.specs || []).find(r => r.beam_type === ctx.beamType && r.specification === ctx.beamSpecification)
        || (compat?.types || []).find(r => r.beam_type === ctx.beamType) || compat?.plant;
    }
    if (!row) return null;
    const meters = Number(row.meters_decimal ?? row.meters);
    if (row.reason || !Number.isFinite(meters) || meters <= 0 || !(Number(row.sample_count) > 0)) return null;
    return { meters, metersDecimal: row.meters_decimal ?? String(row.meters),
      numerator: row.meters_numerator, denominator: row.meters_denominator,
      level: row.compatibility_fallback ? row.level_label : "同产品分类同原纱逐批均值", historyCount: Number(row.sample_count),
      compatibilityFallback: Boolean(row.compatibility_fallback),
      sampleIds: row.sample_ids || [], ruleVersion: row.rule_version || xinlanBeamMetersBaseline?.rule_version,
      p10: row.p10 ?? null, p90: row.p90 ?? null };
  }
  function xinlanBeamDecimalFraction(value) {
    const match = String(value).match(/^(\d+)(?:\.(\d*))?(?:e([+-]?\d+))?$/i);
    if (!match) return null;
    const scale = (match[2] || "").length - Number(match[3] || 0);
    if (Math.abs(scale) > 1000) return null;
    const n = BigInt(match[1] + (match[2] || ""));
    return scale >= 0 ? [n, 10n ** BigInt(scale)] : [n * 10n ** BigInt(-scale), 1n];
  }
  function xinlanBeamDemandFromHistory(input = {}) {
    const ctx = xinlanBeamDemandContext(input), picked = xinlanBeamMetersPick(ctx);
    let demandQty = 0;
    if (picked && Number.isFinite(ctx.qty) && ctx.qty > 0) {
      try {
      const quantity = xinlanBeamDecimalFraction(ctx.qty),
        mean = picked.numerator && picked.denominator
          ? [BigInt(picked.numerator), BigInt(picked.denominator)]
          : xinlanBeamDecimalFraction(picked.metersDecimal);
      if (quantity && mean && mean[0] > 0n && mean[1] > 0n) {
        const numerator = quantity[0] * mean[1], denominator = quantity[1] * mean[0];
        const count = Number((numerator + denominator - 1n) / denominator);
        if (Number.isSafeInteger(count) && count > 0) demandQty = count;
      }
      } catch (_) {
        // Malformed history fractions must remain unavailable, not crash or
        // silently round into a different demand quantity.
        demandQty = 0;
      }
    }
    const ready = Boolean(picked && demandQty > 0);
    return { ...ctx, qty: demandQty, metersPerBeam: picked?.meters || 0,
      basisLevel: picked?.level || "", basisP10: picked?.p10 ?? null, basisP90: picked?.p90 ?? null,
      historyCount: picked?.historyCount || 0, sampleIds: picked?.sampleIds || [], ruleVersion: picked?.ruleVersion,
      compatibilityFallback: Boolean(picked?.compatibilityFallback),
      source: picked?.compatibilityFallback ? "台账算术均值兼容计算" : picked ? "用轴历史·同产品分类同原纱逐批均值" : "有效历史及台账依据缺失",
      status: ready ? "OK" : picked ? "NO_BASIS" : "NO_HISTORY",
      formula: ready
        ? `${ctx.qty.toLocaleString()} ÷ ${picked.metersDecimal} = ${demandQty}轴（${picked.level}，${picked.historyCount}${picked.compatibilityFallback ? '根台账' : '批'}样本，向上取整）`
        : "有效历史及有效台账均值依据不足，需维护后计算织轴需求",
      ready };
  }
  function xinlanWeaveBeamDemand(plan, chain, meters, techCard = {}) {
    const saved = Number(plan?.backendBeamDemandQty),
      sameQuantity = Number.isFinite(Number(meters)) && Number(meters) > 0 && Number(meters) === Number(plan?.qty);
    // 已生成的后端任务需求是展示依据；基准接口尚未加载不能把它改成零。
    // 此处不代表已锁轴，正式排产仍由后端复核均值、具体编号与时窗。
    if (plan?.backendTaskId != null && sameQuantity && Number.isSafeInteger(saved) && saved > 0) {
      return { qty: saved, ready: true, status: "OK", source: "后端任务已计算需求",
        formula: `后端任务需求 ${saved}轴，正式排产时复核具体编号与时窗`, backendSnapshot: true };
    }
    return xinlanBeamDemandFromHistory({ order: plan?.order || chain?.order,
      product: plan?.product || chain?.product, yarnSpec: techCard.warpYarn,
      spec: plan?.spec || chain?.spec, qty: Number(meters) });
  }
  function xinlanSyncChainBeamDemand(chain) {
    if (!chain) return null;
    const weaveIds = [...new Set([...(Array.isArray(chain.weaveIds) ? chain.weaveIds : []), chain.weaveId].filter(Boolean))],
      weaves = weaveIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
      branches = Array.isArray(chain.weaveBranches) ? chain.weaveBranches : [];
    let total = 0;
    weaves.forEach((weave) => {
      if (xinlanIsExecutionFactPlan(weave) && Number(weave.beamQty) > 0) {
        // A new baseline must not rewrite an existing formal allocation snapshot.
        total += Number(weave.beamQty);
        const savedBranch = branches.find(row => row.weaveId === weave.id);
        if (savedBranch) { savedBranch.beamQty = Number(weave.beamQty); savedBranch.beamDemandBasis = weave.beamDemandBasis; }
        return;
      }
      const branch = branches.find((row) => row.weaveId === weave.id) || null,
        demand = xinlanWeaveBeamDemand(weave, chain, Number(branch?.qty ?? weave.qty ?? 0));
      if (!demand.ready) {
        weave.beamDemandBasis = demand;
        if (!xinlanIsExecutionFactPlan(weave)) weave.beamQty = 0;
        if (branch) { branch.beamDemandBasis = demand; branch.beamQty = 0; }
        return;
      }
      weave.beamQty = demand.qty;
      weave.beamDemandBasis = demand;
      if (branch) { branch.beamQty = demand.qty; branch.beamDemandBasis = demand; }
      total += demand.qty;
    });
    if (!weaves.length) {
      const demand = xinlanBeamDemandFromHistory({ order: chain.order, product: chain.product, spec: chain.spec, qty: Number(chain.executionQty ?? chain.qty ?? 0) });
      if (demand.ready) total = demand.qty;
    }
    if (total > 0 || !xinlanIsExecutionFactPlan(chain)) chain.beamQty = total;
    chain.beamDemandBasis = xinlanBeamDemandFromHistory({ order: chain.order, product: chain.product, spec: chain.spec, qty: Number(chain.executionQty ?? chain.qty ?? 0) });
    const dyes = (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean);
    if (dyes.length && total > 0) {
      const totalMeters = dyes.reduce((sum, plan) => sum + Math.max(0, Number(plan.qty || 0)), 0) || 1;
      let remain = total;
      dyes.forEach((plan, index) => {
        const count = index === dyes.length - 1 ? remain : Math.max(1, Math.min(remain - Math.max(0, dyes.length - index - 1), Math.round(total * Math.max(0, Number(plan.qty || 0)) / totalMeters)));
        if (!xinlanIsExecutionFactPlan(plan)) {
          plan.beamOutputQty = Math.max(0, count);
          plan.beamDemandBasis = xinlanBeamDemandFromHistory({ order: plan.order || chain.order, product: plan.product || chain.product, spec: plan.spec || chain.spec, qty: Number(plan.qty || 0) });
        }
        remain -= count;
      });
    }
    if (!total) dyes.filter((plan) => !xinlanIsExecutionFactPlan(plan)).forEach((plan) => {
      plan.beamOutputQty = 0;
      plan.beamDemandBasis = xinlanBeamDemandFromHistory({ order: plan.order || chain.order, qty: Number(plan.qty || 0) });
    });
    return { totalQty: total, chainDemand: chain.beamDemandBasis, weaves, dyes };
  }
  window.XinlanBeamDemandBridge = {
    calculate: xinlanBeamDemandFromHistory,
    syncChain: xinlanSyncChainBeamDemand,
    baseline: () => xinlanBeamMetersBaseline,
    pick: xinlanBeamMetersPick,
  };

  E.forEach((chain) => xinlanEnsureMergedWeaveBranches(chain));
  window.XinlanMasterData?.registerPlanData({ plans: A, chains: E, orders: O });
  const I = [],
    Q = [];
  window.XinlanMasterData?.registerCalendarExceptions(I.map((row,index)=>({
    id:`CAL-BASE-${String(index+1).padStart(3,"0")}`,
    machineId:row.machine,
    start:`${row.start} 00:00`,
    end:`${H(W(j(row.start),row.duration))} 00:00`,
    type:row.label,
    exceptionKind:row.kind || "planned",
    action:row.planningRule || (row.kind === "dynamic" ? "动态异常影响待处理" : "排产计算自动避让"),
    source:row.source || "计划排产基线",
    reportedAt:row.reportedAt || "",
    active:true
  })));
  function j(e) {
    if (!e) return null;
    const text = /^\d{4}-\d{2}-\d{2}$/.test(String(e)) ? String(e) : new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"}).format(xinlanDeliveryDeadline(e));
    const [t, a, s] = text.split("-").map(Number);
    return new Date(t, a - 1, s);
  }
  function R(e, t = !1) {
    const a = e.getFullYear(),
      s = String(e.getMonth() + 1).padStart(2, "0"),
      i = String(e.getDate()).padStart(2, "0");
    return t ? `${a}/${s}/${i}` : `${s}/${i}`;
  }
  function H(e) {
    return `${e.getFullYear()}-${String(e.getMonth() + 1).padStart(2, "0")}-${String(e.getDate()).padStart(2, "0")}`;
  }
  function W(e, t) {
    const a = new Date(e);
    return (a.setDate(a.getDate() + t), a);
  }
  function Z(e, a) {
    return Math.round((j(e) - j(a)) / t);
  }
  function xinlanDeliveryDeadline(value) {
    const text=String(value||'').trim().replaceAll('/','-').replace(' ','T');
    if(!text)return new Date(NaN);
    return new Date(/^\d{4}-\d{2}-\d{2}$/.test(text)?`${text}T00:00:00+08:00`:
      /(?:Z|[+-]\d{2}:?\d{2})$/i.test(text)?text:`${text}+08:00`);
  }
  function xinlanSchemeDeliveryTiming(tasks, due) {
    const ends=tasks.map(plan=>plan.ganttEndAt?new Date(plan.ganttEndAt):xinlanGanttEndDate(plan))
      .filter(date=>date&&!Number.isNaN(date.getTime()));
    const finish=ends.length?new Date(Math.max(...ends.map(date=>date.getTime()))):null;
    const deadline=xinlanDeliveryDeadline(due);
    return {
      finishText:finish?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(finish):'—',
      buffer:finish&&!Number.isNaN(deadline.getTime())?Math.floor((deadline-finish)/864e5):null
    };
  }
  function K(e) {
    return e.start ? H(W(j(e.start), e.duration - 1)) : "";
  }
  function J(e) {
    const plan = e && typeof e === "object" ? e : null;
    const status = plan ? plan.status : e;
    // 后端"生成链路"先落 TRIAL 方案（时窗已算出但未锁资源），正式排产确认后才转 CONFIRMED，
    // 不能和确认后的正式计划显示成同一个"已排产"。
    if (plan && status === "scheduled" && plan.backendPlanStatus === "TRIAL") return "待正式排产";
    return (
      {
        unscheduled: "待排产",
        scheduled: "已排产",
        locked: "已排产",
        running: "生产中",
        completed: "已完成",
      }[status] || status
    );
  }
  function xinlanStatusPill(e) {
    const trial = e && e.status === "scheduled" && e.backendPlanStatus === "TRIAL" ? " trial" : "";
    return `<span class="status-pill ${e?.status || ""}${trial}">${J(e)}</span>`;
  }
  function F(e) {
    return String(e ?? "").replace(
      /[&<>"']/g,
      (e) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[e],
    );
  }
  // 演示期遗留的"机台号→轴型"硬编码表已废弃：真实机台是数字编码，那张表永不命中，
  // 命中不了又会退化成按工序/数量编一个 JZ-2xx 出来，导致轴型显示、一致性提示和台账空轴候选全部失真。
  const xinlanBeamTypeMissing = "轴型待维护";
  function xinlanRealBeamValue(e) {
    const t = String(e ?? "").trim();
    return !t || /待分配|待预占|待生成|待维护|未提供|不适用|^—+$/.test(t) ? "" : t;
  }
  function xinlanBeamTypeFromLedger(e) {
    const code = xinlanRealBeamValue(e);
    if (!code) return "";
    const ledger = window.XinlanMasterData?.getBeams?.() || [];
    return xinlanRealBeamValue(ledger.find((row) => xinlanRealBeamValue(row.code) === code)?.type);
  }
  function G(e) {
    const own =
      xinlanRealBeamValue(e?.dyeResources?.beam_output?.beam_type) ||
      xinlanBeamTypeFromLedger(e?.beam) ||
      xinlanRealBeamValue(e?.beamType);
    if (own) return own;
    if ("织造" !== e?.process) return "";
    const chain = ne(e);
    if (xinlanRealBeamValue(chain?.beamType)) return xinlanRealBeamValue(chain.beamType);
    return (chain?.dyeIds || [])
      .map((id) => A.find((item) => item.id === id))
      .filter(Boolean)
      .map((plan) => xinlanRealBeamValue(plan.dyeResources?.beam_output?.beam_type) || xinlanBeamTypeFromLedger(plan.beam))
      .find(Boolean) || "";
  }
  function V(e) {
    const code = String(e ?? "").trim();
    if (!code) return xinlanBeamTypeMissing;
    return (
      { "JZ-220": "2.2米轴型", "JZ-230": "2.3米轴型", "JZ-250": "2.5米轴型" }[
        code
      ] || code
    );
  }
  function Y(e) {
    return Math.max(0, Math.round(Number(e) || 0));
  }
  function X(e) {
    const backend = e.dyeResources;
    if (backend?.source === "DATABASE" && e.process !== "织造") {
      const totals = backend.totals || {};
      const items = (backend.yarns || []).map((item) => {
        const required = Number(item.required_qty);
        const known = item.requirement_known === true && Number.isFinite(required);
        const stock = Number(item.stock_qty || 0);
        const leftover = Number(item.leftover_qty || 0);
        const inbound = Number(item.inbound_qty || 0);
        const picked = Number(item.picked_qty || 0);
        const reserved = Number(item.reserved_qty || 0);
        const net = Number(item.net_available_qty || 0);
        const shortage = known ? Number(item.shortage_qty ?? Math.max(0, required - net)) : 0;
        // 折单耗 = 需求定额 ÷ 批次数量，后端全精度回传，页面固定两位小数展示
        const quantityPer = Number(item.quantity_per);
        // 判定用后端 has_shortage：折单耗取整产生的极小残差（如 0.004KG）不算缺口
        const shortFlag = known && item.has_shortage === true;
        const coverage = known && required > 0
          ? Math.round(Number(item.coverage_rate ?? Math.min(100, (net / required) * 100)))
          : 0;
        return {
          code: item.material_code || "物料编码待同步",
          name: item.material_name || "物料名称待同步",
          spec: item.specification || item.roles?.join("、") || "规格待维护",
          source: "订单工艺卡原纱 / WMS 实物库存（入库−出库）",
          required: known ? required : 0,
          requirementKnown: known,
          quantityPer: Number.isFinite(quantityPer) ? quantityPer : null,
          unit: item.quantity_unit || "kg",
          stock,
          leftover,
          inbound,
          picked,
          reserved,
          net,
          shortage,
          coverage,
          status: known ? (shortFlag ? "库存不足" : "已齐套") : "需求定额未提供",
          statusClass: known ? (shortFlag ? (coverage >= 80 ? "warn" : "bad") : "ok") : "warn",
          arrival: item.data_status || "到货时间待同步",
        };
      });
      const requiredKnown = totals.requirement_known === true;
      const totalRequired = requiredKnown ? Number(totals.required_qty || 0) : 0;
      const net = Number(totals.net_available_qty || 0);
      const shortage = requiredKnown ? Math.max(0, Number(totals.shortage_qty || 0)) : 0;
      const shortFlag = requiredKnown && totals.has_shortage === true;
      const calculatedRate = requiredKnown && totalRequired > 0
        ? Math.round(Number(totals.coverage_rate ?? Math.min(100, ((totalRequired - shortage) / totalRequired) * 100)))
        : 0;
      return {
        items,
        totals: {
          required: totalRequired,
          stock: Number(totals.stock_qty || 0),
          leftover: Number(totals.leftover_qty || 0),
          inbound: Number(totals.inbound_qty || 0),
          picked: Number(totals.picked_qty || 0),
          reserved: Number(totals.reserved_qty || 0),
          net,
          shortage,
        },
        calculatedRate,
        resultClass: requiredKnown ? (!shortFlag ? "ok" : calculatedRate >= 80 ? "warn" : "bad") : "warn",
        resultText: requiredKnown ? (!shortFlag ? "全部齐套" : calculatedRate >= 80 ? "部分齐套" : "物料不齐套") : "需求定额待维护",
        lockText: requiredKnown ? (!shortFlag ? "排产供给满足" : "计划缺口已纳入预警") : "缺少逐项需求定额，暂不能判定齐套",
        totalDemand: totalRequired,
        baseDemand: totalRequired,
        lossRate: "数据待同步",
      };
    }
    // 后端未提供 dye-resources 齐套明细时输出待维护状态，不再用原型定额兜底。
    return {
      items: [],
      totals: {
        required: 0,
        stock: 0,
        leftover: 0,
        inbound: 0,
        picked: 0,
        reserved: 0,
        net: 0,
        shortage: 0,
      },
      calculatedRate: 0,
      resultClass: "warn",
      resultText: "需求定额待维护",
      lockText: "缺少逐项需求定额，暂不能判定齐套",
      totalDemand: 0,
      baseDemand: 0,
      lossRate: "—",
    };
  }
  function z(e) {
    const t = X(e);
    const head = `<div class="resource-explain-head"><div><div class="resource-explain-title">${"织造" === e.process ? "物料齐套校验说明" : "纱线齐套校验说明"}</div><div class="resource-explain-sub">${"织造" === e.process ? "按订单工艺卡指定原纱逐项计算可用量" : "按订单工艺卡原纱清单逐项核算经纱和纬纱"}，并结合合格现货、可复用筒脚料、采购保障和正式排产预占滚动计算。</div></div><span class="resource-result-tag ${t.resultClass}">${t.resultText}${t.totals.required ? " · " + t.calculatedRate + "%" : ""}</span></div>`;
    if (!t.items.length)
      return `<div class="resource-explain material-allocation">\n    ${head}\n    <div class="resource-rule"><b>数据说明：</b>后端尚未提供该批次的逐项物料需求定额与可用量明细，暂时无法给出齐套率与缺口结论；补齐需求定额、现货、筒脚料、采购保障与正式排产预占数据后，本面板将逐项核算并给出最早补齐时间。</div>\n  </div>`;
    return `<div class="resource-explain material-allocation">\n    ${head}\n    <div class="resource-step-grid">
\n      <div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>批次需求测算</div><div class="resource-kv"><span>批次数量</span><b>${e.qty.toLocaleString()} 米</b><span>订单工艺卡需求</span><b>${t.baseDemand.toLocaleString()} kg</b><span>工艺损耗率</span><b>${t.lossRate}%</b><span>锁定需求量</span><b>${t.totalDemand.toLocaleString()} kg</b></div></div>\n      <div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>可供量构成</div><div class="resource-kv"><span>合格现货</span><b>${t.totals.stock.toLocaleString()} kg</b><span>合格筒脚料</span><b>${t.totals.leftover.toLocaleString()} kg</b><span>周期内采购保障</span><b>${t.totals.inbound.toLocaleString()} kg</b><span>本单已领料</span><b>${t.totals.picked.toLocaleString()} kg</b><span>他单开放预占</span><b>${t.totals.reserved.toLocaleString()} kg</b></div></div>\n      <div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>齐套与锁定结论</div><div class="resource-kv"><span>本批次净可用</span><b>${t.totals.net.toLocaleString()} kg</b><span>需求缺口</span><b class="${t.totals.shortage ? "bad" : "ok"}">${t.totals.shortage.toLocaleString()} kg</b><span>综合齐套率</span><b class="${t.resultClass}">${t.calculatedRate}%</b><span>锁定结论</span><b class="${t.totals.shortage ? "bad" : "ok"}">${t.lockText}</b></div></div>\n    </div>\n    <div class="resource-summary-row"><div class="resource-summary-item"><span>锁定需求</span><b>${t.totals.required.toLocaleString()} kg</b></div><div class="resource-summary-item"><span>现货＋筒脚料</span><b>${(t.totals.stock + t.totals.leftover).toLocaleString()} kg</b></div><div class="resource-summary-item"><span>采购保障</span><b>${t.totals.inbound.toLocaleString()} kg</b></div><div class="resource-summary-item"><span>本单已领</span><b>${t.totals.picked.toLocaleString()} kg</b></div><div class="resource-summary-item"><span>他单开放预占</span><b>${t.totals.reserved.toLocaleString()} kg</b></div><div class="resource-summary-item"><span>最终缺口</span><b class="${t.totals.shortage ? "bad" : "ok"}">${t.totals.shortage.toLocaleString()} kg</b></div></div>\n    <div class="material-formula"><b>计算口径：</b>单项净可用量 ＝ 合格现货 ＋ 合格筒脚料 ＋ 本单已领料 − 他单开放预占 ＋ 计划开工前可到货数量；单项齐套量 ＝ min（单项需求量，单项净可用量）；综合齐套率 ＝ Σ单项齐套量 ÷ Σ单项需求量。</div>\n    <div class="resource-table-wrap"><div class="resource-table-title">${"织造" === e.process ? "逐项物料齐套明细" : "逐项纱线齐套明细"} <span class="resource-table-note">排产按最迟到仓约束核算现货、采购计划到货与供应承诺；生产开工前校验实际齐套</span></div><table class="resource-detail-table"><thead><tr><th style="width:10%">物料编码</th><th style="width:15%">物料 / 规格</th><th style="width:9%">需求量</th><th style="width:9%">合格现货</th><th style="width:8%">筒脚料</th><th style="width:9%">采购保障</th><th style="width:8%">本单已领</th><th style="width:9%">他单开放预占</th><th style="width:9%">净可用</th><th style="width:8%">缺口</th><th style="width:8%">覆盖率</th><th>结论 / 最早补齐</th></tr></thead><tbody>${t.items.map((e) => `<tr class="${e.shortage ? (e.coverage >= 80 ? "warn-row" : "short-row") : ""}"><td><span class="resource-code">${F(e.code)}</span><div class="material-source">${F(e.source)}</div></td><td><b>${F(e.name)}</b><div class="material-source">${F(e.spec)}</div></td><td class="resource-number">${e.requirementKnown === false ? "—" : e.required.toLocaleString() + " kg"}${e.quantityPer != null ? `<div class="material-source">折单耗 ${e.quantityPer.toFixed(2)} ${e.unit}/米</div>` : ""}</td><td class="resource-number">${e.stock.toLocaleString()} kg</td><td class="resource-number">${e.leftover.toLocaleString()} kg</td><td class="resource-number">${e.inbound.toLocaleString()} kg</td><td class="resource-number">${e.picked.toLocaleString()} kg</td><td class="resource-number">${e.reserved.toLocaleString()} kg</td><td class="resource-number">${e.net.toLocaleString()} kg</td><td class="resource-number" style="color:${e.shortage ? "#f56c6c" : "#67c23a"};font-weight:650">${e.shortage ? e.shortage.toLocaleString() : "0"} kg</td><td><div class="resource-cover"><div class="resource-cover-track"><div class="resource-cover-bar ${"bad" === e.statusClass ? "bad" : "warn" === e.statusClass ? "warn" : ""}" style="width:${e.coverage}%"></div></div><span>${e.coverage}%</span></div></td><td><span class="resource-candidate-status ${e.statusClass}">${e.status}</span><div class="material-source">${e.shortage ? `预计 ${e.arrival} 补齐；排产计算后跟踪采购入库` : "当前排产供给可满足"}</div></td></tr>`).join("")}</tbody></table></div>\n    <div class="resource-rule ${t.totals.shortage ? "danger" : ""}"><b>排产规则：</b>${t.totals.shortage ? `当前供应仍缺 ${t.totals.shortage.toLocaleString()} kg，系统允许正式排产并将缺口、建议采购量和最迟到仓时间推送采购与库存预警；生产开工前必须完成实际齐套。` : "当前供应可保障；正式排产时锁定可用现货，并固化未到货部分的最迟到仓约束，生产开工前再校验实际齐套。"}</div>\n  </div>`;
  }
  function xinlanReedRequirement(plan, chain = null, scheme = null) {
    const order = plan?.order || chain?.order || scheme?.order || "",
      sourceOrder = O.find((row) => row.order === order),
      assignedCodes = xinlanConcreteResourceCodes(plan?.reed),
      assignedRow = assignedCodes.length ? window.XinlanMasterData?.getReed?.(assignedCodes[0]) : null,
      cardSpec = String(
        sourceOrder?.techCard?.reedSpec ||
          scheme?.techCard?.reedSpec ||
          chain?.techCardReedSpec ||
          plan?.techCardReedSpec ||
          plan?.reedSpec ||
          "",
      ).trim(),
      spec = cardSpec || String(assignedRow?.spec || "").trim(),
      executionAssigned = xinlanIsExecutionFactPlan(plan) && assignedCodes.length > 0;
    return {
      known: Boolean(spec),
      spec: spec || (executionAssigned ? `${assignedCodes.join("、")}（正式任务已分配）` : "工艺卡缺少钢筘规格"),
      source: cardSpec ? "技术工艺卡" : assignedRow?.spec ? "正式任务已分配钢筘台账" : executionAssigned ? "正式任务实际分配" : "工艺卡待补充",
      executionAssigned,
      assignedCodes,
    };
  }
  // 钢筘规格显示口径（2026-09-22 确认）：幅宽(米) · 筘号# · 穿入数。
  // requiredSpec 是台账规格串（如 11.45-244），资源匹配必须用它；展示另走这一份。
  function xinlanReedSpecDisplay(spec) {
    const text = String(spec || "").trim();
    if (!text) return "";
    const row = (window.XinlanMasterData?.getReeds?.() || []).find((item) => String(item?.spec || "").trim() === text),
      parts = text.match(/^(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)$/),
      combNo = String(row?.combNo ?? parts?.[1] ?? "").trim(),
      width = Number(row?.width ?? parts?.[2]),
      dents = (Array.isArray(row?.endsPerDentOptions) ? row.endsPerDentOptions : []).map(Number).filter(Number.isFinite);
    return [
      Number.isFinite(width) && width > 0 ? `${Number((width / 100).toFixed(2))}米` : "",
      combNo ? `${combNo}#` : "",
      dents.length ? `${dents.join("/")}穿` : "",
    ].filter(Boolean).join(" · ") || text;
  }
  function xinlanReedPolicy() {
    const root = window.XinlanModuleRegistry?.getHost?.("system-settings")?.shadowRoot,
      read = (id, fallback) => {
        const value = root?.getElementById?.(id)?.value ?? document.getElementById(id)?.value;
        const number = Number(value);
        return Number.isFinite(number) && number >= 0 ? number : fallback;
      };
    return {
      threadingLeadHours: read("reedThreadingLeadHours", 2),
      turnaroundHours: read("reedTurnaroundHours", 2),
    };
  }
  // 交接参数优先使用后端返回的有效值。后端区分明确配置 0 与缺失配置，
  // 缺失时使用系统默认 8/4 小时；前端保留同一兜底，兼容旧接口数据。
  function xinlanHandoverPolicy(plan) {
    const downstream = plan?.dyeResources?.downstream || {},
      process = plan?.dyeResources?.process || {},
      defaultPreparationMinutes = 8 * 60,
      defaultTransferMinutes = 4 * 60,
      rawPreparation = downstream.preparation_minutes ?? process.preparation_effective_minutes ?? process.preparation_minutes,
      rawTransfer = downstream.handover_buffer_minutes ?? downstream.min_transfer_minutes,
      preparationNumber = Number(rawPreparation),
      transferNumber = Number(rawTransfer),
      preparationConfigured = Number.isFinite(preparationNumber) && preparationNumber >= 0,
      transferConfigured = Number.isFinite(transferNumber) && transferNumber >= 0,
      preparationMinutes = preparationConfigured ? preparationNumber : defaultPreparationMinutes,
      transferMinutes = transferConfigured ? transferNumber : defaultTransferMinutes;
    return {
      preparationMinutes,
      transferMinutes,
      preparationSource: downstream.preparation_source || process.preparation_source || (preparationConfigured ? "配置值" : "系统默认值"),
      transferSource: downstream.handover_buffer_source || (transferConfigured ? "配置值" : "系统默认值"),
      totalMinutes: preparationMinutes + transferMinutes,
    };
  }
  function xinlanMinutesText(minutes) {
    if (!Number.isFinite(Number(minutes))) return "待维护";
    const value = Number(minutes);
    return value % 60 === 0 ? `${value / 60} 小时` : `${value} 分钟`;
  }
  function xinlanHandoverText(minutes, source) {
    return `${xinlanMinutesText(minutes)} · ${source || "参数来源待确认"}`;
  }
  function xinlanReedDateTime(value, fallbackTime = "08:00") {
    if (!value) return null;
    if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : new Date(value);
    let text = String(value).trim().replaceAll("/", "-").replace("T", " ");
    if (!text) return null;
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) text += ` ${fallbackTime}`;
    const match = text.match(/^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{1,2}):(\d{1,2}))?/);
    if (!match) return null;
    return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), Number(match[4] || fallbackTime.split(":")[0] || 0), Number(match[5] || fallbackTime.split(":")[1] || 0), 0, 0);
  }
  function xinlanReedFormatDateTime(value) {
    const date = value instanceof Date ? value : xinlanReedDateTime(value);
    if (!date || Number.isNaN(date.getTime())) return "—";
    return `${date.getFullYear()}/${String(date.getMonth() + 1).padStart(2, "0")}/${String(date.getDate()).padStart(2, "0")} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  }
  function xinlanIsOutsourceWeave(plan) {
    if (!plan) return false;
    const machineName = plan.machine ? me(plan.machine)?.name || "" : "",
      text = [plan.workshop, plan.process, plan.notes, plan.source, plan.supplier, plan.machine, machineName].filter(Boolean).join(" ");
    return /外协|委外/.test(text);
  }
  function xinlanReedOccupationWindow(plan) {
    if (!plan?.start || xinlanIsOutsourceWeave(plan)) return { known: false, external: xinlanIsOutsourceWeave(plan) };
    const policy = xinlanReedPolicy(),
      weaveStart = xinlanGanttStartDate(plan) || xinlanReedDateTime(plan.start, "08:00"),
      threadingStart = weaveStart ? new Date(weaveStart.getTime() - policy.threadingLeadHours * 3600e3) : null,
      plannedFinish = xinlanGanttEndDate(plan) || xinlanReedDateTime(K(plan), "18:00"),
      actualDownText = plan.actualOffMachineAt || plan.actualDownMachineAt || plan.downMachineAt || plan.actualMachineOffAt || plan.reedReleaseAt || "",
      actualDown = actualDownText ? xinlanReedDateTime(actualDownText, "18:00") : null,
      releaseBase = actualDown || plannedFinish,
      releaseAt = releaseBase ? new Date(releaseBase.getTime() + policy.turnaroundHours * 3600e3) : null;
    return {
      known: Boolean(threadingStart && releaseAt),
      external: false,
      threadingStart,
      weaveStart,
      plannedFinish,
      actualDown,
      releaseBase,
      releaseAt,
      startText: xinlanReedFormatDateTime(threadingStart),
      weaveStartText: xinlanReedFormatDateTime(weaveStart),
      finishText: xinlanReedFormatDateTime(plannedFinish),
      downText: actualDown ? xinlanReedFormatDateTime(actualDown) : "按计划下机时间",
      releaseText: xinlanReedFormatDateTime(releaseAt),
      policy,
    };
  }
  function xinlanReedWindowsOverlap(left, right) {
    if (!left?.known || !right?.known) return false;
    return left.threadingStart < right.releaseAt && right.threadingStart < left.releaseAt;
  }
  function xinlanPlanReedSpec(plan) {
    return xinlanReedRequirement(plan, plan?.linkId ? E.find((row) => row.id === plan.linkId) : null).spec;
  }
  function xinlanReedReservationEligible(other, plan) {
    if (!other || other.id === plan?.id || other.process !== "织造" || xinlanIsOutsourceWeave(other) || !other.start) return false;
    if (other.hardReserved || other.status === "locked" || other.status === "running" || other.taskStage === "linkedScheduled" || other.taskStage === "running") return true;
    return Boolean(plan?.linkId && other.linkId === plan.linkId);
  }
  // 与后端 resource.BEAM_FREE_STATUS / readiness.RESOURCE_FREE_STATUS 同一份空闲口径。
  const XINLAN_REED_FREE_STATUS = ["AVAILABLE", "READY", "空闲", "可用"];
  function U(plan, chain = null, scheme = null) {
    const requirement = xinlanReedRequirement(plan, chain, scheme),
      master = window.XinlanMasterData,
      // 不能用 findReeds：它的规格键是「幅宽米|筘号#|穿入数」，而台账规格串（11.45-244）算不出这个键，
      // 会让每个规格都命中全部台账行（原来显示「可用 82把」）。按规格精确命中，数量取台账实数字段：
      // 总量 = inventory_qty 合计，在机 = in_machine_qty 合计（与钢筘管理页同口径），空闲 = 总量 − 在机。
      rows = requirement.known ? (master?.getReeds?.() || []).filter((row) => String(row?.spec || "").trim() === requirement.spec) : [],
      total = rows.reduce((sum, row) => sum + Math.max(0, Number(row?.inventoryQty || 0)), 0),
      inMachine = rows.reduce((sum, row) => sum + Math.max(0, Number(row?.inMachineQty || 0)), 0),
      // 正常的上织机中/维修/待检台账行不能计空闲；但 ERP 清洗迁移会留下
      // MOUNTING + in_machine_qty < inventory_qty 的状态残留。该行仍有库存，
      // 后端和钢筘管理页都按「库存 - 在机」计入可用池，前端必须使用同一口径。
      // 演示数据没有 rawStatus 字段，缺字段时按可用处理，不影响无后端场景。
      isFreeReedRow = (row) => {
        const status = String(row?.rawStatus || "").trim().toUpperCase();
        if (!status || XINLAN_REED_FREE_STATUS.includes(status)) return true;
        if (status !== "MOUNTING") return false;
        return Number(row?.inMachineQty || 0) < Number(row?.inventoryQty || 0);
      },
      freeQty = rows.reduce((sum, row) => sum + (isFreeReedRow(row) ? Math.max(0, Number(row?.inventoryQty || 0)) : 0), 0),
      mountedQty = Math.max(0, total - freeQty),
      currentFree = Math.max(0, freeQty - Math.min(inMachine, freeQty)),
      external = xinlanIsOutsourceWeave(plan),
      executionAssigned = Boolean(requirement.executionAssigned),
      usageWindow = xinlanReedOccupationWindow(plan),
      conflicts = !external && usageWindow.known
        ? A.filter((other) =>
            xinlanReedReservationEligible(other, plan) &&
            xinlanPlanReedSpec(other) === requirement.spec &&
            xinlanReedWindowsOverlap(usageWindow, xinlanReedOccupationWindow(other)),
          ).map((other) => ({
            id: other.id,
            order: other.order || "—",
            batchNo: other.batchNo || other.split || "—",
            machine: other.machine ? me(other.machine)?.name || other.machine : "待分配织机",
            window: xinlanReedOccupationWindow(other),
            // 已开工任务的钢筘可能已计入数采在机，不能再和它重复扣一次。
            executing: ["running", "completed"].includes(String(other.status || ""))
              || ["running", "completed"].includes(String(other.taskStage || ""))
              || Number(other.productionProgress || 0) > 0,
          }))
        : [],
      plannedOccupied = conflicts.length,
      executingOccupied = conflicts.filter((item) => item.executing).length,
      // 与后端一致：已开工预占与数采在机取大值去重，未开工预占全额扣减。
      windowAvailable = external
        ? 999
        : usageWindow.known
          ? Math.max(0, freeQty - Math.max(inMachine, executingOccupied) - (plannedOccupied - executingOccupied))
          : currentFree,
      requiredQty = external ? 0 : 1,
      shortage = external ? 0 : Math.max(0, requiredQty - windowAvailable),
      specCovered = requirement.known && total > 0,
      legacyExecutionReady = executionAssigned && !requirement.known,
      ready = external || legacyExecutionReady || (requirement.known && total > 0 && shortage <= 0),
      resultClass = ready ? "ok" : "bad",
      resultText = external
        ? "外协织造不占厂内钢筘"
        : legacyExecutionReady
          ? "正式任务已有实际钢筘分配"
        : !requirement.known
          ? "工艺卡缺少钢筘规格"
          : total <= 0
            ? "钢筘规格库存为0"
            : freeQty <= 0
              ? "该规格钢筘全部在上机中"
            : shortage > 0
              ? `目标时窗钢筘不足${shortage}把`
              : usageWindow.known
                ? "目标时窗钢筘可用"
                : "规格库存可用，待时窗校验",
      purchaseLatestAt = usageWindow.known ? usageWindow.startText : "待织造时窗确定";
    return {
      assigned: false,
      specKnown: requirement.known,
      spec: requirement.spec,
      specSource: requirement.source,
      executionAssigned,
      total,
      freeTotal: freeQty,
      mounted: mountedQty,
      inMachine,
      currentFree,
      occupied: plannedOccupied,
      plannedOccupied,
      free: windowAvailable,
      available: windowAvailable,
      windowAvailable,
      requiredQty,
      shortage,
      ready,
      external,
      usageWindow,
      resultClass,
      resultText,
      recommendedCode: external ? "外协资源" : `${requirement.spec}规格容量池`,
      conflicts,
      purchaseQty: shortage,
      purchaseLatestAt,
      checkMode: "spec-qty-window",
      candidates: requirement.known ? [{
        code: "不分配单把编号",
        spec: requirement.spec,
        role: "规格容量池",
        status: external ? "外协不占用" : `时窗可用 ${windowAvailable} 把`,
        cls: ready ? "ok" : "bad",
        location: "全厂钢筘规格库存",
        reason: external
          ? "外协织造不占用厂内钢筘"
          : legacyExecutionReady
            ? `正式任务已分配钢筘 ${requirement.assignedCodes.join("、")}；不因历史工艺规格字段缺失反向判阻断`
            : `库存总量${total}把，其中上机中/不可用${mountedQty}把，数采在机${inMachine}把，目标时窗已有正式预占${plannedOccupied}把`,
        inspectionStatus: "—",
      }] : [],
    };
  }
  function xinlanReedHandoverInfo(plan, chain = null, scheme = null) {
    const check = plan ? U(plan, chain, scheme) : null,
      external = Boolean(plan && xinlanIsOutsourceWeave(plan)),
      missingSpec = Boolean(plan && !check?.specKnown && !check?.executionAssigned),
      status = !plan
        ? "待生成织造任务"
        : external
          ? "外协不占厂内钢筘"
          : missingSpec
            ? "工艺卡缺少钢筘规格"
            : check.shortage > 0
              ? (check.total > 0 && check.freeTotal <= 0 ? "该规格钢筘全部上机中" : `钢筘不足 · 缺${check.shortage}把`)
              : check.usageWindow?.known
                ? "钢筘时窗可用"
                : "钢筘规格可用",
      className = !plan || missingSpec || (!external && !check?.ready) ? "bad" : "ok",
      ready = Boolean(plan && check?.ready);
    return {
      requiredSpec: check?.spec || "工艺卡缺少钢筘规格",
      requiredSpecText: xinlanReedSpecDisplay(check?.spec),
      specSource: check?.specSource || "技术工艺卡",
      requiredQty: check?.requiredQty ?? (external ? 0 : 1),
      assignedCode: external ? "外协资源" : "规格数量预占",
      recommendedCode: check?.recommendedCode || "—",
      total: check?.total || 0,
      freeTotal: check?.freeTotal || 0,
      mounted: check?.mounted || 0,
      inMachine: check?.inMachine || 0,
      currentFree: check?.currentFree || 0,
      plannedOccupied: check?.plannedOccupied || 0,
      available: check?.windowAvailable || 0,
      shortage: check?.shortage || 0,
      status,
      className,
      ready,
      matched: ready,
      external,
      usageWindow: check?.usageWindow || { known: false },
      conflicts: check?.conflicts || [],
      purchaseQty: check?.purchaseQty || 0,
      purchaseLatestAt: check?.purchaseLatestAt || "待织造时窗确定",
      candidates: check?.candidates || [],
      handover: external
        ? "外协织造不占用厂内钢筘"
        : ready
          ? check?.usageWindow?.known
            ? `钢筘占用 ${check.usageWindow.startText} 至 ${check.usageWindow.releaseText}`
            : "联动排产确定织造时窗后再次校验钢筘容量"
          : missingSpec
            ? "补充工艺卡钢筘规格后重新检查"
            : check?.total <= 0
              ? `建议采购${Math.max(1, check?.requiredQty || 1)}把，最晚到货${check?.purchaseLatestAt || "待织造时窗确定"}`
              : `时窗缺口${check?.shortage || 0}把；调整时窗、拆批错峰或建议采购，最晚到货${check?.purchaseLatestAt || "待织造时窗确定"}`,
    };
  }
  function _(plan) {
    const check = U(plan),
      machine = me(plan.machine),
      window = check.usageWindow,
      conflictRows = check.conflicts.length
        ? check.conflicts.map((row) => `<tr><td>${F(row.order)}</td><td>${F(row.batchNo)}</td><td>${F(row.machine)}</td><td>${F(row.window.startText)}</td><td>${F(row.window.releaseText)}</td><td><span class="resource-candidate-status bad">占用1把</span></td></tr>`).join("")
        : `<tr><td colspan="6">目标时窗内没有其他正式钢筘预占。</td></tr>`;
    return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">钢筘规格数量与时窗校验</div><div class="resource-explain-sub">产品工艺卡绑定钢筘规格；库存总量包含在机钢筘，数采反馈当前在机数量。正式排产按规格数量预占，不分配单把钢筘编号。</div></div><span class="resource-result-tag ${check.resultClass}">${F(check.resultText)}</span></div>
  <div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>工艺与需求</div><div class="resource-kv"><span>工艺环节</span><b>${F(plan.process)}</b><span>计划机台</span><b>${machine ? F(machine.name) : "待分配"}</b><span>要求规格</span><b>${F(check.spec)}</b><span>本任务需求</span><b>${check.requiredQty} 把</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>实时库存</div><div class="resource-kv"><span>库存总量</span><b>${check.total} 把</b><span>数采在机</span><b>${check.inMachine} 把</b><span>当前空闲</span><b class="${check.currentFree >= check.requiredQty ? "ok" : "bad"}">${check.currentFree} 把</b><span>数据口径</span><b>库存总量 − 数采在机</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>目标时窗</div><div class="resource-kv"><span>占用开始</span><b>${window.known ? F(window.startText) : "待织造时窗确定"}</b><span>释放时间</span><b>${window.known ? F(window.releaseText) : "待下机反馈/计划确定"}</b><span>其他计划预占</span><b>${check.plannedOccupied} 把</b><span>时窗可用</span><b class="${check.shortage ? "bad" : "ok"}">${check.windowAvailable} 把${check.shortage ? ` · 缺${check.shortage}把` : ""}</b></div></div></div>
  <div class="resource-table-wrap"><div class="resource-table-title">目标时窗内钢筘占用 <span class="resource-table-note">占用范围＝穿综提前时间 + 织造时间 + 下机周转缓冲</span></div><table class="resource-detail-table"><thead><tr><th>订单</th><th>批次</th><th>织机</th><th>占用开始</th><th>预计释放</th><th>占用</th></tr></thead><tbody>${conflictRows}</tbody></table></div><div class="resource-rule ${check.shortage ? "danger" : "info"}"><b>正式排产规则：</b>${check.external ? "外协织造不占用厂内钢筘。" : check.shortage ? `钢筘属于硬约束，当前方案禁止正式排产。规格${F(check.spec)}需求${check.requiredQty}把，目标时窗可用${check.windowAvailable}把，缺口${check.shortage}把；可调整织造时窗、拆批错峰或建议采购${check.shortage}把，建议最晚到货${F(check.purchaseLatestAt)}。` : `目标时窗钢筘数量满足。正式排产后按规格数量形成时窗预占；撤销排产、更换织机或调整时窗时先释放旧预占，收到实际下机反馈后按周转缓冲重新计算释放时间。`}</div></div>`;
  }
  window.XinlanReedCapacityCheck = (plan, chain = null, scheme = null) => U(plan, chain, scheme);
  window.XinlanReedHandoverInfo = (plan, chain = null, scheme = null) => xinlanReedHandoverInfo(plan, chain, scheme);
  function ee(e, t, a, s) {
    if (!e || !a) return !1;
    const i = j(e),
      n = W(i, t - 1),
      d = j(a);
    return i <= W(d, s - 1) && d <= n;
  }
  // 甘特条与「锁定前资源校验」必须共用这一套设备时窗重叠判定：按真实起止时刻比较，
  // 前一条的完工时刻＝后一条的开工时刻（首尾相接）不算冲突。两处口径一旦分家，
  // 就会出现「甘特图没冲突、校验卡片报冲突」的同页矛盾。
  function xinlanPlansOverlapInTime(plan, other) {
    if (!plan?.machine || !other || other.id === plan.id) return false;
    if (!xinlanTaskOccupiesMachine(other)) return false;
    if (other.machine !== plan.machine || !other.start || !xinlanWorkshopVisiblePlan(other)) return false;
    // 排产引擎与就绪性都按生产片段判定设备占用：任务时窗跨班次/停产日会被切成
    // 多段，生成器还会主动把任务绕开同设备其他任务的片段。这里若按整段时窗比对，
    // 「片段已绕开、仅整段窗重叠」的正常方案会被误报成设备时间冲突（J2 跨日任务）。
    // 任一侧没有片段数据（旧任务、页面试算行）时，该侧退回整段窗，与后端把
    // HELD 预占按整段窗比对任务片段的口径一致。
    const windowsOf = (item) => {
      const segments = xinlanGanttNormalizedSegments(item);
      if (segments.length) return segments;
      const from = xinlanGanttStartDate(item), to = xinlanGanttEndDate(item);
      return from && to && to > from ? [{ start: from, end: to }] : [];
    };
    const own = windowsOf(plan), theirs = windowsOf(other);
    return own.some((left) => theirs.some((right) => left.start < right.end && left.end > right.start));
  }
  function xinlanTaskOccupiesMachine(plan) {
    if (!plan || ["unscheduled", "cancelled", "completed"].includes(plan.status)) return false;
    // 已持久化任务以数据库 HELD 为准；本地试算仍需检查候选时窗。
    // 保守兼容旧接口，不能把所有 TRIAL 一律视为无占用。
    return plan.source !== "backend" || plan.backendMachineReservationHeld !== false;
  }
  window.XinlanTaskOccupiesMachine = xinlanTaskOccupiesMachine;
  // 校验卡片里的时窗文案：有精确时分的计划带上时分，跟甘特条对齐；
  // 只有日期（老数据、时窗待定）时退回按天，不编造时分。
  function xinlanPlanWindowText(plan) {
    if (!plan?.start) return "";
    if (!plan.ganttStartAt) return `${plan.start.replaceAll("-", "/")}至${K(plan).replaceAll("-", "/")}`;
    const start = xinlanGanttStartDate(plan),
      end = xinlanGanttEndDate(plan);
    if (!start || !end) return `${plan.start.replaceAll("-", "/")}至${K(plan).replaceAll("-", "/")}`;
    return `${xinlanFormatGanttDateTime(start)} 至 ${xinlanFormatGanttDateTime(end)}`;
  }
  function te(e) {
    const t = "fixed" === e.deviceMode,
      a = me(e.machine),
      s = !!a,
      i = !!e.start,
      n =
        s && i
          ? A.filter((t) => xinlanPlansOverlapInTime(e, t))
          : [],
      d =
        s && i
          ? I.filter(
              (t) =>
                t.machine === e.machine &&
                ee(e.start, e.duration, t.start, t.duration),
            )
          : [],
      r = xinlanCandidateMachines(e),
      c = r.filter((e) => !a || e.id !== a.id).slice(0, 4),
      o = !!e.machine && !a,
      l = s
        ? i
          ? n.length || d.length || e.conflict
            ? "bad"
            : "ok"
          : "warn"
        : t
          ? "bad"
          : "warn";
    return {
      current: a,
      assigned: s,
      timePlanned: i,
      planConflicts: n,
      maintConflicts: d,
      alternatives: c,
      candidates: r,
      resultClass: l,
      resultText: s
        ? i
          ? "bad" === l
            ? "设备时间冲突"
            : t
              ? "固定设备时窗可用"
              : "系统选定设备时窗可用"
          : t
            ? "固定设备已确认，时间待排"
            : "系统已推荐设备，时间待排"
        : t
          ? o
            ? "固定设备编码无效"
            : "固定设备待维护"
          : "候选设备待排产",
      invalidMachine: o,
      mode: t ? "fixed" : "candidate",
    };
  }
  function ae(e) {
    const t = te(e),
      a =
        [
          ...t.planConflicts.map((e) => `${e.id}（${xinlanPlanWindowText(e)}）`),
          ...t.maintConflicts.map(
            (e) =>
              `${e.label}（${e.start.replaceAll("-", "/")}起${e.duration}天）`,
          ),
        ].join("；") || "无",
      s = t.assigned
        ? t.timePlanned
          ? "bad" === t.resultClass
            ? "调整时窗或处理设备异常"
            : "可正式排产"
          : t.mode === "fixed"
            ? "联动排产安排固定设备时窗"
            : "联动排产确定最终设备与时窗"
        : t.mode === "fixed"
          ? "维护工艺卡固定设备"
          : "维护候选设备范围",
      i = (t.current ? [t.current] : []).concat(t.alternatives);
    return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">${"fixed" === t.mode ? "固定工艺设备与时间窗校验" : "非固定工艺候选设备与时间窗校验"}</div><div class="resource-explain-sub">${"fixed" === t.mode ? "工艺卡指定设备作为硬约束，联动排产仅安排该设备上的时间窗口。" : "工艺卡给出设备能力和候选范围，链路展示系统推荐；联动排产根据产能、日历、连续生产及交期约束确定最终设备与时间。"}</div></div><span class="resource-result-tag ${t.resultClass}">${t.resultText}</span></div><div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>工艺要求</div><div class="resource-kv"><span>要求工艺</span><b>${F(e.process)}</b><span>目标车间</span><b>${F(e.workshop || "工艺允许范围")}</b><span>批次数量</span><b>${e.qty.toLocaleString()} 米</b><span>标准周期</span><b>${e.duration} 天</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>${"fixed" === t.mode ? "固定设备" : "候选与推荐"}</div><div class="resource-kv"><span>${"fixed" === t.mode ? "工艺指定" : "系统推荐"}</span><b class="${t.assigned ? "ok" : "warn"}">${t.current ? F(t.current.name) : e.suggestedMachine && me(e.suggestedMachine) ? F(me(e.suggestedMachine).name) : "待推荐"}</b><span>候选数量</span><b>${t.candidates.length} 台</b><span>设备能力</span><b>${t.current ? F(t.current.type) : "按工艺卡筛选"}</b><span>数据来源</span><b>${F(e.deviceSource || "技术工艺卡")}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>联动排产</div><div class="resource-kv"><span>计划时窗</span><b>${e.start ? xinlanPlanWindowText(e) : "联动排产时确定"}</b><span>冲突对象</span><b class="${"bad" === t.resultClass ? "bad" : "ok"}">${F(a)}</b><span>校验结果</span><b class="${t.resultClass}">${t.resultText}</b><span>处理动作</span><b>${s}</b></div></div></div><div class="resource-table-wrap"><div class="resource-table-title">${"fixed" === t.mode ? "固定设备及变更参考" : "工艺允许的候选设备"} <span class="resource-table-note">${"fixed" === t.mode ? "固定设备不由联动排产自动更换" : "联动排产可在候选池中择优选择"}</span></div><table class="resource-detail-table"><thead><tr><th style="width:14%">角色</th><th style="width:18%">设备</th><th style="width:18%">车间</th><th style="width:16%">能力类型</th><th style="width:14%">设备状态</th><th>本批次判断</th></tr></thead><tbody>${
      i.length
        ? i
            .map((e, a) => {
              const s = t.current && e.id === t.current.id;
              return `<tr><td>${s ? ("fixed" === t.mode ? "固定设备" : "当前推荐") : "fixed" === t.mode ? `变更参考${a + 1}` : "standby" === e.status ? "备用待机" : e.workshop === t.current?.workshop ? "同车间兼容" : "跨车间兼容"}</td><td><span class="resource-code">${F(e.id)}</span><div class="material-source">${F(e.name)}</div></td><td>${F(e.workshop)}</td><td>${F(e.type)}</td><td><span class="resource-candidate-status ${"maintain" === e.status ? "bad" : "busy" === e.status || "standby" === e.status ? "warn" : "ok"}">${F(xinlanMachineStatusText(e))}</span></td><td>${s && e.start ? `已安排 ${e.start.replaceAll("-", "/")} 至 ${K(e).replaceAll("-", "/")}` : "fixed" === t.mode ? (s ? "等待联动排时窗" : "仅供工艺变更参考") : "已通过工艺能力筛选，可参与全厂联动排产择优"}</td></tr>`;
            })
            .join("")
        : `<tr><td colspan="6">暂无符合工艺能力的设备，请维护工艺卡或设备主数据</td></tr>`
    }</tbody></table></div><div class="resource-rule ${"bad" === t.resultClass ? "danger" : "info"}"><b>控制规则：</b>${"fixed" === t.mode ? "固定工艺设备变更须授权并记录原因。" : "非固定工艺允许系统在候选池内选择设备，但不得超出工艺卡允许的设备能力和车间范围。"}</div></div>`;
  }
  function se(e) {
    ((r = e),
      document
        .querySelectorAll("[data-overview-stage]")
        .forEach((t) =>
          t.classList.toggle("active", t.dataset.overviewStage === e),
        ),
      document
        .querySelectorAll("[data-overview-stage-pane]")
        .forEach((t) =>
          t.classList.toggle("active", t.dataset.overviewStagePane === e),
        ),
      "pending" === e && pt());
  }
  function ne(e) {
    return (
      E.find(
        (t) =>
          t.id === e.linkId || t.dyeIds.includes(e.id) || xinlanChainWeaveIds(t).includes(e.id),
      ) || null
    );
  }
  function re(e, t = !1) {
    return e && null != e.buffer
      ? e.buffer < 0
        ? `${t ? "晚到" : "预计晚到 "}${Math.abs(e.buffer)}${t ? "小时" : " 小时"}`
        : `${t ? "" : "交接缓冲 "}${e.buffer}${t ? "小时余量" : " 小时"}`
      : "待排产后计算";
  }
  function oe(e) {
    const t = E.find((t) => t.id === e);
    if (!t) return;
    const a = t.dyeIds.map((e) => A.find((t) => t.id === e)).filter(Boolean),
      s = xinlanChainPrimaryWeave(t),
      weaveRows = xinlanChainWeaves(t),
      i = de(t);
    Je(
      "染织联动任务链",
      `<div class="linked-chain-box"><div class="linked-chain-title">${t.order} · ${F(t.product)} · ${F(t.color)}</div><div class="linked-chain-flow"><div class="linked-chain-node"><b>染色任务</b><span>${a.map((e) => e.id + " / " + (me(e.machine)?.name || "待排")).join("；")}</span><span>${a.map((e) => (e.start ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(e))}—${xinlanFormatGanttDateTime(xinlanGanttEndDate(e))}` : "待排产")).join("；")}</span></div><div class="linked-chain-arrow">→</div><div class="linked-chain-node"><b>织轴需求单 ${t.beamDemandId}</b><span>需求 ${t.beamQty} 轴，最晚 ${t.beamNeedAt}</span><span class="${i}">当前交接：${t.handover}，${t.buffer < 0 ? "预计晚到" + Math.abs(t.buffer) + "小时" : "缓冲" + t.buffer + "小时"}</span></div><div class="linked-chain-arrow">→</div><div class="linked-chain-node"><b>织造任务 ${weaveRows.length > 1 ? `${weaveRows.length}条独立分支` : s?.id || "待生成"}</b><span>${weaveRows.map((row) => `${row.order}/${row.id} · ${row.machine ? me(row.machine)?.name || row.machine : "待分配织机"}`).join("；") || "待生成"}</span><span>${weaveRows.map((row) => `${row.start ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(row))}—${xinlanFormatGanttDateTime(xinlanGanttEndDate(row))}` : "待排产"} · 交期${String(row.due || t.due).replaceAll("-", "/")}`).join("；")}</span></div></div></div><div class="resource-rule ${"risk" === t.status ? "danger" : "info"}"><b>联动判断：</b>${"normal" === t.status ? "染色预计完成时间早于织轴最晚到位时间，织造可按当前计划开工。" : "tight" === t.status ? "染色完成与织造开工间隔过短，需预留回轴、质检、转运和上轴时间，建议提前染色或后移织造。" : "染色预计交付晚于织轴需求时间，当前织造任务不可按原时间锁定；应优先处理纱线缺口、调整染色线或顺延织机计划。"}</div>`,
      () => !0,
      "关闭",
    );
  }
  function le(t, a = "", n = "") {
    if (t === d && !a && !n) return;
    if (ganttAdjustedTaskIds.size && t !== d) {
      he("当前甘特图有未确认调整，请先确认、恢复原计划或退出调整模式", "danger");
      return;
    }
    if (ganttEditMode && t !== d) xinlanResetGanttDraftState({ exitMode: true });
    if (t !== "pending") void xinlanLoadBeamMetersBaseline();
    ((d = t),
      M.clear(),
      (f = !1),
      (e("onlyRiskBtn").textContent = "仅看风险"),
      e("onlyRiskBtn").classList.remove("primary"),
      document
        .querySelectorAll(".plan-submenu-item")
        .forEach((e) =>
          e.classList.toggle("active", e.dataset.workshopMode === t),
        ));
    const P = "overview" === t,
      B = "pending" === t,
      U = !P && !B;
    window.XinlanModuleRegistry?.refreshBreadcrumb?.("plan", t);
    (document.body.dataset.planMode = t,
      e("apsExecutionBar")?.classList.toggle("shell-hidden", !P),
      document.querySelector(".module-head")?.classList.toggle("compact", !P && !B),
      e("overviewPane").classList.toggle("hidden", U),
      e("schedulePane").classList.toggle("hidden", !U),
      (e("syncBtn").style.display = "none"),
      (e("conflictBtn").style.display = "none"),
      e("workshopHeadSummary") && (e("workshopHeadSummary").hidden = !U),
      (e("autoScheduleBtn").style.display = "none"),
      (e("autoScheduleBtn").textContent = "正式排产"),
      e("lockBtn") && (e("lockBtn").style.display = U ? "none" : ""),
      e("unlockBtn") && (e("unlockBtn").style.display = U ? "none" : ""),
      e("exportBtn") && (e("exportBtn").style.display = B ? "none" : ""));
    if (B)
      return (
        (o = null),
        se("pending"),
        (e("pageTitle").textContent = "生产批次确认"),
        (e("pageSubtitle").textContent =
          "查看生产订单与技术工艺卡，确认拆缸、合缸及独立生产方案，确认后生成跨车间排产链路。"),
        void pt()
      );
    if (P)
      return (
        (o = null),
        se("linkage"),
        (e("pageTitle").textContent = "联动排产总览"),
        (e("pageSubtitle").textContent = ""),
        // 总览由 schedule-api 的同步完成闸门统一首绘一次。
        // 不在 sync() 的 Promise 回调中再次 ce()/we()，避免接口事件和回调
        // 各自重绘，造成进入页面时的短暂跳变与点击延迟。
        void Promise.resolve(window.XinlanScheduleApi?.sync?.(true))
      );
    if (t === "weaving" || t === "dye") {
      // 页面切换是一次明确的用户操作；重新读取后端，避免正式排产后仍显示旧缓存。
      void Promise.resolve(window.XinlanScheduleApi?.sync?.(true, { workshop: t === "dye" ? "染色" : "织造" }))
        .then(() => {
          window.dispatchEvent(
            new CustomEvent("xinlan:schedule-workshop-requested", {
              detail: { workshop: t === "weaving" ? "织造" : "染色" },
            }),
          );
        })
        .catch(() => {});
    }
    const c = "dye" === t;
    if (
      ((e("pageTitle").textContent = c ? "染色车间排产" : "织造车间排产"),
      (e("pageSubtitle").textContent = c
        ? "按织造车间的织轴需求和最晚到位时间倒推染色计划，重点校验纱线、染色线、织轴产出和下游时限。"
        : "安排织轴、钢筘与织机组合，以成品交期为目标，并联动检查上游染色任务能否按时交轴。"),
      (e("poolTitle").textContent = c ? "已排产染色任务" : "已排产织造任务"),
      (e("poolSubtitle").textContent = "仅展示正式排产后已硬锁定、生产中、已完成或MES已接收的任务"),
      (e("ganttToggleBtn").textContent = c ? "染色线甘特图" : "织机甘特图"),
      (e("resourceHeadTitle").textContent = c ? "染色线 / 产线" : "织机"),
      e("scheduleNote") &&
        (e("scheduleNote").textContent = c
          ? "正式排产且未下发MES的染色任务可进入调整模式；MES已下发需填写原因解锁，生产中/已完成只读"
          : "正式排产且未下发MES的织造任务可进入调整模式；MES已下发需填写原因解锁，生产中/已完成只读"),
      (o = n
        ? { type: "chain", chainId: n, order: a }
        : a
          ? { type: "order", order: a }
          : null),
      n)
    ) {
      const e = E.find((e) => e.id === n),
        t = e
          ? Ct(e)
              .map((e) => e.start)
              .filter(Boolean)
              .sort()
          : [];
      if (t.length) {
        const e = j(t[0]);
        (e < s || e >= W(s, i)) && (s = W(e, -2));
      }
    }
    ((e("poolSearch").placeholder = c
      ? "搜索订单、产品、织轴需求单"
      : "搜索订单、批次、产品、织轴编号"),
      (e("poolSearch").value = ""),
      (e("poolStatus").value = ""),
      document.querySelectorAll(".pool-status-pill").forEach((button) =>
        button.classList.toggle("active", "" === button.dataset.poolStatus),
      ),
      (function () {
        const t =
          "dye" === d
            ? ["片染一车间", "片染二车间", "束染车间"]
            : ["织造一车间", "织造二车间"];
        [e("poolWorkshop"), e("ganttWorkshop")].forEach((e) => {
          ((e.innerHTML =
            '<option value="">全部车间</option>' +
            t.map((e) => `<option>${e}</option>`).join("")),
            (e.value = ""));
        });
      })(),
      L(!1),
      Pt());
    if (o) {
      const chain = n ? E.find((item) => item.id === n) : null,
        candidates = chain
          ? ("weaving" === d ? xinlanChainWeaves(chain) : chain.dyeIds.map((id) => A.find((item) => item.id === id)))
          : A.filter((item) => item.order === a && $e(item));
      const focusPlan = candidates.filter(Boolean).filter((item) => item.start).sort((left, right) => left.start.localeCompare(right.start))[0];
      if (focusPlan) setTimeout(() => xinlanFocusGanttTask(focusPlan.id, { silent: true }), 0);
    }
  }
  function xinlanResetTaskDrawerPresentation() {
    const drawer = document.querySelector(".drawer");
    drawer?.classList.remove("yarn-detail-drawer", "overview-detail-drawer", "conclusion-detail-drawer");
    const cancel = e("drawerCancel"), primary = e("drawerPrimary"), body = e("drawerBody");
    if (cancel) {
      cancel.style.display = "";
      cancel.textContent = "关闭";
    }
    if (primary) primary.style.display = "";
    if (body) body.scrollTop = 0;
  }
  function xinlanSchemeGanttPlans(scheme, mode) {
    if (!scheme) return [];
    return scheme.chains
      .flatMap((chain) =>
        mode === "weaving"
          ? xinlanChainWeaves(chain)
          : chain.dyeIds.map((id) => A.find((plan) => plan.id === id)),
      )
      .filter(Boolean)
      .filter((plan) => plan.start && xinlanGanttVisiblePlan(plan))
      .sort((left, right) => String(left.start).localeCompare(String(right.start)));
  }
  function xinlanOpenSchemeGantt(schemeId, mode = "weaving") {
    const scheme = Vt(schemeId);
    if (!scheme) return false;
    xinlanResetTaskDrawerPresentation();
    e("drawerMask")?.classList.remove("open");
    le(mode);
    o = { type: "scheme", schemeId: scheme.id, order: scheme.order };
    Pt();
    const focusPlan = xinlanSchemeGanttPlans(scheme, mode)[0];
    if (focusPlan) {
      setTimeout(() => xinlanFocusGanttTask(focusPlan.id), 0);
      return true;
    }
    he(`当前方案没有可定位的${mode === "dye" ? "染色" : "织造"}甘特任务`, "danger");
    return false;
  }
  function xinlanChainDyeWindowText(chain) {
    if (!chain) return "染色任务时窗待生成";
    const windows = (chain.dyeIds || []).map((id) => {
      const plan = A.find((item) => item.id === id);
      return plan?.start
        ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(plan))}—${xinlanFormatGanttDateTime(xinlanGanttEndDate(plan))}`
        : `${id} 待排产`;
    });
    return windows.length ? windows.join("；") : "染色任务时窗待生成";
  }
  function ue(e) {
    const backend = e.dyeResources?.beam_output;
    if (backend && e.process !== "织造") {
      // 后端按台账口径一次锁定多根织轴，beam_codes 是实际锁定的全部编号；
      // 只给单根 beam_code 的旧数据仍要能显示，所以保留回退。
      const lockedCodes = (Array.isArray(backend.beam_codes) ? backend.beam_codes : [])
        .map((code) => String(code || "").trim())
        .filter(Boolean);
      const code = lockedCodes.length ? lockedCodes : backend.beam_code ? [backend.beam_code] : [];
      const qty = code.length || Math.max(0, Number(backend.required_qty || 0));
      const hasBeam = code.length > 0;
      return {
        chain: ne(e),
        qty,
        type: backend.beam_type || "织轴规格待维护",
        finish: e.start
          ? xinlanFormatGanttDateTime(xinlanGanttEndDate(e))
          : "待排产",
        need: xinlanFormatAuditTimestamp(e.dyeResources?.downstream?.beam_need_at)
          || e.dyeResources?.downstream?.data_status
          || "待织造时窗确认",
        codes: code,
        resultClass: hasBeam ? "ok" : "warn",
        resultText: hasBeam ? "已配置织轴" : "织轴编号待同步",
        demand: xinlanBeamDemandFromHistory({ order: e.order, product: e.product, qty: e.qty }),
      };
    }
    const t = ne(e),
      demand = xinlanBeamDemandFromHistory({ order: e.order, product: e.product, spec: e.spec, qty: e.qty }),
      a = xinlanIsExecutionFactPlan(e) && Number(e.beamOutputQty) > 0 ? Number(e.beamOutputQty) : demand.ready ? Number(demand.qty || 0) : 0,
      s = G(e),
      i = e.start
        ? xinlanFormatGanttDateTime(xinlanGanttEndDate(e))
        : "待排产",
      n = t?.beamNeedAt || e.beamNeedAt || "待下游计划确定",
      explicitCodes = e.beam && "待分配" !== e.beam ? String(e.beam).split(/[\/、,，]/).map((code) => code.trim()).filter(Boolean) : [],
      allocation = t ? window.XinlanAPSClosedLoop?.resourceCandidates?.(t) : null,
      allocatedCodes = allocation?.beams?.map((beam) => beam.code).filter(Boolean) || [],
      ledgerCodes = (window.XinlanMasterData?.getBeams?.() || []).filter((beam) => String(beam.type || "") === String(s) && beam.status === "空轴").map((beam) => beam.code),
      d = [...new Set([...explicitCodes, ...allocatedCodes, ...ledgerCodes])].slice(0, a),
      hasAllCodes = a > 0 && d.length >= a;
    return {
      chain: t,
      qty: a,
      type: s,
      finish: i,
      need: n,
      codes: d,
      resultClass: !demand.ready ? "bad" : e.start && hasAllCodes ? "ok" : e.start ? "warn" : "bad",
      resultText: !demand.ready ? "同分类同原纱历史待维护" : e.start && hasAllCodes ? "具体编号可预占" : e.start ? "兼容空轴待补足" : "尚未排产",
      demand,
    };
  }
  function pe(e) {
    const t = ue(e), handover = xinlanHandoverPolicy(e);
    return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">织轴产出与交接说明</div><div class="resource-explain-sub">本页说明染色任务需要预占哪些具体空轴编号，并跟踪这些织轴从染色、满轴、上织机、使用中直至了机周转后的完整状态。</div></div><span class="resource-result-tag ${t.resultClass}">${t.resultText}</span></div><div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>下游需求</div><div class="resource-kv"><span>织轴需求单</span><b>${t.chain?.beamDemandId || e.beamDemandId || "待生成"}</b><span>来源织造任务</span><b>${t.chain ? xinlanChainWeaveIds(t.chain).join("、") : (Array.isArray(e.downstreamIds) ? e.downstreamIds.join("、") : e.downstreamId) || "待关联"}</b><span>需求数量</span><b>${t.qty} 轴</b><span>历史批次样本</span><b>${t.demand?.historyCount || 0} 批 · ${F(t.demand?.source || "—")}</b><span>最晚到位</span><b>${t.need}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>产出方案</div><div class="resource-kv"><span>轴型</span><b>${V(t.type)}</b><span>批次数量</span><b>${e.qty.toLocaleString()} 米</b><span>历史单轴均值</span><b>${t.demand?.metersPerBeam ? Math.round(t.demand.metersPerBeam).toLocaleString() + " 米/轴" : "待维护"}</b><span>预计完工</span><b>${t.finish}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>交接结论</div><div class="resource-kv"><span>空轴准备</span><b class="${"待分配" === e.beam ? "warn" : "ok"}">${"待分配" === e.beam ? "待确认" : "已预匹配"}</b><span>回轴与质检</span><b>${xinlanHandoverText(handover.preparationMinutes, handover.preparationSource)}</b><span>转运与上轴准备</span><b>${xinlanHandoverText(handover.transferMinutes, handover.transferSource)}</b><span>当前结论</span><b class="${t.resultClass}">${t.resultText}</b></div></div></div><div class="resource-table-wrap"><div class="resource-table-title">织轴编号预占与交接清单 <span class="resource-table-note">每根织轴均绑定来源染色批次和目标织造任务</span></div><table class="resource-detail-table"><thead><tr><th>序号</th><th>织轴编号</th><th>轴型</th><th>计划米数</th><th>预计完成</th><th>目标织造任务</th><th>交接状态</th></tr></thead><tbody>${t.codes.map((a, s) => `<tr><td>${s + 1}</td><td><span class="resource-code">${F(a)}</span></td><td>${V(t.type)}</td><td>${Math.ceil(e.qty / Math.max(1, t.qty)).toLocaleString()} 米</td><td>${t.finish}</td><td>${t.chain ? xinlanChainWeaveIds(t.chain).join("、") : (Array.isArray(e.downstreamIds) ? e.downstreamIds.join("、") : e.downstreamId) || "待关联"}</td><td><span class="resource-candidate-status ${t.resultClass}">${"locked" === e.status ? "编号已锁定" : "计划预占"}</span></td></tr>`).join("")}</tbody></table></div><div class="resource-rule"><b>需求计算：</b>${F(t.demand?.formula || "同分类同原纱无有效历史")}。单轴米数取同产品分类、同原纱规格的有效历史，逐批计算染色米数÷实际空轴数，再对各批结果求算术均值；本次轴数向上取整。分类或历史缺失时禁止默认一根或跨分类取样。<br/><b>锁定规则：</b>正式排产前必须明确具体厂内空轴编号；外协染色、外协织造同样占用厂内织轴。外协织造按预计返厂时间持续占用，实际返厂后纠偏释放；外协染色后继续外协织造时沿用同一批织轴，不先释放重分配。</div></div>`;
  }
  // V3.2.89：织轴齐套只依据织轴本身的需求、轴型、数量、排产与交接时间判断。
  // 原纱库存/WMS待同步属于原纱供给口径，不得再传导成“织轴风险”。
  function xinlanBeamMoment(value) {
    const text = String(value || "")
      .replace(/^预计/, "")
      .trim()
      .replaceAll("/", "-");
    const match = text.match(/(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{1,2}):(\d{2}))?/);
    if (!match) return NaN;
    return new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      Number(match[4] || 0),
      Number(match[5] || 0),
    ).getTime();
  }
  function xinlanIsExecutionFactPlan(plan) {
    if (!plan) return false;
    const status = String(plan.status || "").trim(),
      stage = String(plan.taskStage || plan.stage || "").trim();
    return Boolean(
      plan.hardReserved ||
      ["locked", "running", "completed"].includes(status) ||
      ["linkedScheduled", "formalScheduled", "running", "completed", "mes", "mesAccepted", "mesReceived", "mesDispatched"].includes(stage) ||
      plan.mesAccepted ||
      plan.mesReceived ||
      plan.mesDispatched ||
      plan.actualStartAt ||
      plan.actualOffMachineAt ||
      plan.actualDownMachineAt
    );
  }
  function xinlanConcreteResourceCodes(value) {
    return String(value || "")
      .split(/[\/、,，]/)
      .map((code) => code.trim())
      .filter((code) => code && code !== "—" && code !== "待分配" && !/待预占|待分配|待生成/.test(code));
  }
  // 台账 id → 台账行。正式排产锁定的织轴在任务上存的是台账 id（beam_id/beam_ids），
  // 页面要显示"实际占的是哪一根轴"必须回台账还原编号；getBeams 每次返回同一数组实例，
  // 按引用缓存，避免逐计划重建索引。
  let xinlanBeamLedgerIndexCache = { source: null, map: new Map() };
  function xinlanBeamLedgerById() {
    const rows = window.XinlanMasterData?.getBeams?.() || window.XinlanMasterData?.state?.beams || [];
    if (xinlanBeamLedgerIndexCache.source !== rows)
      xinlanBeamLedgerIndexCache = { source: rows, map: new Map(rows.map((row) => [Number(row?.id), row])) };
    return xinlanBeamLedgerIndexCache.map;
  }
  function xinlanBeamReadinessCheck(plan, chain, upstreamPlans) {
    const requiredQty = Math.max(0, Number(chain?.beamQty || plan.beamQty || 0)),
      // 确认排产后任务上写的是台账织轴 id，不是 PRM 的计划织轴编号（parameter_beam_code）。
      // 只读 plan.beam 的话，多轴需求永远凑不齐编号——实际锁了 2 根却只看到 1 根，
      // executionAssigned 恒 false，确认完的链路齐套判断与逐根明细都对不上。
      lockedBeamCodes = (plan?.backendBeamIds?.length
        ? plan.backendBeamIds
        : plan?.backendBeamId != null ? [plan.backendBeamId] : []
      )
        .map((beamId) => xinlanBeamLedgerById().get(Number(beamId))?.code)
        .map((code) => String(code || "").trim())
        .filter(Boolean),
      concreteBeamCodes = lockedBeamCodes.length ? lockedBeamCodes : xinlanConcreteResourceCodes(plan?.beam),
      executionAssigned = xinlanIsExecutionFactPlan(plan) && concreteBeamCodes.length >= requiredQty,
      rawOutputQty = upstreamPlans.reduce((sum, upstream) => {
        const historical = xinlanBeamDemandFromHistory({ order: upstream.order || chain?.order, product: upstream.product || chain?.product, spec: upstream.spec || chain?.spec, qty: Number(upstream.qty || 0) });
        const actual = xinlanIsExecutionFactPlan(upstream) && Number(upstream.beamOutputQty) > 0 ? Number(upstream.beamOutputQty) : Number(historical.qty || 0);
        return sum + Math.max(0, actual);
      }, 0),
      outputQty = executionAssigned ? Math.max(rawOutputQty, concreteBeamCodes.length) : rawOutputQty,
      requiredType = String(G(plan) || chain?.beamType || "").trim(),
      typeMismatch = upstreamPlans.some((upstream) => { const outputType = String(G(upstream) || "").trim(); return requiredType && outputType && outputType !== requiredType; }),
      demandBasis = chain?.beamDemandBasis || xinlanBeamDemandFromHistory({ order: chain?.order || plan?.order, product: chain?.product || plan?.product, spec: chain?.spec || plan?.spec, qty: Number(chain?.executionQty ?? chain?.qty ?? plan?.qty ?? 0) }),
      demandMissing = (!demandBasis?.ready || !(chain?.beamDemandId || plan.beamDemandId)) && !executionAssigned,
      sourceMissing = !upstreamPlans.length && !executionAssigned,
      allocation = chain ? window.XinlanAPSClosedLoop?.resourceCandidates?.(chain) : null,
      branch = allocation?.branchRows?.find((row) => row.weave?.id === plan.id) || allocation?.branchRows?.[0] || null,
      // 本方案已锁定的织轴是既定事实：确认排产后这些轴写在任务上，台账多已是「上织机中/使用中」，
      // 不会再出现在空轴候选池里。齐套必须把它们算进可用量，否则确认完的链路每次刷新都恒报风险。
      ownedBeamQty = xinlanIsExecutionFactPlan(plan)
        ? new Set(
            (plan.backendBeamIds?.length ? plan.backendBeamIds : plan.backendBeamId != null ? [plan.backendBeamId] : [])
              .map(Number)
              .filter(Number.isFinite),
          ).size
        : 0,
      actualAvailable = branch
        ? Math.min(requiredQty, Math.max(Number(branch.beamOptions?.length || 0), ownedBeamQty))
        : executionAssigned
          ? Math.min(requiredQty, concreteBeamCodes.length)
          : Math.min(requiredQty, ownedBeamQty),
      outputMissing = executionAssigned ? false : branch ? actualAvailable < requiredQty : upstreamPlans.some((upstream) => !upstream.beam || "待分配" === upstream.beam),
      quantityShort = !executionAssigned && !sourceMissing && outputQty < requiredQty,
      compatibilityShort = Boolean(branch && actualAvailable < requiredQty),
      needMoment = xinlanBeamMoment(chain?.beamNeedAt || plan.beamNeedAt), handoverMoment = xinlanBeamMoment(chain?.handover),
      lateByTime = Number.isFinite(needMoment) && Number.isFinite(handoverMoment) && handoverMoment > needMoment,
      lateByBuffer = Number.isFinite(Number(chain?.buffer)) && Number(chain.buffer) < 0,
      risk = demandMissing || sourceMissing || outputMissing || quantityShort || compatibilityShort || typeMismatch || lateByTime || lateByBuffer,
      reasons = [];
    if (demandMissing) reasons.push("织轴需求单未生成");
    if (sourceMissing) reasons.push("未关联上游染色任务");
    if (outputMissing && !branch) reasons.push("上游具体空轴编号未明确");
    if (compatibilityShort) reasons.push(`目标织机兼容且目标时窗可用${actualAvailable}轴，少于需求${requiredQty}轴`);
    if (quantityShort) reasons.push(`计划产出${outputQty}轴，少于需求${requiredQty}轴`);
    if (typeMismatch) reasons.push("上游产出轴型与织造需求不一致");
    if (lateByTime || lateByBuffer) reasons.push("预计交轴晚于最晚到位时间");
    return { risk, reasons, requiredQty, outputQty, requiredType, availableQty: branch ? actualAvailable : executionAssigned ? concreteBeamCodes.length : null, branch, executionAssigned, concreteBeamCodes };
  }
  function ve(e) {
    const t = ne(e),
      a = (e.upstreamIds || t?.dyeIds || [])
        .map((e) => A.find((t) => t.id === e))
        .filter(Boolean),
      s =
        "running" === e.status ||
        "completed" === e.status ||
        (e.beam && "待分配" !== e.beam && 0 === a.length),
      i =
        a.length &&
        a.every((e) =>
          ["locked", "running", "completed"].includes(e.status),
        ),
      n = a.length && a.every((e) => e.start),
      beamCheck = xinlanBeamReadinessCheck(e, t, a),
      d = beamCheck.risk;
    let r = "未齐套",
      c = "bad",
      o = !1;
    return (
      s
        ? ((r = "实物齐套"), (c = "ok"), (o = !0))
        : i && !d
          ? ((r = "计划齐套"), (c = "ok"), (o = !0))
          : n
            ? ((r = d ? "风险齐套" : "计划齐套"),
              (c = d ? "warn" : "ok"),
              (o = !d))
            : e.beam &&
              "待分配" !== e.beam &&
              ((r = d ? "风险齐套" : "计划齐套"),
              (c = d ? "warn" : "warn"),
              (o = !1)),
      {
        c: t,
        ups: a,
        actual: s,
        locked: i,
        allPlanned: n,
        risk: d,
        riskReasons: beamCheck.reasons,
        resultText: r,
        resultClass: c,
        lockable: o,
        qty: beamCheck.requiredQty,
        outputQty: beamCheck.outputQty,
        codes: beamCheck.concreteBeamCodes,
        need: t?.beamNeedAt || e.beamNeedAt || "待计算",
      }
    );
  }
  function he(t, a = "") {
    const s = e("toast");
    ((s.textContent = t),
      (s.className = "toast show " + a),
      clearTimeout(s._timer),
      (s._timer = setTimeout(() => (s.className = "toast"), 2200)));
  }
  function me(e) {
    return window.XinlanMasterData?.getMachine(e) || D.find((t) => t.id === e);
  }
  function be(e) {
    if (e.conflict) return !0;
    if ("织造" === e.process) {
      // V3.3.19：执行事实优先。已正式锁定/执行且已有实际织轴、钢筘分配的历史任务，
      // 不因后期新增的链路/工艺字段缺失反向标红；真实时窗冲突、延期、设备/资源失效仍照常判风险。
      // V3.2.89：织造车间风险不再把原纱齐套率冒充为织轴风险。
      // 仅统计织轴交接、钢筘规格、设备冲突和交期等织造侧真实风险。
      if (ve(e).risk || !U(e).ready) return !0;
    } else if (e.risk || e.material < 100) return !0;
    if ("unscheduled" === e.status) {
      return W(j(e.due), -e.duration) <= W(a, 3);
    }
    return e.start && xinlanSchemeDeliveryTiming([e], e.due).buffer < 0;
  }
  function $e(e) {
    // 后端任务带有明确的 workshop_kind，优先使用它，避免仅凭工序名称误判车间。
    if (e.source === "backend" && e.workshopKind) {
      // 车间排产页只展示正式排产（CONFIRMED）结果；未锁定任务仅在总览可见。
      if (d !== "overview" && String(e.backendPlanStatus || "").toUpperCase() !== "CONFIRMED") return false;
      return d === "dye" ? e.workshopKind === "dye" : d !== "weaving" || e.workshopKind === "weaving";
    }
    return "dye" === d
      ? "织造" !== e.process
      : "weaving" !== d || "织造" === e.process;
  }
  function xinlanPlanMatchesCurrentWorkshop(plan) {
    if (!plan || d === "overview") return true;
    if (plan.source === "backend" && plan.workshopKind)
      return plan.workshopKind === d && String(plan.backendPlanStatus || "").toUpperCase() === "CONFIRMED";
    return d === "dye" ? plan.process !== "织造" : plan.process === "织造";
  }
  function fe(e) {
    return "dye" === d
      ? !e.type.includes("织机")
      : "weaving" !== d || e.type.includes("织机");
  }
  function xinlanWorkshopVisiblePlan(plan) {
    if (!plan || !plan.start || plan.status === "unscheduled") return false;
    // 后端已经持久化的任务是当前方案的真实排程结果。它即使尚未锁定，
    // 也应在车间页面展示，不能被原型页面的“正式下发”筛选条件过滤掉。
    if (plan.source === "backend") return true;
    const chain = xinlanGanttChainForPlan(plan);
    const lifecycle = chain ? xinlanChainLifecycleState(chain) : "";
    const executionTask = ["running", "completed"].includes(plan.status) ||
      ["running", "completed", "received"].includes(plan.taskStage) ||
      plan.publishStatus === "received";
    const explicitFormal = plan.hardReserved === true ||
      ["locked", "running", "completed"].includes(plan.status) ||
      ["linkedScheduled", "formalScheduled", "mesDispatched"].includes(plan.taskStage);
    const chainFormal = Boolean(chain && (
      lifecycle === "formal" || lifecycle === "mes" ||
      chain.linkedScheduled === true || chain.planConfirmed === true ||
      chain.mesDispatched === true || chain.published === true
    ));
    // 车间执行页以正式/执行事实为准。softReserved 仅代表计算阶段的软占用，
    // 不得覆盖 hardReserved、已锁定、MES已接收、生产中或已完成等正式状态。
    if (executionTask || explicitFormal || chainFormal) return true;
    return false;
  }
  function ke() {
    const t = e("poolSearch").value.trim().toLowerCase(),
      a = e("poolStatus").value,
      s = e("poolWorkshop").value;
    return A.filter(
      (e) =>
        $e(e) &&
        xinlanWorkshopVisiblePlan(e) &&
        ge(e) &&
        (!f || be(e)) &&
        (!t ||
          [
            e.id,
            e.order,
            e.sales,
            e.customer,
            e.product,
            e.displayColor ?? e.color,
            e.beamDemandId || "",
            e.batchNo || "",
            e.linkId || "",
          ]
            .join(" ")
            .toLowerCase()
            .includes(t)) &&
        (!a || e.status === a) &&
        (!s || e.workshop === s),
    );
  }
  function we() {
    const t = A.filter((plan) => $e(plan) && xinlanWorkshopVisiblePlan(plan)),
      c = t.filter(be).length,
      o = t.filter((plan) => plan.conflict).length,
      l = t.length;
    ((e("alertUnscheduled").textContent = l),
      (e("alertConflict").textContent = o),
      (e("alertRisk").textContent = c),
      e("poolRailCount") && (e("poolRailCount").textContent = l),
      e("poolRailRisk") && (e("poolRailRisk").textContent = c));
    const dyeCount = xinlanBackendWorkshopTaskCounts.dye ?? A.filter(
      (plan) => "织造" !== plan.process && xinlanWorkshopVisiblePlan(plan),
    ).length;
    const weavingCount = xinlanBackendWorkshopTaskCounts.weaving ?? A.filter(
      (plan) => "织造" === plan.process && xinlanWorkshopVisiblePlan(plan),
    ).length;
    e("dyeTabCount").textContent = String(dyeCount);
    e("weavingTabCount").textContent = String(weavingCount);
  }
  function Ce() {
    ye();
    const t = ke();
    ((e("poolCount").textContent = `${t.length} 条`),
      t.length
        ? ((e("poolList").innerHTML = t
            .map((e) => {
              const t = be(e),
                s =
                  100 === e.material ? "ok" : e.material >= 80 ? "warn" : "bad",
                i = e.start ? Z(e.due, K(e)) : Z(e.due, H(a)),
                n = ne(e),
                r =
                  "dye" === d
                    ? `<span class="resource-tag ${s}">纱线齐套 ${e.material}%</span><span class="resource-tag ${e.machine ? "ok" : "warn"}">${e.machine ? "染色线已排" : "染色线待排"}</span>${e.conflict ? '<span class="resource-tag bad">资源冲突</span>' : ""}`
                    : `<span class="resource-tag ${ve(e).resultClass}">织轴${ve(e).resultText}</span><span class="resource-tag ${U(e).resultClass}">${U(e).ready ? "钢筘时窗可用" : U(e).resultText}</span><span class="resource-tag ${e.machine ? "ok" : "warn"}">${e.machine ? "织机已排" : "织机待排"}</span>${e.conflict ? '<span class="resource-tag bad">资源冲突</span>' : ""}`;
              return `<article class="order-card ${M.has(e.id) ? "selected" : ""} ${ganttFocusedTaskId === e.id ? "gantt-focused" : ""} ${t ? "risk" : ""}" data-id="${e.id}" title="点击定位甘特任务">
      <div class="order-top"><input class="order-check" type="checkbox" ${M.has(e.id) ? "checked" : ""}/><div class="order-title-wrap"><div class="order-primary-row"><span class="order-no" data-detail="${e.id}">${e.order}</span><span class="order-split">${e.split}</span><span class="priority-pill">P${e.priority}</span></div><div class="order-product">${F(e.product)} · ${F(e.displayColor ?? e.color)}</div></div><div class="order-top-actions">${xinlanStatusPill(e)}${"unscheduled" === e.status ? `<button class="card-top-action" data-quick="${e.id}">排产</button>` : `<button class="card-top-action" data-detail="${e.id}">查看</button>`}</div></div>
      <div class="order-compact-line"><span><b>${e.qty.toLocaleString()}</b> 米</span><span class="${i < 2 ? "due-risk" : ""}">${"dye" === d && n ? "织轴最晚 " + n.beamNeedAt.replace("2026-", "").replace("-", "/") : "交期 " + e.due.replaceAll("-", "/")}</span></div>
      <div class="order-task-meta">${F(e.operation || e.process)} · ${F(e.backendTaskNo || e.id)}</div>
      <div class="order-resource">${r}</div>
    </article>`;
            })
            .join("")),
          document.querySelectorAll(".order-card").forEach((e) => {
            const t = e.dataset.id,
              a = e.querySelector(".order-check");
            (a.addEventListener("change", () => {
              (a.checked ? M.add(t) : M.delete(t), Ce(), Se());
            }),
              e.addEventListener("click", (event) => {
                if (event.target.closest("button,[data-detail],input,summary,details")) return;
                xinlanFocusGanttTask(t);
              }));
          }),
          document.querySelectorAll("[data-detail]").forEach((e) =>
            e.addEventListener("click", (t) => {
              (t.stopPropagation(), Me(e.dataset.detail));
            }),
          ),
          document.querySelectorAll("[data-quick]").forEach((e) =>
            e.addEventListener("click", (t) => {
              (t.stopPropagation(), Ye(e.dataset.quick));
            }),
          ))
        : (e("poolList").innerHTML =
            `<div class="pool-empty">暂无符合条件的${"dye" === d ? "织轴需求" : "织造批次"}</div>`));
  }
  function Se() {
    const t = [...M].map((e) => A.find((t) => t.id === e)).filter(Boolean);
    ((e("lockBtn").disabled = !t.length),
      (e("unlockBtn").disabled = !t.some((e) => "locked" === e.status)));
    const a = ke();
    e("selectAll").checked = a.length > 0 && a.every((e) => M.has(e.id));
  }
  function xinlanParseGanttDateTime(value, fallbackHour = 8) {
    if (!value) return null;
    if (value instanceof Date) return new Date(value);
    // 秒与小数秒必须留在分钟和偏移量之间：后端 out 的是 2026-09-22T15:23:00Z 这种带秒串，
    // 偏移量分组一旦只能紧跟 HH:MM，带秒时永远匹配不到 Z，下面的换算分支就成了死代码。
    const match = String(value)
      .trim()
      .match(/^(\d{4})[-\/]([01]?\d)[-\/]([0-3]?\d)(?:[ T]([0-2]?\d):([0-5]\d)(?::([0-5]\d)(?:\.\d+)?)?)?(Z|[+-]\d{2}:?\d{2})?/);
    if (!match) return null;
    const hour = match[4] == null ? fallbackHour : Number(match[4]);
    const minute = match[5] == null ? 0 : Number(match[5]);
    const second = match[6] == null ? 0 : Number(match[6]);
    if (match[7] == null) return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]), hour, minute, second, 0);
    // 后端 timestamptz 出的是带偏移的 UTC 串，必须按偏移换算成本地时刻；
    // 直接取字面时分会让甘特图整体早 8 小时。
    const utcAt = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), hour, minute, second, 0);
    if (match[7] === "Z") return new Date(utcAt);
    const offsetDigits = match[7].slice(1).replace(":", "");
    const offsetMinutes = (match[7][0] === "-" ? -1 : 1) * (Number(offsetDigits.slice(0, 2)) * 60 + Number(offsetDigits.slice(2, 4) || 0));
    return new Date(utcAt - offsetMinutes * 6e4);
  }
  function xinlanFormatGanttDateTime(date) {
    if (!(date instanceof Date) || Number.isNaN(date.getTime())) return "—";
    return `${date.getFullYear()}/${String(date.getMonth() + 1).padStart(2, "0")}/${String(date.getDate()).padStart(2, "0")} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  }
  function xinlanGanttStartDate(plan) {
    if (!plan) return null;
    return xinlanParseGanttDateTime(plan.ganttStartAt || plan.start, 8);
  }
  function xinlanGanttDurationHours(plan) {
    if (!plan) return 0;
    const exact = Number(plan.ganttDurationHours);
    return Number.isFinite(exact) && exact > 0 ? exact : Math.max(0.5, Number(plan.duration || 1) * 24);
  }
  function xinlanGanttMachineStops(machineId) {
    return (typeof I !== "undefined" ? I : []).filter((row) => row.machine === machineId).map((row) => {
      const start = xinlanParseGanttDateTime(row.start, 0);
      return start ? { start, end: new Date(start.getTime() + Number(row.duration || 0) * 864e5), row } : null;
    }).filter(Boolean).sort((left, right) => left.start - right.start);
  }
  function xinlanNormalizeGanttStartForMachine(date, machineId) {
    let cursor = new Date(date);
    for (let guard = 0; guard < 12; guard++) {
      const stop = xinlanGanttMachineStops(machineId).find((row) => cursor >= row.start && cursor < row.end);
      if (!stop) break;
      cursor = new Date(stop.end);
    }
    return cursor;
  }
  function xinlanAddGanttEffectiveHours(start, hours, machineId) {
    let cursor = xinlanNormalizeGanttStartForMachine(start, machineId), remaining = Math.max(0, Number(hours || 0)) * 36e5;
    const stops = xinlanGanttMachineStops(machineId);
    for (let guard = 0; guard < 64 && remaining > 0; guard++) {
      const nextStop = stops.find((row) => row.end > cursor && row.start < new Date(cursor.getTime() + remaining));
      if (!nextStop) { cursor = new Date(cursor.getTime() + remaining); remaining = 0; break; }
      if (cursor < nextStop.start) {
        const usable = nextStop.start - cursor;
        if (usable >= remaining) { cursor = new Date(cursor.getTime() + remaining); remaining = 0; break; }
        remaining -= usable;
      }
      cursor = new Date(Math.max(cursor.getTime(), nextStop.end.getTime()));
    }
    if (remaining > 0) cursor = new Date(cursor.getTime() + remaining);
    return cursor;
  }
  function xinlanGanttEndDate(plan) {
    const start = xinlanGanttStartDate(plan);
    return start ? xinlanAddGanttEffectiveHours(start, xinlanGanttDurationHours(plan), plan?.machine) : null;
  }
  // 甘特条仍按任务整段时窗绘制（拖拽与冲突校验的口径不变），但片段之外的时间
  // （班次外、节假日、停产日）并不生产。生产片段与非生产空档各自独立成块，
  // 便于分开识别、分开点击。
  function xinlanGanttNormalizedSegments(plan) {
    return (Array.isArray(plan?.ganttSegments) ? plan.ganttSegments : [])
      .map((item) => ({ start: xinlanParseGanttDateTime(item.start, 0), end: xinlanParseGanttDateTime(item.end, 0) }))
      .filter((item) => item.start && item.end && item.end > item.start)
      .sort((left, right) => left.start - right.start);
  }
  function xinlanGanttClipSpans(plan, windows, barLeft, barWidth) {
    if (!windows.length) return [];
    const barStart = xinlanGanttStartDate(plan), barEnd = xinlanGanttEndDate(plan);
    if (!barStart || !barEnd || barEnd <= barStart) return [];
    const dayW = xinlanGanttScale().dayW;
    return windows
      .map((window) => {
        const start = window.start < barStart ? barStart : window.start,
          end = window.end > barEnd ? barEnd : window.end,
          left = dayW * xinlanGanttOffsetDays(start) - barLeft,
          right = dayW * xinlanGanttOffsetDays(end) - barLeft;
        return { start: start, end: end, left: Math.max(0, left), right: Math.min(barWidth, right) };
      })
      .filter((span) => span.right - span.left >= 3);
  }
  function xinlanGanttGapSpans(plan, barLeft, barWidth) {
    const windows = xinlanGanttNormalizedSegments(plan);
    if (!windows.length) return [];
    const barStart = xinlanGanttStartDate(plan), barEnd = xinlanGanttEndDate(plan);
    if (!barStart || !barEnd || barEnd <= barStart) return [];
    const spans = [];
    let cursor = barStart;
    windows.forEach((window) => {
      if (window.start > cursor) spans.push({ start: cursor, end: window.start });
      if (window.end > cursor) cursor = window.end;
    });
    if (cursor < barEnd) spans.push({ start: cursor, end: barEnd });
    return xinlanGanttClipSpans(plan, spans, barLeft, barWidth);
  }
  // 空档原因只按能查证的两件事判定：班次模板规定了哪些钟点该生产，
  // 班次时段内却没排产的交给后端日历口径，前端不臆断是节假日还是停产。
  function xinlanGanttClockMinutes(text) {
    const match = /^(\d{1,2}):(\d{2})/.exec(String(text || ""));
    if (!match) return null;
    const hours = Number(match[1]), minutes = Number(match[2]);
    return Number.isFinite(hours) && Number.isFinite(minutes) ? hours * 60 + minutes : null;
  }
  // 车间日历是逐日行（批量设置跨天日期会落成多行），同一台设备不同日期可能挂不同
  // 班次模板（织造 12–24 只有白班、25 起全天；染色机台是白班+夜班）。甘特的空档
  // 归因必须按「机台 + 日期」取模板：拿全厂模板做并集，织造的「全天」会盖掉染色的
  // 班次间歇，16:00—18:00 这种真实班前空档就被算成「排班时段内未排产」。
  let xinlanWorkshopCalendarIndex = null,
    xinlanWorkshopCalendarRequest = null;
  function xinlanIndexWorkshopCalendars(rows) {
    const machines = new Map(),
      workshops = new Map(),
      workshopOf = new Map();
    (rows || [])
      .filter(
        (row) =>
          String(row.calendar_type || "").toUpperCase() === "WORK" &&
          String(row.status || "ACTIVE").toUpperCase() === "ACTIVE" &&
          Number(row.shift_template_id || 0) > 0,
      )
      .forEach((row) => {
        const code = String(row.resource_code || "").trim();
        if (!code) return;
        if (String(row.resource_type || "").toUpperCase() === "MACHINE") {
          if (!machines.has(code)) machines.set(code, []);
          machines.get(code).push(row);
          if (row.workshop_name) workshopOf.set(code, String(row.workshop_name));
        } else {
          if (!workshops.has(code)) workshops.set(code, []);
          workshops.get(code).push(row);
        }
      });
    return { machines: machines, workshops: workshops, workshopOf: workshopOf };
  }
  function xinlanLoadWorkshopCalendars() {
    if (xinlanWorkshopCalendarIndex) return Promise.resolve(xinlanWorkshopCalendarIndex);
    if (xinlanWorkshopCalendarRequest) return xinlanWorkshopCalendarRequest;
    const token = xinlanReadAccessToken();
    xinlanWorkshopCalendarRequest = fetch("/api/v1/xinlan/workshop-calendars", {
      credentials: "include",
      cache: "no-store",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        xinlanWorkshopCalendarIndex = xinlanIndexWorkshopCalendars(Array.isArray(body?.data) ? body.data : []);
        return xinlanWorkshopCalendarIndex;
      })
      .catch(() => {
        // 取不到日历时保持旧的「全厂模板」回退口径，空档归因不因此整段失效。
        xinlanWorkshopCalendarIndex = xinlanIndexWorkshopCalendars([]);
        return xinlanWorkshopCalendarIndex;
      })
      .finally(() => {
        xinlanWorkshopCalendarRequest = null;
      });
    return xinlanWorkshopCalendarRequest;
  }
  // 页面启动即预取一次，甘特空档归因不必等用户点开提示。
  void xinlanLoadWorkshopCalendars();
  // 车间日历页「同步到排产引擎」会整批重建逐日行，索引必须作废重取。
  window.addEventListener("xinlan:calendar-synced", () => {
    xinlanWorkshopCalendarIndex = null;
    void xinlanLoadWorkshopCalendars();
  });
  function xinlanCalendarTemplateFor(rows, day) {
    const dayStart = day.getTime(),
      dayEnd = dayStart + 864e5;
    const hit = (rows || []).find((row) => {
      const from = Date.parse(String(row.start_at || "").replace(" ", "T")),
        to = Date.parse(String(row.end_at || "").replace(" ", "T"));
      return Number.isFinite(from) && Number.isFinite(to) && from < dayEnd && to >= dayStart;
    });
    return hit ? Number(hit.shift_template_id || 0) : 0;
  }
  function xinlanGanttShiftWindows(machineOrId, day) {
    const master = window.XinlanMasterData,
      templates = Array.isArray(master?.state?.shiftTemplates) ? master.state.shiftTemplates : [],
      index = xinlanWorkshopCalendarIndex,
      dayDate = day instanceof Date ? day : new Date();
    dayDate.setHours(0, 0, 0, 0);
    const code = String(machineOrId || "").trim();
    const templateId =
      (code && index
        ? xinlanCalendarTemplateFor(index.machines.get(code), dayDate) ||
          xinlanCalendarTemplateFor(index.workshops.get(index.workshopOf.get(code) || ""), dayDate)
        : 0) ||
      (code && master?.getResourceCalendarForMachine
        ? Number(master.getResourceCalendarForMachine(code)?.shiftTemplateId || 0)
        : 0);
    const rows = templateId
      ? templates.filter((row) => Number(row.id) === templateId)
      : templates.filter((row) => row.active !== false),
      windows = [],
      labels = [];
    rows.forEach((row) =>
      (row.shifts || []).forEach((shift) => {
        const from = xinlanGanttClockMinutes(shift.start), to = xinlanGanttClockMinutes(shift.end);
        if (from === null || to === null) return;
        if (to > from) windows.push({ from: from, to: to });
        else {
          // 跨零点夜班（18:00—06:00）拆成当日尾段与次日头段两段时钟窗。
          windows.push({ from: from, to: 1440 });
          if (to > 0) windows.push({ from: 0, to: to });
        }
        labels.push(`${shift.name || row.name || "班次"} ${shift.start}-${shift.end}`);
      }),
    );
    // 同一天的多条班次（含重复登记的模板行）按窗口值去重后再取并集，
    // 否则同一小时会被累加多次，空档时长能比实际大好几倍。
    const seen = new Set();
    return {
      windows: windows.filter((window) => {
        const key = `${window.from}-${window.to}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      }),
      labels: [...new Set(labels)],
    };
  }
  function xinlanGanttShiftHours(start, end, windowsForDay) {
    let milliseconds = 0,
      knownDays = 0;
    const day = new Date(start.getTime());
    day.setHours(0, 0, 0, 0);
    while (day.getTime() < end.getTime()) {
      const next = day.getTime() + 864e5,
        from = Math.max(start.getTime(), day.getTime()),
        to = Math.min(end.getTime(), next),
        windows = windowsForDay(new Date(day.getTime())) || [];
      if (windows.length) knownDays += 1;
      if (to > from && windows.length) {
        // 逐日解析班次窗口后按并集统计：跨天区间里每一天可能挂不同模板。
        const spans = [];
        windows.forEach((window) => {
          const hitStart = Math.max(from, day.getTime() + window.from * 6e4),
            hitEnd = Math.min(to, day.getTime() + window.to * 6e4);
          if (hitEnd > hitStart) spans.push([hitStart, hitEnd]);
        });
        spans.sort((left, right) => left[0] - right[0]);
        const merged = [];
        spans.forEach(([spanStart, spanEnd]) => {
          const tail = merged[merged.length - 1];
          if (tail && spanStart <= tail[1]) tail[1] = Math.max(tail[1], spanEnd);
          else merged.push([spanStart, spanEnd]);
        });
        merged.forEach(([spanStart, spanEnd]) => {
          milliseconds += spanEnd - spanStart;
        });
      }
      day.setTime(next);
    }
    return knownDays ? milliseconds / 36e5 : null;
  }
  function xinlanGanttGapReasonText(stops, start, end, plan) {
    const windowsForDay = (day) => xinlanGanttShiftWindows(plan?.machine, day).windows,
      shiftLabels = new Set(),
      total = (end - start) / 36e5,
      inShift = xinlanGanttShiftHours(start, end, windowsForDay),
      parts = [],
      hoursText = (value) => `${Math.round(value * 10) / 10} 小时`;
    // 标签按区间涉及的每一天汇总：跨天空档两端可能挂不同班次模板。
    for (const probe = new Date(start.getTime()); probe.setHours(0, 0, 0, 0), probe.getTime() < end.getTime(); probe.setDate(probe.getDate() + 1))
      xinlanGanttShiftWindows(plan?.machine, new Date(probe.getTime())).labels.forEach((text) => shiftLabels.add(text));
    // 空档最常见的原因不是日历停产，而是生成器把本任务绕开了同设备其他任务的
    // 生产片段；不点名占用方，用户只会看到「空档与车间日历不符」的假象。
    const occupier = plan?.machine
      ? A.find(
          (other) =>
            other.id !== plan.id &&
            other.machine === plan.machine &&
            xinlanWorkshopVisiblePlan(other) &&
            xinlanGanttNormalizedSegments(other).some((segment) => segment.start < end && segment.end > start),
        )
      : null;
    if (inShift === null) {
      parts.push(`非生产时段 ${hoursText(total)}`);
    } else {
      const offShift = Math.max(0, total - inShift);
      if (offShift >= 0.1) parts.push(`班次外 ${hoursText(offShift)}${shiftLabels.size ? `（${[...shiftLabels].join("、")}）` : ""}`);
      if (inShift >= 0.1) {
        const cause = occupier
          ? `被同设备其他任务占用：${occupier.order} ${xinlanPlanWindowText(occupier)}`
          : "节假日 / 车间停产 / 设备未安排";
        parts.push(`排班时段内未排产 ${hoursText(inShift)}（${cause}）`);
      }
    }
    const stoppage = (stops || []).find((stop) => {
      const from = xinlanParseGanttDateTime(stop.start, 0);
      if (!from) return false;
      return from < end && new Date(from.getTime() + Number(stop.duration || 0) * 864e5) > start;
    });
    if (stoppage) parts.push(`车间日历：${stoppage.label || "停机"}｜${stoppage.source || "设备日历"}`);
    return parts.join("；");
  }
  let ganttGapPopoverNode = null,
    ganttGapPopoverBound = false;
  function xinlanHideGanttGapPopover() {
    ganttGapPopoverNode?.classList.add("hidden");
  }
  function xinlanShowGanttGapPopover(rect, range, reason) {
    if (!ganttGapPopoverNode || !ganttGapPopoverNode.isConnected) {
      ganttGapPopoverNode = document.createElement("div");
      ganttGapPopoverNode.className = "gantt-gap-popover hidden";
      document.body.appendChild(ganttGapPopoverNode);
    }
    if (!ganttGapPopoverBound) {
      ganttGapPopoverBound = true;
      const hide = () => xinlanHideGanttGapPopover();
      document.addEventListener(
        "click",
        (event) => {
          if (event.target instanceof Element && event.target.closest(".task-gap")) return;
          hide();
        },
        true,
      );
      document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") hide();
      });
      window.addEventListener("resize", hide);
    }
    // 甘特容器有 overflow 裁剪，浮层必须 fixed 后手工摆位。
    ganttGapPopoverNode.innerHTML = `<b>非生产时段</b><span class="gap-range">${F(range)}</span><span class="gap-reason">原因：${F(reason)}</span><span class="gap-tip">实心色块为生产片段，点击可打开任务详情</span>`;
    ganttGapPopoverNode.classList.remove("hidden");
    const width = ganttGapPopoverNode.offsetWidth, height = ganttGapPopoverNode.offsetHeight;
    let left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)),
      top = rect.bottom + 8;
    if (top + height > window.innerHeight - 8) top = Math.max(8, rect.top - height - 8);
    ganttGapPopoverNode.style.left = `${left}px`;
    ganttGapPopoverNode.style.top = `${top}px`;
  }
  function xinlanGanttOffsetDays(date, rangeStart = s) {
    if (!(date instanceof Date)) return 0;
    const base = new Date(rangeStart);
    base.setHours(0, 0, 0, 0);
    return (date - base) / 864e5;
  }
  // 两个车间共用同一套日级时间轴。后端任务的 start_at/end_at 仍保留小时精度，
  // 用于设备冲突、班次日历和交接校验；甘特图只按生产日展示，避免染色按小时、
  // 织造按天造成时间范围和任务条口径不一致。
  function xinlanGanttScale() {
    return {
      hourly: false,
      dayW: 92,
      hourW: 92,
      pad: 0,
      minW: 6,
      minEdit: 18,
    };
  }
  function xinlanSnapHalfHour(hours) {
    return Math.round(Number(hours || 0) * 2) / 2;
  }
  function xinlanGanttSnapshot(plan) {
    if (!plan) return null;
    return {
      machine: plan.machine,
      workshop: plan.workshop,
      start: plan.start,
      duration: plan.duration,
      ganttStartAt: plan.ganttStartAt,
      ganttDurationHours: plan.ganttDurationHours,
      ganttManualDurationChanged: plan.ganttManualDurationChanged,
      ganttDeviceDurationRecalculated: plan.ganttDeviceDurationRecalculated,
      ganttDraft: plan.ganttDraft,
      conflict: plan.conflict,
      manualAdjusted: plan.manualAdjusted,
      manualAdjustedAt: plan.manualAdjustedAt,
      manualAdjustedBy: plan.manualAdjustedBy,
      adjustmentSource: plan.adjustmentSource,
      planSource: plan.planSource,
    };
  }
  function xinlanRestoreGanttState(plan, snapshot) {
    if (!plan || !snapshot) return;
    ["machine","workshop","start","duration","ganttStartAt","ganttDurationHours","ganttManualDurationChanged","ganttDeviceDurationRecalculated","ganttDraft","conflict","manualAdjusted","manualAdjustedAt","manualAdjustedBy","adjustmentSource","planSource"].forEach((key) => {
      if (snapshot[key] === undefined) delete plan[key];
      else plan[key] = snapshot[key];
    });
  }
  function xinlanRestorePlanSnapshot(plan, snapshot) {
    if (!plan || !snapshot) return;
    Object.keys(plan).forEach((key) => { if (!(key in snapshot)) delete plan[key]; });
    Object.assign(plan, snapshot);
  }
  function xinlanCurrentGanttUser() {
    return String(e("currentUserName")?.textContent || "admin").trim() || "admin";
  }
  function xinlanCurrentGanttRole() {
    return e("currentRoleSelect")?.value || "SYSTEM_ADMIN";
  }
  function xinlanGanttRoleCanAdjust() {
    const role = xinlanCurrentGanttRole();
    const configurable = window.XinlanGanttAdjustPermissions;
    if (configurable && configurable[role] === false) return false;
    return ["SYSTEM_ADMIN", "PLAN_SUPERVISOR", "PLANNER"].includes(role) || configurable?.[role] === true;
  }
  function xinlanGanttFindChain(taskId) {
    return E.find((chain) => xinlanChainWeaveIds(chain).includes(taskId) || (chain.dyeIds || []).includes(taskId));
  }
  function xinlanGanttChainKey(plan) {
    return xinlanGanttFindChain(plan?.id)?.id || plan?.linkId || plan?.order || plan?.id || "";
  }
  function xinlanGanttPlanMesDispatched(plan) {
    const chain = xinlanGanttFindChain(plan?.id);
    return Boolean(plan && (plan.publishStatus === "received" || plan.taskStage === "received" || chain?.mesDispatched || chain?.dispatchStatus === "RECEIVED"));
  }
  function xinlanGanttPlanReadOnly(plan) {
    return Boolean(plan && (["running", "completed"].includes(plan.status) || ["running", "completed"].includes(plan.taskStage) || Number(plan.productionProgress || 0) > 0));
  }
  function xinlanGanttPlanNeedsUnlock(plan) {
    if (!plan || xinlanGanttPlanReadOnly(plan) || !xinlanGanttPlanMesDispatched(plan)) return false;
    return !ganttUnlockedMesChainIds.has(xinlanGanttChainKey(plan));
  }
  function xinlanGanttBaseAdjustable(plan) {
    return Boolean(plan && plan.start && plan.machine && xinlanWorkshopVisiblePlan(plan) && ["scheduled", "locked"].includes(plan.status) && !xinlanGanttPlanReadOnly(plan));
  }
  function xinlanGanttEditable(plan) {
    return Boolean(ganttEditMode && xinlanGanttBaseAdjustable(plan) && !xinlanGanttPlanNeedsUnlock(plan));
  }
  function xinlanGanttTaskLockText(plan) {
    if (xinlanGanttPlanReadOnly(plan)) return plan?.status === "completed" ? "已完成，只读" : "生产中，只读";
    if (xinlanGanttPlanNeedsUnlock(plan)) return "MES已下发，需解锁后调整";
    return "";
  }
  function xinlanGanttDraftPlans() {
    return [...ganttAdjustedTaskIds].map((taskId) => A.find((plan) => plan.id === taskId)).filter(Boolean);
  }
  function xinlanGanttLoadLocks() {
    try {
      const rows = JSON.parse(localStorage.getItem("xinlanGanttEditLocks") || "{}");
      const now = Date.now();
      Object.keys(rows).forEach((key) => { if (!rows[key]?.at || now - Number(rows[key].at) > 2 * 36e5) delete rows[key]; });
      return rows;
    } catch (_) { return {}; }
  }
  function xinlanGanttSaveLocks(rows) {
    try { localStorage.setItem("xinlanGanttEditLocks", JSON.stringify(rows || {})); } catch (_) {}
  }
  function xinlanAcquireGanttChainLock(plan) {
    const key = xinlanGanttChainKey(plan);
    if (!key) return true;
    const rows = xinlanGanttLoadLocks(), user = xinlanCurrentGanttUser(), lock = rows[key];
    if (lock && lock.user && lock.user !== user) {
      he(`该生产链路正由${lock.user}调整，请稍后再试`, "danger");
      return false;
    }
    rows[key] = { user, at: Date.now(), mode: d };
    xinlanGanttSaveLocks(rows);
    ganttEditOwnedChainIds.add(key);
    return true;
  }
  function xinlanReleaseGanttChainLocks() {
    const rows = xinlanGanttLoadLocks(), user = xinlanCurrentGanttUser();
    ganttEditOwnedChainIds.forEach((key) => { if (rows[key]?.user === user) delete rows[key]; });
    xinlanGanttSaveLocks(rows);
    ganttEditOwnedChainIds.clear();
  }
  function xinlanUpdateGanttAdjustControls() {
    const count = ganttAdjustedTaskIds.size,
      hint = e("ganttPendingHint"), save = e("saveGanttAdjustBtn"), undo = e("undoGanttAdjustBtn"), redo = e("redoGanttAdjustBtn"), restore = e("restoreGanttAdjustBtn"),
      enter = e("enterGanttAdjustBtn"), active = e("ganttEditActiveActions"), badge = e("ganttEditModeBadge");
    if (hint) {
      hint.textContent = count ? `有 ${count} 项未确认调整` : "无未保存调整";
      hint.classList.toggle("pending", count > 0);
    }
    if (save) save.disabled = !count;
    if (undo) undo.disabled = !ganttUndoStack.length;
    if (redo) redo.disabled = !ganttRedoStack.length;
    if (restore) restore.disabled = !count;
    if (enter) enter.classList.toggle("hidden", ganttEditMode);
    if (active) active.classList.toggle("hidden", !ganttEditMode);
    if (badge) {
      badge.textContent = ganttEditMode ? "调整模式" : "浏览模式";
      badge.classList.toggle("editing", ganttEditMode);
    }
    document.body.classList.toggle("gantt-adjust-mode", ganttEditMode);
  }
  function xinlanBeginGanttDraft(plan) {
    if (!plan || !xinlanAcquireGanttChainLock(plan)) return false;
    if (!ganttDraftSnapshots.has(plan.id)) ganttDraftSnapshots.set(plan.id, { ...plan });
    return true;
  }
  function xinlanPushGanttOperation(plan, before, label) {
    if (!plan || !before) return;
    const after = xinlanGanttSnapshot(plan);
    if (JSON.stringify(before) === JSON.stringify(after)) return;
    ganttUndoStack.push({ taskId: plan.id, before, after, label: label || "调整任务" });
    if (ganttUndoStack.length > 80) ganttUndoStack.shift();
    ganttRedoStack.length = 0;
    ganttAdjustedTaskIds.add(plan.id);
    plan.ganttDraft = true;
    xinlanUpdateGanttAdjustControls();
  }
  function xinlanEnterGanttAdjustMode() {
    if (!["weaving", "dye"].includes(d)) return void he("请先进入染色或织造车间排产页面", "danger");
    if (!xinlanGanttRoleCanAdjust()) return void he("当前角色没有甘特计划调整权限", "danger");
    n = "gantt";
    e("ganttView")?.classList.remove("hidden");
    e("tableView")?.classList.add("hidden");
    e("ganttViewBtn")?.classList.add("active");
    e("tableViewBtn")?.classList.remove("active");
    ganttEditMode = true;
    ganttFocusedTaskId = null;
    xinlanUpdateGanttAdjustControls();
    xe();
    he("已进入调整模式：支持30分钟粒度移动、拉伸时长和更换兼容设备；确认前不会改写正式计划", "success");
  }
  function xinlanResetGanttDraftState({ restore = false, exitMode = false } = {}) {
    if (restore) ganttDraftSnapshots.forEach((snapshot, taskId) => xinlanRestorePlanSnapshot(A.find((plan) => plan.id === taskId), snapshot));
    ganttDraftSnapshots.clear();
    ganttAdjustedTaskIds.clear();
    ganttUndoStack.length = 0;
    ganttRedoStack.length = 0;
    ganttUnlockedMesChainIds.clear();
    xinlanReleaseGanttChainLocks();
    if (exitMode) ganttEditMode = false;
    xinlanUpdateGanttAdjustControls();
    Pt();
  }
  function xinlanExitGanttAdjustMode() {
    if (!ganttEditMode) return;
    if (!ganttAdjustedTaskIds.size) {
      xinlanResetGanttDraftState({ exitMode: true });
      return void he("已退出调整模式");
    }
    Je("退出调整模式", `<div class="gantt-confirm-message"><b>当前有 ${ganttAdjustedTaskIds.size} 项未确认调整</b><p>退出后将恢复本次调整前的正式计划，未确认内容不会保存。</p></div>`, () => {
      xinlanResetGanttDraftState({ restore: true, exitMode: true });
      he("已放弃本次未确认调整并恢复原计划");
      return true;
    }, "放弃并退出");
  }
  function xinlanRequestMesUnlockForGantt(plan) {
    if (!plan || xinlanGanttPlanReadOnly(plan)) return void he("生产中或已完成任务只读，禁止调整", "danger");
    const chainKey = xinlanGanttChainKey(plan);
    Je("解锁MES已下发计划", `<div class="gantt-unlock-box"><div class="gantt-unlock-title">${F(plan.order)} · ${F(plan.id)}</div><div class="gantt-unlock-note">MES已下发任务默认锁定。有调整权限的计划员可直接解锁，但必须填写原因；解锁和后续变更都会写入操作日志。</div><label>解锁原因 <span class="required">*</span></label><textarea id="ganttUnlockReason" rows="4" placeholder="例如：设备故障，需调整至其他兼容机台"></textarea></div>`, () => {
      const reason = String(e("ganttUnlockReason")?.value || "").trim();
      if (!reason) { he("请填写解锁原因", "danger"); return false; }
      ganttUnlockedMesChainIds.add(chainKey);
      const at = xinlanExecutionNow();
      const chain = xinlanGanttFindChain(plan.id);
      if (chain) { chain.ganttManualUnlockReason = reason; chain.ganttManualUnlockedAt = at; chain.ganttManualUnlockedBy = xinlanCurrentGanttUser(); }
      apsExecutionAudit.unshift({ at, action: "MES计划解锁调整", versionNo: chain?.planVersionNo || apsCurrentVersion?.versionNo || "正式计划", operator: xinlanCurrentGanttUser(), detail: `${plan.order}/${chainKey} 解锁原因：${reason}` });
      xe();
      he("已解锁当前链路，可在调整模式下修改甘特计划", "success");
      return true;
    }, "确认解锁");
  }
  function xinlanGanttMachineConflict(plan) {
    if (!plan?.machine) return false;
    return A.some((other) => xinlanPlansOverlapInTime(plan, other));
  }
  function xinlanGanttMachineCompatible(plan) {
    if (!plan?.machine) return false;
    const machine = me(plan.machine);
    if (!machine || !xinlanMachineCompatible(plan, machine)) return false;
    const mappedMachineId = window.XinlanMasterData?.getMappedMachineId?.(plan) || "";
    if (mappedMachineId && mappedMachineId !== plan.machine) return false;
    return machine.status !== "maintain";
  }
  function xinlanGanttRecalculateDurationForMachine(plan, oldMachineId, newMachineId, oldHours) {
    if (!plan || !oldMachineId || !newMachineId || oldMachineId === newMachineId) return oldHours;
    const oldMachine = me(oldMachineId), newMachine = me(newMachineId);
    if (!oldMachine?.capacity || !newMachine?.capacity) return oldHours;
    const recalculated = xinlanSnapHalfHour(oldHours * Number(oldMachine.capacity) / Number(newMachine.capacity));
    return Math.max(0.5, recalculated || oldHours);
  }
  function xinlanGanttPointerEditStart(event, bar, mode = "move") {
    if (!ganttEditMode || event.button !== 0) return;
    const plan = A.find((row) => row.id === bar.dataset.task);
    if (!plan) return;
    event.preventDefault();
    event.stopPropagation();
    ganttFocusedTaskId = plan.id;
    const lockText = xinlanGanttTaskLockText(plan);
    if (xinlanGanttPlanReadOnly(plan)) return void he(lockText || "当前任务只读", "danger");
    if (xinlanGanttPlanNeedsUnlock(plan)) return void xinlanRequestMesUnlockForGantt(plan);
    if (!xinlanGanttBaseAdjustable(plan)) return void he("当前任务不允许从甘特图调整", "danger");
    if (!xinlanBeginGanttDraft(plan)) return;
    const before = xinlanGanttSnapshot(plan), initialStart = xinlanGanttStartDate(plan), initialHours = xinlanGanttDurationHours(plan), initialMachine = plan.machine;
    if (!initialStart) return;
    const scroll = e("timelineScroll"), initialRect = bar.getBoundingClientRect();
    ganttPointerSession = { plan, bar, mode, before, initialStart, initialHours, initialMachine, startX: event.clientX, startY: event.clientY, targetMachine: initialMachine, deltaHours: 0, moved: false, scrollLeft: scroll?.scrollLeft || 0, barLeft: parseFloat(bar.style.left || 0), barWidth: parseFloat(bar.style.width || initialRect.width) };
    bar.classList.add("gantt-dragging");
    bar.setPointerCapture?.(event.pointerId);
    // 拖拽期间不切车间，刻度在会话开始时取一次即可。
    const scale = xinlanGanttScale();
    const onMove = (moveEvent) => {
      const session = ganttPointerSession;
      if (!session || session.plan.id !== plan.id) return;
      const deltaPx = moveEvent.clientX - session.startX, deltaHours = xinlanSnapHalfHour((deltaPx / scale.dayW) * 24);
      session.deltaHours = deltaHours;
      session.moved = session.moved || Math.abs(deltaPx) > 2 || Math.abs(moveEvent.clientY - session.startY) > 3;
      const row = document.elementFromPoint(moveEvent.clientX, moveEvent.clientY)?.closest?.(".timeline-row");
      if (mode === "move" && row?.dataset.machine) {
        session.targetMachine = row.dataset.machine;
        document.querySelectorAll(".timeline-row").forEach((node) => node.classList.toggle("drop-hover", node === row));
      }
      if (mode === "move") bar.style.transform = `translateX(${(deltaHours / 24) * scale.dayW}px)`;
      else if (mode === "resize-right") bar.style.width = `${Math.max(scale.minEdit, session.barWidth + (deltaHours / 24) * scale.dayW)}px`;
      else if (mode === "resize-left") {
        const shift = Math.min(session.barWidth - scale.minEdit, (deltaHours / 24) * scale.dayW);
        bar.style.transform = `translateX(${shift}px)`;
        bar.style.width = `${Math.max(scale.minEdit, session.barWidth - shift)}px`;
      }
    };
    const onUp = (upEvent) => {
      const session = ganttPointerSession;
      ganttPointerSession = null;
      bar.releasePointerCapture?.(event.pointerId);
      bar.removeEventListener("pointermove", onMove);
      bar.removeEventListener("pointerup", onUp);
      bar.removeEventListener("pointercancel", onUp);
      document.querySelectorAll(".timeline-row").forEach((node) => node.classList.remove("drop-hover"));
      bar.classList.remove("gantt-dragging");
      bar.style.transform = "";
      if (!session?.moved) { xe(); return; }
      let start = new Date(session.initialStart), hours = session.initialHours;
      if (mode === "move") {
        start = new Date(start.getTime() + session.deltaHours * 36e5);
        const target = me(session.targetMachine);
        const targetMachineId = target?.id || session.initialMachine;
        if (targetMachineId !== session.initialMachine) {
          hours = xinlanGanttRecalculateDurationForMachine(plan, session.initialMachine, targetMachineId, hours);
          plan.ganttDeviceDurationRecalculated = true;
          plan.machine = targetMachineId;
          plan.workshop = target?.workshop || plan.workshop;
        }
      } else if (mode === "resize-right") {
        hours = Math.max(0.5, xinlanSnapHalfHour(session.initialHours + session.deltaHours));
        plan.ganttManualDurationChanged = true;
      } else if (mode === "resize-left") {
        const maxDelta = session.initialHours - 0.5;
        const applied = Math.min(maxDelta, session.deltaHours);
        start = new Date(start.getTime() + applied * 36e5);
        hours = Math.max(0.5, xinlanSnapHalfHour(session.initialHours - applied));
        plan.ganttManualDurationChanged = true;
      }
      start = xinlanNormalizeGanttStartForMachine(start, plan.machine);
      plan.ganttStartAt = `${H(start)} ${String(start.getHours()).padStart(2, "0")}:${String(start.getMinutes()).padStart(2, "0")}`;
      plan.ganttDurationHours = hours;
      plan.start = H(start);
      plan.conflict = xinlanGanttMachineConflict(plan);
      plan.ganttDraft = true;
      xinlanPushGanttOperation(plan, session.before, mode === "move" ? (plan.machine !== session.initialMachine ? "更换设备并调整时间" : "移动任务时窗") : "人工调整任务时长");
      const machineName = me(plan.machine)?.name || plan.machine;
      he(plan.conflict ? `${plan.order}草稿存在设备时窗冲突，确认时将阻断` : `已形成调整草稿：${plan.order} → ${machineName} · ${xinlanFormatGanttDateTime(xinlanGanttStartDate(plan))}`, plan.conflict ? "danger" : "success");
      Pt();
    };
    bar.addEventListener("pointermove", onMove);
    bar.addEventListener("pointerup", onUp);
    bar.addEventListener("pointercancel", onUp);
  }
  function xinlanUndoGanttStep() {
    const op = ganttUndoStack.pop();
    if (!op) return;
    const plan = A.find((row) => row.id === op.taskId);
    if (!plan) return;
    xinlanRestoreGanttState(plan, op.before);
    ganttRedoStack.push(op);
    if (ganttDraftSnapshots.has(plan.id) && JSON.stringify(xinlanGanttSnapshot(plan)) === JSON.stringify(xinlanGanttSnapshot(ganttDraftSnapshots.get(plan.id)))) {
      ganttAdjustedTaskIds.delete(plan.id); delete plan.ganttDraft;
    }
    xinlanUpdateGanttAdjustControls();
    Pt();
    he(`已撤销：${op.label}`);
  }
  function xinlanRedoGanttStep() {
    const op = ganttRedoStack.pop();
    if (!op) return;
    const plan = A.find((row) => row.id === op.taskId);
    if (!plan) return;
    xinlanRestoreGanttState(plan, op.after);
    plan.ganttDraft = true;
    ganttAdjustedTaskIds.add(plan.id);
    ganttUndoStack.push(op);
    xinlanUpdateGanttAdjustControls();
    Pt();
    he(`已重做：${op.label}`);
  }
  function xinlanRestoreAllGanttDrafts() {
    if (!ganttAdjustedTaskIds.size) return;
    ganttDraftSnapshots.forEach((snapshot, taskId) => xinlanRestorePlanSnapshot(A.find((plan) => plan.id === taskId), snapshot));
    const count = ganttAdjustedTaskIds.size;
    ganttAdjustedTaskIds.clear(); ganttUndoStack.length = 0; ganttRedoStack.length = 0;
    ganttDraftSnapshots.clear(); ganttFocusedTaskId = null;
    xinlanReleaseGanttChainLocks();
    xinlanUpdateGanttAdjustControls(); Pt();
    he(`已恢复本次调整前的正式计划，共 ${count} 项`);
  }
  function xinlanGanttChangeRows() {
    return xinlanGanttDraftPlans().map((plan) => {
      const old = ganttDraftSnapshots.get(plan.id) || {}, oldPlan = { ...plan, ...old };
      return {
        plan,
        old,
        oldMachine: old.machine || plan.machine,
        newMachine: plan.machine,
        oldStart: xinlanGanttStartDate(oldPlan),
        newStart: xinlanGanttStartDate(plan),
        oldEnd: xinlanGanttEndDate(oldPlan),
        newEnd: xinlanGanttEndDate(plan),
        oldHours: xinlanGanttDurationHours(oldPlan),
        newHours: xinlanGanttDurationHours(plan),
      };
    });
  }
  function xinlanGanttDirectHardIssues() {
    const issues = [];
    xinlanGanttDraftPlans().forEach((plan) => {
      if (xinlanGanttPlanReadOnly(plan)) issues.push(`${plan.order}/${plan.id} 已进入生产或完成状态，只读`);
      if (xinlanGanttPlanNeedsUnlock(plan)) issues.push(`${plan.order}/${plan.id} MES已下发但尚未解锁`);
      if (!xinlanGanttMachineCompatible(plan)) issues.push(`${plan.order}/${plan.id} 与 ${me(plan.machine)?.name || plan.machine} 工艺/设备能力不兼容`);
      if (xinlanGanttMachineConflict(plan)) issues.push(`${plan.order}/${plan.id} 与目标设备其他任务或停机时段冲突`);
      if (plan.process === "织造") {
        try {
          const beamCheck = ve(plan), reedCheck = U(plan), original = ganttDraftSnapshots.get(plan.id) || {};
          const machineChanged = original.machine && original.machine !== plan.machine;
          if (machineChanged && beamCheck && beamCheck.lockable === false) issues.push(`${plan.order}/${plan.id} 织轴与新织机不兼容或目标时窗不可用`);
          if (reedCheck && reedCheck.ready === false && reedCheck.resultClass === "bad") issues.push(`${plan.order}/${plan.id} ${reedCheck.resultText || "钢筘目标时窗不足"}`);
        } catch (_) {}
      }
    });
    return [...new Set(issues)];
  }
  function xinlanGanttWarnings() {
    const warnings = [];
    xinlanGanttDraftPlans().forEach((plan) => {
      if (be(plan) && !plan.conflict) warnings.push(`${plan.order}/${plan.id} 调整后仍存在物料、交期或资源风险；风险约束允许确认，但需持续跟踪`);
      if (plan.ganttManualDurationChanged) warnings.push(`${plan.order}/${plan.id} 人工修改了任务时长，确认时必须记录调整原因`);
    });
    return [...new Set(warnings)];
  }
  function xinlanGanttBuildSuggestions() {
    const suggestions = [], notes = [];
    const changed = xinlanGanttDraftPlans(), changedIds = new Set(changed.map((plan) => plan.id));
    const chains = [...new Set(changed.map((plan) => xinlanGanttFindChain(plan.id)).filter(Boolean))];
    chains.forEach((chain) => {
      const dyes = (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean), weaves = xinlanChainWeaves(chain),
        dyeChanged = dyes.some((plan) => changedIds.has(plan.id)), weaveChanged = weaves.some((plan) => changedIds.has(plan.id));
      const latestDyeEnd = dyes.map(xinlanGanttEndDate).filter(Boolean).sort((x, y) => y - x)[0];
      if (dyeChanged && latestDyeEnd) {
        const handoverMinutes = Math.max(0, ...dyes.map((plan) => xinlanHandoverPolicy(plan).totalMinutes).filter((value) => Number.isFinite(value)));
        let impacted = 0;
        weaves.forEach((weave) => {
          const ws = xinlanGanttStartDate(weave); if (!ws) return;
          const required = new Date(latestDyeEnd.getTime() + handoverMinutes * 6e4);
          if (ws < required) {
            impacted++;
            if (xinlanGanttPlanReadOnly(weave)) notes.push(`${chain.order} 后续织造 ${weave.id} 已生产/完成，不能联动调整；当前染色草稿需继续修改`);
            else suggestions.push({ id: `SUG-${chain.id}-${weave.id}`, chainId: chain.id, taskId: weave.id, type: "shift-weave", checked: true, targetStart: required, label: `${weave.order}/${weave.id} 建议顺延至 ${xinlanFormatGanttDateTime(required)}，保持配置的染色后交接时间` });
          }
        });
        if (!impacted) notes.push(`${chain.order}：本次染色调整不影响后续织造任务`);
      }
      if (weaveChanged && latestDyeEnd) {
        const invalid = weaves.filter((weave) => changedIds.has(weave.id) && xinlanGanttStartDate(weave) < latestDyeEnd);
        if (!invalid.length) notes.push(`${chain.order}：本次织造调整不影响染色任务`);
        else if (dyes.some((plan) => xinlanGanttPlanReadOnly(plan))) notes.push(`${chain.order}：上游染色已生产/完成，不能反向调整染色；请将织造任务调整到染色完成之后`);
        else notes.push(`${chain.order}：织造草稿早于染色完成，系统不自动反推染色；可继续人工调整织造或单独调整未开工染色任务`);
      }
    });
    return { suggestions, notes };
  }
  function xinlanApplyGanttSuggestion(suggestion) {
    const plan = A.find((row) => row.id === suggestion.taskId);
    if (!plan || xinlanGanttPlanReadOnly(plan)) return false;
    if (xinlanGanttPlanNeedsUnlock(plan)) return false;
    if (!xinlanBeginGanttDraft(plan)) return false;
    const before = xinlanGanttSnapshot(plan);
    if (suggestion.type === "shift-weave") {
      const target = suggestion.targetStart;
      plan.ganttStartAt = `${H(target)} ${String(target.getHours()).padStart(2, "0")}:${String(target.getMinutes()).padStart(2, "0")}`;
      plan.start = H(target);
      plan.ganttDraft = true;
      plan.conflict = xinlanGanttMachineConflict(plan);
      xinlanPushGanttOperation(plan, before, "采纳联动顺延建议");
      return true;
    }
    return false;
  }
  function xinlanGanttChainOrderIssues() {
    const issues = [], chains = [...new Set(xinlanGanttDraftPlans().map((plan) => xinlanGanttFindChain(plan.id)).filter(Boolean))];
    chains.forEach((chain) => {
      const dyes = (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean), weaves = xinlanChainWeaves(chain);
      if (!dyes.length || !weaves.length) return;
      const latestDyeEnd = dyes.map(xinlanGanttEndDate).filter(Boolean).sort((x,y) => y-x)[0];
      const earliestWeave = weaves.map(xinlanGanttStartDate).filter(Boolean).sort((x,y) => x-y)[0];
      if (latestDyeEnd && earliestWeave && earliestWeave < latestDyeEnd) issues.push(`${chain.order}/${chain.id} 织造开工早于染色完成，工序顺序不成立`);
    });
    return issues;
  }
  function xinlanRefreshChainAfterGantt(chain, changedPlans, adjustedAt) {
    const dyes = (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean), weaves = xinlanChainWeaves(chain);
    if (!dyes.length || !weaves.length) return;
    const latestDyeEnd = dyes.map(xinlanGanttEndDate).filter(Boolean).sort((x,y) => y-x)[0], earliestDyeStart = dyes.map(xinlanGanttStartDate).filter(Boolean).sort((x,y) => x-y)[0],
      earliestWeaveStart = weaves.map(xinlanGanttStartDate).filter(Boolean).sort((x,y) => x-y)[0], latestWeaveFinish = weaves.map(xinlanGanttEndDate).filter(Boolean).sort((x,y) => y-x)[0];
    if (!latestDyeEnd || !earliestDyeStart || !earliestWeaveStart || !latestWeaveFinish) return;
    const handoverMinutes = Math.max(0, ...dyes.map((plan) => xinlanHandoverPolicy(plan).totalMinutes).filter((value) => Number.isFinite(value))),
      beamNeedMoment = new Date(earliestWeaveStart.getTime() - handoverMinutes * 6e4), yarnLatestMoment = xinlanChainWarpingWindow(chain).preparationStart,
      beamOutput = xinlanChainBeamOutput(chain),
      buffer = beamOutput ? Math.round((beamNeedMoment - beamOutput) / 36e5) : null;
    chain.beamNeedAt = xinlanFormatGanttDateTime(beamNeedMoment).replaceAll("/", "-");
    chain.handover = beamOutput ? xinlanFormatGanttDateTime(beamOutput).replaceAll("/", "-") : "待确认";
    chain.buffer = buffer;
    chain.status = buffer !== null && buffer >= 0 ? (buffer < 12 ? "tight" : "normal") : "risk";
    chain.yarnLatestAt = yarnLatestMoment || "";
    chain.expectedFinish = H(latestWeaveFinish);
    chain.expectedFinishAt = xinlanFormatGanttDateTime(latestWeaveFinish).replaceAll("/", "-");
    chain.stage = chain.mesDispatched ? "mesDispatched" : "linkedScheduled";
    chain.trialScheduled = false;
    chain.softReserved = false;
    chain.planConfirmed = true;
    chain.linkedScheduled = true;
    chain.ganttAdjusted = true;
    chain.ganttAdjustedAt = adjustedAt;
    chain.ganttAdjustedBy = xinlanCurrentGanttUser();
    chain.ganttAdjustedTasks = changedPlans.filter((plan) => xinlanGanttFindChain(plan.id)?.id === chain.id).map((plan) => plan.id);
    chain.scheduleTrace = { ...(chain.scheduleTrace || {}), beamNeedAt: chain.beamNeedAt, handover: chain.handover, bufferHours: chain.buffer, weaveFinish: chain.expectedFinishAt, latestDyeFinishAt: xinlanFormatGanttDateTime(latestDyeEnd), weaveStartAt: xinlanFormatGanttDateTime(earliestWeaveStart), yarnLatestAt: chain.yarnLatestAt, adjustmentSource: "车间甘特图人工调整", adjustedAt, adjustedBy: chain.ganttAdjustedBy };
  }
  async function xinlanFinalizeGanttAdjustments(reason, selectedSuggestionIds = []) {
    const { suggestions } = xinlanGanttBuildSuggestions();
    suggestions.filter((row) => selectedSuggestionIds.includes(row.id)).forEach(xinlanApplyGanttSuggestion);
    const hardIssues = [...xinlanGanttDirectHardIssues(), ...xinlanGanttChainOrderIssues()];
    if (hardIssues.length) return { ok: false, issues: [...new Set(hardIssues)] };
    const plans = xinlanGanttDraftPlans(), adjustedAt = xinlanExecutionNow(), affectedChains = [...new Set(plans.map((plan) => xinlanGanttFindChain(plan.id)).filter(Boolean))];
    const historyChanges = xinlanGanttChangeRows().map((row) => ({ taskId: row.plan.id, order: row.plan.order, process: row.plan.process, oldMachine: row.oldMachine, newMachine: row.newMachine, oldStart: xinlanFormatGanttDateTime(row.oldStart), newStart: xinlanFormatGanttDateTime(row.newStart), oldEnd: xinlanFormatGanttDateTime(row.oldEnd), newEnd: xinlanFormatGanttDateTime(row.newEnd), oldHours: row.oldHours, newHours: row.newHours }));
    let saved;
    try {
      if (!window.XinlanScheduleApi?.adjustMany) throw new Error("排产保存接口尚未就绪，请刷新后重试");
      const items = plans.map((plan) => {
        const start = xinlanGanttStartDate(plan), end = xinlanGanttEndDate(plan);
        if (!Number.isInteger(plan.backendTaskId) || !Number.isInteger(plan.backendVersion) || !start || !end)
          throw new Error("任务数据尚未同步完整，请刷新后重试");
        return {task_id: plan.backendTaskId, expected_version: plan.backendVersion,
          machine_code: plan.machine, start_at: start.toISOString(), end_at: end.toISOString()};
      });
      saved = await window.XinlanScheduleApi.adjustMany(items, reason);
      const rows = saved?.tasks;
      if (!Array.isArray(rows) || rows.length !== plans.length) throw new Error("保存响应不完整，请刷新核对后重试");
      rows.forEach((row) => {
        const plan = plans.find((item) => item.backendTaskId === row.id);
        if (plan) { plan.backendVersion = Number(row.version); plan.ganttEndAt = row.end_at; }
      });
    } catch (error) {
      return {ok: false, issues: [`保存失败：${error.message}`]};
    }
    const nextManualVersion = Math.max(0, ...A.map((plan) => Number(plan.manualAdjustmentVersion || 0))) + 1;
    const manualVersionLabel = `人工调整V${nextManualVersion}`;
    plans.forEach((plan) => {
      const start = xinlanGanttStartDate(plan), hours = xinlanGanttDurationHours(plan);
      if (start) plan.start = H(start);
      plan.duration = Math.max(1, Math.ceil(hours / 24));
      plan.ganttDurationHours = hours;
      plan.status = plan.status === "scheduled" ? "locked" : plan.status;
      plan.taskStage = plan.taskStage === "trialScheduled" ? "formalScheduled" : (plan.taskStage || "formalScheduled");
      plan.softReserved = false;
      plan.hardReserved = true;
      plan.conflict = false;
      plan.manualAdjusted = true;
      plan.manualAdjustedAt = adjustedAt;
      plan.manualAdjustedBy = xinlanCurrentGanttUser();
      plan.manualAdjustReason = reason;
      plan.adjustmentSource = "车间甘特图";
      plan.planSource = "manual";
      plan.manualAdjustmentVersion = nextManualVersion;
      plan.manualAdjustmentLabel = manualVersionLabel;
      delete plan.ganttDraft;
    });
    affectedChains.forEach((chain) => {
      xinlanRefreshChainAfterGantt(chain, plans, adjustedAt);
      if (chain.mesDispatched || chain.dispatchStatus === "RECEIVED") {
        chain.mesChangePending = true;
        chain.mesChangePendingAt = adjustedAt;
      }
      chain.planSource = "manual";
      chain.manualAdjustmentVersion = nextManualVersion;
      chain.manualAdjustmentLabel = manualVersionLabel;
    });
    ganttAdjustmentHistory.unshift({ id: `GADJ-${String(ganttAdjustmentHistory.length + 1).padStart(4, "0")}`, versionLabel: manualVersionLabel, at: adjustedAt, operator: xinlanCurrentGanttUser(), role: xinlanCurrentGanttRole(), reason, mode: d, chainIds: affectedChains.map((chain) => chain.id), changes: historyChanges, suggestionIds: selectedSuggestionIds });
    apsExecutionAudit.unshift({ at: adjustedAt, action: "车间甘特人工调整", versionNo: apsCurrentVersion?.versionNo || affectedChains[0]?.planVersionNo || "正式计划", operator: xinlanCurrentGanttUser(), detail: `${plans.map((plan) => plan.id).join("、")} 已形成新的正式计划；原因：${reason}${affectedChains.some((chain) => chain.mesChangePending) ? "；MES已下发链路已标记待同步变更" : ""}` });
    window.dispatchEvent(new CustomEvent("xinlan:gantt-adjusted", { detail: { taskIds: plans.map((plan) => plan.id), chainIds: affectedChains.map((chain) => chain.id), adjustedAt, planSource: "manual", persisted: true } }));
    xinlanResetGanttDraftState({ exitMode: true });
    he(`已确认 ${plans.length} 项人工调整，并同步更新 ${affectedChains.length} 条联动链路`, "success");
    return { ok: true };
  }
  function xinlanOpenGanttImpactReview() {
    if (!ganttAdjustedTaskIds.size) return;
    const changes = xinlanGanttChangeRows(), hard = xinlanGanttDirectHardIssues(), warnings = xinlanGanttWarnings(), impact = xinlanGanttBuildSuggestions();
    const changeHtml = changes.map((row) => `<tr><td><b>${F(row.plan.order)}</b><div class="gantt-review-sub">${F(row.plan.id)} · ${F(row.plan.process)}</div></td><td>${F(me(row.oldMachine)?.name || row.oldMachine)}<div class="gantt-review-sub">${xinlanFormatGanttDateTime(row.oldStart)} → ${xinlanFormatGanttDateTime(row.oldEnd)}</div></td><td>${F(me(row.newMachine)?.name || row.newMachine)}<div class="gantt-review-sub">${xinlanFormatGanttDateTime(row.newStart)} → ${xinlanFormatGanttDateTime(row.newEnd)}</div></td><td>${row.newHours !== row.oldHours ? `<span class="risk-text">${row.oldHours}h → ${row.newHours}h</span>` : `${row.newHours}h`}</td></tr>`).join("");
    const suggestionHtml = impact.suggestions.length ? impact.suggestions.map((row) => `<label class="gantt-suggestion-row"><input type="checkbox" data-gantt-suggestion="${F(row.id)}" ${row.checked ? "checked" : ""}/><span>${F(row.label)}</span></label>`).join("") : '<div class="gantt-impact-empty">当前调整无需联动移动其他任务。</div>';
    const hardHtml = hard.length ? `<div class="gantt-review-alert danger"><b>当前存在 ${hard.length} 项硬约束问题，不能确认</b>${hard.map((row) => `<span>• ${F(row)}</span>`).join("")}</div>` : '<div class="gantt-review-alert ok"><b>直接调整项硬约束校验通过</b><span>确认时还会在采纳联动建议后再次校验整条生产批次。</span></div>';
    const warningHtml = warnings.length ? `<div class="gantt-review-alert warn"><b>风险约束（允许确认）</b>${warnings.map((row) => `<span>• ${F(row)}</span>`).join("")}</div>` : "";
    Je("调整影响分析", `<div class="gantt-review"><div class="gantt-review-summary"><b>本次调整 ${changes.length} 个任务</b><span>30分钟粒度 · 整体事务提交 · 人工调整后成为新的正式计划</span></div>${hardHtml}${warningHtml}<div class="gantt-review-section"><div class="gantt-review-title">本次调整</div><div class="gantt-review-table-wrap"><table><thead><tr><th>任务</th><th>原计划</th><th>调整后</th><th>工时</th></tr></thead><tbody>${changeHtml}</tbody></table></div></div><div class="gantt-review-section"><div class="gantt-review-title">影响范围与系统建议</div>${impact.notes.map((note) => `<div class="gantt-impact-note">${F(note)}</div>`).join("")}${suggestionHtml}</div><div class="gantt-review-section"><label class="gantt-reason-label">调整原因 <span class="required">*</span></label><textarea id="ganttAdjustReason" rows="3" placeholder="请填写本次计划调整原因；若修改了任务时长，请说明人工修正工时的原因"></textarea><div class="gantt-review-footnote">若任一调整项存在硬约束冲突，本次所有任务都不会提交；可关闭窗口后继续在甘特图调整。</div><div id="ganttImpactFinalError"></div></div></div>`, async () => {
      const reason = String(e("ganttAdjustReason")?.value || "").trim();
      if (!reason) { he("请填写调整原因", "danger"); return false; }
      if (hard.length) { he("请先解决硬约束问题", "danger"); return false; }
      const selected = [...document.querySelectorAll("[data-gantt-suggestion]:checked")].map((node) => node.dataset.ganttSuggestion);
      const result = await xinlanFinalizeGanttAdjustments(reason, selected);
      if (!result.ok) {
        const box = e("ganttImpactFinalError");
        if (box) box.innerHTML = `<div class="gantt-review-alert danger"><b>本次调整未保存</b>${result.issues.map((row) => `<span>• ${F(row)}</span>`).join("")}</div>`;
        he("调整未保存，请查看具体原因并重试", "danger");
        return false;
      }
      return true;
    }, "确认调整");
    e("modalBox")?.classList.add("review-wide", "gantt-adjust-review-wide");
    if (e("modalConfirm")) e("modalConfirm").disabled = false;
  }
  function xinlanShowGanttAdjustHistory() {
    const rows = ganttAdjustmentHistory.length ? ganttAdjustmentHistory.map((item) => `<article class="gantt-history-card"><div class="gantt-history-head"><div><b>${F(item.versionLabel || item.id)} · ${F(item.operator)}</b><span>${F(item.at)} · ${item.mode === "dye" ? "染色车间" : "织造车间"}</span></div><em>${item.changes.length}项调整</em></div><div class="gantt-history-reason">原因：${F(item.reason)}</div>${item.changes.map((row) => `<div class="gantt-history-change"><b>${F(row.order)} / ${F(row.taskId)}</b><span>${F(me(row.oldMachine)?.name || row.oldMachine)} · ${F(row.oldStart)} → ${F(row.oldEnd)}</span><i>调整为</i><span>${F(me(row.newMachine)?.name || row.newMachine)} · ${F(row.newStart)} → ${F(row.newEnd)}</span></div>`).join("")}</article>`).join("") : '<div class="gantt-impact-empty">暂无已确认的甘特人工调整记录。</div>';
    Je("计划调整记录", `<div class="gantt-history-list">${rows}</div>`, () => true, "关闭");
    e("modalCancel").style.display = "none";
    e("modalBox")?.classList.add("review-wide");
  }
  function xinlanUndoGanttAdjustments() {
    xinlanRestoreAllGanttDrafts();
  }

  function xinlanGanttChainForPlan(plan) {
    if (!plan) return null;
    return E.find((chain) => xinlanChainWeaveIds(chain).includes(plan.id) || (chain.dyeIds || []).includes(plan.id)) || null;
  }
  function xinlanGanttVisiblePlan(plan) {
    return xinlanPlanMatchesCurrentWorkshop(plan) && xinlanWorkshopVisiblePlan(plan);
  }
  function xinlanClearGanttFocus(resetWindow = false) {
    ganttFocusedTaskId = null;
    if (resetWindow) s = new Date(a);
  }
  function xinlanActivateGanttForLocate(plan) {
    // “定位”必须确保目标任务在当前界面真实可见：强制切回甘特视图，
    // 并清理会把目标任务过滤掉的甘特侧临时条件。
    n = "gantt";
    document.querySelectorAll(".toggle-btn").forEach((button) =>
      button.classList.toggle("active", button.dataset.view === "gantt"),
    );
    e("ganttView")?.classList.remove("hidden");
    e("tableView")?.classList.add("hidden");

    if (f && plan && !be(plan)) {
      f = false;
      e("onlyRiskBtn") && (e("onlyRiskBtn").textContent = "仅看风险");
      e("onlyRiskBtn")?.classList.remove("primary");
    }

    const workshopFilter = e("ganttWorkshop");
    if (workshopFilter && plan?.workshop) {
      const optionExists = [...workshopFilter.options].some((option) => option.value === plan.workshop || option.textContent === plan.workshop);
      if (optionExists && workshopFilter.value !== plan.workshop) workshopFilter.value = plan.workshop;
    }
  }
  function xinlanFocusGanttTask(taskId, options = {}) {
    const plan = A.find((item) => item.id === taskId);
    if (!plan || !xinlanGanttVisiblePlan(plan)) {
      if (!options.silent) he("当前订单尚未形成可定位的甘特任务", "danger");
      return false;
    }
    const startAt = j(plan.start);
    if (Number.isNaN(startAt.getTime())) {
      if (!options.silent) he("当前任务缺少有效开工时间", "danger");
      return false;
    }

    xinlanActivateGanttForLocate(plan);
    ganttFocusedTaskId = plan.id;
    // 定位时只调整起始日期并自动滚动到任务，保留完整时间轴，
    // 避免选择订单后把后续日期列隐藏。
    if (startAt < s || startAt >= W(s, i)) {
      s = new Date(startAt);
      s.setHours(0, 0, 0, 0);
    }
    Ce();
    Se();
    xe();
    qe();

    const focusRenderedBar = (attempt = 0) => {
      const bar = document.querySelector(`.task-bar[data-task="${plan.id}"]`),
        scroll = e("timelineScroll");
      if ((!bar || !scroll) && attempt < 4) {
        // 页面切换和大列表重绘可能晚于首次定位，短暂重试避免“执行了定位但看不到任务”。
        xe();
        return setTimeout(() => focusRenderedBar(attempt + 1), 70 + attempt * 35);
      }
      if (!bar || !scroll) {
        if (!options.silent) he(`已切换到${d === "dye" ? "染色" : "织造"}甘特图，但目标任务当前无法显示，请检查任务资源分配`, "danger");
        return;
      }
      const row = bar.closest(".timeline-row"),
        left = Math.max(0, bar.offsetLeft - Math.max(24, (scroll.clientWidth - bar.offsetWidth) / 2)),
        top = row ? Math.max(0, row.offsetTop - Math.max(0, (scroll.clientHeight - row.offsetHeight) / 2)) : scroll.scrollTop;
      if (typeof scroll.scrollTo === "function") scroll.scrollTo({ left, top, behavior: options.instant ? "auto" : "smooth" });
      else { scroll.scrollLeft = left; scroll.scrollTop = top; }
      bar.classList.remove("gantt-focus-pulse");
      void bar.offsetWidth;
      bar.classList.add("gantt-focus-pulse");
      setTimeout(() => bar.classList.remove("gantt-focus-pulse"), 1400);
    };
    setTimeout(() => focusRenderedBar(0), 40);
    if (!options.silent) he(`已定位 ${plan.order} 的甘特任务：${R(startAt, true)}开工`, "success");
    return true;
  }
  function xe() {
    const scale = xinlanGanttScale(),
      dayW = scale.dayW,
      viewDays = i;
    const machines = (() => {
      const workshop = e("ganttWorkshop").value;
      const rows = D.filter((machine) => fe(machine) && (!workshop || machine.workshop === workshop));
      // 任务卡来自后端时，设备编码可能刚刚返回但尚未写入设备台账缓存。
      // 聚焦任务仍应有一行可定位，不能因为设备列表刷新时序而把任务吞掉。
      const focused = A.find((plan) => plan.id === ganttFocusedTaskId);
      if (focused?.machine && !rows.some((machine) => machine.id === focused.machine)) {
        rows.push({
          id: focused.machine,
          name: focused.machine,
          workshop: focused.workshop || (d === "dye" ? "染色车间" : "织造车间"),
          type: d === "dye" ? "染色线" : "织机",
          machineType: "",
          status: "normal",
          resourceRole: "任务返回设备",
        });
      }
      return rows;
    })();
    // 刻度变量挂在甘特外壳上：机台列与时间轴共用一套列宽，表头高度也要一起变。
    const ganttShell = e("ganttView");
    ganttShell.classList.toggle("gantt-hour-scale", scale.hourly);
    ganttShell.style.setProperty("--day-w", `${dayW}px`);
    ganttShell.style.setProperty("--hour-w", `${scale.hourW}px`);
    e("timelineInner").style.width = `${viewDays * dayW}px`;
    e("dateRange").textContent = `${R(s, true)} - ${R(W(s, viewDays - 1), true)}`;
    // 小时刻度下日表头再挂一条钟点尺，"这条任务几点开工"不用悬停也能读出来。
    const hourRuler = scale.hourly
      ? `<div class="hour-ruler">${Array.from({ length: 24 }, (_, hour) => `<span style="left:${hour * scale.hourW + scale.hourW / 2}px">${String(hour).padStart(2, "0")}</span>`).join("")}</div>`
      : "";
    e("timelineHeader").innerHTML = Array.from({ length: viewDays }, (_, index) => {
      const day = W(s, index), week = ["日", "一", "二", "三", "四", "五", "六"][day.getDay()];
      return `<div class="day-head ${day.getDay() === 0 || day.getDay() === 6 ? "weekend" : ""} ${H(day) === H(a) ? "today" : ""}"><div>周${week}</div><div class="day-date">${R(day)}</div>${hourRuler}</div>`;
    }).join("");
    e("resourceList").innerHTML = machines.map((machine) => {
      const plans = A.filter((plan) => plan.machine === machine.id && xinlanGanttVisiblePlan(plan));
      let occupiedDays = 0;
      const rangeStart = new Date(s); rangeStart.setHours(0,0,0,0);
      const rangeEnd = new Date(rangeStart.getTime() + viewDays * 864e5);
      plans.forEach((plan) => {
        const ps = xinlanGanttStartDate(plan), pe = xinlanGanttEndDate(plan);
        if (!ps || !pe) return;
        occupiedDays += Math.max(0, (Math.min(pe, rangeEnd) - Math.max(ps, rangeStart)) / 864e5);
      });
      const load = Math.min(100, Math.round((occupiedDays / viewDays) * 100)), cls = load >= 85 ? "high" : load >= 60 ? "mid" : "low";
      return `<div class="resource-row"><span class="resource-dot ${machine.status === "maintain" ? "maintain" : machine.status === "busy" ? "busy" : ""}"></span><div class="resource-info"><div class="machine-name">${F(machine.name)}</div><div class="machine-meta">${F(machine.workshop)} · ${F(machine.type)}</div></div><span class="load-badge ${cls}">${load}%</span></div>`;
    }).join("");

    const rows = [];
    machines.forEach((machine) => {
      const bars = [],
        machineStops = I.filter((stop) => stop.machine === machine.id);
      machineStops.forEach((stop) => {
        const stopStart = xinlanParseGanttDateTime(stop.start, 0), stopEnd = stopStart ? new Date(stopStart.getTime() + Number(stop.duration || 0) * 864e5) : null;
        if (!stopStart || !stopEnd) return;
        const startOffset = xinlanGanttOffsetDays(stopStart), endOffset = xinlanGanttOffsetDays(stopEnd);
        if (endOffset <= 0 || startOffset >= viewDays) return;
        const stopPad = scale.hourly ? 1 : 3,
          left = dayW * Math.max(0, startOffset), width = dayW * (Math.min(viewDays, endOffset) - Math.max(0, startOffset));
        const exceptionClass = stop.kind === "dynamic" ? " dynamic-stop" : " planned-stop";
        const exceptionTitle = `${stop.label}｜${stop.source || "设备日历"}｜${stop.planningRule || (stop.kind === "dynamic" ? "动态异常影响待处理" : "排产计算自动避让")}`;
        bars.push(`<div class="maintain-bar${exceptionClass}" title="${F(exceptionTitle)}" style="left:${left + stopPad}px;width:${Math.max(scale.hourly ? 6 : 22, width - stopPad * 2)}px">${F(stop.label)}</div>`);
      });

      // 窄条标签要贴着条放、又不能压住同行的下一条任务：先按时间排好本行任务，
      // 逐条用「到下一条之间的距离」决定标签能占多宽。
      const rowPlans = A.filter((plan) => plan.machine === machine.id && xinlanGanttVisiblePlan(plan) && (ganttFocusedTaskId === plan.id || ge(plan)))
        .map((plan) => ({ plan, start: xinlanGanttStartDate(plan), end: xinlanGanttEndDate(plan) }))
        .filter((row) => row.start && row.end)
        .sort((a, b) => a.start - b.start);
      rowPlans.forEach(({ plan, start, end }, rowIndex) => {
        const startOffset = xinlanGanttOffsetDays(start), endOffset = xinlanGanttOffsetDays(end);
        if (endOffset <= 0 || startOffset >= viewDays) return;
        const left = dayW * Math.max(0, startOffset) + scale.pad, width = dayW * (Math.min(viewDays, endOffset) - Math.max(0, startOffset)) - scale.pad * 2;
        const lockText = xinlanGanttTaskLockText(plan), editable = xinlanGanttEditable(plan), original = ganttDraftSnapshots.get(plan.id);
        if (ganttEditMode && ganttFocusedTaskId === plan.id && original && ganttAdjustedTaskIds.has(plan.id)) {
          const oldPlan = { ...plan, ...original }, oldStart = xinlanGanttStartDate(oldPlan), oldEnd = xinlanGanttEndDate(oldPlan);
          if (oldStart && oldEnd) {
            const oldStartOffset = xinlanGanttOffsetDays(oldStart), oldEndOffset = xinlanGanttOffsetDays(oldEnd);
            if (oldEndOffset > 0 && oldStartOffset < viewDays) {
              const oldLeft = dayW * Math.max(0, oldStartOffset) + scale.pad, oldWidth = dayW * (Math.min(viewDays, oldEndOffset) - Math.max(0, oldStartOffset)) - scale.pad * 2;
              bars.push(`<div class="task-original-ghost" style="left:${oldLeft}px;width:${Math.max(scale.minW, oldWidth)}px" title="原正式计划：${xinlanFormatGanttDateTime(oldStart)} → ${xinlanFormatGanttDateTime(oldEnd)}"><span>原计划</span></div>`);
            }
          }
        }
        const barWidth = Math.max(scale.minW, width);
        // 日刻度下的一小时任务也很窄。宽度不足时只画占用色块；定位任务的
        // 完整说明放在条外，不能用大内边距把短任务挤成残缺的字母。
        const narrow = barWidth < 40,
          tight = barWidth < 160;
        const classes = ["task-bar", plan.status === "locked" ? "locked" : "", plan.status === "running" ? "running" : "", plan.status === "completed" ? "completed" : "", plan.ganttDraft ? "draft" : "", ganttFocusedTaskId === plan.id ? "gantt-focused" : "", be(plan) ? "risk" : "", plan.conflict ? "conflict" : "", lockText ? "gantt-readonly" : "", editable ? "gantt-editable" : "", narrow ? "narrow" : "", tight ? "tight" : ""].filter(Boolean).join(" ");
        const sourceBadge = plan.ganttDraft ? '<span class="task-draft-badge">待确认</span>' : plan.manualAdjusted ? `<span class="task-manual-badge">${F(plan.manualAdjustmentLabel || "人工调整")}</span>` : "";
        const lockBadge = lockText ? `<span class="task-lock" title="${F(lockText)}">🔒</span>` : "";
        const handles = ganttEditMode && xinlanGanttBaseAdjustable(plan) && !xinlanGanttPlanNeedsUnlock(plan) ? '<span class="task-resize left" data-resize="left"></span><span class="task-resize right" data-resize="right"></span>' : "";
        // 任务条的 left 包含视觉内边距（scale.pad），但片段坐标按时间轴原点计算。
        // 直接把 left 传入会重复扣除这 4px，短任务的首段可能因此小于 3px
        // 而被 xinlanGanttClipSpans 过滤，最终只剩空白任务框。
        const spanOriginLeft = left - scale.pad;
        const gapSpans = xinlanGanttGapSpans(plan, spanOriginLeft, barWidth);
        // 生产片段与非生产空档各自成块，块之间留 2px 缝，鼠标点击也能区分。
        const spanStyle = (span) => `left:${Math.round(span.left) + 1}px;width:${Math.max(2, Math.round(span.right - span.left) - 2)}px`;
        const segmentHtml = xinlanGanttClipSpans(plan, xinlanGanttNormalizedSegments(plan), spanOriginLeft, barWidth)
          .map((span) => `<span class="task-seg" style="${spanStyle(span)}" title="生产时段 ${F(xinlanFormatGanttDateTime(span.start))} → ${F(xinlanFormatGanttDateTime(span.end))}｜点击查看任务详情"></span>`)
          .join("");
        const gapHtml = gapSpans
          .map((span) => {
            const range = `${xinlanFormatGanttDateTime(span.start)} → ${xinlanFormatGanttDateTime(span.end)}`;
            return `<span class="task-gap" style="${spanStyle(span)}" title="非生产时段 ${F(range)}｜点击查看原因" data-gap-range="${F(range)}" data-gap-reason="${F(xinlanGanttGapReasonText(machineStops, span.start, span.end, plan))}"></span>`;
          })
          .join("");
        const gapTitle = gapSpans.length ? `｜非生产空档 ${gapSpans.length} 段（按车间日历与班次）` : "";
        bars.push(`<div class="${classes}" data-task="${plan.id}" draggable="false" title="${F(plan.order)}｜${F(me(plan.machine)?.name || plan.machine)}｜${xinlanFormatGanttDateTime(start)} → ${xinlanFormatGanttDateTime(end)}${lockText ? `｜${lockText}` : ""}${gapTitle}" style="left:${left}px;width:${barWidth}px">${segmentHtml}${gapHtml}<div class="task-title">${F(plan.order)} · ${F(plan.color)}</div><div class="task-meta">${plan.qty.toLocaleString()}米 · ${F(plan.process)} · ${String(start.getHours()).padStart(2,"0")}:${String(start.getMinutes()).padStart(2,"0")}</div>${sourceBadge}${lockBadge}${handles}</div>`);
        if (tight) {
          // 聚焦的那条给足宽度完整显示，可以压过邻条；其余一律往右挤进本条之后的空档，
          // 同一空档只放一条标签（两条都挤进来会互相盖住），空档太窄就只留悬停提示。
          const focusedLabel = ganttFocusedTaskId === plan.id;
          if (focusedLabel) {
            const labelOnLeft = left + barWidth + 270 > viewDays * dayW;
            bars.push(`<div class="task-short-label" style="${labelOnLeft ? `right:${viewDays * dayW - left + 8}` : `left:${left + barWidth + 8}`}px"><strong>${F(plan.order)} · ${plan.qty.toLocaleString()}米</strong><span>${F(xinlanFormatGanttDateTime(start))} → ${F(xinlanFormatGanttDateTime(end))}</span></div>`);
          } else {
            const nextStart = rowPlans[rowIndex + 1]?.start,
              roomRight = (nextStart ? dayW * Math.min(viewDays, Math.max(0, xinlanGanttOffsetDays(nextStart))) : viewDays * dayW) - left - barWidth,
              labelWidth = Math.min(140, roomRight - 8);
            if (labelWidth >= 56) {
              bars.push(`<div class="task-short-label muted" style="left:${left + barWidth + 8}px;max-width:${Math.round(labelWidth)}px"><strong>${F(plan.order)} · ${plan.qty.toLocaleString()}米</strong><span>${F(xinlanFormatGanttDateTime(start))} → ${F(xinlanFormatGanttDateTime(end))}</span></div>`);
            }
          }
        }
      });
      rows.push(`<div class="timeline-row" data-machine="${machine.id}">${bars.join("")}</div>`);
    });

    const weekendColumns = [];
    for (let index = 0; index < viewDays; index++) {
      const day = W(s, index);
      if (day.getDay() === 0 || day.getDay() === 6) weekendColumns.push(`<div class="weekend-column" style="left:${dayW * index}px;width:${dayW}px"></div>`);
    }
    let todayLine = "";
    const todayOffset = Z(H(a), H(s));
    if (todayOffset >= 0 && todayOffset < viewDays) todayLine = `<div class="today-line" style="left:${dayW * todayOffset + 1}px"></div>`;
    e("timelineBody").innerHTML = weekendColumns.join("") + todayLine + rows.join("");
    e("timelineBody").style.height = 62 * machines.length + "px";

    document.querySelectorAll(".task-bar").forEach((bar) => {
      const plan = A.find((row) => row.id === bar.dataset.task);
      bar.addEventListener("click", (event) => {
        event.stopPropagation();
        if (bar.dataset.justDragged === "1") return;
        if (ganttEditMode) {
          ganttFocusedTaskId = bar.dataset.task;
          xe();
          return;
        }
        Me(bar.dataset.task);
      });
      bar.addEventListener("dblclick", (event) => { event.stopPropagation(); Me(bar.dataset.task); });
      bar.addEventListener("pointerdown", (event) => {
        const resize = event.target.closest(".task-resize");
        const mode = resize?.dataset.resize === "left" ? "resize-left" : resize?.dataset.resize === "right" ? "resize-right" : "move";
        if (!ganttEditMode) return;
        xinlanGanttPointerEditStart(event, bar, mode);
      });
      // 空档块只弹说明，不打开任务详情；点击生产块仍走上面的任务详情/聚焦。
      // 调整模式下空档与生产块一致只做聚焦，否则条身大半区域点了没反应。
      bar.querySelectorAll(".task-gap").forEach((gap) => {
        gap.addEventListener("click", (event) => {
          event.stopPropagation();
          if (bar.dataset.justDragged === "1") return;
          if (ganttEditMode) {
            ganttFocusedTaskId = bar.dataset.task;
            xe();
            return;
          }
          xinlanShowGanttGapPopover(gap.getBoundingClientRect(), gap.dataset.gapRange || "", gap.dataset.gapReason || "非生产时段");
        });
      });
      if (plan && xinlanGanttPlanNeedsUnlock(plan)) bar.addEventListener("contextmenu", (event) => { event.preventDefault(); xinlanRequestMesUnlockForGantt(plan); });
    });
    e("timelineBody").addEventListener("pointerup", () => {
      document.querySelectorAll(".task-bar").forEach((bar) => { if (bar.classList.contains("gantt-dragging")) { bar.dataset.justDragged = "1"; setTimeout(() => delete bar.dataset.justDragged, 180); } });
    }, { once: true });
    const scroll = e("timelineScroll"), resourceList = e("resourceList");
    scroll.onscroll = () => { resourceList.style.transform = `translateY(${-scroll.scrollTop}px)`; xinlanHideGanttGapPopover(); };
  }

  function Le(plan) {
    return xinlanGanttMachineConflict(plan);
  }
  let planTablePager = null;
  function planPager() {
    if (!planTablePager) {
      const bar = document.getElementById("planTablePager"),
        view = document.getElementById("tableView");
      planTablePager = window.XinlanPager?.create({ bar: () => bar, onChange: () => qe() }) || { slice: (value) => value, reset() {} };
      // 翻页条在表格滚动容器之外，显隐跟随「计划明细」视图。
      const sync = () => bar?.classList.toggle("hidden", !!view?.classList.contains("hidden"));
      if (view) new MutationObserver(sync).observe(view, { attributes: true, attributeFilter: ["class"] });
      sync();
    }
    return planTablePager;
  }
  function qe() {
    const t = e("ganttWorkshop").value,
      a = A.filter((e) => $e(e) && xinlanGanttVisiblePlan(e) && (!t || e.workshop === t) && (!f || be(e)));
    ((e("planTableBody").innerHTML = planPager().slice(a)
      .map(
        (e) =>
          `<tr><td><span class="code-link" data-detail="${e.id}">${e.id}</span></td><td>${e.order}<div style="color:#909399;font-size:11px">${e.sales}</div>${Array.isArray(e.mergeMembers) && e.mergeMembers.length >= 2 ? `<div style="color:#e6a23c;font-size:11px" title="合缸共享任务：同一条任务同时覆盖下列批次">合缸：${e.mergeMembers.map((m) => `${F(m.order)}/${F(m.batchNo)} ${Number(m.shareQuantity || 0).toLocaleString()}米`).join(" + ")}</div>` : ""}</td><td>${F(e.product)}<div style="color:#909399;font-size:11px">${F(e.displayColor ?? e.color)}</div></td><td>${e.machine ? `${F(e.workshop)}<div style="color:#909399;font-size:11px">${me(e.machine)?.name || e.machine}</div>` : '<span style="color:#909399">未分配</span>'}</td><td>${e.qty.toLocaleString()}</td><td>${e.start ? xinlanFormatGanttDateTime(xinlanGanttStartDate(e)) : "—"}</td><td>${e.start ? xinlanFormatGanttDateTime(xinlanGanttEndDate(e)) : "—"}</td><td style="color:${be(e) ? "#f56c6c" : "#303133"}">${e.due.replaceAll("-", "/")}</td><td>${e.materialKnown === false ? '<span style="color:#909399">待同步</span>' : `<div class="progress"><div class="progress-track"><div class="progress-bar ${e.material < 80 ? "bad" : e.material < 100 ? "warn" : ""}" style="width:${e.material}%"></div></div><span>${e.material}%</span></div>`}</td><td>${F(e.beam)}<div style="color:#909399;font-size:11px">${"织造" === e.process ? F(U(e).assigned ? e.reed : U(e).ready ? `推荐 ${U(e).recommendedCode}` : U(e).resultText) : F(e.reed)}</div></td><td>${xinlanStatusPill(e)}${e.manualAdjusted ? `<span class="table-manual-tag">${F(e.manualAdjustmentLabel || "人工调整")}</span>` : ""}</td><td><span class="action-link" data-detail="${e.id}">详情</span>${xinlanGanttPlanNeedsUnlock(e) ? `<span class="action-link danger" data-gantt-unlock="${e.id}">解锁调整</span>` : ""}</td></tr>`,
      )
      .join("")),
      document
        .querySelectorAll("#tableView [data-detail]")
        .forEach((e) =>
          e.addEventListener("click", () => Me(e.dataset.detail)),
        ),
      document
        .querySelectorAll("#tableView [data-quick]")
        .forEach((e) => e.addEventListener("click", () => Ye(e.dataset.quick))),
      document.querySelectorAll("#tableView [data-gantt-unlock]").forEach((node) =>
        node.addEventListener("click", () => {
          const plan = A.find((row) => row.id === node.dataset.ganttUnlock);
          if (plan) xinlanRequestMesUnlockForGantt(plan);
        }),
      ));
  }
  function Me(a) {
    const s = A.find((e) => e.id === a);
    if (!s) return;
    xinlanResetTaskDrawerPresentation();
    ((y = a),
      (e("drawerCancel").textContent = "关闭"),
      (e("drawerTitle").textContent = `${s.order} · ${s.split}`),
      (e("drawerSub").textContent =
        `批次号 ${s.id} ｜ 销售订单 ${s.sales} ｜ ${s.customer}`));
      const i = me(s.machine),
       n = "织造" !== s.process,
      d = "ok" === te(s).resultClass,
      r = n
        ? 100 === s.material && "待分配" !== s.beam && d
        : ve(s).lockable && U(s).ready && d,
      c = ne(s),
      downstreamPlan = c
        ? xinlanChainPrimaryWeave(c)
        : A.find((plan) => plan.id === s.downstreamId),
      dyeTaskRows = c
        ? c.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean).map((plan) => {
            const start = xinlanGanttStartDate(plan), end = xinlanGanttEndDate(plan);
            return `<span class="linked-chain-task-row"><b>${F(plan.operation || "染色")}</b><em>${F(plan.backendTaskNo || plan.id)}</em><small>${start && end ? `${F(xinlanFormatGanttDateTime(start))}—${F(xinlanFormatGanttDateTime(end))}` : "时窗待生成"}</small></span>`;
          }).join("")
        : "",
      o = c
         ? `<div class="linked-chain-box"><div class="linked-chain-flow"><div class="linked-chain-node"><b>染色任务（${c.dyeIds.length}项）</b><div class="linked-chain-task-list">${dyeTaskRows || '<span class="linked-chain-task-row"><small>染色任务待生成</small></span>'}</div></div><div class="linked-chain-arrow">→</div><div class="linked-chain-node"><b>织轴交接</b><span>${c.beamDemandId} · 需求 ${c.beamQty} 轴，最晚 ${c.beamNeedAt}</span><span>${re(c)}</span></div><div class="linked-chain-arrow">→</div><div class="linked-chain-node"><b>织造任务</b><span>${xinlanChainWeaveIds(c).join("、")}</span><span>成品交期 ${c.due.replaceAll("-", "/")}</span></div></div></div>`
        : "",
      l = n
        ? `<div class="check-card ${X(s).resultClass} active" role="tab" tabindex="0" aria-selected="true" data-resource-tab="material"><span class="tab-hint">点击查看</span><div class="label">纱线齐套</div><div class="value">${X(s).totals.required ? X(s).calculatedRate + "%" : "待维护"}</div><div class="value-sub">${X(s).totals.required ? (X(s).totals.shortage ? `缺口 ${X(s).totals.shortage.toLocaleString()} kg` : "关键纱线均已覆盖需求") : "需求定额待维护"}</div></div><div class="check-card ${te(s).resultClass}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="machine"><span class="tab-hint">点击查看</span><div class="label">染色线与工艺</div><div class="value">${te(s).resultText}</div><div class="value-sub">${te(s).current ? F(te(s).current.name) : "尚未分配染色线"}</div></div><div class="check-card ${ue(s).resultClass}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="output"><span class="tab-hint">点击查看</span><div class="label">织轴产出</div><div class="value">${ue(s).qty} 轴</div><div class="value-sub">${F(V(ue(s).type))} · ${ue(s).resultText}</div></div><div class="check-card ${c ? de(c) : downstreamPlan ? "warn" : "warn"}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="downstream"><span class="tab-hint">点击查看</span><div class="label">下游时间约束</div><div class="value">${c ? re(c, !0) : downstreamPlan ? "待计算衔接" : "待关联"}</div><div class="value-sub">${c ? c.beamDemandId : downstreamPlan ? `织造任务 ${downstreamPlan.id} 已关联` : "织造任务尚未生成"}</div></div>`
        : `<div class="check-card ${ve(s).resultClass} active" role="tab" tabindex="0" aria-selected="true" data-resource-tab="beamReady"><span class="tab-hint">点击查看</span><div class="label">织轴齐套</div><div class="value">${ve(s).resultText}</div><div class="value-sub">${ve(s).qty} 轴 · ${ve(s).need}</div></div><div class="check-card ${U(s).resultClass}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="reed"><span class="tab-hint">点击查看</span><div class="label">钢筘资源</div><div class="value">${U(s).resultText}</div><div class="value-sub">${F(U(s).spec)} · 需求 ${U(s).requiredQty}把 / 时窗可用 ${U(s).windowAvailable}把${U(s).shortage ? ` · 缺${U(s).shortage}把` : ""}</div></div><div class="check-card ${te(s).resultClass}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="machine"><span class="tab-hint">点击查看</span><div class="label">织机资源</div><div class="value">${te(s).resultText}</div><div class="value-sub">${te(s).current ? F(te(s).current.name) : "尚未分配织机"}</div></div><div class="check-card ${s.start && j(K(s)) <= W(j(s.due), -2) ? "ok" : "warn"}" role="tab" tabindex="-1" aria-selected="false" data-resource-tab="time"><span class="tab-hint">点击查看</span><div class="label">时间与交期</div><div class="value">${s.start ? K(s).replaceAll("-", "/") : "待排产"}</div><div class="value-sub">成品交期 ${s.due.replaceAll("-", "/")}</div></div>`,
      u = n
        ? `<div class="resource-detail-pane active" role="tabpanel" data-resource-pane="material">${z(s)}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="machine">${ae(s)}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="output">${pe(s)}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="downstream">${(function (
            e,
          ) {
            const t = ne(e),
              a = t
                ? xinlanChainPrimaryWeave(t)
                : A.find((t) => t.id === e.downstreamId),
              hasDownstream = Boolean(t || a),
              s = t?.beamNeedAt || e.beamNeedAt || "待确定",
              handover = xinlanHandoverPolicy(e),
              // 技术协议要求正式排产保留可追溯的实际时间窗口。
              // 使用任务真实结束时刻，不能按计划日期硬编码 18:00，
              // 否则会与甘特图、任务卡和后端 end_at 产生不同口径。
              dyeEnd = e.start ? xinlanGanttEndDate(e) : null,
              i = dyeEnd ? xinlanFormatGanttDateTime(dyeEnd) : "未排产",
              weaveStart = a ? xinlanGanttStartDate(a) : null,
              beamNeedMoment = xinlanParseGanttDateTime(s),
              dyeLatestFinish = beamNeedMoment && handover.totalMinutes !== null
                ? new Date(beamNeedMoment.getTime() - handover.totalMinutes * 6e4)
                : null,
              n = t?.buffer ?? (dyeLatestFinish && dyeEnd
                ? Math.round((dyeLatestFinish.getTime() - dyeEnd.getTime()) / 36e5)
                : null),
              d = null === n ? "warn" : n < 0 ? "bad" : n < 12 ? "warn" : "ok";
            return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">下游织造时间约束</div><div class="resource-explain-sub">从织造开工时间向前扣除回轴、质检、转运和上轴准备时间，得到染色任务的最晚完工时间。</div></div><span class="resource-result-tag ${d}">${!hasDownstream ? "待建立关联" : null === n ? "待计算衔接" : n < 0 ? "无法按时交轴" : n < 12 ? "交接缓冲偏紧" : "衔接正常"}</span></div><div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>织造计划锚点</div><div class="resource-kv"><span>织造任务</span><b>${a?.id || "待生成"}</b><span>目标织机</span><b>${a?.machine ? me(a.machine)?.name || a.machine : "待分配"}</b><span>织造开工</span><b>${a ? (weaveStart ? xinlanFormatGanttDateTime(weaveStart) : "待排产") : "待生成"}</b><span>成品交期</span><b>${e.due.replaceAll("-", "/")}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>倒推交轴时限</div><div class="resource-kv"><span>织轴最晚到位</span><b>${s}</b><span>回轴与质检</span><b>${xinlanHandoverText(handover.preparationMinutes, handover.preparationSource)}</b><span>转运与上轴准备</span><b>${xinlanHandoverText(handover.transferMinutes, handover.transferSource)}</b><span>染色最晚完工</span><b>${dyeLatestFinish ? xinlanFormatGanttDateTime(dyeLatestFinish) : "待确定"}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>当前衔接判断</div><div class="resource-kv"><span>染色预计完工</span><b>${i}</b><span>交接缓冲</span><b class="${d}">${null === n ? "待计算" : n < 0 ? `晚到 ${Math.abs(n)} 小时` : `${n} 小时`}</b><span>联动结果</span><b class="${d}">${!hasDownstream ? "等待织造任务关联" : null === n ? "等待时间窗口计算" : n < 0 ? "织造任务必须顺延或染色提前" : n < 12 ? "需重点关注交接" : "可按当前计划执行"}</b><span>锁定影响</span><b>${"locked" === a?.status ? "下游已锁定，染色不得晚于时限" : "可联动调整未锁定织造任务"}</b></div></div></div><div class="resource-rule ${"bad" === d ? "danger" : "info"}"><b>联动规则：</b>织造任务调整后自动重算本页时限；染色任务延迟后自动标记受影响织机。染色与织造车间的正式计划可通过“调整模式”受控修改；MES已下发任务须先填写原因解锁，生产中或已完成任务不得反向调整。</div></div>`;
          })(s)}</div>`
        : `<div class="resource-detail-pane active" role="tabpanel" data-resource-pane="beamReady">${(function (
            e,
          ) {
            const t = ve(e),
              a =
                t.codes?.length
                  ? t.codes
                  : e.beam && "待分配" !== e.beam
                    ? e.beam.split("/")
                    : [];
            return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">织轴齐套与上游来源说明</div><div class="resource-explain-sub">区分实物齐套、计划齐套、风险齐套和未齐套，并逐根说明来源染色任务、预计到位时间及是否能在织机开工前完成交接。</div></div><span class="resource-result-tag ${t.resultClass}">${t.resultText}</span></div><div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>织造需求</div><div class="resource-kv"><span>织轴需求单</span><b>${t.c?.beamDemandId || e.beamDemandId || "待生成"}</b><span>需求数量</span><b>${t.qty} 轴</b><span>要求轴型</span><b>${V(G(e))}</b><span>最晚到位</span><b>${t.need}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>上游生产状态</div><div class="resource-kv"><span>关联染色任务</span><b>${t.ups.length ? t.ups.map((e) => e.id).join("、") : "无关联任务"}</b><span>已排产任务</span><b>${t.ups.filter((e) => "locked" === e.status || "running" === e.status).length} 个</b><span>存在风险</span><b class="${t.risk ? "warn" : "ok"}">${t.risk ? "是" : "否"}</b><span>预计交轴</span><b>${t.c?.handover || "按上游报工更新"}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>锁定判断</div><div class="resource-kv"><span>齐套类型</span><b class="${t.resultClass}">${t.resultText}</b><span>允许计划锁定</span><b class="${t.lockable ? "ok" : "bad"}">${t.lockable ? "允许" : "不允许"}</b><span>开工放行</span><b>${t.actual ? "允许开工" : "必须等待实物入库与质检"}</b><span>异常动作</span><b>${t.risk ? "提前染色、后移织造或更换织机时段" : "按计划跟踪上游交轴"}</b></div></div></div>${t.risk ? `<div class="resource-rule danger"><b>风险原因：</b>${F(t.riskReasons?.length ? t.riskReasons.join("；") : "未匹配到具体原因，请核对织轴需求单、上游染色任务与织轴编号")}</div>` : ""}<div class="resource-table-wrap"><div class="resource-table-title">逐根织轴齐套明细 <span class="resource-table-note">计划齐套只允许锁定未来计划，正式上机前必须转为实物齐套</span></div><table class="resource-detail-table"><thead><tr><th>序号</th><th>织轴编号</th><th>来源染色任务</th><th>当前状态</th><th>预计到位</th><th>最晚到位</th><th>是否满足</th></tr></thead><tbody>${a
              .map((e, a) => {
                const s = t.ups[a % t.ups.length],
                  i = t.actual
                    ? "已入库"
                    : "locked" === s?.status
                      ? "染色计划已锁定"
                      : s?.start
                        ? "染色中/待生产"
                        : "尚未安排";
                return `<tr class="${t.risk ? "warn-row" : ""}"><td>${a + 1}</td><td><span class="resource-code">${F(e)}</span></td><td>${s?.id || "待关联"}</td><td><span class="resource-candidate-status ${t.actual ? "ok" : s?.start ? "warn" : "bad"}">${i}</span></td><td>${t.c?.handover || "待上游排产"}</td><td>${t.need}</td><td><span class="resource-candidate-status ${t.resultClass}">${t.resultText}</span></td></tr>`;
              })
              .join(
                "",
              )}</tbody></table></div><div class="resource-rule ${"bad" === t.resultClass ? "danger" : ""}"><b>锁定规则：</b>织轴已实物齐套，或关联染色任务已经锁定且预计交轴早于最晚到位时间，才允许锁定织造计划。计划齐套不等于允许开工，上机前必须完成实际入库、检验、领用和上轴确认。</div></div>`;
          })(
            s,
          )}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="reed">${_(s)}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="machine">${ae(s)}</div><div class="resource-detail-pane" role="tabpanel" data-resource-pane="time">${(function (
            e,
          ) {
            const a = ve(e),
              plannedEnd = e.start ? xinlanGanttEndDate(e) : null,
              dueAt = e.due ? xinlanDeliveryDeadline(e.due) : null,
              latestFinish = dueAt ? new Date(dueAt.getFullYear(), dueAt.getMonth(), dueAt.getDate(), 23, 59, 0, 0) : null,
              durationHours = xinlanGanttDurationHours(e),
              latestStart = latestFinish ? new Date(latestFinish.getTime() - durationHours * 36e5) : null,
              n = plannedEnd && latestFinish ? Math.round((latestFinish - plannedEnd) / 36e5) : null,
              reedWindow = xinlanReedOccupationWindow(e),
              d = null === n ? "warn" : n < 0 ? "bad" : n <= 24 ? "warn" : "ok";
            return `<div class="resource-explain"><div class="resource-explain-head"><div><div class="resource-explain-title">织造时间与成品交期校验</div><div class="resource-explain-sub">以客户交期日结束时刻为织造完成边界；后道预留须由工艺/系统参数提供，未配置时不虚构固定天数。</div></div><span class="resource-result-tag ${d}">${null === n ? "待排产" : n < 0 ? "交期风险" : n <= 24 ? "交期余量偏紧" : "交期可满足"}</span></div><div class="resource-step-grid"><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">1</span>成品交期倒推</div><div class="resource-kv"><span>客户交期</span><b>${e.due.replaceAll("-", "/")}</b><span>后道预留</span><b>未配置，按交期日结束</b><span>织造最晚完工</span><b>${latestFinish ? xinlanFormatGanttDateTime(latestFinish) : "待计算"}</b><span>织造最晚开工</span><b>${latestStart ? xinlanFormatGanttDateTime(latestStart) : "待计算"}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">2</span>当前织造计划</div><div class="resource-kv"><span>计划织机</span><b>${e.machine ? me(e.machine)?.name || e.machine : "待分配"}</b><span>计划开工</span><b>${e.start ? (xinlanGanttStartDate(e) ? xinlanFormatGanttDateTime(xinlanGanttStartDate(e)) : "待排产") : "待排产"}</b><span>计划完工</span><b>${plannedEnd ? xinlanFormatGanttDateTime(plannedEnd) : "待排产"}</b><span>交期余量</span><b class="${d}">${null === n ? "待计算" : n < 0 ? `逾期 ${Math.abs(n)} 小时` : `${n} 小时`}</b></div></div><div class="resource-step"><div class="resource-step-head"><span class="resource-step-no">3</span>资源最晚准备</div><div class="resource-kv"><span>织轴最晚到位</span><b>${a.need}</b><span>钢筘占用窗口</span><b>${reedWindow.known ? `${reedWindow.startText} 至 ${reedWindow.releaseText}` : "待计算"}</b><span>钢筘准备 / 周转</span><b>${xinlanMinutesText(reedWindow.policy?.threadingLeadHours * 60)} / ${xinlanMinutesText(reedWindow.policy?.turnaroundHours * 60)}</b><span>锁定结论</span><b class="${d}">${"bad" === d ? "记录交期风险并给出最早可执行方案" : "warn" === d ? "允许锁定但列入重点跟踪" : "满足时间约束"}</b></div></div></div><div class="resource-rule ${"bad" === d ? "danger" : "info"}"><b>联动规则：</b>织造任务拖动后，系统自动更新织轴需求时间并推送至染色车间；若上游染色任务已生产中或已完成，不允许反向调整染色；织造任务可顺延、更换兼容织机或采纳系统建议的可行时窗。</div></div>`;
          })(s)}</div>`;
    ((e("drawerBody").innerHTML =
      `${o}<div class="detail-grid"><div class="detail-label">产品名称</div><div class="detail-value">${F(s.product)}</div><div class="detail-label">颜色</div><div class="detail-value">${F(s.color)}</div><div class="detail-label">批次数量</div><div class="detail-value">${s.qty.toLocaleString()} 米</div><div class="detail-label">订单交期</div><div class="detail-value">${s.due.replaceAll("-", "/")}</div><div class="detail-label">车间类型</div><div class="detail-value">${n ? "染色车间" : "织造车间"}</div><div class="detail-label">优先级</div><div class="detail-value">P${s.priority}</div><div class="detail-label">计划车间</div><div class="detail-value">${s.workshop || "未分配"}</div><div class="detail-label">计划设备</div><div class="detail-value">${i ? i.name : "未分配"}</div><div class="detail-label">计划状态</div><div class="detail-value">${xinlanStatusPill(s)}</div><div class="detail-label">计划开工</div><div class="detail-value">${s.start ? s.start.replaceAll("-", "/") : "未排产"}</div><div class="detail-label">计划完工</div><div class="detail-value">${s.start ? K(s).replaceAll("-", "/") : "未排产"}</div><div class="detail-label">标准周期</div><div class="detail-value">${s.duration} 天</div></div><div class="section-title">锁定前资源校验</div><div class="resource-check-grid" role="tablist" aria-label="锁定前资源校验页签">${l}</div><div class="resource-detail-panels">${u}</div><div class="section-title">工序衔接与资源占用</div><table class="mini-table"><thead><tr><th>环节</th><th>计划时间</th><th>资源</th><th>状态</th></tr></thead><tbody>${n ? `<tr><td>纱线备料</td><td>${s.start ? R(W(j(s.start), -1), !0) : "待排产"}</td><td>原纱、筒脚料</td><td>${100 === s.material ? "已满足" : "待补齐"}</td></tr><tr><td>${s.process}</td><td>${s.start ? s.start.replaceAll("-", "/") + " 至 " + K(s).replaceAll("-", "/") : "待排产"}</td><td>${i ? i.name : "待分配染色线"}</td><td>${J(s)}</td></tr><tr><td>织轴交接</td><td>${c?.beamNeedAt || "待下游确定"}</td><td>${c?.beamDemandId || "织轴需求单待生成"}</td><td>${"risk" === c?.status ? "预计晚到" : "tight" === c?.status ? "缓冲偏紧" : "可衔接"}</td></tr>` : `<tr><td>织轴到位</td><td>${ve(s).need}</td><td>${s.beam}</td><td>${ve(s).resultText}</td></tr><tr><td>钢筘与上机</td><td>${U(s).usageWindow?.known ? `${F(U(s).usageWindow.startText)} 至 ${F(U(s).usageWindow.releaseText)}` : s.start ? s.start.replaceAll("-", "/") : "待排产"}</td><td>${F(U(s).spec)} · 需求${U(s).requiredQty}把 / 时窗可用${U(s).windowAvailable}把 / ${i ? i.name : "待分配织机"}</td><td>${U(s).ready ? "规格数量与时窗满足" : `${U(s).resultText}${U(s).shortage ? ` · 缺${U(s).shortage}把` : ""}`}</td></tr><tr><td>织造完成</td><td>${s.start ? K(s).replaceAll("-", "/") : "待排产"}</td><td>成品布 ${s.qty.toLocaleString()} 米</td><td>${be(s) ? "需关注" : "可衔接后道"}</td></tr>`}</tbody></table><div class="section-title">排产依据与备注</div><div style="padding:11px 13px;border:1px solid #ebeef5;border-radius:7px;background:#fafbfc;line-height:20px;color:#606266">${F(s.notes)}<br/>${n ? "染色建议以织轴需求时间为约束，综合纱线齐套、颜色连续性、染色线能力和空轴准备生成。" : "织造建议综合成品交期、织轴到位、钢筘规格、织机能力及后道预留时间生成。"}</div>`),
      (e("drawerPrimary").textContent =
        "locked" === s.status
          ? "解锁计划"
          : "unscheduled" === s.status
            ? "快速排产"
            : "确认排产"),
      (e("drawerPrimary").className =
        "btn " + ("locked" === s.status ? "danger" : "primary")),
      (e("drawerPrimary").disabled =
        "locked" !== s.status && "unscheduled" !== s.status && !r),
      (function (t = "material") {
        const a = e("drawerBody");
        if (!a) return;
        const s = [...a.querySelectorAll("[data-resource-tab]")],
          i = [...a.querySelectorAll("[data-resource-pane]")],
          n = (e) => {
            (s.forEach((t) => {
              const a = t.dataset.resourceTab === e;
              (t.classList.toggle("active", a),
                t.setAttribute("aria-selected", a ? "true" : "false"),
                (t.tabIndex = a ? 0 : -1));
            }),
              i.forEach((t) =>
                t.classList.toggle("active", t.dataset.resourcePane === e),
              ));
          };
        (s.forEach((e, t) => {
          (e.addEventListener("click", () => n(e.dataset.resourceTab)),
            e.addEventListener("keydown", (a) => {
              if ("Enter" === a.key || " " === a.key)
                (a.preventDefault(), n(e.dataset.resourceTab));
              else if ("ArrowRight" === a.key || "ArrowLeft" === a.key) {
                a.preventDefault();
                const e =
                  (t + ("ArrowRight" === a.key ? 1 : -1) + s.length) % s.length;
                (s[e].focus(), n(s[e].dataset.resourceTab));
              }
            }));
        }),
          n(t));
      })(n ? "material" : "beamReady"),
      e("drawerMask").classList.add("open"));
  }
  function De(e) {
    return (e?.sources || [])
      .map((e) => e.sourceId || e.order)
      .sort()
      .join("|");
  }
  function Ae(e) {
    return (e?.sources || [])
      .map(
        (e) =>
          `${e.sourceId || e.order}:${String(e.batch || "").replace(/^拟/, "")}:${Number(e.qty) || 0}`,
      )
      .sort()
      .join("|");
  }
  function Ee(e) {
    let t = Math.max(0, Number(e) || 0),
      a = "";
    do {
      ((a = String.fromCharCode(65 + (t % 26)) + a),
        (t = Math.floor(t / 26) - 1));
    } while (t >= 0);
    return a;
  }
  function Oe(e, t) {
    if (!e) return t || [];
    e.candidateCodeMap = e.candidateCodeMap || {};
    let a = Number.isFinite(e.nextCandidateCodeSeq)
      ? e.nextCandidateCodeSeq
      : Object.keys(e.candidateCodeMap).length;
    return (
      (t || []).forEach((t) => {
        const s = Ae(t);
        (e.candidateCodeMap[s] || (e.candidateCodeMap[s] = Ee(a++)),
          (t.displayCode = e.candidateCodeMap[s]));
      }),
      (e.nextCandidateCodeSeq = a),
      t || []
    );
  }
  function Pe(e) {
    return (
      String(e || "")
        .toUpperCase()
        .split("")
        .reduce((e, t) => 26 * e + Math.max(1, t.charCodeAt(0) - 64), 0) - 1
    );
  }
  function Be(e) {
    return (e || []).sort((e, t) => Pe(e.displayCode) - Pe(t.displayCode));
  }
  function Te(e) {
    return (e || [])
      .map((e) => `${Ae(e)}@${e.due || ""}`)
      .sort()
      .join("||");
  }
  function Ne(e, t) {
    const a = e?.allCandidates || e?.candidates || [],
      s = new Map((t || []).map((e) => [Ae(e), e]));
    return (
      a.forEach((e) => {
        const t = s.get(Ae(e));
        if (!t) return;
        const a = e.displayCode;
        (Object.assign(e, t), (e.displayCode = a), (e.stale = !1));
      }),
      Be(Oe(e, a))
    );
  }
  function Ie(t, a) {
    const s = (a?.sources || []).filter((e) => !e.confirmed),
      i = s
        .map((e) => O.find((t) => t.id === e.sourceId || t.order === e.order))
        .filter(Boolean);
    if (!t || !a || !i.length)
      return void he("该预选方案没有需要确认的来源订单", "error");
    ((y = {
      type: "relatedScheme",
      currentOrderId: t.id,
      candidateKey: De(a),
      sources: s.map((e) => ({
        sourceId: e.sourceId,
        order: e.order,
        qty: e.qty,
        batch: e.batch.replace(/^拟/, ""),
        round: e.round,
      })),
    }),
      (e("drawerTitle").textContent = "预确认关联方案"),
      (e("drawerSub").textContent = `返回目标：${t.order} · 拆合缸方案`),
      (e("drawerCancel").textContent = "返回本方案"));
    const n = t.batchDecision.batches.find((e) => "tail" === e.kind),
      d = n.qty + a.qty,
      r = t.batchDecision.capacity,
      c = r - d,
      o = _e(a.due),
      l = i.map((e) => e.due).sort()[0],
      u = [t.due, l].sort()[0],
      p = Math.max(
        ...i.map((e) => {
          return (
            (a = t.due),
            (s = e.due),
            Math.round(Math.abs(new Date(a) - new Date(s)) / 864e5)
          );
          var a, s;
        }),
      ),
      v = i.map((e) => ze(t, e)),
      h = v.every((e) => e.spec),
      m = v.every((e) => e.color),
      b = v.every((e) => e.dyeProcess),
      $ = v.every((e) => e.due),
      f = c >= 0,
      g = i.every((e) => Ue(t, e)) && f,
      k = `${t.route[0]} / ${t.techCard?.dyeMode || "—"}`,
      w = [
        ["规格一致", h, t.spec || "—"],
        ["颜色一致", m, t.color || "—"],
        ["染色工艺一致", b, k],
        ["交期差合规", $, `最大相差 ${p} 天`],
        [
          "容量未超限",
          f,
          f
            ? `剩余 ${c.toLocaleString()} 米`
            : `超出 ${Math.abs(c).toLocaleString()} 米`,
        ],
      ]
        .map(
          ([e, t, a]) =>
            `<div class="related-check ${t ? "pass" : "fail"}"><b>${t ? "✓" : "!"} ${e}</b><small title="${F(String(a))}">${F(String(a))}</small></div>`,
        )
        .join(""),
      C =
        l < t.due
          ? "来源订单交期更紧，最终采用后应按来源订单的最早交期安排。"
          : l === t.due
            ? "双方交期一致，可按共同交期安排。"
            : "当前订单交期更紧，最终采用后仍按当前订单交期安排。";
    ((e("drawerBody").innerHTML =
      `<div class="related-scheme-summary"><b>当前合缸预选：</b>${t.order}/${xinlanBatchDisplay(n.no, !!t.batchConfirmed)} ${n.qty.toLocaleString()} 米 + ${a.order}/${xinlanBatchDisplay(a.batch, !!a.confirmed)} ${a.qty.toLocaleString()} 米 = <b>${d.toLocaleString()} 米</b><br/>${o.text}。预确认只预占来源拟尾量，不生成链路、不增加已锁数量。</div><div class="related-decision-summary"><div class="related-decision-item"><span>当前订单尾量</span><b>${n.qty.toLocaleString()} 米</b></div><div class="related-decision-item"><span>来源拟尾量</span><b>${a.qty.toLocaleString()} 米</b></div><div class="related-decision-item"><span>合缸后总量</span><b>${d.toLocaleString()} 米</b></div><div class="related-decision-item"><span>固定单批容量</span><b>${r.toLocaleString()} 米</b></div><div class="related-decision-item ${c < 0 || c <= 500 ? "warn" : "ok"}"><span>${c >= 0 ? "剩余容量" : "超出容量"}</span><b>${Math.abs(c).toLocaleString()} 米</b></div></div><section class="related-decision-section"><div class="related-decision-head"><span>合缸校验结果</span><small>预确认前复核</small></div><div class="related-checks">${w}</div></section><section class="related-decision-section"><div class="related-decision-head"><span>交期影响</span><small>按最早交期安排</small></div><div class="related-due-grid"><div class="related-due-item"><span>当前订单交期</span><b>${t.due.replaceAll("-", "/")}</b></div><div class="related-due-item"><span>来源最早交期</span><b>${l.replaceAll("-", "/")}</b></div><div class="related-due-item"><span>合缸执行交期</span><b>${u.replaceAll("-", "/")}</b></div><div class="related-due-item"><span>最大交期差</span><b>${p} 天</b></div></div><div class="related-due-result"><b>计划提示：</b>${C}</div></section>${i
        .map((e) => {
          const t = e.batchDecision,
            a = t.batches.find((e) => "tail" === e.kind);
          return `<article class="related-scheme-card"><div class="related-scheme-card-head"><b>${e.order} · 第 ${t.round} 轮方案</b><span>待预确认</span></div><div class="related-scheme-grid"><span>本次排单数量</span><b>${t.scheduleQty.toLocaleString()} 米</b><span>固定单批容量</span><b>${t.capacity.toLocaleString()} 米</b><span>建议生产批次</span><b>${t.batches.filter((e) => "unplanned" !== e.kind).length} 批</b><span>拟尾量批次</span><b>${xinlanBatchDisplay(a.no, !1)} · ${a.qty.toLocaleString()} 米</b><span>订单交期</span><b>${e.due.replaceAll("-", "/")}</b><span>预确认结果</span><b>仅为本合缸方案预占</b></div></article>`;
        })
        .join(
          "",
        )}<section class="related-decision-section"><div class="related-decision-head"><span>预确认后的处理结果</span><small>不会自动撤销</small></div><div class="related-impact-grid"><div class="related-impact-item"><b>当前预确认</b><span>仅预占来源拟尾量，不生成任务、不增加已锁数，也不写入有效方案历史。</span></div><div class="related-impact-item adopt"><b>最终采纳本方案</b><span>正式确认来源方案，并按合缸结果生成染色、织轴和织造排产链路。</span></div><div class="related-impact-item release"><b>最终未采纳</b><span>确认其他方案前必须明确撤销预方案，释放来源尾量及关联占用。</span></div></div></section><div class="related-scheme-rule"><b>预确认规则：</b>来源拟尾量只对当前合缸方案预占，其他方案不能重复使用。返回本方案后显示“已就绪”，可随时撤销；只有最终确认本方案时才正式确认来源方案并生成链路。</div>`),
      (e("drawerPrimary").textContent = g
        ? "预确认来源方案并返回"
        : "校验未通过，无法预确认"),
      (e("drawerPrimary").className = "btn primary"),
      (e("drawerPrimary").disabled = !g),
      e("drawerMask").classList.add("open"));
  }
  function Qe(t) {
    const a = O.find((e) => e.id === t.currentOrderId);
    if (!a) return !1;
    const s = t.sources
      .map((e) => {
        const t = O.find((t) => t.id === e.sourceId || t.order === e.order),
          a = t?.batchDecision?.batches?.find((e) => "tail" === e.kind);
        return t &&
          !t.batchConfirmed &&
          a &&
          a.no === e.batch &&
          a.qty === e.qty
          ? t
          : null;
      })
      .filter(Boolean);
    if (s.length !== t.sources.length)
      return (
        Ke(),
        pt(),
        he("来源方案已经变化，原预选合缸方案已失效，请重新选择", "error"),
        !1
      );
    if (
      s.some(
        (e) => e.relatedPreconfirm && e.relatedPreconfirm.ownerOrderId !== a.id,
      )
    )
      return (
        Ke(),
        pt(),
        he("来源拟尾量已被其他合缸方案预确认，请重新选择", "error"),
        !1
      );
    s.forEach((e) => {
      const s = t.sources.find(
        (t) => t.sourceId === e.id || t.order === e.order,
      );
      (e.batchDecision?.preserveAfterPreconfirmRelease &&
        delete e.batchDecision.preserveAfterPreconfirmRelease,
        (e.relatedPreconfirm = {
          ownerOrderId: a.id,
          candidateKey: t.candidateKey,
          batch: xinlanBatchDisplay(s.batch, !0),
          qty: s.qty,
          round: s.round,
          at: xinlanExecutionNow(),
          by: xinlanCurrentGanttUser(),
          sourceDecisionSnapshot: JSON.parse(JSON.stringify(e.batchDecision)),
        }),
        (function (e, t) {
          const a = t?.batchDecision,
            s = a?.batches?.find((e) => "tail" === e.kind);
          if (!(e && t && a && s))
            return { mode: "pool", reason: "来源订单当前没有可用拟尾量" };
          const i = Ne(a, et(t, s, a.capacity));
          i.forEach((e) => delete e.linkedSelection);
          const n = i.findIndex(
              (t) =>
                1 === (t.sources || []).length &&
                t.sources.some(
                  (t) => t.sourceId === e.id || t.order === e.order,
                ),
            ),
            d = n >= 0 ? i[n] : null,
            r = e.batchDecision?.capacity || e.techCard?.beamCapacity || 0,
            c = a.capacity || 0,
            o = Math.abs(r - c),
            l = Math.max(1500, Math.round(0.2 * Math.min(r || c, c || r))),
            u = o <= l,
            p = !!d && !d.overCapacity && u && Ue(t, e);
          ((a.allCandidates = i),
            (a.candidates = i),
            (a.candidateVersionSignature = Te(i)),
            (a.recommendationStale = !1),
            p
              ? ((d.linkedSelection = !0),
                (a.selectedOption = "merge"),
                (a.selectedCandidate = n),
                (a.selectionSource = "linkedPreconfirm"),
                (a.linkedPreconfirmSelection = {
                  mode: "counterpart",
                  ownerOrderId: e.id,
                  ownerOrder: e.order,
                  candidateKey: De(d),
                  displayCode: d.displayCode,
                  capacityGap: o,
                  capacityTolerance: l,
                  reason: "固定容量相同或相近，已自动选中对应合缸方案",
                }))
              : ((a.selectedOption = "pool"),
                (a.selectedCandidate = null),
                (a.selectionSource = "linkedPreconfirm"),
                (a.linkedPreconfirmSelection = {
                  mode: "pool",
                  ownerOrderId: e.id,
                  ownerOrder: e.order,
                  candidateKey: "",
                  displayCode: "",
                  capacityGap: o,
                  capacityTolerance: l,
                  reason: d
                    ? d.overCapacity
                      ? "对应方案合缸后超过固定容量，已回退候选池"
                      : u
                        ? "工艺或交期条件不满足，已回退候选池"
                        : "双方固定容量差异过大，已回退候选池"
                    : "未找到来源订单对应方案，已回退候选池",
                })),
            a.linkedPreconfirmSelection);
        })(a, e));
    });
    const i = a.batchDecision.batches.find((e) => "tail" === e.kind),
      n = Ne(a.batchDecision, et(a, i, a.batchDecision.capacity)),
      d = n.findIndex((e) => De(e) === t.candidateKey);
    ((a.batchDecision.allCandidates = n),
      (a.batchDecision.candidates = n),
      (a.batchDecision.candidateVersionSignature = Te(n)),
      (a.batchDecision.recommendationStale = !1),
      d >= 0
        ? ((a.batchDecision.selectedOption = "merge"),
          (a.batchDecision.selectedCandidate = d),
          (a.batchDecision.selectionSource = "manual"))
        : ((a.batchDecision.selectedOption = null),
          (a.batchDecision.selectedCandidate = null)),
      (l = a.id),
      Ke(),
      pt(),
      e("pendingDetailTabsbar")
        ?.querySelector('[data-inline-review-tab="batch"]')
        ?.click());
    const r = s.filter(
        (e) =>
          "counterpart" === e.batchDecision?.linkedPreconfirmSelection?.mode,
      ).length,
      c = s.length - r;
    return (
      he(
        d >= 0
          ? `来源方案已预确认；${r ? `${r}个来源订单已选中对应合缸方案` : ""}${r && c ? "，" : ""}${c ? `${c}个来源订单已回退候选池` : ""}`
          : "来源方案已变化，原合缸组合已失效，请重新选择",
        d >= 0 ? "success" : "error",
      ),
      d >= 0
    );
  }
  function je(e, t) {
    const a = e?.batchDecision,
      s = a?.batches?.find((e) => "tail" === e.kind);
    if (!a || !s || !t) return;
    const i = et(e, s, a.capacity),
      n = new Map(i.map((e) => [De(e), e]));
    [...new Set([...(a.allCandidates || []), ...(a.candidates || [])])].forEach(
      (e) => {
        if (De(e) !== t) return;
        const a = n.get(t),
          s = e.displayCode;
        (a
          ? (Object.assign(e, a), (e.displayCode = s), (e.stale = !1))
          : ((e.confirmed = !1),
            (e.preconfirmed = !1),
            (e.status = "方案未确认"),
            (e.sources || []).forEach((e) => {
              ("draft" === e.sourceType || e.preconfirmed) &&
                ((e.confirmed = !1),
                (e.preconfirmed = !1),
                (e.status = "方案未确认"));
            })),
          (e.preconfirmed = !1),
          delete e.preconfirmReleased);
      },
    );
  }
  function Re(e, t = !0) {
    const a = O.filter((t) => t.relatedPreconfirm?.ownerOrderId === e.id),
      s = a[0]?.relatedPreconfirm?.candidateKey || "";
    return (
      a.forEach((e) => {
        const t = e.relatedPreconfirm?.sourceDecisionSnapshot;
        (delete e.relatedPreconfirm,
          t &&
            ((e.batchDecision = t),
            (e.batchDecision.preserveAfterPreconfirmRelease = !0)));
      }),
      s && je(e, s),
      a.length &&
        t &&
        he(`已撤销 ${a.length} 个关联来源方案的预确认`, "success"),
      a.length
    );
  }
  function He(e) {
    return O.filter((t) => t.relatedPreconfirm?.ownerOrderId === e.id);
  }
  function We(e) {
    return He(e)[0]?.relatedPreconfirm?.candidateKey || "";
  }
  function Ze(t) {
    const a =
        document.querySelector('input[name="batchOption"]:checked')?.value ||
        t.batchDecision.selectedOption,
      s =
        null == t.batchDecision.selectedCandidate
          ? null
          : t.batchDecision.candidates[t.batchDecision.selectedCandidate],
      i = De(s),
      n = He(t),
      d = We(t),
      r = "merge" === a && !!d && i === d;
    if ("merge" === a && t.batchDecision.recommendationStale)
      return (he("推荐条件已变化，请重新计算方案后再确认", "error"), !1);
    if (n.length && !r) {
      return (
        Je(
          "当前方案未采用已建预方案",
          `<div class="modal-tip">已预确认：${F(n.map((e) => `${e.order} / ${xinlanBatchDisplay(e.relatedPreconfirm.batch, !1)} · ${e.relatedPreconfirm.qty.toLocaleString()}米`).join("、"))}。当前最终选择未采用该预方案，继续确认前必须明确撤销，以释放候选数量及关联占用。</div><div class="review-rule warn" style="margin-top:12px"><b>处理说明：</b>撤销仅释放预确认占用，不会生成或作废生产任务，也不会影响已经正式确认的方案。</div>`,
          () => {
            const e = n.map((e) => ({
                source: e,
                reservation: { ...e.relatedPreconfirm },
              })),
              a = d;
            Re(t, !1);
            return Ze(t)
              ? (he("原预方案已撤销，当前方案已确认并生成排产链路", "success"),
                !0)
              : (e.forEach((e) => (e.source.relatedPreconfirm = e.reservation)),
                je(t, a),
                pt(),
                he("当前方案确认未完成，原预方案已恢复", "error"),
                !1);
          },
          "撤销预方案并确认当前方案",
        ),
        (e("modalCancel").textContent = "返回调整"),
        !1
      );
    }
    if ("merge" === a && n.length) {
      if (!s || s.overCapacity || s.sources?.some((e) => !e.confirmed))
        return (
          he("关联预确认状态已经变化，请重新选择合缸方案", "error"),
          pt(),
          !1
        );
      const e = n.every((e) => {
        const t = e.batchDecision?.batches?.find((e) => "tail" === e.kind),
          a = e.relatedPreconfirm;
        return (
          !e.batchConfirmed &&
          t &&
          t.no === a.batch &&
          t.qty === a.qty &&
          a.candidateKey === i
        );
      });
      if (!e)
        return (
          Re(t, !1),
          he("来源方案已经变化，关联预确认已解除，请重新选择", "error"),
          pt(),
          !1
        );
      if (
        (n.forEach((e) => {
          ((e.batchDecision.selectedOption = "pool"),
            (e.batchDecision.selectedCandidate = null),
            (e.batchDecision.selectionSource = "manual"),
            (e.batchConfirmed = !0),
            (e.tailConfirmed = !0),
            (e.batchConfirmedBy = xinlanCurrentGanttUser()),
            (e.batchConfirmedAt = xinlanExecutionNow()),
            (e.batchDecision.confirmed = !0),
            (e.batchDecision.confirmedBy = e.batchConfirmedBy),
            (e.batchDecision.confirmedAt = e.batchConfirmedAt),
            delete e.relatedPreconfirm);
        }),
        !$t(n.map((e) => e.id)))
      )
        return !1;
      const a = t.batchDecision.batches.find((e) => "tail" === e.kind),
        d = Ne(t.batchDecision, et(t, a, t.batchDecision.capacity)),
        r = d.findIndex((e) => De(e) === i);
      if (r < 0)
        return (
          (t.batchDecision.selectedOption = null),
          (t.batchDecision.selectedCandidate = null),
          he("来源方案正式确认后不再满足原合缸条件，请重新选择", "error"),
          pt(),
          !1
        );
      ((t.batchDecision.allCandidates = d),
        (t.batchDecision.candidates = d),
        (t.batchDecision.candidateVersionSignature = Te(d)),
        (t.batchDecision.recommendationStale = !1),
        (t.batchDecision.selectedOption = "merge"),
        (t.batchDecision.selectedCandidate = r),
        (t.batchDecision.selectionSource = "manual"));
    }
    return (
      (t.batchDecision.selectedOption = a),
      (t.batchConfirmed = !0),
      (t.tailConfirmed = t.batchDecision.batches.some(
        (e) => "tail" === e.kind,
      )),
      (t.batchConfirmedBy = xinlanCurrentGanttUser()),
      (t.batchConfirmedAt = xinlanExecutionNow()),
      (t.batchDecision.confirmed = !0),
      (t.batchDecision.confirmedBy = t.batchConfirmedBy),
      (t.batchDecision.confirmedAt = t.batchConfirmedAt),
      $t([t.id])
    );
  }
  function Ke() {
    xinlanResetTaskDrawerPresentation();
    (e("drawerMask").classList.remove("open"),
      (y = null),
      (e("drawerCancel").textContent = "关闭"));
  }
  function Je(t, a, s, i = "确定") {
    (e("modalBox")?.classList.remove("sync-wide", "review-wide", "schedule-result-wide", "gantt-adjust-review-wide", "overview-chain-adjust-modal"),
      (e("modalTitle").textContent = t),
      (e("modalBody").innerHTML = a),
      (e("modalConfirm").textContent = i),
      (e("modalCancel").textContent = "取消"),
      (e("modalCancel").style.display = ""),
      (g = s),
      e("modalMask").classList.add("open"));
  }
  let xinlanModalSaving = false;
  function Fe() {
    if (xinlanModalSaving) return;
    (e("modalMask").classList.remove("open"),
      e("modalBox")?.classList.remove("sync-wide", "review-wide", "schedule-result-wide", "gantt-adjust-review-wide", "overview-chain-adjust-modal"),
      (e("modalCancel").textContent = "取消"),
      (e("modalCancel").style.display = ""),
      (g = null));
  }
  window.addEventListener('xinlan:schedule-backend-applied',()=>{
    void xinlanRefreshUnlockRequests().catch(error=>console.error('解锁申请读取失败',error));
  });
  function xinlanUnlockPolicy(){
    return {approvalEnabled:true,resourceRelease:true,reasonRequired:true};
  }
  function xinlanFindChainsByPlanIds(planIds){
    return E.filter(chain=>Ct(chain).some(plan=>planIds.includes(plan.id)));
  }
  function xinlanApplyApprovedUnlock(request){
    const chains=request.chainIds.map(id=>E.find(row=>row.id===id)).filter(Boolean);
    const chainTasks=chains.flatMap(chain=>Ct(chain));
    const tasks=[...new Map([...chainTasks,...request.taskIds.map(id=>A.find(row=>row.id===id)).filter(Boolean)].map(row=>[row.id,row])).values()];
    chains.forEach(chain=>{
      chain.linkedScheduled=false;chain.trialScheduled=false;chain.softReserved=false;chain.planConfirmed=false;
      chain.stage="generated";chain.published=false;chain.unlockPendingReplan=false;chain.lastUnlockRequestNo=request.requestNo;
      chain.unlockedToPendingAt=request.approvedAt||xinlanExecutionNow();
      delete chain.linkedScheduledAt;delete chain.yarnAllocatedAt;delete chain.trialScheduledAt;
      delete chain.resourceReservations;delete chain.databaseResourceCheckedAt;
    });
    tasks.forEach(plan=>{
      // 钢筘按规格数量与时窗预占；解锁后随计划释放并在重新排产时重新计算。
      plan.status="unscheduled";plan.taskStage="generated";plan.softReserved=false;plan.hardReserved=false;
      plan.start="";if(plan.deviceMode!=="fixed")plan.machine="";
      plan.publishStatus="withdrawn";plan.unlockRequestNo=request.requestNo;
      plan.backendMachineReservationHeld=false;plan.backendLockState="UNLOCKED";plan.backendTaskStatus="PLANNED";
      plan.conflict=false;plan.ganttStartAt="";plan.ganttEndAt="";plan.ganttSegments=[];
    });
    request.status="APPROVED";request.approvedAt=xinlanExecutionNow();request.approvedBy=xinlanCurrentGanttUser();
    const affectedIds=new Set(chains.map(chain=>chain.id));
    [...new Set([...apsPlanVersions,apsCurrentVersion].filter(Boolean))]
      .filter(version=>version.versionNo===request.versionNo).forEach(version=>{
        version.lockedChainIds=(version.lockedChainIds||[]).filter(id=>!affectedIds.has(id));
        version.dispatchScopeChainIds=(version.dispatchScopeChainIds||[]).filter(id=>!affectedIds.has(id));
        version.unlockedChainIds=[...new Set([...(version.unlockedChainIds||[]),...affectedIds])];
        // 局部解锁不能把同版本其他仍占用资源的链路一起标成已解锁。
        if(!version.lockedChainIds.length)version.state="UNLOCKED";
        version.unlockedAt=request.approvedAt;version.unlockRequestNo=request.requestNo;
      });
    apsExecutionAudit.unshift({at:request.approvedAt,action:"批准解锁",versionNo:request.versionNo,operator:request.approvedBy,detail:`${chains.length}个生产批次硬占用已释放，恢复为待排产状态`});
    M.clear();Pt();ce();xinlanRenderExecutionBar();
  }
  function xinlanRejectUnlockRequest(request){
    request.status="REJECTED";request.rejectedAt=xinlanExecutionNow();request.rejectedBy=xinlanCurrentGanttUser();
    apsExecutionAudit.unshift({at:request.rejectedAt,action:"驳回解锁",versionNo:request.versionNo,operator:request.rejectedBy,detail:`${request.requestNo}维持原资源锁定`});
    xinlanRenderExecutionBar();
  }
  async function xinlanRefreshUnlockRequests() {
    const api=window.XinlanScheduleApi;
    if(!api?.unlockRequests)return;
    const rows=await api.unlockRequests();
    apsUnlockRequests.splice(0,apsUnlockRequests.length,...rows.map(row=>{
      const ids=new Set(row.backendTaskIds||[]);
      const tasks=A.filter(t=>ids.has(Number(t.backendTaskId)));
      const chains=xinlanFindChainsByPlanIds(tasks.map(t=>t.id));
      return {...row,taskIds:tasks.map(t=>t.id),chainIds:chains.map(c=>c.id)};
    }));
    xinlanRenderExecutionBar();
    window.dispatchEvent(new CustomEvent('xinlan:message-center-data-changed'));
  }
  async function xinlanApproveUnlock(request) {
    if(!request)throw Error('申请不存在，请刷新');
    const no=request.requestNo;
    if(xinlanUnlockDecisions.has(no))return xinlanUnlockDecisions.get(no);
    if(request.status!=='PENDING')throw Error('申请已处理，请刷新');
    const operation=(async()=>{
      const result=await window.XinlanScheduleApi.decideUnlock(no,true);
      if(result?.released!==true)throw Error('服务器未确认完整释放');
      // The approval transaction has committed. Follow-up display refresh cannot
      // turn that success into an "unlock failed" message or allow resubmission.
      Object.assign(request,result.request||{status:'APPROVED'});
      const warnings=[];
      try {
        const overview=await window.XinlanScheduleApi.sync(true);
        if(overview===null||overview===false)warnings.push('排产总览刷新失败');
      } catch(error) { warnings.push('排产总览刷新失败'); }
      try { await xinlanRefreshUnlockRequests(); }
      catch(error) { warnings.push('审批列表刷新失败'); }
      return {...result,syncWarning:warnings.join('；')};
    })();
    xinlanUnlockDecisions.set(no,operation);
    try{return await operation;}finally{xinlanUnlockDecisions.delete(no);}
  }
  async function xinlanShowUnlockApprovals(){
    try{await xinlanRefreshUnlockRequests();}catch(error){he(`审批读取失败：${error.message}`,"error");return;}
    const rows=apsUnlockRequests.length?apsUnlockRequests.map(req=>`<tr><td><b>${F(xinlanShortUnlockRequestNo(req.requestNo))}</b><div class="aps-version-sub">${F(req.versionNo)}</div></td><td>${(req.chainNos||req.chainIds||[]).length}批次<div class="aps-version-sub">${req.chainNos.map(F).join("、")}</div></td><td>${F(req.reason)}<div class="aps-version-sub">${F(req.note)}</div></td><td>${F(req.requestedBy)}<div class="aps-version-sub">${F(req.requestedAt)}</div></td><td><span class="status-pill ${req.status==="PENDING"?"pending":req.status==="APPROVED"?"locked":"cancelled"}">${req.status==="PENDING"?"待审批":req.status==="APPROVED"?"已批准":"已驳回"}</span></td><td>${req.status==="PENDING"?`<button class="btn small primary" data-unlock-approve="${req.requestNo}">批准</button><button class="btn small" data-unlock-reject="${req.requestNo}">驳回</button>`:"—"}</td></tr>`).join(""):`<tr><td colspan="6" style="padding:32px;text-align:center;color:#909399">暂无解锁申请</td></tr>`;
    Je("计划解锁审批",`<div class="modal-tip">解锁采用“申请→主管审批→事务释放→局部重排”流程。申请未批准前，机台、纱线、织轴和钢筘规格数量时窗仍保持硬占用。</div><div class="aps-version-table-wrap"><table class="aps-version-table"><thead><tr><th>申请单</th><th>范围</th><th>原因</th><th>申请人</th><th>状态</th><th>审批</th></tr></thead><tbody>${rows}</tbody></table></div>`,()=>true,"关闭");
    e("modalBox")?.classList.add("review-wide");e("modalCancel").style.display="none";
    setTimeout(()=>{
      document.querySelectorAll("[data-unlock-approve]").forEach(btn=>btn.onclick=async()=>{
        const req=apsUnlockRequests.find(row=>row.requestNo===btn.dataset.unlockApprove);
        if(!req) return;
        if(btn.disabled||xinlanUnlockDecisions.has(req.requestNo))return;
        if(req.status!=='PENDING'){
          he("该申请已处理，正在刷新审批状态","warn");
          await xinlanShowUnlockApprovals();return;
        }
        const backendTaskIds=[...(req.backendTaskIds||[])].map(Number).filter(Number.isInteger).filter(id=>id>0);
        if(!backendTaskIds.length){he("解锁失败：申请中没有对应的后端排产任务，请刷新后重新提交","error");return;}
        btn.disabled=true;
        try{
          // 批量接口在一个数据库事务中释放全部资源；任一任务、权限或状态校验失败，
          // 后端整体回滚，页面也不会提前伪造“已解锁”。
          const result=await xinlanApproveUnlock(req);
          Fe();
          he(result.syncWarning?`解锁已成功；${result.syncWarning}，请刷新页面查看`:`${req.requestNo}已批准，服务器硬占用已释放并恢复为待排产`,result.syncWarning?"warn":"success");
        }catch(error){
          btn.disabled=false;
          he(`解锁未完成：${error?.message||"服务器未完成资源释放"}`,"error");
        }
      });
      document.querySelectorAll("[data-unlock-reject]").forEach(btn=>btn.onclick=async()=>{
        if(btn.disabled)return;
        btn.disabled=true;
        try{
          await window.XinlanScheduleApi.decideUnlock(btn.dataset.unlockReject,false);
          Fe();
          try{await xinlanRefreshUnlockRequests();he("申请已驳回，原计划继续锁定","success");}
          catch(error){he("申请已驳回；审批列表刷新失败，请刷新页面查看","warn");}
        }catch(error){btn.disabled=false;he(error.message,"error");}
      });
    },0);
  }
  function Ge() {
    let tasks=[...M].map(id=>A.find(row=>row.id===id)).filter(row=>row&&row.status==="locked");
    if(!tasks.length)return he("请选择已锁定的计划", "error");
    // 勾选一个工序也必须覆盖该链路的全部正式任务；共享合缸任务涉及的链路
    // 一并列入申请范围，避免释放共享资源后其他成员仍显示已锁定。
    let chains=xinlanFindChainsByPlanIds(tasks.map(row=>row.id));
    let previousSize=-1;
    while (previousSize !== chains.length) {
      previousSize=chains.length;
      const ids=new Set([...tasks, ...chains.flatMap(Ct)].map(plan=>plan.id));
      chains=xinlanFindChainsByPlanIds([...ids]);
    }
    const chainTasks=[...new Map([...tasks,...chains.flatMap(Ct)].map(plan=>[plan.id,plan])).values()];
    if (chainTasks.some(plan=>["RUNNING","IN_PROGRESS","COMPLETED","DONE"].includes(plan.backendTaskStatus) || ["running","completed"].includes(plan.status))) {
      return he("链路存在执行中或已完成任务，不能释放后重新排产", "error");
    }
    tasks=chainTasks.filter(plan=>plan.status==="locked");
    const backendIds=new Set(tasks.map(task=>Number(task.backendTaskId)));
    const pending=apsUnlockRequests.find(request=>request.status==='PENDING'&&(request.backendTaskIds||[]).some(id=>backendIds.has(Number(id))));
    if(pending){
      he("该链路已有待审批申请，正在打开解锁审批；资源继续锁定","warn");
      xinlanShowUnlockApprovals();return;
    }
    const policy=xinlanUnlockPolicy();
    Je("解锁计划",`<div class="modal-tip">填写原因提交解锁申请，消息中由主管审批；批准前所有资源保持锁定，批准后由服务端事务释放。</div><div class="form-grid"><div class="form-label">解锁批次</div><div class="form-control full"><input value="${chains.map(xinlanChainBatchNo).join("、")}" disabled/></div><div class="form-label">解锁原因</div><div class="form-control full"><textarea id="unlockNote" placeholder="请填写具体原因，至少5个字"></textarea></div></div>`,async()=>{
      const reason=e("unlockNote").value.trim();
      if(reason.length<5){he("请填写至少5个字的解锁原因","error");return false;}
      const ids=[...new Set(tasks.map(plan=>Number(plan.backendTaskId)))];
      if(!ids.length||ids.some(id=>!Number.isInteger(id)||id<=0)){he("缺少正式任务编号，请刷新后重试","error");return false;}
      try{
        const api=window.XinlanScheduleApi;
        if(!api?.requestUnlock)throw Error("解锁申请接口尚未加载");
        await api.requestUnlock(ids,reason);
        await xinlanRefreshUnlockRequests();
        M.clear();Fe();he("已提交解锁申请，请在消息中心审批；资源继续锁定","success");return true;
      }catch(error){
        if(String(error.message).includes("已有待审批解锁申请")){
          await xinlanRefreshUnlockRequests();
          await xinlanShowUnlockApprovals();
          return false;
        }
        he(`解锁申请未提交：${error.message}`,"error");return false;
      }
    },"提交解锁申请");
  }

  function Ve() {
    if (!apsCurrentVersion || apsCurrentVersion.state !== "CONFIRMED") {
      return void he("请先完成正式排产", "error");
    }
    const e = [...M].map((e) => A.find((t) => t.id === e)).filter(Boolean);
    if (!e.length) return void he("请选择需要确认排产的批次", "error");
    const t = e.filter(
      (e) =>
        !("unscheduled" !== e.status && !e.conflict) ||
        ("织造" !== e.process
          ? e.material < 100 ||
            "待分配" === e.beam ||
            "ok" !== te(e).resultClass
          : !ve(e).lockable ||
            !U(e).ready ||
            "ok" !== te(e).resultClass),
    );
    t.length
      ? Je(
          "无法确认排产",
          `<div class="conflict-list">${t.map((e) => `<div class="conflict-item"><div class="conflict-title">${e.id} · ${e.order}</div><div class="conflict-desc">${"unscheduled" === e.status ? "尚未分配设备与日期；" : ""}${"织造" !== e.process && e.material < 100 ? `纱线齐套率仅${e.material}%；` : ""}${"织造" !== e.process && "待分配" === e.beam ? "织轴产出所需空轴未确认；" : ""}${"织造" !== e.process || ve(e).lockable ? "" : `织轴为${ve(e).resultText}，尚不能锁定；`}${"织造" === e.process && !U(e).ready ? `${U(e).resultText}；` : ""}${e.conflict ? "存在设备时间冲突；" : ""}</div></div>`).join("")}</div>`,
          () => !0,
          "我知道了",
        )
      : (e.forEach((e) => (e.status = "locked")),
        M.clear(),
        he(`已锁定 ${e.length} 个计划任务；版本级状态请在上方执行区查看`, "success"),
        Pt(),
        "overview" !== d && ce());
  }
  function Ye(e) {
    const t = A.find((t) => t.id === e);
    if (!t) return;
    let s =
      D.filter(
        (e) => fe(e) && e.workshop === t.workshop && "maintain" !== e.status,
      )[0] ||
      D.find((e) => fe(e) && e.workshop === t.workshop) ||
      D.filter(fe)[0];
    if (s) {
      for (
        let e = 0;
        e < 30 && ((t.machine = s.id), (t.start = H(W(a, e))), Le(t));
        e++
      );
      ((t.status = "scheduled"),
        (t.conflict = Le(t)),
        he(
          `已为 ${t.order} 推荐 ${s.name}，${R(j(t.start), !0)} 开工`,
          "success",
        ),
        Pt());
    } else he("当前车间没有可用设备", "error");
  }
  // 冲突标记必须随数据加载刷新：旧实现只在点击“冲突检查/处理冲突”时才算，
  // 页面初始永远显示默认值 0。甘特有未确认草稿时跳过，避免覆盖用户调整。
  function xinlanRecomputePlanConflicts(force = !1) {
    if (!force && (ganttEditMode || ganttAdjustedTaskIds.size)) return;
    A.forEach((plan) => {
      plan.start &&
        "locked" !== plan.status &&
        "running" !== plan.status &&
        (plan.conflict = Le(plan));
    });
  }
  function Xe(e = !0) {
    xinlanRecomputePlanConflicts(!0);
    const t = A.filter(
      (e) =>
        $e(e) &&
        (e.conflict ||
          ("织造" !== e.process && e.material < 100) ||
          ("织造" !== e.process && "待分配" === e.beam) ||
          ("织造" === e.process && !ve(e).lockable) ||
          ("织造" === e.process && !U(e).ready) ||
          (e.start && j(K(e)) > j(e.due))),
    );
    (e &&
      Je(
        "排程冲突检查",
        t.length
          ? `<div class="conflict-list">${t.map((e) => `<div class="conflict-item"><div class="conflict-title">${e.id} · ${e.order} · ${e.product}</div><div class="conflict-desc">${e.conflict ? `${F(e.conflictReason || "机台时间与其他任务或动态停机窗口重叠")}；` : ""}${"织造" !== e.process && e.material < 100 ? `纱线齐套率${e.material}%；` : ""}${"织造" !== e.process && "待分配" === e.beam ? "织轴产出空轴未确认；" : ""}${"织造" !== e.process || ve(e).lockable ? "" : `织轴${ve(e).resultText}；`}${"织造" === e.process && !U(e).ready ? `${U(e).resultText}；` : ""}${e.start && j(K(e)) > j(e.due) ? "预计完工晚于订单交期；" : ""}</div></div>`).join("")}</div>`
          : '<div style="padding:36px;text-align:center;color:#67c23a;font-weight:650">未发现排程冲突</div>',
        () => !0,
        "关闭",
      ),
      Pt());
  }
  function ze(e, t) {
    if (!e || !t || e.id === t.id)
      return { spec: !1, color: !1, dyeProcess: !1, due: !1, dueGap: 1 / 0 };
    const a = Math.abs(Z(e.due, t.due));
    const dyeProcess = (order) => (order.route || []).filter((name) => String(name).includes("染")).join(" → ");
    // 三条兼容判定全部读系统设置的「并缸推荐规则」，与后端合缸来源查询同口径：
    // 颜色兼容要求 / 工艺一致性校验关闭后对应条件不再参与判定，
    // 最大交期差距决定交期差放宽到几天。
    return {
      spec: e.spec === t.spec,
      color: !xinlanMergeColorStrict() || e.color === t.color,
      dyeProcess:
        !xinlanMergeProcessCheck() ||
        (Boolean(dyeProcess(e)) && dyeProcess(e) === dyeProcess(t) && e.techCard.dyeMode === t.techCard.dyeMode),
      due: a <= xinlanMergeDueWindowDays(),
      dueGap: a,
    };
  }
  function Ue(e, t) {
    const a = ze(e, t);
    return a.spec && a.color && a.dyeProcess && a.due;
  }
  function _e(e) {
    const t = Z(e, H(a));
    return t < 0
      ? { days: t, rank: 0, cls: "urgent", text: `已逾期 ${Math.abs(t)} 天` }
      : t <= 3
        ? { days: t, rank: 0, cls: "urgent", text: `交期紧急 · 剩余 ${t} 天` }
        : t <= 7
          ? { days: t, rank: 1, cls: "tight", text: `交期较紧 · 剩余 ${t} 天` }
          : {
              days: t,
              rank: 2,
              cls: "normal",
              text: `交期正常 · 剩余 ${t} 天`,
            };
  }
  function et(e, t, a) {
    if (!t) return [];
    // 数据库批次的合缸候选只接受后端已校验的固定方案，
    // 禁止页面再次根据其他订单的临时状态动态拼接来源。
    if (e?.batchDecision?.databaseBacked) {
      const fixedCandidates = Array.isArray(e.batchDecision.allCandidates)
        ? e.batchDecision.allCandidates
        : [];
      // 与高保真一致：超出固定单批容量的组合也展示，但标记为只读备选，
      // 由页面置灰单选框，不能选中确认。
      return fixedCandidates.map((candidate) => {
        const qty = Number(candidate.qty || 0);
        return {
          ...candidate,
          overCapacity: Number(a || 0) > 0 && Number(t.qty || 0) + qty > Number(a || 0),
          fitGap: Math.abs(Number(a || 0) - Number(t.qty || 0) - qty),
        };
      });
    }
    const s = [];
    O.forEach((t) => {
      if (!Ue(e, t)) return;
      const a = Math.abs(Z(e.due, t.due));
      if (
        (st(t).forEach((e) =>
          s.push({
            order: t.order,
            batch: e.no,
            qty: e.qty,
            confirmed: !0,
            status: "已确认可用",
            due: t.due,
            enteredAt: e.enteredAt || "",
            sourceId: t.id,
            dueGap: a,
            sourceType: "pool",
          }),
        ),
        !t.batchConfirmed)
      ) {
        const i = t.batchDecision?.batches?.find((e) => "tail" === e.kind),
          n = t.relatedPreconfirm,
          d = n?.ownerOrderId === e.id && n.batch === i?.no && n.qty === i?.qty;
        i &&
          t.batchDecision.scheduleQty > 0 &&
          (!n || d) &&
          s.push({
            order: t.order,
            batch: xinlanBatchDisplay(i.no, !1),
            qty: i.qty,
            confirmed: !!d,
            preconfirmed: !!d,
            status: d ? "来源 · 预确认" : "方案未确认",
            due: t.due,
            enteredAt: "",
            sourceId: t.id,
            dueGap: a,
            sourceType: "draft",
            round: t.batchDecision.round,
          });
      }
    });
    const i = s.map((e) => ({
      order: e.order,
      batch: e.batch,
      qty: e.qty,
      due: e.due,
      enteredAt: e.enteredAt,
      dueGap: e.dueGap,
      urgencyDays: _e(e.due).days,
      urgencyRank: _e(e.due).rank,
      confirmed: e.confirmed,
      preconfirmed: !!e.preconfirmed,
      status: e.status,
      match: `同规格、同色、同染色工艺；交期差在${xinlanMergeDueWindowDays()}天内`,
      sources: [e],
    }));
    for (let e = 0; e < s.length; e++)
      for (let n = e + 1; n < s.length; n++) {
        const d = [s[e], s[n]];
        if (d[0].sourceId === d[1].sourceId) continue;
        const r = d[0].qty + d[1].qty,
          c = d.every((e) => e.confirmed),
          o = d.some((e) => e.preconfirmed),
          l = d.map((e) => e.due).sort()[0],
          u = _e(l);
        t.qty + r <= a &&
          i.push({
            order: d.map((e) => e.order).join(" + "),
            batch: d.map((e) => e.batch).join(" + "),
            qty: r,
            due: l,
            enteredAt:
              d
                .map((e) => e.enteredAt)
                .filter(Boolean)
                .sort()[0] || "",
            dueGap: Math.max(...d.map((e) => e.dueGap)),
            urgencyDays: u.days,
            urgencyRank: u.rank,
            confirmed: c,
            preconfirmed: o,
            status: c ? (o ? "预确认就绪" : "已确认可用") : "含未确认方案",
            match: `三个批次同规格、同色、同染色工艺；交期差在${xinlanMergeDueWindowDays()}天内`,
            sources: d,
            groupSize: 3,
          });
      }
    return (
      i.forEach((e) => {
        ((e.overCapacity = t.qty + e.qty > a),
          (e.fitGap = Math.abs(a - t.qty - e.qty)));
      }),
      i.sort(
        (e, t) =>
          Number(e.overCapacity) - Number(t.overCapacity) ||
          Number(!e.confirmed) - Number(!t.confirmed) ||
          Number(!!e.preconfirmed) - Number(!!t.preconfirmed) ||
          e.urgencyRank - t.urgencyRank ||
          e.urgencyDays - t.urgencyDays ||
          e.fitGap - t.fitGap ||
          (e.sources?.length || 1) - (t.sources?.length || 1) ||
          e.dueGap - t.dueGap ||
          (e.enteredAt || "").localeCompare(t.enteredAt || "") ||
          e.order.localeCompare(t.order),
      )
    );
  }
  function tt(e, t) {
    const databaseBatches = (Array.isArray(e.dbBatches) ? e.dbBatches : [])
      .filter((batch) => String(batch?.status || "").toUpperCase() !== "CANCELLED")
      .sort((left, right) => {
        const batchSeq = (batch) => {
          const match = String(batch?.batch_no || "").match(/-P(\d+)$/i);
          return match ? Number(match[1]) : Number.MAX_SAFE_INTEGER;
        };
        return batchSeq(left) - batchSeq(right) || Number(left?.id || 0) - Number(right?.id || 0);
      });
    // 数据库批次沿用原型的拆合缸状态机，避免真实订单绕过尾量处理界面。
    if (databaseBatches.length) {
      const historicalLinkedBatchNos = new Set(
        (e.schemeHistory || []).flatMap((snapshot) =>
          (snapshot?.batches || [])
            .filter((batch) => batch?.status === "已生成链路" && batch?.chainId)
            .map((batch) => String(batch.no || ""))
        ).filter(Boolean),
      );
      const openBatches = databaseBatches.filter(
        (batch) => ["MATERIAL_WAIT", "READY"].includes(String(batch.status || "").toUpperCase())
          && !historicalLinkedBatchNos.has(String(batch.batch_no || "")),
      );
      const sourceBatches = openBatches;
      // 正式排产后批次状态会变为 SCHEDULED/COMPLETED，不能因为它们不再属于
      // “待处理批次”就把确认页的批次表渲染为空；此时展示现有正式批次。
      const displayBatches = sourceBatches.length ? sourceBatches : databaseBatches;
      const lastOpenBatchIndex = sourceBatches.reduce(
        (last, batch, index) => (["MATERIAL_WAIT", "READY"].includes(String(batch.status || "").toUpperCase()) ? index : last),
        -1,
      );
      let batches = displayBatches.map((batch, index) => ({
        no: String(batch.batch_no || "-"),
        qty: Math.max(0, xinlanFiniteNumber(batch.quantity)),
          // 只有数量小于固定单批容量才是尾量；最后一个完整批次不能被标成尾量。
          // 全部批次已排产时这里只是历史展示，不能再进入本轮尾量决策。
          kind: !sourceBatches.length
            ? "locked"
            : xinlanFiniteNumber(batch.quantity) < Math.max(1, xinlanFiniteNumber(e.techCard.beamCapacity)) ? "tail" : "normal",
        status: String(batch.status || ""),
        source: "database",
      }));
      const manualScheduleQty = xinlanFiniteNumber(e.scheduleQtyOverride);
      const scheduleQty = Math.max(
        0,
        manualScheduleQty > 0
          ? manualScheduleQty
          : xinlanFiniteNumber(e.unplannedQty),
      );
      // 拆分建议独立落库，刷新时优先恢复最新的已生成方案，避免只显示原始批次而误以为方案丢失。
      // 这里只恢复前端审阅草案，不改变批次状态、不锁定数量，也不生成排产链路。
      const splitRows = Array.isArray(e.splitProposals) ? e.splitProposals : [];
      const latestSplitProposal = splitRows.length
        ? splitRows.reduce((latest, row) => (!latest || Number(row.id || 0) > Number(latest.id || 0) ? row : latest), null)
        : null;
      // 未排数量为 0 时，拆分建议只是历史/演示记录，不能重新变成当前可编辑方案。
      // 当前页面应展示数据库真实批次或空结果，避免出现“0 米却有拟批次”的矛盾。
      if (scheduleQty > 0 && latestSplitProposal && sourceBatches.length && sourceBatches.every((batch) => String(batch.status || "").toUpperCase() === "MATERIAL_WAIT")) {
        const proposalItems = splitRows
          .filter((row) => Number(row.id || 0) === Number(latestSplitProposal.id || 0) && Number(row.quantity || 0) > 0)
          .sort((left, right) => Number(left.split_seq || 0) - Number(right.split_seq || 0));
        if (proposalItems.length) {
          batches = proposalItems.map((row, index) => ({
            no: `拟PC-${String(index + 1).padStart(2, "0")}`,
            qty: Math.max(0, xinlanFiniteNumber(row.quantity)),
            kind: index === proposalItems.length - 1 && xinlanFiniteNumber(row.quantity) < xinlanFiniteNumber(e.techCard.beamCapacity) ? "tail" : "normal",
            status: "DRAFT",
            source: "split-proposal",
            proposalNo: String(latestSplitProposal.proposal_no || ""),
          }));
        }
      }
      // 手工修改单批容量后必须以该值为准，不能再被数据库中已有批次数量反向覆盖。
      const capacityOverride = xinlanFiniteNumber(e.batchCapacityOverride);
      const sourceQuantities = sourceBatches
        .map((batch) => xinlanFiniteNumber(batch.quantity ?? batch.qty))
        .filter((quantity) => quantity > 0);
      const capacityCandidates = [
        xinlanFiniteNumber(e.techCard.beamCapacity),
        ...sourceQuantities,
      ].filter((value) => Number.isFinite(value) && value > 0);
      const capacity = capacityOverride > 0
        ? capacityOverride
        : Math.max(1, ...capacityCandidates);
      // 上一轮“进入未排数”会撤销尾量批次，数据库中没有 P02 可供前端直接
      // 展示。此时根据当前真实未排数量生成下一轮草案，批次序号取该订单
      // 已存在历史批次的最大序号 + 1；草案只用于显示，确认时由后端正式建号。
      const nextBatchSequence = databaseBatches.reduce((max, batch) => {
        const match = String(batch?.batch_no || "").match(/-P(\d+)$/i);
        return match ? Math.max(max, Number(match[1]) || 0) : max;
      }, 0) + 1;
      const needsNextRoundDraft = scheduleQty > 0 && sourceBatches.length === 0;
      if (needsNextRoundDraft) {
        let remaining = scheduleQty;
        let sequence = nextBatchSequence;
        batches = [];
        while (remaining > 0) {
          const qty = Math.min(capacity, remaining);
          batches.push({
            no: `拟PB-${e.order}-P${String(sequence).padStart(2, "0")}`,
            qty,
            kind: qty < capacity ? "tail" : "normal",
            status: "DRAFT",
            source: "next-round",
          });
          remaining -= qty;
          sequence += 1;
        }
      }
      const calculatedQuantities = [];
      let calculatedRemaining = scheduleQty;
      while (calculatedRemaining > 0) {
        const quantity = Math.min(capacity, calculatedRemaining);
        calculatedQuantities.push(quantity);
        calculatedRemaining -= quantity;
      }
      const sourceMatchesCapacity = calculatedQuantities.length === sourceBatches.length &&
        calculatedQuantities.every((quantity, index) => quantity === Math.max(0, xinlanFiniteNumber(sourceBatches[index]?.quantity)));
      // 数据库已有批次可能来自旧的默认拆分（例如 900+900），不能覆盖当前固定容量规则。
      // 只有数量和容量规则一致时才沿用真实批次；不一致时仅重建前端建议，不改写数据库。
      const recalculatedFromCapacity = scheduleQty > 0 && !sourceMatchesCapacity && !needsNextRoundDraft;
      if (recalculatedFromCapacity) {
        let remaining = scheduleQty;
        let sequence = 1;
        batches = [];
        while (remaining > 0) {
          const qty = Math.min(capacity, remaining);
          batches.push({
            no: `建议批次-${String(sequence).padStart(2, "0")}`,
            qty,
            kind: qty < capacity ? "tail" : "normal",
            status: "DRAFT",
            source: "calculated",
          });
          remaining -= qty;
          sequence += 1;
        }
      }
      // 已正式排产/已完成批次不参与本轮拆合缸计算，但必须继续显示在方案表中。
      // 否则同一订单已有 P01、待排 P02 时，确认页会误显示成只有一个批次。
      const lockedDisplayBatches = databaseBatches
        .filter((batch) =>
          ["SCHEDULED", "COMPLETED"].includes(String(batch?.status || "").toUpperCase())
          || historicalLinkedBatchNos.has(String(batch?.batch_no || "")),
        )
        .filter((batch) => !batches.some((item) => String(item.no) === String(batch.batch_no)))
        .map((batch) => ({
          no: String(batch.batch_no || "-"),
          qty: Math.max(0, xinlanFiniteNumber(batch.quantity)),
          kind: "locked",
          status: String(batch.status || ""),
          source: "database",
        }));
      const renderedBatches = [...lockedDisplayBatches, ...batches];
      const tail = batches.find((batch) => batch.kind === "tail");
      const proposalByNo = new Map();
      const proposals = (Array.isArray(e.mergeProposals) ? e.mergeProposals : [])
        .reduce((items, proposal, index) => {
          const proposalNo = String(proposal.proposal_no || `proposal-${index}`);
          const memberOrder = String(proposal.member_production_order_no || "").trim();
          const memberBatch = String(proposal.member_batch_no || "").trim();
          // 没有真实成员订单或批次号时不展示候选，禁止用占位文本伪造可用批次。
          if (!memberOrder || !memberBatch || memberOrder === e.order || proposal.member_has_pending_batch !== true) return items;
          const qty = Math.max(0, xinlanFiniteNumber(proposal.member_quantity ?? proposal.quantity));
          if (!qty) return items;
          // 后端一条方案会返回多个成员明细，整组必须收进同一张候选卡：
          // 原来每个 proposal_no 只留第一行，会把“合并 3 个批次 / 700 米”压成
          // “合并 2 个批次 / 400 米”，而且 sources 为空会让所有候选共用同一个字母。
          const memberConfirmed = proposal.member_confirmed === true;
          const member = {
            order: memberOrder,
            batch: memberBatch,
            qty,
            confirmed: memberConfirmed,
            status: memberConfirmed ? "已确认可用" : "方案未确认",
            due: String(proposal.expected_finish_at || proposal.due || e.due || "").slice(0, 10),
            sourceId: proposal.member_production_order_id,
            round: 1,
          };
          let candidate = proposalByNo.get(proposalNo);
          if (!candidate) {
            candidate = {
              displayCode: proposalNo.split("-").pop() || Ee(index),
              order: memberOrder,
              batch: memberBatch,
              qty,
              due: member.due,
              status: member.status,
              confirmed: memberConfirmed,
              sources: [],
            };
            proposalByNo.set(proposalNo, candidate);
            items.push(candidate);
          }
          candidate.sources.push(member);
          return items;
        }, []);
      // 候选是否可确认取决于整组来源，而不是第一个成员；合缸总量按整组来源
      // 累加，超上限判定必须用总量，不能只看第一个成员。
      proposals.forEach((candidate) => {
        candidate.qty = (candidate.sources || []).reduce(
          (sum, member) => sum + Number(member.qty || 0),
          0,
        );
        candidate.confirmed = (candidate.sources || []).every((member) => member.confirmed);
        candidate.status = candidate.confirmed ? "已确认可用" : "方案未确认";
        candidate.overCapacity = !!tail && tail.qty + candidate.qty > capacity;
        candidate.fitGap = Math.abs(
          Number(capacity || 0) - Number(tail?.qty || 0) - candidate.qty,
        );
      });
      // 所有候选都超出容量时不能推荐合缸，退回“尾量独立生产”。
      const recommendedOption = tail
        ? proposals.some((candidate) => !candidate.overCapacity)
          ? "merge"
          : "independent"
        : "split";
      return {
        // 按高保真页面与 V3.3.50 协议，确认按钮只依据本轮方案条件；
        // 物料供应属于排产风险，不动态改写按钮文案或确认入口。
        confirmed: sourceBatches.length > 0 && !recalculatedFromCapacity,
        databaseBacked: true,
        recalculatedFromCapacity,
        confirmedBy: "数据库状态",
        confirmedAt: "",
        round: 1,
        rawBefore: e.productionOrderQty || scheduleQty,
        batches,
        // 方案表要连已正式排产/已完成批次一起展示，但本轮决策仍只看 batches，
        // 所以另开一份展示行，不能直接替换 batches。
        batchTableRows: renderedBatches,
        capacity,
        scheduleQty,
        mergePlanningThreshold: xinlanSmallQtyThreshold(),
        tailQty: tail?.qty || 0,
        allCandidates: proposals,
        candidates: proposals,
        recommendedOption,
        recommendedCandidate: null,
        selectedOption: recommendedOption,
        selectedCandidate: null,
        selectionSource: "system",
        candidateVersion: 1,
        candidateCodeMap: {},
        nextCandidateCodeSeq: 0,
        recommendationStale: false,
      };
    }
    const a = (e.schemeHistory?.length || 0) + 1,
      s = e.batchDecision?.round === a ? e.batchDecision : null,
      i = e.batchCapacityOverride || e.techCard.beamCapacity,
      n = Number.isFinite(e.unplannedQty) ? e.unplannedQty : e.qty,
      d = n > 0 ? Math.min(n, e.scheduleQtyOverride || n) : 0,
      r = [];
    let c = d,
      o = e.nextBatchSeq || 1;
    for (; c > 0;) {
      const e = Math.min(i, c);
      (r.push({
        no: `PC-${String(o).padStart(2, "0")}`,
        qty: e,
        kind: "normal",
      }),
        (c -= e),
        o++);
    }
    const l = r[r.length - 1],
      u = l && (e.forceTail || l.qty < i) ? l : null;
    u && (u.kind = "tail");
    let p = et(e, u, i);
    const v = p;
    const h = u ? p[0] || null : null,
      m = De(h),
      $ = u
        ? h
          ? "merge"
          : "independent"
        : "split",
      f = {
        confirmed: !1,
        confirmedBy: "",
        confirmedAt: "",
        round: a,
        rawBefore: n,
        batches: r,
        capacity: i,
        scheduleQty: d,
        mergePlanningThreshold: xinlanSmallQtyThreshold(),
        tailQty: u?.qty || 0,
        allCandidates: v,
        candidates: p,
        recommendedOption: $,
        recommendedCandidate: null,
        selectedOption: $,
        selectedCandidate: null,
        selectionSource: "system",
        candidateVersion: (s?.candidateVersion || 0) + 1,
        candidateCodeMap: {},
        nextCandidateCodeSeq: 0,
        recommendationStale: !1,
      };
    Be(Oe(f, p));
    const g = m ? p.findIndex((e) => De(e) === m) : -1;
    return (
      (f.recommendedCandidate = g >= 0 ? g : null),
      (f.selectedCandidate = "merge" === $ ? f.recommendedCandidate : null),
      (f.candidateVersionSignature = Te(p)),
      f
    );
  }
  function at(e) {
    return Math.max(0, Number(e.noBatchQty ?? e.unplannedQty) || 0);
  }
  function xinlanActiveDatabaseBatches(order) {
    return (Array.isArray(order?.dbBatches) ? order.dbBatches : []).filter(
      (batch) => String(batch?.status || "").toUpperCase() !== "CANCELLED",
    );
  }
  function xinlanAllActiveBatchesLocked(order) {
    const activeBatches = xinlanActiveDatabaseBatches(order);
    return activeBatches.length > 0 && activeBatches.every((batch) =>
      ["SCHEDULED", "COMPLETED"].includes(String(batch?.status || "").toUpperCase()),
    );
  }
  function st(e) {
    return (e.poolBatches || []).filter(
      (e) => "waiting" === e.status || "reserved" === e.status,
    );
  }
  function it(e) {
    return st(e).reduce((e, t) => e + t.qty, 0);
  }
  function nt(e) {
    return e.lockedQtyTotal || 0;
  }
  function dt(e) {
    e?.batchDecision &&
      ((e.initialBatchDraft = {
        round: e.batchDecision.round,
        scheduleQty: e.batchDecision.scheduleQty,
        capacity: e.batchDecision.capacity,
      }),
      (e.lastBatchDeleteUndo = null));
  }
  function rt(e, t) {
    if (e.batchConfirmed) return !1;
    if (e.relatedPreconfirm)
      return (
        he(
          "该来源方案已被其他合缸方案预确认，请先在关联方案中撤销预确认",
          "error",
        ),
        !1
      );
    if (He(e).length)
      return (
        he("当前存在已建预方案；修改排单数量前请先明确撤销预方案", "error"),
        !1
      );
    const a = Math.round(Number(t));
    const maxScheduleQty = Math.max(
      0,
      Number(e.unplannedQty) || 0,
      Number(e.databasePendingQty) || 0,
    );
    return (
      !(!Number.isFinite(a) || a < 1 || a > maxScheduleQty) &&
      ((e.scheduleQtyOverride = a),
      (e.batchConfirmed = !1),
      (e.tailConfirmed = !1),
      (e.batchConfirmedBy = ""),
      (e.batchConfirmedAt = ""),
      (e.lastBatchDeleteUndo = null),
      (e.batchDecision = tt(e, O.indexOf(e))),
      !0)
    );
  }
  async function ct(e) {
    if (!e || e.batchConfirmed) return false;
    if (e.relatedPreconfirm) {
      he("该来源方案正被其他订单预确认占用，不能重新计算", "error");
      return false;
    }
    if (He(e).length) {
      he("当前存在已建预方案，请先撤销关联预确认后再重新计算", "error");
      return false;
    }
    if (e.databaseBacked || (Array.isArray(e.dbBatches) && e.dbBatches.length > 0)) {
      if (e.schemeHistory?.length && window.XinlanBackend?.productionBatches?.recalculateSplitMerge) {
        try {
          await window.XinlanBackend.productionBatches.recalculateSplitMerge(
            e.order,
            "重新计算拆合缸方案，撤销上一轮未正式排产链路",
          );
          await xinlanReloadProductionOrdersKeepSelection(e.order);
          he("上一轮未正式排产方案已撤销，已恢复为可修改状态", "success");
          return true;
        } catch (error) {
          he(error instanceof Error ? error.message : "重新计算方案失败", "error");
          return false;
        }
      }
    }
    e.splitMergeConfirmed = false;
    e.batchDecision = tt(e, O.indexOf(e));
    pt();
    he(
      `候选方案已重新计算为 V${e.batchDecision.candidateVersion}，系统推荐固定为方案A`,
      "success",
    );
    return true;
  }
  function ot(e) {
    const t = e.batchDecision,
      databaseBacked = Array.isArray(e.dbBatches) && e.dbBatches.length > 0,
      a = t.batches.find((e) => "tail" === e.kind),
      s =
        t.scheduleQty <= 0 &&
        t.batches.length > 0 &&
        t.batches.every((e) => "unplanned" === e.kind),
      i = Math.max(0, (t.rawBefore ?? e.unplannedQty) - t.scheduleQty),
      n =
        (t.scheduleQty,
        t.rawBefore ?? e.unplannedQty,
        "merge" === t.selectedOption && null != t.selectedCandidate
          ? De(t.candidates?.[t.selectedCandidate])
          : ""),
      d = !!t.preserveAfterPreconfirmRelease,
      r = (t.allCandidates || t.candidates || []).slice(),
      // 真实数据库候选已经由后端计算，不能再与原型本地候选混算，否则每次重算都会被误判为失效。
      c = e.batchConfirmed || d || databaseBacked ? r : et(e, a, t.capacity),
      o = new Map(c.map((e) => [Ae(e), e]));
    if (
      (c.forEach((e) => (e.overCapacity = !!a && a.qty + e.qty > t.capacity)),
      e.batchConfirmed || d)
    )
      d && (t.recommendationStale = !1);
    else {
      const e = new Map(r.map((e) => [Ae(e), e])),
        a = new Map(c.map((e) => [Ae(e), e])),
        s = c.some((t) => {
          const a = e.get(Ae(t));
          return !a || (a.due || "") !== (t.due || "");
        }),
        i =
          null == t.selectedCandidate
            ? null
            : t.candidates?.[t.selectedCandidate],
        n = [r.find((e) => "A" === e.displayCode), i]
          .filter(Boolean)
          .map(Ae)
          .some((e) => !a.has(e));
      t.recommendationStale = s || n;
    }
    const l = Be(Oe(t, r));
    if (
      (l.forEach((s) => {
        const i = o.get(Ae(s));
        ((s.stale = !e.batchConfirmed && !i),
          i &&
            ((s.confirmed = i.confirmed),
            (s.preconfirmed = i.preconfirmed),
            (s.status = i.status),
            (s.sources = i.sources),
            (s.order = i.order),
            (s.batch = i.batch),
            (s.qty = i.qty),
            (s.due = i.due),
            (s.enteredAt = i.enteredAt),
            (s.dueGap = i.dueGap)),
          (s.overCapacity = !!a && a.qty + s.qty > t.capacity));
      }),
      (t.allCandidates = l),
      (t.candidates = a ? l : []),
      !e.batchConfirmed &&
        "manual" === t.selectionSource &&
        "merge" === t.selectedOption &&
        n)
    ) {
      const e = t.candidates.findIndex((e) => De(e) === n);
      ((t.selectedCandidate = e >= 0 ? e : null),
        e < 0 && (t.selectedOption = null));
    }
    t.candidates.forEach((e) => (e.overCapacity = a.qty + e.qty > t.capacity));
    const u =
      "merge" === t.recommendedOption
        ? t.candidates.findIndex((e) => "A" === e.displayCode)
        : -1;
    ((t.recommendedCandidate = u >= 0 ? u : null),
      e.batchConfirmed ||
        "system" !== t.selectionSource ||
        ((t.selectedOption = t.recommendedOption),
        (t.selectedCandidate =
          "merge" === t.recommendedOption ? t.recommendedCandidate : null)),
      null != t.selectedCandidate &&
        t.selectedCandidate >= t.candidates.length &&
        (t.selectedCandidate = t.recommendedCandidate),
      "merge" === t.selectedOption &&
        null != t.selectedCandidate &&
        t.candidates[t.selectedCandidate]?.overCapacity &&
        ((t.selectedOption = null),
        (t.selectedCandidate = null),
        (t.selectionSource = null)),
      a &&
        null == t.selectedCandidate &&
        "merge" === t.selectedOption &&
        (t.selectedOption = null));
    const p = t.candidates.some(
      (e, a) =>
        a >= 3 &&
        (a === t.selectedCandidate ||
          a === t.recommendedCandidate ||
          e.preconfirmed),
    );
    p && (t.moreCandidatesExpanded = !0);
    const v = !!t.moreCandidatesExpanded,
      h =
        (s
          ? e.qty.toLocaleString()
          : "independent" === t.recommendedOption
            ? a.qty >= t.mergePlanningThreshold &&
              t.mergePlanningThreshold.toLocaleString()
            : "merge" === t.recommendedOption || t.recommendedOption,
        (t.batchTableRows || t.batches)
          .map((a, s) => {
            if ("unplanned" === a.kind)
              return `<tr><td>${s + 1}</td><td>—</td><td style="text-align:right"><b>${a.qty.toLocaleString()} 米</b></td><td><span class="batch-kind">未排数</span></td><td>—</td><td>无批次号，待后续排单</td><td class="batch-operation-cell">—</td></tr>`;
            let i = "独立生成染色与织造任务";
            if ("locked" === a.kind) {
              return `<tr><td>${s + 1}</td><td>${xinlanBatchDisplay(a.no, !0)}</td><td style="text-align:right"><b>${a.qty.toLocaleString()} 米</b></td><td><span class="batch-kind">${"COMPLETED" === String(a.status || "").toUpperCase() ? "已完成批次" : "已排产批次"}</span></td><td>—</td><td>链路已生成，状态保持不变</td><td class="batch-operation-cell">—</td></tr>`;
            }
            "tail" === a.kind &&
              (i =
                "independent" === t.recommendedOption
                  ? "建议保持尾量独立生产（不合缸）"
                  : "merge" === t.recommendedOption
                    ? "建议采用可用合缸候选"
                    : "建议进入合缸候选池");
            const n =
              !e.batchConfirmed &&
              !e.splitMergeConfirmed &&
              t.batches.filter((e) => "unplanned" !== e.kind).length > 1;
            const persistedBatch = ["READY", "SCHEDULED", "COMPLETED"].includes(String(a.status || "").toUpperCase());
            return `<tr><td>${s + 1}</td><td>${xinlanBatchDisplay(a.no, !!e.batchConfirmed || persistedBatch)}</td><td style="text-align:right"><b>${a.qty.toLocaleString()} 米</b></td><td>${"tail" === a.kind ? '<span class="batch-kind tail">尾量批次</span>' : '<span class="batch-kind">正常批次</span>'}</td><td>${Math.max(1, Math.ceil(a.qty / t.capacity))} 轴</td><td>${i}</td><td class="batch-operation-cell">${e.batchConfirmed || e.splitMergeConfirmed ? "—" : `<button class="batch-remove-btn" type="button" data-remove-batch-index="${t.batches.indexOf(a)}" title="${n ? "从本次排单中移除该数量，并重新计算全部建议批次" : "最后一个建议批次不能删除"}" ${n ? "" : "disabled"}>删除</button>`}</td></tr>`;
          })
          .join("")),
      m = t.batches.filter((e) => "unplanned" !== e.kind).length,
      b =
        a && t.candidates.length
          ? t.candidates
              .map((s, i) => {
                const n = s.sources?.length
                    ? s.sources
                    : [
                        {
                          order: s.order,
                          batch: xinlanBatchDisplay(s.batch, !!s.confirmed),
                          qty: s.qty,
                          confirmed: s.confirmed,
                          status: s.status,
                          due: s.due,
                        },
                      ],
                  d = [
                    {
                      order: e.order,
                      batch: xinlanBatchDisplay(a.no, !!e.batchConfirmed),
                      qty: a.qty,
                      confirmed: !0,
                      status: "已确认",
                      current: !0,
                    },
                    ...n,
                  ],
                  r = d.length,
                  c = d.filter((e) => e.confirmed).length,
                  o = d.reduce((e, t) => e + t.qty, 0),
                  l = _e(s.due),
                  u =
                    (s.match || "")
                      .split("；")
                      .filter((e) => !/[+]|\d[\d,]*米/.test(e))
                      .join("；")
                      .replace(/^(?:[两三四五六七八九十]个?|\d+个?)批次/, "") ||
                    "规格、颜色及染色工艺相容",
                  p = "merge" === t.recommendedOption && "A" === s.displayCode,
                  h = !!s.linkedSelection && e.relatedPreconfirm,
                  m = s.stale
                    ? "方案已失效"
                    : s.overCapacity
                      ? "超上限备选"
                      : h
                        ? "关联自动选择"
                        : c < r
                          ? "预选方案"
                          : s.preconfirmed
                            ? "预确认就绪"
                            : p
                              ? "系统推荐"
                              : "可用备选",
                  b = s.stale
                    ? "stale"
                    : s.overCapacity
                      ? "over"
                      : h
                        ? "preconfirmed"
                        : c < r
                          ? "pending"
                          : s.preconfirmed
                            ? "preconfirmed"
                            : p
                              ? "system"
                              : "available",
                  $ = `merge-plan-${e.id}-${i}`,
                  f =
                    i >= 3 && !v
                      ? " more-candidate hidden"
                      : i >= 3
                        ? " more-candidate"
                        : "",
                  g = d
                    .map(
                      (e) =>
                        `<div class="merge-plan-member ${e.current ? "current" : ""}"><div class="merge-plan-member-order">${e.order} / ${e.batch}${e.current ? "<small>本订单尾量</small>" : ""}</div><div class="merge-plan-member-qty">${e.qty.toLocaleString()} 米</div><span class="merge-source-status merge-plan-member-status ${e.current ? "current" : e.preconfirmed ? "preconfirmed" : e.confirmed ? "confirmed" : "pending"}">${e.current ? "本单 · 确认" : e.status}</span></div>`,
                    )
                    .join("");
                return `<div class="merge-plan-card${f} ${i === t.selectedCandidate ? "selected" : ""} ${s.overCapacity ? "over-capacity" : ""} ${s.stale ? "stale" : ""}"><div class="merge-plan-head"><input id="${$}" type="radio" name="mergeCandidate" value="${i}" ${i === t.selectedCandidate ? "checked" : ""} ${e.batchConfirmed || e.relatedPreconfirm || s.overCapacity || s.stale || t.recommendationStale ? "disabled" : ""}/><div><label class="merge-plan-title" for="${$}"><span class="merge-plan-state ${b}">${m}</span><span>方案 ${s.displayCode || Ee(i)} · 合并 ${r} 个生产批次</span><span class="merge-plan-title-qty">| 合缸后数量 <span class="merge-plan-title-qty-value">${o.toLocaleString()} 米</span></span></label><div class="merge-plan-sub">${s.stale ? "候选来源已变化，请重新计算方案。" : s.overCapacity ? `超出固定单批容量 ${t.capacity.toLocaleString()} 米，仅供比较；请先调整容量。` : h ? `由 ${(e.relatedPreconfirm && O.find((t) => t.id === e.relatedPreconfirm.ownerOrderId)?.order) || "关联订单"} 的单向预占自动选中；不新增反向预占记录。` : `匹配条件：${u}；优先原因：${l.text}。`}</div></div><div class="merge-plan-tags"><span class="merge-plan-urgency ${l.cls}">${l.text}</span><span class="merge-plan-progress ${c === r ? "all" : ""}">${h ? "对应方案" : `${c}/${r} ${s.preconfirmed ? "已就绪" : "已确认"}`}</span>${i === t.selectedCandidate ? `<span class="merge-plan-current-tag">${h ? "关联选中" : "当前选择"}</span>` : ""}</div></div><details class="merge-plan-members ${r <= 3 ? "always-open" : ""}" ${r <= 3 ? "open" : ""}><summary><span>生产批次明细</span><span>${r} 条</span></summary><div class="merge-plan-member-head"><span>订单号 / 批次号</span><span>数量</span><span>状态</span></div>${g}</details></div>`;
              })
              .join("")
          : '<div class="merge-candidate-empty">当前没有满足规格、颜色、工艺与交期条件的合缸候选</div>',
      $ = Math.max(0, t.candidates.length - 3),
      f =
        0 === $
          ? ""
          : p
            ? '<div class="merge-more-row expanded forced"><span>更多方案已展开 · 含当前选择或关键方案</span></div>'
            : `<button class="merge-more-row ${v ? "expanded" : ""}" type="button" data-toggle-more-candidates><span>${v ? "收起更多方案" : `更多方案（${$}）`}</span><span class="arrow">⌄</span></button>`,
      g =
        i > 0
          ? `尾量撤销批次号，与原有 ${i.toLocaleString()} 米未排数量合并`
          : "尾量撤销批次号，全部转为无批次号的未排数量",
      y = a
        ? (() => { const hasMergeCandidates = t.candidates.length > 0; const start = hasMergeCandidates ? 2 : 1; return `<div class="batch-decision-choices"><label class="batch-decision-choice"><input type="radio" name="batchOption" value="independent" ${"independent" === t.selectedOption ? "checked" : ""} ${e.batchConfirmed || e.relatedPreconfirm ? "disabled" : ""}/><span class="batch-decision-index">${start}</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">保持尾量独立生产（不合缸）</span><span class="batch-decision-choice-desc">确认后独立排产，并从合缸候选中排除</span></span><span class="batch-decision-side-tag ${"independent" === t.recommendedOption ? "system" : ""}">${"independent" === t.recommendedOption ? "系统推荐" : "人工选项"}</span></label><label class="batch-decision-choice"><input type="radio" name="batchOption" value="pool" ${"pool" === t.selectedOption ? "checked" : ""} ${e.batchConfirmed || e.relatedPreconfirm ? "disabled" : ""}/><span class="batch-decision-index">${start + 1}</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">进入合缸候选池</span><span class="batch-decision-choice-desc">保留尾量批次号 ${xinlanBatchDisplay(a.no, !!e.batchConfirmed)}，供其他相容订单推荐</span></span><span class="batch-decision-side-tag ${"pool" === t.recommendedOption ? "system" : ""}">${"pool" === t.recommendedOption ? "系统推荐" : "人工选项"}</span></label><label class="batch-decision-choice"><input type="radio" name="batchOption" value="unplanned" ${"unplanned" === t.selectedOption ? "checked" : ""} ${e.batchConfirmed || e.relatedPreconfirm ? "disabled" : ""}/><span class="batch-decision-index">${start + 2}</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">进入未排数</span><span class="batch-decision-choice-desc">${g}</span></span><span class="batch-decision-side-tag">人工选项</span></label><label class="batch-decision-choice disabled"><input type="radio" name="batchOptionDisabled" value="split" disabled/><span class="batch-decision-index">${start + 3}</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">无尾量，按当前批次生产</span><span class="batch-decision-choice-desc">本轮存在尾量，此选项不适用。</span></span><span class="batch-decision-side-tag">不适用</span></label></div>`; })()
        : "",
      k =
        '<div class="batch-decision-choices"><label class="batch-decision-choice disabled"><input type="radio" name="batchOptionDisabled" disabled/><span class="batch-decision-index">1</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">与候选尾量合缸</span><span class="batch-decision-choice-desc">本轮无尾量，此选项不适用。</span></span><span class="batch-decision-side-tag">不适用</span></label><label class="batch-decision-choice disabled"><input type="radio" name="batchOptionDisabled" disabled/><span class="batch-decision-index">2</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">保持尾量独立生产（不合缸）</span><span class="batch-decision-choice-desc">本轮无尾量，此选项不适用。</span></span><span class="batch-decision-side-tag">不适用</span></label><label class="batch-decision-choice disabled"><input type="radio" name="batchOptionDisabled" disabled/><span class="batch-decision-index">3</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">进入合缸候选池</span><span class="batch-decision-choice-desc">本轮无尾量，此选项不适用。</span></span><span class="batch-decision-side-tag">不适用</span></label><label class="batch-decision-choice disabled"><input type="radio" name="batchOptionDisabled" disabled/><span class="batch-decision-index">4</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">进入未排数</span><span class="batch-decision-choice-desc">本轮无尾量，此选项不适用。</span></span><span class="batch-decision-side-tag">不适用</span></label><label class="batch-decision-choice"><input type="radio" name="batchOption" value="split" checked disabled/><span class="batch-decision-index">5</span><span class="batch-decision-copy"><span class="batch-decision-choice-title">无尾量，按当前批次生产</span><span class="batch-decision-choice-desc">所有批次均为正常批次，无需处理尾量。</span></span><span class="batch-decision-side-tag system">系统结果</span></label></div>',
      w = k
        .replace('value="split" checked disabled', 'value="split" disabled')
        .replace(
          "所有批次均为正常批次，无需处理尾量。",
          "尚未录入本次排单数量，录入后系统自动判断。",
        )
        .replace(
          'batch-decision-side-tag system">系统结果',
          'batch-decision-side-tag">待排单',
        ),
      C = t.recommendationStale
        ? `<div class="candidate-version-alert"><b>推荐条件已变化：</b>候选来源、数量或交期发生变化。当前V${t.candidateVersion}保持原字母与顺序，请重新计算后生成新版本；新版本的系统推荐仍为方案A。</div>`
        : "",
      S = s
        ? `<div class="merge-candidate-list merge-decision-list"><div class="merge-candidate-head"><span>尾量处理选项 · 尚未排单</span></div>${w}</div>`
        : a
          ? `${C}<div class="merge-candidate-list merge-decision-list"><div class="merge-candidate-head tail-decision-head"><span class="batch-decision-index">1</span><span>与候选尾量合缸 · 当前尾量 ${a.qty.toLocaleString()}米</span><span class="candidate-version-tag">方案版本 V${t.candidateVersion}</span></div>${b}${f}${y}</div>`
          : e.batchConfirmed
            ? `<div class="merge-candidate-list merge-decision-list confirmed-plan-readonly"><div class="merge-candidate-head"><span>拆合缸方案 · 已确认（只读）</span><span class="candidate-version-tag">已写入链路</span></div>${k}</div>`
            : `<div class="merge-candidate-list merge-decision-list"><div class="merge-candidate-head"><span>尾量处理选项 · 本轮无尾量</span></div>${k}</div>`,
      x =
        "pool" === t.selectedOption
          ? "尾量进入合缸候选池"
          : "unplanned" === t.selectedOption
            ? "尾量进入未排数（无批次号）"
            : "merge" === t.selectedOption
              ? "采用合缸方案"
              : "independent" === t.selectedOption
                ? "尾量独立生产"
                : "采用系统拆缸建议",
      L = e.batchConfirmed
        ? t.selectedOption
        : t.selectedOption || t.recommendedOption,
      q = s
        ? "待排单"
        : a
          ? "merge" === L
            ? "推荐合缸"
            : "pool" === L
              ? "进入候选池"
              : "independent" === L
                ? "独立生产"
                : "unplanned" === L
                  ? "进入未排数"
                  : "待选择"
          : "无需处理",
      M = O.some((t) => t.relatedPreconfirm?.ownerOrderId === e.id),
      D = e.batchConfirmed
        ? ""
        : `<div class="batch-header-actions">${M ? '<button class="batch-header-action release" type="button" data-release-related-preconfirm>撤销关联预确认</button>' : ""}${t.recommendationStale ? '<button class="batch-header-action" type="button" data-recalculate-candidates>重新计算方案</button>' : ""}${e.lastBatchDeleteUndo?.round === t.round ? '<button class="batch-header-action undo" type="button" data-undo-batch-delete>撤销上次删除</button>' : ""}<button class="batch-header-action" type="button" data-restore-initial-batch ${
            (function (e) {
              const t = e?.initialBatchDraft,
                a = e?.batchDecision;
              return !(
                !t ||
                !a ||
                t.round !== a.round ||
                (a.scheduleQty === t.scheduleQty &&
                  a.capacity === t.capacity &&
                  "manual" !== a.selectionSource)
              );
            })(e)
              ? ""
              : "disabled"
          }>恢复初始方案</button></div>`;
    return `<section class="review-section batch-suggestion-section"><div class="review-section-head"><div class="review-section-title">系统拆缸 / 合缸建议</div>${D}</div><div class="batch-decision-summary"><div class="batch-summary-item batch-summary-input group-start"><div class="batch-summary-label">无批次号未排</div><div class="batch-summary-value">${at(e).toLocaleString()} 米</div></div><div class="batch-summary-item batch-summary-input"><div class="batch-summary-label">本次排单数量</div><div class="batch-summary-value">${t.scheduleQty.toLocaleString()} 米</div></div><div class="batch-summary-item batch-summary-input group-end"><div class="batch-summary-label">固定单批容量</div><div class="batch-summary-value">${t.capacity.toLocaleString()} 米</div></div><div class="batch-summary-item batch-summary-output group-start"><div class="batch-summary-label">建议生产批次</div><div class="batch-summary-value">${m} 批</div></div><div class="batch-summary-item batch-summary-output"><div class="batch-summary-label">本轮尾量</div><div class="batch-summary-value ${a ? "warn" : "ok"}">${a ? a.qty.toLocaleString() + " 米" : "无"}</div></div><div class="batch-summary-item batch-summary-output"><div class="batch-summary-label">尾量处理建议</div><div class="batch-summary-value ${a && "无需处理" !== q ? "warn" : "ok"}">${q}</div></div></div></section><div class="batch-table-wrap"><table class="batch-table"><thead><tr><th>序号</th><th>建议批次</th><th>建议数量</th><th>批次类型</th><th>预计织轴</th><th>处理建议</th><th class="batch-operation-cell">操作</th></tr></thead><tbody>${h}</tbody></table></div>${S}${e.batchConfirmed ? `<div class="batch-confirm-record"><b>批次方案已确认：</b>${t.confirmedBy || e.batchConfirmedBy || xinlanCurrentGanttUser()} 于 ${t.confirmedAt || e.batchConfirmedAt || "—"} 确认“${x}”。${"pool" === t.selectedOption ? "该尾量作为正式批次长期显示并进入候选池，不并入无批次号未排数量。" : "unplanned" === t.selectedOption ? "该拟尾量批次号已撤销并进入未排数，本次不生成尾量排产链路。" : "后续生成链路时，以这些生产批次作为染色、织轴需求和织造任务的最小关联单位。"}</div>` : ""}`;
  }
  (O.forEach((e, t) => {
    if (
      ((e.schemeHistory = e.schemeHistory || []),
      (e.poolBatches = e.poolBatches || []),
      (e.tailBatches = e.tailBatches || []),
      (e.nextBatchSeq = e.nextBatchSeq || 1),
      e.tailPoolSource &&
        e.batchConfirmed &&
        e.sourceTailQty &&
        !e.poolBatches.length)
    ) {
      const t = Math.min(e.sourceTailQty, e.productionOrderQty),
        a = Math.max(0, e.productionOrderQty - t),
        s = {
          no: e.sourceTailBatch || "PC-01",
          qty: t,
          status: "waiting",
          round: 1,
          enteredAt: xinlanExecutionNow(),
          source: "历史已确认方案",
        };
      (e.poolBatches.push(s),
        e.tailBatches.push(s),
        (e.lockedQtyTotal = a),
        (e.unplannedQty = 0),
        (e.nextBatchSeq = Math.max(
          2,
          Number((e.sourceTailBatch || "PC-01").split("-")[1] || 1) + 1,
        )));
    } else
      ((e.lockedQtyTotal = e.lockedQtyTotal || 0),
        Number.isFinite(e.unplannedQty) ||
          (e.unplannedQty = Math.max(
            0,
            e.productionOrderQty - e.lockedQtyTotal - it(e),
          )));
    ((e.qty = e.unplannedQty),
      // 只要当前有效批次全部已排产/已完成，订单就进入高保真页面的锁定态；
      // 历史 CANCELLED 批次不参与判断。
      (e.batchConfirmed = xinlanActiveDatabaseBatches(e).length
        ? xinlanAllActiveBatchesLocked(e)
        : !1),
      (e.batchConfirmedBy = ""),
      (e.batchConfirmedAt = ""),
      (e.batchDecision = tt(e)),
      dt(e));
  }),
    O.forEach((e, t) => {
      ((e.batchDecision = null),
        (e.batchDecision = tt(e)),
        e.batchDecision?.recalculatedFromCapacity &&
          (e.splitMergeConfirmed = !1),
        xinlanActiveDatabaseBatches(e).length &&
          (e.batchConfirmed = xinlanAllActiveBatchesLocked(e)),
        dt(e));
    }));
  const lt = {
    高密弹力斜纹布: "FAB-26001",
    轻薄衬衫布: "FAB-26002",
    再生棉工装布: "FAB-26003",
    箱包帆布: "FAB-26004",
    家纺平纹布: "FAB-26005",
  };
  function ut(e) {
    if (e.productCode) return e.productCode;
    if (lt[e.product]) return lt[e.product];
    let t = 0;
    for (const a of String(e.product || ""))
      t = (31 * t + a.charCodeAt(0)) % 9e4;
    return `FAB-${String(1e4 + t).slice(-5)}`;
  }
  function pt() {
    const t = O.filter((e) => "archived" !== e.status),
      a = (p || "").trim().toLowerCase(),
      s = (e) =>
        e.splitMergeConfirmed && !e.batchConfirmed
          ? "confirmedPending"
          : !e.batchConfirmed && (e.unplannedQty > 0 || Number(e.databasePendingQty || 0) > 0)
            ? "batchPending"
            : e.unplannedQty > 0
              ? "continue"
              : it(e) > 0
                ? "pool"
                : "completed";
    let i = t.filter((e) =>
      "due" === v
        ? ((e) => (!h || e.due >= h) && (!m || e.due <= m))(e)
        : ((e) =>
            !a ||
            [
              e.order,
              e.sales,
              e.customer,
              ut(e),
              e.product,
              e.spec,
              e.displayColor ?? e.color,
              e.techCard?.processCode || "",
              e.techCard?.processName || "",
            ]
              .join(" ")
              .toLowerCase()
              .includes(a))(e),
    );
    const totalFiltered = i.length;
    const filterKey = `${v}:${a}:${h}:${m}`;
    pendingOrderPager ??= window.XinlanPager?.create({
      after: () => e("pendingOrderList"), pageSize: 20, pageSizeOptions: [10, 20, 50],
      unit: "条订单", onChange: () => pt(),
    });
    if (pendingOrderPagerFilterKey !== filterKey) {
      pendingOrderPagerFilterKey = filterKey;
      pendingOrderPager?.reset();
    }
    ("due" === v &&
      (i = i
        .slice()
        .sort(
          (e, t) =>
            e.due.localeCompare(t.due) || e.order.localeCompare(t.order),
        )),
      (i = pendingOrderPager ? pendingOrderPager.slice(i) : i.slice(0, 20)),
      e("overviewStagePendingCount") &&
        (e("overviewStagePendingCount").textContent = xinlanBackendPendingOrderCount ?? t.length),
      e("pendingFilteredCount") &&
        (e("pendingFilteredCount").innerHTML = `当前筛选共 <b>${totalFiltered}</b> 条`),
      l && !O.some((e) => e.id === l) && (l = null),
      (e("pendingOrderList").innerHTML = i.length
        ? i
            .map((e) => {
              const t = s(e),
                a = {
                  pool: "尾量待合缸",
                  continue: "待继续排单",
                  completed: "全部已排",
                  batchPending: "待确认拆合缸",
                  confirmedPending: "方案已确认·待联动排产",
                }[t],
                i = !!e.techCard?.isFixedProcess,
                n = i
                  ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17 10V8a5 5 0 0 0-10 0v2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8a2 2 0 0 0-2-2h-1zm-8 0V8a3 3 0 1 1 6 0v2H9z"/></svg>'
                  : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10V8a5 5 0 0 1 9.2-2.7l-1.7 1.1A3 3 0 0 0 9 8v2h9a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h1z"/><path d="M16.2 5.3l2.3-1.5 1.1 1.7-2.3 1.5z"/></svg>';
              // 面料类别来自产品主数据 product_category，按高保真放在
              // 产品名称与颜色之间；缺失时明确提示待维护，不用纱线成分代替。
              return `<article class="pending-order-card ${"pool" === t || "completed" === t || "confirmedPending" === t ? "ready-card" : ""} ${l === e.id ? "active" : ""}" data-pending-select="${e.id}"><div class="pending-order-main"><div class="pending-order-no"><span>${e.order}</span><span class="pending-order-status ${"pool" === t || "completed" === t || "confirmedPending" === t ? "ready" : "batch-pending"}">${a}</span></div><div class="pending-order-product">${F(e.product)} · ${F(e.productCategory || "面料类别待维护")} · ${F(e.displayColor ?? e.color)} · ${(Number.isFinite(e.productionOrderQty) ? e.productionOrderQty : Number(e.qty || 0)).toLocaleString()}米</div><div class="pending-order-business"><span class="pending-order-sales">销售订单 ${e.sales}</span><span class="pending-order-spec" title="${F(e.spec)}">规格 ${F(e.spec)}</span></div><div class="pending-order-bottom"><div class="pending-order-bottom-main"><span>交期 ${e.due.replaceAll("-", "/")}</span><span>P${e.priority}</span><span class="pending-order-customer" title="${F(e.customer)}">${F(e.customer)}</span><div class="pending-order-tech-inline"><span class="pending-process-pill ${i ? "fixed" : "dynamic"}" title="${i ? "固定工艺：固定资源作为排产约束" : "非固定工艺：资源由适配池推荐"}">${n}<span title="${e.techCard.processCode} / ${e.techCard.version}">${e.techCard.processCode} / ${e.techCard.version}</span></span></div></div></div></div></article>`;
            })
            .join("")
        : '<div class="pending-order-empty"><b>没有符合筛选条件的订单</b>可调整搜索条件或状态筛选。</div>'),
      i.forEach((e) => {
        const t = document.querySelector(`[data-pending-select="${e.id}"]`),
          a = t?.querySelector(".pending-order-product");
        if (!a) return;
        const s = document.createElement("span"),
          i = document.createElement("span"),
          n = document.createElement("span"),
          d = document.createElement("span");
        ((s.className = "pending-order-product-main"),
          (s.textContent = a.textContent),
          (i.className = "pending-order-tail locked"),
          (i.textContent = `已锁 ${nt(e).toLocaleString()}米`),
          (n.className = "pending-order-tail unlocked"),
          (n.textContent = `未排 ${at(e).toLocaleString()}米`),
          (d.className = "pending-order-tail pool"),
          (d.textContent = `候选尾量 ${it(e).toLocaleString()}米`),
          a.replaceChildren(s, i, n, d));
      }),
      i.forEach((e) => {
        const t = document.querySelector(`[data-pending-select="${e.id}"]`);
        if (!t) return;
        const a = t.querySelector(".pending-order-no"),
          s = a?.firstElementChild,
          i = a?.querySelector(".pending-order-status");
        if (a && s && i) {
          const t = document.createElement("span"),
            s = document.createElement("span");
          ((t.className = "pending-order-sales-inline"),
            (t.textContent = `| ${e.sales}`),
            (s.className = "pending-order-due-inline"),
            (s.textContent = `| 交期 ${e.due.replaceAll("-", "/")}`),
            a.insertBefore(t, i),
            a.insertBefore(s, i));
        }
        const n = t.querySelector(".pending-order-product-main");
        if (n) {
          const productCode = ut(e),
            productName = String(e.product || "").trim();
          // 产品名称与产品编码相同时，产品名称已经代表了该产品，不能再次补编码。
          // 只有产品名称是描述性名称且与编码不同，才在前面补充产品编码。
          if (
            productCode &&
            productCode.trim().toUpperCase() !== productName.toUpperCase()
          ) {
            const t = document.createElement("span");
            ((t.className = "pending-order-product-code"),
              (t.textContent = productCode),
              n.prepend(t, document.createTextNode(" · ")));
          }
        }
        const d = t.querySelector(".pending-order-business"),
          r = d?.querySelector(".pending-order-sales"),
          c = d?.querySelector(".pending-order-spec"),
          o = t.querySelector(".pending-order-bottom-main"),
          l = o?.firstElementChild,
          u = o?.querySelector(".pending-order-customer"),
          p = t.querySelector(".pending-order-tech-inline");
        (r?.remove(), l?.textContent?.startsWith("交期 ") && l.remove());
        const v = o?.firstElementChild;
        if (v && /^P\d+/.test(v.textContent || "")) {
          ((v.className = "pending-order-priority"),
            (v.textContent = `P${e.priority}`),
            c && u ? (c.after(u), u.after(v)) : c && c.after(v));
          const t = document.createElement("span");
          ((t.className = "pending-order-process-inline"),
            (t.textContent = `| ${e.techCard.processCode}/${e.techCard.version}`),
            v.after(t));
        }
        p?.remove();
        const h = [
          ...t.querySelectorAll(".pending-order-product .pending-order-tail"),
        ];
        if (o && h.length) {
          const t = document.createElement("div");
          ((t.className = "pending-order-metrics"),
            h.forEach((a, s) => {
              const i = [nt(e), at(e), it(e)][s];
              a.classList.toggle("zero", 0 === i);
              const n = ["已锁", "未排", "尾量"][s];
              a.replaceChildren(document.createTextNode(`${n} `));
              const d = document.createElement("b");
              ((d.textContent = i.toLocaleString()),
                a.append(d, document.createTextNode("米")),
                t.appendChild(a));
            }),
            o.appendChild(t));
        }
      }),
      document.querySelectorAll("[data-pending-select]").forEach((e) =>
        e.addEventListener("click", () => {
          ((l = e.dataset.pendingSelect), pt());
        }),
      ),
      bt());
  }
  function vt(e, t) {
    const a = !!t.isFixedProcess,
      s = `经纱：${F(t.warpYarn)}<br/>纬纱：${F(t.weftYarn)}`,
      i = a
        ? `${t.fixedDyeWorkshop}<br/>${t.fixedDyeLineName}`
        : `${t.dyeMode}<br/>适配车间：${t.fixedDyeWorkshop}`,
      n = a
        ? `设备编码 ${t.fixedDyeLineCode}<br/>固定资源，不可自动换线`
        : `工艺卡可选染色线：${t.candidateDyeLines}<br/>联动排产时根据设备能力、产能、日历和连续生产约束确定具体染色线`,
      d = a
        ? `${t.fixedLoomWorkshop}<br/>${t.fixedLoomCode}`
        : `${t.loomType}<br/>适配织机池`,
      r = a
        ? `${t.loomType}<br/>标准车速 ${t.loomSpeed}`
        : `工艺卡可选织机：${t.candidateLoomCodes}<br/>联动排产时根据机型、钢筘、产能、日历和交期约束确定具体织机`;
    return `<section class="review-section route-section compact-head-section"><div class="review-section-head"><div class="review-section-title">指定工艺与线路属性</div></div><div class="fixed-route-card ${a ? "" : "dynamic"}"><div class="fixed-route-head"><div><div class="fixed-route-title">${t.processCode} · ${t.processName}</div><div class="fixed-route-sub">工艺卡 ${t.cardNo}/${t.version}｜适用：${F(t.fixedRouteScope)}</div></div><span class="fixed-route-lock">${a ? '<svg class="lock-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 10V8a5 5 0 0 0-10 0v2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8a2 2 0 0 0-2-2h-1zm-8 0V8a3 3 0 1 1 6 0v2H9z"/></svg>固定工艺' : '<svg class="lock-icon open-lock-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10V8a5 5 0 0 1 9.2-2.7l-1.7 1.1A3 3 0 0 0 9 8v2h9a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h1z"/><path d="M16.2 5.3l2.3-1.5 1.1 1.7-2.3 1.5z"/></svg>非固定工艺'}</span></div><div class="fixed-route-flow-wrap"><div class="fixed-route-flow"><div class="fixed-route-node yarn"><div class="fixed-route-step">01 · 工艺原料要求</div><div class="fixed-route-node-title">指定纱线</div><div class="fixed-route-node-main yarn-detail-value">${s}</div><div class="fixed-route-node-sub">按工艺卡指定经纬纱执行，变更须经技术部确认</div></div><div class="fixed-route-arrow"><span>→</span></div><div class="fixed-route-node dye"><div class="fixed-route-step">02 · ${a ? "固定染色资源" : "染色适配规则"}</div><div class="fixed-route-node-title">染色工序</div><div class="fixed-route-node-main">${i}</div><div class="fixed-route-node-sub">${n}</div></div><div class="fixed-route-arrow"><span>→</span></div><div class="fixed-route-node beam"><div class="fixed-route-step">03 · 中间物要求</div><div class="fixed-route-node-title">织轴规格</div><div class="fixed-route-node-main">${t.beamSpecText || t.beamType}</div><div class="fixed-route-node-sub">需求数量不使用固定单轴容量<br/>${t.beamRule}</div></div><div class="fixed-route-arrow"><span>→</span></div><div class="fixed-route-node reed"><div class="fixed-route-step">04 · 工装要求</div><div class="fixed-route-node-title">钢筘规格</div><div class="fixed-route-node-main">${t.reedSpecText || t.reedSpec}</div><div class="fixed-route-node-sub">锁定前按工艺规格、需求数量及穿综＋织造＋下机周转时窗校验可用容量</div></div><div class="fixed-route-arrow"><span>→</span></div><div class="fixed-route-node loom"><div class="fixed-route-step">05 · ${a ? "固定织造资源" : "织造适配规则"}</div><div class="fixed-route-node-title">织造工序</div><div class="fixed-route-node-main">${d}</div><div class="fixed-route-node-sub">${r}</div></div></div></div><div class="fixed-route-rule"><b>${a ? "固定工艺规则" : "非固定工艺规则"}</b><span>${t.fixedRoutePolicy} ${a ? '<span class="danger-note">计划员不可直接绕过固定资源。</span>' : '<span style="color:#168865;font-weight:650">系统推荐资源，人工确认后排产。</span>'}</span></div></div></section>`;
  }
  // 批次链路编号要跟「当前存活方案」一致：审计快照里的 plan_id 会被撤销/重排取代，
  // 有效轮次继续显示旧编号，会让人以为链路挂在已作废方案上（历史轮次保留当轮编号）。
  function xinlanBatchLiveChainId(order, batchNo) {
    const row = (Array.isArray(order?.dbBatches) ? order.dbBatches : []).find(
      (batch) => String(batch?.batch_no || "") === String(batchNo || ""),
    );
    const livePlanId = Number(row?.live_plan_id || 0);
    const sharedRecord = [
      ...(order?.tailBatches || []),
      ...(order?.schemeHistory || []).flatMap((snapshot) => snapshot.batches || []),
    ].find((record) => record?.no === batchNo && record.sharedChainId
      && (!livePlanId || record.sharedChainId.startsWith(`DB-LINK-${livePlanId}-`)));
    if (sharedRecord) return sharedRecord.sharedChainId;
    if (!livePlanId || !row) return "";
    return `DB-LINK-${livePlanId}-${row.id ?? batchNo}`;
  }
  function xinlanChainDisplayId(chain, tasks = A, orders = O) {
    const ids = new Set([...(chain.dyeIds || []), ...(chain.weaveIds || [])]);
    const plans = tasks.filter((task) => ids.has(task.id) && task.backendPlanId && task.backendBatchId)
      .sort((left, right) => Number(right.backendPlanId) - Number(left.backendPlanId));
    const latestPlanId = Number(plans[0]?.backendPlanId || 0);
    const shared = plans.find((task) => Number(task.backendPlanId) === latestPlanId && task.mergeMembers?.length > 1);
    if (shared) return `DB-LINK-${shared.backendPlanId}-${shared.backendBatchId}`;
    const own = plans.find((task) => task.order === chain.order && task.batchNo === chain.batchNo);
    if (own) return `DB-LINK-${own.backendPlanId}-${own.backendBatchId}`;
    const order = orders.find((item) => item.order === chain.order);
    const persisted = order && xinlanBatchLiveChainId(order, chain.batchNo);
    if (persisted) return persisted;
    return /^DB-LINK-\d+-\d+$/.test(chain.id || "") ? chain.id : "待生成";
  }
  function xinlanAllocationChainCell(row, chains = E, tasks = A, orders = O) {
    const chain = chains.find((item) => item.id === row.chainId)
      || chains.find((item) => item.order === row.order && item.batchNo === row.batchNo);
    const current = chain ? xinlanChainDisplayId(chain, tasks, orders) : "";
    const displayId = current && current !== "待生成" ? current : row.chainDisplayId || "待生成";
    return `<div class="yarn-allocation-chain"><b>${F(displayId)}</b><span>${F(row.batchNo || "—")}</span></div>`;
  }
  function xinlanYarnAllocationDisplayRows(rows, chains = E, tasks = A, orders = O) {
    const grouped = new Map();
    rows.forEach((row, index) => {
      const chain = chains.find((item) => item.id === row.chainId);
      const displayId = chain ? xinlanChainDisplayId(chain, tasks, orders) : row.chainDisplayId;
      const taskIds = new Set([...(chain?.dyeIds || []), ...(chain?.weaveIds || [])]);
      const shared = tasks.some((task) => taskIds.has(task.id) && task.mergeMembers?.length > 1
        && `DB-LINK-${task.backendPlanId}-${task.backendBatchId}` === displayId);
      // Group only an actual shared execution task, never similar-looking orders.
      const key = shared ? displayId : `member-${index}`;
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key).push({...row, chainDisplayId:displayId});
    });
    return [...grouped.values()].map((members, index) => {
      const first = members[0], last = members[members.length - 1];
      if (members.length === 1) return {...first, rank:index + 1, schemeIds:[first.schemeId]};
      const sum = (field) => members.reduce((total, item) => total + Number(item[field] || 0), 0);
      const earliest = (field) => members.map((item) => item[field]).filter((value) => value && value !== "—").sort()[0] || "";
      const shortage = sum("shortageKg"), spotShortage = sum("spotShortageKg");
      const worst = [...members].sort((left,right) => Number(right.shortageKg || 0) - Number(left.shortageKg || 0)
        || Number(right.transitRisk || 0) - Number(left.transitRisk || 0))[0];
      return {...first, rank:index + 1,
        batchNo:[...new Set(members.map((item) => item.batchNo))].join("、"),
        order:[...new Set(members.map((item) => item.order))].join("、"),
        schemeIds:[...new Set(members.map((item) => item.schemeId))],
        due:earliest("due"), estimatedUseAt:earliest("estimatedUseAt"),
        demandKg:sum("demandKg"),stockAllocatedKg:sum("stockAllocatedKg"),
        transitAllocatedKg:sum("transitAllocatedKg"),shortageKg:shortage,spotShortageKg:spotShortage,
        stockAfterKg:last.stockAfterKg,
        transitAllocations:members.flatMap((item) => item.transitAllocations || []),
        transitEtaAt:members.map((item) => item.transitEtaAt).filter((value) => value && value !== "—").sort().slice(-1)[0] || "—",
        status:shortage > 0 || members.some((item) => item.transitRisk) ? worst.status
          : spotShortage > 0 ? "采购保障" : members.every((item) => item.formal) ? "已预占" : "现货满足",
        className:shortage > 0 || members.some((item) => item.className === "warn") ? "warn" : "ok",
      };
    });
  }
  function xinlanYarnUseTimeHtml(value) {
    const text = xinlanFormatAuditTimestamp(value || "");
    if (!text || text === "—") return '<span>待排产测算</span>';
    return text.split(/\s+/).map((part) => `<span>${F(part)}</span>`).join("");
  }
  function xinlanMergeMemberText(value, ownBatch = "") {
    const members = Array.isArray(value) ? value : value ? [value] : [];
    const batches = members.flatMap((member) => {
      if (typeof member === "string") return member.match(/PB-[A-Za-z0-9_-]+/g) || [];
      if (!member || typeof member !== "object") return [];
      const batch = String(member.batch || member.batch_no || member.no || "").trim();
      return batch ? [batch] : [];
    });
    return [...new Set([ownBatch, ...batches].map((batch) => String(batch || "").trim()).filter(Boolean))].join("、");
  }
  function xinlanHistoryTailDecision(snapshot, labels) {
    const merged = (snapshot.tailBatches || []).filter((tail) => tail.status === "merged");
    if (merged.length) {
      return "已合缸；" + [...new Set(merged.map((tail) =>
        `合缸总量 ${Number(tail.mergeTotal || tail.qty || 0).toLocaleString()}米，共享链路 ${tail.sharedChainId || tail.chainId || "—"}`,
      ))].join("；");
    }
    return (labels[snapshot.selection] || "无尾量")
      + (snapshot.poolAdded ? `；新增候选池 ${snapshot.poolAdded.toLocaleString()}米` : "");
  }
  function ht(e) {
    const xinlanTailRecordOrder = e;
    const t = e.tailBatches || [];
    if (!t.length)
      return '<div class="empty-record"><b>暂无尾量批次</b><br/>后续确认进入候选池、合缸或独立生产的尾量将在这里长期保留。</div>';
    const a = {
      waiting: "待合缸",
      reserved: "已预占",
      merged: "已合缸",
      independent: "独立生产",
      unplanned: "进入未排数",
      completed: "已完成",
      void: "已作废",
    };
    return `<div class="tail-record-list">${t
      .slice()
      .reverse()
      .map(
        (e) =>
          `<article class="tail-record-card"><div class="tail-record-head"><div><div class="tail-record-title">${xinlanBatchDisplay(e.no, !0)} · ${e.qty.toLocaleString()}米</div><div class="continue-round-note">来源：第 ${e.round} 轮确认方案 · ${e.enteredAt || e.confirmedAt || "—"}</div></div><span class="tail-status ${e.status}">${a[e.status] || e.status}</span></div><div class="tail-record-body"><div class="tail-record-grid"><div class="tail-field"><span>批次属性</span><b>${"unplanned" === e.status ? "未排数量记录" : "正式尾量批次"}</b></div><div class="tail-field"><span>当前归属</span><b>${"unplanned" === e.status ? "无批次号未排" : "waiting" === e.status || "reserved" === e.status ? "合缸候选池" : "merged" === e.status ? "已确认合缸" : "独立排产链路"}</b></div><div class="tail-field"><span>关联对象</span><b>${F(xinlanMergeMemberText(e.mergedWith, e.status === "merged" ? e.no : "") || xinlanBatchLiveChainId(xinlanTailRecordOrder, e.no) || e.chainId || "等待相容订单")}</b></div><div class="tail-field"><span>数量口径</span><b>${"unplanned" === e.status ? "未排数量" : "waiting" === e.status || "reserved" === e.status ? "候选池数量" : "已锁数量"}</b></div></div>${e.mergeTotal ? `<div class="history-event">合缸单 ${e.mergeId || "—"}：本批 ${e.qty.toLocaleString()}米，合缸总量 ${e.mergeTotal.toLocaleString()}米；共享链路 ${F(e.sharedChainId || e.chainId || "—")}；原批次记录持续保留，不并入无批次号未排数。</div>` : ""}</div></article>`,
      )
      .join("")}</div>`;
  }
  function mt(e) {
    const xinlanHistoryOrder = e;
    const t = e.schemeHistory || [];
    if (!t.length)
      return '<div class="empty-record"><b>暂无有效确认方案</b><br/>确认方案并自动生成排产链路后，将按轮次记录完整快照。</div>';
    const a = {
      split: "固定容量拆批",
      merge: "与候选批次合缸",
      independent: "尾量独立生产",
      pool: "尾量进入候选池",
      unplanned: "尾量进入未排数",
    };
    return `<div class="history-list">${t
      .slice()
      .reverse()
      .map(
        (e) =>
          `<article class="history-card"><div class="history-head"><div><div class="history-title">第 ${e.round} 轮 · ${e.id}</div><div class="continue-round-note">${e.confirmedBy} 于 ${e.confirmedAt} 确认</div></div><span class="tail-status ${"有效" === e.status ? "merged" : "void"}">${e.status}</span></div><div class="history-body"><div class="history-metrics"><div class="history-metric"><span>确认前未排</span><b>${e.rawBefore.toLocaleString()}米</b></div><div class="history-metric"><span>本次申请排单</span><b>${e.requestedQty.toLocaleString()}米</b></div><div class="history-metric"><span>本轮实际建链</span><b>${e.lockedQty.toLocaleString()}米</b></div><div class="history-metric"><span>确认后未排</span><b>${e.unplannedAfter.toLocaleString()}米</b></div></div><div class="history-event"><b>尾量处理：</b>${F(xinlanHistoryTailDecision(e, a))}。固定单批容量 ${e.capacity.toLocaleString()}米。</div><div class="history-batches">${e.batches.map((e) => `<div class="history-batch"><span>${xinlanBatchDisplay(e.no || "—", !0)} · ${e.qty.toLocaleString()}米 · ${e.status}</span>${e.chainId ? `<span class="history-chain-ref">${F(xinlanBatchLiveChainId(xinlanHistoryOrder, e.no) || e.chainId)}</span>` : ""}</div>`).join("")}</div>${(e.events || []).map((e) => `<div class="history-event">${F(e.at)}　${F(e.text)}</div>`).join("")}</div></article>`,
      )
      .join("")}</div>`;
  }
  function ie(e) {
    const t = e.orderDetail,
      a = e.techCard,
      s = at(e),
      beamDemand = xinlanBeamDemandFromHistory({ order: e.order, product: e.product, yarnSpec: a.warpYarn, qty: e.qty }),
      i = beamDemand.ready ? Number(beamDemand.qty) : "待测算",
      n = !!a.isFixedProcess,
      d = n ? "固定染色线" : "染色候选资源",
      r = n
        ? `${a.fixedDyeWorkshop} · ${a.fixedDyeLineName} <span class="fixed-line-tag">${a.fixedDyeLineCode}</span>`
        : `${a.candidateDyeLines}<br/><span style="color:#909399;font-size:11px">系统结合产能、同色连续和可用时窗推荐</span>`,
      c = n ? "固定织机组" : "织机候选资源",
      o = n
        ? `${a.fixedLoomWorkshop} · ${a.fixedLoomCode} / ${a.loomType}`
        : `${a.loomType}；候选 ${a.candidateLoomCodes}<br/><span style="color:#909399;font-size:11px">系统先给出推荐，联动排产时确定具体织机与时间窗口</span>`;
    return {
      order: `<section class="review-section order-info-section"><div class="review-section-head"><div class="review-section-title">订单基本信息</div><div class="review-section-tip">数据来源：ERP生产订单</div></div><div class="review-info-grid"><div class="review-info-label">生产订单</div><div class="review-info-value">${e.order}</div><div class="review-info-label">销售订单</div><div class="review-info-value">${e.sales}</div><div class="review-info-label">客户</div><div class="review-info-value">${F(e.customer)}</div><div class="review-info-label">业务员</div><div class="review-info-value">${t.salesperson}</div><div class="review-info-label">产品名称</div><div class="review-info-value">${F(e.product)}</div><div class="review-info-label">产品规格</div><div class="review-info-value">${F(e.spec)}</div><div class="review-info-label">颜色/色号</div><div class="review-info-value">${F(e.displayColor ?? e.color)} / ${F(e.colorNumber || "色号待同步")}</div><div class="review-info-label">无批次号未排</div><div class="review-info-value"><b>${s.toLocaleString()} ${t.unit}</b></div><div class="review-info-label">候选池尾量</div><div class="review-info-value"><b>${it(e).toLocaleString()} ${t.unit}</b></div><div class="review-info-label">客户交期</div><div class="review-info-value"><b>${e.due.replaceAll("-", "/")}</b></div><div class="review-info-label">优先级</div><div class="review-info-value">P${e.priority}</div><div class="review-info-label workshop-label">建议车间</div><div class="review-info-value workshop-value">${F(e.workshopHint)}</div><div class="review-info-label">客户要求</div><div class="review-info-value full">${F(t.customerNote)}</div></div></section><div class="review-rule warn"><b>数量口径：</b>下一轮排单只能使用无批次号未排数量；候选池尾量已有正式批次号，始终独立显示且不能再次参与普通排单。</div>`,
      tech: `<section class="review-section compact-head-section"><div class="review-section-head"><div class="review-section-title">工艺信息</div><div class="review-section-tip">数据来源：技术部绑定工艺</div></div><div class="tech-card-summary"><div class="tech-card-metric"><div class="tech-card-metric-label">工艺卡</div><div class="tech-card-metric-value">${a.cardNo}</div></div><div class="tech-card-metric"><div class="tech-card-metric-label">指定工艺</div><div class="tech-card-metric-value">${a.processCode}<br/><span style="font-size:11px;color:#909399">${a.processName}</span></div></div><div class="tech-card-metric"><div class="tech-card-metric-label">工艺属性</div><div class="tech-card-metric-value"><span class="process-type-tag ${n ? "fixed" : "dynamic"}">${a.processType}</span></div></div><div class="tech-card-metric"><div class="tech-card-metric-label">工艺版本</div><div class="tech-card-metric-value">${a.version}</div></div><div class="tech-card-metric"><div class="tech-card-metric-label">技术负责人</div><div class="tech-card-metric-value">${a.techOwner}</div></div><div class="tech-card-metric"><div class="tech-card-metric-label">绑定时间</div><div class="tech-card-metric-value">${a.bindAt}</div></div></div></section>${vt(0, a)}<section class="review-section compact-head-section"><div class="review-section-head"><div class="review-section-title">完整工艺步骤</div><div class="review-section-tip">技术部指定工艺的执行顺序，固定与否不改变工序要求</div></div><div class="tech-route">${a.routeReady ? a.route.map((e, t) => `${t ? '<span class="tech-route-arrow">→</span>' : ""}<span class="tech-route-node">${e}</span>`).join("") : '<span class="tech-route-node">工艺待录入</span><span style="margin-left:8px;font-size:12px;color:#e6a23c">ERP 未提供该订单的工序明细</span>'}</div></section><section class="review-section compact-head-section"><div class="review-section-head"><div class="review-section-title">关键排产参数</div><div class="review-section-tip">资源匹配与时间测算依据</div></div><div class="review-info-grid"><div class="review-info-label">经纱</div><div class="review-info-value yarn-detail-value">${F(a.warpYarn)}</div><div class="review-info-label">纬纱</div><div class="review-info-value yarn-detail-value">${F(a.weftYarn)}</div><div class="review-info-label">染色方式</div><div class="review-info-value">${a.dyeMode}</div><div class="review-info-label">${d}</div><div class="review-info-value">${r}</div><div class="review-info-label">织轴规格</div><div class="review-info-value">${a.beamSpecText || a.beamType}</div><div class="review-info-label">订单预计织轴</div><div class="review-info-value">${i}轴 / 历史单轴均值${beamDemand.metersPerBeam ? Math.round(beamDemand.metersPerBeam).toLocaleString() + "米" : "待维护"} / ${beamDemand.historyCount}批样本</div><div class="review-info-label">钢筘规格</div><div class="review-info-value">${a.reedSpecText || a.reedSpec}</div><div class="review-info-label">${c}</div><div class="review-info-value">${o}</div><div class="review-info-label">准备时间</div><div class="review-info-value full">${a.prepTime}</div></div></section><div class="review-rule"><b>技术部说明：</b>${F(a.notes)}</div>`,
      batch: ot(e),
      tails: ht(e),
      history: mt(e),
    };
  }
  function bt() {
    const t = e("pendingInlineDetail"),
      a = e("pendingDetailFoot"),
      s = e("pendingDetailTitlebar"),
      i = e("pendingDetailTabsbar");
    if (!(t && a && s && i)) return;
    const n = O.find((e) => e.id === l && "archived" !== e.status);
    if (!n)
      return (
        (s.innerHTML = ""),
        (i.innerHTML = ""),
        i.removeAttribute("data-order-id"),
        s.classList.remove("show"),
        i.classList.remove("show"),
        (t.innerHTML =
          '<div class="pending-inline-empty"><div><b>请选择一条生产订单</b>左侧选择订单后，这里显示订单明细、技术工艺卡、拆合缸建议。</div></div>'),
        void (a.innerHTML = "")
      );
    if (n.backendDetailLoaded === false) {
      s.innerHTML = ""; i.innerHTML = ""; a.innerHTML = "";
      t.innerHTML = '<div class="pending-inline-empty" aria-busy="true">正在读取订单详情…</div>';
      void xinlanEnsureOrderDetail(n).then(() => { if (l === n.id) bt(); }).catch((error) => {
        if (l !== n.id) return;
        t.innerHTML = '<div class="pending-inline-empty">订单详情读取失败，请重试。<button type="button" class="btn">重试</button></div>';
        t.querySelector("button").addEventListener("click", () => bt());
        console.warn("订单详情读取失败", error);
      });
      return;
    }
    if (xinlanAllActiveBatchesLocked(n)) n.batchConfirmed = true;
    const d = u[n.id] || "order",
      r = n.techCard,
      c = ie(n),
      o =
        null == n.batchDecision.selectedCandidate
          ? null
          : n.batchDecision.candidates[n.batchDecision.selectedCandidate],
      p = n.batchDecision.scheduleQty <= 0,
      v =
        n.batchDecision.batches.some((e) => "tail" === e.kind) &&
        !n.batchDecision.selectedOption,
      h = "merge" === n.batchDecision.selectedOption && !o,
      m = "merge" === n.batchDecision.selectedOption && !!o?.overCapacity,
      b =
        "merge" === n.batchDecision.selectedOption &&
        !!n.batchDecision.recommendationStale,
      $ =
        "merge" === n.batchDecision.selectedOption &&
        o &&
        (!1 === o.confirmed || o.sources?.some((e) => !e.confirmed)),
      f = "merge" === n.batchDecision.selectedOption && !!o?.preconfirmed,
      g = He(n),
      y = We(n),
      k = De(o),
      w = g.length > 0 && "merge" === n.batchDecision.selectedOption && k === y,
      C = g.length > 0 && !w,
      S = !!n.relatedPreconfirm,
      x = p || v || h || m || b || $,
      confirmDisabledReason = p
        ? "无可确认数量"
        : v
          ? "请选择尾量处理方式"
          : h
            ? "请选择合缸候选方案"
            : m
              ? "超出容量，无法确认"
              : b
                ? "请先重新计算方案"
                : "当前不能确认",
      confirmActionText = x ? confirmDisabledReason : "确认方案并生成排产链路",
      confirmDisabledAttr = x ? `disabled title="${confirmDisabledReason}"` : "";
    (s.classList.add("show"),
      (s.innerHTML = `<div class="order-review-id"><div class="order-review-no">${n.order} · ${F(n.product)}</div><div class="order-review-sub">销售订单 ${n.sales}｜已锁 ${nt(n).toLocaleString()}米｜未排 ${at(n).toLocaleString()}米｜候选尾量 ${it(n).toLocaleString()}米</div></div><div class="order-review-badges"><span class="review-badge ${r.isFixedProcess ? "fixed-process" : "dynamic-process"}">${r.processType}</span><span class="review-badge ${n.batchConfirmed || n.splitMergeConfirmed ? "batch-ok" : "batch"}">${n.batchConfirmed ? (n.unplannedQty > 0 ? "本轮已确认·可继续排单" : it(n) > 0 ? "尾量待合缸" : "方案已确认·待联动排产") : n.splitMergeConfirmed ? "拆合缸已确认·待联动排产" : "拆合缸待确认"}</span></div>`),
      i.classList.add("show"),
      (i.dataset.orderId = n.id),
      (i.innerHTML = `<button class="order-review-tab active" data-inline-review-tab="order">订单明细</button><button class="order-review-tab" data-inline-review-tab="tech">技术工艺卡</button><button class="order-review-tab" data-inline-review-tab="batch">拆合缸方案</button><button class="order-review-tab" data-inline-review-tab="tails">尾量批次 (${(n.tailBatches || []).length})</button><button class="order-review-tab" data-inline-review-tab="history">订单链路历史 (${(n.schemeHistory || []).length})</button>`),
      (t.innerHTML = `<div class="pending-inline-content"><div class="order-review-pane active" data-inline-review-pane="order">${c.order}</div><div class="order-review-pane" data-inline-review-pane="tech">${c.tech}</div><div class="order-review-pane" data-inline-review-pane="batch">${c.batch}</div><div class="order-review-pane" data-inline-review-pane="tails">${c.tails}</div><div class="order-review-pane" data-inline-review-pane="history">${c.history}</div></div>`));
    const L = t.querySelector('[data-inline-review-pane="order"]');
    if (L) {
      const e = [...L.querySelectorAll("div")]
        .filter((e) => {
          const t = e.textContent || "";
          return (
            t.includes("订单总量") &&
            t.includes("累计已锁") &&
            t.includes("无批次号未排") &&
            t.includes("候选尾量")
          );
        })
        .sort(
          (e, t) =>
            e.querySelectorAll("*").length - t.querySelectorAll("*").length,
        )[0];
      e && e.remove();
    }
    (i
      .querySelectorAll("[data-inline-review-tab]")
      .forEach((e) =>
        e.classList.toggle("active", e.dataset.inlineReviewTab === d),
      ),
      t
        .querySelectorAll("[data-inline-review-pane]")
        .forEach((e) =>
          e.classList.toggle("active", e.dataset.inlineReviewPane === d),
        ));
    const q = t.querySelector(
      '[data-inline-review-pane="batch"] .batch-summary-item:nth-child(2) .batch-summary-value',
    );
    if (q)
      if ((q.classList.add("batch-capacity-editor"), n.batchConfirmed))
        q.innerHTML = `<span class="batch-capacity-display">${n.batchDecision.scheduleQty.toLocaleString()} 米</span>`;
      else {
        q.innerHTML = `<span class="batch-capacity-display">${n.batchDecision.scheduleQty.toLocaleString()} 米</span><button class="batch-capacity-edit-btn" type="button" title="修改本次排单数量" aria-label="修改本次排单数量"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 16.5V20h3.5L18.2 9.3l-3.5-3.5L4 16.5Z"></path><path d="m13.6 6.9 3.5 3.5"></path><path d="M3 22h18"></path></svg></button>`;
        q.querySelector(".batch-capacity-edit-btn").onclick = () => {
          const e = n.batchDecision.scheduleQty;
          q.innerHTML = `<input class="batch-capacity-input" type="number" min="1" max="${n.qty}" step="100" value="${e}" aria-label="本次排单数量"/><span class="batch-capacity-unit">米</span>`;
          const t = q.querySelector(".batch-capacity-input");
          let a = !1,
            s = !1;
          (t.addEventListener("keydown", (e) => {
            ("Enter" === e.key && t.blur(),
              "Escape" === e.key && ((a = !0), bt()));
          }),
            t.addEventListener("blur", () => {
              if (a || s) return;
              s = !0;
              const i = Math.round(Number(t.value));
              const maxScheduleQty = Math.max(
                0,
                Number(n.unplannedQty) || 0,
                Number(n.databasePendingQty) || 0,
              );
              if (!Number.isFinite(i) || i < 1 || i > maxScheduleQty)
                return (
                  he(
                    `本次排单数量请输入 1—${maxScheduleQty.toLocaleString()} 米`,
                    "error",
                  ),
                  void bt()
                );
              i !== e
                ? rt(n, i) &&
                  (pt(),
                  he(
                    `本次排单数量已改为 ${i.toLocaleString()} 米，生产批次已重新计算`,
                    "success",
                  ))
                : bt();
            }),
            t.focus(),
            t.select());
        };
      }
    const M = t.querySelector(
      '[data-inline-review-pane="batch"] .batch-summary-item:nth-child(3) .batch-summary-value',
    );
    if (M)
      if ((M.classList.add("batch-capacity-editor"), n.batchConfirmed))
        M.innerHTML = `<span class="batch-capacity-display">${n.batchDecision.capacity.toLocaleString()} 米</span>`;
      else {
        M.innerHTML = `<span class="batch-capacity-display">${n.batchDecision.capacity.toLocaleString()} 米</span><button class="batch-capacity-edit-btn" type="button" title="修改单批参考容量" aria-label="修改单批参考容量"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 16.5V20h3.5L18.2 9.3l-3.5-3.5L4 16.5Z"></path><path d="m13.6 6.9 3.5 3.5"></path><path d="M3 22h18"></path></svg></button>`;
        M.querySelector(".batch-capacity-edit-btn").onclick = () => {
          const e = n.batchDecision.capacity;
          M.innerHTML = `<input class="batch-capacity-input" type="number" min="1" max="50000" step="100" value="${e}" aria-label="单批参考容量"/><span class="batch-capacity-unit">米</span>`;
          const t = M.querySelector(".batch-capacity-input");
          let a = !1,
            s = !1;
          (t.addEventListener("keydown", (e) => {
            ("Enter" === e.key && t.blur(),
              "Escape" === e.key && ((a = !0), bt()));
          }),
            t.addEventListener("blur", () => {
              if (a || s) return;
              s = !0;
              const i = Math.round(Number(t.value));
              if (!Number.isFinite(i) || i < 1 || i > 5e4)
                return (
                  he("单批参考容量请输入 1—50,000 米", "error"),
                  void bt()
                );
              i !== e
                ? (function (e, t) {
                    if (e.batchConfirmed) return !1;
                    if (e.relatedPreconfirm)
                      return (
                        he(
                          "该来源方案已被其他合缸方案预确认，请先在关联方案中撤销预确认",
                          "error",
                        ),
                        !1
                      );
                    if (He(e).length)
                      return (
                        he(
                          "当前存在已建预方案；修改容量前请先明确撤销预方案",
                          "error",
                        ),
                        !1
                      );
                    const a = Math.round(Number(t));
                    return !(
                      !Number.isFinite(a) ||
                      a < 1 ||
                      a > 5e4 ||
                      ((e.batchCapacityOverride = a),
                      xinlanBatchCapacityDrafts.set(String(e.order || ""), a),
                      (e.batchConfirmed = !1),
                      (e.tailConfirmed = !1),
                      (e.batchConfirmedBy = ""),
                      (e.batchConfirmedAt = ""),
                      (e.lastBatchDeleteUndo = null),
                      (e.batchDecision = tt(e, O.indexOf(e))),
                      0)
                    );
                  })(n, i) &&
                  (pt(),
                  he(
                    // 超过系统设置的染缸最大批量只提示、不阻断：染缸能不能一次染这么多
                    // 由计划员判断，但他必须在改大前看到这条口径。
                    i > xinlanBatchMaxQty()
                      ? `单批参考容量已改为 ${i.toLocaleString()} 米，已超过系统设置的染缸最大批量 ${xinlanBatchMaxQty().toLocaleString()} 米，请确认染缸能一次生产该数量；生产批次已按新容量重新计算`
                      : `单批参考容量已改为 ${i.toLocaleString()} 米，生产批次已重新计算`,
                    i > xinlanBatchMaxQty() ? "error" : "success",
                  ),
                  void xinlanRecalculateMergeProposals(n))
                : bt();
            }),
            t.focus(),
            t.select());
        };
      }
    const D = p
      ? '<div class="pending-confirm-note"><span class="review-badge batch">待排单</span><span>当前没有可确认的本轮排单数量。</span></div>'
      : v
        ? '<div class="pending-confirm-note"><span class="review-badge batch">待选择</span><span>原选择已失效，请按最新结果重新选择尾量处理方式。</span></div>'
        : b
          ? `<div class="pending-confirm-note"><span class="review-badge batch">推荐条件已变化</span><span>当前V${n.batchDecision.candidateVersion}保持原方案字母与顺序；重新计算后，新版本的系统推荐仍为方案A。</span></div>`
          : m
            ? `<div class="pending-confirm-note"><span class="review-badge batch">超上限备选</span><span>合缸后为 ${(n.batchDecision.tailQty + (o?.qty || 0)).toLocaleString()} 米，超过固定容量 ${n.batchDecision.capacity.toLocaleString()} 米，不能确认。</span></div>`
            : C
              ? '<div class="pending-confirm-note"><span class="review-badge batch">预方案未采用</span><span>原关联预方案仍然保留；当前选择不会自动撤销，最终确认时需明确撤销。</span></div>'
              : $
                ? '<div class="pending-confirm-note"><span class="review-badge batch">预选方案</span><span>候选来源尚未全部确认，当前不能确认和建链。</span></div>'
                : f
                  ? '<div class="pending-confirm-note"><span class="review-badge ok">关联预确认</span><span>来源拟尾量已为本方案预占；最终确认前可随时撤销，当前尚未生成来源链路。</span></div>'
                  : '<div class="pending-confirm-note"><span class="review-badge batch">确认即建链</span><span>确认后直接生成染色任务、织轴需求单和织造任务，并写入订单链路历史。</span></div>';
    if (S) {
      const e = O.find((e) => e.id === n.relatedPreconfirm.ownerOrderId),
        t = n.batchDecision.linkedPreconfirmSelection,
        s =
          "counterpart" === t?.mode
            ? `系统已自动选中与 ${e?.order || "来源订单"} 对应的方案 ${t.displayCode || ""}，仅同步选择结果，不新增反向预占。`
            : `${t?.reason || "未找到可用对应方案，系统已自动选择进入合缸候选池。"}`;
      a.innerHTML = `<div class="pending-confirm-note"><span class="review-badge batch">关联预确认占用</span><span>本方案拟尾量已由 ${e?.order || "其他订单"} 的合缸方案预确认。${s} 撤销来源预确认后，本订单恢复原选择。</span></div><button class="btn primary" type="button" disabled>${"counterpart" === t?.mode ? "对应方案已选中" : "已回退候选池"}</button>`;
    } else if (n.batchConfirmed || n.splitMergeConfirmed) {
      const e = n.unplannedQty > 0,
        t = it(n) > 0;
      a.innerHTML = `<div class="pending-confirm-note"><span class="review-badge ok">第 ${n.schemeHistory.length} 轮已确认</span><span>有效方案已写入订单链路历史。${e ? `还有 ${n.unplannedQty.toLocaleString()} 米无批次号未排，可创建下一轮方案。` : t ? "当前仅剩候选尾量待后续合缸。" : "订单数量已全部形成有效链路。"}</span></div><button class="btn" id="pendingHistoryBtn" type="button">查看链路历史</button>${e ? '<button class="btn primary" id="pendingContinueBtn" type="button">继续排单</button>' : `<button class="btn primary" type="button" disabled>${t ? "尾量待合缸" : "订单已全部建链"}</button>`}`;
    } else
      a.innerHTML = b
        ? `${D}<button class="btn" id="pendingDeferBtn" type="button">暂不处理</button><button class="btn primary" id="pendingRecalculateCandidatesBtn" type="button">重新计算方案</button>`
        : m
          ? `${D}<button class="btn" id="pendingDeferBtn" type="button">暂不处理</button><button class="btn primary" type="button" disabled>超出容量，无法确认</button>`
          : C
            ? `${D}<button class="btn" id="pendingReleasePreconfirmBtn" type="button">撤销原预方案</button>${$ ? '<button class="btn primary" id="pendingRelatedConfirmBtn" type="button">处理并预确认当前方案</button>' : `<button class="btn primary" id="pendingBatchConfirmBtn" type="button" ${confirmDisabledAttr}>${confirmActionText}</button>`}`
            : $
              ? `${D}<button class="btn" id="pendingDeferBtn" type="button">暂不处理</button><button class="btn primary" id="pendingRelatedConfirmBtn" type="button">去预确认关联方案</button>`
              : f
                ? `${D}<button class="btn" id="pendingReleasePreconfirmBtn" type="button">撤销关联预确认</button><button class="btn primary" id="pendingBatchConfirmBtn" type="button" ${confirmDisabledAttr}>${confirmActionText}</button>`
                : `${D}<button class="btn" id="pendingDeferBtn" type="button">暂不处理</button><button class="btn primary" id="pendingBatchConfirmBtn" type="button" ${confirmDisabledAttr}>${confirmActionText}</button>`;
    (i.querySelectorAll("[data-inline-review-tab]").forEach((e) =>
      e.addEventListener("click", () => {
        ((u[n.id] = e.dataset.inlineReviewTab),
          i
            .querySelectorAll("[data-inline-review-tab]")
            .forEach((t) => t.classList.toggle("active", t === e)),
          t
            .querySelectorAll("[data-inline-review-pane]")
            .forEach((t) =>
              t.classList.toggle(
                "active",
                t.dataset.inlineReviewPane === e.dataset.inlineReviewTab,
              ),
            ));
      }),
    ),
      t.querySelectorAll('input[name="batchOption"]').forEach((t) =>
        t.addEventListener("change", () => {
          if (n.relatedPreconfirm)
            return (
              he("该来源方案处于关联预确认占用中，不能修改", "error"),
              void bt()
            );
          const a = () => {
            ((n.lastBatchDeleteUndo = null),
              (n.batchDecision.selectedOption = t.value),
              (n.batchDecision.selectionSource = "manual"),
              ("independent" !== t.value &&
                "pool" !== t.value &&
                "unplanned" !== t.value) ||
                (n.batchDecision.selectedCandidate = null),
              bt());
          };
          if ("unplanned" === t.value) {
            const t = n.batchDecision.batches.find((e) => "tail" === e.kind),
              s = t?.qty || 0,
              i = Math.max(0, n.batchDecision.scheduleQty - s),
              d = Math.max(0, n.batchDecision.rawBefore - i);
            return (
              bt(),
              Je(
                "确认将尾量转入未排数",
                `<div class="modal-tip">“进入未排数”是人工暂缓生产操作，系统不会主动推荐。确认后将撤销拟批次号 ${t?.no || "—"}，本轮不为该尾量生成生产任务。</div><div class="review-info-grid" style="margin-top:12px"><div class="review-info-label">转回未排</div><div class="review-info-value"><b>${s.toLocaleString()} 米</b></div><div class="review-info-label">本轮实际建链</div><div class="review-info-value"><b>${i.toLocaleString()} 米</b></div><div class="review-info-label">确认后未排</div><div class="review-info-value full"><b>${d.toLocaleString()} 米</b></div></div>`,
                () => (a(), !0),
                "确认进入未排数",
              ),
              void (e("modalCancel").textContent = "返回方案")
            );
          }
          a();
        }),
      ),
      t.querySelectorAll('input[name="mergeCandidate"]').forEach((e) =>
        e.addEventListener("change", () => {
          if (n.relatedPreconfirm)
            return (
              he("该来源方案处于关联预确认占用中，不能修改", "error"),
              void bt()
            );
          ((n.lastBatchDeleteUndo = null),
            (n.batchDecision.selectedCandidate = Number(e.value)),
            (n.batchDecision.selectedOption = "merge"),
            (n.batchDecision.selectionSource = "manual"),
            bt());
        }),
      ),
      t.querySelectorAll(".merge-plan-head").forEach((e) =>
        e.addEventListener("click", (t) => {
          if (t.target.closest("input,label,button,a")) return;
          const a = e.querySelector('input[name="mergeCandidate"]');
          !a || a.disabled || a.checked || a.click();
        }),
      ),
      t
        .querySelector("[data-toggle-more-candidates]")
        ?.addEventListener("click", () => {
          ((n.batchDecision.moreCandidatesExpanded =
            !n.batchDecision.moreCandidatesExpanded),
            bt());
        }),
      t
        .querySelector("[data-recalculate-candidates]")
        ?.addEventListener("click", async () => {
          await ct(n);
        }),
      t
        .querySelector("[data-generate-split-proposal]")
        ?.addEventListener("click", async () => {
          try {
            const mergeCapacity = xinlanMergeCapacity(n);
            await window.XinlanBackend?.productionBatches?.generateSplitMergeProposals(
              n.order,
              mergeCapacity > 0 ? mergeCapacity : undefined,
            );
            await xinlanReloadProductionOrdersKeepSelection(n.order);
            he("拆合缸建议已生成，请重新打开订单查看", "success");
          } catch (error) {
            he(error instanceof Error ? error.message : "拆合缸建议生成失败", "error");
          }
        }),
      t.querySelectorAll("[data-remove-batch-index]").forEach((e) =>
        e.addEventListener("click", () =>
          (function (e, t) {
            if (!e || e.batchConfirmed)
              return (he("已确认方案不能删除建议批次", "error"), !1);
            const a = e.batchDecision,
              s = a?.batches?.[t];
            if (!s) return !1;
            if (a.batches.filter((e) => "unplanned" !== e.kind).length <= 1)
              return (
                he(
                  "最后一个建议批次不能删除；如本轮全部不排，请暂不处理",
                  "error",
                ),
                !1
              );
            const i = a.scheduleQty,
              n = s.qty,
              d = i - n;
            return d < 1
              ? (he("本次排单数量不能小于1米", "error"), !1)
              : !!rt(e, d) &&
                  ((e.lastBatchDeleteUndo = {
                    round: e.batchDecision.round,
                    previousQty: i,
                    removedQty: n,
                  }),
                  pt(),
                  he(
                    `已将 ${n.toLocaleString()} 米移出本次排单，可在标题栏撤销`,
                    "success",
                  ),
                  !0);
          })(n, Number(e.dataset.removeBatchIndex)),
        ),
      ),
      t
        .querySelector("[data-undo-batch-delete]")
        ?.addEventListener("click", () =>
          (function (e) {
            const t = e?.lastBatchDeleteUndo;
            if (!t || e.batchConfirmed || t.round !== e.batchDecision.round)
              return !1;
            const a = t.previousQty;
            return (
              !!rt(e, a) &&
              (pt(),
              he(
                `已撤销删除，本次排单数量恢复为 ${a.toLocaleString()} 米`,
                "success",
              ),
              !0)
            );
          })(n),
        ),
      t
        .querySelector("[data-release-related-preconfirm]")
        ?.addEventListener("click", () => {
          (Re(n, !0),
            pt(),
            e("pendingDetailTabsbar")
              ?.querySelector('[data-inline-review-tab="batch"]')
              ?.click());
        }),
      t
        .querySelector("[data-restore-initial-batch]")
        ?.addEventListener("click", () =>
          (function (e) {
            const t = e?.initialBatchDraft;
            return !(
              !t ||
              e.batchConfirmed ||
              t.round !== e.batchDecision.round ||
              (e.relatedPreconfirm
                ? (he(
                    "该来源方案已被其他合缸方案预确认，不能恢复初始方案",
                    "error",
                  ),
                  1)
                : He(e).length
                  ? (he(
                      "当前存在已建预方案；恢复初始方案前请先明确撤销预方案",
                      "error",
                    ),
                    1)
                  : ((e.scheduleQtyOverride = t.scheduleQty),
                    (e.batchCapacityOverride = t.capacity),
                    xinlanBatchCapacityDrafts.set(String(e.order || ""), Number(t.capacity) || 0),
                    (e.lastBatchDeleteUndo = null),
                    (e.batchConfirmed = !1),
                    (e.tailConfirmed = !1),
                    (e.batchConfirmedBy = ""),
                    (e.batchConfirmedAt = ""),
                    (e.batchDecision = tt(e, O.indexOf(e))),
                    pt(),
                    he(
                      "已恢复进入本轮时的初始方案，并按当前候选池重新计算",
                      "success",
                    ),
                    0))
            );
          })(n),
        ),
      e("pendingDeferBtn") &&
        (e("pendingDeferBtn").onclick = () =>
          he(`${n.order} 已保留在待处理列表`)),
      e("pendingHistoryBtn") &&
        (e("pendingHistoryBtn").onclick = () =>
          i.querySelector('[data-inline-review-tab="history"]')?.click()),
      e("pendingContinueBtn") &&
        (e("pendingContinueBtn").onclick = () =>
          (function (e) {
            return !(
              !e ||
              e.unplannedQty <= 0 ||
              ((e.batchConfirmed = !1),
              // 继续排单开启新一轮方案编辑。保留 schemeHistory 供历史页展示，
              // 但必须清除当前轮的确认态，否则详情区仍走“已确认”分支，
              // 按钮不会切回“确认方案并生成排产链路”。
              (e.splitMergeConfirmed = !1),
              (e.tailConfirmed = !1),
              (e.batchConfirmedBy = ""),
              (e.batchConfirmedAt = ""),
              (e.scheduleQtyOverride = null),
              (e.batchCapacityOverride = null),
              xinlanBatchCapacityDrafts.delete(String(e.order || "")),
              (e.qty = e.unplannedQty),
              (e.batchDecision = tt(e, O.indexOf(e))),
              dt(e),
              // pt() 只重绘左侧订单列表；详情区必须显式重绘，
              // 否则用户看不到新一轮批次、尾量选项和确认按钮。
              bt(),
              pt(),
              he(
                `${e.order} 已进入第 ${e.batchDecision.round} 轮排单，本轮最多可排 ${e.unplannedQty.toLocaleString()} 米`,
                "success",
              ),
              0)
            );
          })(n)),
      e("pendingRelatedConfirmBtn") &&
        (e("pendingRelatedConfirmBtn").onclick = () =>
          (function (t, a) {
            const s = He(t),
              i = We(t),
              n = De(a);
            if (s.length && i !== n)
              return (
                Je(
                  "需要先撤销原预方案",
                  `<div class="modal-tip">当前已存在预确认方案：${F(s.map((e) => `${e.order} / ${xinlanBatchDisplay(e.relatedPreconfirm.batch, !1)} · ${e.relatedPreconfirm.qty.toLocaleString()}米`).join("、"))}。切换选择不会自动撤销该预方案；如需预确认当前方案，请先明确撤销原预方案。</div>`,
                  () => (
                    Re(t, !1),
                    pt(),
                    Ie(t, a),
                    he("原预方案已撤销，请继续预确认当前方案", "success"),
                    !0
                  ),
                  "撤销原预方案并继续",
                ),
                (e("modalCancel").textContent = "返回调整"),
                !1
              );
            return (Ie(t, a), !0);
          })(n, o)),
      e("pendingRecalculateCandidatesBtn") &&
        (e("pendingRecalculateCandidatesBtn").onclick = async () => {
          await ct(n);
        }),
      e("pendingReleasePreconfirmBtn") &&
        (e("pendingReleasePreconfirmBtn").onclick = () => {
          (Re(n, !0),
            pt(),
            e("pendingDetailTabsbar")
              ?.querySelector('[data-inline-review-tab="batch"]')
              ?.click());
        }),
      e("pendingBatchConfirmBtn") &&
        (e("pendingBatchConfirmBtn").onclick = async () => {
          const confirmButton = e("pendingBatchConfirmBtn");
          if (confirmButton?.disabled) return;
          if (confirmButton) confirmButton.disabled = true;
          const selectedOrderNo = n.order;
          try {
            if (n.batchDecision?.databaseBacked) {
              // 当前订单对象已经来自后端上下文；直接使用已加载的批次快照，
              // 避免确认前为了提示信息再发起一次完整上下文查询。
              const batchBefore = Array.isArray(n.dbBatches)
                ? n.dbBatches
                    .filter((row) => String(row?.status || "").toUpperCase() !== "CANCELLED")
                    .map((row) => ({ ...row }))
                : null;
              const confirmationResult =
                await window.XinlanBackend?.productionBatches?.confirmAndGenerateScheduleChain(
                  n.order,
                  `生产订单 ${n.order} 排产链路`,
                  "生产批次确认页确认方案并生成排产链路",
                  // 前端“按当前批次生产”仅表示无尾量，后端统一接收 none，
                  // 避免未定义的 split 被当成尾量处置选项。
                  n.batchDecision?.selectedOption === "split"
                    ? "none"
                    : n.batchDecision?.selectedOption || null,
                  Number(n.batchDecision?.capacity || 0) || undefined,
                  // 数据库订单的“本次排单数量”必须以服务端刚读取的
                  // SCHEDULED/COMPLETED 批次为准。页面上的 scheduleQty
                  // 可能来自上一轮缓存；第二轮继续排单时把它回传，会与
                  // 后端实时 open_quantity 不一致而被接口拒绝。
                  n.batchDecision?.databaseBacked
                    ? undefined
                    : Number(n.batchDecision?.scheduleQty || 0) || undefined,
                );
              // 数据库批次不在浏览器内伪造确认结果，确认与建链成功后重新读取后端最新状态。
              await xinlanReloadProductionOrdersKeepSelection(selectedOrderNo);
              // reload 会更新订单数组和总览，但不会替换当前详情 DOM；
              // 立即按最新后端状态重绘，确保首轮确认后按钮和提示同步切换。
              bt();
              // 总览刷新不应阻塞当前订单恢复；后台完成后会更新总览计数和任务。
              void Promise.resolve(window.XinlanScheduleApi?.sync?.(true)).catch((error) => {
                console.warn("联动排产总览刷新失败", error);
              });
              he("方案已确认并生成排产链路，请在联动排产总览中执行排产", "success");
              const refreshedOrder = O.find((order) => order.order === selectedOrderNo);
              const returnedBatches = confirmationResult?.context?.batches;
              const batchAfter = Array.isArray(refreshedOrder?.dbBatches)
                ? refreshedOrder.dbBatches
                    .filter((row) => String(row?.status || "").toUpperCase() !== "CANCELLED")
                : Array.isArray(returnedBatches)
                  ? returnedBatches.filter(
                      (row) => String(row?.status || "").toUpperCase() !== "CANCELLED",
                    )
                  : null;
              const splitNotice = xinlanSplitMergeNotice(batchBefore, batchAfter);
              if (splitNotice) he(splitNotice, "warn");
              return;
            }
            Ze(n);
          } catch (error) {
            he(error instanceof Error ? error.message : "生产批次确认失败", "error");
            // 确认事务失败会回滚数据库；重新读取上下文后不能把用户本轮
            // 手工选择的尾量去向丢掉并回退到系统推荐（例如 pool 被改回
            // independent）。保留本轮选择，待用户修复问题后继续确认。
            const failedTailOption = n.batchDecision?.selectionSource === "manual"
              ? n.batchDecision.selectedOption
              : null;
            // 后端可能在确认事务中发现真实缺料。重新读取上下文，
            // 让按钮切换为与当前数据库状态一致的禁用提示，避免
            // 在旧按钮上继续重复点击。
            if (n.batchDecision?.databaseBacked) {
              await xinlanReloadProductionOrdersKeepSelection(selectedOrderNo).catch((reloadError) => {
                console.warn("确认失败后的生产订单状态刷新失败", reloadError);
              });
            }
            if (failedTailOption && ["merge", "independent", "pool", "unplanned"].includes(failedTailOption)) {
              const refreshed = O.find((order) => order.order === selectedOrderNo);
              if (refreshed?.batchDecision && !refreshed.batchDecision.confirmed) {
                refreshed.batchDecision.selectedOption = failedTailOption;
                refreshed.batchDecision.selectionSource = "manual";
                bt();
              }
            }
          } finally {
            if (confirmButton) confirmButton.disabled = false;
          }
        }));
  }
  // 后端确认拆合缸会按固定单批容量重排批次并作废多余批次，页面必须如实提示，
  // 否则用户看到的是"勾选两条链路后排产只剩一条"且没有任何说明。
  function xinlanSplitMergeNotice(before, after) {
    if (!Array.isArray(before) || !Array.isArray(after) || !before.length || !after.length) return "";
    if (before.length === after.length) return "";
    const kept = after
      .map((row) => `${row.batch_no}｜${Number(row.quantity || 0).toLocaleString()}米`)
      .join("、");
    return `订单 ${after[0]?.production_order_no || ""}本轮按固定单批容量重新拆分：${before.length} 个批次调整为 ${after.length} 个批次（${kept}），未保留的批次已作废，链路数量随之变化`;
  }
  function $t(e) {
    const t = e.map((e) => O.find((t) => t.id === e)).filter(Boolean);
    if (!t.length) return (he("请选择待确认生产订单", "error"), !1);
    if (t.filter((e) => !e.batchConfirmed).length)
      return (he("批次方案尚未确认", "error"), !1);
    let a = 0,
      s = 0,
      i = 0;
    (t.forEach((e) => {
      const t = e.batchDecision,
        n = t.batches.find((e) => "tail" === e.kind),
        d = "pool" === t.selectedOption,
        r = "unplanned" === t.selectedOption,
        c = t.batches.filter((e) => !("tail" === e.kind && (d || r))),
        o = c.reduce((e, t) => e + t.qty, 0),
        l = t.rawBefore,
        u = r ? l - o : l - t.scheduleQty,
        p = it(e) + (d && n ? n.qty : 0),
        v = nt(e) + o;
      if (u < 0 || v + u + p !== e.productionOrderQty)
        return (
          (e.batchConfirmed = !1),
          void he(`${e.order} 数量守恒校验失败，方案未确认`, "error")
        );
      const h = [];
      if (
        (c.forEach((s, i) => {
          const n = E.length + 1,
            d = `LNK-${xinlanLocalDateCode()}-${String(n).padStart(2, "0")}`,
            r = `ZXQ-${xinlanLocalDateCode()}-${String(n).padStart(3, "0")}`,
            c = `PC${xinlanLocalDateCode()}-${String(A.length + 1).padStart(2, "0")}`,
            o = `PC${xinlanLocalDateCode()}-${String(A.length + 2).padStart(2, "0")}`,
            l = H(W(j(e.due), -7 - i)),
            u = H(W(j(l), -4)),
            p = !!e.techCard.isFixedProcess,
            v = e.workshopHint.includes("织造二") ? "织造二车间" : "织造一车间",
            m =
              "束染" === e.route[0]
                ? "束染车间"
                : e.workshopHint.includes("片染二")
                  ? "片染二车间"
                  : "片染一车间",
            b = p ? e.techCard.fixedLoomWorkshop : v,
            f = p ? e.techCard.fixedDyeWorkshop : m,
            // 非固定工艺不再兜底成演示机台号：真实设备台账是数字编码，写死的 W1-08/SD-02 既选不出机台又会被当成推荐资源。
            g = p ? e.techCard.fixedLoomCode : "",
            y = p ? e.techCard.fixedDyeLineCode : "",
            w = t.candidates[t.selectedCandidate ?? 0],
            isMerged = "tail" === s.kind && "merge" === t.selectedOption,
            executionQty = isMerged ? s.qty + (Number(w?.qty) || 0) : s.qty,
            beamDemand = xinlanBeamDemandFromHistory({ order: e.order, product: e.product, yarnSpec: e.techCard?.warpYarn, spec: e.spec, qty: executionQty }),
            k = beamDemand.ready ? Number(beamDemand.qty) : 0,
            mergeId = isMerged
              ? `HG-${xinlanLocalDateCode()}-${String(E.length + 1).padStart(3, "0")}`
              : "",
            mergeMembers = isMerged
              ? [
                  { order: e.order, batch: s.no, qty: s.qty, role: "本订单" },
                  ...(w?.sources || [w])
                    .filter(Boolean)
                    .map((row) => ({
                      order: row.order || w?.order || "候选订单",
                      batch: row.batch || w?.batch || "候选批次",
                      qty: Number(row.qty ?? w?.qty) || 0,
                      role: "合缸订单",
                    })),
                ]
              : [{ order: e.order, batch: s.no, qty: s.qty, role: "本订单" }],
            C = isMerged
                ? `；与 ${w?.order || "候选订单"}/${w?.batch || "候选批次"} 合缸，执行总量${executionQty.toLocaleString()}米，计划员已确认`
                : "tail" === s.kind
                  ? "；尾量独立生产"
                  : "",
            S = p
              ? `依据工艺 ${e.techCard.processCode}（固定工艺）生成任务骨架；固定织机为 ${e.techCard.fixedLoomCode}。`
              : `依据工艺 ${e.techCard.processCode}（非固定工艺）生成任务骨架；织机待联动排产按设备台账确定。`,
            x = p
              ? `由已确认批次倒推生成任务骨架${C}；固定染色线 ${e.techCard.fixedDyeLineCode}。`
              : `由已确认批次倒推生成任务骨架${C}；产线待联动排产按设备台账确定。`;
          (A.push({
            id: c,
            order: e.order,
            sales: e.sales,
            customer: e.customer,
            product: e.product,
            color: e.color,
            qty: executionQty,
            orderContributionQty: s.qty,
            executionQty,
            mergeId,
            mergeMembers,
            due: e.due,
            workshop: b,
            machine: p ? g : "",
            start: "",
            suggestedMachine: g,
            candidateMachineIds: p ? [g] : [],
            deviceMode: p ? "fixed" : "candidate",
            deviceConfirmed: p,
            deviceSource: p ? "固定工艺线路" : "设备台账候选",
            suggestedStart: l,
            duration: window.XinlanMasterData?.calculateDurationDays?.({product:e.product,spec:e.spec||e.techCard?.spec,process:"织造",qty:executionQty},g,executionQty) || Math.max(2, Math.ceil(executionQty / 5200)),
            status: "unscheduled",
            material: 100,
            beam: "待上游染色产出",
            reed: e.techCard.reedSpec,
            techCardReedSpec: e.techCard.reedSpec,
            priority: e.priority,
            risk: !1,
            conflict: !1,
            process: "织造",
            split: `${s.no} · 织造批次`,
            sourceQty: e.productionOrderQty,
            notes: S,
            linkId: d,
            beamDemandId: r,
            upstreamIds: [o],
            beamNeedAt: "待联动排产后倒算",
            beamReadyStatus: "待计算",
            techCardNo: e.techCard.cardNo,
            techCardVersion: e.techCard.version,
            processCode: e.techCard.processCode,
            processType: e.techCard.processType,
            batchNo: s.no,
            taskStage: "generated",
          }),
            A.push({
              id: o,
              order: e.order,
              sales: e.sales,
              customer: e.customer,
              product: e.product,
              color: e.color,
              qty: executionQty,
              orderContributionQty: s.qty,
              executionQty,
              mergeId,
              mergeMembers,
              due: e.due,
              workshop: f,
              machine: p ? y : "",
              start: "",
              suggestedMachine: y,
              candidateMachineIds: p ? [y] : [],
              deviceMode: p ? "fixed" : "candidate",
              deviceConfirmed: p,
              deviceSource: p ? "固定工艺线路" : "设备台账候选",
              suggestedStart: u,
              duration: window.XinlanMasterData?.calculateDurationDays?.({product:e.product,spec:e.spec||e.techCard?.spec,process:e.route[0],qty:executionQty},y,executionQty) || Math.max(2, Math.ceil(executionQty / 7e3)),
              status: "unscheduled",
              material: 88,
              beam: "待分配",
              reed: "—",
              priority: e.priority,
              risk: !1,
              conflict: !1,
              process: e.route[0],
              split: `${s.no} · ${"tail" === s.kind && "merge" === t.selectedOption ? "合缸染色批次" : "染色批次"}`,
              sourceQty: e.productionOrderQty,
              notes: x,
              linkId: d,
              beamDemandId: r,
              downstreamId: c,
              beamNeedAt: "待联动排产后倒算",
              beamOutputQty: k,
              techCardNo: e.techCard.cardNo,
              techCardVersion: e.techCard.version,
              processCode: e.techCard.processCode,
              processType: e.techCard.processType,
              batchNo: s.no,
              taskStage: "generated",
            }),
            E.push({
              id: d,
              order: e.order,
              sales: e.sales,
              product: e.product,
              color: e.color,
              qty: s.qty,
              orderContributionQty: s.qty,
              executionQty,
              mergeId,
              mergeMembers,
              due: e.due,
              batchNo: s.no,
              batchType:
                "tail" === s.kind && "merge" === t.selectedOption
                  ? "合缸批次"
                  : "tail" === s.kind
                    ? "尾量独立批次"
                    : "正常批次",
              dyeIds: [o],
              beamDemandId: r,
              beamQty: k,
              beamNeedAt: "待联动排产后倒算",
              weaveId: c,
              techCardReedSpec: e.techCard.reedSpec,
              handover: "待染色排产后计算",
              status: "generated",
              stage: "generated",
              buffer: null,
              suggestedWeaveStart: l,
              suggestedDyeStart: u,
              techCardNo: e.techCard.cardNo,
              techCardVersion: e.techCard.version,
              processCode: e.techCard.processCode,
              processType: e.techCard.processType,
              round: t.round,
              schemeGroupId: `SCH-${e.order}-${String(t.round).padStart(2, "0")}`,
              schemeGroupNo: `第 ${t.round} 轮确认方案`,
            }),
            (s.chainId = d),
            h.push({
              no: s.no,
              qty: s.qty,
              kind: s.kind,
              status:
                "tail" === s.kind && "merge" === t.selectedOption
                  ? "已合缸"
                  : "tail" === s.kind
                    ? "独立生产"
                    : "已生成链路",
              chainId: d,
            }),
            ($ = d),
            a++);
        }),
        n)
      )
        if (d) {
          const a = {
            no: n.no,
            qty: n.qty,
            status: "waiting",
            round: t.round,
            enteredAt: e.batchConfirmedAt,
            source: `第 ${t.round} 轮确认方案`,
          };
          (e.poolBatches.push(a),
            e.tailBatches.push(a),
            h.push({
              no: n.no,
              qty: n.qty,
              kind: "tail",
              status: "进入候选池",
            }),
            s++);
        } else if (r)
          (h.push({
            no: "—",
            qty: n.qty,
            kind: "unplanned",
            status: "进入未排数（无批次号）",
          }),
            i++);
        else {
          const a = "merge" === t.selectedOption ? "merged" : "independent",
            s = t.candidates[t.selectedCandidate ?? 0],
            i = {
              no: n.no,
              qty: n.qty,
              status: a,
              round: t.round,
              confirmedAt: e.batchConfirmedAt,
              chainId: n.chainId,
              mergedWith:
                "merge" === t.selectedOption
                  ? `${s?.order || "候选订单"} / ${s?.batch || "候选批次"}`
                  : "",
              mergeTotal:
                "merge" === t.selectedOption ? n.qty + (s?.qty || 0) : 0,
              mergeId:
                "merge" === t.selectedOption
                  ? `HG-${xinlanLocalDateCode()}-${String(E.length).padStart(3, "0")}`
                  : "",
            };
          if ((e.tailBatches.push(i), "merged" === a)) {
            const a = t.candidates[t.selectedCandidate ?? 0];
            (a?.sources || [a]).filter(Boolean).forEach((t) => {
              const s = O.find((e) => e.order === t.order),
                i = s?.poolBatches?.find(
                  (e) => "waiting" === e.status && e.no === t.batch,
                );
              if (!s || !i) return;
              ((i.status = "merged"),
                (i.mergedWith = `${e.order} / ${n.no}`),
                (i.mergeTotal = n.qty + (a?.qty || 0)),
                (i.mergeId = `HG-${xinlanLocalDateCode()}-${String(E.length).padStart(3, "0")}`),
                (s.lockedQtyTotal += i.qty));
              const d = s.schemeHistory.find((e) => e.round === i.round);
              d &&
                (d.events || (d.events = [])).push({
                  at: e.batchConfirmedAt,
                  text: `${i.no} 与 ${e.order}/${n.no} 完成合缸，已转入已锁数量`,
                });
            });
          }
        }
      const m = t.batches.filter((e) => "tail" !== e.kind || !r).length;
      ((e.nextBatchSeq += m),
        (e.lockedQtyTotal = v),
        (e.unplannedQty = u),
        (e.qty = u),
        (e.status = u > 0 || it(e) > 0 ? "pending" : "built"));
      const b = {
        id: `SCH-${e.order}-${String(t.round).padStart(2, "0")}`,
        round: t.round,
        status: "有效",
        confirmedBy: e.batchConfirmedBy,
        confirmedAt: e.batchConfirmedAt,
        rawBefore: l,
        requestedQty: t.scheduleQty,
        lockedQty: o,
        unplannedAfter: u,
        poolAdded: d && n ? n.qty : 0,
        capacity: t.capacity,
        selection: n ? t.selectedOption : "split",
        batches: h,
        events: [],
      };
      (e.schemeHistory.push(b),
        (t.lockedQtyTransferred = !0),
        (t.confirmed = !0));
    }),
      E.forEach((chain) => xinlanEnsureMergedWeaveBranches(chain)),
      (r = "pending"),
      pt(),
      ce(),
      we());
    const n = s ? `；${s}个尾量进入候选池并保留批次号` : "",
      d = i ? `；${i}个尾量进入未排数并撤销拟批次号` : "";
    return (
      he(
        `方案已确认，生成 ${t.length} 个方案组、${a} 条执行链路，对应 ${a} 个生产批次，并写入订单链路历史${n}${d}`,
        "success",
      ),
      !0
    );
  }
  function de(e) {
    return "generated" === e.status
      ? "generated"
      : "normal" === e.status
        ? "ok"
        : "tight" === e.status
          ? "warn"
          : "bad";
  }
  function ft(e) {
    const t = e.dyeIds.map((e) => A.find((t) => t.id === e)).filter(Boolean),
      weaves = xinlanChainWeaves(e),
      a = weaves[0] || null,
      s = [...t, ...weaves].filter(Boolean),
      i = St(e),
      n = i.known,
      d = i.rate,
      r = t.length > 0,
      c = r && t.every((e) => e.beam && "待分配" !== e.beam),
      o = weaves.length > 0,
      reedRows = weaves.map((plan) => xinlanReedHandoverInfo(plan, e)),
      l = reedRows[0] || null,
      u =
        s.length > 0 &&
        s.every((e) =>
          "fixed" === e.deviceMode
            ? !!(e.machine && me(e.machine))
            : xinlanCandidateMachines(e).length > 0,
        ),
      p = s.length > 0 && s.every((e) => !!(e.machine && me(e.machine))),
      v = s.length > 0 && s.every((e) => e.start),
      h =
        v &&
        s.every((e) => !e.conflict && "maintain" !== me(e.machine)?.status),
      m = [
        {
          name: "物料",
          known: i.known,
          ready: n,
          value: i.known ? d + "%" : "待同步",
          detail: !i.known
            ? "主纱规格或供应数据未同步"
            : Number(i.preShortage || 0) === 0
              ? `当前净可用库存可覆盖${i.demandKg}kg原纱需求`
              : Number(i.supplyShortage || 0) === 0
                ? `当前现货不足，但已确认供应可在最迟到仓时间前满足${i.demandKg}kg需求`
                : `仍有${Number(i.supplyShortage || 0).toLocaleString()}kg供应待落实，作为排产风险持续跟踪，不阻断排产`,
          source: "ERP/WMS合格库存、排产占用、采购单分批计划到货、实际到货、筒脚料",
        },
        {
          name: "织轴",
          known: r,
          ready: c,
          value: c ? e.beamQty + "轴已匹配" : "待分配",
          detail: c ? "轴型与产出对象已明确" : "织轴编号或轴型尚未匹配",
          source: "织轴台账、数采平台",
        },
        {
          name: "钢筘",
          known: Boolean(l && l.requiredSpec !== "工艺卡缺少钢筘规格"),
          ready: reedRows.length > 0 && reedRows.every((row) => row.ready),
          value: reedRows.length && reedRows.every((row) => row.ready) ? `${reedRows.length}条织造分支钢筘规格数量及时窗均满足` : l?.status || "待生成",
          detail: reedRows.length && reedRows.every((row) => row.ready)
            ? `${reedRows.length}条独立织造任务均已完成钢筘规格数量与目标时窗校验，正式排产时分别形成时窗预占`
            : l?.requiredSpec === "工艺卡缺少钢筘规格"
              ? "技术工艺卡缺少钢筘规格"
              : "当前规格没有可用钢筘",
          source: "PLM工艺、钢筘台账",
        },
        {
          name: "设备规则",
          known: u,
          ready: p,
          value: p ? "设备已落位" : u ? "候选资源已形成" : "设备规则缺失",
          detail: p
            ? "固定工艺使用指定设备；非固定工艺已由联动排产选定设备"
            : "固定工艺带出指定设备，非固定工艺保留候选池并由联动排产选机",
          source: "PLM技术工艺卡、设备台账",
        },
        {
          name: "时间窗口",
          known: v,
          ready: h,
          value: h ? "时窗可用" : v ? "存在冲突" : "待联动排产",
          detail: h
            ? "设备与时间窗口均已确定"
            : v
              ? "设备时段冲突或停机"
              : "联动排产尚未计算设备落位、任务先后与时间窗口",
          source: "MES/数采平台、车间日历",
        },
      ],
      b = m.filter((e) => !e.known),
      $ = m.filter((e) => e.known && !e.ready),
      f = !b.length && !$.length && s.length > 0;
    return {
      items: m,
      unknown: b,
      notReady: $,
      lockable: f,
      conclusion: f
        ? "可确认锁定"
        : $.length
          ? "资源或时窗未满足"
          : "待联动排产",
      className: f ? "ok" : $.length ? "bad" : "warn",
    };
  }
  function gt(e) {
    const t = Ct(e);
    return t.length &&
      t.every((e) => "locked" === e.status || "running" === e.status)
      ? "locked"
      : e.linkedScheduleException ||
          "risk" === e.status ||
          "tight" === e.status ||
          t.some((e) => e && be(e) && "unscheduled" !== e.status)
        ? "risk"
        : t.length &&
            t.every((e) => e.machine && e.start && "unscheduled" !== e.status)
          ? "scheduled"
          : "pending";
  }
  function xinlanChainLifecycleState(chain) {
    if (!chain) return "pending";
    const version = [apsPublishedVersion, apsCurrentVersion, ...apsPlanVersions].find(
      (row) => row && !["UNLOCKED", "CANCELLED", "BLOCKED"].includes(row.state) && row.successChainIds?.includes(chain.id),
    );
    // 服务器已经把任务解锁时，客户端版本快照里的 lockedChainIds 和残留的
    // locked 状态都过期了：再采信就会在解锁后继续显示“已排产”，和结论页的
    // 实时判断（可排产/待排产）互相打脸。只以服务器锁状态为准。
    const unlockedOnServer = Boolean(chain.linkedScheduled && !xinlanChainLockedOnServer(chain));
    const lockedInVersion = Boolean(
      (chain.linkedScheduled && xinlanChainLockedOnServer(chain))
      || (!unlockedOnServer && version?.lockedChainIds?.includes(chain.id)),
    );
    const dispatchStatus = chain.dispatchStatus || (lockedInVersion ? version?.dispatchStatus : "") || "";
    if (
      chain.published ||
      (version?.state === "PUBLISHED" && lockedInVersion) ||
      (lockedInVersion && ["WAITING_DISPATCH", "SENDING", "PARTIAL", "RECEIVED", "FAILED"].includes(dispatchStatus))
    ) return "mes";
    if (lockedInVersion) return "formal";
    if (chain.trialScheduled || version?.successChainIds?.includes(chain.id)) return "pending";
    return "pending";
  }
  function xinlanFormatOrderCardDate(value) {
    const raw = String(value || "").trim();
    const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    return match ? `${match[1].slice(-2)}/${match[2]}/${match[3]}` : raw.replaceAll("-", "/");
  }
  // 后端审计时间一律是 UTC 的 ISO 串（2026-09-22T15:23:18.046721+00:00），
  // 直接上屏既带微秒和时区偏移、又比北京时间早 8 小时；这里统一转成本地可读时间。
  function xinlanFormatAuditTimestamp(value) {
    const raw = String(value ?? "").trim();
    if (!raw) return raw;
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw)) return raw.replaceAll("-", "/");
    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return raw;
    const pad = (num) => String(num).padStart(2, "0");
    return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  }
  // 重排会把同一条方案审计复制到新的 plan_id（快照 id、轮次、确认时间都不变），而历史查询按
  // 该订单关联的全部 plan_id 取，一次确认就会显示成 N 轮。按快照 id 只保留最新一份。
  function xinlanDedupeSchemeHistory(rows) {
    const seen = new Set();
    return [...rows]
      .reverse()
      .filter((snapshot) => {
        const key = String(snapshot?.id ?? "");
        if (!key) return true;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .reverse();
  }
  let kt = 1;
  const wt = new Set();
  function xinlanChainWeaveIds(chain) {
    return [...new Set([...(Array.isArray(chain?.weaveIds) ? chain.weaveIds : []), chain?.weaveId].filter(Boolean))];
  }
  function xinlanChainWeaves(chain) {
    return xinlanChainWeaveIds(chain).map((id) => A.find((plan) => plan.id === id)).filter(Boolean);
  }
  // 整单完工要看全链路：后端只区分 weaving/dye 两类车间，预缩等后整理任务同样落在 dyeIds 里，
  // 仅取织造会把最后道工序漏掉、把交期缓冲算得偏乐观。
  function xinlanChainTasks(chain) {
    return xinlanChainTaskIds(chain)
      .map((id) => A.find((plan) => plan.id === id))
      .filter(Boolean);
  }
  function xinlanChainPrimaryWeave(chain) {
    return xinlanChainWeaves(chain)[0] || null;
  }
  function xinlanChainTaskIds(chain) {
    return [...new Set([...(chain?.dyeIds || []), ...xinlanChainWeaveIds(chain)].filter(Boolean))];
  }
  function xinlanNextGeneratedPlanId(seedId = `PC${xinlanLocalDateCode()}-01`) {
    const match = String(seedId || "").match(/^(PC\d{6})-(\d+)$/i),
      prefix = match?.[1] || `PC${xinlanLocalDateCode()}`,
      max = A.reduce((value, plan) => {
        const row = String(plan.id || "").match(new RegExp(`^${prefix}-(\\d+)$`, "i"));
        return row ? Math.max(value, Number(row[1]) || 0) : value;
      }, 0);
    return `${prefix}-${String(max + 1).padStart(2, "0")}`;
  }
  function xinlanEnsureMergedWeaveBranches(chain) {
    if (!chain) return chain;
    const sourceMembers = Array.isArray(chain.mergeMembers) ? chain.mergeMembers : [];
    const memberMap = new Map();
    sourceMembers.forEach((row) => {
      const order = String(row?.order || "").trim(), batch = String(row?.batch || chain.batchNo || "").trim();
      if (!order) return;
      const key = `${order}|${batch}`;
      const current = memberMap.get(key) || { ...row, order, batch, qty: 0 };
      current.qty += Number(row?.qty || 0);
      memberMap.set(key, current);
    });
    const members = [...memberMap.values()];
    if (members.length <= 1) {
      chain.weaveIds = xinlanChainWeaveIds(chain);
      return chain;
    }
    const base = A.find((plan) => plan.id === chain.weaveId) || xinlanChainWeaves(chain)[0];
    if (!base) return chain;
    members.sort((left, right) => Number(right.order === chain.order) - Number(left.order === chain.order) || String(left.order).localeCompare(String(right.order), "zh-CN"));
    let runningOffset = 0;
    const weaveIds = [], branches = [], beamDemandIds = [];
    members.forEach((member, index) => {
      const key = `${member.order}|${member.batch}`;
      const orderInfo = O.find((row) => row.order === member.order) || {};
      let plan = index === 0
        ? base
        : A.find((row) => row.process === "织造" && row.mergeId === chain.mergeId && row.mergeMemberKey === key);
      if (!plan) {
        plan = { ...base, id: xinlanNextGeneratedPlanId(base.id) };
        A.push(plan);
      }
      const qty = Math.max(0, Number(member.qty || 0)),
        due = String(orderInfo.due || member.due || chain.due || base.due || ""),
        sales = String(orderInfo.sales || member.sales || base.sales || "—"),
        customer = String(orderInfo.customer || member.customer || base.customer || "—"),
        product = String(orderInfo.product || member.product || base.product || chain.product || "—"),
        color = String(orderInfo.color || member.color || base.color || chain.color || "—"),
        branchBeamDemandId = index === 0 ? chain.beamDemandId : `${chain.beamDemandId}-${index + 1}`,
        branchBeamDemand = xinlanBeamDemandFromHistory({ order: member.order, product, spec: orderInfo.spec || base.spec, qty }),
        branchBeamQty = Math.max(1, Number(branchBeamDemand.qty || 1)),
        duration = window.XinlanMasterData?.calculateDurationDays?.({ product, spec: orderInfo.spec || base.spec, process: "织造", qty }, base.suggestedMachine || base.machine, qty) || Math.max(1, Math.ceil(qty / 5200));
      const start = base.start ? (index === 0 ? base.start : H(W(j(base.start), runningOffset))) : "";
      Object.assign(plan, {
        order: member.order, sales, customer, product, color, qty, orderContributionQty: qty, executionQty: qty,
        due, batchNo: member.batch || chain.batchNo, split: `${member.batch || chain.batchNo || "PC"} · 织造批次`,
        mergeId: chain.mergeId, mergeMembers: sourceMembers, mergeMemberKey: key, mergeParentTaskId: base.id,
        mergeRole: member.order === chain.order ? "本订单织造" : "合缸订单织造",
        linkId: chain.id, beamDemandId: branchBeamDemandId, upstreamIds: [...(chain.dyeIds || [])],
        beamNeedAt: chain.beamNeedAt, duration, start,
        notes: `来源共享染色任务${(chain.dyeIds || []).join("、")}；${member.order}/${member.batch || chain.batchNo || "批次"}独立织造、独立报工与资源锁定。`,
      });
      if (base.start) runningOffset += duration;
      weaveIds.push(plan.id);
      beamDemandIds.push(branchBeamDemandId);
      branches.push({
        order: member.order, sales, customer, product, color, batch: member.batch || chain.batchNo, qty, due,
        weaveId: plan.id, beamDemandId: branchBeamDemandId, beamQty: branchBeamQty, beamDemandBasis: branchBeamDemand,
      });
    });
    chain.weaveId = weaveIds[0];
    chain.weaveIds = weaveIds;
    chain.weaveBranches = branches;
    chain.beamDemandIds = beamDemandIds;
    chain.beamQty = branches.reduce((sum, row) => sum + Number(row.beamQty || 0), 0);
    chain.executionQty = members.reduce((sum, row) => sum + Number(row.qty || 0), 0);
    chain.due = branches.map((row) => row.due).filter(Boolean).sort()[0] || chain.due;
    (chain.dyeIds || []).forEach((id) => {
      const dye = A.find((plan) => plan.id === id);
      if (!dye) return;
      dye.downstreamId = weaveIds[0];
      dye.downstreamIds = [...weaveIds];
      dye.qty = chain.executionQty;
      dye.executionQty = chain.executionQty;
    });
    return chain;
  }
  function Ct(e) {
    return xinlanChainTaskIds(e).map((id) => A.find((plan) => plan.id === id)).filter(Boolean);
  }
  function xinlanMachineWidth(machine) {
    const match = String(machine?.type || "").match(/(\d(?:\.\d+)?)米/);
    return match ? Number(match[1]) : null;
  }
  function xinlanRequiredLoomWidth(plan) {
    // 只认后端下发的需求门幅；设备台账与织轴台账目前都没有幅宽字段，
    // 原先"按 JZ-2xx / 按产品名"猜出来的门幅是编造值，宁可返回未知也不参与机台筛选。
    const width = Number(plan?.requiredLoomWidth);
    return Number.isFinite(width) ? width : Number.NaN;
  }
  function xinlanMachineCompatible(plan, machine) {
    if (!plan || !machine) return false;
    if (plan.process === "织造") {
      if (!String(machine.workshop || "").startsWith("织造")) return false;
      const required = xinlanRequiredLoomWidth(plan), width = xinlanMachineWidth(machine);
      // 数据库设备台账不带幅宽信息（type 为“织机”），幅宽能力已由后端排产校核，前端按车间口径放行。
      if (!Number.isFinite(width) || !Number.isFinite(required)) return String(machine.type || "").includes("织机");
      return width + 1e-6 >= required && width <= required + 0.31;
    }
    if (plan.process === "束染") return machine.type === "束染";
    if (plan.process === "片染") return machine.type === "片染";
    // 数据库口径：工序“染色”对应设备台账类型“染色线”。
    if (plan.process === "染色") return machine.type === "染色线" || machine.type === "染色";
    return false;
  }
  function xinlanCandidateRole(plan, machine) {
    if (!machine) return "候选设备";
    if (machine.id === plan?.suggestedMachine) return "系统推荐";
    if (machine.status === "standby") return "备用待机";
    if (machine.workshop === plan?.workshop) return "同车间兼容";
    return "跨车间兼容";
  }
  function xinlanMachineStatusText(machine) {
    if (!machine) return "设备缺失";
    if (machine.currentStatus === "fault" && machine.unavailableUntil)
      return `故障至${String(machine.unavailableUntil).replaceAll("-", "/")}，恢复后可排`;
    if (machine.status === "maintain") return "长期停用/保养，当前不可排";
    if (machine.status === "standby") return `待机可启用${machine.startupHours ? `（准备${machine.startupHours}小时）` : ""}`;
    if (machine.status === "busy") return "已有计划或阶段性停机，可搜索后续空档";
    return "正常可用";
  }
  function xinlanCandidateScore(plan, machine, candidates = []) {
    const policyDecision = window.XinlanAPSPolicy?.scoreMachine(plan, machine, candidates);
    if (policyDecision) return Number(policyDecision.score) || 0;
    const required = plan?.process === "织造" ? xinlanRequiredLoomWidth(plan) : null,
      width = xinlanMachineWidth(machine);
    let score = 0;
    if (machine.id === plan?.suggestedMachine) score -= 40;
    if (machine.workshop === plan?.workshop) score -= 8;
    if (machine.status === "normal") score -= 5;
    if (machine.status === "busy") score += 2;
    if (machine.status === "standby") score += 7 + Number(machine.startupHours || 0) / 2;
    if (machine.status === "maintain") score += 100;
    if (Number.isFinite(required) && Number.isFinite(width)) score += Math.round(Math.abs(width - required) * 20);
    return score;
  }
  function xinlanCandidateMachines(e) {
    const cacheSignature = [
      e?.id || "",
      e?.process || "",
      e?.deviceMode || "",
      e?.machine || "",
      e?.suggestedMachine || "",
      Array.isArray(e?.candidateMachineIds) ? e.candidateMachineIds.join(",") : "",
      window.XinlanMasterData?.getMappedMachineId?.(e) || "",
    ].join("|");
    const cached = e && xinlanCandidateCache.get(e);
    if (cached?.signature === cacheSignature) return cached.candidates;
    const mappedMachineId = window.XinlanMasterData?.getMappedMachineId?.(e) || "",
      mappedMachine = mappedMachineId ? me(mappedMachineId) : null;
    // V3.2.85：统一固定工艺口径。统一主数据中存在已发布固定映射时，
    // 该映射就是硬约束，不再把其他兼容设备混入候选池后再二次纠正。
    if (mappedMachine && xinlanMachineCompatible(e, mappedMachine)) {
      e.apsFixedMapping = window.XinlanMasterData?.getFixedMapping?.(e) || null;
      e.deviceMode = "fixed";
      e.machine = mappedMachine.id;
      e.suggestedMachine = mappedMachine.id;
      e.candidateMachineIds = [mappedMachine.id];
      e.deviceConfirmed = true;
      e.deviceSource = "统一主数据固定工艺映射";
      const fixedCandidates = [mappedMachine];
      xinlanCandidateCache.set(e, { signature: cacheSignature, candidates: fixedCandidates });
      return fixedCandidates;
    }
    if ("fixed" === e.deviceMode) {
      const fixedCandidates = e.machine && me(e.machine) ? [me(e.machine)] : [];
      xinlanCandidateCache.set(e, { signature: cacheSignature, candidates: fixedCandidates });
      return fixedCandidates;
    }
    const explicit = [...(Array.isArray(e.candidateMachineIds) ? e.candidateMachineIds : [])
      .map((id) => me(id))]
      .filter(Boolean),
      fullFactory = D.filter((machine) => xinlanMachineCompatible(e, machine));
    let candidates = [...explicit, ...fullFactory]
      .filter((machine, index, rows) => rows.findIndex((row) => row.id === machine.id) === index)
      .filter((machine) => xinlanMachineCompatible(e, machine));
    candidates.sort((left, right) => xinlanCandidateScore(e, left, candidates) - xinlanCandidateScore(e, right, candidates));
    e.apsCandidateTrace = candidates.map((machine, index) => ({
      rank: index + 1,
      ...window.XinlanAPSPolicy?.explainMachine(e, machine, candidates),
    }));
    xinlanCandidateCache.set(e, { signature: cacheSignature, candidates });
    return candidates;
  }
  function xinlanCandidateAvailabilityRows(plan, candidates, fromValue, ignoreIds = new Set()) {
    const from = xinlanToDate(fromValue);
    if (!from || !Number.isFinite(from.getTime())) return [];
    return (candidates || []).map((machine) => {
      if (!machine || machine.status === "maintain")
        return {
          id: machine?.id || "—",
          name: machine?.name || "设备缺失",
          role: xinlanCandidateRole(plan, machine),
          status: xinlanMachineStatusText(machine),
          earliestStart: "—",
          earliestEnd: "—",
          waitHours: null,
          reason: machine ? "设备处于故障或保养状态，本轮不参与自动分配" : "设备主数据缺失",
          usable: false,
        };
      const slot = Lt(plan, [machine], H(from), false, ignoreIds),
        waitHours = slot ? Math.max(0, Math.round((j(slot.start) - from) / 36e5)) : null,
        reason = slot
          ? waitHours
            ? xinlanMachineWindowBlockers([machine], from, j(slot.start), ignoreIds)
            : machine.status === "standby"
              ? `设备处于待机状态，启用前需${Number(machine.startupHours || 0)}小时准备；准备可并入当前空档`
              : "从工艺允许最早开工时间起无硬占用"
          : "未来45天未找到满足本任务完整工期的连续窗口";
      return {
        id: machine.id,
        name: machine.name,
        role: xinlanCandidateRole(plan, machine),
        status: xinlanMachineStatusText(machine),
        earliestStart: slot?.start || "—",
        earliestEnd: slot ? H(W(j(slot.start), slot.duration || plan.duration)) : "—",
        waitHours,
        reason,
        usable: Boolean(slot),
      };
    });
  }
  function xinlanPlanningEarliestDate(chain, dyes = [], weave = null) {
    const priority = Math.max(
        0,
        ...[...dyes, weave].filter(Boolean).map((plan) => Number(plan.priority) || 0),
      ),
      start = new Date(a);
    start.setHours(0, 0, 0, 0);
    // P10急单允许从计划基准日当天寻找首个可行班次；其他订单默认从次日开始。
    return priority >= 10 ? start : W(start, 1);
  }
  function xinlanBaseDueFeasibility(chain, dyes, weave, options = {}) {
    const planningEarliest = xinlanPlanningEarliestDate(chain, dyes, weave),
      requestedStart = xinlanToDate(options.dyeEarliest || chain.suggestedDyeStart),
      // 基础可行性必须使用“能够合法前移到的最早日期”，不能被较晚的建议染色日限制。
      start = planningEarliest,
      dyeDays = Math.max(0, ...dyes.map((plan) => Number(plan.duration) || 0)),
      handoverDays = 1,
      weaveDays = Number(weave?.duration) || 0,
      dyeFinish = W(start, dyeDays),
      earliestWeave = W(dyeFinish, handoverDays),
      earliestFinish = W(earliestWeave, weaveDays),
      due = xinlanDeliveryDeadline(chain.due);
    start.setHours(8, 0, 0, 0);
    dyeFinish.setHours(18, 0, 0, 0);
    earliestWeave.setHours(8, 0, 0, 0);
    earliestFinish.setHours(18, 0, 0, 0);
    if (requestedStart) requestedStart.setHours(8, 0, 0, 0);
    const feasible = Boolean(due && earliestFinish <= due),
      advanceHours = requestedStart && requestedStart > start
        ? Math.round((requestedStart - start) / 36e5)
        : 0;
    return {
      feasible,
      earliestStart: `${R(start, true)} 08:00`,
      requestedStartAt: requestedStart ? `${R(requestedStart, true)} 08:00` : "未指定",
      advanceHours,
      dyeDays,
      dyeFinishAt: `${R(dyeFinish, true)} 18:00`,
      handoverDays,
      earliestWeaveAt: `${R(earliestWeave, true)} 08:00`,
      weaveDays,
      earliestFinishAt: `${R(earliestFinish, true)} 18:00`,
      dueAt: due ? `${R(due, true)} ${String(due.getHours()).padStart(2,"0")}:${String(due.getMinutes()).padStart(2,"0")}` : "—",
      gapHours: due ? Math.max(0, Math.round((earliestFinish - due) / 36e5)) : null,
    };
  }
  function xinlanDeviceText(e) {
    if ("fixed" === e.deviceMode)
      return e.machine && me(e.machine)
        ? `固定：${me(e.machine).name}`
        : "固定设备待维护";
    if (e.machine && e.start && me(e.machine))
      return `系统已排：${me(e.machine).name}`;
    const t = xinlanCandidateMachines(e),
      a =
        e.suggestedMachine && me(e.suggestedMachine)
          ? me(e.suggestedMachine).name
          : "—";
    return `系统推荐 ${a}；候选${t.length}台`;
  }
  function xinlanWeaveMachineSummary(rows) {
    const machineMap = new Map();
    (Array.isArray(rows) ? rows : []).forEach(({ chain, plan }) => {
      if (!plan) return;
      const machineId = String(plan.machine || plan.suggestedMachine || "").trim();
      const machineName = machineId ? me(machineId)?.name || machineId : "待推荐";
      const key = machineId || machineName;
      const batchNo = String(plan.batchNo || (chain ? xinlanChainBatchNo(chain) : "") || "—");
      const source = "fixed" === plan.deviceMode ? "固定工艺" : "系统推荐";
      const current = machineMap.get(key) || {
        machineId,
        machineName,
        source,
        batches: new Set(),
        taskCount: 0,
      };
      current.taskCount += 1;
      current.batches.add(batchNo);
      if ("固定工艺" === source) current.source = source;
      machineMap.set(key, current);
    });
    return [...machineMap.values()].sort((left, right) =>
      String(left.machineName).localeCompare(String(right.machineName), "zh-CN"),
    );
  }
  function xinlanWeaveOrderMachineSummary(rows) {
    const orderMap = new Map();
    (Array.isArray(rows) ? rows : []).forEach(({ chain, plan }) => {
      if (!plan) return;
      const orderNo = String(plan.order || chain?.order || "生产订单待生成").trim(),
        orderInfo = O.find((row) => row.order === orderNo) || {},
        fixedLoomCode = orderInfo.techCard?.isFixedProcess ? String(orderInfo.techCard.fixedLoomCode || "").trim() : "",
        isFixed = Boolean(fixedLoomCode || plan.deviceMode === "fixed"),
        source = isFixed ? "固定工艺" : "系统推荐",
        preferredId = String(fixedLoomCode || plan.machine || plan.suggestedMachine || "").trim(),
        candidates = isFixed
          ? [preferredId].filter(Boolean).map((id) => me(id)).filter(Boolean)
          : [preferredId ? me(preferredId) : null, ...xinlanCandidateMachines(plan)]
              .filter(Boolean)
              .filter((machine, index, list) => list.findIndex((row) => row.id === machine.id) === index),
        current = orderMap.get(orderNo) || {
          orderNo,
          source,
          machines: new Map(),
          batches: new Set(),
          taskCount: 0,
        };
      current.taskCount += 1;
      current.batches.add(String(plan.batchNo || (chain ? xinlanChainBatchNo(chain) : "") || "批次待生成"));
      if (isFixed) current.source = "固定工艺";
      candidates.forEach((machine) => {
        current.machines.set(machine.id, {
          id: machine.id,
          spec: String(machine.type || "织机规格待维护"),
          name: String(machine.name || machine.id),
        });
      });
      if (!candidates.length) {
        const fallbackId = preferredId || "织机待推荐";
        current.machines.set(fallbackId, {
          id: fallbackId,
          spec: preferredId && me(preferredId)?.type ? me(preferredId).type : "织机规格待维护",
          name: preferredId && me(preferredId)?.name ? me(preferredId).name : fallbackId,
        });
      }
      orderMap.set(orderNo, current);
    });
    return [...orderMap.values()]
      .map((row) => ({ ...row, machines: [...row.machines.values()], batches: [...row.batches] }))
      .sort((left, right) => String(left.orderNo).localeCompare(String(right.orderNo), "zh-CN"));
  }
  function xinlanWeaveOrderMachineHtml(rows) {
    const orders = xinlanWeaveOrderMachineSummary(rows);
    if (!orders.length)
      return {
        html: '<div class="weave-order-machine-empty">生产订单与织机推荐待生成</div>',
        sub: "织造任务待生成",
        orderCount: 0,
        machineCount: 0,
      };
    const allMachines = new Set(orders.flatMap((row) => row.machines.map((machine) => machine.id))),
      tooltip = orders
        .map((row) => `${row.orderNo}｜${row.source}｜${row.machines.map((machine) => `${machine.id} ${machine.spec}`).join("、")}`)
        .join("\n"),
      html = `<div class="weave-order-machine-list" title="${F(tooltip)}">${orders
        .map((row) => {
          const primaryMachine = row.machines[0] || { id: "织机待推荐", spec: "织机规格待维护" },
            candidateText = row.source === "固定工艺" || row.machines.length <= 1
              ? ""
              : `<span class="weave-candidate-more">等${row.machines.length}个候选</span>`;
          return `<section class="weave-order-machine-row"><div class="weave-order-machine-row-head"><b class="weave-order-no">${F(row.orderNo)}</b><span class="weave-machine-source ${row.source === "固定工艺" ? "fixed" : "recommended"}">${F(row.source)}</span></div><div class="weave-order-machine-options"><i class="weave-order-machine-option"><strong>${F(primaryMachine.id)}</strong><em>${F(primaryMachine.spec)}</em>${candidateText}</i></div></section>`;
        })
        .join("")}</div>`;
    return {
      html,
      sub: `按生产订单展示 · ${orders.length}个订单 / ${allMachines.size}台织机`,
      orderCount: orders.length,
      machineCount: allMachines.size,
    };
  }
  function xinlanOverviewWeaveCard(scheme, rows, toolClass, toolStatus, isPending, allPlanned) {
    const items = (Array.isArray(rows) ? rows : []).filter((row) => row?.plan),
      plans = items.map((row) => row.plan),
      machineMap = new Map(),
      batchSet = new Set();
    items.forEach(({ chain, plan }) => {
      const orderInfo = O.find((row) => row.order === plan.order) || {},
        fixedCode = orderInfo.techCard?.isFixedProcess ? String(orderInfo.techCard.fixedLoomCode || "").trim() : "",
        fixed = Boolean(fixedCode || plan.deviceMode === "fixed"),
        machineId = String(fixedCode || plan.machine || plan.suggestedMachine || "").trim(),
        machine = machineId ? me(machineId) : null,
        machineName = String(machine?.name || machineId || "织机待推荐"),
        key = machineId || machineName,
        current = machineMap.get(key) || { id: machineId || machineName, name: machineName, source: fixed ? "固定" : "推荐" };
      if (fixed) current.source = "固定";
      machineMap.set(key, current);
      batchSet.add(String(plan.batchNo || (chain ? xinlanChainBatchNo(chain) : "") || "批次待生成"));
    });
    const machines = [...machineMap.values()],
      machineFullText = machines.map((row) => `${row.id}${row.name && row.name !== row.id ? `（${row.name}）` : ""} · ${row.source}`).join("、") || "织机待推荐",
      machineText = machines.length > 2
        ? `${machines.slice(0, 2).map((row) => `${row.id} · ${row.source}`).join("、")}等${machines.length}台`
        : machines.map((row) => `${row.id} · ${row.source}`).join("、") || "织机待推荐",
      scheduled = allPlanned ? plans.filter((plan) => plan.start) : [],
      earliestStart = scheduled.length ? scheduled.map((plan) => String(plan.start)).sort()[0] : "",
      latestEnd = scheduled.length ? scheduled.map((plan) => String(K(plan))).filter(Boolean).sort().slice(-1)[0] || "" : "",
      windowText = scheduled.length === plans.length && earliestStart && latestEnd
        ? `${xinlanCompactResourceDate(earliestStart)}—${xinlanCompactResourceDate(latestEnd)}`
        : scheduled.length && earliestStart && latestEnd
          ? `部分已排 · ${xinlanCompactResourceDate(earliestStart)}—${xinlanCompactResourceDate(latestEnd)}`
          : "正式排产时计算",
      qty = plans.reduce((sum, plan) => sum + Math.max(0, Number(plan.qty || 0)), 0),
      batchRows = [...batchSet],
      quantityText = `${qty.toLocaleString()}米 · ${batchRows.length || plans.length || 0}个批次`,
      // 已排产任务的真实甘特起止时间优先：按墙钟跨度算小时数，避免上午开工、午间完工的
      // 未锁定任务被按“天”放大成 24 小时。拿不到精确时间时才退回原来的按天跨度估算。
      ganttStarts = scheduled.map((plan) => xinlanParseGanttDateTime(plan.ganttStartAt || plan.start, 8)).filter(Boolean),
      ganttEnds = scheduled
        .map((plan) => xinlanParseGanttDateTime(plan.ganttEndAt, 8) || xinlanGanttEndDate(plan))
        .filter(Boolean),
      ganttSpanHours = ganttStarts.length === scheduled.length && ganttEnds.length === scheduled.length
        ? (Math.max(...ganttEnds) - Math.min(...ganttStarts)) / 36e5
        : NaN,
      durationHours = Number.isFinite(ganttSpanHours) && ganttSpanHours > 0
        ? Math.max(1, Math.round(ganttSpanHours))
        : scheduled.length && earliestStart && latestEnd
          ? Math.max(1, Z(latestEnd, earliestStart) + 1) * 24
          : Math.max(1, plans.reduce((sum, plan) => sum + Math.max(1, Number(plan.duration || 1)), 0)) * 24,
      durationText = allPlanned ? `${durationHours.toLocaleString()}小时` : "正式排产后计算",
      taskBatchText = batchRows.length > 4
        ? `${batchRows.slice(0, 4).join("、")}等${batchRows.length}个批次`
        : batchRows.join("、") || "任务批次待生成",
      hasFixed = items.some(({ plan }) => plan.deviceMode === "fixed" || O.find((row) => row.order === plan.order)?.techCard?.isFixedProcess),
      hasRecommended = items.some(({ plan }) => !(plan.deviceMode === "fixed" || O.find((row) => row.order === plan.order)?.techCard?.isFixedProcess)),
      basisText = hasFixed && hasRecommended
        ? "固定工艺与推荐织机联合排程"
        : hasFixed
          ? "固定工艺指定织机，并校验交期与时窗"
          : "机型、幅宽、交期与设备负荷综合推荐",
      conclusionClass = !plans.length || toolClass === "bad" ? "bad" : toolClass === "warn" ? "warn" : "ok",
      conclusionText = !plans.length
        ? "织造任务待生成"
        : toolClass === "bad"
          ? toolStatus
          : toolClass === "warn"
            ? toolStatus
            : allPlanned
              ? "已排产，资源已锁定"
              : isPending
                ? "资源齐套，可排产"
                : "资源齐套，可按计划执行",
      // 前置条件按实际工艺路线方向描述：织造→片染这类路线织造在前，织轴/钢筘在整经后
      // 交接即可，不能一律写成"染色完成后"；只有全部链路都能判定为织造在前时才换口径。
      weaveFirstKnown = items.length > 0 && items.every(({ chain }) => xinlanChainWarpingWindow(chain).weaveFirst),
      prerequisiteText = !plans.length
        ? "织造任务生成后校验织轴与钢筘时窗"
        : toolClass === "bad"
          ? "织造资源存在阻断，需先处理"
          : toolClass === "warn"
            ? `${toolStatus}，待完成交接`
            : weaveFirstKnown
            ? allPlanned
              ? "织造任务已排，织轴已锁定、钢筘时窗可用"
              : "整经完成后，织轴与钢筘按时交接"
            : allPlanned
              ? "染色任务已排，织轴已锁定、钢筘时窗可用"
              : "染色完成后，织轴与钢筘按时交接";
    return {
      html: `<div class="overview-weave-summary"><div class="overview-weave-summary-row" title="${F(machineFullText)}"><i>织机</i><b>${F(machineText)}</b></div><div class="overview-weave-summary-row" title="${F(windowText)}"><i>时窗</i><b>${F(windowText)}</b></div><div class="overview-weave-summary-row" title="${F(quantityText)}"><i>织造量</i><b>${F(quantityText)}</b></div><div class="overview-weave-summary-row result ${conclusionClass}" title="${F(conclusionText)}"><i>执行结论</i><b>${F(conclusionText)}</b></div></div>`,
      detailHtml: `<div class="overview-weave-detail-list"><div class="overview-weave-detail-row"><i>预计工时</i><b>${F(durationText)}</b></div><div class="overview-weave-detail-row" title="${F(batchRows.join("、"))}"><i>任务批次</i><b>${F(taskBatchText)}</b></div><div class="overview-weave-detail-row ${toolClass}"><i>前置条件</i><b>${F(prerequisiteText)}</b></div><div class="overview-weave-detail-row"><i>排产依据</i><b>${F(basisText)}</b></div></div>`,
    };
  }
  // 链路列表本身是 position:relative + z-index:1 + overflow:auto 的层叠上下文，
  // 卡片留在网格里时无论把 z-index 抬到多大都出不了这个上下文，所以三类展开
  // （任务清单 / 染色任务 / 织造任务）共用同一套 fixed 浮层实现。
  const xinlanOverviewOverlays = [],
    xinlanOverviewOverlayKeys = ["position", "left", "top", "width", "max-height"];
  function xinlanCreateOverviewOverlay(stateClass) {
    const overlay = {
      stateClass,
      card: null,
      anchor: null,
      outsideHandler: null,
      keyHandler: null,
      followHandler: null,
    };
    overlay.place = () => {
      const card = overlay.card;
      if (!card || !overlay.anchor) return;
      const anchor = overlay.anchor;
      const rowRect = anchor.row.getBoundingClientRect();
      let left = anchor.left + (rowRect.left - anchor.rowRect.left);
      let top = anchor.top + (rowRect.top - anchor.rowRect.top);
      const width = Math.max(
        220,
        Math.min(Math.round(anchor.width * 1.5), Math.round(innerWidth - 24))
      );
      // 列表被横向滚动后锚点可能已在视口外，把浮层夹回可视范围。
      left = Math.max(12, Math.min(left, Math.max(12, innerWidth - width - 12)));
      top = Math.max(10, top);
      card.style.setProperty("left", Math.round(left) + "px", "important");
      card.style.setProperty("top", Math.round(top) + "px", "important");
      card.style.setProperty("width", width + "px", "important");
      // 卡片下方放不下时整体上移，避免出现浮层内滚动条。
      const overflow = top + card.offsetHeight - (innerHeight - 10);
      if (overflow > 0) top = Math.max(10, top - overflow);
      card.style.setProperty("top", Math.round(top) + "px", "important");
      card.style.setProperty(
        "max-height",
        Math.max(160, Math.round(innerHeight - top - 10)) + "px",
        "important"
      );
    };
    overlay.close = () => {
      if (overlay.card) {
        const row = overlay.card.closest(".linkage-row");
        xinlanOverviewOverlayKeys.forEach((key) => overlay.card.style.removeProperty(key));
        overlay.card.classList.remove("is-expanded");
        overlay.card.setAttribute("aria-expanded", "false");
        row?.classList.remove(overlay.stateClass);
        overlay.card = null;
      }
      overlay.anchor = null;
      if (overlay.outsideHandler) {
        document.removeEventListener("mousedown", overlay.outsideHandler, true);
        overlay.outsideHandler = null;
      }
      if (overlay.keyHandler) {
        document.removeEventListener("keydown", overlay.keyHandler, true);
        overlay.keyHandler = null;
      }
      if (overlay.followHandler) {
        window.removeEventListener("scroll", overlay.followHandler, true);
        window.removeEventListener("resize", overlay.followHandler);
        overlay.followHandler = null;
      }
    };
    overlay.open = (card) => {
      if (!card) return;
      if (overlay.card === card) {
        overlay.close();
        return;
      }
      xinlanOverviewOverlays.forEach((other) => other.close());
      const row = card.closest(".linkage-row");
      if (!row) return;
      const rect = card.getBoundingClientRect();
      overlay.anchor = {
        row,
        width: rect.width,
        left: rect.left,
        top: rect.top,
        rowRect: row.getBoundingClientRect(),
      };
      card.classList.add("is-expanded");
      card.setAttribute("aria-expanded", "true");
      row.classList.add(overlay.stateClass);
      overlay.card = card;
      overlay.place();
      overlay.followHandler = () => overlay.place();
      window.addEventListener("scroll", overlay.followHandler, true);
      window.addEventListener("resize", overlay.followHandler);
      setTimeout(() => {
        overlay.outsideHandler = (event) => {
          if (!card.contains(event.target)) overlay.close();
        };
        overlay.keyHandler = (event) => {
          if (event.key === "Escape") overlay.close();
        };
        document.addEventListener("mousedown", overlay.outsideHandler, true);
        document.addEventListener("keydown", overlay.keyHandler, true);
      }, 0);
    };
    xinlanOverviewOverlays.push(overlay);
    return overlay;
  }
  const xinlanWeaveOverviewOverlay = xinlanCreateOverviewOverlay("has-weave-expanded");
  function xinlanCloseWeaveOverviewCard() {
    xinlanWeaveOverviewOverlay.close();
  }
  function xinlanOpenWeaveOverviewCard(card, schemeId) {
    if (!card || !schemeId) return;
    xinlanCloseDyeOverviewPopover();
    xinlanWeaveOverviewOverlay.open(card);
  }
  const xinlanStageOverviewOverlay = xinlanCreateOverviewOverlay("has-stage-expanded");
  function xinlanCloseStageOverviewCard() {
    xinlanStageOverviewOverlay.close();
  }
  function xinlanOpenStageOverviewCard(card) {
    if (!card) return;
    xinlanCloseDyeOverviewPopover();
    xinlanStageOverviewOverlay.open(card);
  }
  // 后端链路的主纱需求与库存以染色任务 dye-resources 接口（BOM 定额 + 批次净库存）为准。
  // 只依赖静态 orderMaterialMap 的 getMaterialForOrder 仅覆盖原型订单，数据库订单会被
  // 误判成“主纱挂接缺失”，页面就一直停在“等待 ERP / WMS”。这里按物料编码合并同一链路
  // 各染色任务的纱线明细，主纱取需求量最大的那一种。
  // 合缸共享染色任务的 dye_resources 只按**主批次**批次量报需求（后端定额口径），
  // 而这一条任务同时服务缸内每条链路。原来每条成员链路都整份取主批次量，
  // 于是页面出现「批次数量各不相同、纱线需求却相同」——两侧层级不一致。
  // 按本链路在该缸内的份额（task.merge_members.share_quantity）折算需求量，
  // 缸内各链路折算后相加正好等于主批次整份量，数量守恒（协议 §5.2）。
  // 现货/回用纱/预占是物料级可供量，不参与折算，否则可供量会跟着缩水。
  function xinlanMergeShareRatio(plan, chain) {
    const members = Array.isArray(plan?.mergeMembers) ? plan.mergeMembers : [];
    if (members.length < 2 || !chain) return 1;
    const total = members.reduce((sum, member) => sum + (Number(member?.shareQuantity) || 0), 0);
    const own = Number(chain?.mergedTaskShares?.[plan?.id])
      || Number(members.find((member) => member?.batchNo
        && String(member.batchNo) === String(chain?.batchNo || ""))?.shareQuantity)
      || 0;
    if (!(total > 0) || !(own > 0) || own >= total) return 1;
    return own / total;
  }
  function xinlanBackendYarnBase(plans, chain) {
    const merged = new Map(),
      countedRequirements = new Set();
    plans.forEach((plan) => {
      const yarns = plan?.dyeResources?.yarns;
      if (!Array.isArray(yarns)) return;
      // 需求量是**批次级**定额（BOM × 批次量），同一批次的多条任务（片染、浆纱……）
      // 会重复上报同一个数字，只能按批次计一次，否则需求会随任务数翻倍；
      // 不同批次（含合缸成员各自的批次）仍要累加。
      const batchText = String(plan?.batchNo || plan?.split || "").trim();
      const batchKey = !batchText || batchText.startsWith("数据库") ? `#${plan?.id ?? ""}` : batchText;
      const shareRatio = xinlanMergeShareRatio(plan, chain);
      yarns.forEach((row) => {
        if (!row || row.requirement_known !== true) return;
        const code = String(row.material_code || "").trim();
        const required = Number(row.required_qty);
        if (!code || !Number.isFinite(required) || required <= 0) return;
        const chainRequired = required * shareRatio;
        const current = merged.get(code) || {
          code, name: "", spec: "", required: 0, stock: 0, leftover: 0, picked: 0, reserved: 0,
        };
        const countedKey = `${batchKey}@@${code}`;
        if (!countedRequirements.has(countedKey)) {
          countedRequirements.add(countedKey);
          current.required += chainRequired;
        }
        // 库存/回用纱/预占是物料级口径，同一物料在多个任务里会重复上报同一个数字，只能取一次，累加会翻倍。
        current.stock = Math.max(current.stock, Number(row.stock_qty) || 0);
        current.leftover = Math.max(current.leftover, Number(row.leftover_qty) || 0);
        current.picked = Math.max(current.picked, Number(row.picked_qty) || 0);
        current.reserved = Math.max(current.reserved, Number(row.reserved_qty) || 0);
        if (!current.name && row.material_name) current.name = String(row.material_name);
        if (!current.spec && row.specification) current.spec = String(row.specification);
        merged.set(code, current);
      });
    });
    const rows = [...merged.values()];
    if (!rows.length) return null;
    rows.sort((left, right) => right.required - left.required);
    // 一条订单工艺卡可能同时有经纱和纬纱。保留全部物料行，
    // 旧逻辑只返回 rows[0] 会导致链路、采购和到货页面永远只显示一种原纱。
    return {
      ...rows[0],
      materialRows: rows,
      specCount: rows.length,
      materialCodes: rows.map((row) => row.code).filter(Boolean),
    };
  }
  function xinlanYarnBase(e) {
    window.__cnt = window.__cnt || { alloc: 0, needAt: 0, gt: 0, base: 0 }; window.__cnt.base++;
    const authoritative = window.XinlanReadinessBridge?.get(e?.order, e?.batchNo);
    const sourcePlan = A.find(plan => Number(plan.backendTaskId) === Number(authoritative?.yarn_task_id));
    const plans = Array.isArray(authoritative?.yarns) && authoritative.yarns.length
      ? [{...sourcePlan, id: sourcePlan?.id || e.id, batchNo: sourcePlan?.batchNo || e.batchNo, dyeResources: {yarns: authoritative.yarns}}]
      : e.dyeIds.map((id) => A.find((row) => row.id === id)).filter(Boolean),
      backendYarn = xinlanBackendYarnBase(plans, e),
      material = window.XinlanMasterData?.getMaterialForOrder(e.order, e.product, e.spec, e.color) || null,
      // 合缸共享染色按实际执行总量测算原纱；普通批次仍按本订单贡献量测算。
      demandKg = backendYarn
        ? Math.max(1, Math.round(backendYarn.required))
        : Math.max(1, Math.round(0.118 * ((e.mergeMembers?.length || 0) > 1 ? xinlanExecutionQty(e) : xinlanOrderContributionQty(e)))),
      // 现货可用口径：合格库存 + 回用纱 + 本单已领料 − 他单开放预占。在途属于“采购保障”，
      // 由 transits 数据集单独扣减，这里不能并入现货，否则同一批在途会被算两次。
      availableStockKg = backendYarn
        ? Math.max(0, Math.round(backendYarn.stock + backendYarn.leftover + backendYarn.picked - backendYarn.reserved))
        : material
          ? window.XinlanMasterData.materialAvailable(material)
          : 0,
      priority = Math.max(0, ...Ct(e).map((plan) => Number(plan.priority) || 0)),
      operationalCoverage = plans.length && plans.every((plan) => Number.isFinite(plan.material))
        ? Math.max(0, Math.min(100, Math.min(...plans.map((plan) => Number(plan.material)))))
        : 100,
      coverageRate = backendYarn || material
        ? Math.min(100, Math.round((availableStockKg / Math.max(1, demandKg)) * 100), operationalCoverage)
        : null;
    return {
      known: Boolean(backendYarn || material),
      materialCode: backendYarn?.code || material?.code || "—",
      coverageRate,
      demandKg,
      availableStockKg,
      rawStockKg: availableStockKg,
      grossStockKg: backendYarn
        ? Math.max(0, Math.round(backendYarn.stock + backendYarn.leftover + backendYarn.picked))
        : availableStockKg,
      pickedKg: backendYarn ? Math.max(0, Math.round(backendYarn.picked)) : 0,
      reservedKg: backendYarn ? Math.max(0, Math.round(backendYarn.reserved)) : 0,
      spec: backendYarn
        ? `${backendYarn.name || backendYarn.code} / ${backendYarn.spec || "原纱"}`
        : material
          ? `${material.name} / ${material.spec}`
          : "未建立订单物料挂接",
      supplier: material?.supplier || "—",
      supplyScope: material?.supplyScope || "general",
      dedicatedOrder: material?.dedicatedOrder || "",
      key: backendYarn?.code || material?.code || `UNKNOWN@@${e.order}`,
      priority,
      specCount: backendYarn?.specCount || (backendYarn ? 1 : 0),
      materialRows: backendYarn?.materialRows || (backendYarn ? [backendYarn] : []),
    };
  }
  function xinlanParseDateTime(value) {
    if (!value || value === "—") return null;
    const normalized = String(value).replaceAll("/", "-");
    const match = normalized.match(
      /^(\d{4})-(\d{2})-(\d{2})(?:\s+(\d{2}):(\d{2}))?/,
    );
    if (!match) return null;
    return new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      Number(match[4] || 0),
      Number(match[5] || 0),
    );
  }
  // ---- 2026-10-13 渲染期记忆化（联动排产总览卡顿）----
  // 一次同步渲染内复用结果，渲染结束（下一个微任务）自动作废：既不跨渲染缓存旧真值，
  // 也消掉「每条链路各算一遍全局纱线分配」「每次排序比较都 JSON.parse(localStorage)」的量级放大。
  const xinlanRenderMemo = { gen: 0, needAt: new Map(), leadCfg: null, leadRaw: null, alloc: null, allocGen: -1 };
  window.__psBuild = "20261013-memo-1";
  function xinlanRenderMemoExpireSoon() {
    Promise.resolve().then(() => {
      xinlanRenderMemo.gen++;
      xinlanRenderMemo.needAt.clear();
      xinlanRenderMemo.alloc = null;
    });
  }
  function xinlanYarnSupplyLeadConfig() {
    const defaults = { bufferDays: 2 };
    const raw = window.localStorage?.getItem("xinlan-system-settings-v3") || "{}";
    if (xinlanRenderMemo.leadRaw === raw && xinlanRenderMemo.leadCfg) return xinlanRenderMemo.leadCfg;
    try {
      const saved = JSON.parse(raw);
      const values = new Map((saved.inputs || []).map((row) => [row.key, Number(row.value)]));
      const get = (id, fallback) => {
        const value = values.get(`input:id:${id}`);
        return Number.isFinite(value) ? Math.max(0, value) : fallback;
      };
      const cfg = { bufferDays: get("purchaseArrivalBufferDays", defaults.bufferDays) };
      xinlanRenderMemo.leadRaw = raw;
      xinlanRenderMemo.leadCfg = cfg;
      return cfg;
    } catch (error) {
      xinlanRenderMemo.leadRaw = raw;
      xinlanRenderMemo.leadCfg = defaults;
      return defaults;
    }
  }
  function xinlanEstimatedYarnNeedAt(chain) {
    return chain ? xinlanChainWarpingWindow(chain).preparationStart || '' : '';
  }
  function xinlanYarnTransitLots() {
    const rows = window.XinlanMasterData?.state?.transits || [], now = new Date();
    return rows
      .filter((row) => row && row.status !== "received" && row.status !== "cancelled" && Number(row.qty || 0) > Number(row.received || 0))
      .map((row) => {
        const etaAt = `${row.latestDate || row.eta} 08:00`, eta = xinlanParseDateTime(etaAt), remaining = Math.max(0, Number(row.qty || 0) - Number(row.received || 0));
        const delayed = row.status === "delayed" || (eta && eta < now && remaining > 0);
        return {
          id: row.po,
          line: row.line || "",
          key: row.code,
          qtyKg: remaining,
          etaAt,
          supplierStatus: delayed ? "采购延期" : "计划到货",
          confirmed: true,
          delayed,
          supplyScope: row.supplyScope || "general",
          orderNo: row.orderNo || "",
        };
      });
  }
  function xinlanYarnFormalChain(chain) {
    if (!chain) return false;
    if (chain.linkedScheduled || chain.resourceReservations || chain.published || chain.mesDispatched) return true;
    return Ct(chain).some((plan) => ["locked", "running", "completed"].includes(plan?.status));
  }
  // 一条链路的订单工艺卡常同时挂经纱和纬纱（如 MW262000 的 0101906 719.912kg ＋ 0212006 400kg），
  // 而 `xinlanYarnBase` 的身份字段只取需求量最大的主纱（rows[0]）。滚动分配若按主纱建池，
  // 第二种纱就永远没有池：明细面板少一节、链路级缺口漏算纬纱，与「原纱采购与到货」的全物料
  // 口径互相打脸。协议 §7.3/§7.4 的齐套与五个字段按**全部原纱**判，所以这里把链路展开成
  // 「链路 × 物料」条目，每个物料带自己的编码/规格/需求/净可用现货。
  // 原型链路没有后端工艺卡明细（materialRows 为空）时退回主纱单档，行为与原来一致。
  function xinlanYarnMaterialBases(base) {
    const rows = (Array.isArray(base.materialRows) ? base.materialRows : []).filter(
      (row) => row && Number(row.required) > 0,
    );
    if (rows.length < 2) return [base];
    return rows.map((row) => ({
      ...base,
      key: row.code || base.key,
      materialCode: row.code || base.materialCode,
      spec: `${row.name || row.code || "—"} / ${row.spec || "原纱"}`,
      demandKg: Math.max(1, Math.round(Number(row.required) || 0)),
      // 现货/回用纱/预占是物料级口径，必须取本物料自己的数字，沿用主纱那份会把纬纱算成有货。
      availableStockKg: Math.max(
        0,
        Math.round(
          (Number(row.stock) || 0) + (Number(row.leftover) || 0)
            + (Number(row.picked) || 0) - (Number(row.reserved) || 0),
        ),
      ),
      rawStockKg: Math.max(0, Math.round(Number(row.stock) || 0)),
      // 池起点必须是**毛现货**：availableStockKg 已经扣过一轮「他人预占」，
      // 拿它当共享池再让同一条链路来领自己的量，等于同一笔纱被扣两次、
      // 报出根本不存在的缺口（10-22 MW262011 缸 328/180kg 假缺口的根因）。
      grossStockKg: Math.max(0, Math.round((Number(row.stock) || 0) + (Number(row.leftover) || 0))),
      reservedKg: Math.max(0, Math.round(Number(row.reserved) || 0)),
    }));
  }
  // 链路级汇总：各物料分别建池分配后，链路看「全部原纱加起来够不够」。
  // 数量类字段取之和，状态/结论取最严重的那一档，风险标记取之或。
  function xinlanYarnAggregateAllocation(rows) {
    const sum = (field) => rows.reduce((total, row) => total + (Number(row[field]) || 0), 0);
    const worst = [...rows].sort(
      (left, right) =>
        (Number(right.shortageKg) || 0) - (Number(left.shortageKg) || 0) ||
        (Number(right.spotShortageKg) || 0) - (Number(left.spotShortageKg) || 0),
    )[0];
    const transitAllocations = rows.flatMap((row) => row.transitAllocations || []);
    const bufferHours = rows
      .map((row) => row.transitBufferHours)
      .filter((value) => Number.isFinite(value));
    return {
      ...worst,
      spec: rows.length > 1 ? `${worst.spec} 等 ${rows.length} 种` : worst.spec,
      materialCount: rows.length,
      demandKg: sum("demandKg"),
      poolStockKg: sum("poolStockKg"),
      poolTransitKg: sum("poolTransitKg"),
      stockBeforeKg: sum("stockBeforeKg"),
      stockAllocatedKg: sum("stockAllocatedKg"),
      stockAfterKg: sum("stockAfterKg"),
      transitAllocatedKg: sum("transitAllocatedKg"),
      transitAllocations,
      transitEtaAt: transitAllocations.length
        ? transitAllocations.map((row) => row.etaAt).sort().slice(-1)[0]
        : "—",
      transitBufferHours: bufferHours.length ? Math.min(...bufferHours) : null,
      transitAvailableBeforeKg: sum("transitAvailableBeforeKg"),
      onTimeTransitAvailableKg: sum("onTimeTransitAvailableKg"),
      lateTransitAvailableKg: sum("lateTransitAvailableKg"),
      lateTransitLots: rows.flatMap((row) => row.lateTransitLots || []),
      quantityShortageKg: sum("quantityShortageKg"),
      spotShortageKg: sum("spotShortageKg"),
      spotReady: rows.every((row) => row.spotReady),
      timeOnlyShortage: rows.some((row) => row.timeOnlyShortage),
      allocatedKg: sum("allocatedKg"),
      shortageKg: sum("shortageKg"),
      rank: Math.max(...rows.map((row) => Number(row.rank) || 0)),
      ready: rows.every((row) => row.ready),
      transitRisk: rows.some((row) => row.transitRisk),
      purchaseDelayRisk: rows.some((row) => row.purchaseDelayRisk),
      purchaseBufferRisk: rows.some((row) => row.purchaseBufferRisk),
      status: worst.status,
      className: worst.className,
      allocationType: worst.allocationType,
    };
  }
  function xinlanYarnAllocation() {
    if (xinlanRenderMemo.alloc && xinlanRenderMemo.allocGen === xinlanRenderMemo.gen)
      return xinlanRenderMemo.alloc;
    const value = xinlanYarnAllocationCompute();
    xinlanRenderMemo.alloc = value;
    xinlanRenderMemo.allocGen = xinlanRenderMemo.gen;
    xinlanRenderMemoExpireSoon();
    return value;
  }
  function xinlanYarnAllocationCompute() {
    window.__cnt = window.__cnt || { alloc: 0, needAt: 0, gt: 0, base: 0 }; window.__cnt.alloc++;
    const pools = new Map(),
      allocations = new Map(),
      materialAllocations = new Map(),
      chainAllocationRows = new Map(),
      unknown = [],
      transitLots = xinlanYarnTransitLots();
    // 从上往下的滚动分配顺序＝页面链路顺序（含人工拖动后的顺序），而不是后端
    // 任务数组 E 的加载顺序 —— 那个顺序会随接口返回次序漂移，拖动保存后分配结果
    // 却一动不动，正是「改了顺序没重新分配」的根因。
    const pageRank = (() => {
      const rank = new Map();
      xinlanOverviewOrderedSchemes(Gt()).forEach((scheme) => {
        (scheme.chains || []).forEach((chain) => {
          if (!rank.has(chain.id)) rank.set(chain.id, rank.size);
        });
      });
      return rank;
    })();
    E.forEach((chain, fallbackIndex) => {
      const orderIndex = pageRank.has(chain.id)
        ? pageRank.get(chain.id)
        : pageRank.size + fallbackIndex;
      const base = xinlanYarnBase(chain);
      if (!base.known) {
        unknown.push({ chain, base, orderIndex });
        return;
      }
      xinlanYarnMaterialBases(base).forEach((materialBase) => {
        if (!pools.has(materialBase.key))
          pools.set(materialBase.key, {
            key: materialBase.key,
            spec: materialBase.spec,
            supplier: materialBase.supplier,
            initialStockKg: materialBase.grossStockKg ?? materialBase.availableStockKg,
            remainingKg: materialBase.grossStockKg ?? materialBase.availableStockKg,
            initialTransitKg: 0,
            remainingTransitKg: 0,
            transitLots: [],
            rows: [],
            items: [],
          });
        const pool = pools.get(materialBase.key);
        pool.items.push({ chain, base: materialBase, orderIndex, schemeId: Ft(chain) });
        if (!chainAllocationRows.has(chain.id)) chainAllocationRows.set(chain.id, []);
      });
    });
    // 共享池起点＝毛现货 − 池外预占。
    // 每条链路自带的 availableStockKg 已经扣过「除本单外的他人预占」，直接拿它当池，
    // 再让同一条链路按需求来领，同一笔纱就被扣两次；本缸三批合计 1,404.29kg 对
    // 毛现货 1,760kg 明明够，却会报出 328kg 缺口。池外预占＝某链路视角下的他人预占
    // 减去池内其他链路的合计需求。同组链路报出的「他人预占」并不一致（共享染色任务只被记到
    // 其中一条头上），取最大值＝报得最全的那条，避免漏扣池外占用。
    pools.forEach((pool) => {
      const grossKg = pool.items.length
        ? (pool.items[0].base.grossStockKg ?? pool.items[0].base.availableStockKg)
        : pool.initialStockKg;
      const totalDemandKg = pool.items.reduce((sum, item) => sum + item.base.demandKg, 0);
      const externalReservedKg = pool.items.length
        ? Math.max(
            0,
            ...pool.items.map(
              (item) =>
                grossKg -
                item.base.availableStockKg -
                Math.max(0, totalDemandKg - item.base.demandKg),
            ),
          )
        : 0;
      pool.initialStockKg = Math.max(0, grossKg - externalReservedKg);
      pool.remainingKg = pool.initialStockKg;
    });
    pools.forEach((pool) => {
      pool.transitLots = transitLots
        .filter((lot) => lot.key === pool.key && lot.confirmed)
        .map((lot) => ({ ...lot, remainingKg: lot.qtyKg }))
        .sort((a, b) => a.etaAt.localeCompare(b.etaAt));
      pool.initialTransitKg = pool.transitLots.reduce(
        (sum, lot) => sum + lot.qtyKg,
        0,
      );
      const sortRows = (left, right) =>
        left.orderIndex - right.orderIndex ||
        right.base.priority - left.base.priority ||
        String(xinlanEstimatedYarnNeedAt(left.chain)).localeCompare(String(xinlanEstimatedYarnNeedAt(right.chain))) ||
        left.chain.due.localeCompare(right.chain.due);
      const formalRows = pool.items
        .filter(
          (item) => xinlanYarnFormalChain(item.chain),
        )
        .sort(sortRows);
      const rollingRows = pool.items
        .filter(
          (item) =>
            !(xinlanYarnFormalChain(item.chain)),
        )
        .sort(sortRows);
      // formal 链：按顺位真实消耗共享池。此前每条 formal 链都拿整池判断「够不够」，
      // 于是 495+515+394=1,404kg 全从 1,076kg 的池里领也各自显示 0 缺口、
      // 分配后现货恒等于池初始量——超领在页面上完全看不见。
      let formalStockReservedKg = 0,
        formalStockRemaining = Math.max(0, pool.initialStockKg);
      [...formalRows].forEach((item, index) => {
        const stockBeforeKg = formalStockRemaining;
        const stockAllocatedKg = Math.min(item.base.demandKg, formalStockRemaining);
        formalStockRemaining = Math.max(0, formalStockRemaining - stockAllocatedKg);
        formalStockReservedKg += stockAllocatedKg;
        let pendingKg = Math.max(0, item.base.demandKg - stockAllocatedKg);
        const estimatedUseAt = xinlanEstimatedYarnNeedAt(item.chain);
        const useDate = xinlanParseDateTime(estimatedUseAt);
        const transitLotsBefore = pool.transitLots
          .filter((lot) => lot.remainingKg > 0 && (!lot.orderNo || lot.orderNo === item.chain.order))
          .map((lot) => ({
            poNo: lot.id,
            line: lot.line || "",
            etaAt: lot.etaAt,
            supplierStatus: lot.supplierStatus,
            delayed: !!lot.delayed,
            availableKg: lot.remainingKg,
          }));
        const onTimeTransitLots = transitLotsBefore.filter((lot) => {
          const eta = xinlanParseDateTime(lot.etaAt);
          return useDate && eta && eta <= useDate && !lot.delayed;
        });
        const lateTransitLots = transitLotsBefore.filter((lot) => {
          const eta = xinlanParseDateTime(lot.etaAt);
          return !useDate || !eta || eta > useDate;
        });
        const transitAvailableBeforeKg = transitLotsBefore.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const onTimeTransitAvailableKg = onTimeTransitLots.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const lateTransitAvailableKg = lateTransitLots.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const quantityShortageKg = Math.max(
          0,
          item.base.demandKg - stockAllocatedKg - transitAvailableBeforeKg,
        );
        const transitAllocations = [];
        pool.transitLots.forEach((lot) => {
          if (!pendingKg || !lot.remainingKg) return;
          if (lot.orderNo && lot.orderNo !== item.chain.order) return;
          const eta = xinlanParseDateTime(lot.etaAt);
          if (!useDate || !eta || eta > useDate || lot.delayed) return;
          const allocatedKg = Math.min(pendingKg, lot.remainingKg);
          if (!allocatedKg) return;
          lot.remainingKg -= allocatedKg;
          pendingKg -= allocatedKg;
          transitAllocations.push({
            poNo: lot.id,
            etaAt: lot.etaAt,
            supplierStatus: lot.supplierStatus,
            line: lot.line || "",
            allocatedKg,
          });
        });
        const transitAllocatedKg = transitAllocations.reduce(
          (sum, row) => sum + row.allocatedKg,
          0,
        );
        const allocatedKg = stockAllocatedKg + transitAllocatedKg;
        const shortageKg = Math.max(0, item.base.demandKg - allocatedKg);
        const latestTransitAt = transitAllocations.length
          ? transitAllocations
              .map((row) => row.etaAt)
              .sort()
              .slice(-1)[0]
          : "—";
        const latestTransitDate = xinlanParseDateTime(latestTransitAt);
        const transitBufferHours =
          useDate && latestTransitDate
            ? Math.round((useDate - latestTransitDate) / 36e5)
            : null;
        const supplyLead = xinlanYarnSupplyLeadConfig(),
          purchaseBufferRisk = transitAllocatedKg > 0 && transitBufferHours !== null && transitBufferHours < supplyLead.bufferDays * 24,
          purchaseDelayRisk = transitLotsBefore.some((row) => row.supplierStatus === "采购延期"),
          transitRisk = transitAllocatedKg > 0 && (transitBufferHours === null || transitBufferHours < 0 || purchaseBufferRisk) || purchaseDelayRisk;
        const formal =
          xinlanYarnFormalChain(item.chain);
        const spotShortageKg = Math.max(0, item.base.demandKg - stockAllocatedKg),
          spotReady = spotShortageKg === 0;
        const allocationType = formal
          ? spotReady
            ? "正式现货预占"
            : "正式供应约束"
          : transitAllocatedKg > 0
            ? "滚动采购保障测算"
            : stockAllocatedKg > 0
              ? "排产供应测算"
              : "未分配";
        const status = formal
          ? spotReady
            ? "已预占"
            : shortageKg === 0
              ? "采购保障"
              : purchaseDelayRisk ? "采购延期" : "供应待落实"
          : spotReady
            ? "现货满足"
            : shortageKg === 0
              ? "采购保障"
              : purchaseDelayRisk ? "采购延期" : "缺料";
        const className = spotReady || (shortageKg === 0 && !transitRisk) ? "ok" : "warn";
        const row = {
          chainId: item.chain.id,
          chainDisplayId: xinlanChainDisplayId(item.chain),
          schemeId: item.schemeId,
          order: item.chain.order,
          batchNo: xinlanChainBatchNo(item.chain),
          due: item.chain.due,
          estimatedUseAt,
          priority: item.base.priority,
          spec: item.base.spec,
          supplier: item.base.supplier,
          demandKg: item.base.demandKg,
          poolStockKg: pool.initialStockKg,
          poolTransitKg: pool.initialTransitKg,
          stockBeforeKg,
          stockAllocatedKg,
          stockAfterKg: formalStockRemaining,
          transitAllocatedKg,
          transitAllocations,
          transitEtaAt: latestTransitAt,
          transitBufferHours,
          transitAvailableBeforeKg,
          onTimeTransitAvailableKg,
          lateTransitAvailableKg,
          lateTransitLots,
          quantityShortageKg,
          spotShortageKg,
          spotReady,
          timeOnlyShortage:
            shortageKg > 0 && quantityShortageKg === 0 && lateTransitAvailableKg > 0,
          allocatedKg,
          afterKg: formalStockRemaining,
          shortageKg,
          rank: index + 1,
          formal,
          allocationType,
          ready: shortageKg === 0,
          transitRisk,
          purchaseDelayRisk,
          purchaseBufferRisk,
          status,
          className,
        };
        materialAllocations.set(`${item.chain.id}@@${pool.key}`, row);
        chainAllocationRows.get(item.chain.id).push(row);
        pool.rows.push(row);
      });
      // rolling 链：用 formal 链"应该消耗的量"之后的剩余池
      let stockRemaining = Math.max(0, pool.initialStockKg - formalStockReservedKg);
      [...rollingRows].forEach((item, index) => {
        const stockBeforeKg = stockRemaining;
        const stockAllocatedKg = Math.min(item.base.demandKg, Math.max(0, stockRemaining));
        stockRemaining = Math.max(0, stockRemaining - stockAllocatedKg);
        let pendingKg = Math.max(0, item.base.demandKg - stockAllocatedKg);
        const estimatedUseAt = xinlanEstimatedYarnNeedAt(item.chain);
        const useDate = xinlanParseDateTime(estimatedUseAt);
        const transitLotsBefore = pool.transitLots
          .filter((lot) => lot.remainingKg > 0 && (!lot.orderNo || lot.orderNo === item.chain.order))
          .map((lot) => ({
            poNo: lot.id,
            line: lot.line || "",
            etaAt: lot.etaAt,
            supplierStatus: lot.supplierStatus,
            delayed: !!lot.delayed,
            availableKg: lot.remainingKg,
          }));
        const onTimeTransitLots = transitLotsBefore.filter((lot) => {
          const eta = xinlanParseDateTime(lot.etaAt);
          return useDate && eta && eta <= useDate && !lot.delayed;
        });
        const lateTransitLots = transitLotsBefore.filter((lot) => {
          const eta = xinlanParseDateTime(lot.etaAt);
          return !useDate || !eta || eta > useDate;
        });
        const transitAvailableBeforeKg = transitLotsBefore.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const onTimeTransitAvailableKg = onTimeTransitLots.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const lateTransitAvailableKg = lateTransitLots.reduce(
          (sum, lot) => sum + lot.availableKg,
          0,
        );
        const quantityShortageKg = Math.max(
          0,
          item.base.demandKg - stockAllocatedKg - transitAvailableBeforeKg,
        );
        const transitAllocations = [];
        pool.transitLots.forEach((lot) => {
          if (!pendingKg || !lot.remainingKg) return;
          if (lot.orderNo && lot.orderNo !== item.chain.order) return;
          const eta = xinlanParseDateTime(lot.etaAt);
          if (!useDate || !eta || eta > useDate || lot.delayed) return;
          const allocatedKg = Math.min(pendingKg, lot.remainingKg);
          if (!allocatedKg) return;
          lot.remainingKg -= allocatedKg;
          pendingKg -= allocatedKg;
          transitAllocations.push({
            poNo: lot.id,
            etaAt: lot.etaAt,
            supplierStatus: lot.supplierStatus,
            line: lot.line || "",
            allocatedKg,
          });
        });
        const transitAllocatedKg = transitAllocations.reduce(
          (sum, row) => sum + row.allocatedKg,
          0,
        );
        const allocatedKg = stockAllocatedKg + transitAllocatedKg;
        const shortageKg = Math.max(0, item.base.demandKg - allocatedKg);
        const latestTransitAt = transitAllocations.length
          ? transitAllocations
              .map((row) => row.etaAt)
              .sort()
              .slice(-1)[0]
          : "—";
        const latestTransitDate = xinlanParseDateTime(latestTransitAt);
        const transitBufferHours =
          useDate && latestTransitDate
            ? Math.round((useDate - latestTransitDate) / 36e5)
            : null;
        const supplyLead = xinlanYarnSupplyLeadConfig(),
          purchaseBufferRisk = transitAllocatedKg > 0 && transitBufferHours !== null && transitBufferHours < supplyLead.bufferDays * 24,
          purchaseDelayRisk = transitLotsBefore.some((row) => row.supplierStatus === "采购延期"),
          transitRisk = transitAllocatedKg > 0 && (transitBufferHours === null || transitBufferHours < 0 || purchaseBufferRisk) || purchaseDelayRisk;
        const formal = xinlanYarnFormalChain(item.chain);
        const spotShortageKg = Math.max(0, item.base.demandKg - stockAllocatedKg),
          spotReady = spotShortageKg === 0;
        const allocationType = formal
          ? spotReady
            ? "正式现货预占"
            : "正式供应约束"
          : transitAllocatedKg > 0
            ? "滚动采购保障测算"
            : stockAllocatedKg > 0
              ? "排产供应测算"
              : "未分配";
        const status = formal
          ? spotReady
            ? "已预占"
            : shortageKg === 0
              ? "采购保障"
              : purchaseDelayRisk ? "采购延期" : "供应待落实"
          : spotReady
            ? "现货满足"
            : shortageKg === 0
              ? "采购保障"
              : purchaseDelayRisk ? "采购延期" : "缺料";
        const className = spotReady || (shortageKg === 0 && !transitRisk) ? "ok" : "warn";
        const row = {
          chainId: item.chain.id,
          chainDisplayId: xinlanChainDisplayId(item.chain),
          schemeId: item.schemeId,
          order: item.chain.order,
          batchNo: xinlanChainBatchNo(item.chain),
          due: item.chain.due,
          estimatedUseAt,
          priority: item.base.priority,
          spec: item.base.spec,
          supplier: item.base.supplier,
          demandKg: item.base.demandKg,
          poolStockKg: pool.initialStockKg,
          poolTransitKg: pool.initialTransitKg,
          stockBeforeKg,
          stockAllocatedKg,
          stockAfterKg: stockRemaining,
          transitAllocatedKg,
          transitAllocations,
          transitEtaAt: latestTransitAt,
          transitBufferHours,
          transitAvailableBeforeKg,
          onTimeTransitAvailableKg,
          lateTransitAvailableKg,
          lateTransitLots,
          quantityShortageKg,
          spotShortageKg,
          spotReady,
          timeOnlyShortage:
            shortageKg > 0 && quantityShortageKg === 0 && lateTransitAvailableKg > 0,
          allocatedKg,
          afterKg: stockRemaining,
          shortageKg,
          rank: index + 1 + formalRows.length,
          formal,
          allocationType,
          ready: shortageKg === 0,
          transitRisk,
          purchaseDelayRisk,
          purchaseBufferRisk,
          status,
          className,
        };
        materialAllocations.set(`${item.chain.id}@@${pool.key}`, row);
        chainAllocationRows.get(item.chain.id).push(row);
        pool.rows.push(row);
      });
      pool.remainingKg = stockRemaining;
      pool.remainingTransitKg = pool.transitLots.reduce(
        (sum, lot) => sum + lot.remainingKg,
        0,
      );
    });
    // 各物料池各自扣完现货/待到后再回聚成链路级条目：
    // `St()`、正式排产证据面板和明细里的测算审计读的都是链路级，逐物料行只喂面板表格。
    chainAllocationRows.forEach((rows, chainId) => {
      if (rows.length) allocations.set(chainId, xinlanYarnAggregateAllocation(rows));
    });
    unknown.forEach(({ chain, base }) =>
      allocations.set(chain.id, {
        chainId: chain.id,
        chainDisplayId: xinlanChainDisplayId(chain),
        schemeId: Ft(chain),
        order: chain.order,
        batchNo: xinlanChainBatchNo(chain),
        due: chain.due,
        estimatedUseAt: xinlanEstimatedYarnNeedAt(chain),
        priority: base.priority,
        spec: base.spec,
        supplier: base.supplier,
        demandKg: base.demandKg,
        poolStockKg: null,
        poolTransitKg: null,
        stockBeforeKg: null,
        stockAllocatedKg: null,
        stockAfterKg: null,
        transitAllocatedKg: null,
        transitAllocations: [],
        transitEtaAt: "—",
        transitAvailableBeforeKg: null,
        onTimeTransitAvailableKg: null,
        lateTransitAvailableKg: null,
        lateTransitLots: [],
        quantityShortageKg: null,
        timeOnlyShortage: false,
        allocatedKg: null,
        shortageKg: null,
        rank: null,
        formal: false,
        allocationType: "待同步",
        ready: false,
        transitRisk: false,
        purchaseDelayRisk: false,
        purchaseBufferRisk: false,
        status: "待同步",
        className: "warn",
      }),
    );
    return { pools, allocations, materialAllocations };
  }
  function xinlanAuthoritativeYarn(chain) {
    const row = window.XinlanReadinessBridge?.get(chain?.order, chain?.batchNo);
    const yarns = row?.yarns;
    if (!Array.isArray(yarns) || !yarns.length) return null;
    const sourcePlan = A.find(plan => Number(plan.backendTaskId) === Number(row.yarn_task_id));
    const share = sourcePlan ? xinlanMergeShareRatio(sourcePlan, chain) : 1;
    const sum = (key) => yarns.reduce((total, yarn) => total + Math.max(0, Number(yarn[key]) || 0), 0);
    const known = yarns.every(yarn => yarn.material_code && yarn.requirement_known && yarn.inventory_data_synced);
    const spotOf = yarn => Math.max(0, Number(yarn.spot_available_qty ?? (Number(yarn.net_available_qty || 0) - Number(yarn.inbound_qty || 0))) || 0);
    const spotGap = yarn => Math.max(0, Number(yarn.spot_shortage_qty ?? (Number(yarn.required_qty || 0) - spotOf(yarn))) || 0);
    const shortage = yarns.reduce((total, yarn) => total + ((yarn.has_spot_shortage ?? yarn.has_shortage) ? spotGap(yarn) : 0), 0) * share;
    const supplyShortage = yarns.reduce((total, yarn) => total + (yarn.has_shortage ? Math.max(0, Number(yarn.shortage_qty) || 0) : 0), 0) * share;
    const demand = sum("required_qty") * share, stock = yarns.reduce((total, yarn) => total + spotOf(yarn), 0);
    // 这里的 yarns 只来自后端就绪性，「是否已预占」以服务器任务锁状态为准。
    // 不能调 xinlanChainPlanned：它内部的 gt() 会反向触发织轴/钢筘资源校验，
    // 资源校验又通过 yarn getState 回到本函数，任务解锁后会形成无限递归。
    const planned = row.formally_scheduled === true
      || Boolean(chain?.linkedScheduled && xinlanChainLockedOnServer(chain));
    const status = !known ? "待同步" : supplyShortage > 0 ? "供应待落实" : shortage > 0 ? "采购保障" : planned ? "已预占" : "现货满足";
    const rate = known ? Math.min(100, demand ? Math.round(100 * stock / demand) : 100) : null;
    const inbound = sum("inbound_qty");
    return {
      known, demandKg: demand, stockAllocatedKg: stock, availableKg: stock + inbound,
      shortage, supplyShortage, preShortage: shortage, inTransitKg: inbound, purchaseGuardKg: inbound,
      rate, currentRate: rate, ready: known && !shortage, finalReady: known && !shortage,
      selectable: known, expected: inbound > 0, transitRisk: known && shortage > 0,
      purchaseDelayRisk: false, purchaseBufferRisk: false, status,
      className: known ? shortage ? "warn" : "ok" : "warn",
      spec: yarns.map(y => y.material_code).join("、"), specCount: yarns.length,
      materialRows: yarns.map(y => ({code: y.material_code, required: (Number(y.required_qty) || 0) * share})),
      latestAt: chain.yarnLatestAt || "—", estimatedUseAt: chain.yarnLatestAt || "—", etaAt: "—",
      supplier: "—", formal: planned, phase: planned ? "final" : "rolling", transitAllocations: [], source: "backend",
    };
  }
  // 纱线状态与织轴/钢筘资源校验互为输入：St() 要算最晚备齐时刻，而时刻依赖
  // “链路是否已排产” gt()；gt()→be()→ve()→织轴齐套校验又会经
  // XinlanPlanYarnBridge.getState 回到 St()。就绪性桥被清空（页面同步中、
  // 解锁后重新同步）时前面的短路失效，两层互相重入直到爆栈。
  // 深度>0 只回占位、不继续求解，外层这一次照常算完，环就此断开。
  let xinlanYarnStateDepth = 0;
  function xinlanPendingYarnState(chain) {
    return {
      known: false,
      phase: "rolling",
      rate: null,
      currentRate: null,
      demandKg: null,
      availableKg: null,
      stockAllocatedKg: null,
      inTransitKg: null,
      purchaseGuardKg: null,
      shortage: null,
      supplyShortage: null,
      preShortage: null,
      etaAt: "—",
      estimatedUseAt: "",
      latestAt: chain?.yarnLatestAt || "—",
      ready: false,
      finalReady: false,
      selectable: false,
      expected: false,
      transitRisk: false,
      purchaseDelayRisk: false,
      purchaseBufferRisk: false,
      status: "待同步",
      className: "warn",
      spec: "",
      specCount: 1,
      materialRows: [],
      supplier: "—",
      allocationType: "待同步",
    };
  }
  function St(chain) {
    const authoritative = xinlanAuthoritativeYarn(chain);
    if (authoritative) return authoritative;
    if (xinlanYarnStateDepth > 0) return xinlanPendingYarnState(chain);
    xinlanYarnStateDepth++;
    try {
      return xinlanYarnStateResolve(chain);
    } finally {
      xinlanYarnStateDepth--;
    }
  }
  function xinlanYarnStateResolve(chain) {
    const base = xinlanYarnBase(chain),
      allocation = xinlanYarnAllocation().allocations.get(chain.id);
    if (!base.known || !allocation)
      return {
        known: false,
        phase: "rolling",
        rate: null,
        currentRate: null,
        demandKg: base.demandKg,
        availableKg: null,
        stockAllocatedKg: null,
        inTransitKg: null,
        purchaseGuardKg: null,
        shortage: null,
        supplyShortage: null,
        preShortage: null,
        etaAt: "—",
        estimatedUseAt: xinlanEstimatedYarnNeedAt(chain),
        latestAt: chain.yarnLatestAt || xinlanEstimatedYarnNeedAt(chain) || "—",
        ready: false,
        finalReady: false,
        selectable: false,
        expected: false,
        transitRisk: false,
        purchaseDelayRisk: false,
        purchaseBufferRisk: false,
        status: "待同步",
        className: "warn",
        spec: base.spec,
        specCount: base.specCount || 1,
        materialRows: base.materialRows || [],
        supplier: base.supplier,
        allocationType: "待同步",
      };
    // 链路级需求/规格取分配汇总（全部原纱），只认主纱会让纬纱缺口不参与齐套判定。
    const rate = allocation.demandKg
      ? Math.round((100 * allocation.allocatedKg) / allocation.demandKg)
      : 100;
    return {
      known: true,
      phase: chain.yarnLatestAt ? "final" : "rolling",
      rate,
      currentRate: rate,
      demandKg: allocation.demandKg,
      availableKg: allocation.allocatedKg,
      stockAllocatedKg: allocation.stockAllocatedKg,
      inTransitKg: allocation.transitAllocatedKg,
      purchaseGuardKg: allocation.transitAllocatedKg,
      shortage: allocation.spotShortageKg,
      supplyShortage: allocation.shortageKg,
      preShortage: allocation.spotShortageKg,
      etaAt: allocation.transitEtaAt,
      estimatedUseAt: allocation.estimatedUseAt,
      latestAt: chain.yarnLatestAt || allocation.estimatedUseAt || xinlanEstimatedYarnNeedAt(chain) || "—",
      ready: allocation.ready,
      finalReady: allocation.ready,
      selectable: true,
      expected: allocation.transitAllocatedKg > 0,
      transitRisk: allocation.transitRisk,
      purchaseDelayRisk: !!allocation.purchaseDelayRisk,
      purchaseBufferRisk: !!allocation.purchaseBufferRisk,
      status: allocation.status,
      className: allocation.className,
      spec: allocation.spec || base.spec,
      specCount: Math.max(base.specCount || 1, allocation.materialCount || 1),
      materialRows: base.materialRows || [],
      supplier: base.supplier,
      poolStockKg: allocation.poolStockKg,
      poolTransitKg: allocation.poolTransitKg,
      beforeKg: allocation.stockBeforeKg,
      afterKg: allocation.stockAfterKg,
      rank: allocation.rank,
      allocationType: allocation.allocationType,
      formal: allocation.formal,
      transitAllocations: allocation.transitAllocations,
      transitAvailableBeforeKg: allocation.transitAvailableBeforeKg,
      onTimeTransitAvailableKg: allocation.onTimeTransitAvailableKg,
      lateTransitAvailableKg: allocation.lateTransitAvailableKg,
      lateTransitLots: allocation.lateTransitLots || [],
      quantityShortageKg: allocation.quantityShortageKg,
      timeOnlyShortage: !!allocation.timeOnlyShortage,
    };
  }
  function xinlanYarnTrialStatus(row) {
    return Number(row?.spotShortageKg || 0) === 0
      ? "现货满足"
      : row?.purchaseDelayRisk
        ? "采购延期"
        : Number(row?.shortageKg || 0) === 0
          ? "采购保障"
          : "缺料";
  }
  function xinlanPushTrialYarnWarnings(version) {
    if (!version?.successChainIds?.length) return null;
    // 一次上报共用同一份全局占用测算结果：原来逐链路走 St()，每条链路都要重算一遍池。
    const allocation = xinlanYarnAllocation();
    const demands = version.successChainIds
      .flatMap((chainId) => {
        const chain = E.find((row) => row.id === chainId);
        if (!chain) return [];
        const base = xinlanYarnBase(chain),
          aggregate = allocation.allocations.get(chain.id) || {},
          latestAt = chain.yarnLatestAt || aggregate.estimatedUseAt || xinlanEstimatedYarnNeedAt(chain) || "—";
        // 逐物料上报：桥侧条目键是（物料编码 × 链路号），只报主纱会让纬纱永远不进预警。
        return xinlanYarnMaterialBases(base).map((materialBase) => {
          const row =
            allocation.materialAllocations.get(`${chain.id}@@${materialBase.key}`) || aggregate;
          return {
            code: materialBase.materialCode,
            versionNo: version.versionNo,
            chainId: chain.id,
            orderNo: chain.order,
            batchNo: xinlanChainBatchNo(chain),
            product: chain.product,
            use: "计划原纱需求",
            qty: materialBase.demandKg,
            shortageKg: Number(row.spotShortageKg || 0),
            supplyShortageKg: Number(row.shortageKg || 0),
            status: xinlanYarnTrialStatus(row),
            plannedUseDate: String(latestAt).slice(0, 10),
            latestArrivalDate: String(latestAt).slice(0, 10),
          };
        });
      })
      .filter((row) => row && row.code && row.code !== "—");
    const result = window.XinlanYarnInventoryBridge?.upsertTrialDemands?.({
      versionNo: version.versionNo,
      runId: version.runId,
      demands,
    }) || { count: 0, shortageCount: 0 };
    version.yarnWarningPush = {
      at: xinlanExecutionNow(),
      count: Number(result.count || demands.length),
      shortageCount: Number(result.shortageCount || demands.filter((row) => row.shortageKg > 0).length),
    };
    return result;
  }
  function xinlanFormatYarnTime(value) {
    return value && value !== "—" ? String(value).replaceAll("-", "/") : "—";
  }
  function xinlanYarnTransitDetail(rows, quantityField) {
    if (!Array.isArray(rows) || !rows.length) return "无";
    return rows
      .map((row) => {
        const qty = Number(row[quantityField] ?? row.allocatedKg ?? row.availableKg) || 0;
        return `${row.poNo || "采购单"}${row.line ? `-${row.line}` : ""}${qty ? ` ${qty.toLocaleString()}kg` : ""}（计划${xinlanFormatYarnTime(row.etaAt)}到货）`;
      })
      .join("、");
  }
  function xinlanYarnSecondCheckMessage(yarn) {
    const demand = Number(yarn.demandKg) || 0,
      stock = Number(yarn.stockAllocatedKg) || 0,
      shortage = Math.max(0, Number(yarn.shortage) || demand - stock),
      latestAt = xinlanFormatYarnTime((yarn.latestAt && yarn.latestAt !== "—" ? yarn.latestAt : yarn.estimatedUseAt)),
      purchase = Number(yarn.purchaseGuardKg ?? yarn.inTransitKg) || 0,
      countedPurchase = xinlanYarnTransitDetail(yarn.transitAllocations, "allocatedKg");
    const netShortage = Math.max(0, Number(yarn.supplyShortage ?? yarn.shortage) || 0);
    return `原纱供应保障提示：${yarn.spec}需求${demand.toLocaleString()}kg；即时现货缺口${shortage.toLocaleString()}kg，采购保障后净缺口${netShortage.toLocaleString()}kg。采购保障${purchase.toLocaleString()}kg（${countedPurchase}）；未实际入库前不视为即时现货。系统允许排产并将${latestAt}设为最迟实际到仓节点，生产开工前须完成实际入库齐套。`;
  }
  function xt(e, t, a, s) {
    const i = j(a),
      n = W(i, e.duration),
      calendarRows = window.XinlanMasterData?.state?.calendarExceptions || [];
    return (
      !A.some(
        (e) =>
          !s.has(e.id) &&
          e.machine === t &&
          e.start &&
          i < W(j(e.start), e.duration) &&
          n > j(e.start),
      ) &&
      !I.some(
        (e) =>
          e.machine === t && i < W(j(e.start), e.duration) && n > j(e.start),
      ) &&
      !calendarRows.some((row) => {
        if (row.active === false || (row.machineId || row.machine) !== t) return false;
        const start = j(String(row.start || "").slice(0,10).replaceAll("/","-")),
          endBase = j(String(row.end || "").slice(0,10).replaceAll("/","-"));
        if (!start || !endBase) return false;
        const end = endBase <= start ? W(start,1) : endBase;
        return i < end && n > start;
      })
    );
  }
  // 本地排产器只按“天”分派时窗，必须同步清掉后端来源的精确甘特时间戳。
  // 否则关闭环冲突判定会拿“新日窗 + 旧分钟时间”两套口径混算，把首尾相接的
  // 合法时窗误判成硬冲突（正式排产假阻断的直接来源）。
  function xinlanApplyDaySlot(plan, slot, extra) {
    Object.assign(plan, slot, extra);
    delete plan.ganttStartAt;
    delete plan.ganttEndAt;
    delete plan.ganttDurationHours;
    return plan;
  }
  function xinlanToDate(value) {
    if (!value) return null;
    return value instanceof Date
      ? new Date(value.getTime())
      : j(String(value).slice(0, 10).replaceAll("/", "-"));
  }
  function xinlanWindowOverlap(startA, durationA, startB, durationB) {
    if (!startA || !startB) return false;
    const aStart = xinlanToDate(startA),
      aEnd = W(aStart, Number(durationA) || 0),
      bStart = xinlanToDate(startB),
      bEnd = W(bStart, Number(durationB) || 0);
    return aStart < bEnd && aEnd > bStart;
  }
  function xinlanMachineWindowBlockers(machines, fromValue, toValue, ignoreIds = new Set()) {
    const from = xinlanToDate(fromValue),
      to = xinlanToDate(toValue);
    if (!from || !to || !Number.isFinite(from.getTime()) || !Number.isFinite(to.getTime()) || to <= from) return "未形成设备等待区间";
    const rows = (machines || []).map((machine) => {
      const blockers = [];
      A.filter((plan) =>
        !ignoreIds.has(plan.id) &&
        plan.machine === machine.id &&
        plan.start &&
        from < W(j(plan.start), plan.duration) &&
        to > j(plan.start),
      ).forEach((plan) => blockers.push(`${plan.id}（${R(j(plan.start), true)}至${R(W(j(plan.start), plan.duration), true)}）`));
      I.filter((item) =>
        item.machine === machine.id &&
        from < W(j(item.start), item.duration) &&
        to > j(item.start),
      ).forEach((item) => blockers.push(`${item.label}（${R(j(item.start), true)}至${R(W(j(item.start), item.duration), true)}）`));
      if (machine.status === "maintain" && !blockers.length) blockers.push("设备当前处于故障/保养状态");
      return `${machine.name || machine.id}：${blockers.length ? blockers.join("、") : "该等待区间内无硬占用，延后主要来自方案批次顺序或倒排约束"}`;
    });
    return rows.length ? rows.join("；") : "未取得候选设备信息";
  }
  function xinlanExceptionImpactText(chain, issue) {
    const category = issue?.category || "联动失败";
    if (category === "交期风险") return `本批次无法在客户交期${String(chain.due || "—").replaceAll("-", "/")}前完成；本链路不保存设备时窗，也不占用原纱、织轴和钢筘。`;
    if (category === "织轴交接超时") return "染色完成时间晚于织轴最晚到位时间，织机按当前时窗无法开工；染色与织造任务整链回滚。";
    if (category === "到货时间不满足") return "采购总量可能足够，但分批计划到货晚于最迟实际到仓节点；允许正式排产，但形成红色物料风险并持续跟踪。";
    if (category === "原纱数量不足" || category === "物料不足") return "记录缺口并推送采购与库存预警；允许排产并形成最迟到仓约束，生产开工前必须完成实际齐套。";
    if (category === "固定工艺资源异常") return "工艺卡指定设备不可用，系统不能自动改线或换机；当前链路保持未排状态。";
    if (category === "资源不足" || category === "前置条件不足") return "锁定所需资源未完整满足，系统在生成正式时窗前阻断，不形成任何硬占用。";
    if (category === "状态冲突") return "链路已有执行状态，禁止覆盖原计划；必须通过受控变更或解锁流程处理。";
    return "异常链路未写入正式排产，染色与织造任务保持原状态。";
  }
  function xinlanExceptionRootCauseText(chain, issue, trace = {}) {
    if (trace.baseFeasibility && !trace.baseFeasibility.feasible) {
      const advance = trace.dyeAdvanceEvaluation,
        advanceText = advance?.advanceHours
          ? `系统已将染色较原建议前移${advance.advanceHours}小时，最早染色窗口从${advance.dyeAttempts?.[0]?.start || trace.baseFeasibility.earliestStart}开始`
          : `系统已从最早允许开工${advance?.earliestAllowedAt || trace.baseFeasibility.earliestStart}搜索染色窗口`,
        finishText = advance?.earliestFinishAt || trace.baseFeasibility.earliestFinishAt;
      return `${advanceText}，但资源实排最早仍只能在${finishText}完成，晚于客户交期${trace.baseFeasibility.dueAt}。因此不能只解释为织造冲突；染色前移已经尝试，剩余缺口来自染色、交接与织造的完整基础周期。`;
    }
    if (issue?.category === "交期风险" && Number(trace.weaveQueueHours) > 0)
      return `标准周期本身具备空间，但候选设备排队增加${Number(trace.weaveQueueHours)}小时，使预计完工越过客户交期。`;
    if (issue?.category === "织轴交接超时")
      return "染色实际完成与织轴准备时间晚于织造开工所要求的最晚到位时间，当前上下游窗口无法衔接。";
    if (issue?.category === "资源不足" || issue?.category === "前置条件不足")
      return "正式排产所需的工艺、物料或工装条件不完整，系统在写入设备时窗前主动阻断。";
    return issue?.reason || "当前方案未通过联动校验。";
  }
  function xinlanExceptionTimeSteps(chain, issue, trace = {}) {
    const base = trace.baseFeasibility,
      advance = trace.dyeAdvanceEvaluation;
    if (base && advance) {
      const dyeText = Array.isArray(advance.dyeAttempts) && advance.dyeAttempts.length
          ? advance.dyeAttempts.map((row) => `${row.taskId} / ${row.device} / ${String(row.start).replaceAll("-", "/")} 至 ${String(row.end).replaceAll("-", "/")}`).join("；")
          : "未找到可前移的染色窗口",
        weaveText = advance.weaveAttempt
          ? `${advance.weaveAttempt.taskId} / ${advance.weaveAttempt.device} / ${String(advance.weaveAttempt.start).replaceAll("-", "/")} 至 ${String(advance.weaveAttempt.end).replaceAll("-", "/")}`
          : "未找到完整织造窗口";
      return [
        { step: "1", item: "原建议/方案染色起点", value: base.requestedStartAt, explain: "仅作为原方案参考，不作为最早开工限制" },
        { step: "2", item: "染色前移搜索", value: dyeText, explain: advance.advanceHours ? `已自动前移${advance.advanceHours}小时，并在全厂兼容染色线中选择最早完整窗口` : `已从最早允许开工${advance.earliestAllowedAt}搜索全厂兼容染色线` },
        { step: "3", item: "染色完成与交接准备", value: `${advance.latestDyeFinishAt || base.dyeFinishAt} → ${advance.processEarliestWeaveAt || base.earliestWeaveAt}`, explain: `染色后按${base.handoverDays}天计入回轴、质检、转运和上轴准备` },
        { step: "4", item: "最早织造窗口", value: weaveText, explain: "从染色交接完成后搜索全厂兼容、跨车间和备用织机" },
        { step: "5", item: "资源实排最早完工", value: advance.earliestFinishAt || base.earliestFinishAt, explain: "已同时考虑染色前移、染色线占用、织轴交接和织机最早窗口" },
        { step: "6", item: "客户交期比较", value: base.dueAt, explain: advance.feasible ? "前移染色后可恢复交期" : `前移染色后仍晚约${advance.gapHours ?? base.gapHours}小时，判定交期风险` },
      ];
    }
    if (base)
      return [
        { step: "1", item: "最早允许开工", value: base.earliestStart, explain: "按当前计划基准日、工艺准备和急单等级确定" },
        { step: "2", item: "染色标准周期", value: `${base.dyeDays}天 → ${base.dyeFinishAt}`, explain: "采用工艺卡标准周期，结束时刻为计算节点" },
        { step: "3", item: "织轴交接准备", value: `${base.handoverDays}天 → ${base.earliestWeaveAt}`, explain: "包含回轴、质检、转运和上轴准备" },
        { step: "4", item: "织造标准周期", value: `${base.weaveDays}天 → ${base.earliestFinishAt}`, explain: "假设织机立即可用、无排队等待" },
        { step: "5", item: "客户交期比较", value: base.dueAt, explain: base.feasible ? "基础周期具备交期空间，需继续校验设备排队" : `零等待仍晚约${base.gapHours}小时，判定基础交期不可行` },
      ];
    const dyeText = Array.isArray(trace.dyeAttempts) && trace.dyeAttempts.length
      ? trace.dyeAttempts.map((row) => `${row.taskId} / ${row.device} / ${String(row.start).replaceAll("-", "/")} 至 ${String(row.end).replaceAll("-", "/")}`).join("；")
      : "未形成可用染色时窗";
    return [
      { step: "1", item: "尝试染色时窗", value: dyeText, explain: "在合法染色设备池内搜索完整连续窗口" },
      { step: "2", item: "染色交接节点", value: trace.handover || trace.latestDyeFinishAt || "待计算", explain: "自然日展示与实际计算节点分开记录" },
      { step: "3", item: "织轴最晚到位", value: trace.beamNeedAt || "待计算", explain: trace.beamReverseHours ? `由织造开工向前倒推${trace.beamReverseHours}小时` : "按工艺准备周期倒推" },
      { step: "4", item: "尝试织造时窗", value: trace.weaveAttempt ? `${trace.weaveAttempt.taskId} / ${trace.weaveAttempt.device} / ${String(trace.weaveAttempt.start).replaceAll("-", "/")} 至 ${String(trace.weaveAttempt.end).replaceAll("-", "/")}` : "未形成可用织造时窗", explain: Number.isFinite(Number(trace.weaveQueueHours)) ? `相对工艺最早开工等待${Number(trace.weaveQueueHours)}小时` : "在全厂兼容设备池中择优搜索" },
      { step: "5", item: "异常判定", value: issue?.category || "联动失败", explain: issue?.reason || "当前方案未通过联动校验" },
    ];
  }
  function xinlanParseMeasuredDateTime(value, fallbackEndOfDay = false) {
    if (!value || value === "—") return null;
    const match = String(value).match(/(\d{4})[\/-](\d{1,2})[\/-](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?/);
    if (!match) return null;
    const date = new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      match[4] === undefined ? (fallbackEndOfDay ? 23 : 0) : Number(match[4]),
      match[5] === undefined ? (fallbackEndOfDay ? 59 : 0) : Number(match[5]),
      0,
      0,
    );
    return Number.isFinite(date.getTime()) ? date : null;
  }
  function xinlanBatchDueMeasurement(chain, weave) {
    if (chain.linkedScheduled && weave?.start) {
      const timing = xinlanSchemeDeliveryTiming([weave], chain.due),
        finishValue = timing.finishText,
        diffDays = timing.buffer;
      return {
        finish: String(finishValue || "待测算").replaceAll("-", "/"),
        dueText: diffDays >= 0 ? `交期缓冲 ${diffDays}天` : `预计延期 ${Math.abs(diffDays)}天`,
        dueClass: diffDays >= 0 ? "ok" : "bad",
        measured: true,
      };
    }
    const issue = chain.linkedScheduleException,
      trace = issue?.details || {},
      advance = trace.dyeAdvanceEvaluation || {},
      base = trace.baseFeasibility || {},
      candidates = [
        advance.earliestFinishAt,
        trace.weaveFinishAt,
        base.earliestFinishAt,
      ],
      measuredFinish = candidates.find((value) => value && !/未找到|待测算|待计算|—/.test(String(value)));
    if (!measuredFinish)
      return { finish: "待测算", dueText: "尚未形成完整测算结果", dueClass: "warn", measured: false };
    const finishAt = xinlanParseMeasuredDateTime(measuredFinish),
      dueAt = xinlanDeliveryDeadline(base.dueAt || chain.due);
    let diffHours = Number.isFinite(Number(advance.gapHours))
      ? Number(advance.gapHours)
      : Number.isFinite(Number(base.gapHours))
        ? Number(base.gapHours)
        : finishAt && dueAt
          ? Math.round((finishAt - dueAt) / 36e5)
          : null;
    if (finishAt && dueAt) diffHours = Math.round((finishAt - dueAt) / 36e5);
    const dueText = diffHours === null
      ? "已完成交期测算"
      : diffHours > 0
        ? `延期${diffHours}小时`
        : diffHours < 0
          ? `提前${Math.abs(diffHours)}小时`
          : "按期完成";
    return {
      finish: String(measuredFinish).replaceAll("-", "/"),
      dueText,
      dueClass: diffHours !== null && diffHours > 0 ? "bad" : "ok",
      measured: true,
    };
  }
  function xinlanExceptionActions(chain, issue, trace = {}) {
    const baseImpossible = trace.baseFeasibility && !trace.baseFeasibility.feasible,
      category = issue?.category || "联动失败";
    if (baseImpossible)
      return [
        { priority: "AUTO", action: "已自动前移染色至最早合法窗口", condition: "全厂兼容染色线存在更早完整窗口", impact: trace.dyeAdvanceEvaluation?.advanceHours ? `较原方案提前${trace.dyeAdvanceEvaluation.advanceHours}小时，但仍未恢复交期` : "已从最早允许开工搜索，仍未恢复交期", approval: "系统自动完成" },
        { priority: "P1", action: "确认是否允许分批提前交付", condition: "客户接受部分数量先交", impact: "优先保障可按期完成的批次数量", approval: "计划员＋销售确认" },
        { priority: "P2", action: "申请急单工艺压缩或工序搭接", condition: "工艺与质量允许缩短标准周期", impact: "直接缩短基础生产周期", approval: "技术负责人授权" },
        { priority: "P3", action: "评估委外或外协产能", condition: "内部最早资源组合仍无法满足交期", impact: "新增并行产能，可能恢复交期", approval: "计划主管＋采购/外协" },
        { priority: "P4", action: "与客户协商调整交期", condition: "上述措施仍不可行", impact: "消除不可实现的承诺日期", approval: "销售负责人" },
      ];
    if (category === "交期风险" || category === "时间窗口不足" || category === "织轴交接超时")
      return [
        { priority: "P1", action: "对当前生产订单执行整方案重新优化", condition: "同订单存在多个批次或排队间隔", impact: "重新分配染色、织轴和织造连续窗口", approval: "计划员" },
        { priority: "P2", action: "启用同车间或跨车间兼容设备", condition: "非固定工艺且候选设备能力匹配", impact: "减少排队等待，改善预计完工时间", approval: "计划员；跨车间需车间确认" },
        { priority: "P3", action: "启用备用待机设备或增加班次", condition: "设备可启动且人员、工装同步满足", impact: "增加短期可用产能", approval: "计划主管＋车间主管" },
        { priority: "P4", action: "调整合缸组合或客户交期", condition: "资源扩展后仍无可行窗口", impact: "降低当前执行批次约束或修正承诺", approval: "计划主管＋销售/技术" },
      ];
    if (category === "原纱数量不足" || category === "到货时间不满足" || category === "物料不足")
      return [
        { priority: "P1", action: "核对现货、占用和采购保障量", condition: "库存或到货数据可能未同步", impact: "排除数据延迟造成的假缺口", approval: "仓库/采购确认" },
        { priority: "P2", action: "提前到货、跨仓调拨或补充采购", condition: "存在真实数量或时点缺口", impact: "补齐最迟到仓时间前的可用量", approval: "采购负责人" },
        { priority: "P3", action: "后移染色窗口并重新整体测算", condition: "交期仍有可调整空间", impact: "让采购保障量进入可计入范围", approval: "计划员" },
      ];
    return [
      { priority: "P1", action: "处理当前阻断项并重新测算", condition: issue?.reason || "前置条件未通过", impact: "恢复链路进入正式排产的资格", approval: "对应资源责任人" },
      { priority: "P2", action: "执行整方案冲突检查", condition: "阻断项可能影响其他批次", impact: "避免局部修复产生新的资源冲突", approval: "计划员" },
    ];
  }
  function Lt(e, t, s, i, n) {
    for (let d = 0; d < 45; d++) {
      const r = W(j(s), i ? -d : d);
      if (r < W(a, -2)) break;
      const availableSlots = [];
      for (const machine of t) {
        const duration = window.XinlanMasterData?.calculateDurationDays?.(e, machine, e.qty) || e.duration;
        const originalDuration=e.duration;e.duration=duration;
        const calendarAvailable=Array.from({length:Math.max(1,duration)},(_,offset)=>window.XinlanMasterData?.isMachineAvailableOn?.(machine,W(r,offset))!==false).every(Boolean);
        const available=calendarAvailable && xt(e, machine.id, H(r), n);
        e.duration=originalDuration;
        if (available) {
          const decision = window.XinlanAPSPolicy?.explainMachine(e, machine, t) || null;
          availableSlots.push({
            machine: machine.id,
            start: H(r),
            duration,
            apsMachineDecision: decision,
          });
        }
      }
      if (availableSlots.length) {
        const minDuration = Math.max(1, Math.min(...availableSlots.map((slot) => Number(slot.duration) || 1)));
        availableSlots.forEach((slot) => {
          const decision = slot.apsMachineDecision;
          if (!decision?.weights || !decision?.raw) return;
          const completionRaw = Math.round(minDuration / Math.max(1, Number(slot.duration) || 1) * 100),
            previousWeighted = Number(decision.weighted?.completion || 0),
            completionWeighted = Number((completionRaw * Number(decision.weights.completion || 0) / 100).toFixed(2));
          decision.raw.completion = completionRaw;
          decision.weighted.completion = completionWeighted;
          decision.performance = Number((Number(decision.performance || 0) - previousWeighted + completionWeighted).toFixed(2));
          decision.score = Number((100 - decision.performance).toFixed(2));
          decision.reasons = [`同日可用候选中预计工期${slot.duration}天，最早可完成得分${completionRaw}`, ...(decision.reasons || []).filter((text) => !String(text).startsWith("最早完成能力"))];
        });
        availableSlots.sort((left, right) => Number(left.apsMachineDecision?.score || 0) - Number(right.apsMachineDecision?.score || 0) || Number(left.duration || 0) - Number(right.duration || 0));
        return availableSlots[0];
      }
    }
    return i ? Lt(e, t, H(a), !1, n) : null;
  }
  function xinlanEarliestResourceSchedule(chain, dyes, weave, options = {}) {
    const ownTaskIds = new Set([...dyes.map((plan) => plan.id), weave?.id].filter(Boolean)),
      earliestDate = xinlanPlanningEarliestDate(chain, dyes, weave),
      suggestedDate = xinlanToDate(options.requestedDyeStart || options.dyeEarliest || chain.suggestedDyeStart),
      dyeAttempts = [],
      dyeCandidateAvailability = [];
    let latestDyeEnd = null;
    for (const dye of dyes) {
      const candidates = xinlanCandidateMachines(dye),
        usable = candidates.filter((machine) => machine.status !== "maintain"),
        availability = xinlanCandidateAvailabilityRows(dye, candidates, earliestDate, ownTaskIds);
      if (!usable.length) {
        dyeCandidateAvailability.push(...availability.map((row) => ({ ...row, taskId: dye.id })));
        return {
          feasible: false,
          earliestAllowedAt: `${R(earliestDate, true)} 08:00`,
          dyeAttempts,
          dyeCandidateAvailability,
          reason: `${dye.id}没有可参与自动排产的染色设备`,
        };
      }
      const slot = Lt(dye, usable, H(earliestDate), false, ownTaskIds);
      const selectedEnd = slot ? W(j(slot.start), slot.duration || dye.duration) : null;
      dyeCandidateAvailability.push(
        ...availability.map((row) => ({
          ...row,
          taskId: dye.id,
          selected: Boolean(slot && row.id === slot.machine),
        })),
      );
      if (!slot || !selectedEnd)
        return {
          feasible: false,
          earliestAllowedAt: `${R(earliestDate, true)} 08:00`,
          dyeAttempts,
          dyeCandidateAvailability,
          reason: `${dye.id}未来45天未找到完整染色窗口`,
        };
      dyeAttempts.push({
        taskId: dye.id,
        deviceId: slot.machine,
        device: me(slot.machine)?.name || slot.machine,
        start: slot.start,
        end: H(selectedEnd),
      });
      if (!latestDyeEnd || selectedEnd > latestDyeEnd) latestDyeEnd = selectedEnd;
    }
    if (!latestDyeEnd || !weave)
      return {
        feasible: false,
        earliestAllowedAt: `${R(earliestDate, true)} 08:00`,
        dyeAttempts,
        dyeCandidateAvailability,
        reason: "染色或织造任务不完整",
      };
    const processEarliestWeave = W(latestDyeEnd, 1),
      weaveCandidates = xinlanCandidateMachines(weave),
      usableWeaves = weaveCandidates.filter((machine) => machine.status !== "maintain"),
      weaveAvailability = xinlanCandidateAvailabilityRows(weave, weaveCandidates, processEarliestWeave, ownTaskIds),
      weaveSlot = usableWeaves.length
        ? Lt(weave, usableWeaves, H(processEarliestWeave), false, ownTaskIds)
        : null,
      weaveEnd = weaveSlot ? W(j(weaveSlot.start), weaveSlot.duration || weave.duration) : null,
      due = xinlanDeliveryDeadline(chain.due);
    const selectedDyeStart = dyeAttempts.length
        ? dyeAttempts.map((row) => j(row.start)).sort((left, right) => left - right)[0]
        : earliestDate,
      advanceHours = suggestedDate && selectedDyeStart < suggestedDate
        ? Math.max(0, Math.round((suggestedDate - selectedDyeStart) / 36e5))
        : 0,
      finishAt = weaveEnd ? new Date(weaveEnd) : null;
    if (finishAt) finishAt.setHours(18, 0, 0, 0);
    return {
      feasible: Boolean(weaveSlot && finishAt && due && finishAt <= due),
      earliestAllowedAt: `${R(earliestDate, true)} 08:00`,
      requestedDyeStartAt: suggestedDate ? `${R(suggestedDate, true)} 08:00` : "未指定",
      advanceHours,
      dyeAttempts,
      dyeCandidateAvailability,
      latestDyeFinishAt: `${R(latestDyeEnd, true)} 18:00`,
      processEarliestWeaveAt: `${R(processEarliestWeave, true)} 08:00`,
      weaveAttempt: weaveSlot
        ? {
            taskId: weave.id,
            deviceId: weaveSlot.machine,
            device: me(weaveSlot.machine)?.name || weaveSlot.machine,
            start: weaveSlot.start,
            end: H(weaveEnd),
          }
        : null,
      candidateAvailability: weaveAvailability.map((row) => ({
        ...row,
        selected: Boolean(weaveSlot && row.id === weaveSlot.machine),
      })),
      earliestFinishAt: finishAt ? `${R(finishAt, true)} 18:00` : "未找到织造窗口",
      dueAt: due ? `${R(due, true)} ${String(due.getHours()).padStart(2,"0")}:${String(due.getMinutes()).padStart(2,"0")}` : "—",
      gapHours: finishAt && due ? Math.max(0, Math.round((finishAt - due) / 36e5)) : null,
      reason: weaveSlot ? "已完成染色前移与全厂织机最早窗口搜索" : "全厂兼容织机中未找到完整连续窗口",
    };
  }
  function qt(e, options = {}) {
    const tasks = Ct(e),
      taskSnapshots = tasks.map((plan) => ({ p: plan, state: { ...plan } })),
      chainSnapshot = { ...e },
      ownTaskIds = new Set(tasks.map((plan) => plan.id)),
      weaves = xinlanChainWeaves(e),
      weave = weaves[0] || null,
      dyes = e.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
      precheck = xinlanChainPreScheduleCheck(e),
      runId = options.runId || `RUN-260716-${String(kt).padStart(2, "0")}`;
    const firstIssue = precheck.blockers[0] || precheck.blockingWarnings?.[0] || precheck.warnings[0];
    if (!precheck.runnable) {
      const reason = firstIssue
        ? `${firstIssue.label}：${firstIssue.status}`
        : "联动前置条件未满足";
      e.linkedScheduleException = {
        category: firstIssue?.key === "reed" ? "资源不足" : firstIssue?.key === "yarn" ? "物料不足" : "前置条件不足",
        reason,
        suggestion: firstIssue?.detail || "补齐前置条件后重新测算",
        at: xinlanExecutionNow(),
        runId,
        details: {
          checkItem: firstIssue?.label || "前置条件",
          checkStatus: firstIssue?.status || "未通过",
          checkDetail: firstIssue?.detail || "—",
        },
      };
      return {
        proposal: false,
        locked: false,
        reason,
        suggestion: e.linkedScheduleException.suggestion,
      };
    }
    if (tasks.some((plan) => "running" === plan.status)) {
      const reason = "链路已有开工任务，禁止重新联动排产";
      e.linkedScheduleException = {
        category: "状态冲突",
        reason,
        suggestion: "通过受控变更流程处理",
        at: xinlanExecutionNow(),
        runId,
      };
      return { proposal: false, locked: false, reason, suggestion: e.linkedScheduleException.suggestion };
    }
    const trace = {
      batchNo: xinlanChainBatchNo(e),
      order: e.order,
      mode: options.groupMode ? "方案整体优化" : "单链测算",
      triggerStage: "联动排产时窗计算",
      dyeAttempts: [],
      weaveAttempt: null,
      weaveCandidates: [],
      runId,
    };
    e.scheduleMeasuring = true;
    e.dueRisk = false;
    e.dueRiskReason = "";
    try {
      const baseFeasibility = xinlanBaseDueFeasibility(e, dyes, weave, options),
        fullFactoryCandidates = xinlanCandidateMachines(weave),
        dyeAdvanceEvaluation = xinlanEarliestResourceSchedule(e, dyes, weave, {
          requestedDyeStart: options.dyeEarliest || e.suggestedDyeStart,
        });
      trace.baseFeasibility = baseFeasibility;
      trace.dyeAdvanceEvaluation = dyeAdvanceEvaluation;
      trace.dyeCandidateAvailability = dyeAdvanceEvaluation.dyeCandidateAvailability || [];
      trace.weaveCandidates = fullFactoryCandidates.map((machine) => ({
        id: machine.id,
        name: machine.name,
        status: machine.status,
        statusText: xinlanMachineStatusText(machine),
        role: xinlanCandidateRole(weave, machine),
        width: xinlanMachineWidth(machine),
      }));
      trace.candidateAvailability = dyeAdvanceEvaluation.candidateAvailability || xinlanCandidateAvailabilityRows(
        weave,
        fullFactoryCandidates,
        baseFeasibility.earliestWeaveAt,
        ownTaskIds,
      );
      if (dyeAdvanceEvaluation.dyeAttempts?.length) trace.dyeAttempts = dyeAdvanceEvaluation.dyeAttempts;
      if (dyeAdvanceEvaluation.weaveAttempt) trace.weaveAttempt = dyeAdvanceEvaluation.weaveAttempt;
      if (!baseFeasibility.feasible) {
        trace.triggerStage = "染色前移与基础交期可行性判断";
        const advanceText = dyeAdvanceEvaluation.advanceHours
          ? `系统已把染色由${dyeAdvanceEvaluation.requestedDyeStartAt}前移${dyeAdvanceEvaluation.advanceHours}小时至最早可行窗口`
          : `系统已从最早允许开工${dyeAdvanceEvaluation.earliestAllowedAt || baseFeasibility.earliestStart}搜索染色窗口`;
        trace.timeExplanation = `${advanceText}；资源实排最早完工为${dyeAdvanceEvaluation.earliestFinishAt || baseFeasibility.earliestFinishAt}，客户交期为${baseFeasibility.dueAt}。按标准周期的零等待理论最早完工为${baseFeasibility.earliestFinishAt}。`;
        trace.weaveWaitReasons = dyeAdvanceEvaluation.candidateAvailability?.length
          ? dyeAdvanceEvaluation.candidateAvailability.map((row) => `${row.name}（${row.role}）：${row.usable ? `最早${String(row.earliestStart).replaceAll("-", "/")}，等待${Number(row.waitHours || 0)}小时` : row.status}；${row.reason}`).join("；")
          : "已检查全厂工艺兼容织机、同车间设备、跨车间设备及备用待机设备；没有可消除基础周期缺口的更早方案。";
        trace.dueRisk = true;
        trace.dueRiskReason = `最早完工${dyeAdvanceEvaluation.earliestFinishAt || baseFeasibility.earliestFinishAt}，晚于客户交期${baseFeasibility.dueAt}`;
        e.dueRisk = true;
        e.dueRiskReason = trace.dueRiskReason;
      }
      const existingPlanReusable =
        !options.forceReplan &&
        tasks.every(
          (plan) =>
            plan.start &&
            plan.machine &&
            !plan.conflict &&
            "maintain" !== me(plan.machine)?.status,
        );
      if (!existingPlanReusable) {
        if (options.groupMode) {
          const dyeBase = options.dyeEarliest || e.suggestedDyeStart || H(W(a, 1));
          for (const [dyeIndex, dye] of dyes.entries()) {
            let candidates = xinlanCandidateMachines(dye);
            if ("fixed" === dye.deviceMode && candidates[0] && "maintain" === candidates[0].status)
              throw new Error(`固定染色线 ${candidates[0].name} 当前故障或保养`);
            candidates = candidates.filter((machine) => "maintain" !== machine.status);
            if (!candidates.length) throw new Error(`${dye.id}的染色候选产线当前均不可用`);
            // 交期优先于同色连续：当前任务和尚未重算的本链路任务可忽略旧时窗，
            // 已经完成分配的兄弟染色批次必须参与占用校验。这样会先比较并行分线能否
            // 提前整单最晚染色完工，只有不影响交期与下游衔接时才保留同线连续。
            const dyeIgnoreIds = new Set([
              dye.id,
              ...weaves.map((plan) => plan.id),
              ...dyes.slice(dyeIndex + 1).map((plan) => plan.id),
            ]);
            const slot = Lt(dye, candidates, dyeBase, false, dyeIgnoreIds);
            if (!slot) throw new Error(`${dye.id}在候选染色线中无法获得可用时间窗口`);
            xinlanApplyDaySlot(dye, slot, {
              deviceConfirmed: true,
              deviceSource: "fixed" === dye.deviceMode ? "固定工艺线路" : "联动排产系统推荐·交期优先",
            });
            trace.dyeAttempts.push({
              taskId: dye.id,
              device: me(dye.machine)?.name || dye.machine,
              start: dye.start,
              end: K(dye),
            });
          }
          const latestDyeEnd = dyes.map((dye) => W(j(dye.start), dye.duration)).sort((x, y) => y - x)[0];
          const earliestWeave = [
            options.weaveEarliest ? j(options.weaveEarliest) : null,
            W(latestDyeEnd, 1),
          ].filter(Boolean).sort((x, y) => y - x)[0];
          trace.weaveAttempts = [];
          for (const [branchIndex, branch] of weaves.entries()) {
            let weaveCandidates = xinlanCandidateMachines(branch);
            if (branch === weave) trace.weaveCandidates = weaveCandidates.map((machine) => ({ id: machine.id, name: machine.name, status: machine.status, statusText: xinlanMachineStatusText(machine), role: xinlanCandidateRole(branch, machine), width: xinlanMachineWidth(machine) }));
            if ("fixed" === branch.deviceMode && weaveCandidates[0] && "maintain" === weaveCandidates[0].status)
              throw new Error(`固定织机 ${weaveCandidates[0].name} 当前故障或保养`);
            weaveCandidates = weaveCandidates.filter((machine) => "maintain" !== machine.status);
            if (!weaveCandidates.length) throw new Error(`${branch.order}/${branch.id}织造候选设备当前均不可用`);
            // 同一合缸链路内，染色任务与当前/尚未计算的织造分支可忽略旧时窗；
            // 已完成分配的织造分支必须参与占用校验，避免多个订单分支落在同一织机同一时窗。
            const branchIgnoreIds = new Set([
              ...dyes.map((plan) => plan.id),
              branch.id,
              ...weaves.slice(branchIndex + 1).map((plan) => plan.id),
            ]);
            const weaveSlot = Lt(branch, weaveCandidates, H(earliestWeave), false, branchIgnoreIds);
            if (!weaveSlot) throw new Error(`${branch.order}/${branch.id}织造设备池在目标时窗内无可用时间`);
            xinlanApplyDaySlot(branch, weaveSlot, {
              deviceConfirmed: true,
              deviceSource: "fixed" === branch.deviceMode ? "固定工艺线路" : "联动排产系统推荐",
            });
            trace.weaveAttempts.push({ taskId: branch.id, order: branch.order, device: me(branch.machine)?.name || branch.machine, start: branch.start, end: K(branch) });
          }
          // 织机窗口确定后，将染色向后贴近织造开工，目标交接缓冲控制在2—24小时。
          for (const [dyeIndex, dye] of dyes.entries()) {
            const candidates = xinlanCandidateMachines(dye).filter((machine) => machine.status !== "maintain");
            const earliestBranchStart = weaves.map((plan) => j(plan.start)).sort((left, right) => left - right)[0];
            const latestDyeStart = H(W(earliestBranchStart, -(Number(dye.duration) || 1) - 1));
            // 准时化倒排时不能忽略已经重新分配完成的兄弟染色任务，否则多个批次会被
            // 重新压回同一条首选产线、甚至重叠同一时窗。未处理兄弟任务仅忽略其旧时窗。
            const jitIgnoreIds = new Set([
              dye.id,
              ...weaves.map((plan) => plan.id),
              ...dyes.slice(dyeIndex + 1).map((plan) => plan.id),
            ]);
            const jitSlot = Lt(dye, candidates, latestDyeStart, true, jitIgnoreIds);
            if (jitSlot) {
              xinlanApplyDaySlot(dye, jitSlot, {
                deviceConfirmed: true,
                deviceSource: "fixed" === dye.deviceMode ? "固定工艺线路" : "联动排产系统推荐·交期优先准时化倒排",
              });
              const traceRow = trace.dyeAttempts.find((row) => row.taskId === dye.id);
              const nextTrace = { taskId: dye.id, device: me(dye.machine)?.name || dye.machine, start: dye.start, end: K(dye), strategy: "贴近织造开工倒排" };
              if (traceRow) Object.assign(traceRow, nextTrace);
              else trace.dyeAttempts.push(nextTrace);
            }
          }
          if (dyes.length > 1) {
            const selectedDyeLines = [...new Set(dyes.map((plan) => plan.machine).filter(Boolean))];
            const parallel = selectedDyeLines.length > 1;
            trace.dyeAllocationObjective = parallel
              ? `交期优先并行分线：${selectedDyeLines.map((id) => me(id)?.name || id).join("、")}，用于缩短整单最晚染色完工并扩大织造交接缓冲`
              : "同线连续仅在不推迟整单最晚染色完工、不压缩织造交接缓冲且不增加交期风险时采用";
            if (parallel) {
              dyes.forEach((plan) => {
                if (plan.deviceMode !== "fixed") plan.deviceSource = "联动排产系统推荐·交期优先并行分线";
              });
            }
          }
          trace.weaveAttempt = trace.weaveAttempts?.[0] || null;
        } else {
          trace.weaveAttempts = [];
          for (const [branchIndex, branch] of weaves.entries()) {
            let weaveCandidates = xinlanCandidateMachines(branch);
            if (branch === weave) trace.weaveCandidates = weaveCandidates.map((machine) => ({ id: machine.id, name: machine.name, status: machine.status, statusText: xinlanMachineStatusText(machine), role: xinlanCandidateRole(branch, machine), width: xinlanMachineWidth(machine) }));
            if ("fixed" === branch.deviceMode && weaveCandidates[0] && "maintain" === weaveCandidates[0].status)
              throw new Error(`固定织机 ${weaveCandidates[0].name} 当前故障或保养`);
            weaveCandidates = weaveCandidates.filter((machine) => "maintain" !== machine.status);
            if (!weaveCandidates.length) throw new Error(`${branch.order}/${branch.id}织造候选设备当前均不可用`);
            const branchDue = j(branch.due || e.due),
              fallbackStart = H(W(branchDue, -branch.duration - 2)),
              branchIgnoreIds = new Set([
                ...dyes.map((plan) => plan.id),
                branch.id,
                ...weaves.slice(branchIndex + 1).map((plan) => plan.id),
              ]),
              weaveSlot = Lt(branch, weaveCandidates, branch.suggestedStart || e.suggestedWeaveStart || fallbackStart, true, branchIgnoreIds) || Lt(branch, weaveCandidates, H(a), false, branchIgnoreIds);
            if (!weaveSlot) throw new Error(`${branch.order}/${branch.id}织造设备池在目标时窗内无可用时间`);
            xinlanApplyDaySlot(branch, weaveSlot, { deviceConfirmed: true, deviceSource: "fixed" === branch.deviceMode ? "固定工艺线路" : "联动排产系统推荐" });
            trace.weaveAttempts.push({ taskId: branch.id, order: branch.order, device: me(branch.machine)?.name || branch.machine, start: branch.start, end: K(branch) });
          }
          trace.weaveAttempt = trace.weaveAttempts[0] || null;
          for (const dye of dyes) {
            let candidates = xinlanCandidateMachines(dye);
            if ("fixed" === dye.deviceMode && candidates[0] && "maintain" === candidates[0].status)
              throw new Error(`固定染色线 ${candidates[0].name} 当前故障或保养`);
            candidates = candidates.filter((machine) => "maintain" !== machine.status);
            if (!candidates.length) throw new Error(`${dye.id}的染色候选产线当前均不可用`);
            const earliestBranchStart = weaves.map((plan) => j(plan.start)).sort((left, right) => left - right)[0];
            const slot = Lt(dye, candidates, H(W(earliestBranchStart, -dye.duration - 1)), true, ownTaskIds);
            if (!slot) throw new Error(`${dye.id}在候选染色线中无法于织造开工前完成`);
            xinlanApplyDaySlot(dye, slot, {
              deviceConfirmed: true,
              deviceSource: "fixed" === dye.deviceMode ? "固定工艺线路" : "联动排产系统推荐",
            });
            trace.dyeAttempts.push({
              taskId: dye.id,
              device: me(dye.machine)?.name || dye.machine,
              start: dye.start,
              end: K(dye),
            });
          }
        }
      }
      tasks.forEach((plan) => {
        plan.status = "scheduled";
        plan.conflict = false;
        plan.taskStage = "scheduled";
      });
      const latestDyeEnd = dyes.map((dye) => W(j(dye.start), dye.duration)).sort((x, y) => y - x)[0],
        earliestWeave = weaves.map((plan) => j(plan.start)).sort((x, y) => x - y)[0],
        handoverMinutes = Math.max(0, ...dyes.map((dye) => xinlanHandoverPolicy(dye).totalMinutes).filter((value) => Number.isFinite(value))),
        beamNeedMoment = new Date(earliestWeave.getTime() - handoverMinutes * 6e4),
        earliestDyeStart = dyes.map((dye) => j(dye.start)).sort((x, y) => x - y)[0],
        yarnLatestMoment = xinlanChainWarpingWindow(e).preparationStart,
        weaveFinish = weaves.map((plan) => K(plan)).sort().at(-1);
      e.beamNeedAt = xinlanFormatGanttDateTime(beamNeedMoment).replaceAll("/", "-");
      const beamOutput = xinlanChainBeamOutput(e);
      e.handover = beamOutput ? xinlanFormatGanttDateTime(beamOutput).replaceAll("/", "-") : "待确认";
      e.buffer = beamOutput ? Math.round((beamNeedMoment - beamOutput) / 36e5) : null;
      e.status = e.buffer !== null && e.buffer >= 0 && !trace.dueRisk ? "normal" : "risk";
      e.stage = "scheduled";
      e.yarnLatestAt = yarnLatestMoment || "";
      trace.beamNeedAt = e.beamNeedAt;
      trace.handover = e.handover;
      trace.bufferHours = e.buffer;
      trace.due = e.due;
      trace.weaveFinish = weaveFinish;
      trace.latestDyeFinishAt = xinlanFormatGanttDateTime(latestDyeEnd);
      trace.dyeDisplayRule = "任务时窗使用实际开始与结束时间，交接时间读取工艺参数和织造工序配置";
      trace.weaveStartAt = xinlanFormatGanttDateTime(earliestWeave);
      trace.weaveFinishAt = xinlanFormatGanttDateTime(j(weaveFinish));
      trace.beamReverseHours = handoverMinutes / 60;
      const processEarliestWeave = new Date(latestDyeEnd.getTime() + handoverMinutes * 6e4);
      trace.processEarliestWeaveAt = xinlanFormatGanttDateTime(processEarliestWeave);
      trace.weaveQueueHours = Math.max(0, Math.round((earliestWeave - processEarliestWeave) / 36e5));
      trace.dyeToBeamHours = e.buffer;
      trace.candidateAvailability = xinlanCandidateAvailabilityRows(
        weave,
        xinlanCandidateMachines(weave),
        processEarliestWeave,
        ownTaskIds,
      ).map((row) => ({ ...row, selected: row.id === weave.machine }));
      trace.weaveWaitReasons = trace.candidateAvailability
        .map((row) => `${row.name}（${row.role}）：${row.usable ? `最早${String(row.earliestStart).replaceAll("-", "/")}，等待${Number(row.waitHours || 0)}小时` : row.status}；${row.reason}`)
        .join("；");
      trace.bufferPolicy = e.buffer <= 24 ? "目标缓冲2—24小时" : e.buffer <= 48 ? "缓冲偏大，需关注占轴" : "缓冲超过48小时，应重新优化染色时窗";
      trace.timeExplanation = `织轴最晚到位时间由织造开工${trace.weaveStartAt}向前倒推${trace.beamReverseHours}小时得到${e.beamNeedAt}；染色页面显示的是占用自然日，实际交接节点为${e.handover}。当前${trace.bufferPolicy}。`;
      if (e.buffer < 0)
        throw new Error(`织轴预计晚到${Math.abs(e.buffer)}小时，无法满足织造开工`);
      const lateBranches = weaves.filter((plan) => j(K(plan)) > j(plan.due || e.due));
      if (lateBranches.length) {
        trace.dueRisk = true;
        trace.dueRiskReason = lateBranches.map((plan) => `${plan.order}/${plan.batchNo || plan.id}预计完工${K(plan).replaceAll("-", "/")}晚于交期${String(plan.due || e.due).replaceAll("-", "/")}`).join("；");
        e.dueRisk = true;
        e.dueRiskReason = trace.dueRiskReason;
        e.status = "risk";
      }
      const trialMode = options.trialMode !== false;
      const yarn = St(e);
      if (!yarn.known) throw new Error("原纱库存主数据未同步，无法完成正式排产供给测算");
      // 排产阶段以“最迟到仓”作为供应约束，当前现货不足不阻断排产；生产开工前再校验实际齐套。
      e.yarnTransitRisk = !!yarn.transitRisk;
      e.yarnTransitAllocatedKg = yarn.inTransitKg || 0;
      e.yarnTransitEtaAt = yarn.etaAt || "—";
      e.yarnTrialShortageKg = Number(yarn.shortage || 0);
      e.yarnTrialSupplyShortageKg = Number(yarn.supplyShortage || 0);
      e.yarnTrialStatus = Number(yarn.preShortage || 0) === 0 ? "现货满足" : yarn.purchaseDelayRisk ? "采购延期" : Number(yarn.supplyShortage || 0) === 0 ? "采购保障" : "缺料";
      const resourceIssues = ft(e)
        .items.filter((item) => {
          if (trialMode && item.name === "物料") return !item.known;
          return !item.known || !item.ready;
        })
        .map((item) => `${item.name}：${item.detail}`);
      if (resourceIssues.length) throw new Error(resourceIssues.join("；"));
      tasks.forEach((plan) => {
        plan.status = trialMode ? "scheduled" : "locked";
        plan.risk = Boolean(trace.dueRisk || e.yarnTrialSupplyShortageKg > 0 || e.yarnTransitRisk);
        plan.taskStage = trialMode ? "trialScheduled" : "linkedScheduled";
        plan.linkedScheduleRunId = runId;
        plan.planVersionNo = options.planVersionNo || "";
        plan.softReserved = trialMode;
        plan.hardReserved = !trialMode;
      });
      e.stage = trialMode ? "trialScheduled" : "linkedScheduled";
      e.trialScheduled = trialMode;
      e.planConfirmed = false;
      e.linkedScheduled = !trialMode;
      e.softReserved = trialMode;
      e.yarnSoftReservedAt = trialMode ? xinlanExecutionNow() : "";
      e.yarnAllocatedAt = trialMode ? "" : xinlanExecutionNow();
      e.trialScheduledAt = trialMode ? xinlanExecutionNow() : "";
      e.linkedScheduledAt = trialMode ? "" : xinlanExecutionNow();
      e.linkedScheduleRunId = runId;
      e.planVersionNo = options.planVersionNo || "";
      e.scheduleTrace = trace;
      delete e.scheduleMeasuring;
      delete e.linkedScheduleException;
      return { proposal: true, planned: true, trial: trialMode, locked: !trialMode, adjusted: !existingPlanReusable, trace };
    } catch (error) {
      taskSnapshots.forEach((snapshot) => Object.assign(snapshot.p, snapshot.state));
      Object.keys(e).forEach((key) => {
        if (!(key in chainSnapshot)) delete e[key];
      });
      Object.assign(e, chainSnapshot);
      const message = error.message || "联动排产失败",
        fixedIssue = /固定织机|固定染色线/.test(message),
        yarnTimeIssue = message.includes("【到货时间不满足】"),
        yarnQtyIssue = message.includes("【数量不足】"),
        dueIssue = /晚于客户交期|交期风险|逾期/.test(message),
        beamIssue = /织轴预计晚到|无法满足织造开工/.test(message),
        timeWindowIssue = /时间窗口|可用时间|无法于织造开工前完成|目标时窗/.test(message),
        category = yarnTimeIssue
          ? "到货时间不满足"
          : yarnQtyIssue
            ? "原纱数量不足"
            : fixedIssue
              ? "固定工艺资源异常"
              : dueIssue
                ? "交期风险"
                : beamIssue
                  ? "织轴交接超时"
                  : timeWindowIssue
                    ? "时间窗口不足"
                    : /钢筘|织轴|设备/.test(message)
                      ? "资源不足"
                      : "联动校验失败";
      const suggestion = fixedIssue
        ? "固定工艺设备不自动更换；先重新优化本订单批次顺序，确需换机或换线时发起工艺线路变更"
        : yarnTimeIssue
          ? "后移染色时窗至采购保障量到货并完成入库后，或协调采购提前到货；调整后重新执行整方案测算"
          : yarnQtyIssue
            ? `当前采购保障量已计入，仍需补充${Math.max(0, Number(St(e).shortage) || 0).toLocaleString()}kg合格现货、采购或跨仓调拨后重新测算`
            : dueIssue
              ? trace.baseFeasibility && !trace.baseFeasibility.feasible
                ? "零等待条件下基础周期仍超过交期；优先确认分批提前交付、急单工艺压缩或工序搭接，再评估委外，仍不可行时协商调整客户交期"
                : "优先重新优化整张生产订单的批次顺序并压缩设备排队；仍无法满足时，查看全厂兼容织机、备用设备、增加班次或调整客户交期"
              : beamIssue
                ? "提前染色、后移织造或更换织机时窗；若存在固定线路，需通过授权工艺变更处理"
                : timeWindowIssue
                  ? "优先重新优化当前生产订单全部批次顺序；仍不可行时再查看替代设备或调整合缸方案"
                  : "处理阻断资源后重新执行方案级联动排产";
      e.linkedScheduleException = {
        category,
        reason: message,
        suggestion,
        at: xinlanExecutionNow(),
        runId,
        details: trace,
        actions: xinlanExceptionActions(e, { category, reason: message }, trace),
      };
      e.linkedScheduleRunId = runId;
      return { proposal: false, locked: false, reason: message, suggestion, trace };
    }
  }
  function Mt(e = "all") {
    return "exceptions" === e
      ? E.filter(
          (e) =>
            e.linkedScheduleException && St(e).selectable && "locked" !== gt(e),
        )
      : E.filter((e) => wt.has(e.id) && St(e).selectable && "locked" !== gt(e));
  }
  function Pt() {
    // 总览同步期间只保留加载态。织轴基准、车间任务等异步回调可能各自
    // 触发 Pt()；此时提前重绘会对全部方案重复做风险计算，造成首屏跳变
    // 和大数据量页面卡顿，最终绘制统一由 xinlanFinishOverviewSyncIfReady() 触发。
    if ("overview" === d && xinlanOverviewSyncActive) {
      xinlanUpdateGanttAdjustControls();
      return;
    }
    xinlanInvalidateCandidateCache();
    if ("overview" === d) {
      we();
      ce();
    } else {
      // 头部统计必须按当前车间口径重算：只在总览模式调用会让车间页永远
      // 残留进入前的旧数字（例如把两车间总数当成织造已排产数）。
      we();
      Ce();
      Se();
      xe();
      qe();
    }
    xinlanUpdateGanttAdjustControls();
  }
  (e("selectReadyChainsBtn") &&
    e("selectReadyChainsBtn").addEventListener("click", () => {
      const e = E.filter(
          (e) => St(e).selectable && "locked" !== gt(e) && !e.linkedScheduled,
        ),
        t = e.length > 0 && e.every((e) => wt.has(e.id));
      (e.forEach((e) => (t ? wt.delete(e.id) : wt.add(e.id))),
        ce(),
        he(t ? "已取消选择" : "已选择全部可进入联动测算的链路", "success"));
    }),
    document.addEventListener(
      "click",
      (e) => {
        const t = e.target.closest?.("[data-go-mode]"),
          a = t?.closest?.("[data-chain-row]"),
          s = a?.dataset.chainRow;
        t &&
          s &&
          (e.preventDefault(),
          e.stopImmediatePropagation(),
          le(t.dataset.goMode, t.dataset.order, s));
      },
      !0,
    ),
    e("poolSearch").addEventListener("input", () => {
      (Ce(), Se());
    }),
    document.querySelectorAll(".pool-status-pill").forEach((button) =>
      button.addEventListener("click", () => {
        const status = button.dataset.poolStatus || "";
        e("poolStatus").value = status;
        document.querySelectorAll(".pool-status-pill").forEach((item) =>
          item.classList.toggle("active", item === button),
        );
        Ce();
        Se();
      }),
    ),
    e("poolStatus").addEventListener("change", () => {
      (Ce(), Se());
    }),
    e("poolWorkshop").addEventListener("change", () => {
      e("ganttWorkshop").value = e("poolWorkshop").value;
      (Ce(), Se(), xe(), planPager().reset(), qe());
    }),
    e("ganttWorkshop").addEventListener("change", () => {
      e("poolWorkshop").value = e("ganttWorkshop").value;
      (Ce(), Se(), xe(), planPager().reset(), qe());
    }),
    e("enterGanttAdjustBtn")?.addEventListener("click", xinlanEnterGanttAdjustMode),
    e("saveGanttAdjustBtn")?.addEventListener("click", xinlanOpenGanttImpactReview),
    e("undoGanttAdjustBtn")?.addEventListener("click", xinlanUndoGanttStep),
    e("redoGanttAdjustBtn")?.addEventListener("click", xinlanRedoGanttStep),
    e("restoreGanttAdjustBtn")?.addEventListener("click", xinlanRestoreAllGanttDrafts),
    e("ganttAdjustHistoryBtn")?.addEventListener("click", xinlanShowGanttAdjustHistory),
    e("exitGanttAdjustBtn")?.addEventListener("click", xinlanExitGanttAdjustMode),
    e("selectAll").addEventListener("change", (e) => {
      (ke().forEach((t) => (e.target.checked ? M.add(t.id) : M.delete(t.id))),
        Ce(),
        Se());
    }),
    e("lockBtn").addEventListener("click", Ve),
    e("unlockBtn").addEventListener("click", Ge),
    e("autoScheduleBtn").addEventListener("click", () =>
      "overview" === d
        ? Et("all")
        : (function () {
            const e = A.filter((e) => $e(e) && "unscheduled" === e.status).sort(
              (e, t) => t.priority - e.priority || e.due.localeCompare(t.due),
            );
            if (!e.length) return void he("当前没有待排产批次");
            let t = 0;
            (e.forEach((e) => {
              const s = D.filter(
                (t) =>
                  fe(t) && t.workshop === e.workshop && "maintain" !== t.status,
              );
              let i = null;
              for (const t of s) {
                for (let s = 0; s < 28; s++) {
                  const n = { ...e, machine: t.id, start: H(W(a, s)) };
                  if (!Le(n)) {
                    i = { m: t, start: n.start };
                    break;
                  }
                }
                if (i) break;
              }
              i &&
                ((e.machine = i.m.id),
                (e.start = i.start),
                (e.status = "scheduled"),
                (e.conflict = !1),
                t++);
            }),
              he(
                `辅助排程完成：成功安排 ${t} 个${"dye" === d ? "染色" : "织造"}批次，未移动已锁定计划`,
                "success",
              ),
              Pt());
          })(),
    ),
    e("conflictBtn").addEventListener("click", () => Xe(!0)),
    e("handleConflictBtn").addEventListener("click", () => Xe(!0)),
    e("onlyRiskBtn").addEventListener("click", () => {
      ((f = !f),
        (e("onlyRiskBtn").textContent = f ? "查看全部" : "仅看风险"),
        e("onlyRiskBtn").classList.toggle("primary", f),
        planPager().reset(),
        Pt());
    }),
    e("syncBtn").addEventListener("click", async function () {
      let syncResult;
      const selectedOrderNo = O.find((order) => order.id === l)?.order || "";
      try {
        // 当前订单和批次数量由系统订单数据加载。
        syncResult = await window.XinlanBackend?.productionBatches?.sync();
        // 同步接口当前执行本地数据库重载，成功后立即刷新页面订单，避免继续显示旧原型数据。
        await xinlanReloadProductionOrdersKeepSelection(selectedOrderNo);
      } catch (error) {
        he(error instanceof Error ? error.message : "生产订单同步失败", "error");
        return;
      }
      ((r = "pending"), ce(), (P = new Date().toLocaleString("zh-CN", { hour12: false })));
      const t = B.map((e, t) => {
          const a = O.find((t) => t.order === e.order),
            s = a?.techCard;
          return `<tr><td>${t + 1}</td><td><b style="color:#2f7bff">${e.order}</b></td><td>${F(e.product)}</td><td style="text-align:right">${e.qty.toLocaleString()} 米</td><td>${e.due}</td><td>${e.route}</td><td>${s ? `<div class="sync-tech-card">${s.cardNo}</div><div class="sync-tech-sub">${s.version} · ${s.processName} · ${s.isFixedProcess ? "固定工艺" : "非固定工艺"}</div>` : '<span style="color:#f56c6c">未绑定</span>'}</td><td><span class="sync-review-state">待批次处理</span></td><td>${a ? `<button class="sync-review-btn" data-sync-review-id="${a.id}">查看订单与工艺</button>` : "进入批次处理区"}</td></tr>`;
        }).join("") || '<tr><td colspan="9" class="sync-empty">暂无生产订单</td></tr>',
        a = T.map(
          (e, t) =>
            `<tr><td>${t + 1}</td><td><b>${e.order}</b></td><td>${e.field}</td><td><span class="sync-change-old">${e.old}</span></td><td><span class="sync-change-new">${e.next}</span></td><td class="sync-impact">${e.impact}</td></tr>`,
        ).join(""),
        s = N.map(
          (e, t) =>
            `<tr><td>${t + 1}</td><td><b>${e.order}</b></td><td class="sync-skip">${e.reason}</td><td>未进入计划池，不进入批次处理与排产建链流程</td></tr>`,
        ).join("");
      (Je(
        "生产订单同步结果",
        `<div class="sync-summary-grid"><div class="sync-summary-card"><div class="sync-summary-label">本次读取生产订单</div><div class="sync-summary-value blue">${B.length}</div></div><div class="sync-summary-card"><div class="sync-summary-label">新增待批次处理订单</div><div class="sync-summary-value green">${B.filter((order) => order.status === "待建链").length}</div></div><div class="sync-summary-card"><div class="sync-summary-label">更新已有订单</div><div class="sync-summary-value orange">${T.length}</div></div><div class="sync-summary-card"><div class="sync-summary-label">无需更新</div><div class="sync-summary-value gray">0</div></div><div class="sync-summary-card"><div class="sync-summary-label">业务规则跳过</div><div class="sync-summary-value red">${N.length}</div></div></div><div class="sync-info-strip"><span><b>同步结果：</b>当前展示的是已同步生产订单；暂无外部变更和跳过记录。</span><span>完成时间：${P}</span></div><div class="sync-tabs"><button class="sync-tab active" data-sync-tab="new">已同步订单 ${B.length}</button><button class="sync-tab" data-sync-tab="updated">外部变更 ${T.length}</button><button class="sync-tab" data-sync-tab="skipped">规则跳过 ${N.length}</button></div><div class="sync-pane active" data-sync-pane="new"><div class="sync-table-wrap"><table class="sync-table" style="min-width:1120px"><thead><tr><th style="width:4%">序号</th><th style="width:11%">生产订单</th><th style="width:15%">产品</th><th style="width:10%">剩余未排</th><th style="width:10%">交期</th><th style="width:11%">工艺路线</th><th style="width:18%">技术部绑定工艺卡</th><th style="width:11%">处理状态</th><th>操作</th></tr></thead><tbody>${t}</tbody></table></div></div><div class="sync-pane" data-sync-pane="updated"><div class="sync-table-wrap"><table class="sync-table"><thead><tr><th style="width:6%">序号</th><th style="width:14%">生产订单</th><th style="width:14%">变更字段</th><th style="width:17%">原值</th><th style="width:17%">新值</th><th>对排产影响</th></tr></thead><tbody>${a || '<tr><td colspan="6" class="sync-empty">暂无 ERP/PLM 变更记录</td></tr>'}</tbody></table></div></div><div class="sync-pane" data-sync-pane="skipped"><div class="sync-table-wrap"><table class="sync-table"><thead><tr><th style="width:8%">序号</th><th style="width:20%">生产订单</th><th style="width:25%">跳过原因</th><th>处理结果</th></tr></thead><tbody>${s || '<tr><td colspan="4" class="sync-empty">暂无外部同步跳过记录</td></tr>'}</tbody></table></div></div>`,
        () => !0,
        "关闭",
      ),
        e("modalBox").classList.add("sync-wide"),
        (e("modalCancel").style.display = "none"),
        document.querySelectorAll("[data-sync-tab]").forEach((e) =>
          e.addEventListener("click", () => {
            (document
              .querySelectorAll("[data-sync-tab]")
              .forEach((t) => t.classList.toggle("active", t === e)),
              document
                .querySelectorAll("[data-sync-pane]")
                .forEach((t) =>
                  t.classList.toggle(
                    "active",
                    t.dataset.syncPane === e.dataset.syncTab,
                  ),
                ));
          }),
        ),
        document.querySelectorAll("[data-sync-review-id]").forEach((e) =>
          e.addEventListener("click", () => {
            ((l = e.dataset.syncReviewId), (r = "pending"), Fe(), ce());
          }),
        ));
    }),
    e("exportBtn").addEventListener("click", () => {
      const versionNo = apsCurrentVersion?.versionNo || "未生成版本",
        lifecycle = apsCurrentVersion ? xinlanVersionStateText(apsCurrentVersion.state) : "未下发",
        e = [
        "计划版本,生命周期状态,批次号,生产订单,产品分类,颜色,数量,车间,机台,计划开工,计划完工,交期,状态",
      ];
      // t.id 是数据库任务主键（DB-TASK-xxxx），不是生产批次号；页面显示的是
      // xinlanBatchDisplay(batch_no)，导出必须走同一个格式化口径才能对上。
      const mergeMembersOf = (row) =>
        (row.mergeMembers || []).filter((member) => member.order && member.batchNo);
      // 产品分类是产品主数据属性（xinlan_product.product_category），缺就是缺，
      // 不拿产品型号顶替，否则这一列分不清「有分类」和「没同步到」。
      const productCell = (order) =>
        O.find((item) => item.order === order)?.productCategory || "分类待维护";
      const pushRow = (row, batchNo, order, qty) =>
        e.push(
          [
            versionNo,
            lifecycle,
            batchNo,
            order,
            productCell(order),
            row.color,
            qty,
            row.workshop,
            me(row.machine)?.name || "",
            row.start,
            K(row),
            row.due,
            J(row),
          ]
            .map((cell) => `"${String(cell).replaceAll('"', '""')}"`)
            .join(","),
        );
      A.forEach((t) => {
        const members = mergeMembersOf(t);
        if (members.length > 1) {
          // 合缸共享任务覆盖多个生产批次，按批次拆成多行，与未合缸链路同形态；
          // 数量取该成员在缸内的份额，份额缺失时退回整缸任务量。
          members.forEach((member) =>
            pushRow(t, xinlanBatchDisplay(member.batchNo), member.order, member.shareQuantity || t.qty),
          );
          return;
        }
        pushRow(t, xinlanBatchDisplay(t.batchNo || t.split || t.id), t.order, t.qty);
      });
      const t = new Blob(["\ufeff" + e.join("\n")], {
          type: "text/csv;charset=utf-8",
        }),
        s = document.createElement("a");
      ((s.href = URL.createObjectURL(t)),
        (s.download = `鑫兰染织联动计划排产_${versionNo}_${H(a)}.csv`),
        s.click(),
        URL.revokeObjectURL(s.href),
        he(`${lifecycle}计划已导出；文件已标记计划版本`, "success"));
    }),
    e("prevBtn").addEventListener("click", () => {
      ((s = W(s, -7)), xe());
    }),
    e("nextBtn").addEventListener("click", () => {
      ((s = W(s, 7)), xe());
    }),
    e("todayBtn").addEventListener("click", () => {
      ((s = new Date(a)), xe());
    }),
    document.querySelectorAll(".toggle-btn").forEach((t) =>
      t.addEventListener("click", () => {
        (document
          .querySelectorAll(".toggle-btn")
          .forEach((e) => e.classList.remove("active")),
          t.classList.add("active"),
          (n = t.dataset.view),
          e("ganttView").classList.toggle("hidden", "gantt" !== n),
          e("tableView").classList.toggle("hidden", "table" !== n));
      }),
    ),
    (e("drawerClose").onclick = e("drawerCancel").onclick = Ke),
    e("drawerMask").addEventListener("click", (t) => {
      t.target === e("drawerMask") && Ke();
    }),
    e("drawerPrimary").addEventListener("click", () => {
      if ("relatedScheme" === y?.type) return void Qe(y);
      const e = A.find((e) => e.id === y);
      e &&
        ("locked" === e.status
          ? (M.clear(), M.add(e.id), Ke(), Ge())
          : "unscheduled" === e.status
            ? (Ye(e.id), Ke())
            : (M.clear(), M.add(e.id), Ke(), Ve()));
    }),
    (e("modalClose").onclick = e("modalCancel").onclick = Fe),
    e("modalMask").addEventListener("click", (t) => {
      t.target === e("modalMask") && Fe();
    }),
    e("modalConfirm").addEventListener("click", async () => {
      if (!g || xinlanModalSaving) return;
      const callback = g, button = e("modalConfirm");
      xinlanModalSaving = true;
      button.disabled = true;
      try {
        const result = await callback();
        xinlanModalSaving = false;
        if (result === true && g === callback) Fe();
      } catch (error) {
        he(`操作未保存：${error.message}`, "danger");
      } finally {
        xinlanModalSaving = false;
        button.disabled = false;
      }
    }));
  (e("helpBtn").addEventListener("click", function () {
    (Je(
      "染织联动计划排产操作帮助",
      '<div class="help-tabs"><button class="help-tab active" data-help-tab="operation">操作帮助</button><button class="help-tab" data-help-tab="scheduleStep">排产结论 STEP</button><button class="help-tab" data-help-tab="batchRule">排单、尾量与历史规则</button><button class="help-tab" data-help-tab="scheduleLogic">排产逻辑</button></div>\n<div class="help-pane active" data-help-pane="operation"><div class="help-list">\n  <div class="help-item"><b>1. 同步订单与确认方案</b><p>同步订单后核对 ERP 数量、交期及技术工艺卡。在拆合缸方案页确认后，系统直接生成染色任务、织轴需求单和织造任务，无需再次点击生成链路。</p></div>\n  <div class="help-item"><b>2. 固定容量拆批</b><p>单批容量是固定值，不是范围值。正常批次必须等于固定容量，本次排单数量除以固定容量后的余数识别为尾量，不进行均衡拆批。方案确认前可删除不需要生产的建议批次；删除后，相应数量移回未排范围，系统重新合计本次排单数量、连续生成批次号，并刷新尾量与合缸推荐。删除后可使用标题栏“撤销上次删除”；“恢复初始方案”可恢复进入本轮时的排单数量和单批容量，再按当前候选池重新计算。尾量处理区固定保留5个选项；无尾量时自动选择“无尾量，按当前批次生产”，其余选项置灰。</p></div>\n  <div class="help-item"><b>3. 批量联动排产</b><p>计划员勾选原纱预校验通过的链路后点击“联动排产”，系统按批次计算，并将成功结果同步写入染色与织造甘特图。</p></div>\n  <div class="help-item"><b>4. 继续排单</b><p>一轮方案确认后，如果仍有无批次号未排数，订单显示“继续排单”。下一轮只能使用无批次号未排数，不能重复使用候选池尾量。</p></div>\n  <div class="help-item"><b>5. 车间甘特人工调整</b><p>染色与织造车间页默认处于浏览模式。计划员点击“调整计划”后，可按30分钟粒度移动任务、拉伸时长或更换兼容设备；可连续调整多条任务，并使用撤销、重做和恢复原计划。点击“确认调整”后统一执行整条生产批次的设备、纱线、织轴、钢筘、工序衔接和交期校验，硬约束冲突时整批不提交，风险约束可提示后确认。MES已下发任务需有权限人员填写原因后解锁；生产中、已完成任务完全只读。已确认人工计划成为新的正式计划，历史版本仅在调整记录中追溯。</p></div>\n</div></div>\n<div class="help-pane" data-help-pane="scheduleStep"><div class="help-rule-grid"><div class="help-rule-card"><span>完整流程</span><b>STEP 1 → STEP 7</b></div><div class="help-rule-card"><span>正式排产前</span><b>检查并确认可排产条件</b></div><div class="help-rule-card"><span>正式排产后</span><b>锁定资源并进入MES执行</b></div></div><div class="help-list">\n  <div class="help-item"><b>STEP 1｜待检查</b><p>尚未生成可检查的生产批次或排产链路。需要先完成拆合缸方案确认并生成染色、织轴和织造任务链路。</p></div>\n  <div class="help-item"><b>STEP 2｜前置检查</b><p>检查工艺、任务、原纱、设备、织轴、钢筘、任务时窗和资源占用。硬约束未满足时显示“不可排产”；仅存在可确认风险时，进入下一步风险确认。</p></div>\n  <div class="help-item"><b>STEP 3｜排产准备</b><p>根据前置检查结果显示“可排产”“有风险可排产／风险确认”或“部分可排产”。计划员只可选择满足正式排产条件的链路执行排产。</p></div>\n  <div class="help-item"><b>STEP 4｜正式排产</b><p>系统计算染色、织轴交接和织造时窗，并对机台、织轴等资源形成硬锁定，钢筘按规格数量形成穿综＋织造＋周转时窗硬预占。可能显示“已排产”“部分已排产”或“已排产异常”。</p></div>\n  <div class="help-item"><b>STEP 5｜MES下发</b><p>正式排产完成后进入MES下发与回执阶段。可能显示“待下发MES”“MES下发中”“已下发MES”“MES部分失败”“MES下发失败”或“MES已撤回”。</p></div>\n  <div class="help-item"><b>STEP 6｜生产中</b><p>MES已返回开工或报工记录，当前方案进入生产执行。生产中链路不再重复执行正式排产前置检查，只监控设备、物料、进度和MES执行异常。</p></div>\n  <div class="help-item"><b>STEP 7｜已完成</b><p>当前方案内全部生产任务均已完成，可查看实际完工、资源释放和执行记录。</p></div>\n  <div class="help-item"><b>流程说明</b><p>正常顺序为：待检查 → 前置检查 → 可排产／风险确认 → 已排产 → MES下发 → 生产中 → 已完成。若某一步出现硬阻断，系统停留在对应阶段并展示具体原因，处理后再重新执行。</p></div>\n</div></div>\n<div class="help-pane" data-help-pane="batchRule"><div class="help-rule-grid"><div class="help-rule-card"><span>数量守恒</span><b>订单量 = 已锁 + 未排 + 候选池</b></div><div class="help-rule-card"><span>下一轮可排</span><b>仅无批次号未排数</b></div><div class="help-rule-card"><span>确认结果</span><b>自动建链并写历史</b></div></div><div class="help-list">\n  <div class="help-item"><b>1. 尾量处理选项始终可见</b><p>尾量可与候选批次合缸、独立生产、进入合缸候选池或进入未排数。“进入未排数”固定显示但只允许计划员人工选择，系统永不将其作为推荐项；本轮无尾量时保持禁用并提示无需处理。</p></div>\n  <div class="help-item"><b>2. 合缸优先推荐</b><p>无论是否部分先排，系统都先搜索满足规格、颜色、工艺、交期与容量条件的合缸候选；存在候选时优先推荐合缸。没有候选时，才根据' + xinlanSmallQtyThreshold().toLocaleString() + '米规划阈值和交期紧迫度推荐进入候选池或独立生产。</p></div>\n  <div class="help-item"><b>3. 全局候选匹配、拟方案与交期优先</b><p>系统同时遍历已确认候选池尾量和其他订单未确认方案中的拟尾量，按规格、颜色、染色工艺、' + xinlanMergeDueWindowDays() + '天交期差和固定容量筛选。系统可随状态变化重新判断最佳推荐，但页面候选方案首次生成后固定使用方案A、B、C等编号，并始终按字母顺序展示，不因预确认或推荐变化上下移动。默认展示前三个方案，其余方案通过“更多方案”展开；当前选择、预确认就绪或系统推荐位于方案D以后时自动展开，确保关键方案不被隐藏。选中“拟PC-XX / 预选方案”后，可在右侧抽屉预确认来源方案；预确认只保存一条单向占用关系，不生成链路、不增加已锁数量、不写有效历史。来源订单会优先自动选中包含当前订单的对应合缸方案；双方固定容量差超过20%且超过1,500米、合缸超容量或工艺条件不满足时，自动回退“进入合缸候选池”。该自动选择不是反向预占，撤销预确认后恢复来源订单原选择。切换或浏览其他方案不会自动撤销已建预方案；最终采用时一次性转为正式并生成双方链路，最终未采用时必须明确撤销后才能确认其他方案。</p></div>\n  <div class="help-item"><b>4. 批次号规则</b><p>确认前为拟批次号。正常生产、独立生产、合缸或进入候选池后正式占号；进入未排数则撤销拟号。下一轮从当前最大正式批次号加一开始。</p></div>\n  <div class="help-item"><b>5. 多轮方案</b><p>每次确认形成独立轮次。确认前未排、本次申请排单、实际建链、确认后未排、尾量去向及链路编号均保存为不可覆盖的方案快照。</p></div>\n  <div class="help-item"><b>6. 尾量长期显示</b><p>进入候选池的正式尾量批次在“尾量批次”页签长期保留。被其他订单合缸后只更新为“已合缸”并补充合缸对象、合缸单和链路，不从记录中删除。</p></div>\n  <div class="help-item"><b>7. 订单链路历史</b><p>“订单链路历史”按轮次展示有效确认方案。后续预占、合缸、转独立生产和作废作为事件追加，不覆盖原始确认快照；作废记录保留以便审计。</p></div>\n  <div class="help-item"><b>8. 事务校验</b><p>批次正式化、任务建链、三类数量更新和历史写入必须同时成功。任一步失败整轮回滚，禁止出现数量已扣但链路未生成的情况。</p></div>\n</div></div>\n<div class="help-pane" data-help-pane="scheduleLogic"><article class="help-logic-doc">\n  <p class="help-logic-lead"><strong>系统将订单、时间窗口和资源放在一起进行全局联动优化。</strong></p>\n  <h3>正确的排产逻辑</h3>\n  <p>当存在多条待排订单或链路时，系统应一次性纳入本轮计算，综合考虑：</p>\n  <ul>\n    <li>客户交期、优先级、订单数量；</li>\n    <li>已锁计划和冷冻期；</li>\n    <li>工艺卡及固定生产线路；</li>\n    <li>原纱现货、采购保障量及最迟到仓时间；</li>\n    <li>染色设备能力和可用日历；</li>\n    <li>织轴编号、轴型、绑定车间、目标织机兼容、未来释放和交接周期；</li>\n    <li>钢筘工艺规格、库存数量及占用时窗；</li>\n    <li>织机能力、门幅、设备日历；</li>\n    <li>染色、织轴交接、织造的前后衔接；</li>\n    <li>同订单多批次连续性；</li>\n    <li>同色连续生产和换线、改机成本。</li>\n  </ul>\n  <p>然后<strong>同时确定</strong>：</p>\n  <pre>哪些订单先排\n每个订单分配到哪些批次\n使用哪条染色线\n染色安排在哪个时窗\n使用哪些具体织轴编号\n使用哪种钢筘规格及其时窗容量\n使用哪台织机\n织造安排在哪个时窗</pre>\n  <p>不能先把订单逐条排完，再看剩余资源，否则容易出现前面的订单占用了关键窗口，导致后面多个订单逾期。</p>\n\n  <h3>优化目标的优先顺序</h3>\n  <p>建议采用分层目标，而不是把所有目标简单相加。</p>\n\n  <h4>第一层：硬约束必须满足</h4>\n  <p>包括：</p>\n  <ul>\n    <li>工序顺序正确；</li>\n    <li>工艺与设备匹配；</li>\n    <li>固定线路不得自动变更；</li>\n    <li>原纱编码、需求与供给数据必须完整；已知数量缺口形成最迟到仓风险，生产开工前必须实际齐套；</li>\n    <li>织轴按具体编号从染色开始预占，不能重复占用，执行延期时保留原计划并形成红色资源冲突；钢筘按产品绑定规格，以同时织机数计算需求，并校验穿综＋织造＋下机周转时窗内的数量容量；</li>\n    <li>设备时间不能冲突；</li>\n    <li>正式排产但未下发MES的计划可在车间甘特“调整模式”中受控修改；MES已下发任务需有权限人员填写原因解锁后调整；生产中、已完成任务不可移动；</li>\n    <li>染色完成后才能交接织轴；</li>\n    <li>织轴必须完成染色成为满轴，并进入上织机流程后才能开始织造；了机后经过周转缓冲才重新成为空轴。</li>\n  </ul>\n  <p>违反硬约束的方案直接淘汰。</p>\n\n  <h4>第二层：尽最大可能满足交期</h4>\n  <p>核心目标不是只满足“订单条数”，而是综合考虑：</p>\n  <pre>最大化按期完成的订单数量\n最大化按期完成的生产数量\n最大化高优先级订单的按期完成率\n最小化总逾期时间\n最小化最大单笔逾期时间</pre>\n  <p>例如，一个低优先级订单提前两天，与三个急单全部逾期相比，系统应允许适当后移低优先级订单，从而保障更多急单按期完成。</p>\n  <p>但这种调整必须在允许的优先级规则和人工权限范围内进行。</p>\n\n  <h4>第三层：在交期尽量满足的前提下选择更优资源</h4>\n  <p>这时再比较资源方案：</p>\n  <ul>\n    <li>更合适的染色线；</li>\n    <li>更连续的染色窗口；</li>\n    <li>更少等待的织轴交接；</li>\n    <li>目标织造时窗内钢筘规格数量可用；</li>\n    <li>更早可用且效率更高的织机；</li>\n    <li>更少换色和改机；</li>\n    <li>更少中间等待；</li>\n    <li>更均衡的设备负荷。</li>\n  </ul>\n  <p>因此“最优资源”不是单独看设备效率最高，而是看它对<strong>整个订单集合</strong>的影响。</p>\n  <p>例如：</p>\n  <pre>织机A效率更高，但要等4天；\n织机B效率略低，但明天可以开机。</pre>\n  <p>若使用织机B可以保证订单交期，织机B才是当前全局方案中的最优选择。</p>\n\n  <h3>固定工艺和非固定工艺要区别处理</h3>\n  <h4>固定工艺</h4>\n  <p>工艺卡指定：</p>\n  <ul>\n    <li>染色线；</li>\n    <li>织机；</li>\n    <li>织轴类型；</li>\n    <li>钢筘规格。</li>\n  </ul>\n  <p>系统不能重新选择设备，只能优化：</p>\n  <ul>\n    <li>批次顺序；</li>\n    <li>染色时窗；</li>\n    <li>织轴交接；</li>\n    <li>织造时窗。</li>\n  </ul>\n  <p>固定设备没有可行窗口时，系统应提示：</p>\n  <blockquote>固定线路下无可行排产方案。</blockquote>\n  <p>需要在系统设置修改固定工艺映射并发布新规则版本，排产页面不能临时越过。</p>\n\n  <h4>非固定工艺</h4>\n  <p>系统先形成符合工艺能力的候选资源池，然后在全局排产中选择：</p>\n  <ul>\n    <li>最优染色设备和时窗；</li>\n    <li>目标织机兼容且目标时窗可用的具体织轴编号；</li>\n    <li>满足工艺要求且目标时窗数量可用的钢筘规格；</li>\n    <li>最优织机和时窗。</li>\n  </ul>\n\n  <h3>推荐的完整计算流程</h3>\n  <pre>读取本轮全部待排链路\n        ↓\n冻结已锁定计划和资源\n        ↓\n检查工艺卡、物料与资源基础数据\n        ↓\n为每个批次生成合法候选资源池\n        ↓\n按照交期倒推可行时间范围\n        ↓\n订单、批次、设备、时窗联合优化\n        ↓\n优先最大化整体按期完成率\n        ↓\n优化连续生产、资源切换和等待时间\n        ↓\n生成方案级排产结果\n        ↓\n按实际染色时窗进行原纱二次校验\n        ↓\n校验具体织轴编号、设备兼容、未来释放、钢筘规格数量及时窗与设备最终占用\n        ↓\n染色与织造任务同时保存并锁定</pre>\n\n  <h3>对排产逻辑说明</h3>\n  <p>当前已经确定的“同一订单多个批次整体排程”是正确的一步，但最终正式排产引擎还应再提升一层：</p>\n  <blockquote><strong>不是只对某一个订单的几个批次整体优化，而是把本轮选中的所有待排方案放在一起进行全局优化。</strong></blockquote>\n  <p>页面上的选择框应决定本轮参与优化的方案范围。用户选择多条方案并点击“联动排产”后，系统对这些方案共同计算，而不是按勾选顺序逐条执行。</p>\n  <p>最终结论应分别提供：</p>\n  <ul>\n    <li>本轮整体按期完成率；</li>\n    <li>各生产订单结论；</li>\n    <li>各方案结论；</li>\n    <li>各批次资源与时窗；</li>\n    <li>未能按期完成的原因；</li>\n    <li>为了整体最优而发生的资源取舍；</li>\n    <li>可供计划员选择的替代方案。</li>\n  </ul>\n  <p>所以，更准确的业务表述是：</p>\n  <blockquote><strong>系统在满足工艺、物料、设备、织轴、钢筘规格数量与使用时窗、日历及锁定计划等约束的基础上，对本轮所有待排方案进行联合排程，优先最大化高优先级订单和生产数量的按期完成率，再优化染色窗口、织轴交接、钢筘规格数量及时窗、织机选择、同色连续性和设备负荷，最终形成整体最优或近似最优的联动排产方案。</strong></blockquote>\n</article></div>',
      () => !0,
      "我知道了",
    ),
      e("modalBox").classList.add("review-wide"),
      document.querySelectorAll("[data-help-tab]").forEach((e) =>
        e.addEventListener("click", () => {
          (document
            .querySelectorAll("[data-help-tab]")
            .forEach((t) => t.classList.toggle("active", t === e)),
            document
              .querySelectorAll("[data-help-pane]")
              .forEach((t) =>
                t.classList.toggle(
                  "active",
                  t.dataset.helpPane === e.dataset.helpTab,
                ),
              ));
        }),
      ));
  }),
    e("noticeBell").addEventListener("click", () => {
      ((e("noticeList").innerHTML = Q.map(
        (e) =>
          `<div class="notice-item"><div class="notice-level ${e.level}">${e.icon}</div><div><div class="notice-item-title">${e.title}</div><div class="notice-item-desc">${e.desc}</div><div class="notice-item-meta">${e.time}</div></div></div>`,
      ).join("")),
        e("noticeMask").classList.add("open"));
    }),
    (e("noticeClose").onclick = () => e("noticeMask").classList.remove("open")),
    e("noticeMask").addEventListener("click", (t) => {
      t.target === e("noticeMask") && e("noticeMask").classList.remove("open");
    }),
    document
      .querySelectorAll(".plan-submenu-item")
      .forEach((e) =>
        e.addEventListener("click", () => le(e.dataset.workshopMode)),
      ));
  const Bt = e("planMenuRoot"),
    Tt = e("planMenuParent"),
    Nt = () => {
      const e = Bt.classList.toggle("collapsed");
      Tt.setAttribute("aria-expanded", String(!e));
    };
  (Tt.addEventListener("click", Nt),
    Tt.addEventListener("keydown", (e) => {
      ("Enter" !== e.key && " " !== e.key) || (e.preventDefault(), Nt());
    }),
    (() => {
      const searchInput = e("linkageSearch"),
        searchMode = e("linkageSearchMode"),
        textPanel = e("linkageTextPanel"),
        duePanel = e("linkageDuePanel"),
        dueStart = e("linkageDueStart"),
        dueEnd = e("linkageDueEnd"),
        clearBtn = e("linkageSearchClear");
      const updateClear = () => {
        const hasValue =
          "due" === searchMode?.value
            ? Boolean(dueStart?.value || dueEnd?.value)
            : Boolean(searchInput?.value);
        clearBtn?.classList.toggle("show", hasValue);
      };
      const refreshMode = (render = true) => {
        const isDue = "due" === searchMode?.value;
        textPanel?.classList.toggle("active", !isDue);
        duePanel?.classList.toggle("active", isDue);
        updateClear();
        render && ce();
      };
      searchInput?.addEventListener("input", () => {
        updateClear();
        ce();
      });
      searchMode?.addEventListener("change", refreshMode);
      dueStart?.addEventListener("change", () => {
        if (dueEnd) dueEnd.min = dueStart.value || "";
        if (dueEnd?.value && dueStart.value && dueEnd.value < dueStart.value) dueEnd.value = "";
        updateClear();
        ce();
        if (dueStart.value && !dueEnd?.value)
          setTimeout(() => (dueEnd?.showPicker ? dueEnd.showPicker() : dueEnd?.focus()), 0);
      });
      dueEnd?.addEventListener("change", () => {
        if (dueStart) dueStart.max = dueEnd.value || "";
        updateClear();
        ce();
      });
      clearBtn?.addEventListener("click", () => {
        if ("due" === searchMode?.value) {
          if (dueStart) { dueStart.value = ""; dueStart.max = ""; }
          if (dueEnd) { dueEnd.value = ""; dueEnd.min = ""; }
          dueStart?.focus();
        } else {
          if (searchInput) searchInput.value = "";
          searchInput?.focus();
        }
        updateClear();
        ce();
      });
      refreshMode(false);
    })(),
    (() => {
      const config = {
        dye: { start: "linkageDyeWindowStart", end: "linkageDyeWindowEnd", label: "染色任务" },
        weave: { start: "linkageWeaveWindowStart", end: "linkageWeaveWindowEnd", label: "织造任务" },
      };
      const pickerState = Object.fromEntries(Object.keys(config).map((kind) => [kind, {
        active: "start",
        monthDate: new Date(new Date().getFullYear(), new Date().getMonth(), 1),
        start: "",
        end: "",
        hoverEndDate: "",
        hour: "00",
        minute: "00",
      }]));
      document.querySelectorAll("[data-task-window-picker]").forEach((picker) => {
        document.body.appendChild(picker);
        picker.addEventListener("click", (event) => event.stopPropagation());
      });
      const pad2 = (value) => String(value).padStart(2, "0");
      const formatDate = (date) => `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
      const normalizeDateTime = (value, side = "start") => {
        const text = String(value || "").trim().replace("T", " ").replaceAll("/", "-");
        if (!text) return "";
        if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return `${text} ${side === "end" ? "23:59" : "00:00"}`;
        const match = text.match(/^(\d{4}-\d{2}-\d{2})\s+(\d{1,2}):(\d{1,2})/);
        return match ? `${match[1]} ${pad2(match[2])}:${pad2(match[3])}` : text;
      };
      const datePart = (value) => normalizeDateTime(value).slice(0, 10);
      const timeParts = (value, fallback = { hour: "00", minute: "00" }) => {
        const match = normalizeDateTime(value).match(/(\d{2}):(\d{2})$/);
        return match ? { hour: match[1], minute: match[2] } : fallback;
      };
      const buildDateTime = (date, hour, minute) => date ? `${date} ${hour}:${minute}` : "";
      const stateValue = (kind, side) => pickerState[kind]?.[side] || "";
      const syncHiddenValues = (kind) => {
        const item = config[kind], state = pickerState[kind];
        const start = e(item.start), end = e(item.end);
        if (start) start.value = state.start;
        if (end) end.value = state.end;
      };
      const syncRangeControl = (kind) => {
        const state = pickerState[kind];
        document.querySelectorAll(`[data-task-window-kind="${kind}"][data-task-window-side]`).forEach((button) => {
          const side = button.dataset.taskWindowSide;
          button.textContent = state[side] || (side === "start" ? "开始时间" : "结束时间");
          button.classList.toggle("active", side === state.active);
          button.classList.toggle("has-value", Boolean(state[side]));
        });
        syncHiddenValues(kind);
      };
      const closePicker = (kind = "") => {
        document.querySelectorAll("[data-task-window-picker]").forEach((picker) => {
          if (!kind || picker.dataset.taskWindowPicker === kind) picker.classList.remove("open");
        });
      };
      const closePopovers = (except = "") => {
        document.querySelectorAll("[data-task-window-popover]").forEach((popover) => {
          const kind = popover.dataset.taskWindowPopover, open = kind === except;
          popover.classList.toggle("open", open);
          document.querySelector(`[data-task-window-toggle="${kind}"]`)?.setAttribute("aria-expanded", String(open));
          if (!open) {
            closePicker(kind);
            if (kind === "dye") {
              document.querySelector("[data-dye-line-multiselect]")?.classList.remove("open");
              document.querySelector("[data-dye-line-dropdown-toggle]")?.setAttribute("aria-expanded", "false");
            }
          }
        });
      };
      const initMonth = (kind, value = "") => {
        const date = datePart(value);
        if (date) {
          const [year, month] = date.split("-").map(Number);
          pickerState[kind].monthDate = new Date(year, month - 1, 1);
        } else {
          const now = new Date();
          pickerState[kind].monthDate = new Date(now.getFullYear(), now.getMonth(), 1);
        }
      };
      const endDateDisabled = (kind, date) => {
        const state = pickerState[kind], start = datePart(state.start);
        return state.active === "end" && Boolean(start && date && date < start);
      };
      const endTimeDisabled = (kind, date, hour, minute) => {
        const state = pickerState[kind], start = normalizeDateTime(state.start, "start");
        return state.active === "end" && Boolean(start && date && buildDateTime(date, hour, minute) < start);
      };
      const adjustedEndTime = (kind, date, hour, minute) => {
        const state = pickerState[kind], startDate = datePart(state.start), startTime = timeParts(state.start);
        return date === startDate && buildDateTime(date, hour, minute) < normalizeDateTime(state.start)
          ? startTime
          : { hour, minute };
      };
      const clearHoverPreview = (picker) => {
        picker?.querySelectorAll(".task-window-day.range-preview").forEach((day) =>
          day.classList.remove("range-preview", "preview-end"),
        );
      };
      const applyHoverPreview = (kind, hoverDate) => {
        const picker = document.querySelector(`[data-task-window-picker="${kind}"]`), state = pickerState[kind];
        const start = datePart(state.start);
        if (!picker || state.active !== "end" || !start || state.end || !hoverDate || hoverDate < start) return;
        clearHoverPreview(picker);
        picker.querySelectorAll(".task-window-day").forEach((day) => {
          const date = day.dataset.date || "";
          if (!date || date < start || date > hoverDate) return;
          day.classList.add("range-preview");
          if (date === hoverDate) day.classList.add("preview-end");
        });
      };
      const positionPicker = (kind) => {
        const picker = document.querySelector(`[data-task-window-picker="${kind}"]`),
          anchor = document.querySelector(`[data-task-window-range-control="${kind}"]`);
        if (!picker || !anchor || !picker.classList.contains("open")) return;
        const rect = anchor.getBoundingClientRect(), viewportWidth = window.innerWidth || document.documentElement.clientWidth,
          viewportHeight = window.innerHeight || document.documentElement.clientHeight,
          width = Math.min(472, Math.max(340, viewportWidth - 16));
        picker.style.width = `${width}px`;
        const height = picker.offsetHeight || 360;
        let left = rect.left, top = rect.bottom + 6;
        if (left + width > viewportWidth - 8) left = viewportWidth - width - 8;
        if (left < 8) left = 8;
        if (top + height > viewportHeight - 8 && rect.top - height - 6 > 8) top = rect.top - height - 6;
        if (top + height > viewportHeight - 8) top = Math.max(8, viewportHeight - height - 8);
        picker.style.left = `${left}px`;
        picker.style.top = `${Math.max(8, top)}px`;
      };
      const renderPicker = (kind) => {
        const picker = document.querySelector(`[data-task-window-picker="${kind}"]`), state = pickerState[kind];
        if (!picker || !state) return;
        const monthDate = state.monthDate || new Date(), year = monthDate.getFullYear(), month = monthDate.getMonth(),
          first = new Date(year, month, 1), startOffset = (first.getDay() + 6) % 7,
          daysInMonth = new Date(year, month + 1, 0).getDate(), prevDays = new Date(year, month, 0).getDate(),
          startDate = datePart(state.start), endDate = datePart(state.end),
          activeValue = state.active === "start" ? state.start : (state.end || state.start),
          activeTime = timeParts(activeValue, state.active === "end" ? { hour: "23", minute: "59" } : { hour: "00", minute: "00" });
        state.hour = activeTime.hour;
        state.minute = activeTime.minute;
        const cells = [];
        for (let index = 0; index < 42; index += 1) {
          let day, date, other = false;
          if (index < startOffset) {
            day = prevDays - startOffset + index + 1;
            date = new Date(year, month - 1, day);
            other = true;
          } else if (index >= startOffset + daysInMonth) {
            day = index - startOffset - daysInMonth + 1;
            date = new Date(year, month + 1, day);
            other = true;
          } else {
            day = index - startOffset + 1;
            date = new Date(year, month, day);
          }
          const value = formatDate(date), disabled = endDateDisabled(kind, value), previewEnd = !endDate && state.active === "end" ? state.hoverEndDate : "",
            inRange = Boolean(startDate && endDate && value >= startDate && value <= endDate),
            inPreview = Boolean(startDate && previewEnd && value >= startDate && value <= previewEnd),
            classes = ["task-window-day", other ? "other" : "", disabled ? "disabled" : "", inRange ? "range-link" : "", inPreview ? "range-preview" : "",
              value === startDate ? "selected range-start" : "", value === endDate ? "selected range-end" : "", value === previewEnd ? "preview-end" : ""].filter(Boolean).join(" ");
          cells.push(`<button class="${classes}" data-date="${value}" type="button" ${disabled ? "disabled" : ""}>${day}</button>`);
        }
        const activeDate = state.active === "end" ? (datePart(state.end) || datePart(state.start)) : datePart(state.start),
          hours = Array.from({ length: 24 }, (_, index) => pad2(index)), minutes = Array.from({ length: 60 }, (_, index) => pad2(index));
        picker.innerHTML = `
          <div class="task-window-picker-main">
            <div class="task-window-calendar">
              <div class="task-window-calendar-head">
                <button data-action="prev-year" type="button">‹‹</button><button data-action="prev-month" type="button">‹</button>
                <strong>${year}年&nbsp;&nbsp;${month + 1}月</strong>
                <button data-action="next-month" type="button">›</button><button data-action="next-year" type="button">››</button>
              </div>
              <div class="task-window-week"><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span><span>日</span></div>
              <div class="task-window-day-grid">${cells.join("")}</div>
            </div>
            <div class="task-window-time-column" data-time="hour">${hours.map((hour) => {
              const disabled = state.active === "end" && activeDate && endTimeDisabled(kind, activeDate, hour, "59");
              return `<button class="task-window-time-item ${hour === state.hour ? "active" : ""} ${disabled ? "disabled" : ""}" data-value="${hour}" type="button" ${disabled ? "disabled" : ""}>${hour}</button>`;
            }).join("")}</div>
            <div class="task-window-time-column" data-time="minute">${minutes.map((minute) => {
              const disabled = state.active === "end" && activeDate && endTimeDisabled(kind, activeDate, state.hour, minute);
              return `<button class="task-window-time-item ${minute === state.minute ? "active" : ""} ${disabled ? "disabled" : ""}" data-value="${minute}" type="button" ${disabled ? "disabled" : ""}>${minute}</button>`;
            }).join("")}</div>
          </div>
          <div class="task-window-picker-footer"><span>${state.active === "start" ? "选择开始时间" : "选择结束时间"}</span><button data-task-window-picker-ok="${kind}" type="button">确定</button></div>`;
        picker.querySelectorAll("[data-action]").forEach((button) => button.addEventListener("click", (event) => {
          event.stopPropagation();
          const action = button.dataset.action;
          if (action === "prev-month") state.monthDate = new Date(year, month - 1, 1);
          if (action === "next-month") state.monthDate = new Date(year, month + 1, 1);
          if (action === "prev-year") state.monthDate = new Date(year - 1, month, 1);
          if (action === "next-year") state.monthDate = new Date(year + 1, month, 1);
          renderPicker(kind);
        }));
        picker.querySelectorAll(".task-window-day").forEach((button) => {
          button.addEventListener("mouseenter", () => {
            if (!button.disabled && state.active === "end" && state.start && !state.end) {
              state.hoverEndDate = button.dataset.date || "";
              applyHoverPreview(kind, state.hoverEndDate);
            }
          });
          button.addEventListener("mouseleave", () => {
            if (state.active === "end" && !state.end) {
              state.hoverEndDate = "";
              clearHoverPreview(picker);
            }
          });
          button.addEventListener("click", (event) => {
            event.stopPropagation();
            if (button.disabled) return;
            const selectedDate = button.dataset.date;
            let hour = state.hour, minute = state.minute;
            if (state.active === "end") ({ hour, minute } = adjustedEndTime(kind, selectedDate, hour, minute));
            const value = buildDateTime(selectedDate, hour, minute);
            if (state.active === "start") {
              state.start = value;
              if (state.end && normalizeDateTime(state.end, "end") < normalizeDateTime(state.start, "start")) state.end = "";
            } else state.end = value;
            state.hoverEndDate = "";
            syncRangeControl(kind);
            renderPicker(kind);
          });
        });
        picker.querySelectorAll(".task-window-time-item").forEach((button) => button.addEventListener("click", (event) => {
          event.stopPropagation();
          if (button.disabled) return;
          const type = button.closest(".task-window-time-column")?.dataset.time,
            current = state.active === "start" ? state.start : (state.end || state.start), selectedDate = datePart(current);
          if (type === "hour") state.hour = button.dataset.value;
          if (type === "minute") state.minute = button.dataset.value;
          if (state.active === "end" && selectedDate) ({ hour: state.hour, minute: state.minute } = adjustedEndTime(kind, selectedDate, state.hour, state.minute));
          if (selectedDate) state[state.active] = buildDateTime(selectedDate, state.hour, state.minute);
          syncRangeControl(kind);
          renderPicker(kind);
        }));
        picker.querySelector(`[data-task-window-picker-ok="${kind}"]`)?.addEventListener("click", (event) => {
          event.stopPropagation();
          if (state.active === "start" && state.start) {
            state.active = "end";
            if (!state.end) {
              const startDate = datePart(state.start), [yearValue, monthValue] = startDate.split("-").map(Number);
              state.monthDate = new Date(yearValue, monthValue - 1, 1);
              state.hour = "23";
              state.minute = "59";
            }
            syncRangeControl(kind);
            renderPicker(kind);
            return;
          }
          closePicker(kind);
        });
        setTimeout(() => {
          picker.querySelectorAll(".task-window-time-column").forEach((column) => {
            const active = column.querySelector(".task-window-time-item.active");
            if (active) column.scrollTop = Math.max(0, active.offsetTop - 76);
          });
          positionPicker(kind);
        }, 0);
      };
      const openPicker = (kind, side) => {
        const state = pickerState[kind], picker = document.querySelector(`[data-task-window-picker="${kind}"]`);
        if (!state || !picker) return;
        state.active = side === "end" ? "end" : "start";
        if (state.active === "end" && !state.end) {
          state.hour = "23";
          state.minute = "59";
        }
        initMonth(kind, state[state.active] || state.start || state.end);
        syncRangeControl(kind);
        renderPicker(kind);
        picker.classList.add("open");
        positionPicker(kind);
      };
      document.querySelectorAll("[data-task-window-toggle]").forEach((toggle) => toggle.addEventListener("click", (event) => {
        event.stopPropagation();
        const kind = toggle.dataset.taskWindowToggle, popover = document.querySelector(`[data-task-window-popover="${kind}"]`), open = popover?.classList.contains("open");
        closePopovers(open ? "" : kind);
        if (!open) {
          const item = config[kind], state = pickerState[kind];
          state.start = normalizeDateTime(e(item.start)?.value || state.start, "start");
          state.end = normalizeDateTime(e(item.end)?.value || state.end, "end");
          state.active = "start";
          syncRangeControl(kind);
        }
      }));
      document.querySelectorAll("[data-task-window-popover]").forEach((popover) => popover.addEventListener("click", (event) => event.stopPropagation()));
      document.querySelectorAll("[data-task-window-range-control]").forEach((control) => control.addEventListener("click", (event) => {
        event.stopPropagation();
        const kind = control.dataset.taskWindowRangeControl, segment = event.target.closest("[data-task-window-side]"), side = segment?.dataset.taskWindowSide || pickerState[kind].active;
        openPicker(kind, side);
      }));
      document.querySelectorAll("[data-task-window-quick]").forEach((button) => button.addEventListener("click", () => {
        const kind = button.dataset.taskWindowKind, days = Math.max(1, Number(button.dataset.taskWindowQuick || 1)), state = pickerState[kind], first = new Date(), last = new Date(first);
        last.setDate(first.getDate() + days - 1);
        state.start = `${formatDate(first)} 00:00`;
        state.end = `${formatDate(last)} 23:59`;
        state.active = "start";
        state.hoverEndDate = "";
        syncRangeControl(kind);
        closePicker(kind);
        ce();
      }));
      const closeDyeLineDropdown = () => {
        const select = document.querySelector("[data-dye-line-multiselect]"), toggle = document.querySelector("[data-dye-line-dropdown-toggle]");
        select?.classList.remove("open");
        toggle?.setAttribute("aria-expanded", "false");
      };
      const updateDyeLineSummary = () => {
        const selected = [...document.querySelectorAll("[data-dye-line-option]:checked")],
          all = document.querySelector("[data-dye-line-all]"),
          summary = document.querySelector("[data-dye-line-summary]");
        if (all) all.checked = selected.length === 0;
        if (!summary) return;
        const labels = selected.map((input) => input.dataset.dyeLineLabel || input.dataset.dyeLineOption).filter(Boolean);
        summary.textContent = labels.length === 0
          ? "全部染色线"
          : labels.length <= 2
            ? labels.join("、")
            : `已选 ${labels.length} 条染色线`;
        summary.title = labels.length ? labels.join("、") : "全部染色线";
      };
      const syncDyeLineFilter = () => {
        const selected = [...document.querySelectorAll("[data-dye-line-option]:checked")].map((input) => input.dataset.dyeLineOption).filter(Boolean);
        const hidden = e("linkageDyeLines");
        if (hidden) hidden.value = selected.join(",");
        updateDyeLineSummary();
      };
      document.querySelector("[data-dye-line-dropdown-toggle]")?.addEventListener("click", (event) => {
        event.stopPropagation();
        const select = document.querySelector("[data-dye-line-multiselect]"), toggle = event.currentTarget, open = select?.classList.toggle("open");
        toggle.setAttribute("aria-expanded", String(Boolean(open)));
      });
      document.querySelector("[data-dye-line-dropdown-menu]")?.addEventListener("click", (event) => event.stopPropagation());
      document.querySelectorAll("[data-dye-line-option]").forEach((input) => input.addEventListener("change", () => {
        syncDyeLineFilter();
        ce();
      }));
      document.querySelector("[data-dye-line-all]")?.addEventListener("change", (event) => {
        if (!event.currentTarget.checked) {
          event.currentTarget.checked = !document.querySelector("[data-dye-line-option]:checked");
          return;
        }
        document.querySelectorAll("[data-dye-line-option]").forEach((input) => { input.checked = false; });
        syncDyeLineFilter();
        ce();
      });
      updateDyeLineSummary();
      document.querySelectorAll("[data-task-window-reset]").forEach((button) => button.addEventListener("click", () => {
        const kind = button.dataset.taskWindowReset, state = pickerState[kind];
        state.start = "";
        state.end = "";
        state.active = "start";
        state.hoverEndDate = "";
        if (kind === "dye") {
          document.querySelectorAll("[data-dye-line-option]").forEach((input) => { input.checked = false; });
          syncDyeLineFilter();
        }
        syncRangeControl(kind);
        closePicker(kind);
        ce();
      }));
      document.querySelectorAll("[data-task-window-tag-clear]").forEach((button) => button.addEventListener("click", (event) => {
        event.stopPropagation();
        const kind = button.dataset.taskWindowTagClear, state = pickerState[kind];
        if (!state) return;
        state.start = "";
        state.end = "";
        state.active = "start";
        state.hoverEndDate = "";
        if (kind === "dye") {
          document.querySelectorAll("[data-dye-line-option]").forEach((input) => { input.checked = false; });
          syncDyeLineFilter();
        }
        syncRangeControl(kind);
        closePicker(kind);
        ce();
      }));
      document.querySelectorAll("[data-task-window-apply]").forEach((button) => button.addEventListener("click", () => {
        const kind = button.dataset.taskWindowApply, item = config[kind], state = pickerState[kind], start = normalizeDateTime(state.start, "start"), end = normalizeDateTime(state.end, "end");
        if (start && end && end < start) {
          he(`${item.label}时窗的结束时间不能早于开始时间`, "warning");
          openPicker(kind, "end");
          return;
        }
        state.start = start;
        state.end = end;
        syncRangeControl(kind);
        ce();
        closeDyeLineDropdown();
        closePopovers();
      }));
      window.addEventListener("resize", () => Object.keys(config).forEach(positionPicker));
      document.addEventListener("scroll", () => Object.keys(config).forEach(positionPicker), true);
      document.addEventListener("click", () => {
        closeDyeLineDropdown();
        closePopovers();
      });
      document.addEventListener("keydown", (event) => { if (event.key === "Escape") closePopovers(); });
      Object.keys(config).forEach(syncRangeControl);
      syncDyeLineFilter();
      xinlanSyncTaskWindowFilterUI();
    })(),
    (() => {
      const wrap = e("linkageQueryWrap"), trigger = e("linkageAdvancedFilterBtn"), popover = e("linkageAdvancedFilterPopover");
      if (!wrap || !trigger || !popover) return;
      const countBadge = e("linkageAdvancedFilterCount"), search = e("linkageSearch"), searchClear = e("linkageSearchClear"),
        closeBtn = e("linkageAdvancedFilterClose"), cancelBtn = e("linkageAdvancedFilterCancel"), applyBtn = e("linkageAdvancedFilterApply"),
        resetBtn = e("linkageResetFilters"), addTimeBtn = e("linkageAddTimeFilter"), timeRows = e("linkageTimeFilterRows"),
        activeTags = e("linkageActiveFilterTags"), activeTagList = e("linkageActiveFilterTagList");
      const baseDraftMap = {
        linkageDraftOrder: "linkageOrderFilter",
        linkageDraftContract: "linkageContractFilter",
        linkageDraftProductCode: "linkageProductCodeFilter",
        linkageDraftSalesperson: "linkageSalespersonFilter",
      };
      const multiHiddenMap = { dye: "linkageDyeLines", workshop: "linkageWorkshopFilter", machine: "linkageMachineFilter" };
      const timeConfig = {
        dye: { label: "染色任务时窗", start: "linkageDyeWindowStart", end: "linkageDyeWindowEnd" },
        weave: { label: "织造任务时窗", start: "linkageWeaveWindowStart", end: "linkageWeaveWindowEnd" },
        due: { label: "订单交期", start: "linkageDueStart", end: "linkageDueEnd", dateOnly: true },
      };
      // 染色线候选与织机同源：从设备台账取染色类资源，不再写死演示编码；"外协染色线"是
      // xinlanDyePlanMatchesLine 认得的虚拟筛选项（匹配外协/委外任务），不是机台数据。
      const dyeOptions = [
        ...D.filter((item) => /染/.test(`${item.type || ""}${item.workshop || ""}`)).map((item) => [item.id, item.name || item.id, item.workshop || ""]),
        ["OUTSOURCE_DYE", "外协染色线", "外协/委外"],
      ];
      const workshopOptions = [...new Set(D.map((item) => item.workshop).filter(Boolean))].map((name) => [name, name, ""]);
      const machineOptions = D.filter((item) => String(item.workshop || "").startsWith("织造")).map((item) => [item.id, item.name || item.id, item.workshop || ""]);
      const optionSets = { dye: dyeOptions, workshop: workshopOptions, machine: machineOptions };
      const defaultSummary = { dye: "全部染色线", workshop: "全部制造车间", machine: "全部机台" };
      const summaryUnit = { dye: "条", workshop: "个", machine: "台" };
      const selectedDraftValues = (kind) => [...popover.querySelectorAll(`[data-overview-option="${kind}"]:checked`)].map((input) => input.value);
      const closeMultiMenus = (except = "") => {
        popover.querySelectorAll("[data-overview-multi]").forEach((box) => {
          if (box.dataset.overviewMulti === except) return;
          box.classList.remove("open");
        });
      };
      const updateMultiSummary = (kind) => {
        const values = selectedDraftValues(kind), summary = popover.querySelector(`[data-overview-multi-summary="${kind}"]`),
          labels = values.map((value) => optionSets[kind]?.find((row) => row[0] === value)?.[1] || value);
        if (!summary) return;
        summary.textContent = !labels.length ? defaultSummary[kind] : labels.length <= 2 ? labels.join("、") : `已选 ${labels.length} ${summaryUnit[kind] || "项"}`;
        summary.title = labels.length ? labels.join("、") : defaultSummary[kind];
      };
      const syncMachineAvailability = () => {
        const selectedWorkshops = selectedDraftValues("workshop"), weaveWorkshops = selectedWorkshops.filter((name) => String(name).startsWith("织造"));
        popover.querySelectorAll('[data-overview-option="machine"]').forEach((input) => {
          const label = input.closest("label"), allowed = !weaveWorkshops.length || weaveWorkshops.includes(input.dataset.workshop || "");
          label?.classList.toggle("disabled", !allowed);
          if (!allowed) input.checked = false;
        });
        updateMultiSummary("machine");
      };
      Object.entries(optionSets).forEach(([kind, options]) => {
        const menu = popover.querySelector(`[data-overview-multi-menu="${kind}"]`);
        if (!menu) return;
        menu.innerHTML = options.map(([value, label, meta]) => `<label><input type="checkbox" value="${F(value)}" data-overview-option="${kind}" data-workshop="${F(meta)}"><span>${F(label)}</span>${meta ? `<em>${F(meta)}</em>` : ""}</label>`).join("");
        menu.addEventListener("click", (event) => event.stopPropagation());
        menu.querySelectorAll(`[data-overview-option="${kind}"]`).forEach((input) => input.addEventListener("change", () => {
          updateMultiSummary(kind);
          if (kind === "workshop") syncMachineAvailability();
        }));
      });
      popover.querySelectorAll("[data-overview-multi-trigger]").forEach((button) => button.addEventListener("click", (event) => {
        event.stopPropagation();
        const kind = button.dataset.overviewMultiTrigger, box = button.closest("[data-overview-multi]"), willOpen = !box?.classList.contains("open");
        closeAllTimePickers();
        closeMultiMenus(kind);
        box?.classList.toggle("open", willOpen);
      }));
      // 时间范围组件复刻自金工排产「计划池管理 > 交期」表头筛选：开始/结束连续选择、日历+时分、范围连线。
      const pad2Range = (n) => String(n).padStart(2, "0");
      const formatRangeDate = (d) => `${d.getFullYear()}-${pad2Range(d.getMonth() + 1)}-${pad2Range(d.getDate())}`;
      const normalizeRangeDateTime = (value) => {
        if (!value) return "";
        const text = String(value).trim().replace("T", " ");
        if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return `${text} 00:00`;
        if (/^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}$/.test(text)) return text;
        return text;
      };
      const rangeDatePart = (value) => value ? String(value).slice(0, 10) : "";
      const rangeTimeParts = (value) => {
        const match = String(value || "").match(/(\d{2}):(\d{2})$/);
        return { hour: match ? match[1] : "00", minute: match ? match[2] : "00" };
      };
      const buildRangeDateTime = (date, hour = "00", minute = "00") => date ? `${date} ${hour}:${minute}` : "";
      const usedTimeTypes = (exceptRow = null) => [...timeRows.querySelectorAll(".overview-time-filter-row")]
        .filter((row) => row !== exceptRow)
        .map((row) => row.querySelector("select")?.value)
        .filter(Boolean);
      const refreshTimeTypeOptions = () => {
        const rows = [...timeRows.querySelectorAll(".overview-time-filter-row")];
        rows.forEach((row) => {
          const select = row.querySelector("select"), used = usedTimeTypes(row);
          [...select.options].forEach((option) => option.disabled = used.includes(option.value));
        });
        if (addTimeBtn) addTimeBtn.disabled = rows.length >= Object.keys(timeConfig).length;
      };
      const closeAllTimePickers = (exceptRow = null) => {
        timeRows.querySelectorAll(".overview-time-filter-row").forEach((row) => {
          if (row === exceptRow) return;
          row.querySelector("[data-overview-date-picker]")?.classList.remove("open");
        });
      };
      const getTimeState = (row) => row._xinlanRangeState || (row._xinlanRangeState = {
        active: "start", monthDate: new Date(), start: "", end: "", hoverEndDate: "", hour: "00", minute: "00"
      });
      const isEndDateBeforeStart = (row, date) => {
        const state = getTimeState(row), startDate = rangeDatePart(state.start);
        return state.active === "end" && !!startDate && !!date && date < startDate;
      };
      const isEndTimeBeforeStart = (row, date, hour = "00", minute = "00") => {
        const state = getTimeState(row), start = normalizeRangeDateTime(state.start);
        if (state.active !== "end" || !start || !date) return false;
        return buildRangeDateTime(date, hour, minute) < start;
      };
      const getAdjustedEndTime = (row, date, hour = "00", minute = "00") => {
        const state = getTimeState(row);
        if (!date || !state.start) return { hour, minute };
        const startDate = rangeDatePart(state.start), startTime = rangeTimeParts(state.start);
        if (date === startDate && buildRangeDateTime(date, hour, minute) < normalizeRangeDateTime(state.start)) return startTime;
        return { hour, minute };
      };
      const syncTimeRangeDisplay = (row) => {
        const state = getTimeState(row);
        row.querySelectorAll(".delivery-range-segment").forEach((segment) => {
          const isStart = segment.dataset.side === "start", value = isStart ? state.start : state.end;
          segment.textContent = value || (isStart ? "开始日期" : "结束日期");
          segment.classList.toggle("active", segment.dataset.side === state.active);
          segment.title = value || "";
        });
      };
      const initTimePickerMonth = (row, value) => {
        const state = getTimeState(row), date = rangeDatePart(value);
        if (date) {
          const [y, m] = date.split("-").map(Number);
          if (y && m) state.monthDate = new Date(y, m - 1, 1);
        } else {
          const now = new Date();
          state.monthDate = new Date(now.getFullYear(), now.getMonth(), 1);
        }
      };
      const clearTimeHoverPreview = (row) => {
        const picker = row.querySelector("[data-overview-date-picker]");
        if (!picker) return;
        picker.querySelectorAll(".dt-day.range-preview").forEach((day) => {
          day.classList.remove("range-preview", "preview-end");
          if (!day.classList.contains("range-link")) day.classList.remove("range-start");
        });
      };
      const applyTimeHoverPreview = (row, hoverDate) => {
        const state = getTimeState(row), picker = row.querySelector("[data-overview-date-picker]");
        if (!picker || !state.start || state.end || state.active !== "end") return;
        const startDate = rangeDatePart(state.start);
        if (!startDate || !hoverDate || hoverDate < startDate) return;
        clearTimeHoverPreview(row);
        picker.querySelectorAll(".dt-day").forEach((day) => {
          const date = day.dataset.date || "";
          if (!date || date < startDate || date > hoverDate) return;
          day.classList.add("range-preview");
          if (date === startDate) day.classList.add("range-start");
          if (date === hoverDate) day.classList.add("preview-end");
        });
      };
      const positionTimePicker = (row) => {
        const picker = row.querySelector("[data-overview-date-picker]"), anchor = row.querySelector("[data-overview-time-range]");
        if (!picker || !anchor || !picker.classList.contains("open")) return;
        const rect = anchor.getBoundingClientRect(), vw = window.innerWidth || document.documentElement.clientWidth,
          vh = window.innerHeight || document.documentElement.clientHeight, width = Math.min(472, Math.max(320, vw - 16));
        picker.style.width = `${width}px`;
        const height = picker.offsetHeight || 360;
        let left = rect.left, top = rect.bottom + 6;
        if (left + width > vw - 8) left = vw - width - 8;
        if (left < 8) left = 8;
        if (top + height > vh - 8 && rect.top - height - 6 > 8) top = rect.top - height - 6;
        if (top + height > vh - 8) top = Math.max(8, vh - height - 8);
        if (top < 8) top = 8;
        picker.style.left = `${left}px`;
        picker.style.top = `${top}px`;
      };
      const renderTimePicker = (row) => {
        const state = getTimeState(row), picker = row.querySelector("[data-overview-date-picker]");
        if (!picker) return;
        const monthDate = state.monthDate || new Date(), year = monthDate.getFullYear(), month = monthDate.getMonth(),
          first = new Date(year, month, 1), startDay = first.getDay(), daysInMonth = new Date(year, month + 1, 0).getDate(),
          prevDays = new Date(year, month, 0).getDate(), startDatePart = rangeDatePart(state.start), endDatePart = rangeDatePart(state.end),
          activeValue = state.active === "start" ? state.start : (state.end || state.start), timeParts = rangeTimeParts(activeValue);
        state.hour = timeParts.hour; state.minute = timeParts.minute;
        const cells = [];
        for (let i = 0; i < 42; i += 1) {
          let day, other = false, cellDate;
          if (i < startDay) { day = prevDays - startDay + i + 1; cellDate = new Date(year, month - 1, day); other = true; }
          else if (i >= startDay + daysInMonth) { day = i - startDay - daysInMonth + 1; cellDate = new Date(year, month + 1, day); other = true; }
          else { day = i - startDay + 1; cellDate = new Date(year, month, day); }
          const date = formatRangeDate(cellDate), disabled = isEndDateBeforeStart(row, date),
            previewEnd = (!endDatePart && state.active === "end") ? rangeDatePart(state.hoverEndDate) : "",
            hasRange = !!(startDatePart && endDatePart && endDatePart >= startDatePart),
            hasPreview = !hasRange && !!(startDatePart && previewEnd && previewEnd >= startDatePart),
            inRange = hasRange && date >= startDatePart && date <= endDatePart,
            inPreview = hasPreview && date >= startDatePart && date <= previewEnd,
            rangeStart = (hasRange || hasPreview) && date === startDatePart,
            rangeEnd = hasRange && date === endDatePart,
            previewEndHit = hasPreview && date === previewEnd,
            classes = ["dt-day", other ? "other" : "", disabled ? "disabled" : "", inRange ? "range-link" : "", inPreview ? "range-preview" : "", rangeStart ? "range-start" : "", rangeEnd ? "range-end" : "", previewEndHit ? "preview-end" : "", date === startDatePart ? "selected start" : "", date === endDatePart ? "selected end" : ""].filter(Boolean).join(" ");
          cells.push(`<button type="button" class="${classes}" data-date="${date}" ${disabled ? "disabled" : ""}>${day}</button>`);
        }
        const hours = Array.from({ length: 24 }, (_, i) => pad2Range(i)), minutes = Array.from({ length: 60 }, (_, i) => pad2Range(i)),
          endBaseDate = state.active === "end" ? (rangeDatePart(state.end) || rangeDatePart(state.start) || "") : "";
        picker.innerHTML = `<div class="dt-picker-main"><div class="dt-calendar"><div class="dt-cal-head"><button type="button" class="dt-nav" data-action="prev-year">‹‹</button><button type="button" class="dt-nav" data-action="prev-month">‹</button><div class="dt-title">${year}年&nbsp;&nbsp;${month + 1}月</div><button type="button" class="dt-nav" data-action="next-month">›</button><button type="button" class="dt-nav" data-action="next-year">››</button></div><div class="dt-week-row"><span>一</span><span>二</span><span>三</span><span>四</span><span>五</span><span>六</span><span>日</span></div><div class="dt-day-grid">${cells.join("")}</div></div><div class="dt-time-col" data-time="hour">${hours.map((h) => { const disabled = state.active === "end" && endBaseDate && isEndTimeBeforeStart(row, endBaseDate, h, "59"); return `<button type="button" class="dt-time-item ${h === state.hour ? "active" : ""} ${disabled ? "disabled" : ""}" data-value="${h}" ${disabled ? "disabled" : ""}>${h}</button>`; }).join("")}</div><div class="dt-time-col" data-time="minute">${minutes.map((m) => { const disabled = state.active === "end" && endBaseDate && isEndTimeBeforeStart(row, endBaseDate, state.hour, m); return `<button type="button" class="dt-time-item ${m === state.minute ? "active" : ""} ${disabled ? "disabled" : ""}" data-value="${m}" ${disabled ? "disabled" : ""}>${m}</button>`; }).join("")}</div></div><div class="dt-picker-footer"><button type="button" class="dt-picker-ok" data-time-picker-ok>确定</button></div>`;
        picker.querySelectorAll(".dt-nav").forEach((button) => button.addEventListener("click", () => {
          const action = button.dataset.action;
          if (action === "prev-month") state.monthDate = new Date(year, month - 1, 1);
          if (action === "next-month") state.monthDate = new Date(year, month + 1, 1);
          if (action === "prev-year") state.monthDate = new Date(year - 1, month, 1);
          if (action === "next-year") state.monthDate = new Date(year + 1, month, 1);
          renderTimePicker(row);
        }));
        picker.querySelectorAll(".dt-day").forEach((button) => {
          button.addEventListener("mouseenter", () => {
            if (button.disabled || button.classList.contains("disabled")) return;
            if (state.active === "end" && state.start && !state.end) { state.hoverEndDate = button.dataset.date || ""; applyTimeHoverPreview(row, state.hoverEndDate); }
          });
          button.addEventListener("mouseleave", () => {
            if (state.active === "end" && !state.end) { state.hoverEndDate = ""; clearTimeHoverPreview(row); }
          });
          button.addEventListener("click", () => {
            if (button.disabled || button.classList.contains("disabled")) return;
            const date = button.dataset.date, side = state.active;
            let hour = state.hour, minute = state.minute;
            if (side === "end") { const adjusted = getAdjustedEndTime(row, date, hour, minute); hour = adjusted.hour; minute = adjusted.minute; state.hour = hour; state.minute = minute; }
            const next = buildRangeDateTime(date, hour, minute);
            if (side === "start") { state.start = next; state.hoverEndDate = ""; if (state.end && normalizeRangeDateTime(state.end) < normalizeRangeDateTime(state.start)) state.end = ""; }
            else { state.end = next; state.hoverEndDate = ""; clearTimeHoverPreview(row); }
            syncTimeRangeDisplay(row); renderTimePicker(row);
          });
        });
        picker.querySelectorAll(".dt-time-item").forEach((button) => button.addEventListener("click", () => {
          if (button.disabled || button.classList.contains("disabled")) return;
          const type = button.closest(".dt-time-col")?.dataset.time, current = state.active === "start" ? state.start : (state.end || state.start), date = rangeDatePart(current);
          if (type === "hour") { state.hour = button.dataset.value; if (state.active === "end") { const adjusted = getAdjustedEndTime(row, date, state.hour, state.minute); state.hour = adjusted.hour; state.minute = adjusted.minute; } }
          if (type === "minute") state.minute = button.dataset.value;
          if (date) { const next = buildRangeDateTime(date, state.hour, state.minute); if (state.active === "start") state.start = next; else state.end = next; syncTimeRangeDisplay(row); }
          renderTimePicker(row);
        }));
        picker.querySelector("[data-time-picker-ok]")?.addEventListener("click", () => {
          if (state.active === "start" && state.start) {
            state.active = "end"; state.hoverEndDate = "";
            const startDate = rangeDatePart(state.start), startTime = rangeTimeParts(state.start), [y, m] = startDate.split("-").map(Number);
            if (y && m) state.monthDate = new Date(y, m - 1, 1);
            state.hour = startTime.hour; state.minute = startTime.minute;
            syncTimeRangeDisplay(row); renderTimePicker(row); picker.classList.add("open"); positionTimePicker(row); return;
          }
          picker.classList.remove("open");
        });
        setTimeout(() => {
          picker.querySelectorAll(".dt-time-col").forEach((col) => { const active = col.querySelector(".dt-time-item.active"); if (active) col.scrollTop = Math.max(0, active.offsetTop - 76); });
          positionTimePicker(row);
        }, 0);
      };
      const openTimePicker = (row, side = "start") => {
        const state = getTimeState(row), picker = row.querySelector("[data-overview-date-picker]");
        if (!picker) return;
        closeMultiMenus(); closeAllTimePickers(row);
        state.active = side === "end" ? "end" : "start"; state.hoverEndDate = "";
        if (state.active === "end" && state.start && !state.end) { const startTime = rangeTimeParts(state.start); state.hour = startTime.hour; state.minute = startTime.minute; }
        initTimePickerMonth(row, (state.active === "end" ? state.end : state.start) || state.start || state.end);
        syncTimeRangeDisplay(row); renderTimePicker(row); picker.classList.add("open"); positionTimePicker(row);
      };
      const addTimeRow = (kind = "", start = "", end = "") => {
        const unused = Object.keys(timeConfig).find((type) => !usedTimeTypes().includes(type)), selectedKind = kind && !usedTimeTypes().includes(kind) ? kind : unused;
        if (!selectedKind) return;
        const row = document.createElement("div");
        row.className = "overview-time-filter-row";
        row.innerHTML = `<select aria-label="时间类型">${Object.entries(timeConfig).map(([value, item]) => `<option value="${value}" ${value === selectedKind ? "selected" : ""}>${item.label}</option>`).join("")}</select><div class="overview-delivery-range-host"><div class="delivery-range-input-wrap" data-overview-time-range><div class="delivery-range-segment active" data-side="start">开始日期</div><span class="delivery-date-arrow">→</span><div class="delivery-range-segment" data-side="end">结束日期</div><span class="delivery-calendar-icon">▣</span></div><div class="delivery-date-picker" data-overview-date-picker></div></div><button aria-label="删除时间条件" type="button">×</button>`;
        row._xinlanRangeState = { active: "start", monthDate: new Date(), start: normalizeRangeDateTime(start), end: normalizeRangeDateTime(end), hoverEndDate: "", hour: "00", minute: "00" };
        const select = row.querySelector("select"), range = row.querySelector("[data-overview-time-range]");
        select.addEventListener("change", () => {
          const duplicate = usedTimeTypes(row).includes(select.value);
          if (duplicate) { const replacement = Object.keys(timeConfig).find((type) => !usedTimeTypes(row).includes(type)); if (replacement) select.value = replacement; }
          row._xinlanRangeState = { active: "start", monthDate: new Date(), start: "", end: "", hoverEndDate: "", hour: "00", minute: "00" };
          closeAllTimePickers(); syncTimeRangeDisplay(row); refreshTimeTypeOptions();
        });
        range.addEventListener("click", (event) => { event.stopPropagation(); const segment = event.target.closest(".delivery-range-segment"); openTimePicker(row, segment?.dataset.side || getTimeState(row).active || "start"); });
        row.querySelector("button[aria-label='删除时间条件']").addEventListener("click", () => { row.remove(); if (!timeRows.children.length) addTimeRow("dye"); refreshTimeTypeOptions(); });
        timeRows.appendChild(row); syncTimeRangeDisplay(row); refreshTimeTypeOptions();
      };
      const loadTimeDraft = () => {
        timeRows.innerHTML = "";
        Object.entries(timeConfig).forEach(([kind, cfg]) => {
          const start = e(cfg.start)?.value || "", end = e(cfg.end)?.value || "";
          if (start || end) addTimeRow(kind, start, end);
        });
        if (!timeRows.children.length) addTimeRow("dye");
        refreshTimeTypeOptions();
      };
      const loadMultiDraft = () => {
        Object.entries(multiHiddenMap).forEach(([kind, hiddenId]) => {
          const selected = new Set(String(e(hiddenId)?.value || "").split(",").map((value) => value.trim()).filter(Boolean));
          popover.querySelectorAll(`[data-overview-option="${kind}"]`).forEach((input) => input.checked = selected.has(input.value));
          updateMultiSummary(kind);
        });
        syncMachineAvailability();
      };
      const baseDraftKeyMap = {
        linkageDraftOrder: "order",
        linkageDraftContract: "contract",
        linkageDraftProductCode: "productCode",
        linkageDraftSalesperson: "salesperson",
      };
      const baseAllLabel = {
        linkageDraftOrder: "全部订单号",
        linkageDraftContract: "全部合同号",
        linkageDraftProductCode: "全部产品号",
        linkageDraftSalesperson: "全部业务员",
      };
      const sortBaseText = (rows) => [...rows].sort((a, b) => String(a).localeCompare(String(b), "zh-CN", { numeric: true, sensitivity: "base" }));
      const overviewBaseRecords = () => {
        const schemes = Gt(), orderNos = new Set(schemes.flatMap((scheme) => [
          scheme.order,
          ...(scheme.chains || []).map((chain) => chain.order),
          ...(scheme.chains || []).flatMap((chain) => (Array.isArray(chain.mergeMembers) ? chain.mergeMembers : []).map((row) => row.order)),
        ]).filter(Boolean));
        return [...new Map(O.filter((row) => orderNos.has(row.order)).map((row) => [row.order, {
          order: String(row.order || ""),
          contract: xinlanOverviewContractNo(row),
          productCode: ut(row),
          salesperson: String(row.salesperson || row.orderDetail?.salesperson || ""),
        }])).values()];
      };
      const populateBaseSelect = (draftId, values, selected = "") => {
        const select = e(draftId); if (!select) return;
        const sorted = sortBaseText([...new Set(values.filter(Boolean))]);
        select.innerHTML = `<option value="">${baseAllLabel[draftId]}</option>${sorted.map((value) => `<option value="${F(value)}">${F(value)}</option>`).join("")}`;
        select.value = sorted.includes(selected) ? selected : "";
      };
      const refreshBaseLinkedOptions = () => {
        const records = overviewBaseRecords();
        let selected = Object.fromEntries(Object.keys(baseDraftMap).map((draftId) => [draftId, String(e(draftId)?.value || "")]));
        for (let pass = 0; pass < 4; pass += 1) {
          let cleared = false;
          for (const draftId of Object.keys(baseDraftMap)) {
            const key = baseDraftKeyMap[draftId];
            const allowedRecords = records.filter((record) => Object.entries(baseDraftKeyMap).every(([otherDraftId, otherKey]) => otherDraftId === draftId || !selected[otherDraftId] || record[otherKey] === selected[otherDraftId]));
            const values = [...new Set(allowedRecords.map((record) => record[key]).filter(Boolean))];
            if (selected[draftId] && !values.includes(selected[draftId])) { selected[draftId] = ""; cleared = true; }
          }
          if (!cleared) break;
        }
        for (const draftId of Object.keys(baseDraftMap)) {
          const key = baseDraftKeyMap[draftId], allowedRecords = records.filter((record) => Object.entries(baseDraftKeyMap).every(([otherDraftId, otherKey]) => otherDraftId === draftId || !selected[otherDraftId] || record[otherKey] === selected[otherDraftId]));
          populateBaseSelect(draftId, allowedRecords.map((record) => record[key]), selected[draftId]);
        }
      };
      const loadBaseDraft = () => {
        const records = overviewBaseRecords();
        Object.keys(baseDraftMap).forEach((draftId) => populateBaseSelect(draftId, records.map((record) => record[baseDraftKeyMap[draftId]]), String(e(baseDraftMap[draftId])?.value || "")));
        refreshBaseLinkedOptions();
      };
      Object.keys(baseDraftMap).forEach((draftId) => e(draftId)?.addEventListener("change", refreshBaseLinkedOptions));
      const loadDraft = () => { loadBaseDraft(); loadTimeDraft(); loadMultiDraft(); };
      const activeFilterCount = () => {
        let count = 0;
        Object.values(baseDraftMap).forEach((id) => { if (String(e(id)?.value || "").trim()) count += 1; });
        Object.values(timeConfig).forEach((cfg) => { if (e(cfg.start)?.value || e(cfg.end)?.value) count += 1; });
        Object.values(multiHiddenMap).forEach((id) => { if (String(e(id)?.value || "").trim()) count += 1; });
        if (String(e("linkageRiskTypes")?.value || "").trim()) count += 1;
        if (String(e("linkageRiskLevels")?.value || "").trim()) count += 1;
        return count;
      };
      const baseTagLabels = {
        linkageOrderFilter: "订单号",
        linkageContractFilter: "合同号",
        linkageProductCodeFilter: "产品号",
        linkageSalespersonFilter: "业务员",
      };
      const multiTagLabels = { dye: "染色线", workshop: "制造车间", machine: "机台" };
      const riskTypeLabels = { due: "交期风险", material: "物料风险", dye: "染色资源", weave: "织造资源", tooling: "工装资源" };
      const riskLevelLabels = { yellow: "黄色预警", red: "红色高风险" };
      const compactTagDate = (value, dateOnly = false) => {
        const text = String(value || "").trim();
        if (!text) return "";
        const match = text.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
        if (!match) return text;
        return dateOnly || !match[4] ? `${match[2]}/${match[3]}` : `${match[2]}/${match[3]} ${match[4]}:${match[5]}`;
      };
      const compactMultiTagText = (kind, values) => {
        const labels = values.map((value) => optionSets[kind]?.find((row) => row[0] === value)?.[1] || value);
        if (labels.length <= 2) return labels.join("、");
        return `${labels.slice(0, 2).join("、")} +${labels.length - 2}`;
      };
      const renderActiveFilterTags = () => {
        if (!activeTags || !activeTagList) return;
        const tags = [];
        Object.entries(baseTagLabels).forEach(([hiddenId, label]) => {
          const value = String(e(hiddenId)?.value || "").trim();
          if (value) tags.push({ group: "base", key: hiddenId, text: `${label}：${value}`, title: `${label}：${value}` });
        });
        Object.entries(timeConfig).forEach(([kind, cfg]) => {
          const start = String(e(cfg.start)?.value || "").trim(), end = String(e(cfg.end)?.value || "").trim();
          if (!start && !end) return;
          const startText = compactTagDate(start, !!cfg.dateOnly), endText = compactTagDate(end, !!cfg.dateOnly);
          const rangeText = startText && endText ? `${startText} — ${endText}` : startText ? `自 ${startText}` : `至 ${endText}`;
          const fullRange = start && end ? `${start} — ${end}` : start ? `自 ${start}` : `至 ${end}`;
          tags.push({ group: "time", key: kind, text: `${cfg.label}：${rangeText}`, title: `${cfg.label}：${fullRange}` });
        });
        Object.entries(multiHiddenMap).forEach(([kind, hiddenId]) => {
          const values = String(e(hiddenId)?.value || "").split(",").map((value) => value.trim()).filter(Boolean);
          if (!values.length) return;
          const fullLabels = values.map((value) => optionSets[kind]?.find((row) => row[0] === value)?.[1] || value);
          tags.push({ group: "multi", key: kind, text: `${multiTagLabels[kind]}：${compactMultiTagText(kind, values)}`, title: `${multiTagLabels[kind]}：${fullLabels.join("、")}` });
        });
        String(e("linkageRiskTypes")?.value || "").split(",").map((value) => value.trim()).filter(Boolean).forEach((value) => {
          const label = riskTypeLabels[value] || value;
          tags.push({ group: "riskType", key: value, text: `风险：${label}`, title: `风险类型：${label}` });
        });
        String(e("linkageRiskLevels")?.value || "").split(",").map((value) => value.trim()).filter(Boolean).forEach((value) => {
          const label = riskLevelLabels[value] || value;
          tags.push({ group: "riskLevel", key: value, text: `风险等级：${label}`, title: `风险等级：${label}` });
        });
        activeTagList.innerHTML = tags.map((tag) => `<span class="overview-active-filter-tag" title="${F(tag.title)}"><span>${F(tag.text)}</span><button type="button" aria-label="清除${F(tag.text)}" data-overview-active-filter-clear="${F(tag.group)}" data-overview-active-filter-key="${F(tag.key)}">×</button></span>`).join("");
        activeTags.hidden = tags.length === 0;
      };
      const updateFilterButton = () => {
        const count = activeFilterCount();
        if (countBadge) { countBadge.textContent = String(count); countBadge.hidden = false; }
        trigger.classList.toggle("active", count > 0);
        renderActiveFilterTags();
      };
      // 工具栏 overflow-x:auto 会裁掉 absolute 子元素，所以面板用 fixed，打开时按查询区位置摆位。
      const placePopover = () => {
        if (!popover.classList.contains("open")) return;
        const rect = wrap.getBoundingClientRect();
        const vw = window.innerWidth || document.documentElement.clientWidth;
        const vh = window.innerHeight || document.documentElement.clientHeight;
        const width = popover.offsetWidth || 620, height = popover.offsetHeight || 560;
        let left = rect.left;
        if (left + width > vw - 8) left = vw - width - 8;
        if (left < 8) left = 8;
        let top = rect.top + 39;
        if (top + height > vh - 8 && rect.top - height - 7 > 8) top = rect.top - height - 7;
        if (top + height > vh - 8) top = Math.max(8, vh - height - 8);
        popover.style.left = `${left}px`;
        popover.style.top = `${top}px`;
      };
      const closePopover = () => {
        popover.classList.remove("open");
        trigger.setAttribute("aria-expanded", "false");
        closeMultiMenus();
        closeAllTimePickers();
      };
      const openPopover = () => {
        loadDraft();
        popover.classList.add("open");
        trigger.setAttribute("aria-expanded", "true");
        placePopover();
      };
      trigger.addEventListener("click", (event) => {
        event.stopPropagation();
        popover.classList.contains("open") ? closePopover() : openPopover();
      });
      popover.addEventListener("click", (event) => {
        event.stopPropagation();
        if (!event.target.closest("[data-overview-multi]")) closeMultiMenus();
        if (!event.target.closest("[data-overview-time-range]") && !event.target.closest("[data-overview-date-picker]")) closeAllTimePickers();
      });
      closeBtn?.addEventListener("click", closePopover);
      cancelBtn?.addEventListener("click", closePopover);
      addTimeBtn?.addEventListener("click", () => addTimeRow());
      applyBtn?.addEventListener("click", () => {
        Object.entries(baseDraftMap).forEach(([draftId, hiddenId]) => { if (e(hiddenId)) e(hiddenId).value = String(e(draftId)?.value || "").trim(); });
        Object.values(timeConfig).forEach((cfg) => { if (e(cfg.start)) e(cfg.start).value = ""; if (e(cfg.end)) e(cfg.end).value = ""; });
        for (const row of timeRows.querySelectorAll(".overview-time-filter-row")) {
          const kind = row.querySelector("select")?.value, cfg = timeConfig[kind], state = getTimeState(row);
          if (!cfg) continue;
          let start = normalizeRangeDateTime(state.start), end = normalizeRangeDateTime(state.end);
          if (start && end && end < start) { he(`${cfg.label}的结束时间不能早于开始时间`, "warning"); openTimePicker(row, "end"); return; }
          if (cfg.dateOnly) { start = rangeDatePart(start); end = rangeDatePart(end); }
          if (e(cfg.start)) e(cfg.start).value = start;
          if (e(cfg.end)) e(cfg.end).value = end;
        }
        Object.entries(multiHiddenMap).forEach(([kind, hiddenId]) => { if (e(hiddenId)) e(hiddenId).value = selectedDraftValues(kind).join(","); });
        updateFilterButton();
        closePopover();
        ce();
      });
      resetBtn?.addEventListener("click", () => {
        if (search) search.value = "";
        searchClear?.classList.remove("show");
        Object.values(baseDraftMap).forEach((id) => { if (e(id)) e(id).value = ""; });
        Object.values(timeConfig).forEach((cfg) => { if (e(cfg.start)) e(cfg.start).value = ""; if (e(cfg.end)) e(cfg.end).value = ""; });
        Object.values(multiHiddenMap).forEach((id) => { if (e(id)) e(id).value = ""; });
        if (e("linkageRiskTypes")) e("linkageRiskTypes").value = "";
        if (e("linkageRiskLevels")) e("linkageRiskLevels").value = "";
        window.xinlanSyncRiskFilterUI?.();
        loadDraft();
        updateFilterButton();
        closePopover();
        ce();
      });
      activeTagList?.addEventListener("click", (event) => {
        const button = event.target.closest("[data-overview-active-filter-clear]");
        if (!button) return;
        event.stopPropagation();
        const group = button.dataset.overviewActiveFilterClear, key = button.dataset.overviewActiveFilterKey;
        if (group === "base") { if (e(key)) e(key).value = ""; }
        if (group === "time" && timeConfig[key]) {
          const cfg = timeConfig[key];
          if (e(cfg.start)) e(cfg.start).value = "";
          if (e(cfg.end)) e(cfg.end).value = "";
        }
        if (group === "multi" && multiHiddenMap[key]) { if (e(multiHiddenMap[key])) e(multiHiddenMap[key]).value = ""; }
        if (group === "riskType") {
          const values = String(e("linkageRiskTypes")?.value || "").split(",").map((value) => value.trim()).filter(Boolean).filter((value) => value !== key);
          if (e("linkageRiskTypes")) e("linkageRiskTypes").value = values.join(",");
          window.xinlanSyncRiskFilterUI?.();
        }
        if (group === "riskLevel") {
          const values = String(e("linkageRiskLevels")?.value || "").split(",").map((value) => value.trim()).filter(Boolean).filter((value) => value !== key);
          if (e("linkageRiskLevels")) e("linkageRiskLevels").value = values.join(",");
          window.xinlanSyncRiskFilterUI?.();
        }
        if (popover.classList.contains("open")) loadDraft();
        updateFilterButton();
        ce();
      });
      document.addEventListener("click", (event) => { if (!wrap.contains(event.target)) closePopover(); });
      document.addEventListener("keydown", (event) => { if (event.key === "Escape") closePopover(); });
      const repositionOverlays = () => { placePopover(); timeRows.querySelectorAll(".overview-time-filter-row").forEach(positionTimePicker); };
      window.addEventListener("resize", repositionOverlays);
      document.addEventListener("scroll", repositionOverlays, true);
      window.xinlanUpdateOverviewFilterTags = updateFilterButton;
      updateFilterButton();
    })(),
    (() => {
      const wrap = e("linkageRiskFilter"), trigger = e("linkageRiskFilterBtn"), popover = e("linkageRiskPopover"), clearBtn = e("linkageRiskClear");
      if (!wrap || !trigger || !popover) return;
      const typeInputs = [...popover.querySelectorAll("[data-linkage-risk-type]")], levelInputs = [...popover.querySelectorAll("[data-linkage-risk-level]")];
      const valuesFromHidden = (id) => new Set(String(e(id)?.value || "").split(",").map((value) => value.trim()).filter(Boolean));
      const syncFromHidden = () => {
        const types = valuesFromHidden("linkageRiskTypes"), levels = valuesFromHidden("linkageRiskLevels");
        typeInputs.forEach((input) => input.checked = types.has(input.value));
        levelInputs.forEach((input) => input.checked = levels.has(input.value));
        trigger.classList.toggle("active", types.size > 0 || levels.size > 0);
      };
      const commit = () => {
        if (e("linkageRiskTypes")) e("linkageRiskTypes").value = typeInputs.filter((input) => input.checked).map((input) => input.value).join(",");
        if (e("linkageRiskLevels")) e("linkageRiskLevels").value = levelInputs.filter((input) => input.checked).map((input) => input.value).join(",");
        syncFromHidden();
        window.xinlanUpdateOverviewFilterTags?.();
        ce();
      };
      // 工具栏 overflow-x:auto 会裁掉 absolute 子元素，所以浮层用 fixed，打开时按按钮位置摆位。
      const place = () => {
        if (!popover.classList.contains("open")) return;
        const rect = trigger.getBoundingClientRect();
        const vw = window.innerWidth || document.documentElement.clientWidth;
        const vh = window.innerHeight || document.documentElement.clientHeight;
        const width = popover.offsetWidth || 250, height = popover.offsetHeight || 230;
        let left = rect.right - width;
        if (left + width > vw - 8) left = vw - width - 8;
        if (left < 8) left = 8;
        let top = rect.bottom + 6;
        if (top + height > vh - 8 && rect.top - height - 6 > 8) top = rect.top - height - 6;
        if (top + height > vh - 8) top = Math.max(8, vh - height - 8);
        popover.style.left = `${left}px`;
        popover.style.top = `${top}px`;
      };
      const close = () => { popover.classList.remove("open"); trigger.setAttribute("aria-expanded", "false"); };
      trigger.addEventListener("click", (event) => {
        event.stopPropagation();
        const willOpen = !popover.classList.contains("open");
        popover.classList.toggle("open", willOpen);
        trigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
        place();
      });
      popover.addEventListener("click", (event) => event.stopPropagation());
      [...typeInputs, ...levelInputs].forEach((input) => input.addEventListener("change", commit));
      clearBtn?.addEventListener("click", () => {
        typeInputs.forEach((input) => input.checked = false);
        levelInputs.forEach((input) => input.checked = false);
        commit();
      });
      document.addEventListener("click", (event) => { if (!wrap.contains(event.target)) close(); });
      document.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });
      window.addEventListener("resize", place);
      document.addEventListener("scroll", place, true);
      window.xinlanSyncRiskFilterUI = syncFromHidden;
      syncFromHidden();
    })(),
    document.querySelectorAll("[data-chain-filter]").forEach((node) =>
      node.addEventListener("click", () => {
        const nextFilter = node.dataset.chainFilter;
        nextFilter !== c && wt.clear();
        if (nextFilter !== "pending" && overviewAdjustMode) {
          overviewAdjustMode = !1;
          overviewDraftOrder = [];
          overviewOrderDirty = !1;
          xinlanClearOverviewDragState(e("linkageList"));
        }
        if (nextFilter !== "pending") {
          overviewPendingStage = "all";
        }
        ((c = nextFilter),
          document
            .querySelectorAll("[data-chain-filter]")
            .forEach((t) => t.classList.toggle("active", t === node)),
          xinlanSyncOverviewPendingStageUi(),
          xinlanSyncOverviewAdjustUi(),
          ce(),
          xinlanRenderExecutionBar());
      }),
    ));
  document.querySelectorAll("[data-pending-stage]").forEach((button) =>
    button.addEventListener("click", () => {
      const nextStage = button.dataset.pendingStage || "all";
      nextStage !== overviewPendingStage && wt.clear();
      if (c !== "pending") {
        c = "pending";
        document
          .querySelectorAll("[data-chain-filter]")
          .forEach((node) => node.classList.toggle("active", node.dataset.chainFilter === "pending"));
      }
      overviewPendingStage = nextStage;
      xinlanSyncOverviewPendingStageUi();
      xinlanSyncOverviewAdjustUi();
      ce();
      xinlanRenderExecutionBar();
    }),
  );
  e("overviewOrderAdjustBtn")?.addEventListener("click", () => {
    if (overviewAdjustMode) {
      xinlanSaveOverviewOrder();
    } else {
      xinlanBeginOverviewOrderAdjust();
    }
  });
  e("overviewOrderCancelBtn")?.addEventListener("click", () => {
    xinlanCancelOverviewOrderAdjust();
  });
  xinlanSyncOverviewAdjustUi();
  xinlanSyncOverviewPendingStageUi();
  e("selectCurrentChains")?.addEventListener("change", (event) => {
    const visibleSchemes = xinlanOverviewFilteredSchemes(Gt()),
      targets = xinlanOverviewSelectTargets(visibleSchemes);
    if (!targets.length) {
      event.target.checked = false;
      return;
    }
    targets.forEach((chain) => (event.target.checked ? wt.add(chain.id) : wt.delete(chain.id)));
    ce();
    xinlanRenderExecutionBar();
    he(event.target.checked ? `已选择当前结果中的${targets.length}条可操作链路` : "已取消当前结果选择", "success");
  });
  const It = e("pendingSearch"),
    Qt = e("pendingSearchClear"),
    jt = e("pendingSearchMode"),
    Rt = e("pendingTextPanel"),
    Ht = e("pendingDuePanel"),
    Wt = e("pendingDueStart"),
    Zt = e("pendingDueEnd");
  function Kt() {
    const e = "due" === v ? Wt.value || Zt.value : It.value;
    Qt.classList.toggle("show", !!e);
  }
  function Jt() {
    ((v = jt.value),
      Rt.classList.toggle("active", "text" === v),
      Ht.classList.toggle("active", "due" === v),
      Kt(),
      pt());
  }
  function Ft(e) {
    return e.schemeGroupId
      ? e.schemeGroupId
      : void 0 !== e.round && null !== e.round
        ? `SCH-${e.order}-${String(e.round).padStart(2, "0")}`
        : `CHAIN-${e.id}`;
  }
  function xinlanNormalizeBatchNo(value) {
    const text = String(value ?? "").trim();
    if (!text || "—" === text) return "—";
    const draft = text.startsWith("拟"),
      raw = draft ? text.slice(1) : text,
      shortMatch = raw.match(/^PC-(\d+)$/i),
      legacyMatch = raw.match(/^PC\d{6}-(\d+)$/i),
      match = shortMatch || legacyMatch;
    return match
      ? `${draft ? "拟" : ""}PC-${String(Number(match[1])).padStart(2, "0")}`
      : text;
  }
  function xinlanBatchDisplay(value, confirmed = !0) {
    const normalized = xinlanNormalizeBatchNo(value);
    if ("—" === normalized) return normalized;
    const raw = normalized.replace(/^拟/, "");
    return confirmed ? raw : `拟${raw}`;
  }
  function xinlanChainBatchNo(chain) {
    if (chain.batchNo) return xinlanBatchDisplay(chain.batchNo, !0);
    const siblings = E.filter((item) => item.order === chain.order),
      index = siblings.findIndex((item) => item.id === chain.id);
    return `PC-${String(Math.max(0, index) + 1).padStart(2, "0")}`;
  }
  function xinlanBatchSequence(chain) {
    const match = xinlanChainBatchNo(chain).match(/PC-(\d+)/i);
    return match ? Number(match[1]) : 999;
  }
  function xinlanExecutionQty(chain) {
    return Math.max(0, Number(chain?.executionQty ?? chain?.qty) || 0);
  }
  function xinlanOrderContributionQty(chain) {
    return Math.max(0, Number(chain?.orderContributionQty ?? chain?.qty) || 0);
  }
  function xinlanInferSpec(product) {
    const text = String(product || "");
    if (text.includes("弹力")) return "C32×C32+40D / 128×60";
    if (text.includes("轻薄") || text.includes("衬衫")) return "C40×C40 / 133×72";
    if (text.includes("再生")) return "RC21×RC21 / 108×58";
    if (text.includes("帆布")) return "C16×C16 / 88×54";
    if (text.includes("府绸")) return "C40×C40 / 133×72";
    return "C32×C32 / 128×60";
  }
  function xinlanTaskWindow(plan) {
    return plan?.start
      ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(plan))} 至 ${xinlanFormatGanttDateTime(xinlanGanttEndDate(plan))}`
      : "待联动排产";
  }
  function xinlanConclusionTaskMeta(plan, chain, kind) {
    const isDye = kind === "dye",
      planned = xinlanChainPlanned(chain),
      taskLabel = isDye ? "染色任务" : "织造任务",
      equipmentLabel = isDye ? "产线" : "织机",
      quantityLabel = isDye ? "染色量" : "织造量",
      deviceId = String(plan?.machine || plan?.suggestedMachine || "").trim(),
      device = deviceId ? me(deviceId) : null,
      deviceText = deviceId
        ? `${device?.name || deviceId}${device?.id && device.name !== device.id ? `（${device.id}）` : ""}`
        : isDye
          ? "产线待匹配"
          : "织机待匹配",
      sourceText = !planned
        ? "正式排产后倒算"
        : plan?.manualAdjusted
        ? (plan?.manualAdjustmentLabel || "人工调整")
        : plan?.deviceMode === "fixed"
          ? "固定工艺"
          : plan?.machine && plan?.start
            ? "最终排定"
            : "推荐",
      startDate = plan?.start ? xinlanGanttStartDate(plan) : null,
      endDate = plan?.start ? xinlanGanttEndDate(plan) : null,
      start = startDate ? xinlanFormatGanttDateTime(startDate) : "",
      end = endDate ? xinlanFormatGanttDateTime(endDate) : "",
      compactDate = (value) => value ? value.replace(/^\d{4}\//, "") : "—",
      status = String(plan?.status || ""),
      chainLifecycle = xinlanChainLifecycleText(chain),
      chainState = xinlanChainLifecycleState(chain),
      completed = status === "completed",
      running = status === "running";
    let statusText = "待生成",
      statusClass = "warn",
      windowLabel = "计划时窗",
      // 试排任务也可能已经返回真实 start/end。只要时间存在就展示，
      // 不因尚未锁定而用默认文案覆盖实际时间；正式锁定状态仍由 planned 单独表示。
      windowText = start && end ? `${compactDate(start)}—${compactDate(end)}` : "正式排产时计算";
    if (completed) {
      statusText = "已完成";
      statusClass = "ok";
      windowLabel = "实际时窗";
    } else if (running) {
      statusText = "生产中";
      statusClass = "ok";
      windowLabel = "执行时窗";
      windowText = start && end ? `已开工 ${compactDate(start)}｜预计 ${compactDate(end)}` : "MES执行中";
    } else if (chainState === "mes") {
      statusText = chainLifecycle.title;
      statusClass = chainLifecycle.title.includes("失败") ? "bad" : chainLifecycle.title.includes("中") ? "warn" : "ok";
    } else if (planned || status === "locked") {
      statusText = "已排产";
      statusClass = "ok";
    } else if (start) {
      statusText = "待正式排产";
      statusClass = "warn";
    }
    const qty = Math.max(0, Number(isDye && chain.conclusionMembers ? chain.mergedTaskShares?.[plan?.id] ?? plan?.qty : plan?.qty) || 0),
      durationHours = Math.max(0.5, xinlanGanttDurationHours(plan)),
      mergeMembers = Array.isArray(chain?.mergeMembers) ? chain.mergeMembers : [],
      relatedCount = new Set(mergeMembers.map((row) => `${row?.order || ""}|${row?.batch || row?.batchNo || ""}`)).size,
      sharedText = isDye && relatedCount > 1 ? `共用染色任务 · 关联${relatedCount}个批次` : "";
    return {
      isDye,
      taskLabel,
      equipmentLabel,
      quantityLabel,
      deviceText,
      sourceText,
      statusText,
      statusClass,
      windowLabel,
      windowText,
      qty,
      durationHours,
      sharedText,
    };
  }
  function xinlanConclusionTaskCardHtml(plan, chain, kind) {
    const meta = xinlanConclusionTaskMeta(plan, chain, kind),
      candidates = xinlanCandidateMachines(plan),
      primaryMachineId = String(plan?.machine || plan?.suggestedMachine || "").trim(),
      alternativeCandidates = candidates.filter((machine) => machine?.id && machine.id !== primaryMachineId),
      candidateText = alternativeCandidates.length
        ? alternativeCandidates.map((machine) => `${machine.name || machine.id}${machine.id && machine.name !== machine.id ? `（${machine.id}）` : ""}`).join("、")
        : "无其他候选",
      candidateMetricHtml = alternativeCandidates.length
        ? `<span class="candidate-count-metric"><i>候选设备</i><b>候选${alternativeCandidates.length}台<span class="candidate-inline-tip" tabindex="0" aria-label="候选设备完整列表"><span class="candidate-inline-mark" aria-hidden="true">!</span><span class="candidate-inline-panel"><b>候选设备</b>${alternativeCandidates.map((machine, index) => `<em><i>${index + 1}</i>${F(`${machine.name || machine.id}${machine.id && machine.name !== machine.id ? `（${machine.id}）` : ""} · ${xinlanMachineStatusText(machine)}`)}</em>`).join("")}</span></span></b></span>`
        : '<span class="candidate-count-metric empty"><i>候选设备</i><b>无其他候选</b></span>',
      relatedRows = kind === "dye" && Array.isArray(chain?.mergeMembers) && chain.mergeMembers.length > 1
        ? chain.mergeMembers.map((row) => `${row.order || "—"} · ${row.batch || row.batchNo || "批次待维护"} · ${Number(row.qty || 0).toLocaleString()}米`).join("；")
        : `${plan?.order || chain?.order || "—"} · ${plan?.batchNo || xinlanChainBatchNo(chain)}`,
      processText = [plan?.process, plan?.color].filter(Boolean).join(" · ") || "工艺信息待维护",
      decisionReasons = Array.isArray(plan?.apsMachineDecision?.reasons) && plan.apsMachineDecision.reasons.length
        ? plan.apsMachineDecision.reasons.join("；")
        : meta.sourceText === "固定工艺"
          ? "由已绑定工艺卡确定设备"
          : "根据设备能力、交期、负荷与连续性综合确定",
      mesText = chain?.mesTaskNo || plan?.mesTaskNo || (xinlanChainLifecycleState(chain) === "mes" ? "MES任务已生成" : "待下发MES后生成"),
      taskNo = plan?.id || "任务待生成";
    const sourceBadge = meta.sourceText === "固定工艺" ? "" : `<small>${F(meta.sourceText)}</small>`;
    return `<article class="batch-result-task task-inline-card ${kind}"><div class="task-inline-primary"><strong>${F(taskNo)}</strong><em class="${meta.statusClass}">${F(meta.statusText)}</em></div>${meta.sharedText ? `<span class="task-shared-chip">${F(meta.sharedText)}</span>` : ""}<p class="task-inline-equipment"><span>${meta.equipmentLabel}</span><b>${F(meta.deviceText)}</b>${sourceBadge}</p><div class="batch-task-metrics dye-detail-metrics"><span><i>${meta.windowLabel}</i><b>${F(meta.windowText)}</b></span><span><i>${meta.quantityLabel}</i><b>${meta.qty.toLocaleString()}米</b></span><span><i>预计工时</i><b>${meta.durationHours.toLocaleString()}小时</b></span><span><i>工艺</i><b>${F(processText)}</b></span><span><i>关联订单 / 批次</i><b>${F(relatedRows)}</b></span>${candidateMetricHtml}<span class="wide decision"><i>排产依据</i><b>${F(decisionReasons)}</b></span></div></article>`;
  }
  function xinlanConclusionTaskDetailHtml(plan, chain, kind) {
    const meta = xinlanConclusionTaskMeta(plan, chain, kind),
      candidates = xinlanCandidateMachines(plan),
      candidateText = candidates.length
        ? candidates.map((machine) => `${machine.name || machine.id}${machine.id && machine.name !== machine.id ? `（${machine.id}）` : ""}`).join("、")
        : "无其他候选",
      relatedRows = kind === "dye" && Array.isArray(chain?.mergeMembers) && chain.mergeMembers.length > 1
        ? chain.mergeMembers.map((row) => `${row.order || "—"} · ${row.batch || row.batchNo || "批次待维护"} · ${Number(row.qty || 0).toLocaleString()}米`).join("；")
        : `${plan?.order || chain?.order || "—"} · ${plan?.batchNo || xinlanChainBatchNo(chain)}`,
      processText = [plan?.process, plan?.color].filter(Boolean).join(" · ") || "工艺信息待维护",
      decisionReasons = Array.isArray(plan?.apsMachineDecision?.reasons) && plan.apsMachineDecision.reasons.length
        ? plan.apsMachineDecision.reasons.join("；")
        : meta.sourceText === "固定工艺"
          ? "由已绑定工艺卡确定设备"
          : "根据设备能力、交期、负荷与连续性综合确定",
      mesText = chain?.mesTaskNo || plan?.mesTaskNo || (xinlanChainLifecycleState(chain) === "mes" ? "MES任务已生成" : "待下发MES后生成");
    return `<div class="conclusion-task-detail-layer" role="dialog" aria-modal="true" aria-label="${F(meta.taskLabel)}明细"><button type="button" class="conclusion-task-detail-backdrop" data-conclusion-task-detail-close aria-label="关闭任务明细"></button><aside class="conclusion-task-detail-panel"><div class="conclusion-task-detail-head"><div><span>${F(meta.taskLabel)}明细</span><b>${F(plan?.id || "任务待生成")}</b><small>${F(chain?.order || plan?.order || "—")} · ${F(xinlanChainBatchNo(chain))}</small></div><button type="button" data-conclusion-task-detail-close aria-label="关闭">×</button></div><div class="conclusion-task-detail-body"><section class="conclusion-task-detail-status ${meta.statusClass}"><span>当前状态</span><b>${F(meta.statusText)}</b><small>${F(xinlanChainLifecycleText(chain).detail || "")}</small></section><div class="conclusion-task-detail-grid"><div><span>${meta.equipmentLabel}</span><b>${F(meta.deviceText)}</b><small>${F(meta.sourceText)}</small></div><div><span>${meta.windowLabel}</span><b>${F(meta.windowText)}</b></div><div><span>${meta.quantityLabel}</span><b>${meta.qty.toLocaleString()}米</b></div><div><span>预计工时</span><b>${meta.durationHours.toLocaleString()}小时</b></div><div class="wide"><span>关联订单 / 批次</span><b>${F(relatedRows)}</b></div><div class="wide"><span>工艺</span><b>${F(processText)}</b></div><div class="wide"><span>设备候选</span><b>${F(candidateText)}</b></div><div class="wide"><span>排产依据</span><b>${F(decisionReasons)}</b></div><div class="wide"><span>MES任务</span><b>${F(mesText)}</b></div></div></div></aside></div>`;
  }
  function xinlanSchemeTechCardMeta(scheme) {
    const chains = Array.isArray(scheme?.chains) ? scheme.chains : [scheme].filter(Boolean),
      source = O.find((row) => row.order === scheme?.order),
      plan = A.find((row) => row.order === scheme?.order && row.techCardNo),
      chain = chains.find((row) => row?.techCardNo) || chains[0] || {},
      cardNo = source?.techCard?.cardNo || chain.techCardNo || plan?.techCardNo || "",
      version = source?.techCard?.version || chain.techCardVersion || plan?.techCardVersion || "V1.0",
      status = source?.techCard?.status || chain.techCardStatus || plan?.techCardStatus || "已生效",
      bindAt = source?.techCard?.bindAt || chain.techCardBindAt || plan?.techCardBindAt || "—";
    return {
      bound: Boolean(cardNo),
      // 后端正式排产校验的是"订单有 ACTIVE 工艺卡绑定"，比批次上的路线更权威；
      // 只有后端明确回传未绑定时才判否，字段缺失（历史数据源）时不改变原判定。
      backendBound: ![plan, ...chains].some((row) => row && row.techCardBound === false),
      cardNo,
      version,
      status,
      bindAt,
    };
  }
  function xinlanSchemeCanEnterOverview(scheme) {
    return xinlanSchemeTechCardMeta(scheme).bound;
  }
  function Gt() {
    window.__cnt = window.__cnt || { alloc: 0, needAt: 0, gt: 0, base: 0 }; window.__cnt.gt++;
    const e = new Map();
    return (
      E.forEach((t) => {
        const a = Ft(t);
        e.has(a) ||
          e.set(a, {
            id: a,
            source: t.source || "local",
            chains: [],
            order: t.order,
            sales:
              t.sales ||
              A.find((plan) => plan.order === t.order && plan.sales)?.sales ||
              O.find((order) => order.order === t.order)?.sales ||
              "—",
            customer:
              t.customer ||
              A.find((plan) => plan.order === t.order && plan.customer)?.customer ||
              O.find((order) => order.order === t.order)?.customer ||
              "—",
            product: t.product,
            color: t.color,
            due: t.due,
            round: t.round,
            schemeGroupNo:
              t.schemeGroupNo ||
              (void 0 !== t.round && null !== t.round
                ? `第 ${t.round} 轮确认方案`
                : a),
          });
        const s = e.get(a);
        (s.chains.push(t), t.due < s.due && (s.due = t.due));
      }),
      [...e.values()]
        .map(
          (e) => (
            (e.source = e.chains.length && e.chains.every((chain) => chain.source === "backend") ? "backend" : "local"),
            (e.qty = e.chains.reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0)),
            (e.executionQty = e.chains.reduce((sum, chain) => sum + xinlanExecutionQty(chain), 0)),
            (e.beamQty = e.chains.reduce(
              (e, t) => e + (Number(t.beamQty) || 0),
              0,
            )),
            (e.batchNos = e.chains.map((e) => xinlanChainBatchNo(e))),
            (e.dyes = e.chains.flatMap((e) =>
              e.dyeIds.map((e) => A.find((t) => t.id === e)).filter(Boolean),
            )),
            (e.weaves = e.chains.flatMap((chain) => xinlanChainWeaves(chain))),
            (e.apsPriorityTrace = e.chains.find((chain) => chain.apsPriorityTrace)?.apsPriorityTrace || null),
            e
          ),
        )
        // 总览必须保留全部已生成生产链路。工艺卡缺失属于前置阻断，
        // 应在链路中显示并禁止正式排产，不能在进入总览前直接隐藏。
        .sort(
          (e, t) =>
            e.due.localeCompare(t.due) || e.order.localeCompare(t.order),
        )
    );
  }
  function Vt(e) {
    return Gt().find((t) => t.id === e) || null;
  }
  function Yt(e) {
    return e.chains.filter((e) => "locked" !== gt(e) && !e.linkedScheduled);
  }
  function Xt(e) {
    const chains = Array.isArray(e?.chains) ? e.chains : [];
    if (!chains.length) return "pending";
    if (chains.every((chain) => chain.dispatchStatus === "RECEIVED") || chains.some((chain) => chain.published || ["RECEIVED", "PARTIAL", "FAILED"].includes(chain.dispatchStatus))) return "mes";
    if (chains.every((chain) => chain.linkedScheduled || "locked" === gt(chain))) return "formal";
    if (chains.some((chain) => chain.trialScheduled)) return "pending";
    return "pending";
  }
  function xinlanSchemeOverviewBucket(scheme) {
    const lifecycle = Xt(scheme),
      chains = Array.isArray(scheme?.chains) ? scheme.chains : [],
      tasks = chains.flatMap((chain) => Ct(chain)),
      allCompleted = tasks.length > 0 && tasks.every((plan) => plan?.status === "completed"),
      anyRunning = tasks.some((plan) => plan?.status === "running"),
      executionException =
        chains.some((chain) =>
          chain?.linkedScheduleException ||
          chain?.formalScheduleException ||
          ["FAILED", "PARTIAL"].includes(chain?.dispatchStatus),
        ) ||
        tasks.some((plan) => Boolean(plan?.risk || plan?.conflict));

    // 生产中、已完成链路不再重复执行正式排产前置检查。
    // 此阶段只依据MES回执、设备/任务冲突等真实执行异常进入风险。
    if (allCompleted || anyRunning) return executionException ? "risk" : lifecycle;

    const precheck = xinlanSchemeFormalReadinessCheck(scheme),
      conclusion = xinlanSchemeFormalConclusion(scheme, precheck),
      preScheduleRisk =
        lifecycle === "pending" &&
        (precheck.blockers.length > 0 || precheck.warnings.length > 0),
      postLockRisk =
        lifecycle !== "pending" &&
        (precheck.blockers.length > 0 ||
          precheck.blockingWarnings.length > 0 ||
          precheck.warnings.some(({ item }) => item?.key !== "due")),
      baseRisk =
        (conclusion && ["warn", "bad"].includes(conclusion.className) && conclusion.stateCode !== "UNCHECKED") ||
        preScheduleRisk ||
        postLockRisk ||
        executionException;
    if (baseRisk) return "risk";
    // 待排产阶段的工装“待分配”属于正常过程，不因此进入风险；
    // 正式排产或MES阶段仍呈黄色/红色的资源、原纱结果才归入风险。
    if (lifecycle !== "pending") {
      const yarn = zt(scheme),
        resourceGroups = xinlanWeavingResourceGroups(scheme, scheme);
      if (
        ["warn", "bad"].includes(yarn.className) ||
        resourceGroups.some((group) => ["warn", "bad"].includes(group.className))
      ) return "risk";
    }
    return lifecycle;
  }
  function xinlanYarnPrepFeedback(chain) {
    const received=chain?.preparationFeedback?.YARN;
    if(received)return {status:received.defaulted?'':({COMPLETED:'completed',IN_PROGRESS:'preparing',PENDING:'pending',FAILED:'failed'})[received.status],
      source:received.source||'',message:received.message||'',
      realtime:!received.defaulted,assumedCompleted:received.defaulted===true,preparedKg:null,
      updatedAt:received.defaulted?'':received.actual_at,completedAt:!received.defaulted&&received.status==='COMPLETED'?received.actual_at:''};
    const raw = String(chain?.yarnPrepStatus || chain?.yarnPreparationStatus || "").trim().toLowerCase();
    // 第三方历史报文仍可能回传“备纱完成/备纱中”，两套叫法都要认。
    const status = ["completed", "done", "领纱完成", "备纱完成"].includes(raw)
      ? "completed"
      : ["preparing", "in_progress", "processing", "领纱中", "备纱中"].includes(raw)
        ? "preparing"
        : "";
    return {
      status,
      source: "",
      message: "",
      realtime: (chain?.hasThirdPartyStatus === true || chain?.hasRealtimeStatus === true ||
        /MES|WMS|ERP|第三方|报工|回传/i.test(String(chain?.yarnPrepStatusSource || chain?.feedbackSource || chain?.statusSource || ''))) && xinlanTaskRealtimeStatusEnabled(chain, [
        "yarnPrepStatus",
        "yarnPreparationStatus",
        "yarnPreparedKg",
        "preparedYarnKg",
        "yarnPrepUpdatedAt",
        "yarnPreparationUpdatedAt",
        "yarnPrepCompletedAt",
        "yarnPreparationCompletedAt",
      ]) && Boolean(status),
      preparedKg: Number(chain?.yarnPreparedKg || chain?.preparedYarnKg || 0),
      updatedAt: chain?.yarnPrepUpdatedAt || chain?.yarnPreparationUpdatedAt || "",
      completedAt: chain?.yarnPrepCompletedAt || chain?.yarnPreparationCompletedAt || "",
    };
  }
  function zt(e) {
    const results = e.chains.map(St),
      known = results.length > 0 && results.every((row) => row.known),
      stockReady = known && results.every((row) => Number(row.preShortage || 0) === 0),
      ready = known && results.every((row) => row.finalReady),
      supplyReady = known && results.every((row) => Number(row.supplyShortage || 0) === 0),
      formal = e.chains.length > 0 && e.chains.every((chain) => xinlanChainPlanned(chain)),
      // 总览卡片必须与“原纱采购与到货”抽屉使用同一份订单工艺卡明细。
      // 旧逻辑只累加 St() 的主纱分配，导致一单同时有经纱和纬纱时显示成 1 种。
      schemeMaterialRows = e.chains.flatMap((chain) => {
        const base = xinlanYarnBase(chain);
        return (base.materialRows || []).map((row) => ({ ...row, chainId: chain.id }));
      }),
      schemeMaterialCodes = new Set(schemeMaterialRows.map((row) => String(row.code || "").trim()).filter(Boolean)),
      // 逐链路·逐物料的需求构成，直接复用上面这份 schemeMaterialRows，不再二次算工艺卡。
      // 需求格是方案级合计（Σ链路×Σ物料），数量格是批次级的，层级不同会被读成
      // 「数量不同、需求也相同」，所以把构成放进 title；协议 §7.4 的五个字段一位不动。
      demandBreakdown = e.chains.map((chain) => {
        const rows = schemeMaterialRows.filter((row) => row.chainId === chain.id && Number(row.required) > 0);
        return {
          batchNo: xinlanChainBatchNo(chain),
          qty: xinlanOrderContributionQty(chain),
          rows,
          demandKg: Math.round(rows.reduce((sum, row) => sum + (Number(row.required) || 0), 0)),
        };
      }),
      schemeSupply = (() => {
        const materials = new Map();
        e.chains.forEach((chain) => {
          const payload = xinlanYarnSupplyPayload(chain);
          (payload.materials || []).forEach((material) => {
            const code = String(material.code || "").trim();
            if (!code || materials.has(code)) {
              if (code && materials.has(code)) materials.get(code).demand += Number(material.demandKg || 0);
              return;
            }
            const detail = window.XinlanYarnInventoryBridge?.getSupplyDetail?.({
              ...payload,
              code,
              demandKg: Number(material.demandKg || 0),
            }) || {};
            const deadline = String(payload.latestAt || detail.latestAt || "").replaceAll("/", "-").slice(0, 10);
            const rows = xinlanMergeYarnSupplyRows(detail);
            const transit = rows.reduce((sum, row) => {
              const eta = String(row.latest || row.eta || "").replaceAll("/", "-").slice(0, 10);
              return sum + (!deadline || !eta || eta <= deadline ? Number(row.remaining || 0) : 0);
            }, 0);
            materials.set(code, {
              demand: Number(material.demandKg || 0),
              stock: Number(detail.available ?? detail.stock ?? material.stockKg ?? 0),
              transit,
            });
          });
        });
        const rows = [...materials.values()];
        return {
          stock: rows.reduce((sum, row) => sum + row.stock, 0),
          transit: rows.reduce((sum, row) => sum + row.transit, 0),
          shortage: rows.reduce((sum, row) => sum + Math.max(0, row.demand - row.stock), 0),
          supplyShortage: rows.reduce((sum, row) => sum + Math.max(0, row.demand - row.stock - row.transit), 0),
        };
      })(),
      authoritativeSupply = results.every(row => row.source === "backend") ? (() => {
        const materials = new Map();
        e.chains.forEach(chain => {
          const row = window.XinlanReadinessBridge?.get(chain.order, chain.batchNo);
          (row?.yarns || []).forEach(yarn => {
            const code = String(yarn.material_code || "");
            if (!code || materials.has(code)) return;
            const inbound = Math.max(0, Number(yarn.inbound_qty) || 0);
            materials.set(code, {stock: Math.max(0, Number(yarn.spot_available_qty ?? (Number(yarn.net_available_qty || 0) - inbound)) || 0), inbound});
          });
        });
        return {stock: [...materials.values()].reduce((total, row) => total + row.stock, 0),
          inbound: [...materials.values()].reduce((total, row) => total + row.inbound, 0)};
      })() : null,
      demandKg = schemeMaterialRows.length
        ? schemeMaterialRows.reduce((sum, row) => sum + (Number(row.required) || 0), 0)
        : results.reduce((sum, row) => sum + (row.demandKg || 0), 0),
      stockAllocatedKg = known
        ? (authoritativeSupply ? authoritativeSupply.stock
          : schemeMaterialCodes.size ? schemeSupply.stock : results.reduce((sum, row) => sum + (row.stockAllocatedKg || 0), 0))
        : null,
      inTransitKg = known
        ? (authoritativeSupply ? authoritativeSupply.inbound
          : schemeMaterialCodes.size ? schemeSupply.transit : results.reduce((sum, row) => sum + (row.inTransitKg || 0), 0))
        : null,
      availableKg = known ? stockAllocatedKg + inTransitKg : null,
       // 顶部统计、方案原纱卡和链路正式排产必须复用同一份链路分配结果。
       // 不能再次按方案物料汇总，否则同一物料在不同批次间会出现
       // “链路显示齐套、方案显示缺口”的两套口径。
       shortage = known
         ? results.reduce((sum, row) => sum + Math.max(0, Number(row.shortage || 0)), 0)
         : null,
       supplyShortage = known
         ? results.reduce((sum, row) => sum + Math.max(0, Number(row.supplyShortage || 0)), 0)
         : null,
      rate = known && demandKg ? Math.min(100, Math.round((100 * stockAllocatedKg) / demandKg)) : null,
      transitRisk = known && results.some((row) => row.transitRisk),
      purchaseDelayRisk = known && results.some((row) => row.purchaseDelayRisk),
      purchaseBufferRisk = known && results.some((row) => row.purchaseBufferRisk),
      usesTransit = known && results.some((row) => (row.inTransitKg || 0) > 0),
      specCount = known ? schemeMaterialCodes.size || new Set(results.map((row) => row.spec).filter(Boolean)).size : 0,
      readySpecCount = known ? results.filter((row) => row.finalReady).length : 0,
      latestAt = results
        .map((row) => row.latestAt && row.latestAt !== "—" ? row.latestAt : row.estimatedUseAt)
        .filter((value) => value && value !== "—")
        .sort()[0] || "—",
      status = formal
        ? stockReady
          ? "已预占"
          : purchaseDelayRisk
            ? "采购延期"
            : supplyReady
              ? "采购保障"
              : "缺料"
        : !known
          ? "待同步"
          : stockReady
            ? "现货满足"
            : purchaseDelayRisk
              ? "采购延期"
              : supplyReady
                ? "采购保障"
                : "缺料",
      prepFeedback = e.chains.map((chain, index) => ({ chain, yarn: results[index], feedback: xinlanYarnPrepFeedback(chain) })),
      anyPrepFeedback = prepFeedback.some((row) => row.feedback.status),
      allPrepCompleted = prepFeedback.length > 0 && prepFeedback.every((row) => row.feedback.status === "completed"),
      anyPrepStarted = prepFeedback.some((row) => ["preparing", "completed"].includes(row.feedback.status)),
      prepQuantityKnown = prepFeedback.length > 0 && prepFeedback.every(row => row.feedback.preparedKg != null && row.feedback.realtime),
      preparedKg = prepFeedback.reduce((sum, row) => {
        const demand = Number(row.yarn?.demandKg || 0);
        if (row.feedback.preparedKg == null) return sum;
        if (row.feedback.status === "completed") return sum + Math.min(demand, Math.max(0, Number(row.feedback.preparedKg)));
        if (row.feedback.status === "preparing") return sum + Math.min(demand, Math.max(0, Number(row.feedback.preparedKg || 0)));
        return sum;
      }, 0),
      prepUpdatedAt = prepFeedback
        .map((row) => row.feedback.completedAt || row.feedback.updatedAt)
        .filter(Boolean)
        .sort()
        .slice(-1)[0] || "",
      prepCompletedAt = allPrepCompleted
        ? prepFeedback.map((row) => row.feedback.completedAt || row.feedback.updatedAt).filter(Boolean).sort().slice(-1)[0] || prepUpdatedAt
        : "",
      displayStatus = !known
        ? "待同步"
        : stockReady
          ? allPrepCompleted
            ? "领纱完成"
            : anyPrepStarted
              ? "领纱中"
              : "现货满足"
          : purchaseDelayRisk
            ? "采购延期"
            : supplyReady
              ? "采购保障"
              : "缺料",
      displayClassName = !known
        ? "warn"
        : displayStatus === "采购延期" || displayStatus === "缺料"
          ? "warn"
          : displayStatus === "领纱中" || displayStatus === "采购保障"
            ? "warn"
            : "ok";
    return {
      known,
      stockReady,
      ready,
      supplyReady,
      formal,
      selectable: known,
      expected: usesTransit,
      transitRisk,
      purchaseDelayRisk,
      purchaseBufferRisk,
      rate,
      demandKg,
      demandBreakdown,
      stockAllocatedKg,
      inTransitKg,
      availableKg,
      shortage,
      supplyShortage,
      latestAt,
      specCount,
      readySpecCount,
      status,
      className: !known ? "warn" : stockReady ? "ok" : purchaseDelayRisk || !supplyReady || purchaseBufferRisk ? "warn" : "ok",
      displayStatus,
      displayClassName,
      prepPreparedKg: Math.min(demandKg, preparedKg),
      prepQuantityKnown,
      prepPendingKg: Math.max(0, demandKg - preparedKg),
      prepUpdatedAt,
      prepCompletedAt,
      hasPrepFeedback: anyPrepFeedback,
    };
  }
  function xinlanYarnCardInfo(yarn, pushed = false) {
    const displayStatus = yarn?.displayStatus || "";
    if (displayStatus === "领纱完成")
      return {
        conclusion: "后台已反馈本方案领纱完成，可进入后续生产衔接",
        footer: yarn?.prepCompletedAt ? `领纱完成 ${xinlanFormatYarnTime(yarn.prepCompletedAt)}` : "后台已反馈领纱完成",
        action: "查看库存明细",
      };
    if (displayStatus === "领纱中")
      return {
        conclusion: "后台已反馈正在领纱，当前仅展示执行状态，不在本页面操作",
        footer: yarn?.prepUpdatedAt ? `状态更新 ${xinlanFormatYarnTime(yarn.prepUpdatedAt)}` : "后台已反馈正在领纱",
        action: "查看库存明细",
      };
    const status = yarn?.status || "待同步";
    if (status === "已预占")
      return {
        conclusion: "当前现货已完成预占，满足正式计划执行要求",
        footer: "已完成本批次现货预占",
        action: "查看预占明细",
      };
    if (status === "采购保障")
      return {
        conclusion: yarn?.purchaseBufferRisk ? "采购计划可覆盖需求，但到货缓冲偏紧，允许排产并持续物料预警" : "采购计划分批到货可覆盖需求节点，允许正式排产",
        footer: yarn?.purchaseBufferRisk ? "采购保障 · 到货缓冲偏紧" : "采购保障 · 已形成提前预支",
        action: "查看采购保障",
      };
    if (status === "采购延期")
      return {
        conclusion: "采购计划到货已逾期且尚未到齐，允许正式排产但形成红色物料风险",
        footer: "采购延期 · 等待更新计划到货",
        action: "查看采购到货",
      };
    if (status === "供应待落实")
      return {
        conclusion: "正式计划已建立，剩余供应缺口需在最迟到仓前落实",
        footer: "供应缺口持续预警跟踪",
        action: "查看采购与到货",
      };
    if (status === "现货满足")
      return {
        conclusion: "原纱现货已齐套，可执行正式排产",
        footer: "最新库存同步后已满足",
        action: "查看库存明细",
      };
    if (status === "采购保障")
      return {
        conclusion: yarn?.purchaseBufferRisk ? "采购计划可覆盖需求，但到货缓冲偏紧，允许排产并持续物料预警" : "采购计划分批到货可覆盖需求节点，未入库前不视为现货",
        footer: yarn?.purchaseBufferRisk ? "采购保障 · 黄色物料风险" : "采购保障 · 计划到货可覆盖",
        action: "查看采购保障",
      };
    if (status === "缺料" || status === "供应待落实")
      return pushed
        ? {
            conclusion: "当前供应计划尚未完全落实，允许排产并持续跟踪",
            footer: "缺口已纳入采购与库存预警",
            action: "查看缺口处理",
          }
        : {
            conclusion: "当前供应计划尚未完全落实，可按风险方案排产",
            footer: "缺口已纳入采购与库存预警",
            action: "查看需求测算",
          };
    return {
      conclusion: "库存数据待同步，暂不能形成原纱齐套结论",
      footer: "等待 ERP / WMS 最新库存",
      action: "查看库存预警",
    };
  }
  // 最迟到仓严格取后端领纱开始快照；历史方案缺失时明确待确认。
  function xinlanYarnCardLatestAt(yarn, planned = false, scheduleLatestAt = "") {
    if (!planned) return "正式排产后倒算";
    const anchor = scheduleLatestAt && scheduleLatestAt !== "—" ? scheduleLatestAt : "";
    const value = anchor;
    return value && value !== "—" ? xinlanPlannedMomentText(value) : "待正式排产倒算";
  }
  // V3.3.49：方案级批次结果按“原纱齐套 → 前置任务 → 染色 → 资源 → 织造”展示。
  function xinlanTaskRealtimeStatusEnabled(row, fields = []) {
    if (!row) return false;
    if (row.hasThirdPartyStatus || row.hasRealtimeStatus || row.realtimeStatusEnabled) return true;
    const source = String(row.statusSource || row.thirdPartyStatusSource || row.executionSource || row.feedbackSource || row.source || "").trim();
    if (/第三方|实时|MES|WMS|ERP|执行|报工|回传/i.test(source)) return true;
    return fields.some((field) => {
      const value = row[field];
      return value !== undefined && value !== null && String(value).trim() !== "";
    });
  }
  // 计划跟踪窗由后端快照提供；不得把它当作物理工序实绩或织轴预占窗。
  function xinlanChainBeamOutput(chain) {
    const plans = [...(chain.dyeIds || []), ...(chain.weaveIds || [])]
      .map(id => A.find(plan => plan.id === id)).filter(Boolean),
      own = new Set([chain.batchId, ...plans.filter(plan => plan.order === chain.order && plan.batchNo === chain.batchNo).map(plan => plan.backendBatchId),
        ...plans.flatMap(plan => plan.mergeMembers || []).filter(member => member.order === chain.order && member.batchNo === chain.batchNo).map(member => member.batchId)]
        .filter(value => value != null).map(String)),
      outputs = plans.flatMap(plan => plan.beamProductionWindows || [])
        .filter(row => own.has(String(row.batch_id)) && ['OP-107','OP-108'].includes(row.operation_code));
    if (!own.size || [...own].some(id => !outputs.some(row => String(row.batch_id) === id)) ||
        outputs.some(row => !row.start_at || !row.end_at || !Number.isFinite(Date.parse(row.start_at)) ||
          !Number.isFinite(Date.parse(row.end_at)) || Date.parse(row.end_at) < Date.parse(row.start_at))) return null;
    return new Date(Math.max(...outputs.map(row => Date.parse(row.end_at))));
  }
  function xinlanChainWarpingWindow(chain) {
    if (!chain || !xinlanChainPlanned(chain)) return {start:'',end:'',preparationStart:'',weaveFirst:false};
    const dyes = (chain.dyeIds || []).map(id => A.find(plan => plan.id === id))
        .filter(plan => plan && ['OP-101','OP-102'].includes(plan.backendOperationCode)),
      weaves = xinlanChainWeaves(chain),
      own = new Set([chain.batchId, ...[...dyes,...weaves]
        .filter(plan => plan.batchNo === chain.batchNo && plan.order === chain.order).map(plan => plan.backendBatchId),
        ...[...dyes,...weaves].flatMap(plan => plan.mergeMembers || [])
        .filter(member => member.order === chain.order && member.batchNo === chain.batchNo).map(member => member.batchId)]
        .filter(value => value != null).map(String)),
      window = windowSelectPreparation([...dyes,...weaves].flatMap(plan => plan.preparationWindows || []), own,
        new Map(dyes.map(plan => [String(plan.backendTaskId), {start:xinlanGanttStartDate(plan),end:xinlanGanttEndDate(plan)}]))),
      dyeStart = dyes.map(xinlanGanttStartDate).filter(Boolean).sort((a,b)=>a-b)[0],
      weaveStart = weaves.map(xinlanGanttStartDate).filter(Boolean).sort((a,b)=>a-b)[0];
    return {...window,weaveFirst:Boolean(dyeStart && weaveStart && weaveStart<dyeStart)};
  }
  function windowSelectPreparation(rows, own, anchors) {
    return window.XinlanPreparationWindows.select(rows, own, anchors);
  }
  function xinlanChainBeamWindow(chain) {
    if (!xinlanChainPlanned(chain)) return {start:'',end:''};
    const windows = xinlanChainWeaves(chain).flatMap(plan => plan.beamReservationWindows || [])
      .filter(row => row.reserved_from && row.reserved_to &&
        Number.isFinite(new Date(row.reserved_from).getTime()) &&
        Number.isFinite(new Date(row.reserved_to).getTime()) && new Date(row.reserved_to) > new Date(row.reserved_from));
    return {start: windows.map(row => row.reserved_from).sort((a,b) => new Date(a)-new Date(b))[0] || '',
      end: windows.map(row => row.reserved_to).sort((a,b) => new Date(a)-new Date(b)).at(-1) || ''};
  }
  function xinlanChainPreparationTasks(chain) {
    if (!chain) return { yarn: null, warping: null };
    const planned = xinlanChainPlanned(chain),
      yarn = St(chain),
      feedback = xinlanYarnPrepFeedback(chain),
      dyes = (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
      weaves = xinlanChainWeaves(chain),
      warpWindow = xinlanChainWarpingWindow(chain),
      weaveFirst = warpWindow.weaveFirst,
      prepStart = warpWindow.preparationStart || '',
      prepEnd = warpWindow.preparationEnd || '',
      yarnStatus = yarn.displayStatus || yarn.status || "待同步",
      yarnState = feedback.assumedCompleted || feedback.status === "completed"
        ? { text: "已完成", className: "ok" }
        : feedback.status === "failed" ? { text: "失败", className: "bad" }
        : feedback.status === "preparing"
          ? { text: "领纱中", className: "warn" }
          : /缺料|采购延期/.test(yarnStatus)
            ? { text: "待处理", className: "bad" }
            : feedback.status === "pending"
              ? { text: "待领纱", className: "warn" }
              : /供应待落实|待同步/.test(yarnStatus)
                ? { text: "待处理", className: "warn" }
                : { text: "待执行", className: "scheduled" },
      // 链路级纱线对象没有 stockReady（那是方案级 zt() 的口径），不补这里整经会恒判“原纱未就绪”，
      // 状态永远停在“待整经/等待领纱完成”，hover 也永远走不到按路线方向计算的那一句。
      warp = xinlanOverviewWarpHandover({ chains: [chain] }, dyes, { ...yarn, stockReady: yarn.known && Number(yarn.preShortage || 0) === 0 }),
      // 本卡片按生产批次展示：需求取链路已确定的织轴数，不依赖染色任务或合缸实绩范围。
      // 具体编号和预占时窗仍须正式排产，不能把需求数当作已占用或已完成数量。
      batchBeamQty = Number(chain.beamQty),
      requiredBeamQty = Number.isSafeInteger(batchBeamQty) && batchBeamQty > 0
        ? batchBeamQty : warp.requiredQtyKnown ? warp.requiredQty : null,
      warpState = warp.status === "整经失败" ? { text: "失败", className: "bad" }
        : warp.status === "整经完成"
        ? { text: "已完成", className: "ok" }
        : warp.status === "整经中"
          ? { text: "整经中", className: "warn" }
          : warp.yarnGateBlocked
            ? { text: "待领纱", className: warp.className }
            : { text: "待整经", className: "scheduled" },
      keyPart = String(xinlanChainBatchNo(chain) || "BATCH").replace(/[^A-Za-z0-9-]/g, ""),
      orderPart = String(chain.order || "ORDER").replace(/[^A-Za-z0-9-]/g, "");
    return {
      yarn: {
        taskId: `YARN-${orderPart}-${keyPart}`,
        label: "领纱任务",
        status: planned ? yarnState.text : "待正式排产",
        statusEnabled: planned && (feedback.realtime || feedback.assumedCompleted),
        className: planned && (feedback.realtime || feedback.assumedCompleted) ? yarnState.className : "scheduled",
        quantity: `${Number(yarn.demandKg || 0).toLocaleString()}kg`,
        progressText: planned && feedback.realtime && feedback.preparedKg != null ? `已领 ${Number(feedback.preparedKg || 0).toLocaleString()}kg` : "",
        window: planned ? (prepStart && prepEnd ? `计划 ${xinlanCompactResourceDate(prepStart)}—${xinlanCompactResourceDate(prepEnd)}` : "领纱计划窗口待计算") : "正式排产后倒算",
        prerequisite: planned && feedback.assumedCompleted ? "无回执默认完成" : planned && feedback.source === "WMS_PICK" && feedback.message ? feedback.message : planned && feedback.realtime ? `第三方回传：${yarnState.text}` : planned ? `逻辑倒算：${yarnStatus}` : "待正式排产后倒算",
      },
      warping: {
        taskId: `WARP-${orderPart}-${keyPart}`,
        label: "整经交接",
        status: planned ? warpState.text : "待正式排产",
        statusEnabled: planned && (warp.realtime || warp.assumedCompleted),
        className: planned && (warp.realtime || warp.assumedCompleted) ? warpState.className : "scheduled",
        quantity: requiredBeamQty != null ? `${requiredBeamQty}轴` : "需求轴数待核对",
        progressText: warp.completedQtyKnown ? `已完成 ${warp.completedQty}轴` : "",
        window: planned ? (warpWindow.start && warpWindow.end ? `整经计划 ${xinlanCompactResourceDate(warpWindow.start)}—${xinlanCompactResourceDate(warpWindow.end)}` : "整经计划窗口待确认") : "正式排产后生成时间窗",
        prerequisite: planned && warp.assumedCompleted ? "无回执默认完成" : planned && warp.realtime ? `第三方回传：${warpState.text}` : planned ? (warp.yarnGateBlocked ? `逻辑倒算：前置原纱${yarnStatus}` : weaveFirst ? (weaves.length ? `逻辑倒算：${weaves.map((plan) => plan.id).join("、")}开工前完成整经` : "逻辑倒算：织造任务待生成") : dyes.length ? `逻辑倒算：${dyes.map((plan) => plan.id).join("、")}开工前完成整经` : "逻辑倒算：染色任务待生成") : "待正式排产后倒算",
      },
    };
  }
  function xinlanConclusionPrerequisiteTaskHtml(task) {
    if (!task) return "";
    const statusHtml = task.statusEnabled
      ? `<em class="${F(task.className)}">${F(task.status)}</em>`
      : `<small class="prerequisite-logic-tag">逻辑时间窗</small>`;
    return `<article class="batch-result-task prerequisite-task-card"><div class="task-inline-primary"><strong>${F(task.taskId)}</strong>${statusHtml}</div><div class="batch-task-metrics prerequisite-task-metrics"><span><i>任务类型</i><b>${F(task.label)}</b></span><span><i>任务数量</i><b>${F(task.quantity)}</b></span>${task.progressText ? `<span><i>完成情况</i><b>${F(task.progressText)}</b></span>` : ""}<span class="wide"><i>任务时窗</i><b>${F(task.window)}</b></span><span class="wide decision"><i>前置依据</i><b>${F(task.prerequisite)}</b></span></div></article>`;
  }
  function xinlanConclusionPrerequisiteStageHtml(chain) {
    const tasks = xinlanChainPreparationTasks(chain);
    const warping = chain.conclusionMembers ? chain.conclusionMembers.map(member => xinlanChainPreparationTasks(member).warping) : [tasks.warping];
    return `<article class="batch-result-stage prerequisite"><div class="batch-result-stage-head"><span>02</span><b>前置任务</b><small>领纱 / 整经</small></div><div class="batch-result-stage-body task-list">${[tasks.yarn, ...warping].map(xinlanConclusionPrerequisiteTaskHtml).join("")}</div></article>`;
  }
  function xinlanOverviewPreparationTasks(scheme) {
    const groups = new Map();
    (scheme?.chains || []).forEach((chain) => {
      const tasks = xinlanChainPreparationTasks(chain), batch = xinlanChainBatchNo(chain);
      if (!batch || groups.has(batch)) return;
      groups.set(batch, tasks);
    });
    const rows = [...groups.entries()];
    // 合缸共用染色设备，但各成员批次的整经需求和实绩分别展示。
    return rows
      .map(([batch, tasks]) => `<div class="overview-preparation-group" title="${F(`${batch} · ${tasks.yarn?.prerequisite || ""}`)}">${xinlanOverviewTaskLine(tasks.yarn)}${xinlanOverviewTaskLine(tasks.warping)}<span class="overview-preparation-batch">${F(`${batch} 批次`)}</span></div>`)
      .join("");
  }
  function xinlanOverviewTaskLine(task) {
    if (!task) return "";
    const statusHtml = task.statusEnabled ? `<em>${F(task.status)}</em>` : "";
    return `<div class="overview-task-line ${task.className}" title="${F(`${task.taskId} · ${task.prerequisite}`)}"><span class="overview-task-label">${F(task.label)}</span><b class="overview-task-id">${F(task.taskId)}</b>${statusHtml}<small>${F(task.window)} · ${F(task.quantity)}${task.progressText ? ` · ${F(task.progressText)}` : ""}</small></div>`;
  }
  function xinlanSchemeYarnFocusChain(scheme) {
    const chains = [...(scheme?.chains || [])];
    return chains.sort((left, right) => {
      const l = St(left), r = St(right);
      return Number(r.supplyShortage || r.shortage || 0) - Number(l.supplyShortage || l.shortage || 0);
    })[0] || null;
  }
  // 同一笔采购在 ERP 里会同时挂在「采购待到」和「采购计划」两条记录上（单号相同）。
  // 合并供应明细时按单号只留一条：待到行带收货进度和最迟到货，排在前面优先保留；
  // 不去重会把同一笔 4,466.7kg 算成采购保障量 8,933.4kg。
  function xinlanMergeYarnSupplyRows(detail) {
    const seen = new Set();
    return [...(detail?.transits || []), ...(detail?.purchases || [])].filter((row) => {
      const key = String(row?.po || row?.no || "").trim();
      if (!key || key === "—") return true;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }
  function xinlanYarnSupplyPayload(chain) {
    const base = xinlanYarnBase(chain), yarn = St(chain);
    return {
      code: base.materialCode,
      displayCode: (base.materialRows || [{ code: base.materialCode }]).map((row) => row.code).filter(Boolean).join("、"),
      materials: (base.materialRows || []).map((row) => ({
        code: row.code,
        name: row.name,
        spec: row.spec,
        demandKg: Number(row.required || 0),
        stockKg: Math.max(0, Number(row.stock || 0) + Number(row.leftover || 0) + Number(row.picked || 0) - Number(row.reserved || 0)),
      })),
      chainId: chain.id,
      orderNo: chain.order,
      batchNo: xinlanChainBatchNo(chain),
      demandKg: Number(yarn.demandKg || 0),
      stockKg: Number(yarn.stockAllocatedKg || 0),
      transitKg: Number(yarn.inTransitKg || 0),
      purchaseGuardKg: Number((yarn.purchaseGuardKg ?? yarn.inTransitKg) || 0),
      shortageKg: Number(yarn.supplyShortage || yarn.shortage || 0),
      // 最迟到仓按排产倒算（整经开工日），采购计划要覆盖的是这个节点，不是交期倒算的估算值。
      latestAt: xinlanYarnCardLatestAt(yarn, xinlanChainPlanned(chain), xinlanChainWarpingWindow(chain).preparationStart),
      status: yarn.status || "待同步",
    };
  }
  function xinlanSchemeByChain(chain) {
    return Gt().find((scheme) => scheme.chains.some((row) => row.id === chain?.id)) || null;
  }
  function xinlanCaptureYarnReturnContext(chain) {
    const scheme = xinlanSchemeByChain(chain), mainDrawer = e("drawerMask");
    return {
      chainId: chain.id,
      orderNo: chain.order,
      batchNo: xinlanChainBatchNo(chain),
      schemeId: scheme?.id || chain.schemeGroupId || chain.schemeGroupNo || "",
      hadConclusionDrawer: !!mainDrawer?.classList.contains("open"),
      mainScrollTop: Number(document.querySelector(".main")?.scrollTop || 0),
      overviewScrollTop: Number(e("overviewPane")?.scrollTop || 0),
      windowScrollY: Number(window.scrollY || 0),
    };
  }
  function xinlanEnsureYarnSupplyDrawer() {
    let mask = document.getElementById("planYarnSupplyDrawerMask");
    if (mask) return mask;
    mask = document.createElement("div");
    mask.id = "planYarnSupplyDrawerMask";
    mask.className = "plan-yarn-supply-mask";
    mask.innerHTML = `<aside class="plan-yarn-supply-drawer" role="dialog" aria-modal="true" aria-labelledby="planYarnSupplyTitle"><header><div><h2 id="planYarnSupplyTitle">原纱采购与到货</h2><p id="planYarnSupplySub"></p></div><button type="button" data-yarn-supply-close aria-label="关闭">×</button></header><main id="planYarnSupplyBody"></main><footer><button class="btn" type="button" data-yarn-supply-close>关闭</button><button class="btn primary" type="button" id="planYarnSupplyEnter">进入纱线管理查看全部</button></footer></aside>`;
    document.body.appendChild(mask);
    mask.addEventListener("click", (event) => {
      if (event.target === mask || event.target.closest("[data-yarn-supply-close]")) mask.classList.remove("open");
    });
    return mask;
  }
  function xinlanRenderYarnSupplyDrawer(chain) {
    if (!chain) return;
    const payload = xinlanYarnSupplyPayload(chain), materials = Array.isArray(payload.materials) && payload.materials.length
      ? payload.materials
      : [{ code: payload.code, name: "", spec: "", demandKg: Number(payload.demandKg || 0), stockKg: Number(payload.stockKg || 0) }],
      details = materials.map((material) => ({
        material,
        detail: window.XinlanYarnInventoryBridge?.getSupplyDetail?.({
          ...payload,
          code: material.code,
          demandKg: Number(material.demandKg || 0),
          stockKg: Number(material.stockKg || 0),
        }) || {},
      })),
      mask = xinlanEnsureYarnSupplyDrawer();
    const dateKey = (value) => String(value || "").replaceAll("/", "-").slice(0, 10);
    const materialBlocks = details.map(({ material, detail }) => {
      const deadlineKey = String(payload.latestAt || detail.latestAt || "").replaceAll("/", "-").slice(0, 10);
      const rows = xinlanMergeYarnSupplyRows(detail)
        .sort((left, right) => String(left.latest || left.eta || "").localeCompare(String(right.latest || right.eta || ""), "zh-CN"));
      const onTimeRows = rows.filter((row) => !deadlineKey || !dateKey(row.latest || row.eta) || dateKey(row.latest || row.eta) <= deadlineKey);
      const supplyTotal = onTimeRows.reduce((sum, row) => sum + Number(row.remaining || 0), 0);
      const availableStock = Number(detail.available ?? detail.stock ?? material.stockKg ?? 0);
      const remainingSupplyGap = Math.max(0, Number(material.demandKg || 0) - availableStock - supplyTotal);
      return { material, detail, rows, deadlineKey, supplyTotal, availableStock, remainingSupplyGap };
    });
    const totalDemand = materialBlocks.reduce((sum, item) => sum + Number(item.material.demandKg || 0), 0);
    const totalStock = materialBlocks.reduce((sum, item) => sum + item.availableStock, 0);
    const totalSupply = materialBlocks.reduce((sum, item) => sum + item.supplyTotal, 0);
    const totalGap = materialBlocks.reduce((sum, item) => sum + item.remainingSupplyGap, 0);
    const body = mask.querySelector("#planYarnSupplyBody"), sub = mask.querySelector("#planYarnSupplySub"), enter = mask.querySelector("#planYarnSupplyEnter");
    sub.textContent = `${payload.orderNo} · ${payload.batchNo} · ${materials.map((item) => item.code).filter(Boolean).join("、")}`;
    body.innerHTML = `<section class="plan-yarn-deadline-card"><div><span>排产要求最迟实际到仓节点</span><b>${F(payload.latestAt)}</b><small>账面库存为已入库减出库；现货可用库存只计合格、可用于排产的实际库存和合格筒脚料。采购待到不计入现货。</small></div><em class="${totalGap > 0 ? "warn" : "ok"}">${F(payload.status)}</em></section><section class="plan-yarn-supply-metrics"><div><span>原纱种数</span><b>${materials.length} 种</b></div><div><span>合计需求</span><b>${totalDemand.toLocaleString()} kg</b></div><div><span>现货可用</span><b>${totalStock.toLocaleString()} kg</b></div><div><span>采购保障量</span><b>${totalSupply.toLocaleString()} kg</b></div><div><span>供应待落实</span><b class="${totalGap > 0 ? "warn" : "ok"}">${totalGap.toLocaleString()} kg</b></div><div><span>最迟到仓</span><b>${F(payload.latestAt)}</b></div></section>${materialBlocks.map(({ material, detail, rows, deadlineKey, supplyTotal, availableStock, remainingSupplyGap }) => `<section class="plan-yarn-track"><div class="plan-yarn-section-title"><b>${F(material.code)}${material.name ? ` · ${F(material.name)}${material.spec ? ` / ${F(material.spec)}` : ""}` : ""}</b><span>需求 ${Number(material.demandKg || 0).toLocaleString()} kg · 现货 ${availableStock.toLocaleString()} kg · 采购保障 ${supplyTotal.toLocaleString()} kg · 待落实 ${remainingSupplyGap.toLocaleString()} kg</span></div>${rows.length ? `<div class="plan-yarn-table-wrap"><table><thead><tr><th>类型</th><th>单号</th><th>供应商</th><th>数量</th><th>待到货</th><th>计划到货</th><th>最迟到货</th><th>状态</th></tr></thead><tbody>${rows.map((row) => { const late = !!deadlineKey && !!dateKey(row.latest || row.eta) && dateKey(row.latest || row.eta) > deadlineKey; return `<tr class="${late ? "late" : ""}"><td>${F(row.type)}</td><td>${F(row.po || row.no || "—")}</td><td>${F(row.supplier)}</td><td>${Number(row.qty || 0).toLocaleString()} kg</td><td>${Number(row.remaining || 0).toLocaleString()} kg</td><td>${F(row.eta || "—")}</td><td class="deadline">${F(row.latest || "—")}</td><td>${F(row.status)}${late ? " · 晚于最迟到仓" : ""}</td></tr>`; }).join("")}</tbody></table></div>` : `<div class="plan-yarn-empty">该原纱暂无采购申请或采购待到记录；它仍会按独立原纱编码参与齐套计算。</div>`}</section>`).join("")}`;
    enter.onclick = () => {
      const returnContext = xinlanCaptureYarnReturnContext(chain);
      mask.classList.remove("open");
      if (returnContext.hadConclusionDrawer) e("drawerMask")?.classList.remove("open");
      window.XinlanModuleRegistry?.show?.("yarn-purchase", "inventory");
      setTimeout(() => window.XinlanYarnInventoryBridge?.focusDemand?.({ ...payload, returnContext }), 40);
    };
    mask.classList.add("open");
  }
  function xinlanOpenYarnInventory(chain) {
    xinlanRenderYarnSupplyDrawer(chain);
  }
  function xinlanReturnFromYarnInventory(context = {}) {
    document.querySelectorAll(".sidebar .menu-item").forEach((node) => node.classList.remove("active"));
    document.querySelectorAll(".sidebar .yarn-submenu-item").forEach((node) => node.classList.remove("active"));
    document.getElementById("planMenuParent")?.classList.add("active");
    window.XinlanModuleRegistry?.show?.("plan");
    le("overview");
    setTimeout(() => {
      const row = document.querySelector(`[data-chain-row="${CSS.escape(String(context.chainId || ""))}"]`) || document.querySelector(`[data-scheme-row="${CSS.escape(String(context.schemeId || ""))}"]`);
      if (row) {
        row.classList.add("new-chain-flash");
        row.scrollIntoView({ block: "center", behavior: "smooth" });
        setTimeout(() => row.classList.remove("new-chain-flash"), 1800);
      }
      if (context.hadConclusionDrawer && context.schemeId) sa(context.schemeId, "conclusion");
      const main = document.querySelector(".main"); if (main && context.mainScrollTop) main.scrollTop = context.mainScrollTop;
      if (e("overviewPane") && context.overviewScrollTop) e("overviewPane").scrollTop = context.overviewScrollTop;
      if (context.windowScrollY) window.scrollTo({ top: context.windowScrollY, behavior: "auto" });
    }, 100);
  }
  window.XinlanPlanYarnBridge = {
    returnFromInventory: xinlanReturnFromYarnInventory,
    getBase: (chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return chain ? xinlanYarnBase(chain) : null;
    },
    getAllocation: (chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return chain ? (xinlanYarnAllocation().allocations.get(chain.id) || null) : null;
    },
    getState: (chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return chain ? St(chain) : null;
    },
  };
  function xinlanTaskDevicePrecheck(plan, label) {
    if (!plan)
      return {
        key: label,
        label,
        state: "bad",
        status: "任务缺失",
        detail: "未生成对应任务，不能形成完整跨车间链路",
      };
    if ("fixed" === plan.deviceMode) {
      const machine = plan.machine ? me(plan.machine) : null;
      return machine && "maintain" !== machine.status
        ? {
            key: label,
            label,
            state: "ok",
            status: `固定：${machine.name}`,
            detail: "工艺卡指定设备有效；联动排产仅计算该设备上的时间窗口",
          }
        : {
            key: label,
            label,
            state: "bad",
            status: machine ? "固定设备停机" : "固定设备缺失",
            detail: machine
              ? `${machine.name}当前处于故障或保养状态`
              : "固定工艺未维护有效设备编码",
          };
    }
    if (plan.machine && plan.start && me(plan.machine))
      return {
        key: label,
        label,
        state: "ok",
        status: `已锁定：${me(plan.machine).name}`,
        detail: `联动排产已选定设备并锁定时窗${String(plan.start).replaceAll("-", "/")}至${String(K(plan)).replaceAll("-", "/")}`,
      };
    const candidates = xinlanCandidateMachines(plan),
      available = candidates.filter((machine) => "maintain" !== machine.status);
    return available.length
      ? {
          key: label,
          label,
          state: "ok",
          status: `候选${available.length}台`,
          detail: `系统推荐${plan.suggestedMachine && me(plan.suggestedMachine) ? me(plan.suggestedMachine).name : available[0].name}；最终设备与时窗由联动排产确定`,
        }
      : {
          key: label,
          label,
          state: "bad",
          status: candidates.length ? "候选设备均停机" : "候选设备池缺失",
          detail: candidates.length
            ? "工艺允许的候选设备当前均为故障或保养状态"
            : "非固定工艺未维护可用设备范围",
        };
  }
  // 就绪性判定的真值来自后端 /xinlan/readiness/plans/{planId}，按 (订单, 批次)
  // 返回每个批次的检查项。前端只负责显示，不再用“还在陆续加载”的本地数组自算
  // 结论——那正是同一个批次状态在红/绿之间反复跳的根因。
  const xinlanBackendReadiness = new Map();
  function xinlanReadinessKey(order, batchNo) {
    return `${String(order || "").trim()}::${String(batchNo || "").replace(/^拟/, "").trim()}`;
  }
  function xinlanReadinessPriority(row) {
    const status = String(row?.plan_status || row?.status || "").toUpperCase();
    // 同一订单/批次可能同时返回历史 TRIAL 和当前 CONFIRMED 方案。
    // 正式方案必须优先，不能被旧试排方案的“任务缺失”覆盖。
    return status === "CONFIRMED" ? 2 : status === "TRIAL" ? 1 : 0;
  }
  function xinlanRegisterBackendReadiness(rows, previousExceptions = null) {
    (Array.isArray(rows) ? rows : []).forEach((row) => {
      if (!row?.production_order_no || !row?.batch_no || !Array.isArray(row.checks) || !row.checks.length) return;
      const key = xinlanReadinessKey(row.production_order_no, row.batch_no);
      const existing = xinlanBackendReadiness.get(key);
      const currentPriority = xinlanReadinessPriority(row);
      const existingPriority = xinlanReadinessPriority(existing);
      const currentPlanId = Number(row.plan_id || 0);
      const existingPlanId = Number(existing?.plan_id || 0);
      if (
        !existing ||
        currentPriority > existingPriority ||
        (currentPriority === existingPriority && currentPlanId >= existingPlanId)
      ) {
        xinlanBackendReadiness.set(key, row);
        // 只有被接受的本批次权威检查才能废弃旧执行失败；当前阻断仍由 checks 给出。
        // 仅显式的已正式排产事实同步展示状态；不执行确认、资源锁定或 MES 操作。
        E.forEach((chain) => {
          if (xinlanReadinessKey(chain.order, chain.batchNo) !== key) return;
          if (previousExceptions && (!previousExceptions.has(chain) ||
              previousExceptions.get(chain) !== chain.formalScheduleException)) return;
          delete chain.formalScheduleException;
          // Reflect committed server facts; a successful precheck alone never confirms a plan.
          if (row.formally_scheduled === true && String(row.plan_status).toUpperCase() === "CONFIRMED") {
            chain.linkedScheduled = true;
            chain.planConfirmed = true;
            chain.trialScheduled = false;
            chain.stage = "linkedScheduled";
          }
        });
      }
    });
    return xinlanBackendReadiness.size;
  }
  window.XinlanReadinessBridge = {
    register: xinlanRegisterBackendReadiness,
    clear: () => xinlanBackendReadiness.clear(),
    get: (order, batchNo) => xinlanBackendReadiness.get(xinlanReadinessKey(order, batchNo)) || null,
    size: () => xinlanBackendReadiness.size,
  };
  // 首次进入方案页时，任务和就绪性结论是异步返回的。以前每到一批数据
  // 就重绘一次，导致页面先显示本地初值，再连续跳变。现在等两车间任务和
  // 就绪性都完成后，只重绘一次；同步期间只更新内存数据。
  let xinlanOverviewSyncActive = false;
  let xinlanOverviewSyncEpoch = 0;
  let xinlanOverviewSyncFailedPlans = [];
  let xinlanOverviewSyncWorkshops = new Set();
  let xinlanOverviewSyncReadinessDone = false;
  let xinlanOverviewSyncRepainted = false;
  let xinlanOverviewSyncExpected = new Set(["织造", "染色"]);
  function xinlanBeginOverviewSync(expectedWorkshops = ["织造", "染色"]) {
    xinlanOverviewSyncEpoch++;
    xinlanOverviewSyncFailedPlans = [];
    window.clearTimeout(xinlanReadinessSyncTimer);
    xinlanReadinessSyncPending.clear();
    xinlanReadinessSyncAllowed.clear();
    xinlanReadinessSyncedPlans.clear();
    xinlanReadinessChanged = false;
    xinlanOverviewSyncActive = true;
    // 本轮重新读取期间不能继续显示上一轮的钢筘时窗结论；否则库存已恢复，
    // 页面仍会沿用旧的“时窗可用 0”直到下一次完整加载。
    xinlanBackendReadiness.clear();
    xinlanOverviewSyncWorkshops = new Set();
    xinlanOverviewSyncExpected = new Set(expectedWorkshops);
    xinlanOverviewSyncReadinessDone = false;
    xinlanOverviewSyncRepainted = false;
    // 后端总览、两车间任务和就绪性结论是异步返回的。同步期间清掉旧链路，
    // 用统一加载态占位，避免用户先看到旧/空结果，再误以为页面自动刷新成另一版。
    const list = e("linkageList");
    if (list) {
      list.setAttribute("aria-busy", "true");
      list.innerHTML = '<div class="linkage-empty">正在同步排产数据，请稍候…</div>';
    }
  }
  function xinlanFinishOverviewSyncIfReady() {
    if (!xinlanOverviewSyncActive || xinlanOverviewSyncRepainted) return;
    if (xinlanOverviewSyncWorkshops.size < xinlanOverviewSyncExpected.size || !xinlanOverviewSyncReadinessDone) return;
    xinlanOverviewSyncRepainted = true;
    xinlanOverviewSyncActive = false;
    e("linkageList")?.removeAttribute("aria-busy");
    if (xinlanOverviewSyncFailedPlans.length) {
      const list = e("linkageList");
      if (list) list.innerHTML = '<div class="linkage-empty">部分方案就绪性读取失败，请点击同步重试。</div>';
      return;
    }
    try {
      Pt();
      // 就绪性结论到位后卡片才判得出「不可排产」；重试候选集现在依赖同一份结论，
      // 必须跟着刷新，否则首屏按钮会停在同步完成前的旧状态。
      xinlanRenderExecutionBar();
    } catch (error) {
      console.warn("总览重绘失败", error);
      // repainted 已置真，不会再重试；把加载占位留着会让页面永远停在
      // “正在同步排产数据，请稍候…”，用户只能刷新。这里换成明确的失败提示。
      const list = e("linkageList");
      if (list) list.innerHTML = '<div class="linkage-empty">页面渲染失败，请点击同步重试或刷新页面。</div>';
      he(`页面渲染失败：${error?.message || error}`, "error");
    }
  }
  // 就绪性接口即使返回空结果也代表本轮同步已经完成，不能让页面一直等待。
  window.addEventListener("xinlan:readiness-loaded", (event) => {
    xinlanOverviewSyncFailedPlans = event.detail?.failedPlanIds || [];
    xinlanOverviewSyncReadinessDone = true;
    xinlanFinishOverviewSyncIfReady();
    // 单独刷新车间任务也可能触发 readiness 请求，失败时同样覆盖旧卡片。
    if (!xinlanOverviewSyncActive && xinlanOverviewSyncFailedPlans.length && "overview" === d) ce();
  });
  // 桥只定义了订阅端，还必须有人喂数据：总览/车间任务每次从后端刷新后，按任务
  // 携带的 plan_id 拉 /xinlan/readiness/plans/{id}，把每个批次的权威结论注册回桥。
  // 没有这一步时 xinlanChainPreScheduleCheck 只能退回本地规则，同订单的两个批次
  // 会用同一套本地测算算出雷同的结论，看不出各自卡在哪。
  let xinlanReadinessSyncTimer = 0;
  let xinlanReadinessRun = Promise.resolve();
  let xinlanReadinessChanged = false;
  let xinlanReadinessNotifiedRun = null;
  let xinlanReadinessNotifiedEpoch = -1;
  const xinlanReadinessSyncPending = new Set();
  const xinlanReadinessSyncAllowed = new Set();
  const xinlanReadinessSyncedPlans = new Set();
  function xinlanNotifyReadinessIfIdle(epoch, run) {
    if (epoch !== xinlanOverviewSyncEpoch || run !== xinlanReadinessRun
        || xinlanReadinessSyncTimer || xinlanReadinessSyncPending.size) return;
    if (xinlanReadinessNotifiedRun === run && xinlanReadinessNotifiedEpoch === epoch) return;
    xinlanReadinessNotifiedRun = run;
    xinlanReadinessNotifiedEpoch = epoch;
    window.dispatchEvent(new CustomEvent("xinlan:readiness-loaded", {
      detail: { changed: xinlanReadinessChanged, planIds: [...xinlanReadinessSyncedPlans],
        failedPlanIds: [...xinlanOverviewSyncFailedPlans] },
    }));
  }
  function xinlanSyncBackendReadiness(planIds, allowedBatchIds = []) {
    const ids = [
      ...new Set((planIds || []).map(Number).filter((id) => Number.isInteger(id) && id > 0)),
    ];
    const allowed = new Set(
      (allowedBatchIds || []).map(Number).filter((id) => Number.isInteger(id) && id > 0),
    );
    // 织造、染色两个车间请求会前后脚返回，防抖窗口内多次调用要把方案号
    // 合并而不是互相覆盖：染色任务只出现在染色车间响应里，织造任务只出现在
    // 织造车间响应里，谁后到就丢谁，会把另一半方案的就绪性结论漏掉。
    ids.forEach((id) => xinlanReadinessSyncPending.add(id));
    allowed.forEach((id) => xinlanReadinessSyncAllowed.add(id));
    if (!xinlanReadinessSyncPending.size) {
      const epoch = xinlanOverviewSyncEpoch, run = xinlanReadinessRun;
      void run.then(() => xinlanNotifyReadinessIfIdle(epoch, run));
      return;
    }
    xinlanOverviewSyncReadinessDone = false;
    window.clearTimeout(xinlanReadinessSyncTimer);
    xinlanReadinessSyncTimer = window.setTimeout(() => {
      xinlanReadinessSyncTimer = 0;
      const epoch = xinlanOverviewSyncEpoch;
      const mergedIds = [...xinlanReadinessSyncPending];
      const mergedAllowed = new Set(xinlanReadinessSyncAllowed);
      xinlanReadinessSyncPending.clear();
      xinlanReadinessSyncAllowed.clear();
      const run = xinlanReadinessRun.catch(() => {}).then(async () => {
        if (epoch !== xinlanOverviewSyncEpoch) return;
        const api = window.XinlanBackend?.schedule;
        if (!api?.readiness) {
          xinlanOverviewSyncFailedPlans.push(...mergedIds);
          return;
        }
        let changed = false;
        const failedPlanIds = [];
        await xinlanMapLimited(mergedIds, 8, async (planId) => {
          if (epoch !== xinlanOverviewSyncEpoch) return;
          const previousExceptions = new Map(E.map((chain) => [chain, chain.formalScheduleException]));
          try {
            const data = await api.readiness(planId);
            if (epoch !== xinlanOverviewSyncEpoch) return;
            const rows = (Array.isArray(data?.chains) ? data.chains : [])
              .filter((row) => !mergedAllowed.size || !row?.batch_id || mergedAllowed.has(Number(row.batch_id)))
              .map((row) => ({
                ...row,
                // 旧后端 chains 没有回传方案元数据时，以本次请求的 planId 补齐，
                // 防止历史 TRIAL 结果覆盖当前 CONFIRMED 结果。
                plan_id: row?.plan_id || Number(planId),
                plan_status: row?.plan_status || data?.plan_status || "",
              }));
            if (!rows.length || rows.some((row) => !row.production_order_no || !row.batch_no ||
                !Array.isArray(row.checks) || !row.checks.length)) {
              failedPlanIds.push(planId);
              return;
            }
            if (window.XinlanReadinessBridge?.register(rows, previousExceptions)) changed = true;
          } catch (error) {
            failedPlanIds.push(planId);
            console.warn("排产就绪性同步失败", planId, error);
          }
        });
        if (epoch !== xinlanOverviewSyncEpoch) return;
        xinlanReadinessChanged ||= changed;
        mergedIds.forEach((id) => xinlanReadinessSyncedPlans.add(id));
        xinlanOverviewSyncFailedPlans.push(...failedPlanIds);
        if (failedPlanIds.length) he(`${failedPlanIds.length} 个方案的就绪性读取失败，请同步重试`, "error");
      });
      xinlanReadinessRun = run;
      void run.then(() => xinlanNotifyReadinessIfIdle(epoch, run));
    }, 160);
  }
  function xinlanSyncBackendReadinessFromTasks(tasks) {
    xinlanSyncBackendReadiness(
      (Array.isArray(tasks) ? tasks : []).map((task) => task?.plan_id),
    );
  }
  // 交期行只报两种事实：还没正式排产 → 待校验；已经排产 → 用后端任务的真实完工
  // 时间与客户承诺交期比对。原来这里用标准工时零等待正推冒充"正式排产计算的结果"
  // （xinlanBaseDueFeasibility），那是乐观下界不是结论，只留给插单分析使用。
  function xinlanFormalTaskForDue(plan) {
    // A partially confirmed plan still contains trial tasks. Raw server task
    // facts take precedence over display status, chain flags and local locks.
    const status = String(plan?.backendTaskStatus || "").trim().toUpperCase(),
      lock = String(plan?.backendLockState || "").trim().toUpperCase(),
      planStatus = String(plan?.backendPlanStatus || "").trim().toUpperCase();
    return planStatus === "CONFIRMED" &&
      ((status === "SCHEDULED" && lock === "LOCKED") ||
       ["RUNNING", "IN_PROGRESS", "STARTED", "COMPLETED", "DONE"].includes(status));
  }
  function xinlanChainDueVerdict(chain) {
    const expectedIds = xinlanChainTaskIds(chain), tasks = Ct(chain),
      windows = tasks.map((plan) => ({
        start: plan.ganttStartAt ? new Date(plan.ganttStartAt) : null,
        end: plan.ganttEndAt ? new Date(plan.ganttEndAt) : null,
      })),
      complete = expectedIds.length > 0 && tasks.length === expectedIds.length &&
        chain?.taskComplete !== false && chain?.backendTaskComplete !== false,
      formal = complete && tasks.every(xinlanFormalTaskForDue) && windows.every((row) =>
        row.start && row.end && Number.isFinite(row.start.getTime()) &&
        Number.isFinite(row.end.getTime()) && row.end > row.start);
    if (!formal) return {
      state: "ok", status: "交期可行性待正式排产校验",
      detail: "该链路尚未形成完整正式排产任务，交期可行性待正式排产校验。",
      evaluation_stage: "pending_formal_validation", pending_formal_validation: true,
    };
    const formalResult = (result) => ({...result, evaluation_stage: "formal", pending_formal_validation: false}),
      due = xinlanDeliveryDeadline(chain?.due);
    if (!due || !Number.isFinite(due.getTime())) return formalResult({
      state: "warn", status: "交期缺失", detail: "销售订单未登记承诺交期，无法比对交期。",
    });
    const finish = windows.reduce((latest, row) => row.end > latest ? row.end : latest, windows[0].end),
      dueText = `${R(due, true)} ${String(due.getHours()).padStart(2,"0")}:${String(due.getMinutes()).padStart(2,"0")}`,
      finishText = `${R(finish, true)} ${String(finish.getHours()).padStart(2, "0")}:${String(finish.getMinutes()).padStart(2, "0")}`,
      // Compare precise timestamps against Shanghai start-of-day, as the backend does.
      gapDays = Math.ceil((finish - due) / 864e5);
    return formalResult(gapDays > 0 ? {
      state: "warn", status: `超期 ${gapDays} 天`,
      detail: `本链路任务实际最晚完工 ${finishText}，晚于客户承诺交期 ${dueText}，超期 ${gapDays} 天。该项为优化风险，不阻断正式排产；需协商交期或调整时窗、拆批错峰。`,
    } : {
      state: "ok", status: `完工 ${R(finish, true)}，不晚于交期 ${R(due, true)}`,
      detail: `本链路任务实际最晚完工 ${finishText}，不晚于客户承诺交期 ${dueText}${gapDays === 0 ? "，当天交付无余量" : `，余 ${Math.abs(gapDays)} 天`}。`,
    });
  }
  function xinlanChainPreScheduleCheck(chain) {
    // 后端已经给出该批次的权威结论时直接采用，只保留本地对 yarn/dyes/weave 的
    // 取值（它们是渲染用的辅助对象，不参与结论）。
    const backendVerdict = window.XinlanReadinessBridge?.get(chain?.order, chain?.batchNo);
    if (backendVerdict && Array.isArray(backendVerdict.checks) && backendVerdict.checks.length) {
      // 后端 blocked_by 是权威阻断集；旧接口没回传 cascade 字段时，用它把
      // “无任务可校验”的下游 bad 项识别为连带项，避免弹窗重新算成 5 条阻断。
      const blockedKeys = new Set(
        (Array.isArray(backendVerdict.blocked_by) ? backendVerdict.blocked_by : []).map(String),
      );
      const taskMissing = backendVerdict.checks.some(
        (item) => item.key === "task" && item.state === "bad",
      );
      const cascadeKeys = new Set(
        taskMissing && blockedKeys.size
          ? backendVerdict.checks
              .filter(
                (item) =>
                  item.state === "bad" &&
                  !blockedKeys.has(String(item.key)) &&
                  ["yarn", "dye_machine", "beam", "reed", "material_weave", "weave_machine"].includes(item.key),
              )
              .map((item) => item.key)
          : [],
      );
      const checks = backendVerdict.checks.map((item) => ({
        key: item.key,
        level: item.level,
        label: item.label,
        state: item.state === "ok" ? "ok" : item.state === "warn" ? "warn" : "bad",
        status: item.status || "",
        detail: item.detail || "",
        evaluation_stage: item.evaluation_stage,
        pending_formal_validation: item.pending_formal_validation === true,
        // 后端把“无织造任务可校验”的织轴/钢筘等下游检查标成 cascade；
        // 它们不构成独立阻断，界面只保留首要根因。
        cascade: Boolean(item.cascade) || cascadeKeys.has(item.key),
      }));
      const blockers = blockedKeys.size
          ? checks.filter((item) => blockedKeys.has(String(item.key)))
          : checks.filter((item) => item.state === "bad" && !item.cascade),
        warnings = checks.filter((item) => item.state === "warn"),
        dueRisks = warnings.filter((item) => item.key === "due"),
        blockingWarnings = warnings.filter((item) => item.level !== "soft" && !["due", "yarn", "material_weave", "beam"].includes(item.key));
      return {
        ready: blockers.length === 0 && warnings.length === 0,
        runnable: blockers.length === 0 && blockingWarnings.length === 0,
        blockers,
        warnings,
        dueRisks,
        blockingWarnings,
        checks,
        yarn: St(chain),
        dyes: chain.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
        weave: xinlanChainWeaves(chain)[0] || null,
        source: "backend",
      };
    }
    const tech = xinlanSchemeTechCardMeta(chain),
      dyes = chain.dyeIds
        .map((id) => A.find((plan) => plan.id === id))
        .filter(Boolean),
      weaves = xinlanChainWeaves(chain),
      weave = weaves[0] || null,
      yarn = St(chain),
      taskComplete =
        dyes.length === chain.dyeIds.length && dyes.length > 0 && weaves.length === xinlanChainWeaveIds(chain).length && weaves.length > 0,
      dyeDevice = dyes.length
        ? dyes.map((plan) => xinlanTaskDevicePrecheck(plan, "染色资源"))
        : [xinlanTaskDevicePrecheck(null, "染色资源")],
      weaveDevices = weaves.length
        ? weaves.map((plan, index) => xinlanTaskDevicePrecheck(plan, `织造资源${weaves.length > 1 ? index + 1 : ""}`))
        : [xinlanTaskDevicePrecheck(null, "织造资源")],
      beamDemandBasis = chain.beamDemandBasis || xinlanBeamDemandFromHistory({ order: chain.order, product: chain.product, spec: chain.spec, qty: Number(chain.executionQty ?? chain.qty ?? 0) }),
      beamDemandReady = Boolean(beamDemandBasis?.ready && Number(beamDemandBasis.qty || 0) > 0),
      beamReady = Boolean((chain.beamDemandId || chain.beamDemandIds?.length) && Number(chain.beamQty) > 0 && beamDemandReady),
      reedInfos = weaves.map((plan) => xinlanReedHandoverInfo(plan, chain)),
      reedInfo = reedInfos[0] || xinlanReedHandoverInfo(null, chain),
      reedReady = reedInfos.length > 0 && reedInfos.every((row) => row.ready),
      checks = [
        {
          key: "tech",
          label: "技术工艺卡",
          state: tech.bound && tech.backendBound !== false && String(tech.status).includes("生效") ? "ok" : "bad",
          status:
            !tech.bound || tech.backendBound === false
              ? "未绑定"
              : `${tech.cardNo} / ${tech.version}`,
          detail:
            tech.backendBound === false
              ? "生产订单没有 ACTIVE 状态的工艺卡绑定（xinlan_production_order_process_binding），后端会直接拒绝正式排产"
              : tech.bound
                ? `${tech.status}，绑定时间${tech.bindAt}`
                : "只有已绑定并生效工艺卡的生产订单才允许联动排产",
        },
        {
          key: "task",
          label: "任务完整性",
          state: taskComplete ? "ok" : "bad",
          status: taskComplete ? "染色、织造任务已生成" : "上下游任务不完整",
          detail: taskComplete
            ? `${dyes.length}个共享染色任务、${weaves.length}个独立织造任务已形成任务骨架`
            : "需重新生成该批次的跨车间执行链路",
        },
        {
          key: "yarn",
          label: "原纱供给",
          state: !yarn.known ? "bad" : yarn.finalReady ? "ok" : "warn",
          status: yarn.status,
          detail: yarn.known
            ? `需求${yarn.demandKg.toLocaleString()}kg；现货${Number(yarn.stockAllocatedKg || 0).toLocaleString()}kg；最迟到仓节点待正式排产后按染色/整经/领纱倒算${Number(yarn.inTransitKg || 0) > 0 ? `；计划到货保障${Number(yarn.inTransitKg || 0).toLocaleString()}kg` : ""}${Number(yarn.supplyShortage || 0) > 0 ? `；仍有${Number(yarn.supplyShortage || 0).toLocaleString()}kg供应待落实，作为排产风险持续跟踪，不阻断排产` : yarn.transitRisk ? "；供应缓冲偏紧，作为排产风险持续跟踪" : "；供应可保障，可进入正式排产"}`
            : "等待ERP/WMS库存、占用及采购供应数据同步；主纱规格或物料挂接缺失会阻断排产",
        },
        ...dyeDevice,
        {
          key: "beam",
          label: "织轴需求",
          // 历史优先，缺历史采用后端台账算术均值；两类依据均缺失才阻断。
          state: beamReady ? "ok" : "bad",
          advisory: false,
          status: beamReady
            ? `${chain.beamDemandId} / ${chain.beamQty}轴`
            : beamDemandReady
              ? "需求单未生成"
              : "织轴计算依据待维护",
          detail: beamReady
            ? chain.linkedScheduled
              ? `织轴需求已锁定；最晚到位${chain.beamNeedAt}，预计交接${chain.handover}${beamDemandBasis?.compatibilityFallback ? '；台账算术均值兼容计算' : ''}`
              : `轴型与最晚到位时间将在联动排产中倒算，具体空轴在排产成功时预占${beamDemandBasis?.compatibilityFallback ? '；台账算术均值兼容计算' : ''}`
            : beamDemandReady
              ? "缺少织轴需求单或需求数量"
              : `${beamDemandBasis?.formula || "缺少有效历史及台账计算依据"}；需维护有效用轴历史或有效台账长度后才能正式排产，不得默认一根。`,
        },
        {
          key: "reed",
          label: "钢筘资源",
          state: reedReady ? "ok" : "bad",
          status: reedReady
            ? reedInfo.status
            : reedInfo.status,
          detail: reedReady
            ? reedInfo.external
              ? "外协织造不占用厂内钢筘"
              : reedInfo.usageWindow?.known
                ? `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}：库存总量${reedInfo.total}把，上机中${reedInfo.mounted}把，数采在机${reedInfo.inMachine}把；目标占用${reedInfo.usageWindow.startText}至${reedInfo.usageWindow.releaseText}，时窗可用${reedInfo.available}把/需求${reedInfo.requiredQty}把。正式排产后按规格数量形成硬预占。`
                : `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}：库存总量${reedInfo.total}把，当前空闲${reedInfo.currentFree}把；联动排产确定织造时窗后，按穿综＋织造＋下机周转缓冲再次校验并预占。`
            : reedInfo.requiredSpec === "工艺卡缺少钢筘规格"
              ? "技术工艺卡未维护钢筘规格，无法计算钢筘需求；请先补充工艺卡后重新检查"
              : `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}在目标时窗需求${reedInfo.requiredQty}把、可用${reedInfo.available}把、缺口${reedInfo.shortage}把，属于正式排产硬阻断；建议调整织造时窗、拆批错峰或采购${Math.max(1, reedInfo.shortage)}把，建议最晚到货${reedInfo.purchaseLatestAt}。`,
        },
        ...weaveDevices,
        {
          key: "due",
          label: "交期基础",
          ...xinlanChainDueVerdict(chain),
        },
      ];
    const blockers = checks.filter((item) => item.state === "bad"),
      warnings = checks.filter((item) => item.state === "warn"),
      dueRisks = warnings.filter((item) => item.key === "due"),
      blockingWarnings = warnings.filter((item) => item.level !== "soft" && !["due", "yarn", "material_weave", "beam"].includes(item.key));
    return {
      ready: blockers.length === 0 && warnings.length === 0,
      runnable: blockers.length === 0 && blockingWarnings.length === 0,
      blockers,
      warnings,
      dueRisks,
      blockingWarnings,
      checks,
      yarn,
      dyes,
      weave,
    };
  }
  function xinlanSchemePreScheduleCheck(scheme) {
    const targets = Yt(scheme),
      rows = (targets.length ? targets : scheme.chains).map((chain) => ({
        chain,
        result: xinlanChainPreScheduleCheck(chain),
      })),
      blockers = rows.flatMap(({ chain, result }) =>
        result.blockers.map((item) => ({ chain, item })),
      ),
      warnings = rows.flatMap(({ chain, result }) =>
        result.warnings.map((item) => ({ chain, item })),
      );
    const dueRisks = rows.flatMap(({ chain, result }) =>
        (result.dueRisks || []).map((item) => ({ chain, item })),
      ),
      blockingWarnings = rows.flatMap(({ chain, result }) =>
        (result.blockingWarnings || []).map((item) => ({ chain, item })),
      ),
      runnableRows = rows.filter(({ result }) => result.runnable);
    return {
      ready: rows.length > 0 && blockers.length === 0 && warnings.length === 0,
      runnable: runnableRows.length > 0,
      rows,
      blockers,
      warnings,
      dueRisks,
      blockingWarnings,
      runnableRows,
    };
  }
  // 后端判定原文（占用编号全列 + 时窗全串 + 内部枚举）整段进表会把一屏塞满却看不出该干什么，
  // 这里先剥实现细节，再按检查项压成一句可行动结论。
  function xinlanFormalBlockDigest(rawText) {
    const clean = xinlanCheckProseClean(rawText);
    if (!clean) return "存在正式排产阻断";
    const listCount = (segment) => (segment ? segment.split(/[、，,]/).map((item) => item.trim()).filter(Boolean).length : 0);
    // 任务链缺失时尚未进入设备时窗计算，优先显示根因，避免被旧 conflict 标记
    // 误报成“请重新计算合法设备时窗”。
    if (/染色与织造任务均缺失/.test(clean))
      return "任务链不完整：先生成该批次的染色任务和织造任务";
    if (/没有(?:覆盖该批次的非取消)?织造任务|缺少织造任务/.test(clean)) {
      const cause = (clean.match(/根因[：:]\s*([^。]+)/) || [])[1];
      if (!cause) return "缺少织造任务：先生成该批次的织造任务";
      // 后端已按实时日历给出下一步动作（日历已延长→重新生成；未同步→先同步）时直接采用，
      // 不再叠加旧方案存档告警里的「请延长日历」话术。
      if (/重新生成|同步到排产引擎|现已维护至/.test(cause)) return `缺少织造任务：${cause}`;
      return `缺少织造任务：${cause}，请延长对应车间班次日历或调整排产后重新生成`;
    }
    if (/没有(?:覆盖该批次的非取消)?染色任务|缺少染色任务|没有染色任务可核算|无染色任务可核算/.test(clean)) {
      const cause = (clean.match(/根因[：:]\s*([^。]+)/) || [])[1];
      if (!cause) return "缺少染色任务：先生成该批次的染色任务";
      if (/重新生成|同步到排产引擎|现已维护至/.test(cause)) return `缺少染色任务：${cause}`;
      return `缺少染色任务：${cause}，请延长对应车间班次日历或调整排产后重新生成`;
    }
    if (/找不到可用编号|无可用编号/.test(clean))
      return "目标时窗内该规格钢筘已被其他正式方案占满，需调整织造时窗、拆批错峰或补充钢筘";
    if (/comb_id\s*为空/.test(clean)) return "工艺卡未维护推荐钢筘（排产参数 comb_id 为空），补齐后重排";
    if (/缺少织轴或钢筘排产参数|beam_id\s*为空/.test(clean)) return "工艺卡未维护推荐织轴（排产参数 beam_id 为空），补齐后重排";
    if (/无织造任务可校验/.test(clean)) return "本方案没有覆盖该批次的织造任务，无法校验织轴";
    if (/设备状态必须为/.test(clean)) {
      const codes = (clean.match(/当前不可用：([^。]+)/) || [])[1] || "";
      return `机台状态非可用${codes ? `：${codes}` : ""}，需先在设备台账恢复状态`;
    }
    if (/没有 ACTIVE 的|未命中产品/.test(clean)) {
      const allowed = (clean.match(/允许的设备为：([^。；]+)/) || [])[1] || "";
      return `所选机台不在该工序的产品-资源映射内${allowed ? `，允许机台：${allowed}` : ""}`;
    }
    if (/缺少工艺或产品关联/.test(clean)) return "任务缺少工艺或产品关联，需重新生成该批次任务链";
    const need = clean.match(/需要\s*([\d,.]+)\s*根/);
    if (need) {
      const owned = listCount((clean.match(/本任务已持有\s*([^，。；]+)/) || [])[1]);
      const held = listCount((clean.match(/被其他任务占用[：:]([^。]+)/) || [])[1]);
      const spec = (clean.match(/单轴米数\s*([\d.]+)\s*米/) || [])[1];
      return `织轴不足：需 ${need[1]} 根，空闲池只剩 ${(clean.match(/只找到\s*([\d,.]+)\s*根/) || [])[1] || "0"} 根${owned ? ` · 本任务已持有 ${owned} 根` : ""}${held ? ` · 时窗内被其他任务占 ${held} 根` : ""}${spec ? `（单轴 ${spec} 米）` : ""}`;
    }
    // 钢筘是正式排产硬约束。它的原文也包含“缺口”，必须先于通用的
    // 原纱缺口规则判断，否则会把“钢筘缺口 1 把”误摘要成“原纱缺口 1”。
    const reedGap = clean.match(/(?:钢筘|钢扣)[^。；]*?缺口\s*([\d,.]+)\s*(把|件)?/);
    if (reedGap) return `钢筘缺口 ${reedGap[1]}${reedGap[2] || "把"}`;
    const gap = clean.match(/缺口\s*([\d,.]+)\s*([A-Za-z㎏kgKG克]*)/);
    if (gap) return `原纱缺口 ${xinlanDisplayQuantity(gap[1].replaceAll(",", ""))}${gap[2] || ""}`;
    // 兜底只按句读切，绝不从括号或时间串中间截断。
    const first = clean.split(/[。；]/)[0] || clean;
    return first;
  }
  // 后端判定原文不能直接进表：任务编号、DB 记录号、取证尾巴会把一屏撑满却看不出该干什么。
  // 这里按高保真页面的密度压成一句话——只删实现细节，数值与结论一律保留；
  // 原文仍可在「失败计算过程与处理建议」和后端接口里取证，不在此处加折叠。
  const XINLAN_CHECK_TASK_CODE = "[A-Z]{2,}-\\d{14}-[0-9a-f]{6}-T\\d{4}";
  function xinlanDisplayQuantity(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toLocaleString("zh-CN", {maximumFractionDigits: 3}) : "—";
  }
  function xinlanCheckProseClean(text) {
    return String(text || "")
      .replace(/\d+\.\d{4,}/g, value => xinlanDisplayQuantity(value))
      .replace(/[（(][^（）()]*(?:模拟|演示|数据库)[^（）()]*[）)]/g, "")
      .replace(/在\s*xinlan_inventory_lot\s*中没有同步记录/g, "尚无库存同步记录")
      .replace(/material_code\s*为空/g, "纱线编码缺失")
      .replace(/(?:织轴|钢筘|设备)?记录号\s*[a-z_]+(?:_id)?\s*[=:]\s*\d+[；，]?/g, "")
      .replace(/\b[a-z_]+_id\s*[=:]\s*\d+[；，]?/g, "")
      .replace(/\bINACTIVE\b/g, "已停用")
      .replace(/\b(?:ACTIVE\s*\/\s*EFFECTIVE|ACTIVE|EFFECTIVE)\b/g, "有效")
      .replace(/【[^】]*】/g, "")
      .replace(/（后端按[^）]*）/g, "")
      .replace(/（通过\s*xinlan_schedule_task_batch[^）]*）/g, "")
      .replace(/（本方案内非取消任务）/g, "")
      .replace(/、合缸共享(?:染色|织造)任务\s*0\s*个/g, "")
      .replace(/（[^（）]*(?:product_id|operation_id|resource_type|resource_code|status=|[a-z_]+_id=|\bid=)[^（）]*）/g, "")
      .replace(/（[^（）]*中位数[^（）]*）/g, "")
      .replace(/向上取整\s*=\s*[\d,.]+\s*根/g, "")
      .replace(/在\s*AVAILABLE\/READY\/空闲\/可用\s*的钢筘台账中找不到未被\s*HELD\s*预占冲突的编号/g, "在钢筘台账中找不到可用编号")
      .replace(/已命中产品-工序资源映射(?:（[^）]*）)?/g, "")
      .replace(/排产参数(?:钢筘|织轴)记录号\s*\w+=[^，。；]*/g, "")
      .replace(/（首选参数[^）]*）/g, "")
      .replace(/（全部由本任务已持有的织轴满足[^）]*）/g, "")
      .replace(/（其中本任务已持有.*?新选[^）]*）/g, "")
      .replace(/（warn\s*级[^）]*）/g, "")
      .replace(/与\s*confirm_plan(?:\s*的\s*\w+)?\s*一致判定为阻断/g, "判定为阻断")
      .replace(/（与\s*confirm_plan\s*一致）/g, "")
      .replace(/[（(]\s*\d{4}-\d\d-\d\d[^）)]*[）)]/g, "")
      .replace(/[+-]\d\d:\d\d(?=[\s~）)、，。；])/g, "")
      .replace(/(?:时间窗|时窗)内无\s*HELD\s*预占冲突/g, "目标时窗内无占用冲突")
      .replace(/(?:HELD|ACTIVE)\s*预占/g, "正式预占")
      .replace(/已被\s*HELD\s*预占/g, "已被正式预占")
      .replace(/路线状态\s*ACTIVE，有效/g, "工艺卡路线有效")
      .replace(/且状态为\s*(?:[A-Z_]{3,}|台账未登记)/g, "")
      .replace(/[；，]?\s*(?:织轴|钢筘|设备)状态为\s*(?:[A-Z_]{3,}|台账未登记)/g, "")
      .replace(/按台账口径/g, "")
      .replace(/生产订单\s*\S+\s*绑定工艺卡\s*[^，]*，/g, "")
      .replace(/现货\s*[\d.]+\s*\+\s*余料\s*[\d.]+\s*-\s*预占\s*[\d.]+\s*=\s*([\d.]+)\s*(KG|kg)/g, "可用现货 $1$2")
      .replace(new RegExp("任务\\s*" + XINLAN_CHECK_TASK_CODE + "(?:\\s*的)?", "g"), "")
      .replace(new RegExp(XINLAN_CHECK_TASK_CODE, "g"), "")
      .replace(/MACHINE\s*资源/g, "机台")
      .replace(/\s+/g, " ")
      .replace(/[：:]\s*→\s*/g, "：")
      .replace(/([；，。])\s*[：:]\s*/g, "$1")
      .replace(/[；，、]{2,}/g, "；")
      .replace(/[，、]\s*(?=。)/g, "")
      .replace(/^[\s，。；、：:）(]+/, "")
      .replace(/[，。；、：:\s]+$/, "。")
      .replace(/\s{2,}/g, " ")
      .trim();
  }
  function xinlanCheckDetailBrief(item) {
    let text = xinlanCheckProseClean(item?.detail);
    if (!text) return "";
    // 阻断项走专门口径：传原文而不是清洗后的文本，否则 comb_id 这类判据会被提前抹掉。

    text = xinlanCheckProseClean(text);
    return F(text);
  }
  // The conclusion table presents only the concise business result.
  // Never change the authoritative check or its state.
  function xinlanConclusionCheckPresentation(item) {
    const status = xinlanCheckProseClean(item?.status),
      detail = xinlanCheckProseClean(item?.detail);
    if (item?.key === "beam" && item.presentationChecks?.length > 1) return { status, detail, evidence: "" };
    if (item?.key === "task" && item.state === "ok") {
      const dye = detail.match(/染色(?:任务)?\s*(\d+)\s*个/), weave = detail.match(/织造(?:任务)?\s*(\d+)\s*个/);
      if (dye && weave) return { status: "染色、织造任务已生成", detail: `${dye[1]}个染色任务、${weave[1]}个独立织造任务已形成任务骨架。`, evidence: detail };
    }
    if (item?.key === "yarn") {
      const compact = detail
        .replace(/([\w./-]+)[（(]([^（）()]*)[）)]\s*需求\s*([\d,.]+)\s*(kg)\s*，\s*(?:现货可用|可用现货)\s*([\d,.]+)\s*kg\s*，\s*现货缺口\s*([\d,.]+)\s*kg/gi, "$1（$2）：需求$3kg，现货$5kg，缺口$6kg")
        .replace(/；?\s*开工前须实际齐套，当前保留为最晚备齐风险/g, "")
        .replace(/计划到货保障\s*0\s*kg\s*[，；]?/gi, "")
        .replace(/[；，]{2,}/g, "；")
        .replace(/[；，。\s]+$/u, "");
      return { status: item.state === "warn" ? "供应待落实，开工前须齐套" : status,
        detail: compact + (detail.includes("最晚备齐风险") ? "；开工前须实际齐套。" : ""), evidence: "" };
    }
    if (item?.key === "tech" && item.state === "ok") {
      return { status: "已绑定且生效", detail: "技术工艺卡有效，可用于本批次排产。", evidence: detail };
    }
    if (item?.key !== "beam") return { status, detail, evidence: "" };
    const raw = String(item.detail || ""), needs = [...raw.matchAll(/需要\s*([\d,]+)\s*根/g)];
    // Multiple task requirements cannot be added without knowing shared axes.
    if (needs.length !== 1) return { status, detail: status || "请核对织轴需求及目标时窗。", evidence: detail };
    const need = Number(needs[0][1].replaceAll(",", "")),
      free = raw.match(/只找到\s*([\d,]+)\s*根/),
      ownedNumber = raw.match(/本任务已持有\s*(\d+)\s*根/),
      ownedCodes = raw.match(/本任务已持有\s+([^；。]+)/),
      owned = ownedNumber ? Number(ownedNumber[1]) : ownedCodes ? ownedCodes[1].split(/[、,，]/).filter(value => value.trim()).length : 0,
      type = raw.match(/本方案只接受轴型\s*([^；。，]+?)\s*的织轴/),
      typeNote = type ? `需匹配${type[1].trim()}轴型。` : "",
      basisNote = /台账.*均值.*兼容|兼容.*均值/.test(raw) ? "需求按台账均值计算。" : "";
    if (item.state === "bad" && free) {
      const available = Number(free[1].replaceAll(",", "")) + owned;
      return { status: `需求 ${need} 根 / 可用 ${available} 根`,
        detail: `目标时窗内兼容织轴不足，缺口 ${Math.max(0, need - available)} 根。${typeNote}${basisNote}`, evidence: detail };
    }
    if (item.state === "ok") return { status: `需求 ${need} 根 / 已匹配`,
      detail: `已匹配具体织轴，满足当前资源校验。${basisNote}`, evidence: detail };
    return { status, detail: status || "请核对织轴需求及目标时窗。", evidence: detail };
  }
  function xinlanConclusionCheckDetailHtml(item) {
    if (item.presentationChecks?.length > 1) {
      if (item.key === "reed" && item.presentationChecks.every(check => check.state === "ok")) {
        const specs = [...new Set(item.presentationChecks.map(check => xinlanConclusionCheckPresentation(check).status).filter(Boolean))];
        return `<span>${F(`钢筘规格${specs.join("、")}；各批次钢筘均满足目标时窗需求。`)}</span>`;
      }
      const concisePassed = { quantity: "各必要工序数量守恒", material_weave: "经纬纱需求已覆盖", machine_window: "全链路设备时窗无冲突" };
      const supply = item.presentationChecks.filter(check => check.key === "yarn").map(check => xinlanCheckProseClean(check.detail)).join("；");
      const gaps = [...supply.matchAll(/([\w./-]+)[（(][^（）()]*[）)][^；。]*?现货缺口\s*([\d,.]+)\s*kg/gi)];
      const coveredGaps = new Set(gaps.map(match => `${match[1]}|${Number(match[2].replaceAll(",", ""))}`));
      const coveredCodes = new Set(gaps.map(match => match[1])), branchGaps = new Map(), differing = new Set();
      const details = item.presentationChecks.map(check => {
        if (check.key === "material_weave" && check.state === "warn" && coveredGaps.size) {
          const text = xinlanCheckProseClean(check.detail);
          const parsed = [...text.matchAll(/([\w./-]+)\s*现货缺口\s*([\d,.]+)\s*kg/gi)];
          const remaining = text.replace(/([\w./-]+)\s*现货缺口\s*([\d,.]+)\s*kg/gi, (fact, code) => coveredCodes.has(code) ? "" : fact)
            .replace(/已有同步记录的数量缺口保留为供应风险，开工前必须实际齐套/g, "").replace(/[；，。\s]/g, "");
          if (!remaining) {
            for (const [, code, qty] of parsed) {
              const number = Number(qty.replaceAll(",", ""));
              if (!coveredGaps.has(`${code}|${number}`)) differing.add(code);
              const notes = branchGaps.get(code) || new Set();
              notes.add(`${check.conclusionBatchNo || "本批次"} ${xinlanDisplayQuantity(number)}kg`);
              branchGaps.set(code, notes);
            }
            return "";
          }
        }
        if (check.state === "ok" && concisePassed[check.key]) return concisePassed[check.key];
        return xinlanConclusionCheckPresentation(check).detail;
      }).filter(Boolean);
      const prose = [...new Set(details)].map(text => text.replace(/[；;。\s]+$/u, "")).join("；")
        .replace(/([\w./-]+)[（(][^（）()]*[）)][^；。]*/g, (fact, code) => differing.has(code)
          ? `${fact.replace("：需求", "：染色需求")}；织造分批缺口：${[...branchGaps.get(code)].join("、")}` : fact);
      return `<span>${F(prose)}。</span>`;
    }
    const view = xinlanConclusionCheckPresentation(item);
    return `<span>${F(view.detail)}</span>`;
  }
  // Project technical checks onto the prototype's business categories only.
  // Raw checks, blockers and scheduling decisions remain authoritative.
  function xinlanConclusionDisplayChecks(checks = []) {
    const categories = [
      ["tech", "技术工艺卡"], ["task", "任务完整性"],
      ["yarn", "原纱供给"], ["dye_machine", "染色资源"],
      ["beam", "织轴需求"], ["reed", "钢筘资源"],
      ["weave_machine", "织造资源"], ["due", "交期基础"],
    ];
    const aliases = { quantity: "task", material_weave: "yarn", machine_window: "weave_machine" };
    const groups = new Map(categories.map(([key]) => [key, []])), unknown = [];
    for (const check of checks) {
      const key = aliases[check.key] || (String(check.label || "").startsWith("染色资源") ? "dye_machine"
        : String(check.label || "").startsWith("织造资源") ? "weave_machine" : check.key);
      if (groups.has(key)) groups.get(key).push(check);
      else unknown.push({ ...check, displayLevel: check.level === "soft" ? "soft" : "hard" });
    }
    const rows = categories.flatMap(([key, label]) => {
      const members = groups.get(key);
      if (!members.length) return [];
      if (key === "weave_machine") {
        const resources = members.filter(check => check.key !== "machine_window"), windows = members.filter(check => check.key === "machine_window");
        if (resources.length > 1) return resources.flatMap((check, index) => {
          const row = xinlanConclusionDisplayChecks([{ ...check, key: "weave_machine", label }, ...(index === 0 ? windows : [])])[0];
          return [{ ...row, key: `weave_machine_${index + 1}`, label: `织造资源${index + 1}` }];
        });
      }
      const independent = members.filter(check => !check.cascade && check.state !== "ok");
      const candidates = independent.length ? independent : members;
      const rank = { bad: 3, warn: 2, ok: 1 };
      const worst = candidates.reduce((a, b) => (rank[b.state] || 0) > (rank[a.state] || 0) ? b : a);
      const primary = members.find(check => check.key === key) || members[0];
      const statusChecks = members.filter(check => check === primary || check.state !== "ok");
      const status = statusChecks.map(check => {
        if (check === primary) return xinlanConclusionCheckPresentation(check).status;
        const name = check.key === "machine_window" ? "全链路设备时窗" : check.label;
        return `${name}：${xinlanConclusionCheckPresentation(check).status}`;
      });
      const uniqueStatus = key === "beam" && members.length > 1 && members.every(check => check.state === "ok")
        ? `${members.length}项织轴需求已匹配` : [...new Set(status)].join("；");
      return [{ ...worst, key, label, status: uniqueStatus, cascade: Boolean(worst.cascade),
        displayLevel: key === "due" ? "soft" : "hard", presentationChecks: [...members].sort((a, b) => Number(b.key === key) - Number(a.key === key)) }];
    });
    // Future unclassified checks must remain visible rather than silently vanish.
    return rows.concat(unknown);
  }
  function xinlanConclusionChainGroups(rows, tasks = []) {
    const groups = [];
    const dyeKeys = chain => (chain.dyeIds || []).filter(id => {
      if (!id) return false;
      const task = tasks.find(task => task.id === id);
      return !task || /染/.test(task.process || "");
    });
    for (const row of rows) {
      const keys = dyeKeys(row.chain);
      const matches = groups.filter(group => keys.some(id => group.some(member => dyeKeys(member.chain).includes(id))));
      if (!matches.length) groups.push([row]);
      else {
        matches[0].push(row);
        for (const other of matches.slice(1)) { matches[0].push(...other); groups.splice(groups.indexOf(other), 1); }
      }
    }
    return groups.map(members => {
      if (members.length === 1) return members[0];
      const first = members[0], chains = members.map(row => row.chain),
        unique = values => [...new Set(values.filter(Boolean))],
        dyeIds = unique(chains.flatMap(chain => chain.dyeIds || [])),
        weaveIds = unique(chains.flatMap(chain => [...(chain.weaveIds || []), chain.weaveId])),
        title = unique(chains.map(chain => chain.batchNo)).join("、"),
        shares = Object.fromEntries(dyeIds.map(id => [id, chains.filter(chain => (chain.dyeIds || []).includes(id)).reduce((sum, chain) => sum + Number(chain.mergedTaskShares?.[id] || chain.orderContributionQty || chain.qty || 0), 0)])),
        chain = { ...first.chain, dyeIds, weaveIds, weaveId: weaveIds[0], batchType: "合缸批次",
          conclusionMembers: chains, conclusionTitle: title, mergedTaskShares: shares,
          executionQty: chains.reduce((sum, member) => sum + Number(member.orderContributionQty ?? member.qty ?? 0), 0),
          due: chains.map(member => member.due).filter(Boolean).sort()[0] || first.chain.due };
      const checks = [], seen = new Set();
      for (const member of members) for (const check of member.result.checks) {
        const weaving = check.key === "weave_machine" || String(check.label).startsWith("织造资源");
        const signature = JSON.stringify([check.key, check.state, check.cascade, check.status, check.detail, weaving ? member.chain.batchNo : ""]);
        if (seen.has(signature)) continue;
        seen.add(signature);
        checks.push({ ...check, conclusionChainId: member.chain.id, conclusionBatchNo: member.chain.batchNo, ...(weaving ? { detail: `${member.chain.batchNo}：${check.detail}` } : {}) });
      }
      const taskChecks = checks.filter(check => check.key === "task");
      if (taskChecks.length && taskChecks.every(check => check.state === "ok")) {
        const task = taskChecks[0];
        checks.splice(0, checks.length, ...checks.filter(check => check.key !== "task"));
        checks.push({ ...task, status: "染色、织造任务已生成", detail: `${unique(chains.flatMap(dyeKeys)).length}个共享染色任务、${weaveIds.length}个独立织造任务已形成任务骨架。` });
      }
      const result = { ...first.result, checks,
        blockers: checks.filter(check => check.state === "bad" && !check.cascade),
        warnings: checks.filter(check => check.state === "warn"),
        runnable: members.every(member => member.result.runnable),
        ready: members.every(member => member.result.ready) };
      return { chain, result };
    });
  }
  function xinlanChainFormalReadinessCheck(chain) {
    const base = xinlanChainPreScheduleCheck(chain);
    // 后端已经给出权威判定时（base.source === "backend"）直接采用，绝不再用本地
    // 规则覆写任何检查项的 state/status/detail —— 下面 reed 分支的按规格匹配、
    // beam 分支的按历史倒算都是前端自造的规则，后端从不校验，覆写正是
    // “界面报硬阻断、后端照样排产成功”的最后来源。
    if (base.source === "backend") {
      return base;
    }
    const yarn = base.yarn,
      planned = xinlanChainPlanned(chain),
      checks = base.checks.map((item) => {
        const next = { ...item };
        if (next.key === "tech") {
          next.detail = next.state === "ok"
            ? `${xinlanSchemeTechCardMeta(chain).status}，绑定时间${xinlanSchemeTechCardMeta(chain).bindAt}`
            : "只有已绑定并生效技术工艺卡的生产批次才允许正式排产";
        } else if (next.key === "task") {
          next.detail = next.state === "ok"
            ? next.detail
            : "需重新生成该批次完整的染色、织造执行链路";
        } else if (next.key === "yarn") {
          const stock = Number(yarn.stockAllocatedKg || 0),
            transit = Number(yarn.inTransitKg || 0),
            supplyShortage = Number(yarn.supplyShortage || 0),
            latestAt = xinlanFormatYarnTime((yarn.latestAt && yarn.latestAt !== "—" ? yarn.latestAt : yarn.estimatedUseAt));
          next.state = !yarn.known ? "bad" : yarn.finalReady ? "ok" : "warn";
          next.status = !yarn.known
            ? "供应数据未同步"
            : yarn.finalReady
              ? stock >= Number(yarn.demandKg || 0)
                ? `现货满足 · ${stock.toLocaleString()}kg`
                : `供应可保障 · 最晚${latestAt}`
              : `供应待落实 · ${supplyShortage.toLocaleString()}kg`;
          next.detail = !yarn.known
            ? "等待ERP/WMS同步主纱规格、库存、采购待到和采购供应数据；物料挂接缺失时不可正式排产"
            : `需求${Number(yarn.demandKg || 0).toLocaleString()}kg；当前可用现货${stock.toLocaleString()}kg${transit > 0 ? `；计划到货保障${transit.toLocaleString()}kg` : ""}；最迟到仓${latestAt}${supplyShortage > 0 ? `；仍有${supplyShortage.toLocaleString()}kg供应待落实，允许正式排产并同步形成采购到货约束，生产开工前必须实际齐套` : yarn.transitRisk ? "；供应缓冲偏紧，允许正式排产并持续预警，生产开工前必须实际齐套" : "；供应保障满足正式排产要求，生产开工前再校验实际入库齐套"}`;
        } else if (next.key === "beam") {
          next.detail = next.state !== "ok"
            ? next.detail
            : planned
              ? `织轴需求已锁定；最晚到位${chain.beamNeedAt}，预计交接${chain.handover}`
              : "织轴需求已生成；正式排产时倒算最晚到位时间、校验空轴可用性并完成资源锁定";
        } else if (next.key === "reed") {
          const weave = xinlanChainWeaves(chain)[0] || null,
            reedInfo = xinlanReedHandoverInfo(weave, chain);
          next.status = reedInfo.status;
          next.state = reedInfo.ready ? "ok" : "bad";
          next.detail = reedInfo.external
            ? "外协织造不占用厂内钢筘"
            : reedInfo.ready
              ? reedInfo.usageWindow?.known
                ? `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}需求${reedInfo.requiredQty}把；库存总量${reedInfo.total}把、上机中${reedInfo.mounted}把、数采在机${reedInfo.inMachine}把、目标时窗其他正式预占${reedInfo.plannedOccupied}把，当前时窗可用${reedInfo.available}把。占用从穿综开始至下机周转缓冲结束，正式排产后形成规格数量硬预占。`
                : `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}库存总量${reedInfo.total}把、当前空闲${reedInfo.currentFree}把；正式排产前必须在最终织造时窗再次校验。`
              : `钢筘规格${reedInfo.requiredSpecText||reedInfo.requiredSpec}需求${reedInfo.requiredQty}把、目标时窗可用${reedInfo.available}把、缺口${reedInfo.shortage}把，当前方案禁止正式排产；建议调整时窗、拆批错峰或采购${Math.max(1, reedInfo.shortage)}把，建议最晚到货${reedInfo.purchaseLatestAt}。`;
        } else if (String(next.key).startsWith("染色资源") || String(next.key).startsWith("织造资源")) {
          if (next.state === "ok" && String(next.status).startsWith("固定：")) {
            next.detail = "工艺卡指定设备有效；正式排产仅在该设备上计算合法时窗并完成硬锁定";
          } else if (next.state === "ok" && String(next.status).startsWith("已锁定：") && !planned) {
            next.status = String(next.status).replace(/^已锁定：/, "主选：");
            next.detail = "当前方案已形成主选设备和时间窗；正式排产时将重新校验设备状态、冲突与占用并完成硬锁定";
          } else if (next.state === "ok" && String(next.status).startsWith("候选")) {
            next.detail = String(next.detail)
              .replace("最终设备与时窗由联动排产确定", "正式排产时确定最终设备与时窗并完成硬锁定")
              .replace("系统推荐", "推荐");
          }
        }
        return next;
      }),
      blockers = checks.filter((item) => item.state === "bad"),
      warnings = checks.filter((item) => item.state === "warn"),
      dueRisks = warnings.filter((item) => item.key === "due"),
      blockingWarnings = warnings.filter((item) => item.level !== "soft" && !["due", "yarn", "material_weave", "beam"].includes(item.key));
    const result = {
      ready: blockers.length === 0 && warnings.length === 0,
      runnable: blockers.length === 0 && blockingWarnings.length === 0,
      blockers,
      warnings,
      dueRisks,
      blockingWarnings,
      checks,
      yarn,
      dyes: base.dyes,
      weave: base.weave,
    };
    return result;
  }
  function xinlanSchemeFormalReadinessCheck(scheme) {
    const targets = Yt(scheme),
      rows = (targets.length ? targets : scheme.chains).map((chain) => ({
        chain,
        result: xinlanChainFormalReadinessCheck(chain),
      })),
      blockers = rows.flatMap(({ chain, result }) => result.blockers.map((item) => ({ chain, item }))),
      warnings = rows.flatMap(({ chain, result }) => result.warnings.map((item) => ({ chain, item }))),
      dueRisks = rows.flatMap(({ chain, result }) => result.dueRisks.map((item) => ({ chain, item }))),
      blockingWarnings = rows.flatMap(({ chain, result }) => result.blockingWarnings.map((item) => ({ chain, item })));
    return {
      ready: rows.length > 0 && blockers.length === 0 && warnings.length === 0,
      runnable: rows.length > 0 && blockers.length === 0 && blockingWarnings.length === 0,
      rows,
      blockers,
      warnings,
      dueRisks,
      blockingWarnings,
      runnableRows: rows.filter(({ result }) => result.runnable),
    };
  }
  function xinlanFormalPrecheckSummary(chain, result) {
    const blockers = result.blockers.length,
      warnings = result.checks.filter(item => item.state === "warn"),
      dueOnly = warnings.length > 0 && warnings.every(item => item.key === "due"),
      planned = xinlanChainPlanned(chain),
      executionPending = !planned && Boolean(chain.formalScheduleException),
      className = blockers ? "bad" : warnings.length || executionPending ? "warn" : "ok";
    return {
      className,
      tabText: blockers ? `${blockers}项阻断` : executionPending ? "执行待重试" :
        dueOnly ? `${warnings.length}项交期风险` : warnings.length ? `${warnings.length}项风险` : "全部通过",
      text: planned
        ? blockers ? "已排产，当前检查存在异常" : warnings.length ? "已排产，存在风险项需持续跟踪" : "已排产，当前检查全部通过"
        : blockers ? "存在硬阻断，不可正式排产" : executionPending ? "前置检查无硬阻断，正式排产执行未完成，请重新排产" :
          dueOnly ? "存在交期风险，确认后可正式排产" : warnings.length ? "有风险可排产，需确认风险" : "正式排产条件全部通过",
    };
  }
  function xinlanSchemeFormalConclusion(scheme, precheck = xinlanSchemeFormalReadinessCheck(scheme)) {
    const chains = Array.isArray(scheme?.chains) ? scheme.chains : [],
      progress = ta(scheme),
      linkedQty = chains
        .filter((chain) => xinlanChainPlanned(chain))
        .reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0),
      pendingQty = Math.max(0, Number(scheme?.qty || 0) - linkedQty),
      formalExceptions = chains.filter((chain) => chain.formalScheduleException),
      allTasks = chains.flatMap((chain) => Ct(chain)),
      allCompleted = allTasks.length > 0 && allTasks.every((plan) => plan?.status === "completed"),
      anyRunning = allTasks.some((plan) => plan?.status === "running"),
      versionFor = (chain) => [apsPublishedVersion, apsCurrentVersion, ...apsPlanVersions].find(
        (row) => row && !["UNLOCKED", "CANCELLED", "BLOCKED"].includes(row.state) &&
          (row.successChainIds?.includes(chain.id) || row.lockedChainIds?.includes(chain.id)),
      ),
      dispatchOf = (chain) => {
        const version = versionFor(chain);
        if (chain?.dispatchStatus) return chain.dispatchStatus;
        // 页面刷新后版本状态丢失，按批次从服务端下发历史回读，避免已下发ERP的链路重新显示「待下发MES」。
        const historical = window.XinlanP1Execution?.dispatchStatusFor?.(chain?.batchNo) || "";
        if (historical) return historical;
        if (chain?.mesDispatched) return "RECEIVED";
        if (chain?.published || version?.state === "PUBLISHED")
          return version?.dispatchStatus || apsPublishedVersion?.dispatchStatus || "WAITING_DISPATCH";
        return version?.dispatchStatus || "";
      },
      dispatchStates = chains.map(dispatchOf).filter(Boolean),
      allReceived = chains.length > 0 && chains.every((chain) => dispatchOf(chain) === "RECEIVED"),
      anySending = dispatchStates.includes("SENDING"),
      // SENT = 派工已写进ERP排产表但没有MES回执；必须单独成一档，
      // 否则会落回下面的 FORMAL 分支继续显示「待下发MES」。
      anySent = dispatchStates.includes("SENT"),
      anyPartial = dispatchStates.includes("PARTIAL"),
      anyFailed = dispatchStates.includes("FAILED"),
      anyRecalled = dispatchStates.includes("RECALLED"),
       postLockBlockingRows = precheck.rows.filter(({ result }) =>
         result.blockers.length > 0 || result.blockingWarnings.length > 0,
       ),
       firstPostLockBlockingRow = postLockBlockingRows[0] || null,
       firstPostLockBlockingItem = firstPostLockBlockingRow
         ? firstPostLockBlockingRow.result.blockers[0] || firstPostLockBlockingRow.result.blockingWarnings[0]
         : null,
       // 正式排产的失败/阻断记录是一次真实执行结论，必须优先于“部分已排产”
       // 和“已排产”生命周期状态。实时复核的硬阻断也同样优先；允许带风险
       // 的原纱/交期 warning 不进入这里，仍按“风险可排产”展示。
       formalBlockingRows = chains
         .map((chain) => ({ chain, issue: chain?.formalScheduleException }))
         .filter(({ issue }) => Boolean(issue)),
       firstFormalBlockingRow = formalBlockingRows[0] || null,
       // 失败记录里的 reason 是上一次正式排产留下的整段后端原文；实时检查可用时
       // 优先用当前检查项的简短结论，避免旧文案把根因埋掉。
       firstFormalLiveItem = firstFormalBlockingRow
         ? postLockBlockingRows.find(({ chain }) => chain.id === firstFormalBlockingRow.chain.id)?.result.blockers[0] || null
         : null,
       firstFormalBlockingItem = firstFormalBlockingRow?.issue
         ? {
             label: firstFormalLiveItem?.label || firstFormalBlockingRow.issue.category || "正式排产阻断",
             status: firstFormalLiveItem?.detail || firstFormalBlockingRow.issue.reason || "正式排产未通过",
           }
         : null,
       firstBlockingRow = firstFormalBlockingRow || firstPostLockBlockingRow,
       firstBlockingItem = firstFormalBlockingItem || firstPostLockBlockingItem,
       // 实时阻断项的 status 只有一句结论，根因在 detail 里（工序、所需分钟、
       // 日历截止日）；优先取 detail，才能让横幅直接说明为什么排不出来。
       firstBlockingDigest = xinlanFormalBlockDigest(
         firstBlockingItem?.detail || firstBlockingItem?.status || "存在正式排产硬阻断",
       );

    if (!chains.length)
      return {
        stateCode: "UNCHECKED",
        text: "待检查",
        sub: "当前方案尚未生成可检查的生产批次",
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 1,
        stepLabel: "待检查",
      };
    // 正式排产阻断/失败是权威结果，优先于已完成、生产中和部分已排产等
    // 生命周期展示；否则页面会用生命周期状态覆盖“不可排产”。
    if (firstBlockingRow)
      return {
        stateCode: progress.all ? "FORMAL_EXCEPTION" : "BLOCKED",
        text: progress.all ? "已排产异常" : "不可排产",
        sub: `${xinlanChainBatchNo(firstBlockingRow.chain)} · ${firstBlockingItem?.label || "正式排产阻断"}：${firstBlockingDigest}${/请延长|先生成|建议|重新生成/.test(firstBlockingDigest) ? "" : "；请处理后重新复核"}`,
        className: "bad",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 4,
        stepLabel: progress.all ? "已排产异常" : "不可排产",
        nextLabel: "处理阻断项",
      };
    if (allCompleted)
      return {
        stateCode: "COMPLETED",
        text: "已完成",
        sub: "当前方案全部生产任务已完成，可查看实际完工与资源释放记录",
        className: "ok",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 7,
        stepLabel: "已完成",
      };
    if (anyRunning)
      return {
        stateCode: "RUNNING",
        text: "生产中",
        sub: "MES已返回开工或报工记录，当前方案正在生产执行",
        className: "ok",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 6,
        stepLabel: "生产中",
      };
    if (progress.all && allReceived)
      return {
        stateCode: "MES_RECEIVED",
        text: "已下发MES",
        sub: "MES已接收当前方案全部生产任务，等待车间开工",
        className: "ok",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "已下发MES",
        nextLabel: "等待生产执行",
      };
    if (progress.all && anyPartial)
      return {
        stateCode: "MES_PARTIAL",
        text: "MES部分失败",
        sub: "部分生产任务已接收，失败任务需在MES下发与回执中重试",
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "MES下发",
        nextLabel: "重试失败任务",
      };
    if (progress.all && anyFailed)
      return {
        stateCode: "MES_FAILED",
        text: "MES下发失败",
        sub: "MES未成功接收当前方案任务，请检查回执后重新下发",
        className: "bad",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "MES下发",
        nextLabel: "重新下发MES",
      };
    if (progress.all && anySending)
      return {
        stateCode: "MES_SENDING",
        text: "MES下发中",
        sub: "生产任务正在发送并等待MES回执",
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "MES下发",
        nextLabel: "等待MES回执",
      };
    if (progress.all && anyRecalled)
      return {
        stateCode: "MES_RECALLED",
        text: "MES已撤回",
        sub: "当前方案的MES任务已撤回，需重新确认后再次下发",
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "MES已撤回",
        nextLabel: "重新确认下发",
      };
    if (progress.all && anySent)
      return {
        stateCode: "MES_SENT",
        text: "已下发ERP（待回执）",
        sub: "派工已写入ERP排产表，尚未收到MES回执；领纱、整经按无回执口径显示完成",
        className: "ok",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 5,
        stepLabel: "已下发ERP",
        nextLabel: "等待MES回执",
      };
    if (progress.all)
      return {
        stateCode: "FORMAL",
        text: precheck.warnings.length ? "已排产（有风险）" : "已排产",
        sub: `方案${Number(scheme.qty || 0).toLocaleString()}米已完成正式排产${precheck.warnings.length ? "；存在供料或交期风险，请持续跟踪，开工前须实际齐套" : "，机台与织轴已锁定、钢筘时窗可用"}`,
        className: precheck.warnings.length ? "warn" : "ok",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 4,
        stepLabel: "已排产",
        nextLabel: "待下发MES",
        nextAction: "mes",
      };
    if (progress.partial)
      return {
        stateCode: "PARTIAL_FORMAL",
        text: "部分已排产",
        sub: `已排产${linkedQty.toLocaleString()}米，待处理${pendingQty.toLocaleString()}米${formalExceptions.length ? `；${xinlanChainBatchNo(formalExceptions[0])}：${xinlanFormalBlockDigest(formalExceptions[0].formalScheduleException.reason)}` : ""}`,
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 4,
        stepLabel: "部分已排产",
        nextLabel: "处理剩余批次",
      };
    if (precheck.runnableRows.length > 0 && precheck.runnableRows.length < precheck.rows.length) {
      const blockedRow = precheck.rows.find(({ result }) => !result.runnable),
        blockedItem = blockedRow?.result?.blockers?.[0] || blockedRow?.result?.blockingWarnings?.[0];
      return {
        stateCode: "PARTIAL_READY",
        text: "部分可排产",
        sub: `${precheck.runnableRows.length}条链路可正式排产，${precheck.rows.length - precheck.runnableRows.length}条硬阻断不可选择${blockedRow ? `；${xinlanChainBatchNo(blockedRow.chain)} · ${blockedItem?.label || "前置条件"}：${blockedItem?.status || "未满足"}` : ""}`,
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 3,
        stepLabel: "部分可排产",
        nextLabel: "先排可行链路",
      };
    }
    if (formalExceptions.length)
      return {
        stateCode: "BLOCKED",
        text: "不可排产",
        sub: `${xinlanChainBatchNo(formalExceptions[0])} · ${xinlanFormalBlockDigest(formalExceptions[0].formalScheduleException.reason)}`,
        className: "bad",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 2,
        stepLabel: "前置检查",
        nextLabel: "处理阻断项",
      };
    if (!precheck.runnable) {
      const first = precheck.blockers[0] || precheck.blockingWarnings[0];
      return {
        stateCode: "BLOCKED",
        text: "不可排产",
        sub: first ? `${xinlanChainBatchNo(first.chain)} · ${first.item.label}：${first.item.status}` : "存在正式排产前置条件未满足",
        className: "bad",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 2,
        stepLabel: "前置检查",
        nextLabel: "处理阻断项",
      };
    }
    if (precheck.warnings.length) {
      const first = precheck.warnings[0];
      return {
        stateCode: "RISK_READY",
        text: "有风险可排产",
        sub: `${xinlanChainBatchNo(first.chain)} · ${first.item.label}：${first.item.status}；确认风险后可正式排产`,
        className: "warn",
        linkedQty,
        pendingQty,
        precheck,
        stepNo: 3,
        stepLabel: "风险确认",
        nextLabel: "确认风险后排产",
      };
    }
    return {
      stateCode: "READY",
      text: "可排产",
      sub: "工艺、任务、原纱供应保障、设备、织轴、时窗和既有锁定占用均满足，且钢筘规格数量在目标使用时窗内可用",
      className: "ok",
      linkedQty,
      pendingQty,
      precheck,
      stepNo: 3,
      stepLabel: "可排产",
      nextLabel: "执行正式排产",
    };
  }
  function xinlanChainFormalSelectable(chain) {
    if (!chain || chain.linkedScheduled || "locked" === gt(chain)) return false;
    if (chain.linkedScheduleException) return false;
    // V3.2.85：正式排产失败是一次有效执行结论，不能因为基础前置检查仍通过就自动删除。
    // 默认保持不可选；只有用户从失败详情明确发起“重新正式排产”后，才允许带着旧结论重试。
    if (chain.formalScheduleException && !chain.formalRetryRequested) return false;
    const readiness = xinlanChainFormalReadinessCheck(chain);
    if (!readiness.runnable) return false;
    return true;
  }
  // 任务完整性坏在「旧方案缺织造/染色任务、后端判定重新生成即可补出」时，正式排产入口
  // 本身会先调用 schedule.generate 按当前日历重建任务链，旧方案的就绪性结论不能拦住这次
  // 重跑，否则「请重新生成方案」的提示永远无法从按钮落实。只有后端口径明确说“重新生成”
  // 才放行；日历仍不足（仅维护至 X）或未同步时保持阻断，把用户指回日历页面。
  function xinlanChainTaskRegenerable(chain) {
    const check = xinlanChainPreScheduleCheck(chain);
    if (check?.source !== "backend") return false;
    const blockers = check.blockers || [];
    if (!blockers.length) return false;
    return blockers.every((item) =>
      item.key === "task" &&
      /重新生成|现已维护至/.test(`${item.detail || ""} ${item.status || ""}`),
    );
  }
  function xinlanEligibleChains(scheme) {
    return Yt(scheme).filter((chain) => xinlanChainFormalSelectable(chain));
  }
  // 已排产链路允许勾选后下发MES；待排产链路直接用于正式排产。
  function xinlanDispatchEligibleChains(scheme) {
    return (scheme?.chains || []).filter((chain) =>
      xinlanChainLifecycleState(chain) === "formal" &&
      !chain.published &&
      !["SENDING", "RECEIVED"].includes(chain.dispatchStatus || ""),
    );
  }
  function xinlanSelectableChains(scheme) {
    const rows = [...xinlanEligibleChains(scheme), ...xinlanDispatchEligibleChains(scheme)];
    return [...new Map(rows.map((chain) => [chain.id, chain])).values()];
  }
  function xinlanSelectedDispatchChainIds() {
    return [...wt].filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return Boolean(
        chain &&
        xinlanChainLifecycleState(chain) === "formal" &&
        !chain.published &&
        !["SENDING", "RECEIVED"].includes(chain.dispatchStatus || ""),
      );
    });
  }
  // V3.1.55：已排产链路可能来自既有数据或其他计划版本。
  // 勾选后应自动关联到可下发的已锁定版本，避免MES入口因版本缓存不一致而保持灰色。
  function xinlanEnsureDispatchVersion(chainIds = []) {
    const ids = [...new Set(chainIds || [])].filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return Boolean(
        chain &&
        xinlanChainLifecycleState(chain) === "formal" &&
        !chain.published &&
        !["SENDING", "RECEIVED"].includes(chain.dispatchStatus || ""),
      );
    });
    if (!ids.length) return apsCurrentVersion;
    const containsAll = (version) => {
      const lockedIds = version?.lockedChainIds?.length
        ? version.lockedChainIds
        : (version?.successChainIds || []);
      return ["LOCKED", "PUBLISHED"].includes(version?.state) && ids.every((id) => lockedIds.includes(id));
    };
    if (containsAll(apsCurrentVersion)) return apsCurrentVersion;
    const existing = apsPlanVersions.find(containsAll);
    if (existing) {
      apsCurrentVersion = existing;
      return existing;
    }
    const createdAt = xinlanExecutionNow();
    const versionNo = `PLAN-${xinlanExecutionCompactDate()}-D${String(apsVersionSeq++).padStart(2, "0")}`;
    const version = {
      versionNo,
      runId: `RUN-DISPATCH-${xinlanExecutionCompactDate()}`,
      state: "LOCKED",
      createdAt,
      createdBy: xinlanCurrentGanttUser(),
      confirmedAt: createdAt,
      lockedAt: createdAt,
      lockedBy: xinlanCurrentGanttUser(),
      policyVersion: window.XinlanAPSPolicy?.getConfig?.().version || "默认规则",
      foundationHash: xinlanFoundationHash(),
      foundationStale: false,
      snapshot: xinlanCaptureDataSnapshot(),
      beforeSchedule: xinlanCaptureScheduleSnapshot(),
      schedule: xinlanCaptureScheduleSnapshot(),
      scope: "既有已排产链路MES下发",
      successChainIds: [...ids],
      lockedChainIds: [...ids],
      failedChainIds: [],
      formalBlockedChainIds: [],
      formalFailedChainIds: [],
      summary: { schemeTotal: new Set(ids.map((id) => E.find((row) => row.id === id)?.order).filter(Boolean)).size, batchTotal: ids.length, planned: ids.length, failed: 0, blocked: 0, formalLocked: ids.length },
    };
    ids.forEach((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      if (chain && !chain.planVersionNo) chain.planVersionNo = versionNo;
    });
    apsPlanVersions.unshift(version);
    apsCurrentVersion = version;
    apsExecutionAudit.unshift({ at: createdAt, action: "关联MES下发版本", versionNo, operator: xinlanCurrentGanttUser(), detail: `已关联${ids.length}条既有已排产链路，等待MES下发` });
    return version;
  }
  function xinlanMesReadonlyMode() {
    const selectedRows = [...wt].map((chainId) => E.find((row) => row.id === chainId)).filter(Boolean);
    if (selectedRows.length)
      return selectedRows.every((chain) => chain.mesDispatched || chain.dispatchStatus === "RECEIVED");
    return apsCurrentVersion?.dispatchStatus === "RECEIVED";
  }
  function Ut(e) {
    const t = xinlanSelectableChains(e);
    return t.length > 0 && t.every((chain) => wt.has(chain.id));
  }
  function _t(e) {
    return xinlanSelectableChains(e).length > 0;
  }
  function ea(e, t) {
    const a = e.filter((e) => "fixed" === e.deviceMode),
      s = e.filter((e) => "fixed" !== e.deviceMode),
      i = [
        ...new Set(
          a
            .filter((e) => e.machine)
            .map((e) => me(e.machine)?.name || e.machine),
        ),
      ],
      n = [
        ...new Set(
          s
            .filter((e) => e.machine && e.start)
            .map((e) => me(e.machine)?.name || e.machine),
        ),
      ],
      d = [
        ...new Set(
          s.flatMap((e) => xinlanCandidateMachines(e).map((e) => e.name)),
        ),
      ];
    return a.length && s.length
      ? {
          main: `${e.length}个${t}批次 · 固定${a.length}/非固定${s.length}`,
          sub: `固定：${i.join("、") || "待维护"}；${n.length ? `系统已排：${n.join("、")}` : `推荐候选：${d.slice(0, 4).join("、") || "待维护"}`}`,
        }
      : a.length
        ? {
            main: `${e.length}个${t}批次 · 固定工艺`,
            sub: i.join("、") || "固定设备待维护",
          }
        : {
            main: `${e.length}个${t}批次 · 非固定工艺`,
            sub: n.length
              ? `系统已排：${n.join("、")}`
              : `系统推荐：${d.slice(0, 4).join("、") || "候选资源待维护"}`,
          };
  }
  let xinlanDyeOverviewExpandedCard = null,
    xinlanDyeOverviewOutsideHandler = null,
    xinlanDyeOverviewKeyHandler = null,
    xinlanDyeOverviewResizeHandler = null;
  function xinlanSyncDyeOverviewCompactBoundary(card) {
    if (!card) return;
    const row = card.closest(".linkage-row");
    if (!row) return;
    const reference =
      row.querySelector(".resource-summary-stage") ||
      row.querySelector(".weave-task-stage") ||
      row.querySelector(".linkage-actions") ||
      row;
    const cardRect = card.getBoundingClientRect();
    const referenceRect = reference.getBoundingClientRect();
    const compactBoundary = Math.max(1, referenceRect.bottom - cardRect.top);
    card.style.setProperty("--dye-compact-boundary", `${compactBoundary}px`);
    const summary = card.querySelector(".overview-dye-summary");
    const compactSummaryHeight = 96;
    const expandedExtra = card.classList.contains("is-expanded") && summary
      ? Math.max(0, summary.scrollHeight - compactSummaryHeight)
      : 0;
    card.style.setProperty("--dye-expanded-summary-extra", `${expandedExtra}px`);
  }
  function xinlanCloseDyeOverviewPopover() {
    if (xinlanDyeOverviewExpandedCard) {
      const row = xinlanDyeOverviewExpandedCard.closest(".linkage-row");
      xinlanDyeOverviewExpandedCard.classList.remove("is-expanded");
      xinlanDyeOverviewExpandedCard.setAttribute("aria-expanded", "false");
      xinlanDyeOverviewExpandedCard.style.removeProperty("--dye-compact-boundary");
      xinlanDyeOverviewExpandedCard.style.removeProperty("--dye-expanded-summary-extra");
      row?.classList.remove("has-dye-expanded");
      xinlanDyeOverviewExpandedCard = null;
    }
    if (xinlanDyeOverviewOutsideHandler) {
      document.removeEventListener("mousedown", xinlanDyeOverviewOutsideHandler, true);
      xinlanDyeOverviewOutsideHandler = null;
    }
    if (xinlanDyeOverviewKeyHandler) {
      document.removeEventListener("keydown", xinlanDyeOverviewKeyHandler, true);
      xinlanDyeOverviewKeyHandler = null;
    }
    if (xinlanDyeOverviewResizeHandler) {
      window.removeEventListener("resize", xinlanDyeOverviewResizeHandler);
      xinlanDyeOverviewResizeHandler = null;
    }
  }
  function xinlanOpenDyeOverviewPopover(card, schemeId) {
    if (!card || !schemeId) return;
    xinlanCloseWeaveOverviewCard();
    if (xinlanDyeOverviewExpandedCard === card) {
      xinlanCloseDyeOverviewPopover();
      return;
    }
    xinlanCloseDyeOverviewPopover();
    xinlanCloseStageOverviewCard();
    const row = card.closest(".linkage-row");
    card.classList.add("is-expanded");
    card.setAttribute("aria-expanded", "true");
    row?.classList.add("has-dye-expanded");
    xinlanDyeOverviewExpandedCard = card;
    xinlanSyncDyeOverviewCompactBoundary(card);
    requestAnimationFrame(() => xinlanSyncDyeOverviewCompactBoundary(card));
    xinlanDyeOverviewResizeHandler = () => {
      if (xinlanDyeOverviewExpandedCard === card)
        requestAnimationFrame(() => xinlanSyncDyeOverviewCompactBoundary(card));
    };
    window.addEventListener("resize", xinlanDyeOverviewResizeHandler);
    setTimeout(() => {
      xinlanDyeOverviewOutsideHandler = (event) => {
        if (!card.contains(event.target)) xinlanCloseDyeOverviewPopover();
      };
      xinlanDyeOverviewKeyHandler = (event) => {
        if (event.key === "Escape") xinlanCloseDyeOverviewPopover();
      };
      document.addEventListener("mousedown", xinlanDyeOverviewOutsideHandler, true);
      document.addEventListener("keydown", xinlanDyeOverviewKeyHandler, true);
    }, 0);
  }
  function xinlanOverviewWarpHandover(scheme, plans, yarn) {
    // Demand is a planned axis count; execution quantities must never be inferred from it.
    const rows = [...new Map((plans || []).filter(Boolean).map(row => [row.backendTaskId || row.id, row])).values()],
      ids = new Set(rows.map(row => row.id)),
      chains = [...new Map((scheme?.chains || []).filter(chain =>
        (chain.dyeIds || []).some(id => ids.has(id))).map(chain =>
        [`${chain.order}::${chain.batchNo || chain.batch || chain.id}`, chain])).values()],
      requiredFor = row => {
        const ownChains = chains.filter(chain => (chain.dyeIds || []).includes(row.id));
        if (!ownChains.length) return null;
        const members = Array.isArray(row.mergeMembers) ? row.mergeMembers : [];
        if (!members.every(member => ownChains.some(chain => chain.order === member.order && chain.batchNo === member.batchNo))) return null;
        // A source-provided per-dye demand takes precedence over the full production-batch demand.
        const explicit = Number(row.warpRequiredQty);
        if (row.warpRequiredQty != null) return Number.isSafeInteger(explicit) && explicit > 0 ? explicit : null;
        if (!ownChains.every(chain => (chain.dyeIds || []).length === 1 &&
          Number.isSafeInteger(Number(chain.beamQty)) && Number(chain.beamQty) > 0)) return null;
        return ownChains.reduce((sum, chain) => sum + Number(chain.beamQty), 0);
      },
      requirements = rows.map(requiredFor),
      requiredQtyKnown = requirements.length > 0 && requirements.every(value => value != null),
      requiredQty = requiredQtyKnown ? requirements.reduce((sum, value) => sum + value, 0) : 0,
      formal = chains.length > 0 && chains.every(xinlanChainPlanned),
      hasFeedback = row => {
        const ownField = ['warpStatus', 'warpCompletedQty', 'warpCompletedAt'].some(key =>
          row[key] !== undefined && row[key] !== null && String(row[key]).trim() !== '');
        const source = String(row.warpStatusSource || row.warpFeedbackSource || row.statusSource || row.feedbackSource || '');
        const members = Array.isArray(row.mergeMembers) ? row.mergeMembers : [];
        const completeScope = members.every(member => chains.some(chain =>
          chain.order === member.order && chain.batchNo === member.batchNo));
        // A shared-task total cannot be assigned wholesale to each member batch.
        return formal && completeScope && ownField && (row.hasThirdPartyStatus === true || row.hasRealtimeStatus === true ||
          /MES|WMS|ERP|第三方|报工|回传/i.test(source));
      },
      feedback = rows.filter(hasFeedback),
      hasQty = row => row.warpCompletedQty !== undefined && row.warpCompletedQty !== null &&
        String(row.warpCompletedQty).trim() !== '' && Number.isInteger(Number(row.warpCompletedQty)) && Number(row.warpCompletedQty) >= 0,
      completedQtyKnown = rows.length > 0 && feedback.length === rows.length && feedback.every(hasQty),
      completedQty = completedQtyKnown ? feedback.reduce((sum, row) => sum + Number(row.warpCompletedQty), 0) : null,
      realtime = feedback.length > 0,
      yarnDisplayStatus = String(yarn?.displayStatus || yarn?.status || '').trim(),
      yarnGateBlocked = !(yarn?.stockReady && ['已预占', '现货满足', '领纱完成'].includes(yarnDisplayStatus));
    let status = '待整经';
    const eachTaskComplete = rows.every(row => requiredFor(row) != null &&
      hasFeedback(row) && hasQty(row) && Number(row.warpCompletedQty) >= requiredFor(row));
    if (requiredQtyKnown && completedQtyKnown && eachTaskComplete) status = '整经完成';
    else if (feedback.some(row => (hasQty(row) && Number(row.warpCompletedQty) > 0) || /进行|整经中|running|progress/i.test(String(row.warpStatus || '')))) status = '整经中';
    const windows = chains.map(xinlanChainWarpingWindow),
      end = windows.every(row => row.end) ? windows.map(row => row.end).sort((a, b) => new Date(a) - new Date(b)).at(-1) : '',
      completedAt = completedQtyKnown && status === '整经完成' && feedback.every(row => row.warpCompletedAt)
        ? feedback.map(row => row.warpCompletedAt).sort((a, b) => new Date(a) - new Date(b)).at(-1) : '',
      timeText = !formal ? '正式排产后倒算' : completedAt ? `实际完成 ${xinlanCompactResourceDate(completedAt)}`
        : end ? `计划交接 ${xinlanCompactResourceDate(end)}` : '整经计划窗口待同步',
      progressText = `${requiredQtyKnown ? `需求 ${requiredQty}轴` : '需求轴数待生成'} · ${completedQtyKnown ? `已完成 ${completedQty}轴` : '完成量未回传'}`,
      className = realtime ? (status === '整经完成' ? 'ok' : 'warn') : 'scheduled',
      summaryText = `${progressText} · ${timeText}`;
    const reservedFeedback=chains.map(chain=>chain.preparationFeedback?.WARP);
    if(formal&&reservedFeedback.length&&reservedFeedback.every(Boolean)){
      const allDone=reservedFeedback.every(f=>f.status==='COMPLETED');
      const failed=reservedFeedback.some(f=>f.status==='FAILED');
      const active=reservedFeedback.some(f=>f.status==='IN_PROGRESS');
      const assumedCompleted=allDone&&reservedFeedback.every(f=>f.defaulted);
      return {status:allDone?'整经完成':failed?'整经失败':active?'整经中':'待整经',
        className:allDone?'ok':failed?'bad':'warn',requiredQty,requiredQtyKnown,
        completedQty:null,completedQtyKnown:false,timeText,
        progressText:assumedCompleted?'无回执默认完成':'完成数量未回传',
        summaryText:assumedCompleted?'无回执默认完成':timeText,yarnGateBlocked,yarnDisplayStatus,
        realtime:reservedFeedback.some(f=>!f.defaulted),assumedCompleted};
    }
    return { status, className, requiredQty, requiredQtyKnown, completedQty, completedQtyKnown,
      timeText, progressText, summaryText, yarnGateBlocked, yarnDisplayStatus, realtime };
  }
  function xinlanOverviewDyeTiming(scheme, plans) {
    const rows = [...new Map((plans || []).filter(Boolean).map(row => [row.backendTaskId || row.id, row])).values()],
      formal = rows.filter(row => row.backendTaskId != null ? xinlanFormalTaskForDue(row) :
        (scheme?.chains || []).some(chain => (chain.dyeIds || []).includes(row.id) && xinlanChainPlanned(chain))),
      // 已有试排时间时也用于页面时窗展示；只有“正式”统计仍只认 formal。
      timingRows = formal.length ? formal : rows.filter(row => row.ganttStartAt || row.start),
      moments = timingRows.map(row => {
        const start = row.ganttStartAt ? new Date(row.ganttStartAt) : row.backendTaskId == null ? xinlanGanttStartDate(row) : null,
          end = row.ganttEndAt ? new Date(row.ganttEndAt) : row.backendTaskId == null ? xinlanGanttEndDate(row) : null;
        return { row, start, end };
      }).filter(item => item.start && item.end && Number.isFinite(item.start.getTime()) &&
        Number.isFinite(item.end.getTime()) && item.end > item.start),
      complete = rows.length > 0 && formal.length === rows.length,
      allDone = complete && formal.every(row => ['COMPLETED', 'DONE'].includes(String(row.backendTaskStatus || row.status).toUpperCase())),
      anyRunning = formal.some(row => ['RUNNING', 'IN_PROGRESS', 'STARTED'].includes(String(row.backendTaskStatus || row.status).toUpperCase())),
      hasTrialWindow = !formal.length && moments.length > 0,
      statusText = allDone ? '已完成' : anyRunning ? '生产中' : complete ? '已排' : formal.length ? '部分已排' : hasTrialWindow ? '已计算' : '待排',
      statusClass = formal.length ? 'locked' : 'generated',
      earliest = moments.map(item => item.start).sort((a, b) => a - b)[0],
      latest = moments.map(item => item.end).sort((a, b) => a - b).at(-1),
      hours = moments.reduce((sum, {row, start, end}) => {
        const segments = Array.isArray(row.ganttSegments) ? row.ganttSegments : [];
        const valid = segments.map(segment => [new Date(segment.start), new Date(segment.end)])
          .filter(([a,b]) => Number.isFinite(a.getTime()) && Number.isFinite(b.getTime()) && b > a && a >= start && b <= end);
        return sum + (valid.length === segments.length && valid.length > 0
          ? valid.reduce((total, [a,b]) => total + (b - a) / 36e5, 0) : (end - start) / 36e5);
      }, 0),
      windowText = !moments.length ? '正式排产时计算' : moments.length !== timingRows.length ? '部分时窗待同步' :
        `${formal.length && !complete ? '部分已排 · ' : ''}${xinlanCompactResourceDate(earliest.toISOString())}—${xinlanCompactResourceDate(latest.toISOString())}`,
      durationText = !moments.length ? '正式排产后计算' : moments.length !== timingRows.length ? '已排工时待同步' :
        `${formal.length && !complete ? '部分已排 · ' : ''}${Number(hours.toFixed(2)).toLocaleString()}小时`;
    return { formalCount: formal.length, timingCount: timingRows.length, statusText, statusClass, windowText, durationText };
  }
  function xinlanOverviewDyeCard(scheme, yarn) {
    const plans = (Array.isArray(scheme?.dyes) ? scheme.dyes : []).filter(Boolean);
    if (!plans.length)
      return {
        html: '<div class="overview-dye-empty">染色任务待生成，产线与时窗待正式排产</div>',
        detailHtml: '<div class="overview-dye-detail-empty">染色任务待生成，暂无完整信息</div>',
      };
    const uniqueRows = (rows) => {
        const seen = new Set();
        return (rows || []).filter((row) => {
          const key = String(row?.id || row?.name || row || '').trim();
          if (!key || seen.has(key)) return false;
          seen.add(key);
          return true;
        });
      },
      fixedPlans = plans.filter((plan) => plan.deviceMode === 'fixed'),
      selectedMachines = uniqueRows(
        plans
          .filter((plan) => plan.machine)
          .map((plan) => {
            const machine = me(plan.machine);
            return machine || { id: plan.machine, name: plan.machine, type: plan.process || '染色产线' };
          }),
      ),
      candidateMachines = uniqueRows(
        plans.flatMap((plan) => xinlanCandidateMachines(plan)),
      ),
      lineRows = selectedMachines.length ? selectedMachines : candidateMachines,
      lineNames = lineRows.map((machine) => `${machine.name || machine.id}${machine.id && machine.name !== machine.id ? `（${machine.id}）` : ''}`),
      lineText = lineNames.length
        ? `${lineNames[0]}${lineNames.length > 1 ? `等${lineNames.length}条` : ''}`
        : '产线待匹配',
      showRecommendedSource = fixedPlans.length === 0,
      timing = xinlanOverviewDyeTiming(scheme, plans),
      windowText = timing.windowText,
      durationText = timing.durationText,
      // 染色量是**批次级**口径：同批次的片染、浆纱（机台 machine_type=DYEING 也算染色车间）各自带
      // 同一个批次数量，按任务累加会让 8000 米的单显示成 16,000；只能按批次计一次。
      // 合缸共享的染色任务本来就只出现一次；不同批次仍要累加。
      qty = (() => {
        const quantities = new Map(), scope = new Set((scheme?.chains || []).map(chain => `${chain.order}::${chain.batchNo}`));
        plans.forEach(plan => {
          const members = Array.isArray(plan.mergeMembers) && plan.mergeMembers.length ? plan.mergeMembers :
            [{order: plan.order, batchNo: plan.batchNo || plan.split, shareQuantity: plan.qty}];
          members.filter(member => !scope.size || scope.has(`${member.order}::${member.batchNo}`)).forEach(member => {
            const key = `${member.order}::${member.batchNo}`;
            quantities.set(key, Math.max(quantities.get(key) || 0, Number(member.shareQuantity) || 0));
          });
        });
        return [...quantities.values()].reduce((sum, value) => sum + value, 0);
      })(),
      orderNos = new Set(plans.map((plan) => String(plan.order || '').trim()).filter(Boolean));
    (scheme?.chains || []).forEach((chain) =>
      (Array.isArray(chain?.mergeMembers) ? chain.mergeMembers : []).forEach((member) => {
        const orderNo = String(member?.order || '').trim();
        if (orderNo) orderNos.add(orderNo);
      }),
    );
    const cards = [...orderNos]
        .map((orderNo) => O.find((row) => row.order === orderNo)?.techCard)
        .filter(Boolean),
      processRows = [...new Set((cards.length
        ? cards.map((card) => String(card.dyeMode || card.processName || '').trim())
        : plans.map((plan) => String(plan.process || '').trim())
      ).filter(Boolean))],
      colorRows = [...new Set(plans.map((plan) => String(plan.color || '').trim()).filter(Boolean))],
      prepRows = [...new Set(cards.map((card) => String(card.prepTime || '').split(/[，,]/)[0].trim()).filter(Boolean))],
      processText = `${processRows[0] || '染色工艺待维护'}${processRows.length > 1 ? `等${processRows.length}种` : ''}${colorRows.length === 1 ? ` · ${colorRows[0]}` : ''}${prepRows.length === 1 ? ` · ${prepRows[0]}` : ''}`,
      quantityText = orderNos.size > 1 ? `合缸 ${qty.toLocaleString()}米` : `${qty.toLocaleString()}米`,
      warp = xinlanOverviewWarpHandover(scheme, plans, yarn),
      missingLine = plans.some((plan) => !plan.machine && !xinlanCandidateMachines(plan).length),
      risky = plans.some((plan) => plan.risk || plan.conflict),
      matchClass = missingLine ? 'bad' : risky ? 'warn' : 'ok',
      matchText = missingLine ? '产线能力待确认' : risky ? '存在排产风险' : '产线能力匹配',
      lineFull = lineNames.join('、') || '产线待匹配',
      processFull = [
        ...processRows,
        ...colorRows,
        ...prepRows,
      ].filter(Boolean).join(' · '),
      sourceTag = showRecommendedSource ? '<em class="recommended">推荐</em>' : '';
    // 按高保真简化染色卡片；领纱、整经交接放在前置任务区。
    return {
      html: `<div class="overview-dye-summary"><div class="overview-dye-summary-row overview-dye-line-row" title="${F(lineFull)}"><i>产线</i><div><b class="overview-dye-line-compact">${F(lineText)}</b><b class="overview-dye-line-full">${F(lineFull)}</b>${sourceTag}</div></div><div class="overview-dye-summary-row" title="${F(windowText)}"><i>时窗</i><b>${F(windowText)}</b></div><div class="overview-dye-summary-row result ${matchClass}"><i>执行结论</i><b>${F(matchText)}</b></div></div>`,
      detailHtml: `<div class="overview-dye-detail-list"><div class="overview-dye-detail-row"><i>预计工时</i><b>${F(durationText)}</b></div><div class="overview-dye-detail-row"><i>染色量</i><b>${F(quantityText)}</b></div><div class="overview-dye-detail-row" title="${F(processFull || processText)}"><i>工艺</i><b>${F(processText)}</b></div></div>`,
      warp,
      timing,
    };
  }
  function xinlanSchemeResourceRecommendationHtml(scheme) {
    return [...(scheme?.chains || [])]
      .sort((left, right) => xinlanBatchSequence(left) - xinlanBatchSequence(right))
      .map((chain) => {
        const weaves = xinlanChainWeaves(chain),
          reeds = weaves.map((weave) => xinlanReedHandoverInfo(weave, chain, scheme)),
          reedRequired = reeds.reduce((sum, reed) => sum + Number(reed.requiredQty || 0), 0),
          reedReady = reeds.reduce((sum, reed) => sum + (reed.ready ? Number(reed.requiredQty || 1) : 0), 0),
          reedCodes = [...new Set(reeds.map((reed) => reed.assignedCode).filter(Boolean))],
          beamCodes = [...new Set(
            (chain.dyeIds || []).flatMap((planId) => {
              const plan = A.find((item) => item.id === planId);
              return plan ? ue(plan).codes : [];
            }),
          )],
          reedText = reeds.length
            ? `${reedReady === reedRequired ? "已分配" : "系统推荐"} ${reedCodes.join("、") || "待匹配"}`
            : "织造任务待生成",
          handoverText = xinlanChainPlanned(chain)
            ? `共享染色后分流${weaves.length}条织造任务 · 交接 ${chain.handover || "待计算"}${null == chain.buffer ? "" : chain.buffer < 0 ? ` · 晚到${Math.abs(chain.buffer)}小时` : ` · 缓冲${chain.buffer}小时`}`
            : "交接时窗待正式排产计算";
        return `<div class="scheme-resource-recommend-row"><b>${F(xinlanChainBatchNo(chain))}</b><span>织轴 ${Number(chain.beamQty || 0)}轴 · ${F(beamCodes.join("、") || chain.beamDemandId || "编号待匹配")}</span><span>钢筘 ${reedReady}/${reedRequired || weaves.length}把 · ${F(reedText)}</span><small>${F(handoverText)}</small></div>`;
      })
      .join("");
  }
  function xinlanPlannedMomentText(value) {
    const text = String(value || "").trim();
    if (/^\d{4}-\d{2}-\d{2}T/.test(text) && Number.isFinite(new Date(text).getTime())) {
      return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai',
        year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
        hourCycle: 'h23' }).format(new Date(text));
    }
    return text.replaceAll('-', '/');
  }
  function xinlanCompactResourceDate(value) {
    const text = xinlanPlannedMomentText(value);
    if (!text || text.startsWith("待")) return "待排产";
    return text.replace(/^2026[-/]/, "").replace(/-/g, "/").replace(/\s+/, " ");
  }
  function xinlanBeamLedgerType(value) {
    const text = String(value || "").replaceAll(" ", "");
    // Φ800×2200 要先判，否则会被下面「2200」的裸数字规则抢去归成 2.2 米（与后端 normalize_beam_type 同序）。
    if (/Φ800×2200|Φ800x2200|JZ-230|2\.3米|2300/i.test(text)) return "2.3米轴型";
    if (/JZ-220|2\.2米|2200/.test(text)) return "2.2米轴型";
    if (/JZ-250|2\.5米|2500/.test(text)) return "2.5米轴型";
    return String(value || "轴型待维护").trim();
  }
  function xinlanBeamTypeCompatible(ledgerType, requiredType) {
    const left = xinlanBeamLedgerType(ledgerType), right = xinlanBeamLedgerType(requiredType);
    const isMeters = (value) => /^2\.\d米轴型$/.test(value);
    if (!String(ledgerType || "").trim() || !String(requiredType || "").trim() || left === right) return true;
    // 台账用「必佳乐新/宽必佳乐」这类机型名，需求轴型只是兜底米数 → 口径不可比，不按轴型过滤
    return isMeters(left) !== isMeters(right);
  }
  // 「未指定车间」只是台账 workshop 为空时的展示写法，当成真实车间名会让所有轴都判为车间不兼容
  function xinlanKnownWorkshop(value) {
    const text = String(value ?? "").trim();
    return text && !/^(未指定车间|未指定|待维护|未维护|—|-|\/)$/.test(text) ? text : "";
  }
  function xinlanBeamCandidateRows(requiredType, preferredCodes = [], limit = 50, machineId = "", workshop = "") {
    const type = xinlanBeamLedgerType(requiredType),
      ledger = window.XinlanMasterData?.getBeams?.() || window.XinlanMasterData?.state?.beams || [],
      preferred = new Set((preferredCodes || []).filter(Boolean)),
      targetWorkshop = xinlanKnownWorkshop(workshop),
      statusRank = { "空轴": 0, "满轴": 1, "染色中": 2, "上织机中": 3, "使用中": 4, "了机待周转": 5 },
      crossWorkshop = (row) => {
        const ledgerWorkshop = xinlanKnownWorkshop(row.workshop);
        return Boolean(targetWorkshop && !row.universal && ledgerWorkshop && ledgerWorkshop !== targetWorkshop);
      };
    // 与后端一致：非通用织轴必须归属目标车间。这里只是台账参考，
    // 还没有校验完整占用时窗、周转释放与 HELD 预占，不能当作正式可用数。
    const matched = ledger
      .filter((row) => window.XinlanBeamStrictCheck?.()===false || xinlanBeamTypeCompatible(row.type, type))
      .filter((row) => !targetWorkshop || row.universal || xinlanKnownWorkshop(row.workshop) === targetWorkshop)
      .filter((row) => window.XinlanBeamStrictCheck?.()===false || !machineId || !Array.isArray(row.compatibleMachines) || !row.compatibleMachines.length || row.compatibleMachines.some(value=>[String(machineId),String(me(machineId)?.model||'')].includes(String(value))))
      .sort((left, right) => (statusRank[left.status] ?? 8) - (statusRank[right.status] ?? 8) || Number(!preferred.has(left.code)) - Number(!preferred.has(right.code)) || Number(crossWorkshop(left)) - Number(crossWorkshop(right)) || String(left.code).localeCompare(String(right.code), "zh-CN"));
    const rows = matched
      .slice(0, Math.max(1, limit))
      .map((row) => ({ code: row.code, spec: row.type || type, status: crossWorkshop(row) ? `${row.status || "候选"}·跨分厂` : row.status, source: "织轴台账" }));
    if (rows.length) {
      rows.totalCount = matched.length;
      return rows;
    }
    const empty=[];empty.totalCount=0;return empty;
  }

  function xinlanReedCandidateRows(reed, requiredSpec, machineId = "", limit = 3) {
    const master = window.XinlanMasterData,
      preferredCodes = [reed?.assignedCode, reed?.recommendedCode].filter((code) => code && code !== "—"),
      fromCheck = (reed?.candidates || []).map((row) => row?.code).filter(Boolean),
      orderedCodes = [...new Set([...preferredCodes, ...fromCheck])],
      rows = [];
    orderedCodes.forEach((code) => {
      const masterRow = master?.getReed?.(code), checkRow = (reed?.candidates || []).find((item) => item?.code === code);
      rows.push({ code, spec: masterRow?.spec || checkRow?.spec || requiredSpec, status: checkRow?.status || masterRow?.status || "候选", source: "钢筘台账" });
    });
    if (rows.length < limit) {
      // 同 xinlanReedCheck：findReeds 的规格键匹配不了台账规格串，会把全部台账行当备选。
      const extras = (master?.getReeds?.() || []).filter((row) => String(row?.spec || "").trim() === String(requiredSpec || "").trim());
      extras.forEach((row) => {
        if (rows.length >= limit || rows.some((item) => item.code === row.code)) return;
        rows.push({ code: row.code, spec: row.spec || requiredSpec, status: row.status || "空闲", source: "钢筘台账" });
      });
    }
    return rows.slice(0, Math.max(1, limit));
  }
  function xinlanResourceCandidateSummary(rows, fallbackCode, fallbackSpec) {
    const list = Array.isArray(rows) ? rows.filter((row) => row?.code) : [],
      primary = list[0] || { code: fallbackCode || "编号待匹配", spec: fallbackSpec || "规格待维护" },
      backups = list.slice(1, 3);
    return { list, primary, backups, count: Number(rows?.totalCount ?? list.length) };
  }
  function xinlanWeavingResourceGroups(source, scheme = null) {
    const chains = Array.isArray(source?.chains) ? source.chains : source ? [source] : [],
      mergedOrders = new Set(chains.flatMap((chain) => (Array.isArray(chain?.mergeMembers) ? chain.mergeMembers : []).map((row) => String(row?.order || "").trim()).filter(Boolean))),
      isMergedOrder = mergedOrders.size > 1 || chains.some((chain) => (Array.isArray(chain?.mergeMembers) ? chain.mergeMembers.length : 0) > 1),
      beamLedgerById = new Map((window.XinlanMasterData?.getBeams?.() || []).map((row) => [Number(row?.id), row])),
      splitByBatch = chains.length > 1,
      groupMap = new Map();
    chains.forEach((chain) => {
      const branchMap = new Map((Array.isArray(chain?.weaveBranches) ? chain.weaveBranches : []).map((row) => [row.weaveId, row])),
        dyePlan = (chain?.dyeIds || []).map((id) => A.find((row) => row.id === id)).find(Boolean) || null;
      xinlanChainWeaves(chain).forEach((plan) => {
        const orderNo = String(plan?.order || chain?.order || scheme?.order || "").trim(),
          sourceOrder = O.find((row) => row.order === orderNo) || O.find((row) => row.order === chain?.order) || null,
          techCard = sourceOrder?.techCard || {},
          branch = branchMap.get(plan.id) || null,
          fixedByTechCard = Boolean(techCard.isFixedProcess && techCard.fixedLoomCode),
          machineId = String(fixedByTechCard ? techCard.fixedLoomCode : plan.machine || plan.suggestedMachine || "").trim(),
          machineName = machineId ? me(machineId)?.name || machineId : "织机待推荐",
          sourceText = fixedByTechCard || "fixed" === plan.deviceMode ? "固定工艺" : "系统推荐",
          beamSourceText = techCard.isFixedProcess ? "固定工艺" : "系统推荐",
          reedSourceText = techCard.isFixedProcess ? "固定工艺" : "系统推荐",
          beamDemand = xinlanWeaveBeamDemand(plan, chain, Number(branch?.qty ?? plan.qty ?? 0), techCard),
          beamDemandReady = Boolean(beamDemand.ready && Number(beamDemand.qty || 0) > 0),
          // 缺同品种同纱支历史时「按历史倒算轴数」算不出来，但每个织造分支至少要占 1 轴 ——
          // 与闭环层 resourceCandidates 和后端 _check_beam 同口径。这里若算成 0，
          // 下面的 Math.min(beamQty, 候选数) 会把可用量压成 0 轴，报出假阻断。
          beamQty = beamDemandReady
            ? Number(beamDemand.qty)
            : Number(branch?.qty ?? plan.qty ?? 0) > 0
              ? 1
              : 0,
          rawBeamType = String(techCard.beamType || plan.beamType || chain?.beamType || (dyePlan ? ue(dyePlan).type : "") || "织轴规格待工艺卡").trim(),
          beamType = xinlanBeamLedgerType(rawBeamType),
          beamCodes = dyePlan ? ue(dyePlan).codes : [],
          reed = xinlanReedHandoverInfo(plan, chain, scheme || (Array.isArray(source?.chains) ? source : null)),
          reedSpec = String(reed.requiredSpec || "钢筘规格待工艺卡").trim(),
          reedCode = String(reed.assignedCode && reed.assignedCode !== "—" ? reed.assignedCode : reed.recommendedCode || "").trim(),
          // 一行=一口缸时，缸内各批次仍各自上机、各占一轴一筘；同机同规格也不能并成
          // 「×2」一组，否则看不到本缸到底是哪几根轴。按批次拆开（与高保真一致）。
          key = splitByBatch
            ? `${machineId || machineName}|${beamType}|${reedSpec}|${beamSourceText}|${reedSourceText}|${orderNo}|${String(plan.batchNo || xinlanChainBatchNo(chain) || "")}`
            : `${machineId || machineName}|${beamType}|${reedSpec}|${beamSourceText}|${reedSourceText}`,
          batchNo = String(plan.batchNo || xinlanChainBatchNo(chain) || "批次待生成"),
          batchLabel = `${orderNo || chain?.order || "生产订单"}/${batchNo}`,
          planned = xinlanChainPlanned(chain),
          buffer = chain?.buffer != null && chain.buffer !== "" && Number.isFinite(Number(chain.buffer)) ? Number(chain.buffer) : null,
          current = groupMap.get(key) || {
            machineId,
            machineName,
            sourceText,
            beamSourceText,
            reedSourceText,
            isMergedOrder,
            batches: new Set(),
            beamType,
            beamQty: 0,
            beamDemandReady: true,
            beamCodes: new Set(),
            reedSpec,
            // 「钢筘 · 规格」的展示串；匹配与去重键继续用 reedSpec 台账规格串。
            reedSpecText: xinlanReedSpecDisplay(reedSpec),
            reedQty: 0,
            reedCodes: new Set(),
            handovers: new Set(),
            needs: new Set(),
            buffers: [],
            allPlanned: true,
            reedReady: true,
            reedMatched: true,
            hasMissingResource: false,
            taskCount: 0,
            reedChecks: [],
            beamWindowAvailable: 0,
            beamCrossWorkshop: 0,
            beamImmediateEmpty: 0,
            beamFutureRelease: 0,
            beamAvailabilityKnown: false,
            allocatedQty: 0,
            invalidAllocatedCodes: new Set(),
            allocatedCodes: new Set(),
            allocatedSpecs: new Set(),
            previewBeamCodes: new Set(),
            previewBeamCandidates: [],
          };
        current.taskCount += 1;
        const beamAllocation = window.XinlanAPSClosedLoop?.resourceCandidates?.(chain),
          beamBranch = beamAllocation?.branchRows?.find((row) => row.weave?.id === plan.id) || null,
          beamOptions = beamBranch?.beamOptions || [];
        if (beamBranch) {
          current.beamAvailabilityKnown = true;
          // beamOptions 已按状态、轴型、织机兼容和时窗筛选；先显示首个
          // 可预占编号，正式锁定时仍由后端重新校验并写入预占记录。
          // 候选列表展示全部当前可预占织轴；需求数量只决定主选数量，
          // 不能用 slice(0, beamQty) 把其他可用候选隐藏掉。
          beamOptions.forEach((item) => {
            const code = String(item?.beam?.code || "").trim();
            if (code) {
              current.previewBeamCodes.add(code);
              current.previewBeamCandidates.push({
                code,
                spec: item.beam?.type || current.beamType,
                status: item.availability?.immediate ? (item.beam?.status || "空轴") : "预计释放",
                source: "可用织轴候选",
              });
            }
          });
          current.beamWindowAvailable += Math.min(beamQty, beamOptions.length);
          // 仅符合车间归属或通用规则的织轴计入可用量。
          current.beamCrossWorkshop += Math.min(beamQty, beamOptions.filter((row) => row.availability?.crossWorkshop).length);
          current.beamImmediateEmpty += Math.min(beamQty, beamOptions.filter((row) => row.beam?.status === "空轴" && row.availability?.immediate).length);
          current.beamFutureRelease += Math.min(beamQty, beamOptions.filter((row) => !row.availability?.immediate).length);
        }
        current.batches.add(batchLabel);
        current.beamQty += beamQty;
        // 一次锁定可能占多根轴，逐根还原编号，已预占根数与编号列表才对得上。
        const ownsBeamReservation = plan.status === "locked" || plan.backendMachineReservationHeld === true;
        const lockedBeamIds = !ownsBeamReservation ? [] : plan.backendBeamIds?.length
          ? plan.backendBeamIds
          : plan.backendBeamId != null ? [plan.backendBeamId] : [];
        lockedBeamIds.forEach((beamId) => {
          const ledgerRow = beamLedgerById.get(Number(beamId)) || null;
          const usable = beamBranch && beamOptions.some(item => Number(item.beam?.id) === Number(beamId));
          if (usable) current.allocatedQty += 1;
          else if (beamBranch) {
            current.invalidAllocatedCodes.add(ledgerRow?.code || String(beamId));
            current.hasMissingResource = true;
          }
          if (ledgerRow?.code) current.allocatedCodes.add(ledgerRow.code);
          if (ledgerRow?.type) current.allocatedSpecs.add(String(ledgerRow.type));
        });
        current.beamDemandReady = current.beamDemandReady && beamDemandReady;
        current.reedQty += Math.max(1, Number(reed.requiredQty || 1));
        beamCodes.filter(Boolean).forEach((code) => current.beamCodes.add(code));
        if (reedCode && reedCode !== "—") current.reedCodes.add(reedCode);
        current.reedChecks.push(reed);
        if (chain?.handover && !String(chain.handover).startsWith("待")) current.handovers.add(String(chain.handover));
        if (chain?.beamNeedAt && !String(chain.beamNeedAt).startsWith("待")) current.needs.add(String(chain.beamNeedAt));
        if (buffer != null) current.buffers.push(buffer);
        current.handoverPending = current.handoverPending || (planned && buffer == null);
        current.allPlanned = current.allPlanned && planned;
        current.reedReady = current.reedReady && Boolean(reed.ready);
        current.reedMatched = current.reedMatched && Boolean(reed.matched);
        // 缺织轴使用历史只影响"按历史倒算轴数"，按既定口径降级为提示、不算资源缺失
        // （与同文件另一处织轴卡片 state=warn / advisory=true 的处理保持一致）。
        current.hasMissingResource = current.hasMissingResource || beamType.includes("待") || reedSpec.includes("缺少") || reedSpec.includes("待工艺卡") || !reed.ready;
        if (sourceText === "固定工艺") current.sourceText = sourceText;
        groupMap.set(key, current);
      });
    });
    return [...groupMap.values()]
      .map((group) => {
        const batches = [...group.batches],
          handovers = [...group.handovers].sort(),
          needs = [...group.needs].sort(),
          minBuffer = group.buffers.length ? Math.min(...group.buffers) : null,
          late = minBuffer != null && minBuffer < 0,
          beamKnown = Boolean(group.beamAvailabilityKnown),
          allocatedQty = Number(group.allocatedQty || 0),
          allocatedCodes = [...group.allocatedCodes],
          // 已确认排产的织轴是库里的锁定事实：可用量至少要算上实际占用，
          // 否则确认完的链路反而会显示「可用0轴 · 缺1轴」。
          beamShortage = beamKnown ? Math.max(0, Number(group.beamQty || 0) - Math.max(Number(group.beamWindowAvailable || 0), allocatedQty)) : 0,
          className = group.hasMissingResource || late || beamShortage ? "bad" : group.allPlanned && group.reedReady && !group.handoverPending ? "ok" : "warn",
          statusText = group.invalidAllocatedCodes?.size
            ? "已预占织轴释放待核实"
            : group.hasMissingResource
            ? group.reedSpec.includes("缺少") || group.reedSpec.includes("待工艺卡")
              ? "工艺资源待补充"
              : "资源暂不可用"
            : late
              ? `交接晚到${Math.abs(minBuffer)}小时`
              : group.handoverPending
                ? "交接时窗待确认"
              : group.allPlanned
                ? group.reedMatched
                  ? "可按时交接"
                  : "候选已齐，待预占"
                : "待正式排产计算交接",
          handoverText = group.allPlanned
            ? handovers.length
              ? `${handovers.length > 1 ? "最早" : "交接"} ${xinlanCompactResourceDate(handovers[0])}${handovers.length > 1 ? ` · ${handovers.length}个时窗` : ""}`
              : needs.length
                ? `最晚到位 ${xinlanCompactResourceDate(needs[0])}`
                : "交接时窗待计算"
            : "交接时窗待正式排产",
          batchText = batches.length <= 2 ? batches.join("、") : `${batches.slice(0, 2).join("、")}等${batches.length}批`,
          rawBeamCodes = [...new Set([
            ...(group.previewBeamCodes || []),
            ...group.beamCodes,
          ])],
          beamCandidates = group.beamAvailabilityKnown
            ? [...new Map((group.previewBeamCandidates || []).map((row) => [row.code, row])).values()]
            : xinlanBeamCandidateRows(group.beamType, rawBeamCodes, 50, group.machineId, me(group.machineId)?.workshop || ""),
          reedSeed = group.reedChecks.find((row) => row?.assignedCode || row?.recommendedCode || row?.candidates?.length) || group.reedChecks[0] || null,
          reedCandidates = xinlanReedCandidateRows(reedSeed, group.reedSpec, group.machineId, 3),
          beamSummary = xinlanResourceCandidateSummary(beamCandidates, rawBeamCodes[0], group.beamType),
          reedSummary = xinlanResourceCandidateSummary(reedCandidates, [...group.reedCodes][0], group.reedSpec),
          // 编号优先显示正式排产锁定的织轴；未排产时才回落到台账候选/历史倒算口径。
          beamCodeText = allocatedCodes.length
            ? allocatedCodes.join("、")
            : beamCandidates?.[0]?.code
              || (!group.beamDemandReady
                ? (rawBeamCodes.length ? rawBeamCodes.join("、") : "")
                : (group.isMergedOrder && rawBeamCodes.length ? rawBeamCodes.join("、") : "")),
          reedCodeText = group.reedSpec,
          reedAvailableValues = group.reedChecks.map((row) => Number(row?.available ?? 0)).filter(Number.isFinite),
          reedWindowAvailable = reedAvailableValues.length ? Math.min(...reedAvailableValues) : 0,
          reedShortage = group.reedChecks.reduce((max, row) => Math.max(max, Number(row?.shortage || 0)), 0),
          reedWindow = group.reedChecks.find((row) => row?.usageWindow?.known)?.usageWindow || null;
        return { ...group, batches, batchText, handoverText, statusText, className, late, lateHours: late ? Math.abs(minBuffer) : 0, minBuffer, beamCodeText, rawBeamCodes, allocatedCodes, allocatedQty, allocatedSpec: [...group.allocatedSpecs][0] || "", beamShortage, reedCodeText, reedWindowAvailable, reedShortage, reedWindow, beamCandidates, reedCandidates, beamPrimary: beamSummary.primary, beamBackups: beamSummary.backups, beamCandidateCount: beamSummary.count, reedPrimary: reedSummary.primary, reedBackups: reedSummary.backups, reedCandidateCount: reedSummary.count };
      })
      .sort((left, right) => String(left.machineName).localeCompare(String(right.machineName), "zh-CN") || String(left.beamType).localeCompare(String(right.beamType), "zh-CN"));
  }
  function xinlanSingleResourceSectionHtml(kind, group, compact = false) {
    const isBeam = kind === "beam",
      label = isBeam ? "织轴" : "钢筘",
      sourceText = isBeam ? group.beamSourceText : group.reedSourceText,
      sourceClass = sourceText === "固定工艺" ? "fixed" : "recommended",
      sourceLabel = sourceText === "系统推荐" ? "推荐" : sourceText;
    if (!isBeam) {
      const shortage = Number(group.reedShortage || 0),
        windowText = group.reedWindow?.known ? `${xinlanCompactResourceDate(group.reedWindow.startText)}～${xinlanCompactResourceDate(group.reedWindow.releaseText)}` : "时窗待正式排产";
      return `<div class="single-resource-section reed"><div class="single-resource-head"><b>${label}</b><i class="resource-source-tag ${sourceClass}">${F(sourceLabel)}</i></div><div class="single-resource-primary"><em>规格</em><span class="resource-spec-text">${F(group.reedSpecText || group.reedSpec || "规格待维护")}</span><strong>需求 ${Number(group.reedQty || 1)}把</strong></div><div class="single-resource-backup"><em>时窗</em><span title="${F(windowText)}">可用 ${Number(group.reedWindowAvailable || 0)}把${shortage ? ` · 缺${shortage}把` : ""}</span></div></div>`;
    }
    const primary = group.beamPrimary,
      backups = group.beamBackups,
      count = group.beamCandidateCount,
      qty = Number(group.beamQty || 0),
      allocatedQty = Number(group.allocatedQty || 0),
      allocatedCodes = Array.isArray(group.allocatedCodes) ? group.allocatedCodes : [],
      rawBeamCodes = Array.isArray(group.rawBeamCodes) ? group.rawBeamCodes : [],
      // 编号：正式排产的锁定编号 > 台账候选 > 染色产出编号（未排产）> 缺历史提示。
      codeText = allocatedCodes.length
        ? allocatedCodes.join("、")
        : group.beamCandidates?.[0]?.code
          || (group.beamDemandReady
            ? ""
            : (rawBeamCodes.length ? rawBeamCodes.join("、") : "")),
      crossWorkshopText = Number(group.beamCrossWorkshop || 0) ? `（含跨分厂${Number(group.beamCrossWorkshop)}轴）` : "",
      windowText = allocatedQty
        ? `已预占${allocatedQty}轴 · 空轴${Number(group.beamImmediateEmpty || 0)} · 预计释放${Number(group.beamFutureRelease || 0)}`
        : group.beamDemandReady
          ? `可用${Number(group.beamWindowAvailable || 0)}轴${crossWorkshopText} · 空轴${Number(group.beamImmediateEmpty || 0)} · 预计释放${Number(group.beamFutureRelease || 0)}${Number(group.beamShortage || 0) ? ` · 缺${Number(group.beamShortage)}轴` : ""}`
          : "需求待有效历史或台账均值依据",
      // The first ledger reference is not an allocation. Include it here as well:
      // otherwise a one-row pool disappears when the assigned number is pending.
      referenceRows = (Array.isArray(group.beamCandidates) ? group.beamCandidates : []).slice(0, 3),
      backupText = referenceRows.length
        ? referenceRows.map((row) => `${row.code}（${row.status || "状态待核实"}）`).join("、")
        : "无匹配台账参考";
    return `<div class="single-resource-section beam"><div class="single-resource-head"><b>${label}</b><i class="resource-source-tag ${sourceClass}">${F(sourceLabel)}</i></div><div class="single-resource-primary"><em>编号</em><span class="resource-code-text" title="${F(codeText)}">${F(codeText)}</span><span class="resource-spec-text">${F(group.allocatedSpec || primary?.spec || group.beamType)}</span><strong>需求${qty}轴</strong></div><div class="single-resource-backup"><em>时窗</em><span>${F(windowText)}</span></div>${sourceText === "系统推荐" && !allocatedQty ? `<div class="single-resource-backup"><em>参考</em><span title="${F(backupText)}">${F(backupText)}</span></div>` : ""}</div>`;
  }

  function xinlanOverviewResourceGroupsHtml(groups, limit = 3) {
    const rows = Array.isArray(groups) ? groups : [],
      displaySource = (value) => value === "系统推荐" ? "推荐" : value;
    if (!rows.length) return { html: '<div class="weaving-resource-empty">织造任务待生成，工艺资源待匹配</div>', detailHtml: "" };
    if (rows.length === 1 && !rows[0].isMergedOrder) {
      const group = rows[0];
      return {
        html: `<div class="single-resource-card ${group.className}" title="${F(`${group.batchText}｜织轴 ${group.beamCodeText} ${group.allocatedSpec || group.beamPrimary?.spec || group.beamType}｜钢筘 ${group.reedSpecText || group.reedSpec} 需求${group.reedQty}把 / 时窗可用${group.reedWindowAvailable}把｜${group.handoverText}｜${group.statusText}`)}">${xinlanSingleResourceSectionHtml("beam", group, true)}${xinlanSingleResourceSectionHtml("reed", group, true)}<div class="single-resource-handover ${group.className}"><span>${F(group.handoverText)}</span><b>${F(group.statusText)}</b></div></div>`,
        detailHtml: "",
      };
    }
    const compactRow = (group, tail = "") => `<div class="weaving-resource-compact-row ${group.className}" title="${F(`${group.batchText}｜织轴 ${group.beamCodeText} ${group.beamType} ×${group.batches.length}｜${displaySource(group.beamSourceText)}｜钢筘 ${group.reedSpecText || group.reedSpec} · ${group.batches.length}项任务｜${displaySource(group.reedSourceText)}｜${group.handoverText}｜${group.statusText}`)}"><div class="weaving-resource-item"><b>织轴</b><span class="resource-code-text">${F(group.beamCodeText)}</span><span class="resource-spec-text">${F(group.beamType)}</span><em>×${group.batches.length}</em><i class="resource-source-tag ${group.beamSourceText === "固定工艺" ? "fixed" : "recommended"}">${F(displaySource(group.beamSourceText))}</i></div><div class="weaving-resource-item"><b>钢筘</b><span class="resource-spec-text">${F(group.reedSpecText || group.reedSpec)}</span><em>需求${Number(group.reedQty || group.batches.length)}把 · 可用${Number(group.reedWindowAvailable || 0)}把${Number(group.reedShortage || 0) ? ` · 缺${Number(group.reedShortage)}把` : ""}</em><i class="resource-source-tag ${group.reedSourceText === "固定工艺" ? "fixed" : "recommended"}">${F(displaySource(group.reedSourceText))}</i></div><small class="${group.className}">${F(group.handoverText)} · ${F(group.statusText)}</small>${tail}</div>`;
    const visible = rows.slice(0, limit), rest = rows.slice(limit);
    return {
      html: `<div class="weaving-resource-compact-list">${visible.map((group, index) => compactRow(group, rest.length && index === visible.length - 1 ? `<i>另${rest.length}组</i>` : "")).join("")}</div>`,
      // 折叠时只列前 limit 组，其余组随展开一起看，避免卡片在行内被撑爆或悄悄截断。
      detailHtml: rest.length ? `<div class="weaving-resource-compact-list overview-resource-rest-list">${rest.map((group) => compactRow(group)).join("")}</div>` : "",
    };
  }
  function xinlanConclusionResourceGroupsHtml(groups) {
    const rows = Array.isArray(groups) ? groups : [],
      displaySource = (value) => value === "系统推荐" ? "推荐" : value;
    if (!rows.length) return '<div class="scheme-resource-empty"><b>织造任务尚未生成</b><span>织轴型号、钢筘规格数量与目标使用时窗将在正式排产时按工艺卡和资源台账计算。</span></div>';
    const candidateMetric = (label, items, primaryCode) => {
      const source = Array.isArray(items) ? items : [],
        candidates = source.filter((row) => row?.code);
      if (!candidates.length) {
        return `<div class="scheme-resource-metric candidate-count-metric empty"><i>${F(label)}</i><b>共0${label.includes("织轴") ? "根" : label.includes("设备") ? "台" : "项"}</b></div>`;
      }
      const totalCount = Math.max(candidates.length, Number(items?.totalCount || candidates.length)),
        tooltipRows = candidates.map((row) => `${row.code} · ${row.spec || "规格待维护"}（${row.status || "可用候选"}${row.code === primaryCode ? " · 当前主选" : ""}）`),
        tip = `<span class="candidate-inline-tip" tabindex="0" aria-label="${F(label)}完整列表"><span class="candidate-inline-mark" aria-hidden="true">!</span><span class="candidate-inline-panel">${tooltipRows.map((row, rowIndex) => `<em><i>${rowIndex + 1}</i>${F(row)}</em>`).join("")}</span></span>`;
      const unit = label.includes("织轴") ? "根" : label.includes("钢筘") ? "把" : "台";
      return `<div class="scheme-resource-metric candidate-count-metric"><i>${F(label)}</i><b>${candidates.length < totalCount ? `前${candidates.length} / ` : ""}共${totalCount}${unit}${tip}</b></div>`;
    };
    const tabLabel = (group, index) => {
      const batches = [...new Set((Array.isArray(group?.batches) ? group.batches : [])
        .map((value) => {
          const text = String(value || "").trim();
          if (!text) return "";
          const parts = text.split("/").filter(Boolean);
          return parts[parts.length - 1] || text;
        })
        .filter(Boolean))];
      if (!batches.length) return `批次${index + 1}`;
      return batches.length <= 2 ? batches.join("、") : `${batches.slice(0, 2).join("、")}等${batches.length}批`;
    };
    const renderGroup = (group, index, tabbed = false) => {
      const needValues = group.needs instanceof Set ? [...group.needs].sort() : Array.isArray(group.needs) ? [...group.needs].sort() : [],
        handoverValues = group.handovers instanceof Set ? [...group.handovers].sort() : Array.isArray(group.handovers) ? [...group.handovers].sort() : [],
        buffers = Array.isArray(group.buffers) ? group.buffers.filter((value) => Number.isFinite(Number(value))).map(Number) : [],
        minBuffer = buffers.length ? Math.min(...buffers) : null,
        needText = needValues.length ? needValues[0] : "待正式排产倒算",
        handoverText = handoverValues.length ? handoverValues[0] : "待染色排产后计算",
        bufferText = minBuffer == null ? "待计算" : minBuffer < 0 ? `晚到 ${Math.abs(minBuffer)} 小时` : `缓冲 ${minBuffer} 小时`,
      beamPrimaryCode = group.allocatedCodes?.length
        ? group.allocatedCodes.join("、")
        : group.beamCandidates?.[0]?.code || "",
        beamAllocatedQty = Number(group.allocatedQty || 0),
        // 正式排产的织轴在库里已是锁定事实，这里显示实际预占，不再报「时窗可用0轴」。
        beamWindowMetric = beamAllocatedQty
          ? `<div class="scheme-resource-metric"><i>织轴预占</i><b class="ok">已预占${beamAllocatedQty}轴</b></div>`
          : `<div class="scheme-resource-metric"><i>目标时窗可用</i><b class="${Number(group.beamShortage || 0) ? "bad" : "ok"}">${Number(group.beamWindowAvailable || 0)}轴${Number(group.beamShortage || 0) ? ` · 缺${Number(group.beamShortage)}轴` : ""}</b></div>`,
        // 只有一组、且这组只覆盖一个批次时才算「单组」；同缸两批同机同规格会并成一组，
        // 此时必须露出「覆盖生产订单 / 批次」行，否则「需求 2 轴」会被读成「本行要 2 轴」。
        singleGroup = rows.length === 1 && (group.batches?.length || 0) < 2,
        mergedFlat = Boolean(group.isMergedOrder),
        groupHead = singleGroup || mergedFlat || tabbed ? "" : `<div class="scheme-resource-group-head"><div><b>资源组 ${index + 1}</b><span>${F(group.batchText || "生产批次待关联")}</span></div><em class="${group.className}">${F(group.statusText)}</em></div>`,
        multiOnly = singleGroup ? "" : `<div class="scheme-resource-metric wide"><i>覆盖生产订单 / 批次</i><b>${F(group.batchText || "待关联")}</b></div>`,
        resultMetric = singleGroup ? "" : `<div class="scheme-resource-metric"><i>资源交接结论</i><b class="${group.className}">${F(group.statusText)}</b></div>`;
      return `<section class="scheme-resource-group-card ${group.className} ${singleGroup ? "single-group" : ""} ${mergedFlat ? "merged-order-flat" : ""} ${tabbed ? "tabbed-group" : ""}">${groupHead}<div class="scheme-resource-two-column">${multiOnly}<div class="scheme-resource-section-title wide"><b>织轴</b><i class="resource-source-tag ${group.beamSourceText === "固定工艺" ? "fixed" : "recommended"}">${F(displaySource(group.beamSourceText))}</i></div><div class="scheme-resource-metric"><i>当前主选编号</i><b>${F(beamPrimaryCode)}</b></div><div class="scheme-resource-metric"><i>轴型 / 需求</i><b>${F(group.allocatedSpec || group.beamPrimary?.spec || group.beamType || "轴型待维护")} · ${Number(group.beamQty || 0)}轴</b></div>${beamWindowMetric}<div class="scheme-resource-metric"><i>空轴 / 预计释放</i><b>${Number(group.beamImmediateEmpty || 0)}轴 / ${Number(group.beamFutureRelease || 0)}轴</b></div>${candidateMetric("织轴候选", group.beamCandidates, beamPrimaryCode)}<div class="scheme-resource-section-title wide reed"><b>钢筘</b><i class="resource-source-tag ${group.reedSourceText === "固定工艺" ? "fixed" : "recommended"}">${F(displaySource(group.reedSourceText))}</i></div><div class="scheme-resource-metric"><i>钢筘规格</i><b>${F(group.reedSpec || "规格待维护")}</b></div><div class="scheme-resource-metric"><i>需求 / 时窗可用</i><b class="${Number(group.reedShortage || 0) ? "bad" : "ok"}">${Number(group.reedQty || 1)}把 / ${Number(group.reedWindowAvailable || 0)}把${Number(group.reedShortage || 0) ? ` · 缺${Number(group.reedShortage)}把` : ""}</b></div><div class="scheme-resource-metric wide"><i>钢筘占用时窗</i><b>${group.reedWindow?.known ? F(`${group.reedWindow.startText} ～ ${group.reedWindow.releaseText}`) : "待正式排产计算"}</b></div><div class="scheme-resource-section-title wide handover"><b>资源交接</b></div><div class="scheme-resource-metric"><i>织轴最晚到位</i><b>${F(needText)}</b></div><div class="scheme-resource-metric"><i>计划交接时间</i><b>${F(handoverText)}</b></div><div class="scheme-resource-metric"><i>交接缓冲</i><b class="${group.className}">${F(bufferText)}</b></div>${resultMetric ? resultMetric.replace('class="scheme-resource-metric"','class="scheme-resource-metric wide"') : ''}</div></section>`;
    };
    if (rows.length === 1) return renderGroup(rows[0], 0, false);
    const tabs = rows.map((group, index) => `<button class="scheme-resource-tab ${index === 0 ? "active" : ""} ${group.className}" type="button" role="tab" aria-selected="${index === 0 ? "true" : "false"}" data-scheme-resource-tab="${index}" title="${F(group.batchText || tabLabel(group, index))}">${F(tabLabel(group, index))}</button>`).join("");
    const panes = rows.map((group, index) => `<div class="scheme-resource-tab-pane ${index === 0 ? "active" : ""}" role="tabpanel" data-scheme-resource-tab-pane="${index}">${renderGroup(group, index, true)}</div>`).join("");
    return `<div class="scheme-resource-tab-shell"><div class="scheme-resource-tabs" role="tablist" aria-label="按批次查看织造资源组">${tabs}</div><div class="scheme-resource-tab-panes">${panes}</div></div>`;
  }

  // 方案缓存里的 linkedScheduled 是正式排产当时的快照；任务被单独解锁后服务器
  // 事实已是 UNLOCKED，但缓存标记不会自己回撤。以任务 lock_state 为准，任何一条
  // 未开工任务被解锁，整条链路就不再算“已排产”。
  function xinlanChainLockedOnServer(chain) {
    return !Ct(chain).some((plan) =>
      String(plan?.backendLockState || "").toUpperCase() === "UNLOCKED"
      && ["scheduled", "unscheduled"].includes(String(plan?.status || "")),
    );
  }
  function xinlanChainPlanned(chain) {
    return Boolean(chain && ((chain.linkedScheduled && xinlanChainLockedOnServer(chain)) || "locked" === gt(chain)));
  }
  function xinlanChainLifecycleText(chain) {
    const tasks = Ct(chain),
      allCompleted = tasks.length > 0 && tasks.every((plan) => plan?.status === "completed"),
      anyRunning = tasks.some((plan) => plan?.status === "running");
    if (allCompleted)
      return { title: "已完成", detail: "当前批次全部生产任务已完成，资源占用已进入完工记录" };
    if (anyRunning)
      return { title: "生产中", detail: "MES已返回开工或报工记录，当前批次正在生产执行" };
    const state = xinlanChainLifecycleState(chain);
    if (state === "pending") {
      if (chain?.formalScheduleException)
        return { title: "不可排产", detail: chain.formalScheduleException.reason || "存在正式排产阻断" };
      if (chain?.linkedScheduleException)
        return { title: "不可排产", detail: chain.linkedScheduleException.reason || "排产计算失败，处理后重新正式排产" };
      return { title: "待排产", detail: "方案链路已建立，等待检查正式排产条件" };
    }
    // 链路一旦有下发状态（SENT/RECEIVED/...），就不能再显示「下一步下发MES」。
    const chainDispatchStatus = chain?.dispatchStatus || window.XinlanP1Execution?.dispatchStatusFor?.(chain?.batchNo) || "";
    if (chainDispatchStatus) {
      const title = ({
        WAITING_DISPATCH: "已排产",
        SENDING: "MES下发中",
        SENT: "已下发ERP（待回执）",
        PARTIAL: "MES部分失败",
        RECEIVED: "已下发MES",
        FAILED: "MES下发失败",
        RECALLED: "MES已撤回",
      })[chainDispatchStatus] || "MES下发";
      const detail = ({
        WAITING_DISPATCH: "资源已锁定，当前计划待下发MES",
        SENDING: "MES任务正在发送并等待回执",
        SENT: "派工已写入ERP排产表，等待MES回执",
        PARTIAL: "部分MES任务接收失败，可重试失败项",
        RECEIVED: "MES已接收当前批次生产任务，等待开工",
        FAILED: "MES任务下发失败，等待重新下发",
        RECALLED: "MES任务已撤回，需重新确认后下发",
      })[chainDispatchStatus] || "已进入MES下发与回执阶段";
      return { title, detail };
    }
    if (state === "formal")
      return { title: "已排产", detail: "最终时窗已复核，机台与织轴已锁定、钢筘时窗可用，原纱最迟到仓约束已建立；下一步下发MES" };
    const dispatchStatus = apsPublishedVersion?.dispatchStatus || apsCurrentVersion?.dispatchStatus || "WAITING_DISPATCH";
    const title = ({
      WAITING_DISPATCH: "已排产",
      SENDING: "MES下发中",
      SENT: "已下发ERP（待回执）",
      PARTIAL: "MES部分失败",
      RECEIVED: "已下发MES",
      FAILED: "MES下发失败",
      RECALLED: "MES已撤回",
    })[dispatchStatus] || "MES下发";
    const detail = ({
      WAITING_DISPATCH: "资源已锁定，当前计划待下发MES",
      SENDING: "MES任务正在发送并等待回执",
      SENT: "派工已写入ERP排产表，等待MES回执",
      PARTIAL: "部分MES任务接收失败，可重试失败项",
      RECEIVED: "MES已接收当前批次生产任务，等待开工",
      FAILED: "MES任务下发失败，等待重新下发",
      RECALLED: "MES任务已撤回，需重新确认后下发",
    })[dispatchStatus] || "已进入MES下发与回执阶段";
    return { title, detail };
  }
  function ta(e) {
    const t = e.chains.filter((chain) => xinlanChainPlanned(chain)).length;
    return {
      done: t,
      total: e.chains.length,
      all: t === e.chains.length && t > 0,
      partial: t > 0 && t < e.chains.length,
    };
  }
  function xinlanSchemeStep(e) {
    const conclusion = xinlanSchemeFormalConclusion(e, xinlanSchemeFormalReadinessCheck(e));
    return {
      no: conclusion.stepNo || 1,
      label: conclusion.stepLabel || conclusion.text || "链路已生成",
    };
  }
  function aa(e) {
    return xinlanSchemeFormalConclusion(e, xinlanSchemeFormalReadinessCheck(e));
  }
  // V3.2.91：任务时窗筛选升级为日期时间范围，按分钟判断任务时窗交集。
  function xinlanTaskWindowDateTime(value, side = "start") {
    const text = String(value || "").trim().replace("T", " ").replaceAll("/", "-");
    if (!text) return "";
    const dateOnly = text.match(/^(\d{4}-\d{2}-\d{2})$/);
    if (dateOnly) return `${dateOnly[1]} ${side === "end" ? "23:59" : "00:00"}`;
    const match = text.match(/^(\d{4}-\d{2}-\d{2})(?:\s+(\d{1,2}):(\d{1,2}))?/);
    if (!match) return "";
    const pad = (value) => String(value).padStart(2, "0");
    return `${match[1]} ${match[2] == null ? (side === "end" ? "23" : "00") : pad(match[2])}:${match[3] == null ? (side === "end" ? "59" : "00") : pad(match[3])}`;
  }
  function xinlanTaskWindowOverlap(plan, start, end) {
    if (!start && !end) return true;
    if (!plan?.start) return false;
    const planStart = xinlanTaskWindowDateTime(plan.start, "start"),
      planEnd = xinlanTaskWindowDateTime(K(plan), "end") || planStart,
      filterStart = xinlanTaskWindowDateTime(start, "start"),
      filterEnd = xinlanTaskWindowDateTime(end, "end");
    if (!planStart) return false;
    return (!filterEnd || planStart <= filterEnd) && (!filterStart || planEnd >= filterStart);
  }
  function xinlanDyePlanMatchesLine(plan, selectedLines = []) {
    if (!selectedLines.length) return true;
    const machineId = String(plan?.machine || "");
    if (machineId && selectedLines.includes(machineId)) return true;
    if (!selectedLines.includes("OUTSOURCE_DYE")) return false;
    const machineName = me(machineId)?.name || "";
    const sourceText = [machineId, machineName, plan?.workshop, plan?.process, plan?.notes, plan?.source, plan?.supplier]
      .filter(Boolean)
      .join(" ");
    return /外协|委外/.test(sourceText);
  }
  function xinlanSchemeTaskWindowMatched(scheme, kind, start, end, selectedDyeLines = []) {
    if (kind !== "dye" && !start && !end) return true;
    if (kind === "dye" && !start && !end && !selectedDyeLines.length) return true;
    const plans = (scheme?.chains || []).flatMap((chain) =>
      kind === "dye"
        ? (chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean)
        : xinlanChainWeaves(chain),
    );
    return plans.some((plan) =>
      (kind !== "dye" || xinlanDyePlanMatchesLine(plan, selectedDyeLines)) &&
      xinlanTaskWindowOverlap(plan, start, end),
    );
  }
  function xinlanSyncTaskWindowFilterUI() {
    let activeCount = 0;
    const compactTime = (value, side = "start") => {
      const normalized = xinlanTaskWindowDateTime(value, side);
      if (!normalized) return "";
      const match = normalized.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}:\d{2})$/);
      return match ? `${match[2]}/${match[3]} ${match[4]}` : normalized;
    };
    ["dye", "weave"].forEach((kind) => {
      const prefix = kind === "dye" ? "linkageDyeWindow" : "linkageWeaveWindow",
        start = e(`${prefix}Start`)?.value || "",
        end = e(`${prefix}End`)?.value || "",
        dyeLineIds = kind === "dye" ? String(e("linkageDyeLines")?.value || "").split(",").map((value) => value.trim()).filter(Boolean) : [],
        dyeLineLabels = kind === "dye" ? dyeLineIds.map((id) => document.querySelector(`[data-dye-line-option="${id}"]`)?.dataset.dyeLineLabel || id) : [],
        lineText = dyeLineLabels.length ? (dyeLineLabels.length <= 2 ? dyeLineLabels.join("、") : `${dyeLineLabels.slice(0, 2).join("、")} 等${dyeLineLabels.length}条`) : "",
        active = Boolean(start || end || dyeLineIds.length),
        head = document.querySelector(`[data-task-window-filter-head="${kind}"]`),
        toggle = document.querySelector(`[data-task-window-toggle="${kind}"]`),
        tag = e(kind === "dye" ? "linkageDyeWindowTag" : "linkageWeaveWindowTag"),
        tagText = e(kind === "dye" ? "linkageDyeWindowTagText" : "linkageWeaveWindowTagText"),
        label = kind === "dye" ? "染色任务" : "织造任务",
        rangeText = start && end ? `${start} 至 ${end}` : start ? `自 ${start}` : end ? `至 ${end}` : "",
        compactRange = start && end
          ? `${compactTime(start, "start")} — ${compactTime(end, "end")}`
          : start
            ? `自 ${compactTime(start, "start")}`
            : end
              ? `至 ${compactTime(end, "end")}`
              : "",
        filterText = [lineText, compactRange].filter(Boolean).join(" · "),
        fullFilterText = [dyeLineLabels.length ? `染色线：${dyeLineLabels.join("、")}` : "", rangeText].filter(Boolean).join("；");
      head?.classList.toggle("active", active);
      toggle?.classList.toggle("active", active);
      if (toggle) toggle.title = active ? `${label}筛选：${fullFilterText || rangeText}` : `按${label}计划时窗筛选`;
      if (tag) {
        tag.hidden = !active;
        tag.style.display = active ? "inline-flex" : "none";
        tag.title = active ? `清除${label}筛选：${fullFilterText || rangeText}` : "";
      }
      if (tagText) tagText.textContent = active ? filterText : "";
      if (active) activeCount += 1;
    });
    const tags = e("linkageTaskWindowTags");
    if (tags) {
      tags.hidden = activeCount === 0;
      tags.style.display = activeCount > 0 ? "flex" : "none";
    }
  }
  function xinlanOverviewRelatedOrders(scheme) {
    const orderNos = new Set([
      scheme?.order,
      ...(scheme?.chains || []).map((chain) => chain.order),
      ...(scheme?.chains || []).flatMap((chain) => (Array.isArray(chain.mergeMembers) ? chain.mergeMembers : []).map((row) => row.order)),
    ].filter(Boolean));
    return O.filter((row) => orderNos.has(row.order));
  }
  function xinlanOverviewContractNo(order) {
    if (!order) return "";
    if (order.contractNo || order.contractCode || order.contract) return String(order.contractNo || order.contractCode || order.contract);
    const sales = String(order.sales || "").trim();
    return sales ? sales.replace(/^SO/i, "HT") : "";
  }
  function xinlanOverviewSchemePlans(scheme) {
    const rows = (scheme?.chains || []).flatMap((chain) => [
      ...(chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
      ...xinlanChainWeaves(chain),
    ]);
    return [...new Map(rows.map((plan) => [plan.id, plan])).values()];
  }
  function xinlanSchemeProductionStatus(scheme) {
    const chains = Array.isArray(scheme?.chains) ? scheme.chains : [],
      tasks = chains.flatMap((chain) => Ct(chain)).filter(Boolean),
      allCompleted = tasks.length > 0 && tasks.every((plan) => plan?.status === "completed"),
      anyRunning = tasks.some((plan) => plan?.status === "running");
    // 正式排产失败是本轮真实执行结论，必须优先于任务生命周期和旧的
    // completed/running 状态；否则 toast 会显示失败，但总览仍显示已排产。
    if (chains.some((chain) => chain?.formalScheduleException)) return "blocked";
    if (allCompleted) return "completed";
    if (anyRunning) return "running";
    const allFormal = chains.length > 0 && chains.every((chain) => {
      const state = xinlanChainLifecycleState(chain);
      return ["formal", "mes"].includes(state) || xinlanChainPlanned(chain);
    });
    if (allFormal) return "formal";
    const yarn = zt(scheme);
    // “领纱中”只由后台/WMS回传的实际领纱执行状态驱动；库存缺料本身不再等同于领纱中。
    if (yarn.displayStatus === "领纱中") return "yarn";
    const warp = xinlanOverviewDyeCard(scheme, yarn).warp;
    if (warp?.realtime && warp.status === "整经中") return "warping";
    // 其他硬阻断不归入“待排产”，仍可在“全部”或对应风险筛选中查看。
    const precheck = xinlanSchemeFormalReadinessCheck(scheme);
    if (precheck?.blockers?.length) return "blocked";
    return "pending";
  }
  // 未排阶段筛选与生产状态分开计算：阶段表示当前链路需要处理的前置环节，
  // 生产状态仍表示未排/已排以及正式排产阻断。这样“缺料”可以进入“领纱”
  // 筛选，但卡片仍显示“缺料”，不会被伪造成实际“领纱中”。
  function xinlanSchemePendingStage(scheme) {
    const productionStatus = xinlanSchemeProductionStatus(scheme);
    if (!["pending", "blocked", "yarn", "warping"].includes(productionStatus)) return "";
    const yarn = zt(scheme),
      yarnStatus = String(yarn?.displayStatus || yarn?.status || ""),
      dye = xinlanOverviewDyeCard(scheme, yarn),
      warpStatus = String(dye?.warp?.status || "");
    if (/领纱中|待领纱|备纱中|待备纱|缺料|采购延期|供应待落实|物料/.test(yarnStatus)) return "yarn";
    if (/领纱完成|备纱完成/.test(yarnStatus) || /整经|待整经/.test(warpStatus)) return "warping";
    // 已齐套但尚未形成整经执行反馈的未排链路，仍归入整经阶段，
    // 与高保真页面“领纱完成后进入整经”的显示口径一致。
    return "warping";
  }
  function xinlanRiskTypeFromCheck(item) {
    const key = String(item?.key || ""), label = String(item?.label || ""), text = `${key} ${label}`;
    if (key === "due" || /交期/.test(text)) return "due";
    if (key === "yarn" || /原纱|物料/.test(text)) return "material";
    if (/染色资源|片染|束染|浆染/.test(text)) return "dye";
    if (/织造资源|织机/.test(text)) return "weave";
    if (["beam", "reed"].includes(key) || /织轴|织轴|钢筘|工装/.test(text)) return "tooling";
    return "";
  }
  function xinlanRiskTypeFromText(text) {
    const value = String(text || "");
    if (/交期|延期|逾期|晚到/.test(value)) return "due";
    if (/原纱|纱线|物料|库存|到货|领纱|备纱/.test(value)) return "material";
    if (/染色|片染|束染|浆染/.test(value)) return "dye";
    if (/织造|织机/.test(value)) return "weave";
    if (/织轴|织轴|钢筘|工装/.test(value)) return "tooling";
    return "";
  }
  function xinlanSchemeRiskProfile(scheme) {
    const types = new Set(), levels = new Set(), chains = Array.isArray(scheme?.chains) ? scheme.chains : [],
      tasks = chains.flatMap((chain) => Ct(chain)).filter(Boolean),
      allCompleted = tasks.length > 0 && tasks.every((plan) => plan?.status === "completed"),
      anyRunning = tasks.some((plan) => plan?.status === "running");
    const mark = (type, level = "yellow") => {
      if (type) types.add(type);
      levels.add(level);
    };
    if (!allCompleted && !anyRunning) {
      chains.forEach((chain) => {
        const check = xinlanChainPreScheduleCheck(chain);
        (check?.checks || []).forEach((item) => {
          if (!item || item.state === "ok") return;
          // advisory 是"不阻断"的过程提示（如织轴历史数据待导入），与后端口径一致，
          // 只做展示，不计入风险数量与风险筛选。
          if (item.advisory) return;
          const type = xinlanRiskTypeFromCheck(item);
          if (type) mark(type, item.state === "bad" ? "red" : "yellow");
        });
      });
    }
    chains.forEach((chain) => {
      const yarn = St(chain);
      if (yarn?.known) {
        if (yarn.purchaseDelayRisk || Number(yarn.supplyShortage || 0) > 0) mark("material", "red");
        else if (yarn.purchaseBufferRisk) mark("material", "yellow");
      }
      const exceptionText = [chain?.linkedScheduleException?.reason, chain?.formalScheduleException?.reason].filter(Boolean).join(" ");
      if (exceptionText) mark(xinlanRiskTypeFromText(exceptionText) || "due", "red");
      if (["FAILED", "PARTIAL"].includes(chain?.dispatchStatus)) mark("due", "red");
    });
    tasks.forEach((plan) => {
      if (!plan?.risk && !plan?.conflict) return;
      const type = xinlanRiskTypeFromText([plan?.process, plan?.workshop, plan?.notes, plan?.riskReason].filter(Boolean).join(" ")) || "due";
      mark(type, plan?.conflict ? "red" : "yellow");
    });
    // 红色存在时仍保留黄色，便于“黄色预警”筛选找到同时存在黄/红风险的方案。
    return { hasRisk: levels.size > 0, types: [...types], levels: [...levels], highest: levels.has("red") ? "red" : levels.has("yellow") ? "yellow" : "" };
  }
  function xinlanOverviewFilteredSchemes(schemes = Gt(), options = {}) {
    const keyword = (e("linkageSearch")?.value || "").trim().toLowerCase(),
      orderFilter = (e("linkageOrderFilter")?.value || "").trim().toLowerCase(),
      contractFilter = (e("linkageContractFilter")?.value || "").trim().toLowerCase(),
      productCodeFilter = (e("linkageProductCodeFilter")?.value || "").trim().toLowerCase(),
      salespersonFilter = (e("linkageSalespersonFilter")?.value || "").trim().toLowerCase(),
      dueStart = e("linkageDueStart")?.value || "",
      dueEnd = e("linkageDueEnd")?.value || "",
      dyeWindowStart = e("linkageDyeWindowStart")?.value || "",
      dyeWindowEnd = e("linkageDyeWindowEnd")?.value || "",
      selectedDyeLines = String(e("linkageDyeLines")?.value || "").split(",").map((value) => value.trim()).filter(Boolean),
      weaveWindowStart = e("linkageWeaveWindowStart")?.value || "",
      weaveWindowEnd = e("linkageWeaveWindowEnd")?.value || "",
      selectedWorkshops = String(e("linkageWorkshopFilter")?.value || "").split(",").map((value) => value.trim()).filter(Boolean),
      selectedMachines = String(e("linkageMachineFilter")?.value || "").split(",").map((value) => value.trim()).filter(Boolean),
      selectedRiskTypes = String(e("linkageRiskTypes")?.value || "").split(",").map((value) => value.trim()).filter(Boolean),
      selectedRiskLevels = String(e("linkageRiskLevels")?.value || "").split(",").map((value) => value.trim()).filter(Boolean);
    const fuzzy = (value, filter) => !filter || String(value || "").toLowerCase().includes(filter);
    return schemes.filter((scheme) => {
      const relatedOrders = xinlanOverviewRelatedOrders(scheme), plans = xinlanOverviewSchemePlans(scheme),
        contracts = relatedOrders.map(xinlanOverviewContractNo).filter(Boolean),
        productCodes = relatedOrders.map((row) => ut(row)).filter(Boolean),
        salespersons = relatedOrders.map((row) => row.salesperson || row.orderDetail?.salesperson || "").filter(Boolean),
        orderNos = [...new Set([
          scheme.order,
          ...(scheme.chains || []).map((chain) => chain.order),
          ...(scheme.chains || []).flatMap((chain) => (Array.isArray(chain.mergeMembers) ? chain.mergeMembers : []).map((row) => row.order)),
        ].filter(Boolean))],
        generalText = [
          ...orderNos,
          ...contracts,
          ...productCodes,
          ...salespersons,
          ...relatedOrders.flatMap((row) => [row.sales, row.product, row.customer, row.spec]),
          scheme.product,
          scheme.color,
          scheme.schemeGroupNo,
          ...(scheme.batchNos || []),
          ...(scheme.chains || []).map((chain) => chain.beamDemandId),
        ].filter(Boolean).join(" ").toLowerCase(),
        keywordMatched = !keyword || generalText.includes(keyword),
        orderMatched = !orderFilter || orderNos.some((value) => fuzzy(value, orderFilter)),
        contractMatched = !contractFilter || contracts.some((value) => fuzzy(value, contractFilter)),
        productCodeMatched = !productCodeFilter || productCodes.some((value) => fuzzy(value, productCodeFilter)),
        salespersonMatched = !salespersonFilter || salespersons.some((value) => fuzzy(value, salespersonFilter)),
        dueMatched = (!dueStart && !dueEnd) || (scheme.chains || []).some((chain) => {
          const due = String(chain.due || scheme.due || "").replaceAll("/", "-");
          return !!due && (!dueStart || due >= dueStart) && (!dueEnd || due <= dueEnd);
        }),
        dyeWindowMatched = xinlanSchemeTaskWindowMatched(scheme, "dye", dyeWindowStart, dyeWindowEnd, selectedDyeLines),
        weaveWindowMatched = xinlanSchemeTaskWindowMatched(scheme, "weave", weaveWindowStart, weaveWindowEnd),
        workshopMatched = !selectedWorkshops.length || plans.some((plan) => selectedWorkshops.includes(String(plan.workshop || ""))),
        machineMatched = !selectedMachines.length || (scheme.chains || []).flatMap((chain) => xinlanChainWeaves(chain)).some((plan) => selectedMachines.includes(String(plan.machine || ""))),
        productionStatus = xinlanSchemeProductionStatus(scheme),
        statusMatched = options.ignoreStatus ||
          c === "all" ||
          (c === "pending"
            ? ["pending", "blocked", "yarn", "warping"].includes(productionStatus)
            : c === "formal"
              ? ["formal", "running", "completed"].includes(productionStatus)
              : productionStatus === c),
        pendingStageMatched = options.ignorePendingStage ||
          c !== "pending" ||
          overviewPendingStage === "all" ||
          xinlanSchemePendingStage(scheme) === overviewPendingStage,
        riskProfile = xinlanSchemeRiskProfile(scheme),
        typeMatched = !selectedRiskTypes.length || selectedRiskTypes.some((type) => riskProfile.types.includes(type)),
        levelMatched = !selectedRiskLevels.length || selectedRiskLevels.some((level) => riskProfile.levels.includes(level)),
        riskMatched = options.ignoreRisk || (typeMatched && levelMatched && (!selectedRiskTypes.length && !selectedRiskLevels.length || riskProfile.hasRisk));
      return keywordMatched && orderMatched && contractMatched && productCodeMatched && salespersonMatched && dueMatched && dyeWindowMatched && weaveWindowMatched && workshopMatched && machineMatched && statusMatched && pendingStageMatched && riskMatched;
    });
  }
  function xinlanOverviewSelectTargets(schemes, filter = c) {
    const collect = (mode) =>
      schemes.flatMap((scheme) => {
        if (mode === "pending")
          return xinlanEligibleChains(scheme).filter((chain) =>
            !chain.linkedScheduled && "locked" !== gt(chain),
          );
        if (mode === "formal") return xinlanDispatchEligibleChains(scheme);
        return [];
      });
    let rows = [];
    if (["pending", "formal"].includes(filter)) rows = collect(filter);
    else if (filter === "all") {
      const buckets = ["pending", "formal"]
        .map((mode) => ({ mode, rows: collect(mode) }))
        .filter((item) => item.rows.length);
      if (buckets.length === 1) rows = buckets[0].rows;
    }
    return [...new Map(rows.map((chain) => [chain.id, chain])).values()];
  }
  function xinlanUpdateOverviewHeader(visibleSchemes) {
    const allVisibleChains = visibleSchemes.flatMap((scheme) => scheme.chains || []);
    const currentCount = allVisibleChains.length;
    const shortageCount = allVisibleChains.filter((chain) => Number(St(chain).supplyShortage || 0) > 0).length;
    const formalReadyCount = allVisibleChains.filter((chain) => xinlanChainFormalSelectable(chain)).length;
    const dispatchReadyCount = allVisibleChains.filter((chain) =>
      xinlanChainLifecycleState(chain) === "formal" &&
      !chain.published &&
      !["SENDING", "RECEIVED"].includes(chain.dispatchStatus || ""),
    ).length;
    e("linkageCurrentCount") && (e("linkageCurrentCount").textContent = String(currentCount));
    e("linkageShortageCount") && (e("linkageShortageCount").textContent = String(shortageCount));
    e("linkageFormalReadyCount") && (e("linkageFormalReadyCount").textContent = String(formalReadyCount));
    e("linkageDispatchReadyCount") && (e("linkageDispatchReadyCount").textContent = String(dispatchReadyCount));

    // 状态数量跟随当前搜索、组合筛选和风险筛选，但不受当前状态按钮本身影响。
    const statusScope = xinlanOverviewFilteredSchemes(Gt(), { ignoreStatus: true, ignorePendingStage: true });
    // 页签计数按**链路条数**（与左侧「联动排产总览」徽标同口径）：合缸把多条链路并成
    // 一行展示，按行数计会看着比链路少一条。
    const schemeChainCount = (scheme) => Math.max(1, (scheme?.chains || []).length);
    const statusCounts = { all: 0, pending: 0, formal: 0 };
    const pendingStageCounts = { all: 0, yarn: 0, warping: 0 };
    statusScope.forEach((scheme) => {
      const chains = schemeChainCount(scheme);
      const state = xinlanSchemeProductionStatus(scheme);
      statusCounts.all += chains;
      if (["pending", "blocked", "yarn", "warping"].includes(state)) {
        statusCounts.pending += chains;
        pendingStageCounts.all += chains;
        const stage = xinlanSchemePendingStage(scheme);
        if (Object.prototype.hasOwnProperty.call(pendingStageCounts, stage)) pendingStageCounts[stage] += chains;
      } else if (["formal", "running", "completed"].includes(state)) {
        statusCounts.formal += chains;
      }
    });
    Object.entries(statusCounts).forEach(([key, value]) => {
      const node = document.querySelector(`[data-chain-filter-count="${key}"]`);
      if (node) node.textContent = String(value);
    });
    Object.entries(pendingStageCounts).forEach(([key, value]) => {
      const node = document.querySelector(`[data-pending-stage-count="${key}"]`);
      if (node) node.textContent = String(value);
    });
    // 风险数量跟随当前生产状态和其他组合条件，不受已勾选风险类型/等级影响。
    const riskScope = xinlanOverviewFilteredSchemes(Gt(), { ignoreRisk: true }),
      riskCount = riskScope.filter((scheme) => xinlanSchemeRiskProfile(scheme).hasRisk).length;
    if (e("linkageRiskCount")) e("linkageRiskCount").textContent = String(riskCount);

    const checkbox = e("selectCurrentChains"), label = e("selectCurrentChainsLabel");
    if (!checkbox || !label) return;
    const targets = xinlanOverviewSelectTargets(visibleSchemes);
    const selectedCount = targets.filter((chain) => wt.has(chain.id)).length;
    const allHasSingleActionMode = c === "all" && ["pending", "formal"].filter((mode) => xinlanOverviewSelectTargets(visibleSchemes, mode).length).length === 1;
    const disabled = !targets.length || !["all", "pending", "formal"].includes(c) || (c === "all" && !allHasSingleActionMode);
    checkbox.disabled = disabled;
    checkbox.checked = !disabled && targets.length > 0 && selectedCount === targets.length;
    checkbox.indeterminate = !disabled && selectedCount > 0 && selectedCount < targets.length;
    label.classList.toggle("disabled", disabled);
    const statusName = ({ pending: "未排", formal: "已排", yarn: "领纱", warping: "整经", running: "生产中", completed: "生产完成" })[c] || "当前";
    label.title = disabled
        ? ["yarn", "warping", "running", "completed"].includes(c)
        ? `${statusName}状态为查看状态，不支持批量选择`
        : "请先选择待排产或已排产状态后全选"
      : `全选当前筛选下${targets.length}条${statusName}可操作链路`;
  }
  function ce(scopeSchemeIds = null) {
    // 筛选、异步回调也会直接重绘；读取失败后必须保留待重试态，不能复活旧结论。
    if ("overview" === d) {
      if (xinlanOverviewSyncActive) return;
      if (xinlanOverviewSyncFailedPlans.length) {
        const list = e("linkageList");
        if (list) list.innerHTML = '<div class="linkage-empty">部分方案就绪性读取失败，请点击同步重试。</div>';
        return;
      }
    }
    if ("pending" === d) pt();
    xinlanSyncTaskWindowFilterUI();
    const t = O.filter((e) => "pending" === e.status).length,
      a = Gt();
    const overviewChainCount = a.reduce((sum, scheme) => sum + (scheme.chains?.length || 0), 0);
    ((e("overviewTabCount").textContent = overviewChainCount),
      e("pendingTabCount") && (e("pendingTabCount").textContent = xinlanBackendBatchCount ?? t),
      e("overviewStageLinkageCount") &&
        (e("overviewStageLinkageCount").textContent = overviewChainCount),
      e("overviewStagePendingCount") &&
        (e("overviewStagePendingCount").textContent = t),
      (() => {
        const selectable = new Set(
          a
            .filter(_t)
            .flatMap((scheme) => xinlanSelectableChains(scheme).map((chain) => chain.id)),
        );
        // 「重新正式排产当前方案」勾选的“需重新生成”链路不在可选清单里（旧方案任务不完整），
        // 但正式排产入口第一步就是 generate 重建任务链；重绘剔除时保留它们，
        // 否则按钮刚勾完就被清空，Et 误报「请先勾选待排产方案链路」。
        E.forEach((chain) => {
          // 失败/阻断链路的“重新正式排产”同样是用户明确的重试选择。
          // 它可能暂时不满足 xinlanChainFormalSelectable（例如钢筘时窗不足），
          // 但必须保留到 Et()，由本轮正式排产再次执行后端硬校验并返回真实原因。
          if (
            !selectable.has(chain.id) &&
            !xinlanChainTaskRegenerable(chain) &&
            chain.formalRetryRequested !== true
          ) wt.delete(chain.id);
        });
      })());
    const i = xinlanOverviewOrderedSchemes(xinlanOverviewFilteredSchemes(a));
    xinlanUpdateOverviewHeader(i);
    const linkageList = e("linkageList");
    xinlanBindOverviewVirtualScroll(linkageList);
    xinlanBindOverviewHeadScroll(linkageList);
    xinlanBindOverviewLinkageActions(linkageList);
    // 列表按“方案”渲染：一个方案行可能包含多条业务链路（例如合缸链路）。
    // 因此分页数量必须标为方案，顶部统计仍按业务链路数量统计，避免 18 条链路被误解为 18 个列表行。
    overviewPager ??= window.XinlanPager?.create({
      after: () => document.getElementById("linkageList"),
      pageSize: 10,
      pageSizeOptions: [10, 20, 50],
      unit: "个方案",
      onChange: () => ce(),
    });
    const overviewFilterKey = i.map((scheme) => scheme.id).join(",");
    if (overviewFilterKey !== overviewPagerFilterKey) {
      overviewPagerFilterKey = overviewFilterKey;
      overviewPager?.reset();
    }
    const pageSchemes = overviewPager ? overviewPager.slice(i) : i;
    const scopedSchemeSet = scopeSchemeIds
      ? new Set((Array.isArray(scopeSchemeIds) ? scopeSchemeIds : [scopeSchemeIds]).map(String))
      : null;
    const schemesToRender = scopedSchemeSet
      ? pageSchemes.filter((scheme) => scopedSchemeSet.has(String(scheme.id)))
      : pageSchemes;
    const overviewSchemeIndex = new Map(i.map((scheme, index) => [scheme.id, index]));
    overviewVirtualStart = 0;
    overviewVirtualEnd = pageSchemes.length;
    const renderedOverviewHtml = i.length
      ? schemesToRender
          .map((e, h) => {
            const t = Xt(e),
              a = zt(e),
              productionStatus = xinlanSchemeProductionStatus(e),
              canAdjustLink =
                c === "pending" &&
                ["pending", "blocked", "yarn", "warping"].includes(productionStatus) &&
                !overviewOrderSaving,
              rowSelectableChains = xinlanOverviewSelectTargets([e], c),
              s = rowSelectableChains.length > 0 && rowSelectableChains.every((chain) => wt.has(chain.id)),
              i = rowSelectableChains.length > 0,
              n = ta(e),
              d = aa(e),
              step = xinlanSchemeStep(e),
              preparationTaskHtml = xinlanOverviewPreparationTasks(e),
              mergedWeaveRows = e.chains.flatMap((chain) => xinlanChainWeaves(chain).map((plan) => ({ chain, plan }))),
              hasMergedWeave = e.chains.some((chain) => (Array.isArray(chain.mergeMembers) ? chain.mergeMembers.length : 0) > 1) || mergedWeaveRows.length > e.chains.length,
              weaveOrderMachineCard = hasMergedWeave ? xinlanWeaveOrderMachineHtml(mergedWeaveRows) : null,
              reedRows = e.chains.flatMap((chain) =>
                xinlanChainWeaves(chain).map((plan) =>
                  xinlanReedHandoverInfo(plan, chain, e),
                ),
              ),
              reedReadyCount = reedRows.filter((row) => row.ready).length,
              beamCodes = [...new Set(
                e.chains.flatMap((chain) =>
                  chain.dyeIds.flatMap((planId) => {
                    const plan = A.find((item) => item.id === planId);
                    return plan ? ue(plan).codes : [];
                  }),
                ),
              )],
              reedCodes = [...new Set(
                reedRows
                  .map((row) => row.recommendedCode || row.assignedCode)
                  .filter(Boolean),
              )],
              beamRequiredCount = e.chains.reduce(
                (sum, chain) => sum + (Number(chain.beamQty) || 0),
                0,
              ),
              beamDemandReady = e.chains.every(
                (chain) => chain.beamDemandId && Number(chain.beamQty) > 0,
              ),
              // 「织造工装已齐套」的口径是目标时窗内**可用**的织轴/钢筘，不是已持有或
              // 已配置的编号数：编号挂着 ≠ 该时窗可用（§10.5 周转、§10.6 缺一根即阻断）。
              // 后端就绪性给到每个批次的 beam/reed 检查结论时以它为准，未同步到时才退回本地测算。
              backendToolStates = (() => {
                if (!e.chains.length) return null;
                // 正式排产闸门失败会把阻断项写进链路（成功后删除）。它比桥接缓存更新，
                // 必须优先采信，否则会出现「徽标还挂着已齐套、结论已经不可排产」的两套真值。
                const exceptionState = (chain, key) => {
                  const issues = chain?.formalScheduleException?.issues;
                  if (!issues?.length) return null;
                  const text = issues.map((item) => `${item.title || ""}${item.detail || ""}`).join(" ");
                  if (key === "beam" && /织轴/.test(text)) return "bad";
                  if (key === "reed" && /钢筘/.test(text)) return "bad";
                  return null;
                };
                const statesOf = (key) => e.chains.map((chain) => {
                  const forced = exceptionState(chain, key);
                  if (forced) return forced;
                  const verdict = window.XinlanReadinessBridge?.get(chain.order, chain.batchNo);
                  const check = (verdict?.checks || []).find((item) => item.key === key);
                  if (!check) return null;
                  // 任务完整性缺失时，织轴/钢筘只是“无织造任务可校验”，不是工装不足；
                  // 保留 pending 让总览显示“待生成任务”，不能升级成“工装阻断”。
                  return check.cascade ? "pending" : check.state;
                });
                const beamStates = statesOf("beam"), reedStates = statesOf("reed");
                if (beamStates.includes(null) || reedStates.includes(null)) return null;
                return { beam: beamStates, reed: reedStates };
              })(),
              // 顶部工装徽标过去只数编号/数量，不认「交轴晚于最晚到位」；同一页面
              // 批次结论已经按时间判成风险齐套时，徽标仍会显示「已齐套」。
              // 这里把 readiness 的同一组时间判据并进来，两种结论不再打架。
              chainHandoverRisk = (chain) => {
                if (!xinlanChainPlanned(chain)) return false;
                if (String(chain.status || "").toLowerCase() === "risk") return true;
                const needMoment = xinlanBeamMoment(chain.beamNeedAt),
                  handoverMoment = xinlanBeamMoment(chain.handover);
                if (Number.isFinite(needMoment) && Number.isFinite(handoverMoment) && handoverMoment > needMoment) return true;
                return Number.isFinite(Number(chain.buffer)) && Number(chain.buffer) < 0;
              },
              beamTimeRisk = e.chains.some(chainHandoverRisk),
              beamReady = (backendToolStates
                ? backendToolStates.beam.every((state) => state === "ok")
                : beamDemandReady && beamCodes.length >= beamRequiredCount) && !beamTimeRisk,
              // 后端就绪性以数据库当前任务、规格库存和 HELD 预占为准。
              // 已正式排产的任务可能已经有 COMB=HELD + task=SCHEDULED，
              // 但前端钢筘台账快照尚未刷新；此时不能再用旧快照把数据库已确认
              // 的钢筘预占显示成“资源暂不可用”。后端明确 bad 时仍然阻断。
              backendReedReady = backendToolStates
                ? backendToolStates.reed.every((state) => state === "ok")
                : false,
              reedReady = backendToolStates
                ? backendReedReady
                : reedRows.length > 0 && reedReadyCount === reedRows.length,
              beamBlocked = backendToolStates
                ? backendToolStates.beam.some((state) => state === "bad")
                : !beamDemandReady,
              reedBlocked = backendToolStates
                ? backendToolStates.reed.some((state) => state === "bad")
                : reedRows.some((row) => row.className === "bad"),
              // 没有织造任务时织轴/钢筘无从校验，工装列应显示“待生成任务”，
              // 不能把“无任务可校验”的 bad 当成资源不足去报阻断。
              toolPending = !mergedWeaveRows.length || Boolean(
                backendToolStates &&
                (backendToolStates.beam.includes("pending") || backendToolStates.reed.includes("pending")),
              ),
              toolBlocked = !toolPending && (reedBlocked || beamBlocked),
              toolStatus = toolBlocked
                ? "织造工装阻断"
                : toolPending
                  ? "织造任务待生成"
                  : beamReady && reedReady
                    ? "织造工装已齐套"
                    : beamTimeRisk && reedReady
                      ? "织轴交接风险"
                      : !beamReady && reedReady
                        ? "织轴待齐套"
                        : beamReady && !reedReady
                          ? "钢筘待校验"
                          : "织造工装待齐套",
              toolClass = toolBlocked
                ? "bad"
                : toolPending
                  ? "warn"
                  : beamReady && reedReady
                    ? "ok"
                    : "warn",
              weaveOverviewCard = xinlanOverviewWeaveCard(e, mergedWeaveRows, toolClass, toolStatus, "pending" === t, n.all),
              o = "pending" === t,
              dyeCard = xinlanOverviewDyeCard(e, a),
              l = e.chains[0],
              u =
                e.chains
                  .map((e) => e.beamNeedAt)
                  .filter(Boolean)
                  .sort()[0] || "待计算",
              p = e.chains
                .map((e) => e.handover)
                .filter((e) => e && !e.startsWith("待")),
              resourceGroups = xinlanWeavingResourceGroups(e, e),
              resourceGroupCard = xinlanOverviewResourceGroupsHtml(resourceGroups, 2),
              batchPreview = e.chains.slice(0, 2)
                .map((chain) => F(xinlanChainBatchNo(chain)))
                .join("、"),
              batchMore = e.chains.length > 2
                ? `、另${e.chains.length - 2}个`
                : "",
              yarnInfo = xinlanYarnCardInfo(a, e.chains.some((chain) => xinlanChainPlanned(chain))),
              // 多链路汇总取最早的整经开工日，作为整个方案的原纱最迟到仓节点。
              yarnLatestAt = xinlanYarnCardLatestAt(a, e.chains.some((chain) => xinlanChainPlanned(chain)), e.chains.map((chain) => xinlanChainWarpingWindow(chain).preparationStart).filter(Boolean).sort()[0] || ""),
              yarnDisplayStatus = a.displayStatus || a.status,
              yarnDisplayClass = a.displayClassName || a.className,
              yarnPrepActive = ["领纱中", "领纱完成"].includes(yarnDisplayStatus),
              yarnCompactReady = a.stockReady || yarnPrepActive,
              // 需求格必须保持协议 §7.4 的单行合计，不做可见拆分：实测该格可用内容宽度 84px，
              // 「2种 · 2,800kg（1,680＋1,120）」要 159px，会折成三行压掉下面的结论行，
              // 违反使用说明 V3.1.31「原纱卡片内容全部约束在统一链路高度内」、V3.3.45「表头和内容保持同步对齐」。
              // 但合计是 Σ(链路×物料)、数量列是批次级，层级不同会被读成「数量不同、需求也相同」，
              // 所以把逐链路·逐物料的构成放进 title，协议要求的五个字段一位不动。
              yarnDemandBreakdown = a.demandBreakdown,
              yarnDemandText = a.known
                ? `${a.specCount || e.chains.length}种 · ${xinlanDisplayQuantity(a.demandKg)}kg`
                : "待同步",
              yarnDemandTitle = a.known
                ? yarnDemandBreakdown
                  .map((row) => `${row.batchNo}${row.qty ? ` ${row.qty.toLocaleString()}米` : ""}：`
                    + (row.rows.length
                      ? row.rows.map((item) => `${item.code} ${Math.round(Number(item.required)).toLocaleString()}kg`).join(" ＋ ")
                      : "定额待维护")
                    + ` ＝ ${row.demandKg.toLocaleString()}kg`)
                  .join("；")
                : "",
              yarnGridHtml = yarnPrepActive
                ? yarnDisplayStatus === "领纱完成"
                  ? `<span><i>需求</i><b title="${yarnDemandTitle}">${yarnDemandText}</b></span><span><i>已领</i><b>${a.known && a.prepQuantityKnown ? `${Number(a.prepPreparedKg || 0).toLocaleString()}kg` : "数量未回传"}</b></span><span><i>领纱结果</i><b>全部完成</b></span><span><i>完成时间</i><b>${F(a.prepCompletedAt ? xinlanFormatYarnTime(a.prepCompletedAt) : "后台已反馈")}</b></span>`
                  : `<span><i>需求</i><b title="${yarnDemandTitle}">${yarnDemandText}</b></span><span><i>已领</i><b>${a.known && a.prepQuantityKnown ? `${Number(a.prepPreparedKg || 0).toLocaleString()}kg` : "数量未回传"}</b></span><span><i>待领</i><b>${a.known && a.prepQuantityKnown ? `${Number(a.prepPendingKg || 0).toLocaleString()}kg` : "—"}</b></span><span><i>状态更新</i><b>${F(a.prepUpdatedAt ? xinlanFormatYarnTime(a.prepUpdatedAt) : "后台已反馈")}</b></span>`
                : yarnCompactReady
                  ? `<span><i>需求</i><b title="${yarnDemandTitle}">${yarnDemandText}</b></span><span><i>现货</i><b>${a.known ? `${a.stockAllocatedKg.toLocaleString()}kg` : "待同步"}</b></span><span><i>最迟到仓</i><b>${F(yarnLatestAt)}</b></span><span><i>现货覆盖</i><b>${a.known ? `${a.rate}%` : "—"}</b></span>`
                  : `<span><i>需求</i><b title="${yarnDemandTitle}">${yarnDemandText}</b></span><span><i>现货</i><b>${a.known ? `${a.stockAllocatedKg.toLocaleString()}kg` : "待同步"}</b></span><span><i>采购保障量</i><b>${a.known ? `${a.inTransitKg.toLocaleString()}kg` : "待同步"}</b></span><span class="${a.shortage ? "bad" : "ok"}"><i>即时现货缺口</i><b>${a.known ? `${Number(a.shortage || 0).toLocaleString()}kg` : "—"}</b></span><span><i>净缺口</i><b>${a.known ? `${Number(a.supplyShortage || 0).toLocaleString()}kg` : "—"}</b></span><span><i>最迟到仓</i><b>${F(yarnLatestAt)}</b></span><span><i>现货覆盖</i><b>${a.known ? `${a.rate}%` : "—"}</b></span>`,
              mergedOrderMembers = (() => {
                const memberMap = new Map(),
                  counted = new Set();
                e.chains.forEach((chain) => {
                  (Array.isArray(chain.mergeMembers) ? chain.mergeMembers : []).forEach((row) => {
                    const orderNo = String(row?.order || "").trim();
                    if (!orderNo) return;
                    // 缸内每条链路都带同一份成员清单；并成一行后同一条 (订单,批次)
                    // 会到达两次，不去重就把本缸量算成 2 倍。
                    const memberKey = `${orderNo}|${String(row?.batch || "").trim()}`;
                    if (counted.has(memberKey)) return;
                    counted.add(memberKey);
                    const current = memberMap.get(orderNo) || {
                      order: orderNo,
                      qty: 0,
                      batches: new Set(),
                      role: row.role || "关联订单",
                    };
                    current.qty += Number(row.qty || 0);
                    if (row.batch) current.batches.add(row.batch);
                    if (orderNo === e.order) current.role = "当前订单";
                    memberMap.set(orderNo, current);
                  });
                });
                return [...memberMap.values()];
              })(),
              mergedOrderRows = mergedOrderMembers
                .map((member) => {
                  const orderInfo = O.find((row) => row.order === member.order);
                  return {
                    ...member,
                    due: String(orderInfo?.due || e.due || "待维护"),
                    sales: String(orderInfo?.sales || A.find((plan) => plan.order === member.order)?.sales || "—"),
                    customer: String(orderInfo?.customer || A.find((plan) => plan.order === member.order)?.customer || "—"),
                  };
                })
                .sort((left, right) => {
                  const currentDiff = Number(right.order === e.order) - Number(left.order === e.order);
                  if (currentDiff) return currentDiff;
                  return String(left.due).localeCompare(String(right.due), "zh-CN");
                }),
              mergedOrderVisibleRows = mergedOrderRows.slice(0, 2),
              mergedOrderHiddenRows = mergedOrderRows.slice(2),
              mergedOrderTotalQty = mergedOrderRows.reduce(
                (sum, member) => sum + Number(member.qty || 0),
                0,
              ),
              mergedOrderBatchCount = new Set(
                mergedOrderRows.flatMap((member) => [...member.batches]),
              ).size,
              mergedOrderEarliestDue =
                mergedOrderRows
                  .map((member) => member.due)
                  .filter(Boolean)
                  .sort()[0] || e.due || "待维护",
              mergedOrderTooltip = mergedOrderRows
                .map((member) => {
                  const batches = [...member.batches];
                  return `${member.order}｜本缸${Number(member.qty || 0).toLocaleString()}米｜交期${xinlanFormatOrderCardDate(member.due)}｜${batches.join("、") || "织造批次待生成"}`;
                })
                .join("\n"),
              mergedOrderCard = mergedOrderMembers.length > 1
                ? `<div class="merged-order-group" title="${F(mergedOrderTooltip)}"><div class="merged-order-group-head"><span>关联生产订单</span><b>${mergedOrderRows.length}</b><em>最早 ${F(xinlanFormatOrderCardDate(mergedOrderEarliestDue))}</em></div><div class="merged-order-list">${mergedOrderVisibleRows
                    .map((member) => {
                      const dueFull = xinlanFormatOrderCardDate(member.due || e.due || "待维护");
                      const due = /^\d{2}\/\d{2}\/\d{2}$/.test(dueFull) ? dueFull.slice(3) : dueFull;
                      const batches = [...member.batches];
                      return `<div class="merged-order-item ${member.order === e.order ? "current" : ""}"><div class="merged-order-top"><span class="merged-order-no">${F(member.order)}</span><span class="merged-order-sales">| ${F(member.sales)}</span><span class="merged-order-due">${F(due)}</span></div><div class="merged-order-detail"><span>本缸 ${Number(member.qty || 0).toLocaleString()}米</span><i>·</i><span class="merged-order-batches">${F(batches.join("、") || "织造批次待生成")}</span></div></div>`;
                    })
                    .join("")}</div><div class="merged-order-footer"><span>共享染色 ${mergedOrderTotalQty.toLocaleString()}米 · ${mergedOrderBatchCount || e.chains.length}个织造批次</span>${mergedOrderHiddenRows.length ? `<b title="${F(mergedOrderHiddenRows.map((member) => member.order).join("、"))}">另${mergedOrderHiddenRows.length}单</b>` : ""}</div></div>`
                : `<div class="linkage-order-title-row"><div class="scheme-group-title"><span class="linkage-order-no">${e.order}</span></div><span class="linkage-order-card-due">${F(xinlanFormatOrderCardDate(e.due))}</span></div><span class="linkage-order-product">${F(e.product)} · ${F(e.displayColor ?? e.color)} · ${e.qty.toLocaleString()}米</span><div class="linkage-order-meta-row"><span class="linkage-order-meta"><span class="linkage-sales-no">${F(e.sales)}</span>${e.customer && e.customer !== "—" ? ` · ${F(e.customer)}` : ""}</span></div>`;
            return `<article class="linkage-row status-${t} ${d.className === "bad" ? "chain-risk" : a.className === "bad" || a.className === "warn" || toolClass === "bad" || toolClass === "warn" || d.className === "warn" ? "chain-warning" : "chain-ready"} ${o ? "generated" : ""} ${s ? "chain-selected" : ""} ${e.chains.some((chain) => $ === chain.id) ? "new-chain-flash" : ""}" data-chain-row="${l.id}" data-scheme-row="${e.id}" draggable="${overviewAdjustMode && c === "pending" && !overviewOrderSaving ? "true" : "false"}">
       <div class="linkage-seq" title="${overviewAdjustMode && c === "pending" ? "拖动整条链路调整订单顺序" : "选择当前方案并查看链路排序序号"}"><input class="linkage-order-checkbox linkage-seq-checkbox" type="checkbox" data-scheme-select="${e.id}" ${s ? "checked" : ""} ${i ? `title="${rowSelectableChains.every((chain) => xinlanChainLifecycleState(chain) === "formal") ? "勾选已排产链路后可下发MES" : `勾选${rowSelectableChains.length}条可排产链路；硬阻断链路不会被选中`}"` : `disabled title="当前方案没有可操作链路；硬阻断链路不可选择"`}/><span class="linkage-order-drag-handle" aria-hidden="true">::</span><span class="linkage-seq-label">链路</span><b class="linkage-seq-number">${(overviewSchemeIndex.get(e.id) ?? h) + 1}</b></div><div class="linkage-order"><div class="linkage-order-main ${mergedOrderMembers.length > 1 ? "has-merged-orders" : ""}">${mergedOrderCard}${mergedOrderMembers.length > 1 ? "" : `<div class="scheme-batch-summary compact"><span class="scheme-batch-plain">${batchPreview || "待生成"}${batchMore}</span></div>`}</div></div>
      <div class="linkage-stage yarn-stage clickable ${yarnCompactReady ? "yarn-ready-compact" : ""}" data-scheme-node="yarn" data-scheme-id="${e.id}"><div class="linkage-stage-head"><span class="linkage-stage-title">方案原纱齐套</span><span class="linkage-status ${yarnDisplayClass}" title="领纱状态由后台数据回传，本页面仅展示">${F(yarnDisplayStatus)}</span></div><div class="overview-yarn-grid">${yarnGridHtml}</div><div class="overview-yarn-conclusion ${yarnDisplayClass}" title="${F(yarnInfo.conclusion)}">结论：${F(yarnInfo.conclusion)}</div><button class="overview-yarn-bridge" type="button" data-scheme-yarn-warning="${e.id}" title="进入纱线库存预警并定位当前方案最紧急的原纱需求"><span>${F(yarnInfo.footer)}</span><b class="${yarnInfo.action === "查看预占明细" ? "normal-weight" : ""}">${F(yarnInfo.action)} →</b></button></div>
      <div class="linkage-stage preparation-task-stage" data-stage-expand="${e.id}" aria-expanded="false" title="点击展开完整任务清单；任务状态仅在第三方系统实时回传时显示，未接入回传时仅展示逻辑倒算时间窗"><div class="linkage-stage-head"><span class="linkage-stage-title">任务清单</span><span class="linkage-status generated">${e.chains.length}批</span></div><div class="overview-preparation-task-list">${preparationTaskHtml || '<div class="overview-preparation-empty">任务待生成</div>'}</div></div>
      <div class="linkage-stage dye-overview-stage" data-stage-expand="${e.id}" aria-expanded="false" title="点击展开完整染色任务"><div class="linkage-stage-head"><span class="linkage-stage-title">染色任务</span><span class="linkage-status ${F(dyeCard.timing?.statusClass || "scheduled")}">${F(dyeCard.timing?.statusText || "待排")}</span></div><div class="dye-overview-main">${dyeCard.html}</div><div class="overview-dye-inline-detail">${dyeCard.detailHtml}</div></div>
      <div class="linkage-stage resource-summary-stage" data-stage-expand="${e.id}" aria-expanded="false" title="点击展开完整织造资源需求与交接"><div class="linkage-stage-head"><span class="linkage-stage-title">织造资源需求与交接</span><span class="linkage-status ${toolClass}">${toolStatus}</span></div>${resourceGroupCard.html}${resourceGroupCard.detailHtml ? `<div class="overview-resource-inline-detail">${resourceGroupCard.detailHtml}</div>` : ""}</div>
      <div class="linkage-stage weave-overview-stage" data-weave-overview-expand="${e.id}" aria-expanded="false" title="点击向下并向右展开完整织造任务信息"><div class="linkage-stage-head"><span class="linkage-stage-title">织造任务</span><span class="linkage-status ${n.all ? "locked" : o ? "generated" : "scheduled"}">${n.all ? xinlanChainLifecycleText(e.chains[0]).title : o ? "待正式排产" : "待排产"}</span></div><div class="linkage-stage-main weave-overview-main">${weaveOverviewCard.html}</div><div class="overview-weave-inline-detail">${weaveOverviewCard.detailHtml}</div></div>
      <div class="linkage-due clickable" data-scheme-node="conclusion" data-scheme-id="${e.id}"><div class="linkage-step-badge" title="当前链路节点"><span>STEP ${step.no}</span><b>${F(step.label)}</b></div><div class="readiness-conclusion ${d.className}">${F(d.text)}</div><div class="linkage-due-sub ${d.className === "bad" ? "bad" : d.className === "warn" ? "warn" : ""}">${F(d.sub)}</div>${d.nextLabel ? `<div class="conclusion-next-step ${d.className}"><span>下一步</span><b>${F(d.nextLabel)}</b></div>` : ""}${e.chains.some((chain) => chain.ganttAdjustedAt) ? `<div class="linkage-due-sub gantt-writeback-note">已从甘特图回写 · ${F(e.chains.map((chain) => chain.ganttAdjustedAt).filter(Boolean).sort().slice(-1)[0])}</div>` : ""}<div class="linkage-due-sub conclusion-due-footer">方案交期 ${e.due.replaceAll("-", "/")}</div></div>
       <div class="linkage-actions"><button class="linkage-action chain-adjust-action" data-scheme-adjust="${e.id}" ${canAdjustLink ? 'title="在未排或待正式排产链路上调整染色线、车间、织机和开始时间"' : 'disabled aria-disabled="true" title="已排产、MES下发、生产中或已完成链路请进入甘特图调整"'}>调整链路</button><button class="linkage-action" data-scheme-go="weaving" data-scheme-id="${e.id}" ${o ? 'disabled aria-disabled="true" title="待排产方案尚未生成织造任务"' : 'title="定位本方案织造甘特图"'}>织造</button><button class="linkage-action" data-scheme-go="dye" data-scheme-id="${e.id}" ${o ? 'disabled aria-disabled="true" title="待排产方案尚未生成染色任务"' : 'title="定位本方案染色甘特图"'}>染色</button></div>
    </article>`;
          })
          .join("")
      : '<div class="linkage-empty">当前筛选条件下没有跨车间排产方案链路</div>';
    if (!scopedSchemeSet) {
      e("linkageList").innerHTML = renderedOverviewHtml;
    } else {
      // 正式排产只改变当前方案及其批次；避免把全部方案的 DOM 一起销毁重建，
      // 也避免未参与本轮排产的链路因全量重绘出现视觉跳变。
      const detached = document.createElement("div");
      detached.innerHTML = renderedOverviewHtml;
      scopedSchemeSet.forEach((schemeId) => {
        const next = detached.querySelector(`[data-scheme-row="${CSS.escape(String(schemeId))}"]`);
        const current = e("linkageList").querySelector(`[data-scheme-row="${CSS.escape(String(schemeId))}"]`);
        if (next && current) current.replaceWith(next);
      });
    }
    (
      xinlanApplyOverviewVirtualSpacers(overviewPager ? 0 : i.length, linkageList),
      xinlanSyncOverviewHead(linkageList),
      document.querySelectorAll("[data-scheme-select]").forEach(
        (e) => {
          e.onclick = (event) => event.stopPropagation();
          e.onchange = () => {
            const t = Vt(e.dataset.schemeSelect);
            if (!t) return;
            (xinlanOverviewSelectTargets([t], c).forEach((t) => (e.checked ? wt.add(t.id) : wt.delete(t.id))),
              ce(),
              xinlanRenderExecutionBar());
          };
        },
      ),
      xinlanBindOverviewOrderDrag(linkageList),
      document.querySelectorAll("[data-dye-overview-expand]").forEach(
        (card) =>
          (card.onclick = (event) => {
            event.stopPropagation();
            xinlanOpenDyeOverviewPopover(card, card.dataset.dyeOverviewExpand);
          }),
      ),
      document.querySelectorAll("[data-weave-overview-expand]").forEach(
        (card) =>
          (card.onclick = (event) => {
            event.stopPropagation();
            xinlanOpenWeaveOverviewCard(card, card.dataset.weaveOverviewExpand);
          }),
      ),
      document.querySelectorAll("[data-stage-expand]").forEach(
        (card) =>
          (card.onclick = (event) => {
            event.stopPropagation();
            xinlanOpenStageOverviewCard(card);
          }),
      ),
      document
        .querySelectorAll("[data-scheme-node]")
        .forEach(
          (e) =>
            (e.onclick = () => sa(e.dataset.schemeId, e.dataset.schemeNode)),
        ),
      document.querySelectorAll("[data-scheme-go]").forEach(
        (e) =>
          (e.onclick = () => {
            if (e.disabled) return;
            return xinlanOpenSchemeGantt(e.dataset.schemeId, e.dataset.schemeGo);
          }),
      ),
      document.querySelectorAll("[data-scheme-yarn-warning]").forEach((button) => {
        button.onclick = (event) => {
          event.preventDefault();
          event.stopPropagation();
          const scheme = Vt(button.dataset.schemeYarnWarning);
          xinlanOpenYarnInventory(xinlanSchemeYarnFocusChain(scheme));
        };
      }),
      (function () {
        const t = e("apsConfirmTrialBtn");
        if (!t || "overview" !== d) return;
        const selectedChains = [...wt]
          .map((id) => E.find((chain) => chain.id === id))
          .filter((chain) => xinlanChainFormalSelectable(chain));
        const schemeIds = new Set(selectedChains.map((chain) => chain.schemeGroupId || chain.schemeGroupNo || chain.order));
        const mesReadonly = xinlanMesReadonlyMode();
        t.textContent = selectedChains.length
          ? `正式排产（${schemeIds.size}方案/${selectedChains.length}批次）`
          : "正式排产";
        t.disabled = mesReadonly || selectedChains.length === 0;
        t.title = mesReadonly
          ? "当前链路已下发MES，仅允许导出排产计划"
          : selectedChains.length
            ? "计算最终时窗并锁定机台、原纱、织轴和钢筘规格数量时窗"
            : "请先勾选待排产链路";
      })(),
      $ &&
        setTimeout(() => {
          $ = "";
        }, 3e3),
      se(r));
  }
  function xinlanOverviewCanDirectAdjust(scheme) {
    const status = xinlanSchemeProductionStatus(scheme);
    return Boolean(scheme && c === "pending" && ["pending", "blocked", "yarn", "warping"].includes(status) && !overviewOrderRecalculating);
  }
  function xinlanOverviewAdjustPlans(scheme) {
    const rows = (scheme?.chains || []).flatMap((chain) => [
      ...(chain.dyeIds || []).map((id) => A.find((plan) => plan.id === id)),
      ...xinlanChainWeaves(chain),
    ]).filter(Boolean);
    return [...new Map(rows.map((plan) => [plan.id, plan])).values()];
  }
  function xinlanOverviewAdjustMachineOptions(plan, workshop = "") {
    return D.filter((machine) => xinlanMachineCompatible(plan, machine))
      .filter((machine) => !workshop || machine.workshop === workshop);
  }
  function xinlanOverviewRepairKind(item) {
    const key = String(item?.key || ""), text = `${item?.label || ""} ${item?.status || ""} ${item?.detail || ""}`;
    if (key === "reed" || /钢筘/.test(text)) return "reed";
    if (key === "beam" || /织轴/.test(text)) return "beam";
    if (key === "yarn" || /原纱|供应|物料/.test(text)) return "yarn";
    if (key === "due" || /交期|延期|完工/.test(text)) return "due";
    if (/染色资源|染色线|染色设备/.test(text)) return "dye";
    if (/织造资源|织机|织造设备/.test(text)) return "weave";
    return key || "resource";
  }
  function xinlanOverviewRepairIssues(scheme) {
    return (scheme?.chains || []).flatMap((chain) => {
      const result = xinlanChainFormalReadinessCheck(chain);
      return result.checks.filter((item) => item.state !== "ok")
        .map((item) => ({ chain, item, kind: xinlanOverviewRepairKind(item) }));
    });
  }
  function xinlanOverviewRepairControlHtml(entry) {
    const { chain, item, kind } = entry,
      plan = xinlanOverviewAdjustPlans({ chains: [chain] }).find((row) => kind === "weave" ? row.process === "织造" : row.process !== "织造");
    let control = `<span class="chain-inline-repair-static">保存后按当前任务重新校验</span>`;
    if (kind === "reed" && plan && typeof xinlanReedRequirement === "function") {
      const saved = overviewInlineAdjustDraft?.get(plan.id) || plan, current = saved.reedSpec || saved.manualReedSpec || xinlanReedRequirement(plan, chain).spec || "";
      control = `<label class="chain-inline-repair-control"><span>钢筘规格</span><input value="${F(current)}" data-inline-repair-reed-spec="${F(plan.id)}"/></label>`;
    } else if (kind === "beam" && plan) {
      const saved = overviewInlineAdjustDraft?.get(plan.id) || plan;
      control = `<label class="chain-inline-repair-control"><span>织轴编号</span><input value="${F(saved.beam || "")}" data-inline-repair-beam="${F(plan.id)}"/></label>`;
    } else if (kind === "yarn") {
      control = `<span class="chain-inline-repair-static">进入原纱库存/采购模块处理</span>`;
    }
    return `<div class="chain-inline-repair-item ${F(kind)}" data-inline-repair-item="${F(chain.id)}"><div class="chain-inline-repair-main"><b>${F(chain.batchNo || chain.id)} · ${F(item.label || "前置条件")}</b><span>${F(item.status || "待处理")}</span><small>${xinlanCheckDetailBrief(item)}</small></div><div class="chain-inline-repair-action">${control}</div></div>`;
  }
  function xinlanOverviewAdjustEditorHtml(scheme, draft = null) {
    const plans = xinlanOverviewAdjustPlans(scheme), rows = plans.map((plan) => {
      const current = draft?.get(plan.id) || plan,
        workshops = [...new Set(xinlanOverviewAdjustMachineOptions(plan).map((machine) => machine.workshop))],
        selectedWorkshop = workshops.includes(current.workshop) ? current.workshop : "",
        machines = xinlanOverviewAdjustMachineOptions(plan, selectedWorkshop),
        selectedMachine = machines.some((machine) => machine.id === current.machine) ? current.machine : "",
        rawStartValue = current.ganttStartAt || current.startAt || current.start || "",
        startValue = /^\d{4}-\d{2}-\d{2}$/.test(String(rawStartValue)) ? `${rawStartValue}T00:00` : rawStartValue;
      return `<div class="chain-inline-adjust-row" data-inline-adjust-row="${F(plan.id)}"><div class="chain-inline-adjust-task"><b>${F(plan.process || "生产")}任务</b><span>${F(plan.order || scheme.order)} · ${F(plan.batchNo || plan.split || plan.id)}</span></div><label><span>${plan.process === "织造" ? "织造车间" : "染色车间"}</span><select data-inline-adjust-workshop="${F(plan.id)}"><option value="">请选择</option>${workshops.map((workshop) => `<option value="${F(workshop)}" ${workshop === selectedWorkshop ? "selected" : ""}>${F(workshop)}</option>`).join("")}</select></label><label><span>${plan.process === "织造" ? "织机" : "染色线"}</span><select data-inline-adjust-machine="${F(plan.id)}"><option value="">请选择</option>${machines.map((machine) => `<option value="${F(machine.id)}" ${machine.id === selectedMachine ? "selected" : ""}>${F(machine.name || machine.id)} · ${F(machine.id)}</option>`).join("")}</select></label><label><span>开始时间</span><input type="datetime-local" data-inline-adjust-start="${F(plan.id)}" value="${F(String(startValue).replace(" ", "T").slice(0, 16))}"/></label></div>`;
    }).join("");
    const issues = xinlanOverviewRepairIssues(scheme);
    return `<div class="chain-inline-adjust-panel" data-inline-adjust-panel="${F(scheme.id)}"><div class="chain-inline-adjust-head"><b>链路资源调整</b><span>保存后任务字段与排产结论会一并重新校验。</span></div>${issues.length ? `<section class="chain-inline-repair-section"><div class="chain-inline-repair-head"><b>方案级排产结论待处理项</b><span>修复值随本次调整保存。</span></div>${issues.map(xinlanOverviewRepairControlHtml).join("")}</section>` : ""}<div class="chain-inline-adjust-list">${rows || '<div class="chain-inline-adjust-empty">当前方案尚未生成可调整的染色或织造任务。</div>'}</div><div class="chain-inline-adjust-foot"><input class="chain-inline-adjust-reason" data-inline-adjust-reason="${F(scheme.id)}" value="${F(draft?.reason || scheme.overviewAdjustmentDraft?.reason || "")}" placeholder="填写调整原因（必填）"/></div></div>`;
  }
  function xinlanOverviewDiscardInlineAdjust() {
    if (overviewInlineAdjustBefore) overviewInlineAdjustBefore.forEach((snapshot, planId) => {
      const plan = A.find((item) => item.id === planId);
      if (plan) xinlanRestoreGanttState(plan, snapshot);
    });
    overviewInlineAdjustBefore = null;
    overviewInlineAdjustDraft = null;
    overviewInlineAdjustSchemeId = "";
  }
  function xinlanOpenOverviewChainAdjustDialog(schemeId, focusChainId = "") {
    const scheme = Vt(schemeId);
    if (!scheme || c !== "pending" || !xinlanOverviewCanDirectAdjust(scheme)) return void he("已排产、生产中或已完成链路请进入甘特图调整", "danger");
    const plans = xinlanOverviewAdjustPlans(scheme), saved = scheme.overviewAdjustmentDraft || {}, savedPlans = saved.plans || {};
    overviewInlineAdjustSchemeId = schemeId;
    overviewInlineAdjustBefore = new Map(plans.map((plan) => [plan.id, xinlanGanttSnapshot(plan)]));
    overviewInlineAdjustDraft = new Map(plans.map((plan) => [plan.id, { ...plan, ...(savedPlans[plan.id] || {}) }]));
    Je(`调整链路 · ${scheme.order}`, xinlanOverviewAdjustEditorHtml(scheme, { get: (id) => overviewInlineAdjustDraft.get(id), reason: saved.reason || "" }), () => { xinlanOverviewSaveInlineAdjust(schemeId); return false; }, "保存链路调整");
    e("modalBox")?.classList.add("overview-chain-adjust-modal");
    e("modalCancel").onclick = () => { xinlanOverviewDiscardInlineAdjust(); Fe(); ce(); };
    e("modalClose").onclick = e("modalCancel").onclick;
    e("modalMask").onclick = (event) => { if (event.target === e("modalMask")) e("modalCancel").click(); };
    document.querySelectorAll("[data-inline-adjust-workshop]").forEach((select) => {
      select.onchange = () => {
        const plan = A.find((item) => item.id === select.dataset.inlineAdjustWorkshop), machineSelect = document.querySelector(`[data-inline-adjust-machine="${select.dataset.inlineAdjustWorkshop}"]`);
        if (!plan || !machineSelect) return;
        const machines = xinlanOverviewAdjustMachineOptions(plan, select.value);
        machineSelect.innerHTML = `<option value="">请选择</option>${machines.map((machine) => `<option value="${F(machine.id)}">${F(machine.name || machine.id)} · ${F(machine.id)}</option>`).join("")}`;
        const draft = overviewInlineAdjustDraft?.get(plan.id);
        if (draft) { draft.workshop = select.value; draft.machine = ""; }
      };
    });
    if (focusChainId) document.querySelector(`[data-inline-repair-item="${focusChainId}"]`)?.scrollIntoView({ block: "center" });
  }
  function xinlanOverviewMarkTrialDraft(scheme, changed, at) {
    scheme.stage = "trialScheduled";
    scheme.trialScheduled = true;
    scheme.linkedScheduled = false;
    scheme.planConfirmed = false;
    scheme.softReserved = true;
    scheme.trialScheduledAt = at;
    (scheme.chains || []).forEach((chain) => { chain.stage = "trialScheduled"; chain.trialScheduled = true; chain.linkedScheduled = false; chain.planConfirmed = false; });
    changed.forEach((plan) => { plan.status = "scheduled"; plan.taskStage = "trialScheduled"; plan.softReserved = true; plan.hardReserved = false; plan.linkedScheduleRunId = ""; plan.planVersionNo = ""; });
  }
  function xinlanEnsureOverviewOrderRecalcMask() {
    let mask = e("overviewOrderRecalcMask");
    if (mask) return mask;
    mask = document.createElement("div"); mask.id = "overviewOrderRecalcMask"; mask.className = "overview-order-recalc-mask"; mask.tabIndex = -1;
    mask.innerHTML = '<section class="overview-order-recalc-dialog"><div class="overview-order-recalc-head"><i class="overview-order-recalc-spinner"></i><span>正在重新校验排产链路</span></div><p id="overviewOrderRecalcMessage">正在重新校验原纱、资源和交期，请稍候。</p><div class="overview-order-recalc-progress"><i id="overviewOrderRecalcProgress"></i></div><div class="overview-order-recalc-foot"><span>系统正在处理，暂不能进行其他操作</span><b id="overviewOrderRecalcPercent">0%</b></div></section>';
    document.body.appendChild(mask); return mask;
  }
  function xinlanRunOverviewOrderRecalculation(changed, scopeSchemeIds = null) {
    const mask = xinlanEnsureOverviewOrderRecalcMask(), message = e("overviewOrderRecalcMessage"), progress = e("overviewOrderRecalcProgress"), percent = e("overviewOrderRecalcPercent");
    overviewOrderRecalculating = true; document.body.classList.add("overview-order-recalculating"); mask.classList.add("open"); mask.focus(); xinlanSyncOverviewAdjustUi();
    const renderScope = () => ce(scopeSchemeIds);
    const steps = [["正在重新分配原纱需求与占用", () => we()], ["正在重新校验染色、织轴和钢筘资源", renderScope], ["正在重新校验织机时窗与交期风险", renderScope], ["正在刷新联动排产结论和操作状态", () => { renderScope(); xinlanRenderExecutionBar(); }]];
    // 步骤链必须用 setTimeout 驱动：窗口被遮挡或后台节流时 requestAnimationFrame
    // 可能完全不回调，会让遮罩永远停在 0%（真实浏览器前台可用，但被遮挡就卡死）。
    return new Promise((resolve) => { let index = 0; const next = () => { if (index >= steps.length) { overviewOrderRecalculating = false; document.body.classList.remove("overview-order-recalculating"); mask.classList.remove("open"); xinlanSyncOverviewAdjustUi(); resolve(); return; } const step = steps[index++]; if (message) message.textContent = step[0]; if (progress) progress.style.width = `${Math.round(index / steps.length * 100)}%`; if (percent) percent.textContent = `${Math.round(index / steps.length * 100)}%`; step[1](); setTimeout(next, 110); }; setTimeout(next, 30); });
  }
  function xinlanOverviewShowAdjustIssues(schemeId, issues) {
    Je(`链路调整校验未通过 · ${Vt(schemeId)?.order || schemeId}`, `<div class="chain-adjust-conflict-summary"><b>发现${issues.length}项冲突</b><span>${issues.map((issue) => F(issue)).join("；")}</span></div>`, () => true, "知道了");
    e("modalCancel").style.display = "none";
  }
  function xinlanOverviewSaveInlineAdjust(schemeId) {
    const scheme = Vt(schemeId), panel = document.querySelector(`[data-inline-adjust-panel="${schemeId}"]`);
    if (!scheme || !panel) return false;
    const reason = String(panel.querySelector("[data-inline-adjust-reason]")?.value || "").trim();
    if (!reason) return void he("请填写链路调整原因", "danger");
    const plans = xinlanOverviewAdjustPlans(scheme), before = overviewInlineAdjustBefore || new Map(plans.map((plan) => [plan.id, xinlanGanttSnapshot(plan)])), changed = [], drafts = {};
    plans.forEach((plan) => {
      const workshop = panel.querySelector(`[data-inline-adjust-workshop="${plan.id}"]`)?.value || plan.workshop || "", machine = panel.querySelector(`[data-inline-adjust-machine="${plan.id}"]`)?.value || plan.machine || "", startValue = panel.querySelector(`[data-inline-adjust-start="${plan.id}"]`)?.value || "", reedSpec = panel.querySelector(`[data-inline-repair-reed-spec="${plan.id}"]`)?.value || "", beam = panel.querySelector(`[data-inline-repair-beam="${plan.id}"]`)?.value || "";
      if (machine && !xinlanMachineCompatible(plan, me(machine))) return;
      plan.workshop = workshop; plan.machine = machine; if (reedSpec) plan.manualReedSpec = reedSpec; if (beam) plan.beam = beam;
      if (startValue) { const start = new Date(startValue); if (!Number.isNaN(start.getTime())) { plan.start = `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, "0")}-${String(start.getDate()).padStart(2, "0")}`; plan.ganttStartAt = `${plan.start} ${String(start.getHours()).padStart(2, "0")}:${String(start.getMinutes()).padStart(2, "0")}`; } }
      plan.conflict = xinlanGanttMachineConflict(plan); drafts[plan.id] = { workshop: plan.workshop, machine: plan.machine, start: plan.start || "", ganttStartAt: plan.ganttStartAt || "", beam: plan.beam || "", reedSpec: plan.manualReedSpec || "" };
      if (JSON.stringify(before.get(plan.id)) !== JSON.stringify(xinlanGanttSnapshot(plan))) changed.push(plan);
    });
    const hardIssues = changed.flatMap((plan) => [plan.conflict ? `${plan.order}/${plan.id} 存在设备时窗冲突` : "", plan.machine && !xinlanMachineCompatible(plan, me(plan.machine)) ? `${plan.order}/${plan.id} 与目标设备能力或车间不匹配` : ""]).filter(Boolean);
    if (hardIssues.length) { changed.forEach((plan) => xinlanRestoreGanttState(plan, before.get(plan.id))); return xinlanOverviewShowAdjustIssues(schemeId, hardIssues); }
    if (!changed.length && !scheme.overviewAdjustmentDraft) { xinlanOverviewDiscardInlineAdjust(); Fe(); ce(); return false; }
    const at = xinlanExecutionNow();
    scheme.overviewAdjustmentDraft = { reason, savedAt: at, plans: drafts };
    (scheme.chains || []).forEach((chain) => { chain.overviewAdjustmentDraft = scheme.overviewAdjustmentDraft; });
    const affectedChains = [...new Set(changed.map((plan) => xinlanGanttFindChain(plan.id)).filter(Boolean))];
    affectedChains.forEach((chain) => xinlanRefreshChainAfterGantt(chain, changed, at));
    xinlanOverviewMarkTrialDraft(scheme, changed, at);
    const affectedSchemeIds = [...new Set(affectedChains.map((chain) => Ft(chain)).filter(Boolean))];
    overviewInlineAdjustSchemeId = ""; overviewInlineAdjustBefore = null; overviewInlineAdjustDraft = null; Fe(); ce(affectedSchemeIds);
    return xinlanRunOverviewOrderRecalculation(changed.map((plan) => plan.id), affectedSchemeIds).then(() => { he("链路调整已保存并重新校验", "success"); });
  }
  function xinlanCommitLinkageAdjustment(schemeId) {
    return xinlanOverviewSaveInlineAdjust(schemeId);
  }
  function sa(t, a = "relation") {
    const s = Vt(t);
    if (!s) return;
    const i = (function (e) {
      const t = zt(e),
        a = ta(e);
      return `<div class="linked-chain-box"><div class="scheme-group-title"><strong>${e.order} · ${F(e.product)} · ${F(e.displayColor ?? e.color)}</strong></div><div class="scheme-group-summary"><div class="node-detail-card"><span>方案总量</span><b>${e.qty.toLocaleString()}米</b></div><div class="node-detail-card"><span>现货分配</span><b>${t.known ? t.stockAllocatedKg.toLocaleString() + "kg" : "待同步"}</b></div><div class="node-detail-card"><span>采购保障量</span><b>${t.known ? t.inTransitKg.toLocaleString() + "kg" : "待同步"}</b></div><div class="node-detail-card"><span>纱线总需求</span><b>${t.demandKg.toLocaleString()}kg</b></div><div class="node-detail-card"><span>联动进度</span><b>${a.done}/${a.total}批次</b></div></div></div>`;
    })(s);
    let n = "方案链路详情",
      d = "";
    if ("yarn" === a) {
      n = "方案纱线需求与占用明细";
      const allocation = xinlanYarnAllocation();
      // 分组键必须是链路涉及的**全部**原纱：只取 xinlanYarnBase 的主纱键会让第二种纱
      // 整节不渲染（明细显示 720kg、采购抽屉显示 1,119.912kg 就是这么来的）。
      const yarnKeys = [
        ...new Set(
          s.chains.flatMap((chain) =>
            xinlanYarnMaterialBases(xinlanYarnBase(chain)).map((base) => base.key),
          ),
        ),
      ];
      const schemeRows = s.chains
        .map((chain) => {
          const result = St(chain);
          return `<tr><td><b>${F(xinlanChainBatchNo(chain))}</b></td><td>${chain.due.replaceAll("-", "/")}<div class="material-source yarn-allocation-use-time">预计用纱 ${xinlanYarnUseTimeHtml(result.estimatedUseAt)}</div></td><td><b>${F(result.spec)}</b><div class="material-source">${F(result.supplier)} · 技术工艺卡</div></td><td>${result.demandKg.toLocaleString()}kg</td><td>${result.known ? result.stockAllocatedKg.toLocaleString() + "kg" : "待同步"}</td><td>${result.known ? result.inTransitKg.toLocaleString() + "kg" : "待同步"}</td><td>${result.inTransitKg ? `${F(result.etaAt).replaceAll("-", "/")}<div class="material-source">${result.transitAllocations.map((row) => F(row.poNo)).join("、")}</div>` : "—"}</td><td>${result.known ? result.availableKg.toLocaleString() + "kg" : "—"}<div class="material-source">即时现货缺口 ${result.known ? result.shortage.toLocaleString() + "kg" : "—"}</div><div class="material-source ${result.supplyShortage ? "allocation-shortage" : ""}">采购保障后净缺口 ${result.known ? result.supplyShortage.toLocaleString() + "kg" : "—"}</div></td><td><span class="allocation-type ${result.formal ? "formal" : result.shortage ? "short" : "rolling"}">${F(result.allocationType || "待同步")}</span><div class="material-source">顺位 ${result.rank || "—"}</div></td><td><span class="linkage-status ${result.className}">${result.status}</span></td></tr>`;
        })
        .join("");
      const allocationSections = yarnKeys
        .map((key) => {
          const pool = allocation.pools.get(key);
          if (!pool) return "";
          const transitText = pool.transitLots.length
            ? pool.transitLots
                .map(
                  (lot) =>
                    `${F(lot.id)} · ${lot.qtyKg.toLocaleString()}kg · ${F(lot.etaAt).replaceAll("-", "/")} · ${F(lot.supplierStatus)}`,
                )
                .join("；")
            : "无采购待到";
          return `<section class="yarn-allocation-section"><div class="yarn-allocation-head"><div><b>${F(pool.spec)}</b><span>${F(pool.supplier)}</span></div><div class="yarn-pool-metrics"><span>即时可用现货 <b>${pool.initialStockKg.toLocaleString()}kg</b></span><span>采购待到 <b>${pool.initialTransitKg.toLocaleString()}kg</b></span><span>分配后现货 <b>${pool.remainingKg.toLocaleString()}kg</b></span></div></div><div class="yarn-transit-summary"><b>采购计划到货：</b>${transitText}</div><div class="resource-table-wrap"><table class="scheme-detail-table yarn-allocation-table"><thead><tr><th>顺位</th><th>链路号·批次号</th><th>生产订单</th><th>交期 / 预计用纱</th><th>需求</th><th>现货分配</th><th>提前预支</th><th>计划到货</th><th>分配后现货</th><th>采购保障后净缺口 / 结论</th></tr></thead><tbody>${xinlanYarnAllocationDisplayRows(pool.rows).map((row) => `<tr class="${row.schemeIds.includes(s.id) ? "yarn-allocation-current" : ""}"><td>${row.rank}</td><td>${xinlanAllocationChainCell(row)}</td><td>${F(row.order)}</td><td>${row.due.replaceAll("-", "/")}<div class="material-source yarn-allocation-use-time">${xinlanYarnUseTimeHtml(row.estimatedUseAt)}</div></td><td>${row.demandKg.toLocaleString()}kg</td><td>${row.stockAllocatedKg.toLocaleString()}kg</td><td>${row.transitAllocatedKg.toLocaleString()}kg</td><td>${row.transitAllocatedKg ? `${F(row.transitEtaAt).replaceAll("-", "/")}<div class="material-source">${row.transitAllocations.map((item) => F(item.poNo)).join("、")}</div>` : "—"}</td><td>${row.stockAfterKg.toLocaleString()}kg<div class="material-source">即时现货缺口 ${row.spotShortageKg.toLocaleString()}kg</div></td><td class="${row.shortageKg ? "allocation-shortage" : ""}">${row.shortageKg.toLocaleString()}kg<div class="material-source"><span class="linkage-status ${row.className}">${F(row.status)}</span></div></td></tr>`).join("")}</tbody></table></div></section>`;
        })
        .join("");

      const snapshotKey = "xinlanYarnAllocationSnapshotV2";
      let previousSnapshot = {};
      try {
        previousSnapshot = JSON.parse(k(snapshotKey, "{}")) || {};
      } catch (err) {
        previousSnapshot = {};
      }
      // 审计基线按**链路级汇总**存：原来遍历各池写 row.chainId，一条链路进多个物料池时
      // 后一个池会覆盖前一个，对比出来的变化是随机某一种纱的数字。
      const currentSnapshot = {};
      allocation.allocations.forEach((row, chainId) => {
        currentSnapshot[chainId] = {
          rank: row.rank,
          allocatedKg: row.allocatedKg,
          stockAllocatedKg: row.stockAllocatedKg,
          transitAllocatedKg: row.transitAllocatedKg,
          shortageKg: row.shortageKg,
          due: row.due,
          priority: row.priority,
          formal: row.formal,
        };
      });
      const now = new Date();
      const pad = (value) => String(value).padStart(2, "0");
      const measureAt = `${now.getFullYear()}/${pad(now.getMonth() + 1)}/${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
      const version = `YARN-ALLOC-${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
      const inventorySyncAt = k(
        "xinlanYarnInventorySyncAt",
        "—",
      );
      const auditRows = s.chains
        .map((chain) => {
          const row = allocation.allocations.get(chain.id);
          if (!row) return "";
          const previous = previousSnapshot[chain.id];
          if (!previous) return "";
          let trigger = "首次建立对比基线",
            change = "当前顺位、分配量和缺口已记录，后续重算将自动比较变化。",
            changeClass = "base";
          if (previous) {
            const rankDiff = row.rank - previous.rank,
              allocatedDiff = row.allocatedKg - previous.allocatedKg,
              shortageDiff = row.shortageKg - previous.shortageKg;
            if (row.due !== previous.due)
              trigger = `交期由 ${String(previous.due).replaceAll("-", "/")} 调整为 ${row.due.replaceAll("-", "/")}`;
            else if (row.priority !== previous.priority)
              trigger = `优先级由 P${previous.priority} 调整为 P${row.priority}`;
            else if (row.formal !== previous.formal)
              trigger = row.formal
                ? "测算占用转为正式占用"
                : "正式占用状态释放";
            else if (allocatedDiff || shortageDiff || rankDiff)
              trigger = "库存或前序链路占用发生变化";
            else return "";
            const parts = [];
            parts.push(
              rankDiff === 0
                ? `顺位保持第 ${row.rank} 位`
                : `顺位由第 ${previous.rank} 位变为第 ${row.rank} 位`,
            );
            parts.push(
              allocatedDiff === 0
                ? `分配量保持 ${row.allocatedKg.toLocaleString()}kg`
                : `分配量${allocatedDiff > 0 ? "增加" : "减少"} ${Math.abs(allocatedDiff).toLocaleString()}kg`,
            );
            parts.push(
              shortageDiff === 0
                ? `缺口保持 ${row.shortageKg.toLocaleString()}kg`
                : `缺口${shortageDiff > 0 ? "增加" : "减少"} ${Math.abs(shortageDiff).toLocaleString()}kg`,
            );
            change = parts.join("；") + "。";
            changeClass =
              shortageDiff > 0 || allocatedDiff < 0
                ? "bad"
                : shortageDiff < 0 || allocatedDiff > 0
                  ? "good"
                  : "stable";
          }
          return `<div class="yarn-change-item ${changeClass}"><div class="yarn-change-main"><b>${F(xinlanChainBatchNo(chain))}</b><span>${F(trigger)}</span></div><div class="yarn-change-result">${F(change)}</div></div>`;
        })
        .join("") || `<div class="yarn-change-item stable"><div class="yarn-change-main"><b>本次无分配变化</b><span>顺位、现货、采购保障量与缺口均保持不变</span></div></div>`;
      w(snapshotKey, JSON.stringify(currentSnapshot));
      w("xinlanYarnLastMeasureAt", measureAt);
      w("xinlanYarnAllocationVersion", version);
      const auditPanel = `<section class="yarn-audit-panel"><div class="yarn-audit-head"><div><b>数据更新时间与本次滚动测算记录</b><span>用于判断当前结果是否基于最新库存，并追踪交期、优先级或占用变化造成的影响。</span></div><span class="yarn-version-tag">${version}</span></div><div class="yarn-audit-grid"><div><span>库存最后同步</span><b>${F(inventorySyncAt)}</b><small>来源：WMS / ERP库存接口</small></div><div><span>本次滚动测算</span><b>${F(measureAt)}</b><small>规则：正式排产/锁定优先；其余链路按优先级与最迟到仓时间分配现货和采购保障</small></div><div><span>当前方案</span><b>${F(s.id)}</b><small>${s.chains.length}个批次参与测算</small></div><div><span>测算触发</span><b>明细打开自动复核</b><small>库存、交期、优先级或占用变化均会触发重算</small></div></div><div class="yarn-change-title">本次测算变化</div><div class="yarn-change-list">${auditRows}</div></section>`;

      d = `<div class="chain-selection-note"><b>滚动分配规则：</b>正式排产/锁定优先；其余链路按排产优先级降序、最迟到仓时间正序，使用当前净可用现货及计划到货不晚于最迟到仓时间的采购保障量。联动排产确定染色时窗后，再按最迟到仓时间二次校验。</div><div class="yarn-allocation-title">同规格原纱全局占用顺序 <span class="resource-table-note">当前方案行已高亮</span></div>${allocationSections}${auditPanel}<div class="review-rule"><b>说明：</b>只有已有采购单且维护了分批计划到货的采购待到，且计划到货不晚于本链路最迟到仓时间，才进入联动前测算；联动排产后若计划到货晚于最迟实际到仓时间，仍允许正式排产，但标记红色物料风险并持续跟踪。</div>`;
    } else if ("dye" === a) {
      n = "染色任务组详情";
      d = `${i}<div style="overflow:auto"><table class="scheme-detail-table"><thead><tr><th>染色任务</th><th>来源批次</th><th>数量</th><th>工艺类型</th><th>固定/推荐产线</th><th>计划时窗</th><th>状态</th></tr></thead><tbody>${s.dyes.map((e) => `<tr><td>${e.id}</td><td>${xinlanBatchDisplay(e.batchNo || e.split || "—", !0)}</td><td>${e.qty.toLocaleString()}米</td><td>${"fixed" === e.deviceMode ? "固定工艺" : "非固定工艺"}</td><td>${F(xinlanDeviceText(e))}</td><td>${e.start ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(e))} 至 ${xinlanFormatGanttDateTime(xinlanGanttEndDate(e))}` : "联动排产时计算"}</td><td>${J(e)}</td></tr>`).join("")}</tbody></table></div>`;
    } else if ("beam" === a) {
      n = "织造资源需求与交接详情";
      d = `<div class="resource-handover-list">${s.chains
        .map((chain) => {
          const weaves = xinlanChainWeaves(chain),
            weave = weaves[0] || null,
            reed = xinlanReedHandoverInfo(weave, chain, s),
            conflictRows = reed.conflicts?.length
              ? reed.conflicts.map((row) => `<tr><td>${F(row.order)}</td><td>${F(row.batchNo)}</td><td>${F(row.machine)}</td><td>${F(row.window?.startText || "—")}</td><td>${F(row.window?.releaseText || "—")}</td><td>占用1把</td></tr>`).join("")
              : `<tr><td colspan="6" class="reed-candidate-empty">目标时窗内暂无其他正式钢筘预占。</td></tr>`;
          return `<section class="resource-handover-chain"><div class="resource-handover-head"><div><b>${F(chain.id)} · ${F(xinlanChainBatchNo(chain))}</b><span>${F(chain.order)} · 共享染色${Number(xinlanExecutionQty(chain)).toLocaleString()}米 · ${weaves.length}条织造分支</span></div><span class="linkage-status ${reed.className}">${F(reed.status)}</span></div><div class="resource-handover-summary"><div><span>织轴需求单</span><b>${F(chain.beamDemandId)}</b><small>需求 ${Number(chain.beamQty || 0)}轴</small></div><div><span>最晚到位 / 交接</span><b>${xinlanChainPlanned(chain) ? F(chain.beamNeedAt) : "待正式排产倒算"}</b><small>${xinlanChainPlanned(chain) ? `交接 ${F(chain.handover)} · ${null == chain.buffer ? "缓冲待计算" : chain.buffer < 0 ? `晚到${Math.abs(chain.buffer)}小时` : `缓冲${chain.buffer}小时`}` : "交接待染色排产后计算"}</small></div><div><span>钢筘规格</span><b>${F(reed.requiredSpec)}</b><small>来源：${F(reed.specSource)}</small></div><div><span>需求 / 时窗可用</span><b>${reed.requiredQty}把 / ${reed.available}把</b><small>${reed.external ? "外协不占厂内钢筘" : `库存${reed.total}把 · 在机${reed.inMachine}把 · 正式预占${reed.plannedOccupied}把${reed.shortage ? ` · 缺口${reed.shortage}把` : ""}`}</small></div></div><div class="resource-table-wrap"><div class="resource-table-title">钢筘时窗占用 <span class="resource-table-note">占用范围：穿综开始 → 织造完成/实际下机 → 周转缓冲结束</span></div><table class="scheme-detail-table reed-candidate-table"><thead><tr><th>订单</th><th>批次</th><th>织机</th><th>占用开始</th><th>预计释放</th><th>占用</th></tr></thead><tbody>${conflictRows}</tbody></table></div>${reed.shortage ? `<div class="resource-rule danger"><b>硬阻断：</b>钢筘缺口${reed.shortage}把。可调整织造时窗、拆批错峰或建议采购${reed.shortage}把；建议最晚到货${F(reed.purchaseLatestAt)}。</div>` : `<div class="resource-rule info"><b>锁定规则：</b>正式排产按钢筘规格数量形成时窗预占；撤销排产、更换织机或调整时窗时释放旧预占并重新计算；实际下机反馈后按全局周转缓冲释放。</div>`}</section>`;
        })
        .join("")}</div>`;
    } else if ("weave" === a) {
      n = "织造任务组详情";
      d = `${i}<div style="overflow:auto"><table class="scheme-detail-table"><thead><tr><th>织造任务</th><th>来源批次</th><th>数量</th><th>工艺类型</th><th>固定/推荐织机</th><th>钢筘</th><th>计划时窗</th><th>状态</th></tr></thead><tbody>${s.weaves.map((e) => `<tr><td>${e.id}</td><td>${xinlanBatchDisplay(e.batchNo || e.split || "—", !0)}</td><td>${e.qty.toLocaleString()}米</td><td>${"fixed" === e.deviceMode ? "固定工艺" : "非固定工艺"}</td><td>${F(xinlanDeviceText(e))}</td><td>${F(U(e).ready ? `${U(e).spec} · 时窗可用${U(e).windowAvailable}把` : U(e).resultText)}</td><td>${e.start ? `${xinlanFormatGanttDateTime(xinlanGanttStartDate(e))} 至 ${xinlanFormatGanttDateTime(xinlanGanttEndDate(e))}` : "联动排产时计算"}</td><td>${J(e)}</td></tr>`).join("")}</tbody></table></div>`;
    } else if ("conclusion" === a) {
      n = "方案级排产结论";
      const precheck = xinlanSchemeFormalReadinessCheck(s),
        conclusion = xinlanSchemeFormalConclusion(s, precheck),
        schemeQty = s.chains.reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0),
        linkedQty = s.chains
          .filter((chain) => xinlanChainPlanned(chain))
          .reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0),
        pendingQty = Math.max(0, schemeQty - linkedQty),
        linkedCount = s.chains.filter((chain) => xinlanChainPlanned(chain)).length,
        allLinked = linkedCount === s.chains.length && pendingQty === 0,
        linkedTasks = s.chains
          .filter((chain) => xinlanChainPlanned(chain))
          .flatMap((chain) => xinlanChainTasks(chain))
          .filter((plan) => plan?.start),
        deliveryTiming = xinlanSchemeDeliveryTiming(linkedTasks, s.due),
        partialFinish = deliveryTiming.finishText,
        wholeFinish = allLinked ? partialFinish : "待剩余批次排产后确定",
        dueBuffer = allLinked && partialFinish !== "—"
          ? deliveryTiming.buffer
          : null,
        runIds = [...new Set(s.chains.flatMap((chain) => [chain.linkedScheduleRunId, chain.lastGlobalRunId]).filter(Boolean))],
        statusClass = conclusion.className,
        statusText = conclusion.text;
      // 运行与资源占用记录仅在正式排产形成资源硬占用后显示。
      // 待排产、仅完成方案确认或仅存在检查结果的批次不生成运行记录。
      const scheduledAuditChains = s.chains
        .filter((chain) => xinlanChainPlanned(chain))
        .sort((left, right) => xinlanBatchSequence(left) - xinlanBatchSequence(right)),
        schemeAuditRows = scheduledAuditChains
          .map((chain, index) => {
            const chainRunId = chain.linkedScheduleRunId || chain.lastGlobalRunId || `RUN-${String(chain.id || "").replace(/\D/g, "").slice(-8) || String(index + 1).padStart(8, "0")}`,
              chainYarn = St(chain),
              resultText = chain.mesDispatched || chain.published
                ? xinlanChainLifecycleText(chain).title
                : "正式排产成功",
              resultClass = "ok",
              priorityTrace = chain.apsPriorityTrace,
              policyAudit = priorityTrace
                ? `；规则排序 第${priorityTrace.rank}位 / 综合分 ${priorityTrace.score}；规则版本 ${chain.apsPolicyVersion || "默认规则"}`
                : chain.apsPolicyVersion
                  ? `；规则版本 ${chain.apsPolicyVersion}`
                  : "",
              resourceText = `原纱 ${Number(chainYarn.demandKg || 0).toLocaleString()}kg；染色任务 ${chain.dyeIds.length}项；织轴 ${Number(chain.beamQty || 0)}轴；织机 ${xinlanChainWeaves(chain).length}台；钢筘 ${F(xinlanChainWeaves(chain).map((plan) => U(plan, chain)?.spec || "规格待维护").join("、"))}${policyAudit}`,
              runTime = chain.linkedScheduledAt || chain.formalScheduledAt || (chain.mesDispatched ? chain.publishedAt : "") || "—",
              operator = chain.linkedScheduledBy || chain.formalScheduledBy || xinlanCurrentGanttUser();
            return `<div class="scheme-audit-record" role="row"><span class="audit-time">${F(runTime)}</span><b class="audit-run">${F(chainRunId)}</b><span class="audit-batch">${F(chain.conclusionTitle || xinlanChainBatchNo(chain))}</span><span class="audit-result ${resultClass}">${F(resultText)}</span><span class="audit-resource">${F(resourceText)}</span><span class="audit-operator">${F(operator)}</span></div>`;
          })
          .join(""),
        schemeAuditSection = schemeAuditRows
          ? `<div class="section-title">运行与资源占用记录</div><div class="scheme-audit-table" role="table" aria-label="运行与资源占用记录"><div class="scheme-audit-header" role="row"><span>运行时间</span><span>运行编号</span><span>生产批次</span><span>运行结果</span><span>资源占用 / 处理记录</span><span>操作人</span></div><div class="scheme-audit-list" role="rowgroup">${schemeAuditRows}</div></div>`
          : "";
      const conclusionRows = xinlanConclusionChainGroups(precheck.rows, A);
      const precheckTabs = conclusionRows
        .map(({ chain, result }, index) => {
          const summary = xinlanFormalPrecheckSummary(chain, result),
            tabClass = summary.className, tabText = summary.tabText;
          return `<button class="conclusion-batch-tab ${index === 0 ? "active" : ""} ${tabClass}" type="button" data-conclusion-batch-tab="${index}"><b>${F(chain.conclusionTitle || xinlanChainBatchNo(chain))}</b><span>${tabText}</span></button>`;
        })
        .join("");
      const precheckPanes = conclusionRows
        .map(({ chain, result }, index) => {
          const contribution = xinlanOrderContributionQty(chain),
            executionQty = xinlanExecutionQty(chain),
            summary = xinlanFormalPrecheckSummary(chain, result),
            summaryClass = summary.className, summaryText = summary.text,
            listRows = xinlanConclusionDisplayChecks(result.checks).map((item) => {
              const cascade = Boolean(item.cascade);
              const conclusionText = cascade ? "连带" : item.state === "ok" ? "通过" : item.state === "warn" ? "风险" : "阻断";
              const constraintKind = item.displayLevel === "soft" ? "优化风险" : "硬约束";
      const action = item.state === "ok" || cascade ? "—" : `<button class="conclusion-repair-action" type="button" data-conclusion-adjust-chain="${F(item.conclusionChainId || chain.id)}">调整链路</button>`;
      return `<tr class="conclusion-check-row ${item.state}${cascade ? " cascade" : ""}"><td><span class="constraint-kind ${item.displayLevel === "soft" ? "soft" : "hard"}">${constraintKind}</span></td><td><b>${F(item.label)}</b></td><td><span class="linkage-status ${cascade ? "warn" : item.state}">${conclusionText}</span></td><td>${F(xinlanConclusionCheckPresentation(item).status)}</td><td>${xinlanConclusionCheckDetailHtml(item)}</td><td>${action}</td></tr>`;
            }).join("");
      return `<section class="conclusion-batch-pane ${index === 0 ? "active" : ""}" data-conclusion-batch-pane="${index}"><div class="conclusion-batch-summary ${summaryClass}"><div><b>${F(chain.conclusionTitle ? `${xinlanChainDisplayId(chain)} · ${chain.conclusionTitle}` : xinlanChainBatchNo(chain))}</b><span>${F(chain.batchType || "生产批次")} · 本订单${contribution.toLocaleString()}米${executionQty !== contribution ? ` · 共享执行${executionQty.toLocaleString()}米` : ""}</span></div><strong>${summaryText}</strong></div><div class="conclusion-check-list-wrap"><table class="scheme-detail-table conclusion-check-list-table"><thead><tr><th>规则层级</th><th>检查项</th><th>结论</th><th>当前数据</th><th>判断说明</th><th>处理</th></tr></thead><tbody>${listRows}</tbody></table></div></section>`;
        })
        .join("");
      const orderedResultChains = xinlanConclusionChainGroups(s.chains.map(chain => ({ chain, result: { checks: [], runnable: true, ready: true } })), A).map(row => row.chain).sort(
          (x, y) => xinlanBatchSequence(x) - xinlanBatchSequence(y),
        ),
        resultTabs = orderedResultChains
          .map((chain, index) => {
            const state = chain.formalScheduleException
                ? (chain.formalScheduleException.category || "正式排产阻断")
                : chain.published || chain.linkedScheduled
                  ? xinlanChainLifecycleText(chain).title
                  : "待排",
              stateClass = chain.formalScheduleException
                ? "bad"
                : xinlanChainPlanned(chain)
                  ? "ok"
                  : "warn";
            return `<button class="batch-result-tab ${index === 0 ? "active" : ""} ${stateClass}" type="button" data-result-batch-tab="${index}"><b>${F(chain.conclusionTitle || xinlanChainBatchNo(chain))}</b><span>${state}</span></button>`;
          })
          .join(""),
        xinlanCandidateBang = (label, rows) => {
          const cleanRows = (rows || []).filter(Boolean);
          if (!cleanRows.length) return "";
          return `<span class="candidate-inline-tip" tabindex="0" aria-label="${F(label)}完整列表"><span class="candidate-inline-mark" aria-hidden="true">!</span><span class="candidate-inline-panel"><b>${F(label)}</b>${cleanRows.map((row, rowIndex) => `<em><i>${rowIndex + 1}</i>${F(row)}</em>`).join("")}</span></span>`;
        },
        resultPanes = orderedResultChains
          .map((chain, index) => {
            const dyes = chain.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean),
              weaves = xinlanChainWeaves(chain),
              resourceGroups = xinlanWeavingResourceGroups(chain.conclusionMembers ? { chains: chain.conclusionMembers } : chain, s),
              resourceGroupsHtml = xinlanConclusionResourceGroupsHtml(resourceGroups),
              weave = weaves[0] || null,
              planned = xinlanChainPlanned(chain),
              yarn = St(chain),
              yarnInfo = xinlanYarnCardInfo(yarn, planned),
              yarnLatestAt = xinlanYarnCardLatestAt(yarn, planned, xinlanChainWarpingWindow(chain).preparationStart),
              contribution = xinlanOrderContributionQty(chain),
              executionQty = xinlanExecutionQty(chain),
              formalIssue = chain.formalScheduleException,
              state = formalIssue ? (formalIssue.category || "正式排产阻断") : xinlanChainLifecycleText(chain).title,
              stateClass = formalIssue ? "bad" : xinlanChainPlanned(chain) ? "ok" : "warn",
              dyeBlocks = dyes.length
                ? dyes.length > 1
                  ? `<div class="dye-task-tab-shell scheme-resource-tab-shell" data-dye-task-tab-shell="${F(chain.id)}"><div class="dye-task-tab-list scheme-resource-tabs" role="tablist" aria-label="染色任务切换">${dyes.map((plan, taskIndex) => `<button class="dye-task-tab scheme-resource-tab ${taskIndex === 0 ? "active" : ""}" type="button" role="tab" aria-selected="${taskIndex === 0 ? "true" : "false"}" data-dye-task-tab="${taskIndex}" title="${F(plan?.id || `染色任务${taskIndex + 1}`)}">${F(plan?.id || `染色任务${taskIndex + 1}`)}</button>`).join("")}</div><div class="dye-task-tab-content">${dyes.map((plan, taskIndex) => `<div class="dye-task-tab-pane ${taskIndex === 0 ? "active" : ""}" role="tabpanel" data-dye-task-tab-pane="${taskIndex}">${xinlanConclusionTaskCardHtml(plan, chain, "dye")}</div>`).join("")}</div></div>`
                  : xinlanConclusionTaskCardHtml(dyes[0], chain, "dye")
                : `<div class="batch-result-task empty"><b>染色任务待生成</b><span>产线、任务时窗、染色量与预计工时将在正式排产时生成</span></div>`,
              weaveBlock = weaves.length
                ? weaves.length > 1
                  ? `<div class="weave-task-tab-shell" data-weave-task-tab-shell="${F(chain.id)}"><div class="weave-task-tab-list" role="tablist" aria-label="织造任务切换">${weaves.map((branch, taskIndex) => `<button class="weave-task-tab ${taskIndex === 0 ? "active" : ""}" type="button" role="tab" aria-selected="${taskIndex === 0 ? "true" : "false"}" data-weave-task-tab="${taskIndex}" title="${F(branch?.id || `织造任务${taskIndex + 1}`)}">${F(branch?.id || `织造任务${taskIndex + 1}`)}</button>`).join("")}</div><div class="weave-task-tab-content">${weaves.map((branch, taskIndex) => `<div class="weave-task-tab-pane ${taskIndex === 0 ? "active" : ""}" role="tabpanel" data-weave-task-tab-pane="${taskIndex}">${xinlanConclusionTaskCardHtml(branch, chain, "weave")}</div>`).join("")}</div></div>`
                  : weaves.map((branch) => xinlanConclusionTaskCardHtml(branch, chain, "weave")).join("")
                : `<div class="batch-result-task empty"><b>织造任务待生成</b><span>织机、任务时窗、织造量与预计工时将在正式排产时生成</span></div>`,
              beamCodes = [...new Set(dyes.flatMap((plan) => ue(plan).codes || []))],
              reeds = weaves.map((branch) => xinlanReedHandoverInfo(branch, chain, s)),
              reed = reeds[0] || xinlanReedHandoverInfo(null, chain, s),
              reedRequiredQty = reeds.reduce((sum, row) => sum + Number(row.requiredQty || 0), 0),
              reedReadyQty = reeds.reduce((sum, row) => sum + (row.ready ? Number(row.requiredQty || 1) : 0), 0),
              reedCandidateRows = reeds.flatMap((row) => (row.candidates || []).map((candidate) => `${row.plan?.id || "织造任务"}：${candidate.code} · ${candidate.spec}（${candidate.location} · ${candidate.status}）`)),
              reedAssignedCodes = [...new Set(reeds.map((row) => row.assignedCode).filter(Boolean))],
              latestWeave = weaves.filter((branch) => branch.start).sort((left, right) => String(K(right)).localeCompare(String(K(left))))[0] || weave,
              dueMeasurement = planned ? xinlanBatchDueMeasurement(chain, latestWeave) : null,
              finish = planned ? dueMeasurement.finish : "正式排产后倒算",
              qtyText = executionQty !== contribution
                ? `本订单 ${contribution.toLocaleString()}米 · 共享执行 ${executionQty.toLocaleString()}米`
                : `本订单 ${contribution.toLocaleString()}米`,
              dueBufferText = planned ? dueMeasurement.dueText : "交期可行性待正式排产校验",
              dueResultClass = planned ? dueMeasurement.dueClass : "pending",
              // 资源组变红有两种原因：硬缺资源（轴/钢筘不可用）与时间不足（交接晚到）。
              // 两者都不能再显示「可按时交接」，但结论措辞要能区分，否则计划员会去查错方向。
              resourceHardBlocked = resourceGroups.some((group) => group.hasMissingResource || Number(group.beamShortage || 0) > 0),
              resourceLate = resourceGroups.some((group) => group.late),
              resourceHeaderClass = resourceHardBlocked || resourceLate
                ? "bad"
                : resourceGroups.length && resourceGroups.every((group) => group.className === "ok")
                  ? "ok"
                  : "warn",
              resourceHeaderText = resourceHardBlocked
                ? "存在资源阻断"
                : resourceLate
                  ? `交接时间不足${Math.max(...resourceGroups.map((group) => Number(group.lateHours || 0)))}小时`
                  : resourceGroups.length && resourceGroups.every((group) => group.className === "ok")
                    ? "可按时交接"
                    : "待正式排产";
            return `<section class="batch-result-pane ${index === 0 ? "active" : ""}" data-result-batch-pane="${index}"><div class="batch-result-head"><div><b>${F(chain.conclusionTitle ? `${xinlanChainDisplayId(chain)} · ${chain.conclusionTitle}` : xinlanChainBatchNo(chain))}</b><span>${F(chain.batchType || "生产批次")} · ${qtyText}</span></div><span class="linkage-status ${stateClass}">${F(state)}</span></div><div class="batch-result-flow"><article class="batch-result-stage yarn"><div class="batch-result-stage-head"><span>01</span><b>原纱齐套</b><em class="${yarn.className}">${F(yarn.status)}</em></div><div class="batch-result-stage-body batch-yarn-stage-body"><strong>${F(yarn.spec || "原纱规格待维护")}</strong><div class="batch-yarn-metrics"><span><i>需求原纱</i><b>${yarn.specCount || 1}种 · ${Number(yarn.demandKg || 0).toLocaleString()}kg</b></span><span><i>现货可用</i><b>${yarn.known ? Number(yarn.stockAllocatedKg || 0).toLocaleString() + "kg" : "待同步"}</b></span><span><i>采购保障</i><b>${yarn.known ? Number((yarn.purchaseGuardKg ?? yarn.inTransitKg) || 0).toLocaleString() + "kg" : "待同步"}</b></span><span class="${Number(yarn.shortage || 0) ? "bad" : "ok"}"><i>现货缺口</i><b>${yarn.known ? Number(yarn.shortage || 0).toLocaleString() + "kg" : "—"}</b></span></div><p class="batch-yarn-deadline">最迟到仓：${F(yarnLatestAt)}</p><p class="batch-yarn-conclusion ${yarn.className}" title="${F(yarnInfo.conclusion)}">结论：${F(yarnInfo.conclusion)}</p><button class="batch-yarn-bridge" type="button" data-chain-yarn-warning="${chain.id}" title="进入纱线库存预警并定位当前批次原纱需求"><span>${F(yarnInfo.footer)}</span><b>${F(yarnInfo.action)} →</b></button></div></article>${xinlanConclusionPrerequisiteStageHtml(chain)}<article class="batch-result-stage dye"><div class="batch-result-stage-head"><span>03</span><b>${planned ? "染色任务与时窗" : "染色任务（正式排产后计算时窗）"}</b></div><div class="batch-result-stage-body task-list">${dyeBlocks}</div></article><article class="batch-result-stage beam"><div class="batch-result-stage-head"><span>04</span><b>织造资源需求与交接</b><em class="${resourceHeaderClass}">${resourceHeaderText}</em></div><div class="batch-result-stage-body resource-pair resource-group-pair">${resourceGroupsHtml}</div></article><article class="batch-result-stage weave"><div class="batch-result-stage-head"><span>05</span><b>${planned ? "织造任务与时窗" : "织造任务（正式排产后计算时窗）"}</b></div><div class="batch-result-stage-body task-list">${weaveBlock}</div></article></div><div class="batch-result-outcome"><div><span>预计完工</span><b>${finish}</b></div><div><span>客户交期</span><b>${F(chain.due).replaceAll("-", "/")}</b></div><div><span>交期判断</span><b class="${dueResultClass}">${F(dueBufferText)}</b></div><div class="batch-result-final"><span>批次结论</span><b class="${stateClass}">${F(state)}</b></div></div></section>`;
          })
          .join("");
      const xinlanFormalEvidenceTableHtml = (columns, rows, emptyText = "暂无可追溯占用记录") => {
        const safeRows = Array.isArray(rows) ? rows : [];
        if (!safeRows.length) return `<p class="formal-evidence-empty">${F(emptyText)}</p>`;
        const renderRows = (items) => items.map((row) => `<tr>${columns.map((column) => `<td data-label="${F(column.label)}">${F(row[column.key] ?? "—")}</td>`).join("")}</tr>`).join("");
        const visibleRows = safeRows.slice(0, 4), hiddenRows = safeRows.slice(4);
        return `<div class="formal-evidence-table-wrap"><table class="formal-evidence-table"><thead><tr>${columns.map((column) => `<th>${F(column.label)}</th>`).join("")}</tr></thead><tbody>${renderRows(visibleRows)}</tbody></table>${hiddenRows.length ? `<details class="formal-evidence-more"><summary>展开其余 ${hiddenRows.length} 条占用记录</summary><table class="formal-evidence-table continuation"><tbody>${renderRows(hiddenRows)}</tbody></table></details>` : ""}</div>`;
      };
      const xinlanFormalDateValue = (value) => {
        const text = String(value || "").trim().replaceAll("/", "-");
        const parsed = Date.parse(text.length <= 10 ? `${text}T00:00:00` : text.replace(" ", "T"));
        return Number.isFinite(parsed) ? parsed : NaN;
      };
      const xinlanFormalPlanEndText = (plan) => {
        const start = xinlanFormalDateValue(plan?.start);
        if (!Number.isFinite(start)) return "—";
        const duration = Math.max(1, Number(plan?.duration || 1));
        return new Date(start + duration * 86400000).toISOString().slice(0, 10).replaceAll("-", "/");
      };
      const xinlanFormalBeamEvidenceHtml = (chain) => {
        const state = window.XinlanMasterData?.state || {},
          allocation = window.XinlanAPSClosedLoop?.resourceCandidates?.(chain) || {},
          availabilityApi = window.XinlanAPSClosedLoop?.beamAvailability,
          formatApi = window.XinlanAPSClosedLoop?.formatDateTime,
          branches = Array.isArray(allocation.branchRows) && allocation.branchRows.length
            ? allocation.branchRows
            : [{
                weave: xinlanChainWeaves(chain)[0] || null,
                type: allocation.type || chain.beamType || "未识别轴型",
                beamCount: Number(allocation.beamCount || chain.beamQty || 0),
                reserveAt: chain.suggestedDyeStart || chain.beamNeedAt || "—",
                releaseAt: xinlanChainWeaves(chain)[0] ? xinlanFormalPlanEndText(xinlanChainWeaves(chain)[0]) : "—",
                targetWorkshop: "",
              }];
        const allRowsTable = (columns, rows) => `<div class="formal-evidence-table-wrap"><table class="formal-evidence-table formal-ledger-table"><thead><tr>${columns.map((column) => `<th>${F(column.label)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${columns.map((column) => `<td data-label="${F(column.label)}">${F(row[column.key] ?? "—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
        return branches.map((branch, index) => {
          const type = branch.type || allocation.type || "未识别轴型",
            required = Math.max(0, Number(branch.beamCount || 0)),
            weave = branch.weave || null,
            machineId = String(weave?.machine || "").trim(),
            machineName = machineId ? (me(machineId)?.name || machineId) : "织机待确定",
            targetWorkshop = String(branch.targetWorkshop || me(machineId)?.workshop || weave?.workshop || "").trim(),
            batchNo = String(weave?.batchNo || xinlanChainBatchNo(chain) || chain?.batchNo || "").trim(),
            reserveAt = branch.reserveAt || chain.suggestedDyeStart || chain.beamNeedAt || "—",
            releaseAt = branch.releaseAt || (weave ? xinlanFormalPlanEndText(weave) : "—"),
            // 需求轴型可能只是 resolveBeamType 的兜底写法「2.3米轴型」，台账轴型是
            // 「必佳乐/宽必佳乐」机型名；两套口径换算不到一起时按轴型硬过滤会让同轴型
            // 台账恒为 0 轴，把「兼容台账 0 · 缺口 3 轴」的假缺口显示在失败面板里。
            sameType = (state.beams || []).filter((beam) => xinlanBeamTypeCompatible(beam.type, type)),
            evaluated = sameType.map((beam) => {
              const availability = availabilityApi
                ? availabilityApi(beam, reserveAt, chain.order, machineId, targetWorkshop, batchNo, releaseAt)
                : {
                    immediate: beam.status === "空轴",
                    compatible: true,
                    availableByNeed: beam.status === "空轴",
                    blockedStatus: beam.status !== "空轴",
                    nextConflict: false,
                    expectedAt: beam.release || "—",
                    turnaroundHours: Number(beam.turnaroundHours || 2),
                    lateHours: null,
                    expectedMs: xinlanFormalDateValue(beam.release),
                  };
              return { beam, availability };
            }),
            compatibleRows = evaluated.filter((row) => row.availability.compatible !== false),
            eligible = compatibleRows.filter((row) => row.availability.availableByNeed).sort((left, right) => Number(right.availability.currentOwned || 0) - Number(left.availability.currentOwned || 0) || Number(right.availability.immediate) - Number(left.availability.immediate) || (left.availability.expectedMs || 0) - (right.availability.expectedMs || 0) || String(left.beam.code).localeCompare(String(right.beam.code))),
            selected = eligible.slice(0, required),
            selectedCodes = new Set(selected.map((row) => row.beam.code)),
            immediateCount = compatibleRows.filter((row) => row.beam.status === "空轴" && row.availability.immediate && row.availability.availableByNeed).length,
            ownedCount = compatibleRows.filter((row) => row.availability.currentOwned && row.availability.availableByNeed).length,
            futureReleaseCount = eligible.filter((row) => !row.availability.immediate && !row.availability.currentOwned).length,
            shortage = Math.max(0, required - selected.length),
            lateCandidates = compatibleRows.filter((row) => !row.availability.availableByNeed && !row.availability.nextConflict && Number.isFinite(row.availability.expectedMs)).sort((left, right) => left.availability.expectedMs - right.availability.expectedMs),
            nearestSelected = selected.find((row) => !row.availability.immediate),
            nearest = nearestSelected || lateCandidates[0] || null,
            nearestRole = nearestSelected ? "本次预占·预计释放" : nearest ? "缺口候选·最近释放" : "无可确认释放资源",
            nearestResult = nearestSelected
              ? "预计可在染色预占开始前完成了机与周转，纳入本次编号级预占"
              : nearest
                ? `预计晚于染色预占开始${Number(nearest.availability.lateHours || 0)}小时，当前方案仍形成织轴硬阻断`
                : "目标织机兼容的织轴不足，需要换轴、换机、调整染色/织造时窗或拆批错峰",
            focusRows = [
              ...selected.map((row) => ({ row, role: row.availability.currentOwned ? "当前链路已绑定" : row.availability.immediate ? "本次主选·空轴" : "本次预占·预计释放" })),
              ...(shortage && nearest && !selectedCodes.has(nearest.beam.code) ? [{ row: nearest, role: nearestRole }] : []),
            ].map(({ row, role }) => ({
              role,
              code: row.beam.code,
              workshop: row.beam.workshop || "—",
              compatible: row.availability.compatible === false ? "不兼容" : "兼容",
              status: row.beam.status || "—",
              order: row.beam.order || "—",
              batch: row.beam.batchNo || "—",
              machine: row.beam.machine || "—",
              release: row.availability.immediate ? "当前可用" : (row.beam.actualOffMachineAt || row.beam.release || "—"),
              turnaround: row.availability.immediate ? "—" : `${Number(row.availability.turnaroundHours || 0)}小时`,
              availableAt: row.availability.immediate ? "当前空轴" : (row.availability.expectedAt || (formatApi ? formatApi(row.availability.expectedMs) : "—")),
              conclusion: row.availability.availableByNeed ? "满足本分支预占时窗" : row.availability.nextConflict ? "与下一正式预占冲突" : row.availability.compatible === false ? "与目标织机/车间不兼容" : `晚于预占开始${Number(row.availability.lateHours || 0)}小时`,
            })),
            ledgerRows = evaluated.map(({ beam, availability }) => ({
              code: beam.code,
              workshop: beam.workshop || "—",
              universal: beam.universal ? "通用" : "绑定车间",
              compatible: availability.compatible === false ? "不兼容" : "兼容",
              status: beam.status || "—",
              order: beam.order || "—",
              batch: beam.batchNo || "—",
              machine: beam.machine || "—",
              release: availability.immediate ? "当前可用" : (beam.actualOffMachineAt || beam.release || "—"),
              nextPlan: beam.nextPlan || "—",
              availableAt: availability.immediate ? "当前空轴" : (availability.expectedAt || "—"),
              result: availability.compatible === false ? "不参与本目标织机分配" : availability.nextConflict ? "与下一正式预占冲突" : availability.immediate ? "当前可预占" : availability.availableByNeed ? "预占开始前可释放" : Number.isFinite(availability.expectedMs) ? `晚于预占开始${Number(availability.lateHours || 0)}小时` : "当前状态不可确认释放",
            })),
            occupiedCount = evaluated.filter((row) => ["染色中", "满轴", "上织机中", "使用中", "了机待周转"].includes(row.beam.status)).length,
            nextReservedCount = evaluated.filter((row) => String(row.beam.nextPlan || "").trim() && String(row.beam.nextPlan || "").trim() !== "—").length,
            incompatibleCount = evaluated.filter((row) => row.availability.compatible === false).length;
          const nearestHtml = nearest
            ? `<div class="formal-nearest-resource ${nearestSelected ? "ok" : "bad"}"><div><span>${F(nearestRole)}</span><b>${F(nearest.beam.code)}</b></div><p>当前状态：${F(nearest.beam.status || "—")} · 当前占用 ${F(nearest.beam.order || "—")} / ${F(nearest.beam.batchNo || "—")}</p><p>当前/预计了机：${F(nearest.beam.actualOffMachineAt || nearest.beam.release || "—")} · 周转 ${Number(nearest.availability.turnaroundHours || 0)}小时 · <b>预计重新可用 ${F(nearest.availability.expectedAt || "—")}</b></p><p>本分支染色预占：${F(String(reserveAt).replaceAll("-", "/"))} · <strong>${F(nearestResult)}</strong></p></div>`
            : `<div class="formal-nearest-resource bad"><div><span>最近可用织轴</span><b>暂无可确认资源</b></div><p>${F(nearestResult)}</p></div>`;
          return `<div class="formal-evidence-group"><div class="formal-evidence-summary"><b>${F(type)} · ${F(machineName)}</b><span>需求 ${required}轴</span><span>染色预占 ${F(String(reserveAt).replaceAll("-", "/"))}</span><span>当前空轴 ${immediateCount}轴</span>${ownedCount ? `<span>当前链路绑定 ${ownedCount}轴</span>` : ""}<span>预计释放 ${futureReleaseCount}轴</span><span class="${shortage ? "bad" : "ok"}">缺口 ${shortage}轴</span><span>兼容台账 ${compatibleRows.length}轴</span></div>${nearestHtml}<div class="formal-evidence-subtitle"><b>本次编号级预占与缺口</b><span>目标车间 ${F(targetWorkshop || "—")} · 目标织机 ${F(machineName)} · 占用至 ${F(String(releaseAt).replaceAll("-", "/"))}</span></div>${xinlanFormalEvidenceTableHtml([
            { key: "role", label: "本次角色" },
            { key: "code", label: "织轴编号" },
            { key: "workshop", label: "绑定车间" },
            { key: "compatible", label: "设备兼容" },
            { key: "status", label: "当前状态" },
            { key: "order", label: "占用订单" },
            { key: "batch", label: "生产批次" },
            { key: "machine", label: "当前织机" },
            { key: "release", label: "当前/预计了机" },
            { key: "turnaround", label: "周转" },
            { key: "availableAt", label: "预计可用" },
            { key: "conclusion", label: "本分支判断" },
          ], focusRows, `没有满足${type}及目标织机兼容关系的可用织轴`)}<details class="formal-ledger-details"><summary>查看同轴型完整台账（${sameType.length}轴）<span>兼容${compatibleRows.length} · 当前占用${occupiedCount} · 正式预占${nextReservedCount} · 不兼容${incompatibleCount}</span></summary>${allRowsTable([
            { key: "code", label: "织轴编号" },
            { key: "workshop", label: "绑定车间" },
            { key: "universal", label: "通用属性" },
            { key: "compatible", label: "目标织机" },
            { key: "status", label: "当前状态" },
            { key: "order", label: "占用订单" },
            { key: "batch", label: "生产批次" },
            { key: "machine", label: "当前织机" },
            { key: "release", label: "当前/预计了机" },
            { key: "nextPlan", label: "下一正式预占" },
            { key: "availableAt", label: "预计可用" },
            { key: "result", label: "对本分支影响" },
          ], ledgerRows)}</details></div>`;
        }).join("");
      };
      const xinlanFormalReedEvidenceHtml = (chain) => {
        const rows = xinlanChainWeaves(chain).map((weave) => {
          const check = U(weave, chain), window = check.usageWindow || {};
          if (check.ready) return null;
          const windowText = window.known ? `${F(window.startText)} ～ ${F(window.releaseText)}` : "待织造时窗确定";
          const reason = !check.specKnown
            ? "工艺卡未维护钢筘规格"
            : check.total <= 0
              ? `规格${F(check.spec)}库存总量为0`
              : `目标使用时窗钢筘容量不足`;
          const action = !check.specKnown
            ? "补充产品工艺卡钢筘规格后重新计算。"
            : `可调整织造时窗、拆批错峰或建议采购${Math.max(1, Number(check.shortage || check.requiredQty || 1))}把；建议最晚到货${F(check.purchaseLatestAt || "待织造时窗确定")}。`;
          const conflictRows = (check.conflicts || []).map((item) => ({
            order: item.order || "—",
            batch: item.batchNo || "—",
            machine: item.machine || "—",
            start: item.window?.startText || "—",
            end: item.window?.releaseText || "—",
            qty: "1把",
          }));
          return `<div class="formal-evidence-group"><div class="formal-evidence-summary"><b>${F(weave.id || "织造任务")}</b><span>要求规格 ${F(check.spec)}</span><span>需求 ${Number(check.requiredQty || 1)} 把</span><span>时窗可用 ${Number(check.windowAvailable || 0)} 把</span><span class="bad">缺口 ${Number(check.shortage || 0)} 把 · 正式排产阻断</span></div><div class="formal-nearest-resource bad"><div><span>阻断原因</span><b>${reason}</b></div><p>占用时窗：${windowText}；库存总量${Number(check.total || 0)}把，数采在机${Number(check.inMachine || 0)}把，其他正式计划预占${Number(check.plannedOccupied || 0)}把。</p><p><strong>处理方式：${action}</strong></p></div><div class="formal-evidence-subtitle"><b>目标时窗内其他钢筘预占</b><span>钢筘按规格数量管理，不展示单把编号</span></div>${xinlanFormalEvidenceTableHtml([
            { key:"order", label:"订单" },
            { key:"batch", label:"批次" },
            { key:"machine", label:"织机" },
            { key:"start", label:"占用开始" },
            { key:"end", label:"预计释放" },
            { key:"qty", label:"占用数量" },
          ], conflictRows, `目标时窗没有其他正式钢筘预占；当前阻断来自库存总量或工艺规格不足`)}</div>`;
        }).filter(Boolean);
        return rows.length ? rows.join("") : `<p class="formal-evidence-empty">当前各织造任务的钢筘规格、需求数量和目标使用时窗均满足正式排产硬约束。</p>`;
      };

      const xinlanFormalMachineEvidenceHtml = (chain) => {
        const availabilityApi = window.XinlanAPSClosedLoop?.machineAvailability,
          chainPlans = Ct(chain),
          blocks = chainPlans.map((plan) => {
            const diag = availabilityApi ? availabilityApi(plan) : null,
              conflicts = diag?.conflicts || [],
              nearest = diag?.nearest || null,
              currentWindow = `${String(plan.start || "—").replaceAll("-", "/")} ～ ${xinlanFormalPlanEndText(plan)}`,
              nearestText = nearest
                ? `${nearest.machine.id} 可从 ${String(nearest.slot || "—").replaceAll("-", "/")} 开始`
                : diag?.nextOnSelected
                  ? `${plan.machine} 最早可从 ${String(diag.nextOnSelected).replaceAll("-", "/")} 开始`
                  : "未来180天内未找到可确认时窗",
              nearestHtml = `<div class="formal-nearest-resource ${nearest || diag?.nextOnSelected ? "ok" : "bad"}"><div><span>最近可用设备 / 时窗</span><b>${F(nearest?.machine?.id || plan.machine || "暂无可确认设备")}</b></div><p>当前任务：${F(plan.id)} · 要求时窗 ${F(currentWindow)}</p><p>当前设备：${F(plan.machine || "未分配")} · ${diag?.calendarBlocked ? "存在停机、保养或非工作日" : conflicts.length ? `与${conflicts.length}条任务重叠` : "未识别具体重叠记录"}</p><p><strong>${F(nearestText)}</strong></p></div>`,
              conflictRows = conflicts.map((other) => ({
                machine: plan.machine || "—",
                order: other.order || "—",
                batch: other.batchNo || other.batch || "—",
                task: other.id || "—",
                occupied: `${String(other.start || "—").replaceAll("-", "/")} ～ ${xinlanFormalPlanEndText(other)}`,
                requested: currentWindow,
                impact: `与当前任务重叠`
              })),
              candidateRows = (diag?.candidates || []).slice(0, 8).map((item) => ({
                machine: item.machine.id,
                workshop: item.machine.workshop || "—",
                type: item.machine.type || item.machine.name || "—",
                earliest: String(item.slot || "—").replaceAll("-", "/"),
                result: item.slot === plan.start ? "可按原时窗执行" : "可作为调整候选"
              }));
            return `<div class="formal-evidence-group"><div class="formal-evidence-summary"><b>${F(plan.id)}</b><span>当前设备 ${F(plan.machine || "未分配")}</span><span>要求时窗 ${F(currentWindow)}</span><span class="bad">${diag?.calendarBlocked ? "设备日历阻断" : conflicts.length ? `冲突 ${conflicts.length} 条` : "时窗不可用"}</span></div>${nearestHtml}<div class="formal-evidence-subtitle"><b>造成冲突的占用明细</b><span>只列与当前任务时窗直接重叠的任务</span></div>${xinlanFormalEvidenceTableHtml([
              { key: "machine", label: "冲突设备" },
              { key: "order", label: "占用订单" },
              { key: "batch", label: "生产批次" },
              { key: "task", label: "占用任务" },
              { key: "occupied", label: "已占用时窗" },
              { key: "requested", label: "当前要求时窗" },
              { key: "impact", label: "影响" },
            ], conflictRows, diag?.calendarBlocked ? "当前阻断来自设备停机、保养或非工作日，不是其他订单占用" : "未找到具体重叠任务，请检查设备日历和锁定记录")}<details class="formal-ledger-details"><summary>查看兼容设备最近时窗（${candidateRows.length}台）</summary>${xinlanFormalEvidenceTableHtml([
              { key: "machine", label: "设备" },
              { key: "workshop", label: "车间" },
              { key: "type", label: "设备类型" },
              { key: "earliest", label: "最早可开始" },
              { key: "result", label: "调整判断" },
            ], candidateRows, "没有其他兼容设备可用")}</details></div>`;
          });
        return blocks.join("");
      };
      const xinlanFormalYarnEvidenceHtml = (chain) => {
        const diag = window.XinlanAPSClosedLoop?.yarnAvailability?.(chain) || {},
          material = diag.material || {},
          nearest = diag.nearest || null,
          nearestText = nearest
            ? `最近供应 ${nearest.po || "—"} 预计 ${nearest.eta || nearest.latestDate || "—"} 到货${diag.lateHours ? `，晚于最迟到仓${diag.lateHours}小时` : "，可在最迟到仓前到达"}`
            : "暂无已确认采购或采购待到记录",
          nearestHtml = `<div class="formal-nearest-resource ${diag.hardBlocked ? "bad" : "ok"}"><div><span>最近供应保障</span><b>${F(nearest?.po || material.code || "暂无确认供应")}</b></div><p>供应商：${F(nearest?.supplier || material.supplier || "—")} · 剩余数量 ${Number(nearest?.remainingQty || 0).toLocaleString()}kg</p><p>计划到货：${F(nearest?.eta || "—")} · 最迟到仓：${F(diag.latestAt || "—")}</p><p><strong>${F(nearestText)}</strong></p></div>`,
          rows = (diag.rows || []).map((row) => ({
            po: row.po || "—",
            supplier: row.supplier || "—",
            qty: Number(row.remainingQty || 0).toLocaleString() + "kg",
            eta: row.eta || "—",
            latest: row.latestDate || row.eta || "—",
            status: row.status || "—",
            before: row.beforeLatest ? "计入节点前供应" : row.confirmed ? "晚于最迟到仓" : "未确认/已延期"
          }));
        return `<div class="formal-evidence-group"><div class="formal-evidence-summary"><b>${F(material.code || diag.yarn?.code || "原纱")}</b><span>需求 ${Number(diag.demandKg || 0).toLocaleString()}kg</span><span>现货 ${Number(diag.stockQty || 0).toLocaleString()}kg</span><span>节点前确认供应 ${Number(diag.confirmedBefore || 0).toLocaleString()}kg</span><span class="${diag.shortage ? "bad" : "ok"}">节点前缺口 ${Number(diag.shortage || 0).toLocaleString()}kg</span><span>最迟到仓 ${F(diag.latestAt || "—")}</span></div>${nearestHtml}<div class="formal-evidence-subtitle"><b>采购与到货明细</b><span>全部供应记录均标明是否计入最迟到仓节点前的保障量</span></div>${xinlanFormalEvidenceTableHtml([
          { key: "po", label: "采购单号" },
          { key: "supplier", label: "供应商" },
          { key: "qty", label: "剩余采购待到" },
          { key: "eta", label: "计划到货" },
          { key: "latest", label: "供应承诺最晚到货" },
          { key: "status", label: "状态" },
          { key: "before", label: "对本批次影响" },
        ], rows, "暂无采购或采购待到记录；当前属于供应待落实风险，不应仅因现货不足直接阻断排产")}</div>`;
      };
      const xinlanFormalDueEvidenceHtml = (chain) => {
        const dyes = chain.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean), weaves = xinlanChainWeaves(chain),
          maxDye = dyes.filter((plan) => plan.start).sort((left, right) => xinlanFormalDateValue(right.start) - xinlanFormalDateValue(left.start))[0],
          lastWeave = weaves.filter((plan) => plan.start).sort((left, right) => xinlanFormalDateValue(right.start) - xinlanFormalDateValue(left.start))[0],
          yarn = St(chain) || {};
        const rows = [
          { node: "原纱最迟到仓", time: xinlanYarnCardLatestAt(yarn, xinlanChainPlanned(chain), xinlanChainWarpingWindow(chain).preparationStart), source: "供应约束" },
          { node: "染色开始", time: maxDye?.start ? String(maxDye.start).replaceAll("-", "/") : "—", source: maxDye?.id || "—" },
          { node: "染色完成", time: maxDye ? xinlanFormalPlanEndText(maxDye) : "—", source: maxDye?.machine || "—" },
          { node: "织造开始", time: lastWeave?.start ? String(lastWeave.start).replaceAll("-", "/") : "—", source: lastWeave?.id || "—" },
          { node: "预计完工", time: lastWeave ? xinlanFormalPlanEndText(lastWeave) : "—", source: lastWeave?.machine || "—" },
          { node: "客户交期", time: String(chain.due || "—").replaceAll("-", "/"), source: "订单交期" },
        ];
        return xinlanFormalEvidenceTableHtml([{ key: "node", label: "时间节点" }, { key: "time", label: "日期 / 时窗" }, { key: "source", label: "来源" }], rows, "暂无交期时间链明细");
      };
      const xinlanFormalIssueEvidenceHtml = (chain, item) => {
        const text = `${item?.title || ""} ${item?.detail || ""}`;
        if (/织轴|轴型/.test(text)) return xinlanFormalBeamEvidenceHtml(chain);
        if (/钢筘|筘/.test(text)) return xinlanFormalReedEvidenceHtml(chain);
        if (/纱线|原纱|现货|库存|采购待到|入库|采购/.test(text)) return xinlanFormalYarnEvidenceHtml(chain);
        if (/交期|延期|完工/.test(text)) return xinlanFormalDueEvidenceHtml(chain);
        if (/设备|机台|产线|时窗|冲突|停机|保养/.test(text)) return xinlanFormalMachineEvidenceHtml(chain);
        return `<p class="formal-evidence-detail">${F(item?.detail || "请处理该阻断项后重新正式排产")}</p>`;
      };
      const exceptionCards = s.chains
        .filter((chain) => chain.formalScheduleException)
        .map((chain) => {
          const issue = chain.formalScheduleException,
            issueRows = (issue.issues || []).map((item, issueIndex) => `<li class="formal-exception-item"><div class="formal-exception-item-head"><span>${String(issueIndex + 1).padStart(2, "0")}</span><div><strong>${F(item.title || "阻断项")}</strong><em>${xinlanCheckDetailBrief({ detail: item.detail, state: "bad" }) || "待处理"}</em></div></div><div class="formal-exception-evidence">${xinlanFormalIssueEvidenceHtml(chain, item)}</div></li>`).join("");
          return `<article class="schedule-exception-detail readable formal-only" id="formal-exception-${F(chain.id)}" data-formal-exception-card="${F(chain.id)}"><div class="schedule-exception-head"><div><b>${F(xinlanChainBatchNo(chain))} · ${F(issue.category || "正式排产阻断")}</b><span>${F(issue.reason ? xinlanFormalBlockDigest(issue.reason) : "正式排产前置条件未满足")}</span></div><em>${F(issue.runId || "当前检查")}</em></div><div class="schedule-exception-summary"><div><span>触发阶段</span><b>正式排产前置条件检查</b></div><div><span>异常分类</span><b>${F(issue.category || "正式排产阻断")}</b></div><div><span>处理状态</span><b>待处理</b></div></div>${issueRows ? `<section class="exception-readable-section formal-detail-section"><div class="exception-section-head"><div><b>阻断明细</b><span>逐项展示阻断证据、资源占用对象和预计释放时间</span></div></div><ul class="formal-exception-items">${issueRows}</ul></section>` : ""}<div class="exception-root-cause"><span>处理建议</span><b>${F(issue.suggestion || "补齐阻断条件后重新正式排产")}</b></div></article>`;
        })
        .join("");
      const mergeCards = (() => {
        // 一口缸现在挂在同方案的每条链路上，成员清单相同，只渲染一张卡。
        const seen = new Set();
        return s.chains
          .filter((chain) => Array.isArray(chain.mergeMembers) && chain.mergeMembers.length > 1)
          .filter((chain) => {
            const key = chain.mergeId || chain.mergeMembers.map((row) => `${row.order}-${row.batch}`).sort().join("+");
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
          })
          .map((chain) => `<div class="merge-execution-card"><div><b>共享染色缸 · ${chain.mergeMembers.length}个批次</b><span>合缸单 ${F(chain.mergeId || "—")}</span></div><strong>${chain.mergeMembers.reduce((sum, row) => sum + (Number(row.qty) || 0), 0).toLocaleString()}米</strong><p>${chain.mergeMembers.map((row) => `${F(row.order)}·${F(row.batch)} ${Number(row.qty || 0).toLocaleString()}米`).join(" + ")}</p></div>`)
          .join("");
      })();
      d = `<div class="conclusion-detail-layout"><div class="conclusion-scroll-content"><div class="scheme-conclusion-banner ${statusClass}"><div><span>方案级排产结论</span><b>${F(statusText)}</b><small>${F(conclusion.sub)}</small></div><strong>${linkedCount}/${s.chains.length}</strong></div>
      <div class="scheme-conclusion-metrics"><div><span>方案数量</span><b>${schemeQty.toLocaleString()}米</b></div>${linkedQty ? `<div class="ok"><span>已联动排产</span><b>${linkedQty.toLocaleString()}米</b></div>` : ""}${pendingQty ? `<div class="warn"><span>待排产</span><b>${pendingQty.toLocaleString()}米</b></div>` : ""}${allLinked ? `<div class="${dueBuffer >= 0 ? "ok" : "bad"}"><span>整单预计完工</span><b>${F(wholeFinish).replaceAll("-", "/")}</b></div>` : `<div><span>已排部分最晚完工</span><b>${F(partialFinish).replaceAll("-", "/")}</b></div><div class="warn"><span>整单预计完工</span><b>${F(wholeFinish).replaceAll("-", "/")}</b></div>`}<div class="${allLinked ? (dueBuffer >= 0 ? "ok" : "bad") : "warn"}"><span>整单交期结论</span><b>${allLinked ? (dueBuffer >= 0 ? `满足 · 缓冲${dueBuffer}天` : `延期${Math.abs(dueBuffer)}天`) : "尚未确认"}</b></div></div>
      ${s.apsPriorityTrace ? `<div class="aps-conclusion-trace"><div class="aps-priority-head"><div><span>本次优化排序依据</span><b>第${s.apsPriorityTrace.rank}位 · 综合分 ${s.apsPriorityTrace.score}</b></div><em>${F(window.XinlanAPSPolicy?.getConfig()?.version || "默认规则")}</em></div><div class="aps-score-grid">${Object.entries(s.apsPriorityTrace.weighted || {}).map(([key,value]) => `<div><span>${({due:"交期",color:"同色",customer:"客户",continuity:"跨工序等待"})[key] || key}</span><b>${value}</b></div>`).join("")}</div><p>${(s.apsPriorityTrace.reasons || []).map(F).join("；")}</p></div>` : `<div class="aps-conclusion-trace pending"><b>${allLinked ? "已完成正式排产" : "尚未执行规则排序"}</b><span>${allLinked ? "当前方案未保存规则评分记录，排产状态以正式任务为准。" : "执行正式排产后，系统将记录综合评分、排序名次和设备选择依据。"}</span></div>`}
      <div class="section-title">${allLinked ? "正式排产条件检查记录" : "正式排产前置条件检查"}</div><div class="conclusion-precheck-shell"><div class="conclusion-batch-tabs" role="tablist" aria-label="按批次查看正式排产前置条件">${precheckTabs}</div><div class="conclusion-batch-panes">${precheckPanes}</div></div>
      <div class="section-title">批次联动结果与任务时窗</div><div class="batch-result-shell"><div class="batch-result-tabs" role="tablist" aria-label="按批次查看联动结果">${resultTabs}</div><div class="batch-result-panes">${resultPanes}</div></div>
      ${mergeCards ? `<div class="section-title">合缸共享执行关系</div><div class="merge-execution-list">${mergeCards}</div>` : ""}
      ${exceptionCards ? `<div class="section-title">失败计算过程与处理建议</div><div class="schedule-exception-list">${exceptionCards}</div>` : ""}
      ${schemeAuditSection}
      </div><div class="conclusion-actions"><button class="btn primary" data-conclusion-rerun="select">${allLinked ? "申请解锁后重新排产" : "重新正式排产当前方案"}</button><button class="btn" data-conclusion-gantt="weaving" ${s.chains.every((chain) => xinlanChainLifecycleState(chain) === "pending") ? 'disabled aria-disabled="true" title="待排产方案尚未生成甘特任务"' : ""}>定位本方案甘特</button><button class="btn" data-conclusion-close>关闭</button></div></div>`;
    } else
      ((n = "已确认方案链路详情"),
        (d = `${i}<div style="overflow:auto"><table class="scheme-detail-table"><thead><tr><th>执行链路</th><th>批次</th><th>批次类型</th><th>数量</th><th>染色任务</th><th>织轴需求</th><th>织造任务</th><th>当前状态</th></tr></thead><tbody>${s.chains.map((e) => `<tr><td>${F(xinlanChainDisplayId(e))}</td><td>${xinlanBatchDisplay(e.batchNo || "—", !0)}</td><td>${e.batchType || "生产批次"}</td><td>${e.qty.toLocaleString()}米</td><td>${e.dyeIds.join("、")}</td><td>${e.beamDemandId} / ${e.beamQty}轴</td><td>${xinlanChainWeaveIds(e).join("、")}</td><td>${xinlanChainLifecycleText(e).title}</td></tr>`).join("")}</tbody></table></div>`));
    y = { type: "schemeOverviewDetail", schemeId: s.id, node: a };
    const drawer = document.querySelector(".drawer");
    drawer?.classList.remove("yarn-detail-drawer", "overview-detail-drawer", "conclusion-detail-drawer");
    drawer?.classList.add("overview-detail-drawer");
    "yarn" === a && drawer?.classList.add("yarn-detail-drawer");
    "conclusion" === a && drawer?.classList.add("conclusion-detail-drawer");
    (e("drawerTitle").textContent = n),
      (e("drawerSub").textContent =
        `${s.order} · ${s.chains.map(chain => xinlanChainBatchNo(chain)).join("、")} · ${"yarn" === a ? "原纱需求与滚动占用" : "跨车间排产方案"}`),
      (e("drawerBody").innerHTML = d),
      (e("drawerCancel").textContent = "关闭"),
      (e("drawerCancel").style.display = "conclusion" === a ? "none" : ""),
      (e("drawerPrimary").style.display = "none"),
      e("drawerMask").classList.add("open");
    if ("conclusion" === a) {
      const xinlanCloseConclusionTaskDetail = () => drawer?.querySelector(".conclusion-task-detail-layer")?.remove();
      document.querySelectorAll("[data-conclusion-batch-tab]").forEach((tab) => {
        tab.addEventListener("click", () => {
          const index = tab.dataset.conclusionBatchTab;
          document.querySelectorAll("[data-conclusion-batch-tab]").forEach((node) => node.classList.toggle("active", node === tab));
          document.querySelectorAll("[data-conclusion-batch-pane]").forEach((pane) => pane.classList.toggle("active", pane.dataset.conclusionBatchPane === index));
        });
      });
      document.querySelectorAll("[data-result-batch-tab]").forEach((tab) => {
        tab.addEventListener("click", () => {
          xinlanCloseConclusionTaskDetail();
          const index = tab.dataset.resultBatchTab;
          document.querySelectorAll("[data-result-batch-tab]").forEach((node) => node.classList.toggle("active", node === tab));
          document.querySelectorAll("[data-result-batch-pane]").forEach((pane) => pane.classList.toggle("active", pane.dataset.resultBatchPane === index));
        });
      });
      document.querySelectorAll(".dye-task-tab-shell").forEach((shell) => {
        shell.querySelectorAll("[data-dye-task-tab]").forEach((tab) => {
          tab.addEventListener("click", () => {
            const index = tab.dataset.dyeTaskTab;
            shell.querySelectorAll("[data-dye-task-tab]").forEach((node) => {
              const active = node === tab;
              node.classList.toggle("active", active);
              node.setAttribute("aria-selected", active ? "true" : "false");
            });
            shell.querySelectorAll("[data-dye-task-tab-pane]").forEach((pane) => pane.classList.toggle("active", pane.dataset.dyeTaskTabPane === index));
          });
        });
      });
      document.querySelectorAll(".weave-task-tab-shell").forEach((shell) => {
        shell.querySelectorAll("[data-weave-task-tab]").forEach((tab) => {
          tab.addEventListener("click", () => {
            const index = tab.dataset.weaveTaskTab;
            shell.querySelectorAll("[data-weave-task-tab]").forEach((node) => {
              const active = node === tab;
              node.classList.toggle("active", active);
              node.setAttribute("aria-selected", active ? "true" : "false");
            });
            shell.querySelectorAll("[data-weave-task-tab-pane]").forEach((pane) => pane.classList.toggle("active", pane.dataset.weaveTaskTabPane === index));
          });
        });
      });
      document.querySelectorAll(".scheme-resource-tab-shell").forEach((shell) => {
        shell.querySelectorAll("[data-scheme-resource-tab]").forEach((tab) => {
          tab.addEventListener("click", () => {
            const index = tab.dataset.schemeResourceTab;
            shell.querySelectorAll("[data-scheme-resource-tab]").forEach((node) => {
              const active = node === tab;
              node.classList.toggle("active", active);
              node.setAttribute("aria-selected", active ? "true" : "false");
            });
            shell.querySelectorAll("[data-scheme-resource-tab-pane]").forEach((pane) => pane.classList.toggle("active", pane.dataset.schemeResourceTabPane === index));
          });
        });
      });
      document.querySelectorAll("[data-retry-formal-chain]").forEach((button) => {
        button.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          wt.clear();
          const retryChain = E.find((chain) => chain.id === button.dataset.retryFormalChain);
          if (retryChain) retryChain.formalRetryRequested = true;
          wt.add(button.dataset.retryFormalChain);
          e("drawerMask").classList.remove("open");
          ce();
          Et("all");
        });
      });
      document.querySelectorAll("[data-formal-exception-target]").forEach((button) => {
        button.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          const target = document.getElementById(`formal-exception-${button.dataset.formalExceptionTarget}`);
          if (!target) return;
          target.scrollIntoView({ behavior: "smooth", block: "start" });
          target.classList.add("focus-highlight");
          setTimeout(() => target.classList.remove("focus-highlight"), 1400);
        });
      });
      document.querySelectorAll("[data-chain-yarn-warning]").forEach((button) => {
        button.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          xinlanOpenYarnInventory(E.find((chain) => chain.id === button.dataset.chainYarnWarning));
        });
      });
      document.querySelector("[data-conclusion-rerun]")?.addEventListener("click", async () => {
        // 整个方案已经正式排产时，按钮的语义是“申请解锁后重新排产”。
        // 这条路径不能走待排链路筛选：linkedScheduled 链路会被刻意排除，
        // 旧逻辑因此把已排产方案误判为“没有可重排链路”，点击后无法生成解锁申请。
        // 先把当前方案的已锁定任务放入解锁范围，由审批流程释放资源；批准后
        // 再恢复为待排状态，计划员即可重新生成方案。
        // allLinked 属于上方结论计算块的局部变量，不能在这里直接引用；
        // 点击发生在结论渲染完成后，必须在当前方案上重新计算，避免 ReferenceError
        // 导致按钮看起来完全没有反应。
        // 结论抽屉持有打开时的链路快照，而同步会整体重建 E：判定必须回到同 id 的
        // 实时链路，否则服务器已解锁的任务仍会被旧快照判成已排产。
        const liveChains = () => {
          const byId = new Map(E.map((chain) => [chain.id, chain]));
          return s.chains.map((chain) => byId.get(chain.id) || chain);
        };
        const schemeFullyScheduled = () => {
          const chains = liveChains();
          const schemeQty = chains.reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0);
          const linkedQty = chains
            .filter((chain) => xinlanChainPlanned(chain))
            .reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0);
          return (
            chains.length > 0 &&
            chains.every((chain) => xinlanChainPlanned(chain)) &&
            Math.max(0, schemeQty - linkedQty) === 0
          );
        };
        if (schemeFullyScheduled()) {
          // 结论页可能来自旧缓存，而正式排产事实以服务器任务为准。先强制同步，
          // 否则页面显示“已正式排产”但 A 仍是 scheduled 时会静默返回，用户看起来像点击无反应。
          const knownTaskIds=new Set(liveChains().flatMap(chain=>xinlanChainTaskIds(chain)));
          const hasKnownLocks=A.some(plan=>knownTaskIds.has(plan.id)&&plan.status==='locked'&&Number(plan.backendTaskId)>0);
          // Opening an application must not rebuild/blank the overview. The submit API
          // checks current server locks and versions; sync only when local tasks are missing.
          if (!hasKnownLocks && window.XinlanScheduleApi?.sync) {
            he("正在核对服务器正式排产状态…", "success");
            const overview = await window.XinlanScheduleApi.sync(true);
            if (!overview) {
              he("读取服务器排产状态失败，请检查接口或登录状态后重试", "error");
              return;
            }
          }
          // 同步后仍全部已排产才需要申请解锁；服务器事实是任务已解锁时
          // （历史解锁没有回收方案状态）直接按未锁定链路重新排产。
          if (schemeFullyScheduled()) {
            const schemeTaskIds = new Set(liveChains().flatMap((chain) => xinlanChainTaskIds(chain)));
            const schemePlans = A.filter((plan) => schemeTaskIds.has(plan.id));
            const backendTaskIds = schemePlans
              .map((plan) => Number(plan.backendTaskId))
              .filter((id) => Number.isInteger(id) && id > 0);
            if (!backendTaskIds.length) {
              he("当前方案的排产任务尚未同步到服务器，请刷新排产数据后重试", "error");
              return;
            }
            const lockedTasks = schemePlans.filter((plan) =>
              plan.status === "locked" && Number.isInteger(Number(plan.backendTaskId)),
            );
            if (!lockedTasks.length) {
              he("服务器上的方案任务已解锁，正在按未锁定状态重新排产", "warn");
            } else {
              M.clear();
              lockedTasks.forEach((plan) => M.add(plan.id));
              e("drawerMask").classList.remove("open");
              try {
                await xinlanRefreshUnlockRequests();
                Ge();
              } catch(error) { he(`解锁审批读取失败：${error.message}`,"error"); }
              return;
            }
          }
        }
        const rerunnable = liveChains().filter((chain) => !xinlanChainPlanned(chain) && "locked" !== gt(chain));
        // 这是失败方案的显式重试入口。即使当前仍有钢筘、设备或物料硬阻断，
        // 也要允许它重新执行完整生成流程，由最终后端硬校验返回最新原因；
        // 只有当前方案没有任何待排链路时才提示无法重排。
        if (!rerunnable.length) {
          const blockedChain = liveChains()[0],
            blocker = xinlanChainPreScheduleCheck(blockedChain)?.blockers?.[0];
          he(`${xinlanChainBatchNo(blockedChain)} 当前不可正式排产：${
            blocker ? `${blocker.label || "前置条件"}——${xinlanFormalBlockDigest(blocker.detail || blocker.status || "")}` : "工艺卡、原纱或工装前置条件未满足"
          }`, "error");
          return;
        }
        wt.clear();
        rerunnable.forEach((chain) => {
          // 该按钮就是用户对当前方案明确发起的重试；即使后端只返回了
          // readiness 阻断而没有写入旧的 exception，也必须进入一次完整重算，
          // 再由最终硬校验给出当前真实阻断原因。
          chain.formalRetryRequested = true;
          wt.add(chain.id);
        });
        ce();
        e("drawerMask").classList.remove("open");
          // 方案结论页的“重新正式排产当前方案”只重排本次方案中当前选中的链路，
          // 不把总览中其他未选链路加入同一轮计算。
          Et("selected", "scheme");
      });
      document.querySelectorAll("[data-conclusion-gantt]").forEach((node) => {
        node.addEventListener("click", () => {
          if (node.disabled) return;
          xinlanOpenSchemeGantt(s.id, node.dataset.conclusionGantt);
        });
      });
      document.querySelectorAll("[data-conclusion-adjust-chain]").forEach((node) => {
        node.addEventListener("click", (event) => {
          event.preventDefault();
          event.stopPropagation();
          Fe();
          xinlanOpenOverviewChainAdjustDialog(s.id, node.dataset.conclusionAdjustChain);
        });
      });
      document.querySelector("[data-conclusion-close]")?.addEventListener("click", () => {
        xinlanCloseConclusionTaskDetail();
        e("drawerMask").classList.remove("open");
      });
    }
  }
  function ge(e) {
    if (!o) return !0;
    if ("order" === o.type) return e.order === o.order;
    if ("scheme" === o.type) {
      const t = Vt(o.schemeId);
      if (!t) return !1;
      return new Set(t.chains.flatMap((chain) => xinlanChainTaskIds(chain))).has(
        e.id,
      );
    }
    const t = E.find((e) => e.id === o.chainId);
    return (
      !!t &&
      ("weaving" === d
        ? xinlanChainWeaveIds(t).includes(e.id)
        : "dye" !== d || t.dyeIds.includes(e.id))
    );
  }
  function ye() {
    const t = document.querySelector("#poolPanel .pool-filter");
    if (!t) return;
    let a = e("scheduleContext");
    if (
      (a ||
        ((a = document.createElement("div")),
        (a.id = "scheduleContext"),
        (a.className = "schedule-context"),
        (a.innerHTML =
          '<div class="schedule-context-copy"><span>当前定位</span><b id="scheduleContextTitle">—</b><small id="scheduleContextMeta">—</small></div><button type="button" id="clearScheduleContext">清除定位</button>'),
        t.after(a),
        e("clearScheduleContext").addEventListener("click", () => {
          ((o = null),
            xinlanClearGanttFocus(true),
            (e("poolSearch").value = ""),
            Pt(),
            he("已清除方案链路定位，恢复当前车间全部任务与默认时间范围"));
        })),
      a.classList.toggle("show", !!o),
      !o)
    )
      return;
    if ("scheme" === o.type) {
      const t = Vt(o.schemeId);
      return (
        (e("scheduleContextTitle").textContent = t
          ? `${t.order} / ${t.schemeGroupNo}`
          : "方案链路"),
        void (e("scheduleContextMeta").textContent = t
          ? `仅显示该方案下${t.chains.length}个批次的${"weaving" === d ? "织造" : "染色"}任务`
          : "方案链路已失效")
      );
    }
    const s = "chain" === o.type ? E.find((e) => e.id === o.chainId) : null;
    ((e("scheduleContextTitle").textContent = s
      ? `${s.order} / ${s.batchNo || "生产批次"}`
      : `生产订单 ${o.order}`),
      (e("scheduleContextMeta").textContent = s
        ? `来源链路 ${s.id} · 仅显示该链路的${"weaving" === d ? "织造" : "染色"}任务`
        : "按生产订单显示全部相关批次"));
  }
  function xinlanExecutionNow() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, "0");
    return `${now.getFullYear()}/${pad(now.getMonth() + 1)}/${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`;
  }
  function xinlanExecutionCompactDate() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, "0");
    return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}`;
  }
  function xinlanLocalDateCode() {
    const now = new Date();
    const pad = (value) => String(value).padStart(2, "0");
    return `${String(now.getFullYear()).slice(2)}${pad(now.getMonth() + 1)}${pad(now.getDate())}`;
  }
  function xinlanExecutionHash(value) {
    const text = JSON.stringify(value);
    let hash = 2166136261;
    for (let index = 0; index < text.length; index++) {
      hash ^= text.charCodeAt(index);
      hash = Math.imul(hash, 16777619);
    }
    return (hash >>> 0).toString(16).toUpperCase().padStart(8, "0");
  }
  function xinlanCaptureScheduleSnapshot() {
    return A.map((plan) => ({
      id: plan.id,
      order: plan.order,
      batchNo: plan.batchNo || "",
      process: plan.process,
      machine: plan.machine || "",
      start: plan.start || "",
      end: plan.start ? K(plan) : "",
      status: plan.status,
      taskStage: plan.taskStage || "",
      conflict: Boolean(plan.conflict),
    }));
  }
  function xinlanFoundationSnapshotData(){
    const state=window.XinlanMasterData?.state||{};
    return {
      processRoutes:(state.processRoutes||[]).map(row=>[row.id,row.version,row.product,row.spec,row.effectiveFrom,row.active,(row.steps||[]).map(step=>[step.process,step.standardHours,step.maxBatchQty,step.lossRate,step.waitAfterHours])]),
      capacityMatrix:(state.capacityMatrix||[]).map(row=>[row.id,row.product,row.process,row.machineId,row.actualCapacity,row.efficiency,row.minRunQty,row.effectiveFrom,row.active]),
      shiftTemplates:(state.shiftTemplates||[]).map(row=>[row.id,row.name,row.active,(row.shifts||[]).map(shift=>[shift.name,shift.start,shift.end,shift.breakMinutes])]),
      resourceCalendars:(state.resourceCalendars||[]).map(row=>[row.id,row.scope,row.resourceId,row.shiftTemplateId,row.weekdays,row.effectiveFrom,row.active]),
    };
  }
  function xinlanFoundationHash(){return xinlanExecutionHash(xinlanFoundationSnapshotData());}
  function xinlanCaptureDataSnapshot() {
    const masterReport = window.XinlanMasterData?.validate?.();
    const payload = {
      orders: O.map((row) => [row.order, row.qty, row.due, row.batchConfirmed]),
      chains: E.map((chain) => [chain.id, chain.order, xinlanChainBatchNo(chain), chain.qty, chain.techCardVersion, chain.stage]),
      plans: A.map((plan) => [plan.id, plan.order, plan.machine, plan.start, plan.status]),
      machines: D.map((machine) => [machine.id, machine.status, machine.capacity]),
      policy: window.XinlanAPSPolicy?.getConfig?.() || null,
      p0Foundation:xinlanFoundationSnapshotData(),
    };
    return {
      id: `SNAP-${xinlanExecutionCompactDate()}-${String(apsSnapshotSeq++).padStart(2, "0")}`,
      createdAt: xinlanExecutionNow(),
      hash: xinlanExecutionHash(payload),
      counts: {
        orders: O.length,
        schemes: Gt().length,
        chains: E.length,
        plans: A.length,
        machines: D.length,
        masterIssues: masterReport?.issues?.length || 0,
      },
      policyVersion: window.XinlanAPSPolicy?.getConfig?.().version || "默认规则",
    };
  }
  function xinlanVersionStateText(stateOrVersion) {
    const version = typeof stateOrVersion === "object" ? stateOrVersion : null;
    const state = version?.state || stateOrVersion;
    if (version && state === "LOCKED" && (version.formalBlockedChainIds?.length || version.formalFailedChainIds?.length)) return "部分已排产";
    return ({ TRIAL: "排产计算中", CONFIRMED: "待资源锁定", LOCKED: "已排产", PUBLISHED: "MES下发包已生成", UNLOCKED: "已解锁", BLOCKED: "正式排产阻断", CANCELLED: "未完成" })[state] || "未生成";
  }
  function xinlanVersionStateClass(state) {
    return ({ TRIAL: "trial", CONFIRMED: "confirmed", LOCKED: "locked", PUBLISHED: "published", UNLOCKED: "cancelled", BLOCKED: "cancelled", CANCELLED: "cancelled" })[state] || "empty";
  }
  // V3.2.21：正式排产资格以当前勾选的待排产链路为准，系统内部计算后直接完成资源锁定。
  function xinlanSelectedFormalChainIds() {
    return [...wt].filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      if (!xinlanChainFormalSelectable(chain)) return false;
      return Boolean(chain.trialScheduled || chain.planConfirmed || xinlanChainLifecycleState(chain) === "trial");
    });
  }
  function xinlanPendingFormalChainIds() {
    const selected = xinlanSelectedFormalChainIds();
    if (selected.length) return selected;
    const fromVersion = (apsCurrentVersion?.successChainIds || []).filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return Boolean(chain && xinlanChainFormalSelectable(chain) && (chain.trialScheduled || chain.planConfirmed || xinlanChainLifecycleState(chain) === "trial"));
    });
    if (fromVersion.length) return fromVersion;
    // 运行结束会清空页面勾选，结果弹窗的确认按钮改用本次运行的参与链路兜底。
    return (xinlanLastRunParticipantIds || []).filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return Boolean(chain && !chain.linkedScheduled && "locked" !== gt(chain));
    });
  }
  function xinlanEnsureFormalVersion(chainIds) {
    const ids = [...new Set(chainIds || [])].filter(Boolean);
    if (!ids.length) return apsCurrentVersion;
    const currentPolicyVersion = window.XinlanAPSPolicy?.getConfig?.().version || "默认规则";
    const reusable = apsCurrentVersion && !["PUBLISHED", "UNLOCKED", "CANCELLED", "BLOCKED"].includes(apsCurrentVersion.state);
    if (!reusable) {
      const snapshot = xinlanCaptureDataSnapshot();
      const versionNo = `PLAN-${xinlanExecutionCompactDate()}-V${String(apsVersionSeq++).padStart(2, "0")}`;
      apsCurrentVersion = {
        versionNo,
        runId: `RUN-EXISTING-${xinlanExecutionCompactDate()}`,
        state: "TRIAL",
        createdAt: xinlanExecutionNow(),
        createdBy: xinlanCurrentGanttUser(),
        policyVersion: currentPolicyVersion,
        foundationHash: xinlanFoundationHash(),
        foundationStale: false,
        snapshot,
        beforeSchedule: xinlanCaptureScheduleSnapshot(),
        schedule: xinlanCaptureScheduleSnapshot(),
        scope: "现有待排产链路正式排产",
        successChainIds: ids,
        failedChainIds: [],
        summary: { schemeTotal: new Set(ids.map((id) => E.find((row) => row.id === id)?.schemeGroupNo || id)).size, batchTotal: ids.length, planned: ids.length, failed: 0, blocked: 0 },
      };
      apsPlanVersions.unshift(apsCurrentVersion);
      apsExecutionAudit.unshift({ at: apsCurrentVersion.createdAt, action: "纳入现有待排产", versionNo, operator: xinlanCurrentGanttUser(), detail: `已接管${ids.length}条待排产链路，等待正式排产` });
    } else {
      apsCurrentVersion.successChainIds = [...new Set([...(apsCurrentVersion.successChainIds || []), ...ids])];
      if (!["TRIAL", "CONFIRMED", "LOCKED"].includes(apsCurrentVersion.state)) apsCurrentVersion.state = "TRIAL";
    }
    ids.forEach((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      if (chain && !chain.planVersionNo) chain.planVersionNo = apsCurrentVersion.versionNo;
      chain && Ct(chain).forEach((plan) => { if (!plan.planVersionNo) plan.planVersionNo = apsCurrentVersion.versionNo; });
    });
    return apsCurrentVersion;
  }
  function xinlanRenderExecutionBar() {
    const version = apsCurrentVersion;
    const versionNode = e("apsCurrentPlanVersion"), runNode = e("apsCurrentRunId"), stateNode = e("apsExecutionState"), stateHint = e("apsExecutionStateHint"), snapshotNode = e("apsDataSnapshot"), snapshotMeta = e("apsSnapshotMeta"), publishedNode = e("apsPublishedVersion"), publishedMeta = e("apsPublishedMeta");
    if (!version) {
      versionNode && (versionNode.textContent = "未生成");
      runNode && (runNode.textContent = "尚无正式排产运行");
      stateNode && (stateNode.textContent = "暂无排产", stateNode.className = "state-empty");
      stateHint && (stateHint.textContent = "先选择待排产链路并执行正式排产");
      snapshotNode && (snapshotNode.textContent = "未建立");
      snapshotMeta && (snapshotMeta.textContent = "订单、资源和规则将在运算前冻结");
    } else {
      versionNode && (versionNode.textContent = version.versionNo);
      runNode && (runNode.textContent = `${version.runId} · 规则${version.policyVersion}`);
      stateNode && (stateNode.textContent = xinlanVersionStateText(version), stateNode.className = `state-${xinlanVersionStateClass(version.state)}`);
      stateHint && (stateHint.textContent = version.foundationStale ? (version.businessStaleReason || "基础配置已变化，请重新执行正式排产") : version.state === "TRIAL" ? "正在按四项目标排序并按五项目标分配设备与时窗" : version.state === "CONFIRMED" ? "正在执行资源锁定" : version.state === "LOCKED" ? ((version.formalBlockedChainIds?.length || version.formalFailedChainIds?.length) ? `已正式排产${version.lockedChainIds?.length || 0}条；另有${(version.formalBlockedChainIds?.length || 0) + (version.formalFailedChainIds?.length || 0)}条进入风险，详情见失败计算过程与处理建议` : "已排产，最终时窗与资源均已硬锁定，可下发MES") : (version.dispatchStatus === "RECEIVED" ? "MES已接收当前计划版本" : version.dispatchStatus === "SENT" ? "已下发ERP排产表，等待MES回执" : "正式MES下发包已生成，等待接收回执"));
      snapshotNode && (snapshotNode.textContent = version.snapshot.id);
      snapshotMeta && (snapshotMeta.textContent = `${version.snapshot.createdAt} · 校验码${version.snapshot.hash}`);
    }
    if (apsPublishedVersion) {
      publishedNode && (publishedNode.textContent = apsPublishedVersion.versionNo);
      const dispatchText = ({WAITING_DISPATCH:"待下发MES/车间",SENDING:"下发中",SENT:"已下发ERP/待回执",PARTIAL:"部分接收失败",RECEIVED:"MES/车间已接收",FAILED:"下发失败",RECALLED:"已撤回"})[apsPublishedVersion.dispatchStatus] || "待下发MES/车间";
      publishedMeta && (publishedMeta.textContent = `${apsPublishedVersion.publishedAt} · ${dispatchText}`);
    } else {
      publishedNode && (publishedNode.textContent = "—");
      publishedMeta && (publishedMeta.textContent = "尚未形成MES下发包");
    }
    const confirmBtn = e("apsConfirmTrialBtn"), retryBtn = e("apsRetryFailedBtn"), generateBtn = e("apsGenerateTrialBtn"), approvalBtn=e("apsUnlockApprovalBtn"), approvalCount=e("apsUnlockApprovalCount");
    const directFormalIds = [...wt].filter((chainId) => { const chain = E.find((row) => row.id === chainId); return xinlanChainFormalSelectable(chain); }), mesReadonly = xinlanMesReadonlyMode();
    const retryableFailedIds = xinlanRetryableFailedChainIds(version);
    confirmBtn && (confirmBtn.disabled = mesReadonly || !directFormalIds.length || version?.state === "PUBLISHED");
    confirmBtn && (confirmBtn.title = mesReadonly ? "当前链路已下发MES，仅允许导出排产计划" : directFormalIds.length ? `对已勾选的${directFormalIds.length}条待排产链路直接执行正式排产` : "请先勾选待排产链路");
    // 不再要求本轮存在执行版本：刷新页面后 apsCurrentVersion 为 null，但实时硬阻断
    // 链路仍然需要「重试失败」这个入口去复核。
    retryBtn && (retryBtn.disabled = mesReadonly || !retryableFailedIds.length || version?.state === "PUBLISHED");
    retryBtn && (retryBtn.title = mesReadonly ? "当前链路已下发MES，仅允许导出排产计划" : retryableFailedIds.length ? `重新校验${retryableFailedIds.length}条失败或不可排产链路` : "当前没有失败或不可排产批次");
    generateBtn && mesReadonly && (generateBtn.disabled = true, generateBtn.title = "当前链路已下发MES，仅允许导出排产计划");
    const mesBtn = e("mesDispatchDrawerBtn"), dispatchableIds = xinlanSelectedDispatchChainIds();
    mesBtn && (mesBtn.disabled = !dispatchableIds.length || mesReadonly);
    mesBtn && (mesBtn.title = mesReadonly ? "当前链路已下发MES，仅允许导出排产计划" : dispatchableIds.length ? `对已勾选的${dispatchableIds.length}条已排产链路下发MES` : "请先勾选可下发的已排产链路");
    const pendingApprovals=apsUnlockRequests.filter(row=>row.status==="PENDING").length;
    approvalCount && (approvalCount.textContent=String(pendingApprovals));
    approvalBtn && (approvalBtn.classList.toggle("has-pending",pendingApprovals>0));
    window.dispatchEvent(new CustomEvent("xinlan:aps-execution-state-changed",{detail:{versionNo:version?.versionNo||"",state:version?.state||"",dispatchStatus:version?.dispatchStatus||""}}));
  }
  function xinlanBuildPlanVersion(result, snapshot, beforeSchedule, versionNo) {
    const successChainIds = result.schemes.flatMap((row) => row.rows.filter((item) => item.result.planned || item.result.trial || item.result.locked).map((item) => item.chain.id));
    const failedChainIds = [...new Set([
      ...result.exceptions.map((item) => item.chain.id),
      ...result.blocked.map((item) => item.chain.id),
    ])];
    const version = {
      versionNo,
      runId: result.id,
      state: "TRIAL",
      createdAt: xinlanExecutionNow(),
      createdBy: xinlanCurrentGanttUser(),
      policyVersion: result.policy?.version || "默认规则",
      foundationHash:xinlanFoundationHash(),
      foundationStale:false,
      snapshot,
      beforeSchedule,
      schedule: xinlanCaptureScheduleSnapshot(),
      scope: result.scope,
      successChainIds,
      failedChainIds,
      summary: {
        schemeTotal: result.schemeTotal,
        batchTotal: result.total,
        planned: result.planned,
        failed: result.exceptions.length,
        blocked: result.blocked.length,
      },
    };
    apsPlanVersions.unshift(version);
    apsCurrentVersion = version;
    const yarnPush = xinlanPushTrialYarnWarnings(version);
    apsExecutionAudit.unshift({ at: version.createdAt, action: "正式排产计算", versionNo, operator: xinlanCurrentGanttUser(), detail: `${version.summary.planned}批次完成时窗计算，${yarnPush?.shortageCount || 0}批次纱线缺口已推送库存预警，${failedChainIds.length}批次其他原因待处理` });
    result.planVersion = version;
    xinlanRenderExecutionBar();
    ce();
    return version;
  }
  // 后端闸门文案是「订单号/批次号 未通过 检查项」的分号拼接，按批次号或订单号
  // 归属筛出属于本链路的行；一行都对不上时调用方退回全量，保证失败卡片不会空着原因。
  function xinlanBackendChainBatchTokens(chain) {
    return [
      String(xinlanChainBatchNo(chain) || "").trim(),
      String(chain?.batchNo || "").replace(/^拟/, "").trim(),
    ].filter((value) => value && value !== "—" && !value.startsWith("数据库"));
  }
  function xinlanBackendBlockLineMatches(line, chain) {
    const tokens = xinlanBackendChainBatchTokens(chain);
    // 批次号是主判据：同订单多批次（MW262002 的整缸 + 尾量）时按订单号兜底匹配
    // 会把兄弟批次的阻断原因挂到本链路上，两条链路显示同一段话。
    if (tokens.some((value) => line.includes(value))) return true;
    const orderNo = String(chain?.order || "").trim();
    if (!orderNo || !line.includes(orderNo)) return false;
    // 文案里出现同订单其他批次号时，这行属于兄弟批次，不是本链路的原因。
    const siblingTokens = E
      .filter((row) => row && row.order === chain.order && row.id !== chain.id)
      .flatMap((row) => xinlanBackendChainBatchTokens(row));
    return !siblingTokens.some((value) => line.includes(value));
  }
  async function xinlanConfirmCurrentTrial() {
    const requestedIds = xinlanPendingFormalChainIds();
    if (!requestedIds.length) { he("请先勾选待排产链路", "error"); return false; }
    const version = xinlanEnsureFormalVersion(requestedIds);
    if (!version || !["TRIAL", "CONFIRMED", "LOCKED"].includes(version.state)) { he("当前没有可正式排产的计算结果", "error"); return false; }

    const pendingIds = requestedIds.filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return chain && !chain.linkedScheduled && "locked" !== gt(chain);
    });
    if (!pendingIds.length) { he("当前勾选链路没有待正式排产的数据", "error"); return false; }

    const clone = (value) => JSON.parse(JSON.stringify(value));
    const restore = (target, snapshot) => {
      Object.keys(target).forEach((key) => delete target[key]);
      Object.assign(target, clone(snapshot));
    };
    const issueRecord = (chain, issues, category = "正式排产阻断") => {
      // 摘要按硬约束优先级取首要原因。原纱供应是风险/保障项，钢筘和
      // 织轴的容量及时窗是正式排产硬阻断；不能因 checks 数组中 yarn
      // 排在 reed 前面，就把钢筘缺口显示成“原纱缺口”。
      const issuePriority = (item) => {
        const text = `${item?.title || ""}${item?.detail || ""}`;
        // 没有染色/织造任务时，织轴、钢筘、资源都无法核算，任务完整性才是根因。
        if (/任务完整性|任务链|缺少染色任务|缺少织造任务|染色与织造任务均缺失/.test(text)) return 5;
        if (/钢筘|钢扣/.test(text)) return 10;
        if (/织轴|空轴/.test(text)) return 20;
        if (/任务链|染色任务|织造任务/.test(text)) return 30;
        if (/设备|机台|时窗|时间窗口/.test(text)) return 40;
        if (/原纱|纱线|现货|库存|入库/.test(text)) return 50;
        return 60;
      };
      const normalizeIssue = (item) => {
        const next = { ...(item || {}) };
        const titleText = String(next.title || "");
        const detailText = String(next.detail || "");
        // 后端有时把资源证据中的“原纱缺口”复用到钢筘阻断项的 detail，
        // 但钢筘证据必须由钢筘资源卡提供，不能继续显示为原纱字段。
        if (/钢筘|钢扣/.test(titleText) && !/钢筘|钢扣/.test(detailText)) {
          next.detail = "钢筘时窗容量不足，请调整织造时窗、拆批错峰或补充钢筘后重排。";
        }
        return next;
      };
      const normalizedIssues = (issues || []).map(normalizeIssue);
      const first = [...normalizedIssues].sort((a, b) => issuePriority(a) - issuePriority(b))[0] || {};
      const title = first.title || `${chain.order}/${chain.id}正式排产条件未满足`;
      const detail = first.detail || "请处理阻断条件后重新正式排产。";
      const action = /钢筘|钢扣/.test(`${title}${detail}`)
        ? "调整织造时窗或补充对应规格钢筘后重新正式排产"
        : /纱线|现货|库存|入库/.test(`${title}${detail}`)
          ? "进入纱线库存预警完成采购入库并同步"
        : /织轴/.test(`${title}${detail}`)
          ? "检查织轴台账与目标织机时窗"
          : /钢筘/.test(`${title}${detail}`)
            ? "检查钢筘规格是否在台账中存在"
            : /设备|机台|时窗/.test(`${title}${detail}`)
              ? "定位对应甘特图并处理资源时窗冲突"
              : "修复当前数据或资源条件后重新正式排产";
      return {
        category,
        reason: detail,
        title,
        suggestion: action,
        issues: normalizedIssues.map((item) => ({ title: item.title || "校验未通过", detail: item.detail || "请处理后重试" })),
        checkedAt: xinlanExecutionNow(),
        versionNo: version.versionNo,
      };
    };
    const markAllGlobalBlock = (title, detail) => {
      pendingIds.forEach((chainId) => {
        const chain = E.find((row) => row.id === chainId);
        if (chain) chain.formalScheduleException = issueRecord(chain, [{ title, detail }]);
      });
      version.formalBlockedChainIds = [...new Set([...(version.formalBlockedChainIds || []), ...pendingIds])];
      version.state = version.lockedChainIds?.length ? "LOCKED" : "BLOCKED";
      const affectedSchemeIds = [...new Set(
        pendingIds
          .map((chainId) => E.find((chain) => chain.id === chainId))
          .map((chain) => (chain ? Ft(chain) : ""))
          .filter(Boolean),
      )];
      xinlanRenderExecutionBar();
      ce(affectedSchemeIds);
      he(`${pendingIds.length}条链路未正式排产，详情见“失败计算过程与处理建议”`, "error");
      return false;
    };

    const currentPolicyVersion = window.XinlanAPSPolicy?.getConfig?.().version || "默认规则";
    if (version.policyVersion !== currentPolicyVersion) return markAllGlobalBlock("排产规则版本已变化", `系统设置已从${version.policyVersion}变更为${currentPolicyVersion}，请重新执行正式排产。`);
    if (version.foundationStale || version.foundationHash !== xinlanFoundationHash()) return markAllGlobalBlock("基础数据已变化", "工艺、产能或资源日历已变化，请重新执行正式排产。 ");

    // 只锁定本轮联合排产生成的方案；历史遗留方案不由这里处置。
    // 后端硬约束未通过时如实阻断，不能在页面上假装锁定造成与数据库不一致。
    const backendPlans = (version.backendPlans?.length ? version.backendPlans : xinlanBackendSchedulePlans).filter(
      (plan) => plan?.id && String(plan.status || "").toUpperCase() === "TRIAL",
    );
    // 后端门槛未通过时按分号拆成逐链路的原因条目，交给下面的循环按批次归属分发，
    // 不再压成一条所有链路共用的全局文案（那样看不出这条链路到底卡在哪一项）。
    const backendBlockLines = [];
    if (backendPlans.length && window.XinlanBackend?.schedule?.confirm) {
      const backendFailures = [];
      for (const backendPlan of backendPlans) {
        try {
          await window.XinlanBackend.schedule.confirm(
            backendPlan.id,
            "前端确认 CP-SAT 排产结果",
            version.backendBatchIds || [],
          );
        } catch (error) {
          // 方案已是确认态时后端拒绝重复确认，这属于已达目标，不算失败。
          if (String(error?.message || "").includes("不能重复确认")) continue;
          backendFailures.push(error?.message || "正式排产确认失败");
        }
      }
      if (backendFailures.length) {
        backendBlockLines.push(
          ...backendFailures
            .join("；")
            .split("；")
            .map((line) => line.replace(/^存在硬约束未通过，不能正式排产：/, "").trim())
            .filter(Boolean),
        );
      }
    }

    const masterState = window.XinlanMasterData?.state;
    const locked = [], blocked = [], failed = [];
    const formalAt = xinlanExecutionNow();
    const mainReceiptNo = version.lockReceiptNo || `LCK-${xinlanExecutionCompactDate()}-${String(apsPlanVersions.length).padStart(3, "0")}`;
    const aggregateReceipt = version.resourceReceipt || { receiptNo: mainReceiptNo, versionNo: version.versionNo, lockedAt: formalAt, operator: xinlanCurrentGanttUser(), chains: [] };

    for (const [chainIndex, chainId] of pendingIds.entries()) {
      // 正式排产会在每条链路上重新搜索设备、织轴、钢筘和时窗。
      // 让出一次事件循环，避免多条链路连续执行时浏览器被长任务锁死。
      await xinlanYieldToBrowser();
      const chain = E.find((row) => row.id === chainId);
      if (!chain) continue;
      // 本次正式排产开始后即消费“重试”授权；若仍失败，将写入新的阻断结论并再次保持不可选。
      delete chain.formalRetryRequested;
      const chainVersion = {
        ...version,
        state: "LOCKED",
        successChainIds: [chainId],
        lockReceiptNo: `${mainReceiptNo}-${String(chainIndex + 1).padStart(2, "0")}`,
        lockedAt: formalAt,
        lockedBy: xinlanCurrentGanttUser(),
      };
      const readiness = xinlanChainFormalReadinessCheck(chain);
      const readinessIssues = [...readiness.blockers, ...readiness.blockingWarnings].map((item) => ({
        title: item.label || item.key || "正式排产前置条件未满足",
        detail: item.detail || item.status || "请处理当前硬阻断后重新正式排产",
      }));
      // 后端闸门没过时本轮一条都不锁。把本页前置检查的阻断项与后端自己的结论并排列进
      // 「失败计算过程与处理建议」，两处口径不一致时用户能直接看出该信哪一处。
      if (backendBlockLines.length) {
        const ownLines = backendBlockLines.filter((line) => xinlanBackendBlockLineMatches(line, chain));
        chain.formalScheduleException = issueRecord(
          chain,
          [
            ...readinessIssues,
            {
              title: "正式排产校验",
              detail: `${(ownLines.length ? ownLines : backendBlockLines).join("；")}（按实时资源占用复核，未通过即不锁定资源）`,
            },
          ],
          "正式排产校验未通过",
        );
        blocked.push(chainId);
        continue;
      }
      if (!readiness.runnable) {
        chain.formalScheduleException = issueRecord(chain, readinessIssues.length ? readinessIssues : [{ title: "正式排产前置条件未满足", detail: "当前链路存在硬阻断，未参与本次正式排产。" }]);
        blocked.push(chainId);
        continue;
      }
      const lifecycleCheck = window.XinlanAPSClosedLoop?.validateLifecycle?.(chainVersion, "lock");
      if (lifecycleCheck && !lifecycleCheck.ok) {
        chain.formalScheduleException = issueRecord(chain, lifecycleCheck.issues);
        blocked.push(chainId);
        continue;
      }

      const finalWindowIssues = Ct(chain).filter((plan) => !plan.machine || !plan.start).map((plan) => `${plan.id}缺少最终设备或时窗`);
      if (finalWindowIssues.length) {
        chain.formalScheduleException = issueRecord(chain, [{ title: "最终时窗未形成", detail: finalWindowIssues.join("；") }]);
        blocked.push(chainId);
        continue;
      }
      const chainBackup = clone(chain);
      const planBackups = new Map(Ct(chain).map((plan) => [plan.id, clone(plan)]));
      const masterBackup = masterState ? clone(masterState) : null;
      try {
        chain.trialScheduled = false;
        chain.planConfirmed = true;
        chain.planConfirmedAt = formalAt;
        chain.linkedScheduled = true;
        chain.softReserved = false;
        chain.stage = "linkedScheduled";
        chain.linkedScheduledAt = formalAt;
        chain.yarnAllocatedAt = formalAt;
        chain.finalWindowCheckedAt = formalAt;
        chain.finalWindowSource = "基于最新设备日历、工装状态、现货库存、采购计划到货与供应承诺计算并复核最终时窗";
        chain.planVersionNo = version.versionNo;
        delete chain.formalScheduleException;
        Ct(chain).forEach((plan) => {
          plan.status = "locked";
          plan.taskStage = "linkedScheduled";
          plan.softReserved = false;
          plan.hardReserved = true;
          plan.finalWindowConfirmedAt = formalAt;
          plan.finalWindowLocked = true;
          plan.planVersionNo = version.versionNo;
          if (plan.process === "织造") {
            const reedCheck = U(plan, chain);
            if (!reedCheck.assigned && reedCheck.ready) plan.reed = reedCheck.recommendedCode;
          }
        });
        const receipt = window.XinlanAPSClosedLoop?.afterLock?.(chainVersion);
        if (!receipt || receipt.chains.length !== 1) throw new Error("资源锁定回执未完整生成");
        const row = receipt.chains[0];
        if (!row.machines?.length || !row.beams?.length || !row.reed || !row.yarn?.code || row.yarn.code === "—") throw new Error("资源锁定明细不完整");
        aggregateReceipt.chains = aggregateReceipt.chains.filter((item) => item.chainId !== chainId);
        aggregateReceipt.chains.push(row);
        window.XinlanYarnInventoryBridge?.markFormal?.(version.versionNo, [chainId]);
        locked.push(chainId);
      } catch (error) {
        restore(chain, chainBackup);
        planBackups.forEach((snapshot, id) => {
          const plan = A.find((row) => row.id === id);
          if (plan) restore(plan, snapshot);
        });
        if (masterState && masterBackup) restore(masterState, masterBackup);
        chain.formalScheduleException = issueRecord(chain, [{ title: "正式排产执行失败", detail: error?.message || "资源锁定异常" }], "正式排产失败");
        failed.push(chainId);
      }
    }

    version.lockReceiptNo = mainReceiptNo;
    version.lockedBy = xinlanCurrentGanttUser();
    version.lockScope = "按生产批次逐链路执行：复核最终时窗 + 机台/织轴硬锁定 + 钢筘规格数量/时窗硬占用 + 原纱最迟到仓约束";
    version.lockedChainIds = [...new Set([...(version.lockedChainIds || []), ...locked])];
    version.formalBlockedChainIds = blocked;
    version.formalFailedChainIds = failed;
    version.formalAttemptAt = formalAt;
    version.resourceReceipt = aggregateReceipt;
    if (locked.length) {
      version.state = "LOCKED";
      version.confirmedAt = version.confirmedAt || formalAt;
      version.lockedAt = formalAt;
    } else if (version.state !== "LOCKED") {
      // 所有选中链路均未通过正式排产时，版本必须进入阻断态；
      // 保持 TRIAL 会让执行栏继续显示“计算中”，与链路和方案结论不一致。
      version.state = blocked.length || failed.length ? "BLOCKED" : "TRIAL";
    }
    version.schedule = xinlanCaptureScheduleSnapshot();
    version.summary = { ...(version.summary || {}), formalLocked: version.lockedChainIds.length, formalBlocked: blocked.length, formalFailed: failed.length };
    apsExecutionAudit.unshift({
      at: formalAt,
      action: "正式排产",
      versionNo: version.versionNo,
      operator: xinlanCurrentGanttUser(),
      detail: `逐链路执行：成功${locked.length}条，阻断${blocked.length}条，执行失败${failed.length}条；阻断详情已写入失败计算过程与处理建议`,
    });
    // 正式排产只更新本轮链路所属方案的总览行。先局部重绘，再强制同步后端
    // 织造任务；否则旧试排任务已被取消、新任务已正式锁定，但页面仍可能显示
    // 旧 task.beam_ids，形成“需求2根、页面显示旧3根”的假象。
    const affectedSchemeIds = [...new Set(
      pendingIds
        .map((chainId) => E.find((chain) => chain.id === chainId))
        .map((chain) => (chain ? Ft(chain) : ""))
        .filter(Boolean),
    )];
    xinlanRenderExecutionBar();
    ce(affectedSchemeIds);
    if (locked.length && window.XinlanScheduleApi?.sync) {
      try {
        await window.XinlanScheduleApi.sync(true, { workshop: "织造" });
      } catch (error) {
        console.warn("正式排产后织造任务同步失败，页面可刷新后重试", error);
      }
      // 上面那次局部重绘可能被总览同步占用挡掉，或仍拿的是同步前的任务时窗，
      // 导致行外壳已变「已排」而行内结论还停在 STEP 3。同步落定后再重绘一次本轮方案。
      ce(affectedSchemeIds);
    }
    if (locked.length && !blocked.length && !failed.length) he(`${locked.length}条链路已正式排产并锁定资源`, "success");
    else if (locked.length) he(`正式排产完成：成功${locked.length}条，阻断${blocked.length}条，失败${failed.length}条；详情见“失败计算过程与处理建议”`, "warning");
    else he(`本次没有链路完成正式排产；${blocked.length + failed.length}条详情见“失败计算过程与处理建议”`, "error");
    return locked.length ? version : false;
  }
  function xinlanLockCurrentVersion() {
    return xinlanConfirmCurrentTrial();
  }
  function xinlanPublishCurrentVersion(options = {}) {
    const version = apsCurrentVersion;
    if (!version || version.state !== "LOCKED") { he("只有已排产的计划版本才能生成MES下发包", "error"); return null; }
    const allLockedChainIds = (version.lockedChainIds?.length ? version.lockedChainIds : version.successChainIds)
      .filter((chainId) => E.find((row) => row.id === chainId)?.linkedScheduled);
    const requestedChainIds = Array.isArray(options.chainIds) && options.chainIds.length
      ? [...new Set(options.chainIds)]
      : allLockedChainIds;
    const publishChainIds = requestedChainIds.filter((chainId) => allLockedChainIds.includes(chainId));
    if (!publishChainIds.length) { he("请先勾选已排产链路", "error"); return null; }
    version.publishedAt = xinlanExecutionNow();
    version.publishReceiptNo = version.publishReceiptNo || `PUB-${xinlanExecutionCompactDate()}-${String(apsPlanVersions.length).padStart(3, "0")}`;
    version.dispatchStatus = "WAITING_DISPATCH";
    version.dispatchReceiptNo = "";
    version.publishedChainIds = [...new Set([...(version.publishedChainIds || []), ...publishChainIds])];
    version.dispatchScopeChainIds = [...publishChainIds];
    version.state = allLockedChainIds.every((chainId) => version.publishedChainIds.includes(chainId)) ? "PUBLISHED" : "LOCKED";
    publishChainIds.forEach((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      if (!chain) return;
      chain.published = true;
      chain.publishedAt = version.publishedAt;
      chain.publishedVersion = version.versionNo;
      Ct(chain).forEach((plan) => {
        plan.publishStatus = "waiting_dispatch";
        plan.publishedAt = version.publishedAt;
        plan.publishedVersion = version.versionNo;
      });
    });
    apsPublishedVersion = version;
    apsExecutionAudit.unshift({ at: version.publishedAt, action: "生成MES下发包", versionNo: version.versionNo, operator: xinlanCurrentGanttUser(), detail: `已冻结${publishChainIds.length}个生产批次并生成不可变MES下发包` });
    xinlanRenderExecutionBar();
    Pt();
    ce();
    if (!options?.silent) {
      Je("MES下发包已生成", `<div class="aps-publish-receipt"><div class="aps-publish-receipt-head"><i>✓</i><div><b>计划版本已冻结，可下发MES</b><div class="aps-version-sub">当前版本已形成不可变下发包，后续由联动排产总览完成发送和回执处理。</div></div></div><div class="aps-publish-grid"><div><span>计划版本</span><b>${F(version.versionNo)}</b></div><div><span>技术发布回执</span><b>${F(version.publishReceiptNo)}</b></div><div><span>生成时间</span><b>${F(version.publishedAt)}</b></div><div><span>生产批次</span><b>${publishChainIds.length}个</b></div><div><span>下发目标</span><b>MES生产执行系统</b></div><div><span>下发状态</span><b style="color:#e6a23c">等待发送</b></div></div></div>`, () => true, "关闭");
      e("modalCancel").style.display = "none";
    }
    return version;
  }

  function xinlanCreateLocalReschedule(payload = {}) {
    const taskIds = [...new Set(payload.taskIds || [])];
    if (!taskIds.length) return { ok:false, message:"没有可调整的受影响任务" };
    const beforeSchedule = xinlanCaptureScheduleSnapshot();
    const snapshot = xinlanCaptureDataSnapshot();
    const applied = [], failed = [];
    taskIds.forEach((taskId) => {
      const plan = A.find((row) => row.id === taskId);
      if (!plan) return failed.push(`${taskId}不存在`);
      if (plan.status === "completed") return failed.push(`${taskId}已完工`);
      const adjustment = (payload.adjustments || []).find((row) => row.taskId === taskId) || {};
      if (adjustment.machine && me(adjustment.machine)) plan.machine = adjustment.machine;
      if (adjustment.start) plan.start = String(adjustment.start).replaceAll("/","-").slice(0,10);
      else if (plan.start) plan.start = H(W(j(String(plan.start).replaceAll("/","-").slice(0,10)), Number(payload.shiftDays || 1)));
      plan.status = "trial";
      plan.taskStage = "local_rescheduled";
      plan.softReserved = true;
      plan.hardReserved = false;
      plan.localRescheduleReason = payload.reason || "异常局部重排";
      applied.push(plan);
    });
    if (!applied.length) return { ok:false, message:failed.join("；") || "没有可调整任务" };
    const chainIds = [...new Set(applied.map((plan) => E.find((chain) => Ct(chain).some((row) => row.id === plan.id))?.id).filter(Boolean))];
    const versionNo = `PLAN-${xinlanExecutionCompactDate()}-L${String(apsVersionSeq++).padStart(2,"0")}`;
    const version = {
      versionNo, runId:`LOCAL-${Date.now()}`, state:"TRIAL", createdAt:xinlanExecutionNow(), createdBy:xinlanCurrentGanttUser(),
      policyVersion:window.XinlanAPSPolicy?.getConfig?.().version || "默认规则", foundationHash:xinlanFoundationHash(), foundationStale:false,
      snapshot, beforeSchedule, schedule:xinlanCaptureScheduleSnapshot(), scope:"局部重排", successChainIds:chainIds, failedChainIds:[],
      summary:{schemeTotal:new Set(applied.map(row=>row.order)).size,batchTotal:chainIds.length,planned:chainIds.length,failed:0,blocked:0},
      localReschedule:true, localReason:payload.reason || "异常局部重排", sourceEventId:payload.eventId || ""
    };
    apsPlanVersions.unshift(version); apsCurrentVersion=version;
    apsExecutionAudit.unshift({at:version.createdAt,action:"异常局部重排",versionNo,operator:xinlanCurrentGanttUser(),detail:`仅调整${applied.length}项受影响任务；原因：${version.localReason}`});
    xinlanRenderExecutionBar(); Pt(); ce();
    window.dispatchEvent(new CustomEvent("xinlan:p1:local-version-created",{detail:{versionNo,taskIds:applied.map(row=>row.id),eventId:payload.eventId||""}}));
    return {ok:true,version,applied:applied.map(row=>row.id),failed};
  }
  function xinlanInvalidateForBusinessChange(detail = {}) {
    if (!apsCurrentVersion) return false;
    apsCurrentVersion.foundationStale = true;
    apsCurrentVersion.businessStaleReason = detail.reason || "上游订单或执行数据发生变化";
    apsExecutionAudit.unshift({at:xinlanExecutionNow(),action:"计划版本失效",versionNo:apsCurrentVersion.versionNo,operator:detail.operator||"系统",detail:apsCurrentVersion.businessStaleReason});
    xinlanRenderExecutionBar();
    return true;
  }
  window.addEventListener("xinlan:p1:plan-invalidated",(event)=>xinlanInvalidateForBusinessChange(event.detail||{}));
  window.addEventListener("xinlan:p1:dispatch-status",(event)=>{
    const detail=event.detail||{}, version=apsPlanVersions.find(row=>row.versionNo===detail.versionNo)||apsPublishedVersion;
    if(!version)return;
    version.dispatchStatus=detail.status||version.dispatchStatus;
    version.dispatchReceiptNo=detail.receiptNo||version.dispatchReceiptNo||"";
    version.dispatchAt=detail.at||version.dispatchAt||"";
    const dispatchChainIds = detail.chainIds?.length
      ? detail.chainIds
      : (version.dispatchScopeChainIds?.length ? version.dispatchScopeChainIds : (version.lockedChainIds?.length ? version.lockedChainIds : version.successChainIds));
    dispatchChainIds.forEach(chainId=>{const chain=E.find(row=>row.id===chainId);if(!chain)return;chain.dispatchStatus=version.dispatchStatus;chain.mesDispatched=version.dispatchStatus==="RECEIVED";Ct(chain).forEach(plan=>{plan.publishStatus=version.dispatchStatus==="RECEIVED"?"received":version.dispatchStatus.toLowerCase();if(version.dispatchStatus==="RECEIVED")plan.taskStage="received";});});
    xinlanRenderExecutionBar(); Pt(); ce();
  });

  function xinlanRetryableFailedChainIds(version) {
    const recorded = [
      ...(version?.failedChainIds || []),
      ...(version?.formalBlockedChainIds || []),
      ...(version?.formalFailedChainIds || []),
      // 正式排产失败记录属于链路自身的当前状态；即使版本记录被刷新，
      // 仍应允许“重试失败”找到该链路。
      ...E.filter((chain) => chain?.formalScheduleException).map((chain) => chain.id),
    ];
    // 卡片「不可排产」还有第二条来源：后端就绪性的实时结论（设备时窗重叠、缺机台/
    // 织轴/钢筘、任务不完整等）。执行记录只存在内存里，刷新页面就清零，会出现
    // “卡片红着、按钮说没有失败批次”的两套真值。这里把实时硬阻断一并纳入，
    // 判据与卡片的 !precheck.runnable 同口径；原纱缺口和交期风险是 warn，不进这里。
    const recordedIds = new Set(recorded);
    const liveBlocked = E.filter((chain) => {
      if (!chain?.id || chain.linkedScheduled || recordedIds.has(chain.id)) return false;
      return !xinlanChainPreScheduleCheck(chain).runnable;
    }).map((chain) => chain.id);
    return [...new Set([...recorded, ...liveBlocked])].filter(
      (chainId) => E.some((chain) => chain.id === chainId && !chain.linkedScheduled),
    );
  }
  function xinlanYieldToBrowser() {
    return new Promise((resolve) => setTimeout(resolve, 0));
  }
  function xinlanShortUnlockRequestNo(value) {
    const text = String(value || "");
    return text.length > 20 ? `${text.slice(0, 12)}…${text.slice(-6)}` : text;
  }
  function xinlanRetryFailedVersion() {
    const version = apsCurrentVersion;
    const retryableIds = xinlanRetryableFailedChainIds(version);
    if (!retryableIds.length) return he("当前没有失败或不可排产批次", "error");
    const runnable = [], blocked = [];
    retryableIds.forEach((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      if (!chain || chain.linkedScheduled) return;
      const check = xinlanChainPreScheduleCheck(chain);
      if (check.runnable) runnable.push(chain);
      else blocked.push({ chain, issue: check.blockers[0] || check.blockingWarnings?.[0] || check.warnings[0] });
    });
    if (!runnable.length) {
      return Je("重试批次仍不可排产", `<div class="modal-tip">系统已重新执行前置检查，这些批次仍存在硬阻断。</div><div class="conflict-list">${blocked.map(({chain, issue}) => `<div class="conflict-item"><div class="conflict-title">${F(chain.order)} / ${F(xinlanChainBatchNo(chain))}</div><div class="conflict-desc">${F(issue?.label || "前置条件")}：${F(issue?.status || "未通过")}；${F(issue?.detail || "请处理后重试")}</div></div>`).join("")}</div>`, () => true, "关闭");
    }
    wt.clear();
    runnable.forEach((chain) => {
      chain.formalRetryRequested = true;
      wt.add(chain.id);
    });
    ce();
    he(`已纳入${runnable.length}个可重试批次，开始重新执行正式排产`, "success");
    // “重试失败”只重算失败/阻断且本次复核已满足前置条件的链路，
    // 不因它们属于同一方案而把普通待排链路一并带入。
    xinlanStartTrialRun("selected", "scheme");
  }
  // 上一轮未锁定的计算结果在新一轮开始前清理，避免旧结果残留；已正式锁定的链路不受影响。
  function xinlanResetUnconfirmedTrialChains(chainIds = null) {
    const scopedIds = chainIds ? new Set(chainIds) : null;
    E.forEach((chain) => {
      if (scopedIds && !scopedIds.has(chain.id)) return;
      if (!chain.trialScheduled || chain.linkedScheduled) return;
      // 正式排产失败记录保留到本批次新的权威 readiness 成功，或下一次正式排产开始。
      // 页面重绘/打开详情的本地前置检查不能清除它。
      delete chain.formalScheduleException;
      chain.trialScheduled = false;
      chain.planConfirmed = false;
      chain.softReserved = false;
      chain.stage = "generated";
      delete chain.trialScheduledAt;
      Ct(chain).forEach((plan) => {
        if (plan.hardReserved || plan.status === "running") return;
        plan.softReserved = false;
        plan.status = "unscheduled";
        plan.taskStage = "generated";
        plan.start = "";
        if (plan.deviceMode !== "fixed") plan.machine = "";
      });
    });
  }
  // generate 重建任务链后（“需重新生成”链路），页面任务、方案和就绪性桥接还停留在旧方案；
  // 必须先整体同步一次再继续确认，否则织造资源面板仍显示旧方案的“待生成”，
  // 确认环节也会拿旧方案的就绪性结论把已成功的后端确认误判成阻断。
  function xinlanResyncOverviewAfterRegeneration() {
    return new Promise((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        window.removeEventListener("xinlan:readiness-loaded", onLoaded);
        resolve(true);
      };
      const onLoaded = () => finish();
      const timer = window.setTimeout(finish, 10000);
      window.addEventListener("xinlan:readiness-loaded", onLoaded);
      void Promise.resolve(window.XinlanScheduleApi?.sync?.(true)).catch(() => finish());
    });
  }
  async function xinlanStartTrialRun(mode, scope) {
    if (apsRunToken?.running) return he("已有正式排产运算正在执行", "error");
    // 先确定本轮真正参与的链路，再只清理这些链路的旧试排状态。
    // 旧实现无条件清理全局未锁定链路，会让“重排一条链路”改变其他链路。
    const runPreview = xinlanSchemesForRun(mode, scope);
    const runChainIds = new Set(runPreview.flatMap((row) => row.targets.map((chain) => chain.id)));
    // generate 会把"需重新生成"链路的旧方案整体换成新方案（旧方案作废），
    // 页面任务映射与就绪性桥接必须随后刷新，确认环节才不会拿旧方案结论误判。
    const regenerableChainIds = [...runChainIds].filter((chainId) => {
      const chain = E.find((row) => row.id === chainId);
      return Boolean(chain && xinlanChainTaskRegenerable(chain));
    });
    const runBatchMappings = runPreview.flatMap((row) => row.targets.map((chain) => {
      const order = O.find((item) => item.order === chain.order);
      const batch = (order?.dbBatches || []).find((item) => String(item.batch_no || "") === String(chain.batchNo || ""));
      const batchId = Number(chain.batchId || chain.batch_id || batch?.id || 0);
      return { chain, batchId };
    }));
    const missingRunBatchMappings = runBatchMappings.filter((item) => !Number.isInteger(item.batchId) || item.batchId <= 0);
    // 空 batch_ids 在后端兼容语义中代表“整方案确认”。选中链路无法映射
    // 到数据库批次时必须失败关闭，不能把同订单的兄弟批次一并正式排产。
    if (missingRunBatchMappings.length) {
      apsRunToken.running = false;
      const labels = missingRunBatchMappings
        .map(({ chain }) => `${chain.order}/${xinlanChainBatchNo(chain)}`)
        .join("、");
      he(`正式排产已阻断：${labels} 未找到数据库批次 ID，请刷新订单批次后重试`, "error");
      return;
    }
    const runBatchIds = [...new Set(runBatchMappings.map((item) => item.batchId))];
    xinlanResetUnconfirmedTrialChains(runChainIds);
    const snapshot = xinlanCaptureDataSnapshot(),
      beforeSchedule = xinlanCaptureScheduleSnapshot(),
      versionNo = `PLAN-${xinlanExecutionCompactDate()}-V${String(apsVersionSeq++).padStart(2, "0")}`;
    const selectedOrders = [...new Set(runPreview.flatMap((row) => row.targets.map((chain) => chain.order)).filter(Boolean))];
    const stages = [
      ["冻结数据快照", `本次按${selectedOrders.length}张订单、${runChainIds.size}条链路、${runBatchIds.length}个批次排产（页面快照共${snapshot.counts.orders}张订单）`],
      ["执行前置条件检查", "校验工艺、现货、日历、设备、织轴和既有锁定占用，并校验钢筘规格库存、数采在机及目标占用时窗"],
      ["生成候选资源池", "按工艺能力、设备状态和目标时窗形成合法候选"],
      ["全局优化与时窗计算", "按规则版本进行方案排序、设备选择和跨车间衔接"],
      ["最终硬约束复核", "复核交期、现货齐套、资源冲突和批次数量守恒"],
      ["正式排产与资源锁定", `写入${versionNo}并锁定机台、原纱和织轴，同时形成钢筘规格数量时窗预占`],
    ];
    const rows = stages.map((stage, index) => `<div class="aps-progress-step" id="apsProgressStep${index}"><i>${index + 1}</i><div><b>${F(stage[0])}</b><div class="aps-version-sub">${F(stage[1])}</div></div><span>等待</span></div>`).join("");
    Je("正式排产进度", `<div class="aps-progress-shell"><div class="aps-progress-head"><div class="aps-progress-spinner"></div><div class="aps-progress-copy"><b id="apsProgressTitle">正在建立数据快照</b><span id="apsProgressText">系统将一次性完成最终时窗计算和资源硬锁定，不再生成独立排产方案。</span></div><div class="aps-progress-percent" id="apsProgressPercent">0%</div></div><div class="aps-progress-track"><div class="aps-progress-bar" id="apsProgressBar"></div></div><div class="aps-progress-list">${rows}</div></div>`, () => false, "执行中");
    e("modalConfirm").disabled = true;
    e("modalCancel").style.display = "none";
    apsRunToken = { running: true, versionNo };
    let index = 0;
    const next = async () => {
      if (!apsRunToken?.running) return;
      if (index > 0) {
        const previous = e(`apsProgressStep${index - 1}`);
        previous?.classList.remove("running");
        previous?.classList.add("done");
        previous && (previous.querySelector("i").textContent = "✓", previous.querySelector("span").textContent = "完成");
      }
      // 第 6 步结束后还要执行真正的候选资源搜索和锁定，不能提前显示 100%。
      const percent = index === stages.length ? 95 : Math.round((index / stages.length) * 100);
      e("apsProgressBar") && (e("apsProgressBar").style.width = `${percent}%`);
      e("apsProgressPercent") && (e("apsProgressPercent").textContent = `${percent}%`);
      if (index === stages.length) {
        try {
          // 进度动画结束后才进入真正的计算阶段；先把状态更新画出来，
          // 再开始后端请求和前端时窗计算，避免用户看到 100% 后页面假死。
          e("apsProgressTitle") && (e("apsProgressTitle").textContent = "正在执行实际排产计算");
          e("apsProgressText") && (e("apsProgressText").textContent = `正在处理${runBatchIds.length}个生产批次，页面仍可响应，请稍候。`);
          await xinlanYieldToBrowser();
          xinlanBackendSchedulePlans = [];
          if (window.XinlanBackend?.schedule?.generate && selectedOrders.length) {
            try {
              // 一次联合排产覆盖全部勾选订单。逐单生成会得到多个互不占用的方案，
              // 逐条确认时后一个必然撞上前一个刚锁定的设备时窗（machine_window 硬阻断）。
              const backendPlan = await Promise.race([
                window.XinlanBackend.schedule.generate(
                  selectedOrders,
                  `正式排产 CP-SAT · ${versionNo}`,
                  runBatchIds,
                ),
                new Promise((_, reject) => setTimeout(() => reject(new Error("正式排产计算超时，请检查工艺计量单位、设备产能和服务状态后重试")), 120000)),
              ]);
              if (backendPlan) xinlanBackendSchedulePlans = [backendPlan];
            } catch (error) {
              // 两类「本轮没有可建链批次」都只提示、不中断页面计算：
              // ① 订单没有 READY 批次（已排产或还没确认备料）；
              // ② 尾量全部选了「进入合缸候选池 / 进入未排数」，按协议 §4.1 属未确认部分，
              //    后端拒绝建链（文案见 schedule/service.py::generate_plan）。
              // 不吞掉的话第②类会弹红色「正式排产失败」，把正常等待配缸当成异常。
              const blockMessage = String(error?.message || "");
              const tailWaiting = blockMessage.includes("没有已确认进入本轮生产的批次");
              if (!tailWaiting && !blockMessage.includes("没有可生成链路的生产批次")) throw error;
              he(
                tailWaiting
                  ? `${selectedOrders.join("、")} 的尾量正在等待合缸配缸，本轮仅完成页面时窗计算`
                  : `${selectedOrders.join("、")} 本轮没有可排批次，仅完成页面时窗计算`,
                "warn",
              );
            }
            if (xinlanBackendSchedulePlans.length) {
              he(`排产计算已完成 ${xinlanBackendSchedulePlans.length} 个联合方案计算，正在转入资源硬锁定`, "success");
            }
          }
          // 后端已把"需重新生成"链路重建为新方案后，页面仍持有旧方案的任务时窗和
          // 就绪性结论（织造资源面板显示"织造任务待生成"、确认环节误判阻断）。
          // 这里先整体同步总览/车间任务/就绪性，再继续 Dt 的页面计算与确认。
          if (regenerableChainIds.length && xinlanBackendSchedulePlans.length) {
            e("apsProgressTitle") && (e("apsProgressTitle").textContent = "正在同步重新生成的方案任务");
            e("apsProgressText") && (e("apsProgressText").textContent = "已重建任务链，正在刷新页面任务与就绪性结论");
            await xinlanResyncOverviewAfterRegeneration();
          }
          const result = await Dt(mode, scope, { trialMode: true, planVersionNo: versionNo, snapshotId: snapshot.id });
          const version = xinlanBuildPlanVersion(result, snapshot, beforeSchedule, versionNo);
          version.backendPlans = xinlanBackendSchedulePlans;
          // 后端确认必须沿用本轮勾选的批次范围；传空数组会被后端解释为整方案确认。
          version.backendBatchIds = runBatchIds;
          version.solverStatus = xinlanBackendSchedulePlans.length && xinlanBackendSchedulePlans.every((plan) => plan.solver_status === "CP_SAT") ? "CP_SAT" : "UNKNOWN";
          result.backendPlans = xinlanBackendSchedulePlans;
          apsRunToken.running = false;
          setTimeout(async () => {
            Fe();
            version.schedule = xinlanCaptureScheduleSnapshot();
            // 页面“正式排产”按钮的业务含义就是正式排产：计算完成后进入正式确认，
            // 但必须先经过后端硬约束闸门；钢筘等资源不足时不会写入 CONFIRMED。
            const confirmed = await xinlanConfirmCurrentTrial();
            xinlanRenderExecutionBar();
            const failed = result.exceptions.length, blockedCount = result.blocked.length;
            e("apsProgressBar") && (e("apsProgressBar").style.width = "100%");
            e("apsProgressPercent") && (e("apsProgressPercent").textContent = "100%");
            he(confirmed
              ? `正式排产完成：${result.planned} 批次已锁定资源${failed || blockedCount ? `，另有 ${failed} 批次失败、${blockedCount} 批次前置阻断` : ""}`
              : "正式排产未通过，详见「失败计算过程与处理建议」",
              confirmed ? (failed || blockedCount ? "warn" : "success") : "error");
          }, 180);
        } catch (error) {
          apsRunToken.running = false;
          const failureMessage = String(error?.message || "运算过程发生异常");
          const failedChains = runPreview.flatMap((row) => row.targets || []).filter(Boolean);
          failedChains.forEach((chain) => {
            chain.formalScheduleException = issueRecord(
              chain,
              [{ title: "正式排产执行失败", detail: failureMessage }],
              "正式排产失败",
            );
            chain.trialScheduled = false;
            chain.planConfirmed = false;
          });
          ce();
          xinlanRenderExecutionBar();
          const current = e(`apsProgressStep${Math.max(0, index - 1)}`);
          current?.classList.add("failed");
          e("apsProgressTitle") && (e("apsProgressTitle").textContent = "正式排产失败");
          e("apsProgressText") && (e("apsProgressText").textContent = failureMessage);
          e("apsProgressBar") && (e("apsProgressBar").style.width = "100%");
          e("apsProgressPercent") && (e("apsProgressPercent").textContent = "100%");
          // 失败结果进入链路结论详情，进度弹窗只负责过程展示，不能成为错误终点。
          Fe();
          he(`正式排产失败：${failureMessage}`, "error");
          const schemeId = runPreview[0]?.id;
          if (schemeId) setTimeout(() => sa(schemeId, "conclusion"), 80);
        }
        return;
      }
      const current = e(`apsProgressStep${index}`);
      current?.classList.add("running");
      current && (current.querySelector("span").textContent = "执行中");
      e("apsProgressTitle") && (e("apsProgressTitle").textContent = stages[index][0]);
      e("apsProgressText") && (e("apsProgressText").textContent = stages[index][1]);
      index++;
      setTimeout(next, 260 + index * 35);
    };
    setTimeout(next, 100);
  }
  function xinlanSchemesForRun(mode = "all", scope = "scheme") {
    const allSchemes = Gt();
    const retryIds = "retry" === mode
      ? new Set(xinlanRetryableFailedChainIds(apsCurrentVersion))
      : null;
    let baseSchemes = "retry" === mode
      ? allSchemes.filter((scheme) => scheme.chains.some((chain) => retryIds.has(chain.id) && !chain.linkedScheduled))
      : "exceptions" === mode
        ? allSchemes.filter((scheme) => scheme.chains.some((chain) => chain.linkedScheduleException && !chain.linkedScheduled))
        : allSchemes.filter((scheme) => scheme.chains.some((chain) => wt.has(chain.id)));
    if (scope === "order") {
      const orders = new Set(baseSchemes.map((scheme) => scheme.order));
      baseSchemes = allSchemes.filter((scheme) => orders.has(scheme.order));
    }
    return baseSchemes
      .map((scheme) => {
        const pending = scheme.chains.filter((chain) => !xinlanChainPlanned(chain) && "locked" !== gt(chain));
        // 重试失败以失败/阻断链路所属方案为边界；同方案其他待排批次也必须
        // 一并重算，保证方案内顺序、共享设备和工序衔接重新统一计算。
        // 方案外链路不进入本轮。
        let targets = pending
          .filter((chain) => {
            // 失败详情中的“重新正式排产当前方案”代表重新执行一次完整计算，
            // 不能再次被上一次失败留下的 reed/yarn/machine 前置结论挡在入口外。
            // 这里仅放行用户明确点击重试的链路；最终后端生成与确认仍执行全部
            // 硬约束校验，钢筘不足时必须继续返回阻断，不能借重试绕过校验。
            return xinlanChainPreScheduleCheck(chain).runnable
              || xinlanChainTaskRegenerable(chain)
              || chain.formalRetryRequested === true;
          });
        if (scope === "failure") targets = targets.filter((chain) => chain.linkedScheduleException);
        // selected 模式只允许本轮勾选的链路参与计算；旧逻辑只在 all
        // 模式过滤，导致选中一条链路时把同方案其余待排链路也一起重排。
        if ("selected" === mode || ("all" === mode && scope !== "order"))
          targets = targets.filter((chain) => wt.has(chain.id));
        const blocked = pending
          .filter((chain) => !targets.includes(chain))
          .map((chain) => ({ chain, check: xinlanChainPreScheduleCheck(chain) }));
        // 已正式排产/已锁定的链路不在 pending 里，若不补说明就会从运行结果中
        // 静默消失（用户视角"凭空少一个"）。这里显式列为前置阻断并给出原因。
        if (!targets.length && !blocked.length && scheme.chains.length &&
          scheme.chains.every((chain) => xinlanChainPlanned(chain)))
          blocked.push(...scheme.chains.map((chain) => ({
            chain,
            check: {
              ready: false,
              runnable: false,
              blockers: [{
                label: "已正式排产",
                status: "资源已锁定，本轮不重复参与",
                detail: "该链路已确认并锁定设备、织轴、钢筘时窗；如需重排请先回滚或解锁。",
              }],
            },
          })));
        return {
          scheme,
          targets: targets.sort((x, y) => xinlanBatchSequence(x) - xinlanBatchSequence(y)),
          blocked,
        };
      })
      .filter((row) => row.targets.length || row.blocked.length);
  }
  async function xinlanScheduleScheme(scheme, targets, runId, blocked = [], executionOptions = {}) {
    const due = j(scheme.due),
      dyeWork = targets.reduce((sum, chain) => {
        const rows = chain.dyeIds.map((id) => A.find((plan) => plan.id === id)).filter(Boolean);
        return sum + Math.max(1, ...rows.map((plan) => Number(plan.duration) || 1));
      }, 0),
      weaveWork = targets.reduce((sum, chain) => {
        return sum + xinlanChainWeaves(chain).reduce((total, plan) => total + Math.max(1, Number(plan?.duration) || 1), 0);
      }, 0),
      startCandidate = W(due, -(dyeWork + weaveWork + 5)),
      maxPriority = Math.max(
        0,
        ...targets.flatMap((chain) => Ct(chain)).map((plan) => Number(plan.priority) || 0),
      ),
      minimumStart = maxPriority >= 10 ? new Date(a) : W(a, 1),
      groupStart = startCandidate < minimumStart ? minimumStart : startCandidate;
    let dyeCursor = groupStart,
      weaveCursor = W(groupStart, 2),
      locked = 0,
      adjusted = 0,
      exceptions = [];
    const blockedRows = blocked.map(({ chain, check }) => {
      const issue = check.blockers[0] || check.warnings[0];
      chain.lastGlobalRunId = runId;
      chain.lastRunParticipation = "前置阻断未参与";
      chain.lastRunBlockReason = issue ? `${issue.label}：${issue.status}` : "前置条件未通过";
      return {
        chain,
        reason: chain.lastRunBlockReason,
        suggestion: issue?.detail || "补齐前置条件后重新测算",
        precheck: true,
      };
    });
    const rows = [];
    for (const chain of targets) {
      await xinlanYieldToBrowser();
      const result = qt(chain, {
        groupMode: true,
        forceReplan: true,
        dyeEarliest: H(dyeCursor),
        weaveEarliest: H(weaveCursor),
        runId,
        trialMode: executionOptions.trialMode !== false,
        planVersionNo: executionOptions.planVersionNo || "",
      });
      if (result.planned || result.trial || result.locked) {
        locked++;
        result.adjusted && adjusted++;
        const dyeEnds = chain.dyeIds
          .map((id) => A.find((plan) => plan.id === id))
          .filter(Boolean)
          .map((plan) => W(j(plan.start), plan.duration));
        const weaves = xinlanChainWeaves(chain);
        if (dyeEnds.length) dyeCursor = W(dyeEnds.sort((x, y) => y - x)[0], 0);
        const branchEnds = weaves.filter((plan) => plan.start).map((plan) => W(j(plan.start), plan.duration)).sort((left, right) => right - left);
        if (branchEnds.length) weaveCursor = branchEnds[0];
      } else {
        exceptions.push({ chain, reason: result.reason, suggestion: result.suggestion, trace: result.trace });
      }
      rows.push({ chain, result });
      wt.delete(chain.id);
    }
    const linkedQty = scheme.chains
        .filter((chain) => xinlanChainPlanned(chain))
        .reduce((sum, chain) => sum + xinlanOrderContributionQty(chain), 0),
      pendingQty = Math.max(0, scheme.qty - linkedQty),
      linkedFinishDates = scheme.chains
        .filter((chain) => xinlanChainPlanned(chain))
        .flatMap((chain) => xinlanChainWeaves(chain))
        .filter((plan) => plan?.start)
        .map((plan) => K(plan))
        .sort(),
      allComplete = pendingQty === 0 && scheme.chains.every((chain) => xinlanChainPlanned(chain));
    if (scheme.apsPriorityTrace && window.XinlanAPSPolicy?.scoreScheme) {
      const initialTrace = scheme.apsPriorityTrace,
        refreshedTrace = window.XinlanAPSPolicy.scoreScheme(scheme, { baseDate: H(a), previousColor: initialTrace.previousColor === "—" ? "" : initialTrace.previousColor });
      refreshedTrace.rank = initialTrace.rank;
      refreshedTrace.previousColor = initialTrace.previousColor;
      refreshedTrace.reasons = [...(refreshedTrace.reasons || []), "排序名次保持不变；综合分已按正式时窗刷新跨工序实际等待"];
      scheme.apsPriorityTrace = refreshedTrace;
      scheme.chains.forEach((chain) => { chain.apsPriorityTrace = refreshedTrace; });
    }
    return {
      scheme,
      rows,
      locked,
      planned: locked,
      adjusted,
      exceptions,
      blocked: blockedRows,
      linkedQty,
      pendingQty,
      allComplete,
      partialFinish: linkedFinishDates.at(-1) || "—",
      wholeFinish: allComplete ? linkedFinishDates.at(-1) || "—" : "待剩余批次排产后确定",
    };
  }
  let xinlanLastRunParticipantIds = [];
  async function Dt(mode = "all", scope = "scheme", executionOptions = {}) {
    const selectedGroups = xinlanSchemesForRun(mode, scope),
      runId = `RUN-${xinlanExecutionCompactDate()}-${String(kt++).padStart(2, "0")}`,
      overviewSchemes = Gt(),
      selectedSchemeIds = new Set(selectedGroups.map((row) => row.scheme.id)),
      blockedOnlyGroups = mode === "all"
        ? overviewSchemes
            .filter((scheme) => !selectedSchemeIds.has(scheme.id))
            .map((scheme) => {
              const blocked = Yt(scheme)
                .map((chain) => ({ chain, check: xinlanChainPreScheduleCheck(chain) }))
                .filter((row) => !row.check.ready);
              return { scheme, targets: [], blocked };
            })
            .filter((row) => row.blocked.length)
        : [],
      groups = [...selectedGroups, ...blockedOnlyGroups],
      result = {
        id: runId,
        scope,
        overviewSchemeTotal: overviewSchemes.length,
        overviewBatchTotal: overviewSchemes.reduce((sum, scheme) => sum + scheme.chains.length, 0),
        schemeTotal: groups.filter((row) => row.targets.length).length,
        total: groups.reduce((sum, row) => sum + row.targets.length, 0),
        blocked: groups.flatMap((row) => row.blocked || []),
        locked: 0,
        planned: 0,
        adjusted: 0,
        exceptions: [],
        schemes: [],
        policy: window.XinlanAPSPolicy?.getConfig() || null,
        ranking: [],
      };
    const runnableGroups = groups.filter((row) => row.targets.length > 0),
      rankedSchemes = window.XinlanAPSPolicy?.rankSchemes(runnableGroups.map((row) => row.scheme), { baseDate: H(a) }) || [];
    xinlanLastRunParticipantIds = runnableGroups.flatMap((row) => row.targets.map((chain) => chain.id));
    const rankMap = new Map(rankedSchemes.map((row) => [row.scheme.id, row.trace]));
    rankedSchemes.forEach((row) => row.scheme.chains.forEach((chain) => {
      chain.apsPriorityTrace = row.trace;
      chain.apsPolicyVersion = result.policy?.version || "默认规则";
      chain.apsPolicyRunId = runId;
      chain.apsPlanVersion = executionOptions.planVersionNo || "";
    }));
    result.ranking = rankedSchemes.map((row) => ({
      schemeId: row.scheme.id,
      order: row.scheme.order,
      rank: row.trace.rank,
      score: row.trace.score,
      reasons: row.trace.reasons,
      weighted: row.trace.weighted,
    }));
    const orderedGroups = groups
      .sort((x, y) => {
        const left = rankMap.get(x.scheme.id), right = rankMap.get(y.scheme.id);
        return (left?.rank || 999) - (right?.rank || 999) || Number(!x.targets.length) - Number(!y.targets.length) || x.scheme.due.localeCompare(y.scheme.due);
      });
    for (const { scheme, targets, blocked } of orderedGroups) {
        const schemeResult = await xinlanScheduleScheme(scheme, targets, runId, blocked, executionOptions);
        result.schemes.push(schemeResult);
        result.locked += schemeResult.locked;
        result.planned += schemeResult.planned || schemeResult.locked;
        result.adjusted += schemeResult.adjusted;
        result.exceptions.push(...schemeResult.exceptions);
    }
    result.executionMode = executionOptions.trialMode === false ? "LOCK" : "TRIAL";
    result.planVersionNo = executionOptions.planVersionNo || "";
    result.snapshotId = executionOptions.snapshotId || "";
    Pt();
    return result;
  }
  function Et(mode = "all") {
    const scope = "scheme",
      preview = xinlanSchemesForRun(mode, scope),
      batchCount = preview.reduce((sum, row) => sum + row.targets.length, 0);
    if (!batchCount) {
      if ("exceptions" === mode)
        return he("当前没有可重新执行正式排产的异常方案链路", "error");
      // 「勾选了链路」和「一条都没勾」是两件事，混成一句会让用户以为按钮坏了。
      if (!preview.length) return he("请先勾选待排产方案链路", "error");
      const blockedEntry = preview.flatMap((row) => row.blocked)[0],
        blocker = blockedEntry?.check?.blockers?.[0];
      return he(
        `已勾选的链路本轮都不可正式排产：${blockedEntry ? `${xinlanChainBatchNo(blockedEntry.chain)} · ` : ""}${
          blocker ? `${blocker.label || "前置条件"}——${xinlanFormalBlockDigest(blocker.detail || blocker.status || "")}` : "资源已锁定或前置条件未满足"
        }，处理后可重新排产`,
        "error",
      );
    }
    he(`开始正式排产，共${preview.length}个方案、${batchCount}个批次`, "success");
    setTimeout(() => xinlanStartTrialRun(mode, scope), 30);
  }
  (jt.addEventListener("change", Jt),
    It.addEventListener("input", (e) => {
      ((p = e.target.value), Kt(), pt());
    }),
    Wt.addEventListener("change", (e) => {
      ((h = e.target.value),
        (Zt.min = h),
        m && m < h && ((m = ""), (Zt.value = "")),
        Kt(),
        pt(),
        h &&
          !m &&
          setTimeout(() => (Zt.showPicker ? Zt.showPicker() : Zt.focus()), 0));
    }),
    Zt.addEventListener("change", (e) => {
      ((m = e.target.value), (Wt.max = m), Kt(), pt());
    }),
    Qt.addEventListener("click", () => {
      ("due" === v
        ? ((h = ""),
          (m = ""),
          (Wt.value = ""),
          (Zt.value = ""),
          (Wt.max = ""),
          (Zt.min = ""),
          Wt.focus())
        : ((It.value = ""), (p = ""), It.focus()),
        Kt(),
        pt());
    }),
    Jt(),
    (function () {
      const t = e("selectReadyChainsBtn");
      if (!t) return;
      const a = t.cloneNode(!0);
      (t.replaceWith(a),
        a.addEventListener("click", () => {
          const e = Gt().filter(_t),
            t = e.length > 0 && e.every(Ut);
          (e.forEach((e) =>
            Yt(e).forEach((e) => (t ? wt.delete(e.id) : wt.add(e.id))),
          ),
            ce(),
            he(
              t ? "已取消选择" : "已选择全部可测算方案链路（纱线缺口不阻断排产计算）",
              "success",
            ));
        }));
    })(),
    (function () {
      (e("poolCollapseBtn").addEventListener("click", () => {
        ((C = "collapsed"), L());
      }),
        e("poolExpandBtn").addEventListener("click", () => {
          ((C = "standard"), L());
        }));
      const t = e("poolResizer"),
        a = e("scheduleWorkspace");
      (t.addEventListener("pointerdown", (e) => {
        "collapsed" !== C &&
          ((C = "standard"),
          (x = { startX: e.clientX, startWidth: S }),
          t.classList.add("dragging"),
          t.setPointerCapture(e.pointerId),
          e.preventDefault());
      }),
        t.addEventListener("pointermove", (e) => {
          if (!x) return;
          const t = Math.max(360, Math.min(620, 0.48 * a.clientWidth));
          ((S = Math.max(
            330,
            Math.min(t, x.startWidth + e.clientX - x.startX),
          )),
            a.style.setProperty("--pool-w", S + "px"),
            a.classList.remove("pool-wide"));
        }));
      const s = (e) => {
        x &&
          ((x = null),
          t.classList.remove("dragging"),
          t.hasPointerCapture?.(e.pointerId) &&
            t.releasePointerCapture(e.pointerId),
          L());
      };
      (t.addEventListener("pointerup", s),
        t.addEventListener("pointercancel", s),
        t.addEventListener("dblclick", () => {
          ((C = "standard"), (S = 400), L());
        }),
        window.addEventListener("resize", () => L(!1)),
        L(!1));
    })(),
    e("apsRetryFailedBtn")?.addEventListener("click", xinlanRetryFailedVersion),
    e("apsUnlockApprovalBtn")?.addEventListener("click", xinlanShowUnlockApprovals),
    e("apsConfirmTrialBtn")?.addEventListener("click", () => Et("all")),
    xinlanRenderExecutionBar(),
    window.XinlanMasterData?.on("machine:status", () => {
      try { ce(); we(); } catch (_) {}
    }),
    window.addEventListener("xinlan:yarn-stock-updated", () => {
      try {
        if (apsCurrentVersion?.state === "TRIAL") xinlanPushTrialYarnWarnings(apsCurrentVersion);
        ce();
        Pt();
      } catch (_) {}
    }),
    window.addEventListener("xinlan:customer-master-changed", () => {
      try { ce(); } catch (_) {}
    }),
    (function bindBackendScheduleData() {
      const backendTasksById = new Map();
      let backendRenderScheduled = false;

      function backendTaskDate(value, fallbackHour = 8) {
        return xinlanParseGanttDateTime(value, fallbackHour);
      }

      function alignGanttWindowToBackendTasks(plans) {
        const dates = plans
          .map((plan) => xinlanGanttStartDate(plan))
          .filter((date) => date && !Number.isNaN(date.getTime()));
        if (!dates.length) return;

        const earliest = new Date(Math.min(...dates.map((date) => date.getTime())));
        earliest.setHours(0, 0, 0, 0);
        const currentEnd = W(s, i);
        // 首次加载的真实任务不在当前窗口时，自动跳到真实任务所在周，
        // 避免页面仍停留在今天而把数据库任务全部过滤掉。
        if (earliest >= currentEnd || W(earliest, 1) < s) s = earliest;
      }

      function rebuildBackendMachines(tasks) {
        const rows = new Map();
        const workshopNames = { weaving: new Set(), dye: new Set() };
        tasks.forEach((task) => {
          const code = String(task.machine_code || "").trim();
          const workshop = String(task.__workshop || "").trim() === "染色" ? "dye" : "weaving";
          if (task.workshop_name) workshopNames[workshop].add(task.workshop_name);
          if (!code) return;

          const machineStatus = String(task.machine_status || "").toUpperCase();
          const current = rows.get(code);
          rows.set(code, {
            id: code,
            name: task.machine_name || code,
            workshop: task.workshop_name || (workshop === "dye" ? "染色车间" : "织造车间"),
            type: workshop === "weaving" ? "织机" : "染色线",
            machineType: task.machine_type || "",
            model: task.machine_model || "",
            capacity: Number(task.batch_capacity || 0),
            status: machineStatus === "FAULT" || machineStatus === "MAINTENANCE" ? "maintain" :
              machineStatus === "RUNNING" || current?.status === "busy" ? "busy" : "normal",
            resourceRole: "数据库设备台账",
          });
        });
        if (!rows.size) return;

        D.splice(0, D.length, ...rows.values());
        // 详情、资源校验等逻辑优先从 MasterData 取设备，因此同步更新设备台账缓存。
        window.XinlanMasterData?.registerMachines([...rows.values()]);

        const names = [...workshopNames[d === "dye" ? "dye" : "weaving"]];
        [e("poolWorkshop"), e("ganttWorkshop")].forEach((select) => {
          if (!select || !names.length) return;
          const previous = select.value;
          select.innerHTML = '<option value="">全部车间</option>' + names.map((name) => `<option>${F(name)}</option>`).join("");
          select.value = names.includes(previous) ? previous : "";
        });
      }

      // 将后端任务转换为页面需要的最小展示对象。没有从数据库返回的字段明确标记，
      // 不再继续使用原型中的客户、产品、订单号或织轴数据，避免把演示数据误当真实数据。
      function mapBackendTask(task, workshop) {
        const isWeaving = workshop === "织造";
        const status = String(task.status || "").toUpperCase();
        const startDate = backendTaskDate(task.start_at);
        const endDate = backendTaskDate(task.end_at, 0);
        // 页面内部统一使用 ISO 日期参与计算，渲染到界面时再转换为斜杠格式。
        // 这里直接改成斜杠会让 j()/Z()/K() 无法解析后端任务日期并产生 NaN。
        // 日历日必须从换算过偏移的 startDate/endDate 取：后端 timestamptz 出的是 UTC 串，
        // 直接 slice(0,10) 会把北京时间 08:00 前的任务算进前一天，整单完工与交期缓冲少算一天。
        const start = startDate ? H(startDate) : "";
        const end = endDate ? H(endDate) : "";
        const exactHours = startDate && endDate ? Math.max(0.5, (endDate - startDate) / 36e5) : 24;
        const duration = start && end ? Math.max(1, Z(end, start) + 1) : 1;
        const quantity = Number(task.batch_quantity ?? task.production_quantity ?? 0) || 0;
        // 物料齐套率是批次级口径：后端对织造与染色任务都回 material_coverage_rate，
        // 历史接口只给染色任务回 dye_resources.totals。两者都没有时必须标成未知，
        // 不能按 0% 处理，否则织造页会把"取不到数据"显示成"完全不齐套"。
        const coverageRate = task.material_coverage_rate ?? task.dye_resources?.totals?.coverage_rate;
        const materialKnown =
          coverageRate !== undefined && coverageRate !== null && Number.isFinite(Number(coverageRate));
        const backendBeamCodes = isWeaving && Array.isArray(task.beam_codes)
          ? task.beam_codes.map((code) => String(code || "").trim()).filter(Boolean)
          : [];
        const backendBeamWorkshops = isWeaving && Array.isArray(task.beam_workshops)
          ? task.beam_workshops
              .map((item) => ({
                code: String(item?.beam_code || "").trim(),
                workshop: String(item?.workshop_name || item?.workshop_code || "").trim(),
                workshopId: item?.workshop_id == null ? null : Number(item.workshop_id),
                universal: item?.is_universal === true,
              }))
              .filter((item) => item.code)
          : [];
        const backendBeamWorkshopText = [...new Set(backendBeamWorkshops.map((item) => item.workshop).filter(Boolean))].join("、");
        return {
          id: `DB-TASK-${task.id}`,
          backendTaskId: task.id,
          backendBeamDemandQty: Number(task.beam_demand_qty) || 0,
          backendBatchId: task.batch_id,
          backendOperationCode: task.operation_code || "",
          beamReservationWindows: Array.isArray(task.beam_reservation_windows) ? task.beam_reservation_windows : [],
          logicalOperationWindows: Array.isArray(task.logical_operation_windows) ? task.logical_operation_windows : [],
          beamProductionWindows: Array.isArray(task.beam_production_windows) ? task.beam_production_windows : [],
          preparationWindows: Array.isArray(task.preparation_windows) ? task.preparation_windows : [],
          backendVersion: Number(task.version ?? 0),
          backendTaskNo: task.task_no || "任务号待同步",
          backendPlanId: task.plan_id,
          // 保留方案、任务及锁定原始状态；部分确认方案必须逐任务判定正式事实。
          backendPlanStatus: String(task.plan_status || "").trim().toUpperCase(),
          backendTaskStatus: String(task.status || "").trim().toUpperCase(),
          backendLockState: String(task.lock_state || "").trim().toUpperCase(),
          backendMachineReservationHeld: typeof task.machine_reservation_held === "boolean"
            ? task.machine_reservation_held : undefined,
          // 后端正式排产要求订单有 ACTIVE 工艺卡绑定，页面必须用同一口径判断。
          techCardBound: task.tech_card_bound !== false,
          source: "backend",
          workshopKind: task.workshop_kind || (isWeaving ? "weaving" : "dye"),
          warpRequiredQty: task.warp_required_qty,
          warpStatus: task.warp_status,
          warpCompletedQty: task.warp_completed_qty,
          warpCompletedAt: task.warp_completed_at,
          warpStatusSource: task.warp_status_source,
          dyeResources: task.dye_resources || null,
          dyeResourcesError: task.dye_resources_error || "",
          order: task.production_order_no || "订单号待同步",
          sales: task.sales_order_no || "销售订单号待同步",
          customer: task.customer_name || "客户信息待同步",
          product: task.product_name || task.product_code || "产品信息待同步",
          spec: task.specification || "规格待维护",
          color: task.color_code || task.product_default_color || "颜色信息待同步",
          qty: quantity,
          due: task.promised_at || (task.promised_date ? String(task.promised_date).slice(0, 10) : "交期待同步"),
          workshop: task.workshop_name || (isWeaving ? "织造车间" : "染色车间"),
          machine: task.machine_code || "设备未分配",
          ganttStartAt: task.start_at || "",
          ganttEndAt: task.end_at || "",
          ganttDurationHours: exactHours,
          // 后端把任务按班次日历切成生产片段（xinlan_schedule_task_segment）。任务时窗
          // 跨越假期时首尾之间是空档，甘特条要按片段把不生产的部分标出来。
          ganttSegments: Array.isArray(task.segments)
            ? task.segments.map((item) => ({ start: item.start_at, end: item.end_at }))
            : [],
          start,
          duration,
          // 接口状态是数据库事实；兼容旧接口/代理把枚举值转成小写的情况，
          // 避免服务器实际 LOCKED 时前端误判为 scheduled，导致解锁按钮无反馈。
          status: String(task.lock_state || "").toUpperCase() === "LOCKED" ? "locked" :
            status === "RUNNING" ? "running" :
            ["COMPLETED", "DONE"].includes(status) ? "completed" : "scheduled",
          // 齐套率来自后端：min(现货+余料+待到-预占, 需求) / 需求，按批次计算。
          // 保留两位小数：后端 Decimal 会带出 99.99990595546427 这类表示误差，
          // 直接与 100 比较会把已齐套误判成缺料，风险统计与锁定校验都会误报。
          material: materialKnown ? Math.round(Number(coverageRate) * 100) / 100 : 0,
          materialKnown,
          // 正式排产返回的是实际锁定的全部织轴；页面主行用“、”连接，详情页
          // 再逐根列出，避免只显示 beam_id 第一根而误以为一单只占一根轴。
          beam: isWeaving
            ? (backendBeamCodes.join("、") || task.parameter_beam_code || "织轴信息待维护")
            : "不涉及织轴",
          beamCodes: backendBeamCodes,
          beamWorkshops: backendBeamWorkshops,
          beamWorkshop: backendBeamWorkshopText,
          reed: isWeaving ? (task.parameter_comb_specification || "钢筘信息待维护") : "不涉及钢筘",
          // 正式排产现在按台账口径一次锁定多根织轴：有 beam_ids 就以锁定根数为准，
          // 旧数据（无 beam_ids）退回单轴口径，避免需求根数被算成 0 而误判齐套。
          beamQty: isWeaving
            ? (backendBeamCodes.length || (Array.isArray(task.beam_ids) && task.beam_ids.length
              ? task.beam_ids.length
              : Number(task.beam_demand_qty) || 0)
            )
            : 0,
          // 确认排产锁定的织轴 id（与 parameter_beam_id＝PRM 计划编号是两个来源）。
          // 编号要靠织轴台账把 id 还原，页面才能显示“实际占的是哪一根轴”。
          backendBeamId: isWeaving && task.beam_id != null ? Number(task.beam_id) : null,
          backendBeamIds: isWeaving && Array.isArray(task.beam_ids)
            ? task.beam_ids.map((id) => Number(id)).filter((id) => Number.isFinite(id))
            : [],
          priority: 0,
          risk: Boolean(task.warning_text),
          conflict: false,
          // 车间由后端 workshop_kind 确认，避免错误的工序名把染色任务显示成织造。
          process: isWeaving ? "织造" : "染色",
          split: task.batch_no || "批次号待同步",
          batchNo: task.batch_no || "批次号待同步",
          // 合缸共享任务（后端 merge_members）覆盖多个生产批次，任务自身的 batch_no
          // 只是主批次。链路骨架必须按覆盖批次扇出，否则其余批次会误报“任务链不完整、
          // 数量不闭合、主纱挂接缺失”。
          mergeMembers: Array.isArray(task.merge_members)
            ? task.merge_members
                .map((member) => ({
                  order: member.production_order_no || "",
                  batchNo: member.batch_no || "",
                  batchId: member.batch_id,
                  shareQuantity: Number(member.share_quantity || 0) || 0,
                }))
                .filter((member) => member.order && member.batchNo)
            : [],
          mergeProposalNo: String(task.merge_proposal_no || "").trim(),
          routeCode: task.route_code || "工艺路线待维护",
          routeVersion: task.route_version || "V1.0",
          operation: task.operation_name || "工序待维护",
          notes: task.warning_text
            || (backendBeamWorkshopText
              ? `织轴绑定车间：${backendBeamWorkshopText}${backendBeamWorkshops.some((item) => item.universal) ? "；含通用织轴" : ""}`
              : "暂无备注"),
        };
      }

      function rebuildBackendSchedule(tasks) {
        const mapped = tasks.map((task) => mapBackendTask(task, task.__workshop));
        // 保留数组引用，兼容页面已有的筛选、甘特图和操作事件。
        A.splice(0, A.length, ...mapped);
        rebuildBackendMachines(tasks);
        alignGanttWindowToBackendTasks(mapped);
        const groups = new Map();
        const isPendingDisplayValue = (value) => {
          const text = String(value || "").trim();
          return !text || /待同步|待维护|待生成|待计算|未分配/.test(text);
        };
        const ensureChain = (order, batchNo, sourcePlan = null) => {
          const key = `${order}::${batchNo}`;
          let chain = groups.get(key);
          if (!chain) {
            chain = {
              id: `DB-LINK-${order}-${batchNo}`,
              source: "backend",
              order: sourcePlan?.order || order || "",
              sales: sourcePlan?.sales || "",
              customer: sourcePlan?.customer || "",
              product: sourcePlan?.product || "",
              color: sourcePlan?.color || "",
              spec: sourcePlan?.spec || "",
              qty: Number(sourcePlan?.qty || 0),
              due: sourcePlan?.due || "",
              batchNo: sourcePlan?.batchNo || batchNo || "",
              dyeIds: [],
              weaveIds: [],
               beamDemandId: "织轴需求待生成",
              beamQty: 0,
               beamNeedAt: "到位时间待计算",
               handover: "交接时间待计算",
              status: "normal",
              buffer: null,
              techCardBound: true,
            };
            groups.set(key, chain);
          }
          return chain;
        };
        // 合缸共享任务按 merge_members 落到它覆盖的每条链路，并在链路上记录本批次承担的
        // 份额数量（share_quantity）。链路数量闭合、任务完整性都以链级份额为准。
        const attachMergedTask = (chain, plan, shareQuantity) => {
          const ids = plan.process === "织造" ? chain.weaveIds : chain.dyeIds;
          if (!ids.includes(plan.id)) ids.push(plan.id);
          if (Number(shareQuantity) > 0) chain.qty = Math.max(Number(chain.qty) || 0, Number(shareQuantity));
          if (plan.risk) chain.status = "risk";
        };
        mapped.forEach((plan) => {
          const chain = ensureChain(plan.order, plan.batchNo, plan);
          // 后端任务中的工艺路线就是该生产批次已绑定的技术工艺卡。
          // 总览链路必须保留这组字段，否则前置检查会把真实已绑定路线误报为“技术工艺卡未绑定”。
          if (!chain.techCardNo && plan.routeCode && !String(plan.routeCode).startsWith("数据库")) {
            chain.techCardNo = plan.routeCode;
            chain.techCardVersion = plan.routeVersion || "V1.0";
            chain.techCardStatus = "已生效";
            chain.techCardBindAt = "数据库已绑定";
          }
          if (plan.techCardBound === false) chain.techCardBound = false;
          if (plan.beamQty > 0) chain.beamQty = Math.max(Number(chain.beamQty) || 0, plan.beamQty);
          if (plan.beam && !String(plan.beam).startsWith("数据库")) chain.beam = plan.beam;
          if (plan.reed && !String(plan.reed).startsWith("数据库")) chain.reed = plan.reed;
          // 订单级字段取该批次自己任务的值；已有值时不再覆盖（合缸任务带的是主批次口径）。
          ["sales", "customer", "product", "color", "spec", "due"].forEach((field) => {
            if (isPendingDisplayValue(chain[field]) && !isPendingDisplayValue(plan[field])) chain[field] = plan[field];
          });
          chain.qty = Math.max(Number(chain.qty) || 0, Number(plan.qty) || 0);
          if (plan.process === "织造") chain.weaveIds.push(plan.id);
          else chain.dyeIds.push(plan.id);
          if (plan.risk) chain.status = "risk";
        });
        // 合缸共享任务扇出：task 316 这类任务的 batch_no 只是主批次（如 2101-P03），
        // 但它同时服务 PB-MO-DEMO-2102-P02；按 merge_members 把它挂到每条覆盖链路上。
        mapped.forEach((plan) => {
          if (plan.mergeMembers.length < 2) return;
          // 总览「关联生产订单」卡、织造资源合并、合缸共享执行关系都读链级
          // chain.mergeMembers（{order,batch,qty,role}）；此前这里只写 mergedTaskShares，
          // 卡片条件 length>1 永不成立，同缸伙伴订单就完全显示不出来。
          const members = plan.mergeMembers.map((member) => ({
            order: member.order,
            batch: member.batchNo,
            qty: member.shareQuantity,
            role: member.order === plan.order ? "本订单" : "合缸订单",
          }));
          plan.mergeMembers.forEach((member) => {
            const chain = ensureChain(member.order, member.batchNo);
            if (!chain.mergedTaskShares) chain.mergedTaskShares = {};
            chain.mergedTaskShares[plan.id] = member.shareQuantity;
            chain.mergeMembers = members;
            if (plan.mergeProposalNo) chain.mergeId = plan.mergeProposalNo;
            // 一行＝一口缸：缸内批次共用方案分组键，Gt() 会把它们并成同一条链路行。
            // 链路对象本身仍逐批次（id、readiness、解锁、甘特、MES 都按 chain.id 走），
            // 勾选这条行＝整缸一起正式排产——合缸共享任务在库里本来就整条锁定。
            chain.schemeGroupId = plan.mergeProposalNo
              ? `MERGE-${plan.mergeProposalNo.replace(/^MERGE-/, "")}`
              : `MERGE-${members.map((row) => `${row.order}-${row.batch}`).sort().join("+")}`;
            chain.schemeGroupNo = plan.mergeProposalNo ? `合缸 ${plan.mergeProposalNo}` : "合缸共享染色";
            attachMergedTask(chain, plan, member.shareQuantity);
          });
        });
        // 后端 CONFIRMED 方案的任务在库里已是锁定态，等同页面的“已正式排产”。
        // MES 下发范围按 chain.linkedScheduled 计算，缺这个标记会让下发入口永久置灰。
        const mappedById = new Map(mapped.map((plan) => [plan.id, plan]));
        groups.forEach((chain) => {
          const chainPlans = [...chain.dyeIds, ...chain.weaveIds]
            .map((id) => mappedById.get(id))
            .filter(Boolean);
          const formal =
            chainPlans.length > 0 &&
            chainPlans.every(
              (plan) =>
                String(plan.backendPlanStatus || "").toUpperCase() === "CONFIRMED" &&
                plan.status === "locked",
            );
          chain.backendPlanStatus = formal
            ? "CONFIRMED"
            : String(chainPlans[0]?.backendPlanStatus || "");
          if (!formal) return;
          chain.linkedScheduled = true;
          chain.planConfirmed = true;
          chain.trialScheduled = false;
          chain.softReserved = false;
          chain.stage = "linkedScheduled";
        });
        // 交轴取分经/浆纱计划完工；最晚到位仍取后端 beam_need_at。
        groups.forEach((chain) => {
          if (!chain.linkedScheduled) return;
          const dyes = (chain.dyeIds || []).map((id) => mappedById.get(id)).filter(Boolean),
            weaves = xinlanChainWeaves(chain);
          if (!dyes.length || !weaves.length) return;
          chain.yarnLatestAt = xinlanChainWarpingWindow(chain).preparationStart || "";
          const beamOutput = xinlanChainBeamOutput(chain),
            earliestWeaveStart = weaves.map(xinlanGanttStartDate).filter(Boolean).sort((left, right) => left - right)[0],
            backendNeedAt = dyes.map((plan) => plan.dyeResources?.downstream?.beam_need_at).filter(Boolean).sort()[0],
            handoverMinutes = Math.max(0, ...dyes.map((plan) => xinlanHandoverPolicy(plan).totalMinutes).filter((value) => Number.isFinite(value))),
            needDate = xinlanParseGanttDateTime(backendNeedAt, 8) || (earliestWeaveStart ? new Date(earliestWeaveStart.getTime() - handoverMinutes * 6e4) : null);
          chain.handover = beamOutput ? xinlanFormatGanttDateTime(beamOutput).replaceAll("/", "-") : "待确认";
          chain.buffer = null;
          if (needDate) chain.beamNeedAt = xinlanFormatGanttDateTime(needDate).replaceAll("/", "-");
          // 正常加载路径过去只写 handover/beamNeedAt，buffer 恒为 null，
          // 资源组因此永远算不出「交接晚到」。这里把两者重新对齐：
          // buffer = 最晚到位 − 预计交轴，负数就是 readiness 判定的风险齐套。
          if (beamOutput && needDate) {
            chain.buffer = Math.round((needDate.getTime() - beamOutput.getTime()) / 36e5);
            if (chain.buffer < 0) chain.status = "risk";
            else if (chain.status !== "risk") chain.status = "normal";
          }
        });
        E.splice(0, E.length, ...groups.values());
        // 重建后立即刷新冲突标记，让头部“冲突”是检查结果而不是未计算的默认值。
        xinlanRecomputePlanConflicts();
      }

      window.addEventListener("xinlan:schedule-backend-loaded", (event) => {
        if (event.detail) {
          xinlanBeginOverviewSync(event.detail.__requestedWorkshops || ["织造", "染色"]);
          return;
        }
        // 总览接口失败时，清空所有前端数据，展示空页面。
        // 后端数据是唯一数据源，demo seed 数据已在注册时被后端覆盖。
        backendTasksById.clear();
        A.splice(0, A.length);
        E.splice(0, E.length);
        O.splice(0, O.length);
        // 首屏失败也只完成一次绘制，避免错误回调与初始绘制叠加。
        xinlanOverviewSyncWorkshops = new Set(["织造", "染色"]);
        xinlanOverviewSyncReadinessDone = true;
        xinlanOverviewSyncActive = true;
        try { xinlanFinishOverviewSyncIfReady(); } catch (_) {}
        he("排产数据加载失败，页面已清空。请检查登录状态后刷新。", "error");
      });

      function applyWorkshopTasks(workshop, tasks) {
        // 同一车间重新同步时先移除旧方案任务，避免旧方案残留到当前方案页面。
        for (const key of backendTasksById.keys()) {
          if (key.startsWith(`${workshop}:`)) backendTasksById.delete(key);
        }
        tasks.forEach((task) => {
          backendTasksById.set(`${workshop}:${task.id}`, { ...task, __workshop: workshop });
        });
        // 只为当前车间任务中已经分配的织轴补充台账明细；未排链路不触发全量织轴查询。
        void xinlanLoadBeamLedgerForTasks(tasks);
        rebuildBackendSchedule([...backendTasksById.values()]);
        // 先声明本批任务需要校验，再尝试首绘，避免空车间先返回时提前放行。
        xinlanSyncBackendReadinessFromTasks(tasks);
        if (xinlanOverviewSyncActive) {
          xinlanOverviewSyncWorkshops.add(workshop);
          xinlanFinishOverviewSyncIfReady();
        }
        // 任务带的就是本方案的 plan_id，顺手把每个批次的权威就绪性结论同步回来。
        // 首次同步由总览、两车间和就绪性闸门统一重绘；后续单独刷新车间时
        // 仍保留一次更新，避免用户点击同步后页面不变化。
        if (!xinlanOverviewSyncActive) {
          if (backendRenderScheduled) return;
          backendRenderScheduled = true;
          window.setTimeout(() => {
            backendRenderScheduled = false;
            try { Pt(); } catch (_) {}
          }, 0);
        }
      }

      window.addEventListener("xinlan:schedule-workshop-loaded", (event) => {
        const tasks = Array.isArray(event.detail?.tasks) ? event.detail.tasks : [];
        const workshop = event.detail?.workshop === "染色" ? "染色" : "织造";
        applyWorkshopTasks(workshop, tasks);
      });
    })(),
    window.addEventListener("xinlan:schedule-workshop-loaded", (event) => {
      const tasks = Array.isArray(event.detail?.tasks) ? event.detail.tasks : [];
      const workshop = event.detail?.workshop === "染色" ? "染色" : "织造";
      const workshopKey = workshop === "染色" ? "dye" : "weaving";
      // 车间页只展示正式排产结果，徽标同样只统计 CONFIRMED 方案的任务。
      const formalTasks = tasks.filter((task) => String(task.plan_status || "").toUpperCase() === "CONFIRMED");
      xinlanBackendWorkshopTaskCounts[workshopKey] = formalTasks.length;
      const countId = workshop === "染色" ? "dyeTabCount" : "weavingTabCount";
      const countNode = e(countId);
      if (countNode) countNode.textContent = String(formalTasks.length);

      const subtitle = e("poolSubtitle");
      // 两个车间请求会并行返回。只有当前打开的车间可以更新说明，
      // 否则较慢的另一个请求会把本页任务数量覆盖掉。
      if (subtitle && d === workshopKey) {
        const unpromoted = tasks.length - formalTasks.length;
        const planNo = event.detail?.plan_no || "当前方案";
        subtitle.textContent = `${planNo} 已排产任务 ${formalTasks.length} 条${
          unpromoted > 0 ? `，另有 ${unpromoted} 条未通过正式排产（不计入本页）` : ""
        } · 当前页面展示已排产任务与资源状态`;
      }
    }),
    (window.XinlanDebug = {
      get plans() { return A; },
      get chains() { return E; },
      get orders() { return O; },
      schemes: () => Gt(),
      precheckChain: (chainId) => xinlanChainPreScheduleCheck(E.find((chain) => chain.id === chainId)),
      precheckScheme: (schemeId) => xinlanSchemePreScheduleCheck(Vt(schemeId)),
      selectAllReady: () => {
        Gt().filter(_t).forEach((scheme) => Yt(scheme).forEach((chain) => wt.add(chain.id)));
        return wt.size;
      },
      runSelected: async (scope = "scheme") => {
        const snapshot = xinlanCaptureDataSnapshot(), before = xinlanCaptureScheduleSnapshot(), versionNo = `PLAN-${xinlanExecutionCompactDate()}-V${String(apsVersionSeq++).padStart(2, "0")}`;
        return xinlanBuildPlanVersion(await Dt("all", scope, { trialMode: true, planVersionNo: versionNo, snapshotId: snapshot.id }), snapshot, before, versionNo);
      },
      runExceptions: async (scope = "scheme") => {
        const snapshot = xinlanCaptureDataSnapshot(), before = xinlanCaptureScheduleSnapshot(), versionNo = `PLAN-${xinlanExecutionCompactDate()}-V${String(apsVersionSeq++).padStart(2, "0")}`;
        return xinlanBuildPlanVersion(await Dt("exceptions", scope, { trialMode: true, planVersionNo: versionNo, snapshotId: snapshot.id }), snapshot, before, versionNo);
      },
      openWorkshop: (mode = "overview", order = "", schemeId = "") => le(mode, order, schemeId),
      execution: {
        versions: () => apsPlanVersions,
        current: () => apsCurrentVersion,
        confirm: xinlanConfirmCurrentTrial,
        lock: xinlanLockCurrentVersion,
        publish: xinlanPublishCurrentVersion,
        unlockRequests: () => apsUnlockRequests,
        refreshUnlockRequests: xinlanRefreshUnlockRequests,
        requestUnlockFirstLocked: () => { const task=A.find(row=>row.status==="locked"); if(!task)return null; M.clear();M.add(task.id);Ge();return task.id; },
        showUnlockApprovals: xinlanShowUnlockApprovals,
        approveUnlock: async (requestNo) => { const req=apsUnlockRequests.find(row=>row.requestNo===requestNo); await xinlanApproveUnlock(req); return req; },
        snapshot: xinlanCaptureDataSnapshot,
        published: () => apsPublishedVersion,
        localReschedule: xinlanCreateLocalReschedule,
        invalidate: xinlanInvalidateForBusinessChange,
        refreshBar: xinlanRenderExecutionBar,
        selectedDispatchChainIds: xinlanSelectedDispatchChainIds,
        ensureDispatchVersion: xinlanEnsureDispatchVersion,
        mesReadonly: xinlanMesReadonlyMode,
        selectedChainIds: () => [...wt],
        // Backend adapter hooks: keep the prototype UI refreshable after a
        // persisted plan action without exposing the module's internal state.
        selectedTaskIds: () => [...M],
        refresh: () => { Pt(); },
      },
      confirmOrder: (orderNo) => {
        const row = O.find((item) => item.order === orderNo);
        if (!row) throw new Error(`未找到生产订单${orderNo}`);
        row.batchConfirmed = true;
        row.batchConfirmedBy = xinlanCurrentGanttUser();
        row.batchConfirmedAt = xinlanExecutionNow();
        row.batchDecision.confirmed = true;
        return $t([row.id]);
      },
      selectOrderSchemes: (orderNo) => {
        Gt().filter((scheme) => scheme.order === orderNo).forEach((scheme) => scheme.chains.filter((chain) => !chain.linkedScheduled).forEach((chain) => wt.add(chain.id)));
        return wt.size;
      },
      schemeSummary: (orderNo) => Gt().filter((scheme) => !orderNo || scheme.order === orderNo).map((scheme) => ({
        id: scheme.id,
        order: scheme.order,
        qty: scheme.qty,
        executionQty: scheme.executionQty,
        conclusion: aa(scheme),
        chains: scheme.chains.map((chain) => ({
          id: chain.id,
          batchNo: xinlanChainBatchNo(chain),
          contributionQty: xinlanOrderContributionQty(chain),
          executionQty: xinlanExecutionQty(chain),
          trialScheduled: !!chain.trialScheduled,
          planConfirmed: !!chain.planConfirmed,
          linkedScheduled: !!chain.linkedScheduled,
          published: !!chain.published,
          planVersionNo: chain.planVersionNo || "",
          exception: chain.linkedScheduleException || null,
          dye: chain.dyeIds.map((id) => { const plan = A.find((row) => row.id === id); return plan ? {id:plan.id,machine:plan.machine,start:plan.start,end:plan.start ? K(plan) : ""} : null; }),
          weave: xinlanChainWeaves(chain).map((plan) => ({id:plan.id,order:plan.order,batchNo:plan.batchNo,qty:plan.qty,machine:plan.machine,start:plan.start,end:plan.start ? K(plan) : ""})),
          beamNeedAt: chain.beamNeedAt,
          handover: chain.handover,
          buffer: chain.buffer,
        })),
      })),
      renderConclusion: (schemeId) => {
        sa(schemeId, "conclusion");
        return e("drawerBody").innerHTML;
      },
    }),
    window.addEventListener("xinlan:p0-master-changed",(event)=>{
      if(apsCurrentVersion&&["TRIAL","CONFIRMED"].includes(apsCurrentVersion.state)){
        apsCurrentVersion.foundationStale=true;
        apsExecutionAudit.unshift({at:xinlanExecutionNow(),action:"基础配置变更",versionNo:apsCurrentVersion.versionNo,operator:xinlanCurrentGanttUser(),detail:event.detail?.reason||"工艺、产能或资源日历变化，需重新排产"});
        xinlanRenderExecutionBar();
      }
    }),
    xinlanUpdateGanttAdjustControls(),
    // 进入方案页只设置页面模式，不提前把原型/旧数据绘制到 DOM。
    // schedule-api.js 完成总览、两车间和就绪性同步后，由闸门统一首绘一次。
    xinlanBeginOverviewSync(),
    xinlanRenderExecutionBar(),
    le("overview"));
  if (window.XinlanModuleRegistry?.current?.() === "plan" && d !== "pending") {
    void xinlanLoadBeamMetersBaseline();
  }
})();

/* V3.1.67：方案结论任务时窗候选浮层脱离滚动卡片，避免被裁切。 */
(() => {
  let floatingPanel = null;
  let activeTip = null;
  let hideTimer = 0;

  const clearHideTimer = () => {
    if (hideTimer) {
      window.clearTimeout(hideTimer);
      hideTimer = 0;
    }
  };

  const removeFloatingPanel = () => {
    clearHideTimer();
    floatingPanel?.remove();
    floatingPanel = null;
    activeTip = null;
  };

  const scheduleHide = () => {
    clearHideTimer();
    hideTimer = window.setTimeout(removeFloatingPanel, 90);
  };

  const positionFloatingPanel = (tip, panel) => {
    const anchor = tip.getBoundingClientRect();
    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = document.documentElement.clientHeight;
    panel.style.width = `${Math.min(360, viewportWidth - 16)}px`;
    panel.style.maxHeight = `${Math.max(40, Math.min(360, viewportHeight - 32))}px`;
    const panelRect = panel.getBoundingClientRect();
    const gap = 9;
    const edge = 8;
    const alignRight = Boolean(tip.closest('.batch-result-stage.weave'));

    let left = alignRight ? anchor.right - panelRect.width : anchor.left;
    left = Math.max(edge, Math.min(left, viewportWidth - panelRect.width - edge));

    let top = anchor.top - panelRect.height - gap;
    const showBelow = top < edge;
    if (showBelow) top = anchor.bottom + gap;
    top = Math.max(edge, Math.min(top, viewportHeight - panelRect.height - edge));

    const arrowLeft = Math.max(8, Math.min(anchor.left + anchor.width / 2 - left - 5, panelRect.width - 18));
    panel.style.left = `${Math.round(left)}px`;
    panel.style.top = `${Math.round(top)}px`;
    panel.style.setProperty('--candidate-arrow-left', `${Math.round(arrowLeft)}px`);
    panel.classList.toggle('is-below', showBelow);
  };

  const showFloatingPanel = (tip) => {
    if (!(tip instanceof HTMLElement)) return;
    const source = tip.querySelector(':scope > .candidate-inline-panel');
    if (!source) return;

    clearHideTimer();
    if (activeTip === tip && floatingPanel?.isConnected) return;
    removeFloatingPanel();

    const panel = source.cloneNode(true);
    panel.classList.add('candidate-floating-panel');
    panel.removeAttribute('style');
    document.body.appendChild(panel);
    floatingPanel = panel;
    activeTip = tip;

    panel.addEventListener('pointerenter', clearHideTimer);
    panel.addEventListener('pointerleave', scheduleHide);
    positionFloatingPanel(tip, panel);
  };

  document.addEventListener('pointerover', (event) => {
    const tip = event.target.closest?.('.candidate-inline-tip');
    if (tip) showFloatingPanel(tip);
  });

  document.addEventListener('pointerout', (event) => {
    const tip = event.target.closest?.('.candidate-inline-tip');
    if (!tip) return;
    const next = event.relatedTarget;
    if (next instanceof Node && (tip.contains(next) || floatingPanel?.contains(next))) return;
    scheduleHide();
  });

  document.addEventListener('focusin', (event) => {
    const tip = event.target.closest?.('.candidate-inline-tip');
    if (tip) showFloatingPanel(tip);
  });

  document.addEventListener('focusout', (event) => {
    const tip = event.target.closest?.('.candidate-inline-tip');
    if (!tip) return;
    const next = event.relatedTarget;
    if (next instanceof Node && (tip.contains(next) || floatingPanel?.contains(next))) return;
    scheduleHide();
  });

  window.addEventListener('resize', removeFloatingPanel, { passive: true });
  document.addEventListener('scroll', event => {
    if (!floatingPanel?.contains(event.target)) removeFloatingPanel();
  }, true);
  document.addEventListener('keydown', event => { if (event.key === 'Escape') removeFloatingPanel(); });
  document.addEventListener('click', event => {
    if (!activeTip?.isConnected || (!activeTip.contains(event.target) && !floatingPanel?.contains(event.target))) removeFloatingPanel();
  });
})();

/* 工艺卡类卡片文本被省略号截断时，悬停补一个原生 title 显示完整内容。 */
!(function () {
  const clipped = ".tech-card-metric-value,.tech-route-node,.fixed-route-title,.fixed-route-sub,.fixed-route-node-title,.fixed-route-node-main,.fixed-route-node-sub,.review-info-value";
  document.addEventListener("mouseover", (event) => {
    const node = event.target instanceof Element ? event.target.closest(clipped) : null;
    if (!node || node.title) return;
    if (node.scrollWidth <= node.clientWidth + 1 && node.scrollHeight <= node.clientHeight + 1) return;
    const text = String(node.innerText ?? node.textContent ?? "").replace(/\s+/g, " ").trim();
    if (text) node.title = text;
  });
})();
