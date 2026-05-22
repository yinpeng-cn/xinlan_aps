<template>
  <div class="productization-page">
    <section class="summary-band">
      <div>
        <p class="eyebrow">{{ pageMeta.scope }}</p>
        <h2>{{ pageMeta.title }}</h2>
      </div>
      <div class="actions">
        <el-button v-if="viewKind === 'schedulingRun'" type="primary" @click="runScheduling">
          执行排产
        </el-button>
        <el-button v-if="viewKind === 'imageGenerate'" type="primary" @click="runImageGenerate">
          提交生成
        </el-button>
        <el-button @click="loadData">刷新</el-button>
      </div>
    </section>

    <el-row :gutter="12" class="metrics">
      <el-col v-for="item in metrics" :key="item.label" :xs="12" :sm="8" :md="6">
        <div class="metric">
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </div>
      </el-col>
    </el-row>

    <el-card shadow="never" class="main-table">
      <template #header>
        <div class="card-title">
          <span>{{ pageMeta.tableTitle }}</span>
          <el-tag size="small" effect="plain">{{ rows.length }} 条</el-tag>
        </div>
      </template>

      <el-table v-loading="loading" :data="rows" border stripe height="520">
        <el-table-column
          v-for="column in columns"
          :key="column.prop"
          :prop="column.prop"
          :label="column.label"
          min-width="130"
          show-overflow-tooltip
        />
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import ProductizationAdminAPI from "@/api/admin/productization";
import PackageProductizationAPI from "@/api/package/productization";
import SchedulingAPI from "@/api/product/scheduling";
import ImageDesignAPI from "@/api/product/imageDesign";

defineOptions({ name: "ProductizationPage" });

const route = useRoute();
const loading = ref(false);
const rows = ref<any[]>([]);
const metrics = ref<{ label: string; value: string | number }[]>([]);

const viewKind = computed(() => {
  const path = route.path;
  if (path.includes("/admin/product-modules")) return "productModules";
  if (path.includes("/admin/tasks")) return "tasks";
  if (path.includes("/admin/audit")) return "audit";
  if (path.includes("/admin/alert")) return "alert";
  if (path.includes("/package/extension")) return "extension";
  if (path.includes("/package/list")) return "package";
  if (path.includes("/product/scheduling/run")) return "schedulingRun";
  if (path.includes("/product/scheduling/gantt")) return "schedulingGantt";
  if (path.includes("/product/scheduling/analysis")) return "schedulingAnalysis";
  if (path.includes("/product/scheduling/plan-batches")) return "schedulingBatches";
  if (path.includes("/product/scheduling")) return "schedulingOrders";
  if (path.includes("/product/image-design/generate")) return "imageGenerate";
  if (path.includes("/product/image-design/schemes")) return "imageSchemes";
  if (path.includes("/product/image-design/review")) return "imageSchemes";
  if (path.includes("/product/image-design/process-output")) return "imageOutput";
  if (path.includes("/product/image-design/history")) return "imageJobs";
  if (path.includes("/product/image-design")) return "imageElements";
  return "productModules";
});

const pageMeta = computed(() => {
  const meta: Record<string, { scope: string; title: string; tableTitle: string }> = {
    productModules: { scope: "L0 管理中台", title: "产品模块管理", tableTitle: "模块注册与租户授权" },
    tasks: { scope: "L0 管理中台", title: "任务中心", tableTitle: "异步任务追踪" },
    audit: { scope: "L0 管理中台", title: "审计日志", tableTitle: "操作审计" },
    alert: { scope: "L0 管理中台", title: "告警事件", tableTitle: "异常与超限事件" },
    package: { scope: "L2 定制包", title: "定制包管理", tableTitle: "插件包部署状态" },
    extension: { scope: "L2 定制包", title: "扩展点管理", tableTitle: "扩展点与实现绑定" },
    schedulingOrders: { scope: "L1 智能排产", title: "工单池", tableTitle: "待排工单" },
    schedulingBatches: { scope: "L1 智能排产", title: "排产批次", tableTitle: "批次计划" },
    schedulingRun: { scope: "L1 智能排产", title: "执行排产", tableTitle: "排产任务" },
    schedulingGantt: { scope: "L1 智能排产", title: "甘特图", tableTitle: "设备任务时间轴" },
    schedulingAnalysis: { scope: "L1 智能排产", title: "负荷分析", tableTitle: "资源负荷" },
    imageElements: { scope: "L1 印花自动生成", title: "元素库", tableTitle: "素材元素" },
    imageGenerate: { scope: "L1 印花自动生成", title: "AI生成", tableTitle: "生成历史" },
    imageSchemes: { scope: "L1 印花自动生成", title: "设计方案与评审", tableTitle: "方案版本" },
    imageOutput: { scope: "L1 印花自动生成", title: "工艺输出", tableTitle: "PLM同步与生产文件" },
    imageJobs: { scope: "L1 印花自动生成", title: "生成历史", tableTitle: "任务记录" },
  };
  return meta[viewKind.value] || meta.productModules;
});

const columns = computed(() => {
  const base: Record<string, { prop: string; label: string }[]> = {
    productModules: [
      { prop: "module_code", label: "模块编码" },
      { prop: "module_name", label: "模块名称" },
      { prop: "module_status", label: "状态" },
      { prop: "entry_route", label: "入口路由" },
      { prop: "version", label: "版本" },
    ],
    tasks: [
      { prop: "task_id", label: "任务ID" },
      { prop: "module_code", label: "模块" },
      { prop: "task_name", label: "任务名称" },
      { prop: "task_status", label: "状态" },
      { prop: "progress", label: "进度" },
      { prop: "trace_id", label: "Trace" },
    ],
    audit: [
      { prop: "module_code", label: "模块" },
      { prop: "action", label: "动作" },
      { prop: "object_type", label: "对象" },
      { prop: "result", label: "结果" },
      { prop: "trace_id", label: "Trace" },
    ],
    alert: [
      { prop: "alert_level", label: "级别" },
      { prop: "module_code", label: "模块" },
      { prop: "title", label: "标题" },
      { prop: "handle_status", label: "处理状态" },
    ],
    package: [
      { prop: "package_code", label: "包编码" },
      { prop: "package_name", label: "包名称" },
      { prop: "module_code", label: "产品模块" },
      { prop: "version", label: "版本" },
      { prop: "package_status", label: "状态" },
    ],
    extension: [
      { prop: "point_code", label: "扩展点" },
      { prop: "point_name", label: "名称" },
      { prop: "module_code", label: "模块" },
      { prop: "fallback_policy", label: "兜底策略" },
    ],
    schedulingOrders: [
      { prop: "work_order_no", label: "工单号" },
      { prop: "product_name", label: "产品" },
      { prop: "quantity", label: "数量" },
      { prop: "priority", label: "优先级" },
      { prop: "business_status", label: "状态" },
      { prop: "due_time", label: "交期" },
    ],
    schedulingBatches: [
      { prop: "batch_no", label: "批次号" },
      { prop: "batch_name", label: "批次名称" },
      { prop: "plan_status", label: "状态" },
      { prop: "task_id", label: "任务ID" },
    ],
    schedulingGantt: [
      { prop: "work_order_no", label: "工单" },
      { prop: "operation_name", label: "工序" },
      { prop: "resource_code", label: "资源" },
      { prop: "start_time", label: "开始" },
      { prop: "end_time", label: "结束" },
      { prop: "locked", label: "锁定" },
    ],
    schedulingAnalysis: [
      { prop: "resource_code", label: "资源编码" },
      { prop: "resource_name", label: "资源名称" },
      { prop: "resource_type", label: "类型" },
      { prop: "capacity", label: "产能" },
      { prop: "load_rate", label: "负荷率" },
    ],
    imageElements: [
      { prop: "element_code", label: "元素编码" },
      { prop: "element_name", label: "名称" },
      { prop: "category", label: "分类" },
      { prop: "object_path", label: "对象路径" },
    ],
    imageSchemes: [
      { prop: "scheme_code", label: "方案编码" },
      { prop: "scheme_name", label: "方案名称" },
      { prop: "current_version", label: "版本" },
      { prop: "scheme_status", label: "状态" },
      { prop: "preview_object", label: "预览对象" },
    ],
    imageOutput: [
      { prop: "output_code", label: "输出编码" },
      { prop: "scheme_code", label: "方案" },
      { prop: "colorway", label: "套色" },
      { prop: "plm_sync_status", label: "PLM状态" },
      { prop: "output_object", label: "输出文件" },
    ],
    imageJobs: [
      { prop: "task_id", label: "任务ID" },
      { prop: "prompt", label: "Prompt" },
      { prop: "model_version", label: "模型" },
      { prop: "job_status", label: "状态" },
      { prop: "result_object", label: "结果对象" },
    ],
  };
  return base[viewKind.value] || base.productModules;
});

async function loadData() {
  loading.value = true;
  try {
    const params = { page_no: 1, page_size: 50 };
    let response: any;
    if (viewKind.value === "productModules") response = await ProductizationAdminAPI.listProductModules(params);
    else if (viewKind.value === "tasks" || viewKind.value === "schedulingRun") response = await ProductizationAdminAPI.listTasks(params);
    else if (viewKind.value === "audit") response = await ProductizationAdminAPI.listAudit(params);
    else if (viewKind.value === "alert") response = await ProductizationAdminAPI.listAlerts(params);
    else if (viewKind.value === "package") response = await PackageProductizationAPI.listPackages(params);
    else if (viewKind.value === "extension") response = await PackageProductizationAPI.listExtensionPoints(params);
    else if (viewKind.value === "schedulingBatches") response = await SchedulingAPI.planBatches(params);
    else if (viewKind.value === "schedulingGantt") response = await SchedulingAPI.gantt(params);
    else if (viewKind.value === "schedulingAnalysis") {
      response = await SchedulingAPI.analysis();
      rows.value = response.data.data;
      setMetrics();
      return;
    } else if (viewKind.value === "schedulingOrders") response = await SchedulingAPI.workOrders(params);
    else if (viewKind.value === "imageSchemes") response = await ImageDesignAPI.schemes(params);
    else if (viewKind.value === "imageOutput") response = await ImageDesignAPI.processOutput(params);
    else if (viewKind.value === "imageJobs" || viewKind.value === "imageGenerate") response = await ImageDesignAPI.jobs(params);
    else response = await ImageDesignAPI.elements(params);
    rows.value = response.data.data.items;
    setMetrics();
  } finally {
    loading.value = false;
  }
}

async function setMetrics() {
  metrics.value = [
    { label: "当前记录", value: rows.value.length },
    { label: "可用模块", value: rows.value.filter((item) => item.status === "0").length || "-" },
    { label: "租户隔离", value: "已启用" },
    { label: "任务追踪", value: "统一" },
  ];
}

async function runScheduling() {
  const response = await SchedulingAPI.run();
  ElMessage.success(`任务已提交：${response.data.data.task_id}`);
  await loadData();
}

async function runImageGenerate() {
  const response = await ImageDesignAPI.generate();
  ElMessage.success(`生成任务已提交：${response.data.data.task_id}`);
  await loadData();
}

watch(() => route.path, loadData);
onMounted(loadData);
</script>

<style scoped lang="scss">
.productization-page {
  padding: 16px;
}

.summary-band {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 18px 20px;
  margin-bottom: 12px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

.summary-band h2 {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 700;
}

.eyebrow {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.actions {
  display: flex;
  gap: 8px;
}

.metrics {
  margin-bottom: 12px;
}

.metric {
  min-height: 76px;
  padding: 14px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  background: var(--el-bg-color);
}

.metric span {
  display: block;
  margin-bottom: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.metric strong {
  font-size: 22px;
}

.main-table {
  border-radius: 8px;
}

.card-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
</style>
