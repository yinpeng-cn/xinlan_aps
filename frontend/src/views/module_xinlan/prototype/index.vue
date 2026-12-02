<template>
  <div class="xinlan-page-shell" :class="{ 'is-ready': legacyReady, 'has-error': loadError }">
    <div ref="legacyHost" class="xinlan-legacy-host"></div>
    <div v-if="!legacyReady && !loadError" class="xinlan-initial-loading">
      正在读取鑫兰 APS 数据...
    </div>
    <div v-if="loadError" class="xinlan-load-error">
      <div>鑫兰原页面加载失败：{{ loadError }}</div>
      <button type="button" @click="reloadPage">重新加载</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { XinlanCustomerAPI, type CustomerUpdateForm, type XinlanCustomer } from "@/api/module_xinlan/customer";
import { XinlanProductionBatchAPI, type XinlanProductionBatch } from "@/api/module_xinlan/productionBatch";
import { XinlanScheduleAPI } from "@/api/module_xinlan/schedule";
import { useUserStore } from "@/store";

defineOptions({ name: "XinlanPrototype" });

interface LegacyCustomer {
  code: string;
  name: string;
  grade: string;
  region: string;
  transportBuffer: number;
  maxEarlyDays: number;
  allowCrossOrderCombine: boolean;
  allowCrossCustomerCombine: boolean;
  quality: string;
  source: string;
  status: string;
}

interface CustomerChangeEventDetail {
  source: "internal" | "user-edit";
  customers: LegacyCustomer[];
}

interface XinlanWindow extends Window {
  XinlanScheduleApi?: { sync: () => Promise<unknown> };
  XinlanBackend?: {
    customers: {
      list: () => Promise<LegacyCustomer[]>;
      sync: (customers: LegacyCustomer[]) => Promise<void>;
    };
    productionBatches: {
      summaries: (page?: number, pageSize?: number) => Promise<{
        items: Record<string, unknown>[]; total: number; has_more: boolean;
      }>;
      list: (query?: { status?: string; production_order_no?: string }) => Promise<XinlanProductionBatch[]>;
      detail: (id: number) => Promise<XinlanProductionBatch | null>;
      confirm: (id: number, reason?: string) => Promise<{ batch: XinlanProductionBatch; next_step: string }>;
      confirmOrder: (productionOrderNo: string, reason?: string) => Promise<Record<string, unknown>>;
      saveWeavingSpeed: (workshop: string, beamType: string, speed: number) => Promise<void>;
      confirmForOrder: (productionOrderNo: string) => Promise<{ batch: XinlanProductionBatch; next_step: string }>;
      context: (productionOrderNo: string) => Promise<unknown>;
      sync: () => Promise<unknown>;
      confirmSplitMerge: (productionOrderNo: string, reason?: string) => Promise<unknown>;
      confirmAndGenerateScheduleChain: (
        productionOrderNo: string,
        planName?: string,
        reason?: string,
        tailOption?: string,
        batchCapacity?: number,
        scheduleQty?: number,
        dyeWorkshopCode?: string,
        mergeProposalId?: number,
      ) => Promise<unknown>;
      withdrawChain: (productionOrderNo: string, planId: number, reason: string, batchIds: number[]) => Promise<unknown>;
      recalculateSplitMerge: (productionOrderNo: string, reason?: string) => Promise<unknown>;
      generateSplitMergeProposals: (productionOrderNo: string, batchCapacity?: number) => Promise<unknown>;
      generateScheduleChain: (productionOrderNo: string, planName?: string, reason?: string) => Promise<unknown>;
    };
    schedule: {
      generate: (productionOrderNo: string | string[], planName?: string, batchIds?: number[], scheduleStartDate?: string | null) => Promise<Record<string, unknown>>;
      confirm: (planId: number, reason?: string, batchIds?: number[]) => Promise<Record<string, unknown>>;
      readiness: (planId: number) => Promise<Record<string, unknown>>;
    };
  };
}

const legacyHost = ref<HTMLDivElement>();
const loadError = ref("");
const legacyReady = ref(false);
const injectedNodes: HTMLElement[] = [];
let shouldSyncCustomerChanges = false;
// 排产总览在后台预加载，首页只等待自己的基础数据。
const initialDataSources = new Set(["customer", "order", "process"]);
const initialDataReady = new Set<string>();
let legacyScriptsLoaded = false;
let initialLoadTimer: ReturnType<typeof setTimeout> | undefined;
// 旧页面是 31 个脚本顺序注入同一个 document，脚本本身不会因为组件卸载而撤销。
// 离开路由时递增该标记，正在注入的那一轮就会在下一个检查点退出，
// 否则再次进入页面会挂出第二套脚本，页面出现重复的列表、翻页条和事件监听。
let mountGeneration = 0;

function reloadPage() {
  window.location.reload();
}

function initialLoadTimedOut() {
  if (legacyReady.value) return;
  const names: Record<string, string> = { customer: "客户", order: "订单", process: "工艺" };
  const missing = [...initialDataSources].filter(source => !initialDataReady.has(source)).map(source => names[source]);
  loadError.value = `加载超时，${!legacyScriptsLoaded ? "页面脚本尚未加载完成；" : ""}${missing.length ? `尚未完成：${missing.join("、")}。` : ""}请检查浏览器网络请求及后端日志后重新加载。`;
}

function updateInitialReadiness() {
  legacyReady.value = legacyScriptsLoaded && initialDataReady.size === initialDataSources.size;
  if (legacyReady.value) {
    clearTimeout(initialLoadTimer);
    loadError.value = "";
  }
}

/**
 * 读取本地存储的 JWT。
 * Vue 端 Storage.set 用 JSON.stringify 落盘，取出的原始字符串带引号，
 * 直接塞进 Authorization 会导致后端 JWT 解码失败（401 无效认证），
 * 因此这里必须做 JSON 解析回退，与 schedule-api.js 的 accessToken() 行为一致。
 */
function readStoredToken(): string {
  for (const storage of [window.localStorage, window.sessionStorage]) {
    const raw = storage.getItem("access_token");
    if (!raw) continue;
    try {
      const parsed: unknown = JSON.parse(raw);
      if (typeof parsed === "string") return parsed;
      if (parsed && typeof parsed === "object" && "access_token" in parsed) {
        const nested = (parsed as { access_token?: unknown }).access_token;
        if (typeof nested === "string") return nested;
      }
    } catch {
      return raw;
    }
  }
  return "";
}

function preloadScheduleOverview() {
  const user = useUserStore();
  if (!readStoredToken() || (!user.getBasicInfo.is_superuser && !user.getPerms.includes("module_xinlan:schedule:query"))) return;
  // 和菜单入口走同一次同步，在途请求和已完成的数据都可直接复用。
  void (window as XinlanWindow).XinlanScheduleApi?.sync();
}

function markInitialDataReady(event: Event) {
  const source = (event as CustomEvent<{ source?: string }>).detail?.source;
  if (!source || !initialDataSources.has(source)) return;
  initialDataReady.add(source);
  updateInitialReadiness();
}

/**
 * 原 V3.3.21 的客户页面字段比当前后端表更多。
 * 已落库的基础字段优先使用；尚未建表的排产参数保留原页面默认值，等待后端模型扩展。
 */
function toLegacyCustomer(customer: XinlanCustomer): LegacyCustomer {
  return {
    code: customer.customer_code,
    name: customer.customer_name,
    // 等级空 = 未维护，与显式 B 级不同（排产对未维护不做交期修正），故不做兜底。
    grade: customer.customer_level || "",
    region: customer.region_code || "-",
    transportBuffer: 2,
    maxEarlyDays: 10,
    allowCrossOrderCombine: true,
    allowCrossCustomerCombine: false,
    quality: "待维护",
    source: customer.source_system || "ERP",
    status: customer.status === "停用" ? "disabled" : "active",
  };
}

function toCustomerPayload(customer: LegacyCustomer) {
  return {
    customer_code: customer.code,
    customer_name: customer.name,
    customer_level: customer.grade || undefined,
    region_code: customer.region || undefined,
    priority_score: 0,
    source_system: customer.source || "MANUAL",
    source_version: "V3.3.21",
  };
}

/**
 * 页面用兜底值显示空字段（等级 "B"、地区 "-"），
 * 比较时须与数据库空值等价，否则只是打开弹窗点保存就会把兜底值写成业务数据。
 */
function comparableText(value: string | null | undefined, displayFallback: string) {
  const text = (value ?? "").trim();
  return text === "" || text === displayFallback ? "" : text;
}

async function syncCustomerChanges(event: Event) {
  if (!shouldSyncCustomerChanges) return;
  const detail = (event as CustomEvent<CustomerChangeEventDetail>).detail;
  // 只接受客户弹窗中明确点击“保存”发出的事件。
  // 页面初始化产生的 internal 事件不允许写入数据库。
  if (detail?.source !== "user-edit") return;
  const customers = detail.customers;
  if (!Array.isArray(customers)) return;

  try {
    await (window as XinlanWindow).XinlanBackend?.customers.sync(customers);
  } catch (error) {
    console.error("客户主数据同步失败", error);
    ElMessage.error("客户主数据保存失败，请检查后端服务");
  }
}

function installCustomerBridge() {
  const xinlanWindow = window as XinlanWindow;
  xinlanWindow.XinlanBackend = {
    customers: {
      async list() {
        const response = await XinlanCustomerAPI.list({});
        return (response.data.data || []).map(toLegacyCustomer);
      },
      async sync(legacyCustomers) {
        const response = await XinlanCustomerAPI.list({});
        const existing = new Map((response.data.data || []).map((item) => [item.customer_code, item]));

        await Promise.all(
          legacyCustomers.map(async (legacyCustomer) => {
            const saved = existing.get(legacyCustomer.code);
            if (!saved) {
              await XinlanCustomerAPI.create(toCustomerPayload(legacyCustomer));
              return;
            }

            // 只收集真正变化的字段：无变化的客户不发请求，避免改一家刷全表
            const changes: CustomerUpdateForm = {};
            if (legacyCustomer.name !== saved.customer_name) {
              changes.customer_name = legacyCustomer.name;
            }
            // 等级按原值比对：页面「未维护」为空，与库中空值等价；显式选了 B 就是一次真实改动。
            // （后端只更新非空字段，所以这里不回传空值去清空等级。）
            if (legacyCustomer.grade && legacyCustomer.grade !== (saved.customer_level || "")) {
              changes.customer_level = legacyCustomer.grade;
            }
            if (comparableText(legacyCustomer.region, "-") !== comparableText(saved.region_code, "-")) {
              changes.region_code = legacyCustomer.region;
            }
            if (legacyCustomer.allowCrossOrderCombine !== saved.allow_cross_order_combine) {
              changes.allow_cross_order_combine = legacyCustomer.allowCrossOrderCombine;
            }
            if (legacyCustomer.allowCrossCustomerCombine !== saved.allow_cross_customer_combine) {
              changes.allow_cross_customer_combine = legacyCustomer.allowCrossCustomerCombine;
            }

            if (Object.keys(changes).length > 0) {
              await XinlanCustomerAPI.update(saved.id, changes);
            }
          })
        );
      },
    },
    productionBatches: {
      async saveWeavingSpeed(workshop, beamType, speed) {
        await XinlanProductionBatchAPI.saveWeavingSpeed(workshop, beamType, speed);
      },
      async summaries(page = 1, pageSize = 200) {
        const response = await XinlanProductionBatchAPI.summaries(page, pageSize);
        if (!response.data.data) throw new Error("生产订单摘要没有返回结果");
        return response.data.data;
      },
      async list(query = {}) {
        const response = await XinlanProductionBatchAPI.list(query);
        return response.data.data || [];
      },
      async detail(id) {
        const response = await XinlanProductionBatchAPI.detail(id);
        return response.data.data || null;
      },
      async confirm(id, reason) {
        const response = await XinlanProductionBatchAPI.confirm(id, reason);
        if (!response.data.data) throw new Error("生产批次确认没有返回结果");
        return response.data.data;
      },
      async confirmOrder(productionOrderNo, reason) {
        const response = await XinlanProductionBatchAPI.confirmForOrder(productionOrderNo, reason);
        if (!response.data.data) throw new Error("生产订单批次确认没有返回结果");
        return response.data.data;
      },
      async confirmForOrder(productionOrderNo) {
        const batches = await this.list({ production_order_no: productionOrderNo });
        const batch = batches.find((item) => item.status === "MATERIAL_WAIT") || batches[0];
        if (!batch) throw new Error(`生产订单 ${productionOrderNo} 尚未关联数据库生产批次`);
        return this.confirm(batch.id, "原型生产批次确认");
      },
      async context(productionOrderNo) {
        const response = await XinlanProductionBatchAPI.context(productionOrderNo);
        return response.data.data;
      },
      async sync() {
        const response = await XinlanProductionBatchAPI.sync();
        return response.data.data;
      },
      async confirmSplitMerge(productionOrderNo, reason) {
        const response = await XinlanProductionBatchAPI.confirmSplitMerge(productionOrderNo, reason);
        return response.data.data;
      },
      async confirmAndGenerateScheduleChain(
        productionOrderNo,
        planName,
        reason,
        tailOption,
        batchCapacity,
        scheduleQty,
        dyeWorkshopCode,
        mergeProposalId,
      ) {
        const response = await XinlanProductionBatchAPI.confirmAndGenerateScheduleChain(
          productionOrderNo,
          planName,
          reason,
          tailOption,
          batchCapacity,
          scheduleQty,
          dyeWorkshopCode,
          mergeProposalId,
        );
        return response.data.data;
      },
      async withdrawChain(productionOrderNo, planId, reason, batchIds) {
        const response = await XinlanProductionBatchAPI.withdrawChain(productionOrderNo, planId, reason, batchIds);
        return response.data.data;
      },
      async recalculateSplitMerge(productionOrderNo, reason) {
        const response = await XinlanProductionBatchAPI.recalculateSplitMerge(productionOrderNo, reason);
        return response.data.data;
      },
      async generateSplitMergeProposals(productionOrderNo, batchCapacity) {
        const response = await XinlanProductionBatchAPI.generateSplitMergeProposals(
          productionOrderNo,
          batchCapacity,
        );
        return response.data.data;
      },
      async generateScheduleChain(productionOrderNo, planName, reason) {
        const response = await XinlanProductionBatchAPI.generateScheduleChain(productionOrderNo, planName, reason);
        return response.data.data as unknown as Record<string, unknown>;
      },
    },
    schedule: {
      async generate(productionOrderNo: string | string[], planName?: string, batchIds: number[] = [], scheduleStartDate?: string | null) {
        const token = readStoredToken();
        // 多订单联合排产：一次请求覆盖全部选中订单，避免按订单循环生成
        // 把合缸共享批次重复排进多个方案（确认第二个方案时必然资源冲突）。
        const orderNos = (Array.isArray(productionOrderNo) ? productionOrderNo : [productionOrderNo]).filter(Boolean);
        const resp = await fetch("/api/v1/xinlan/schedules/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            production_order_nos: orderNos,
            production_order_no: orderNos.length === 1 ? orderNos[0] : undefined,
            batch_ids: batchIds.filter((id) => Number.isInteger(id) && id > 0),
            schedule_start_date: scheduleStartDate || undefined,
            plan_name: planName || "正式排产 CP-SAT 计算",
          }),
        });
        const json = await resp.json();
        if (!json.success || !json.data) throw new Error(json.msg || "后端没有返回排产计算结果");
        return json.data as unknown as Record<string, unknown>;
      },
      async confirm(planId: number, reason?: string, batchIds: number[] = []) {
        const token = readStoredToken();
        const resp = await fetch(`/api/v1/xinlan/schedules/plans/${planId}/confirm`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            reason: reason || "前端结果确认",
            batch_ids: batchIds.filter((id) => Number.isInteger(id) && id > 0),
          }),
        });
        const json = await resp.json();
        if (!json.success || !json.data) throw new Error(json.msg || "后端没有返回排产确认结果");
        return json.data as unknown as Record<string, unknown>;
      },
      // 批次就绪性判定真值（9 项检查，含织轴时窗可用性）。页面用它替代本地测算，
      // 同订单的每个批次各自取自己的结论，不再共用一个汇总口径。
      async readiness(planId: number) {
        const token = readStoredToken();
        let lastError: unknown;
        for (let attempt = 0; attempt < 2; attempt += 1) {
          try {
            const resp = await fetch(`/api/v1/xinlan/readiness/plans/${planId}`, {
              cache: "no-store",
              signal: AbortSignal.timeout(60_000),
              headers: {
                Authorization: `Bearer ${token}`,
                "Cache-Control": "no-cache",
              },
            });
            const body = await resp.text();
            if (!body.trim()) {
              throw new Error(`就绪性接口返回空响应（HTTP ${resp.status}）`);
            }
            let json: any;
            try {
              json = JSON.parse(body);
            } catch {
              throw new Error(`就绪性接口返回了无效 JSON（HTTP ${resp.status}）`);
            }
            if (!resp.ok || !json.success || !json.data) {
              throw new Error(json.msg || json.detail || `就绪性接口请求失败（HTTP ${resp.status}）`);
            }
            return json.data as unknown as Record<string, unknown>;
          } catch (error) {
            lastError = error;
            if (attempt === 0) await new Promise((resolve) => setTimeout(resolve, 600));
          }
        }
        throw lastError instanceof Error ? lastError : new Error("排产就绪性读取失败");
      },
    },
  };

  // 原客户模块每次保存都会抛出该事件；首次初始化不写入，避免把默认模拟数据回灌数据库。
  window.addEventListener("xinlan:customer-master-changed", syncCustomerChanges);
}

function appendStyles(sourceDocument: Document, baseUrl: string) {
  sourceDocument.head.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]').forEach((sourceLink) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = new URL(sourceLink.getAttribute("href") || "", baseUrl).href;
    link.dataset.xinlanLegacyAsset = "style";
    document.head.appendChild(link);
    injectedNodes.push(link);
  });
}

async function appendScript(source: string, baseUrl: string, generation: number) {
  // 组件已卸载或再次挂载时，上一轮的脚本队列必须停止，否则同一个 document 里会跑第二套页面脚本。
  if (generation !== mountGeneration) return;
  await new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = new URL(source, baseUrl).href;
    script.async = false;
    script.dataset.xinlanLegacyAsset = "script";
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`脚本加载失败：${source}`));
    document.body.appendChild(script);
    injectedNodes.push(script);
  });
}

function preloadScripts(sources: string[], baseUrl: string) {
  // 脚本仍按原顺序执行；提前并行下载，避免每执行完一个才开始下载下一个。
  const urls = new Set(sources.map(source => new URL(source, baseUrl).href));
  urls.forEach(href => {
    const link = document.createElement("link");
    link.rel = "preload";
    link.as = "script";
    link.href = href;
    link.dataset.xinlanLegacyAsset = "preload";
    document.head.appendChild(link);
    injectedNodes.push(link);
  });
}

// 旧原型页面会把演示排产、异常、反馈、审计等写进 localStorage。这些数据在
// PostgreSQL 里并不存在，却会在联动排产总览和车间页冒充真实订单，所以进入页面
// 时统一清掉。只清理业务演示数据，不动角色、权限、策略、系统设置与甘特图锁定
// 这些用户配置。
const LEGACY_PROTOTYPE_STORAGE_KEYS = [
  "xinlan_aps_customer_master_v1",
  "xinlan_aps_audit_logs_v4",
  "xinlan_aps_sync_jobs_v3",
  "xinlan_aps_system_backup_v1",
  "XINLAN_APS_BACKUP_V2",
  "xinlan_p1_dispatch_v1",
  "xinlan_p1_dispatch_v2",
  "xinlan_p1_exceptions_v1",
  "xinlan_p1_feedback_v1",
  "xinlan_p1_order_changes_v1",
  "xinlan_p1_upstream_order_signals_v1",
  "xinlanYarnAllocationSnapshotV2",
];

async function mountLegacyPage(generation: number) {
  const stale = () => generation !== mountGeneration;
  const baseUrl = new URL("/xinlan-v3.3.21/index.html", window.location.origin).href;
  const response = await fetch(baseUrl, { cache: "no-store" });
  if (!response.ok) throw new Error(`原页面请求失败（${response.status}）`);
  if (stale()) return;

  const sourceDocument = new DOMParser().parseFromString(await response.text(), "text/html");
  const scriptSources = Array.from(sourceDocument.body.querySelectorAll<HTMLScriptElement>("script[src]")).map(
    (script) => script.getAttribute("src") || ""
  );
  if (stale()) return;

  sourceDocument.body.querySelectorAll("script").forEach((script) => script.remove());
  appendStyles(sourceDocument, baseUrl);
  preloadScripts(scriptSources, baseUrl);

  if (!legacyHost.value) return;
  // 客户数据以 PostgreSQL 为准，不沿用旧页面 localStorage 中的演示数据。
  LEGACY_PROTOTYPE_STORAGE_KEYS.forEach((key) => localStorage.removeItem(key));
  legacyHost.value.innerHTML = sourceDocument.body.innerHTML;

  // 原脚本有顺序依赖：应用外壳先创建模块容器，其余模块脚本再挂载内容。
  for (const source of scriptSources) {
    await appendScript(source, baseUrl, generation);
  }
  if (stale()) return;
  shouldSyncCustomerChanges = true;
}

onMounted(async () => {
  const generation = ++mountGeneration;
  initialLoadTimer = setTimeout(initialLoadTimedOut, 60_000);
  try {
    window.addEventListener("xinlan:initial-data-ready", markInitialDataReady);
    installCustomerBridge();
    await mountLegacyPage(generation);
    if (generation !== mountGeneration) return;
    legacyScriptsLoaded = true;
    preloadScheduleOverview();
    updateInitialReadiness();
  } catch (error) {
    if (generation !== mountGeneration) return;
    clearTimeout(initialLoadTimer);
    loadError.value = error instanceof Error ? error.message : "未知错误";
  }
});

onBeforeUnmount(() => {
  mountGeneration += 1;
  clearTimeout(initialLoadTimer);
  // 避免离开后再进入页面时，同一次客户保存触发多次后端同步。
  window.removeEventListener("xinlan:customer-master-changed", syncCustomerChanges);
  window.removeEventListener("xinlan:initial-data-ready", markInitialDataReady);
  shouldSyncCustomerChanges = false;
  delete (window as XinlanWindow).XinlanBackend;
  injectedNodes.forEach((node) => node.remove());
  injectedNodes.length = 0;
  if (legacyHost.value) legacyHost.value.replaceChildren();
});
</script>

<style lang="scss">
.xinlan-page-shell {
  position: relative;
  width: 100%;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  // 原型注入在本组件同一 document 内，宿主 html.dark 的 color-scheme 会让未声明背景的原生控件变黑
  color-scheme: light;
}

.xinlan-legacy-host {
  width: 100%;
  height: 100%;
}

// 原型 CSS 里 .form-control 的控件只声明了边框没声明背景，补白底兜底
.xinlan-page-shell .form-control input,
.xinlan-page-shell .form-control select,
.xinlan-page-shell .form-control textarea {
  background-color: #fff;
}

.xinlan-page-shell:not(.is-ready) .xinlan-legacy-host {
  visibility: hidden;
}

.xinlan-initial-loading,
.xinlan-load-error {
  position: absolute;
  inset: 0;
  z-index: 20;
  display: grid;
  place-items: center;
  background: #f5f7fa;
  color: #606266;
}

.xinlan-load-error {
  color: #f56c6c;
}
</style>
