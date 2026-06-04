<template>
  <div class="ai-dashboard">
    <!-- ======== 顶部控制栏 ======== -->
    <div class="dashboard-toolbar">
      <div class="toolbar-left">
        <el-radio-group v-model="granularity" size="small" @change="handleGranularityChange">
          <el-radio-button value="day">日</el-radio-button>
          <el-radio-button value="month">月</el-radio-button>
          <el-radio-button value="year">年</el-radio-button>
        </el-radio-group>
        <el-date-picker
          v-model="dateRange"
          type="daterange"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          size="small"
          value-format="YYYY-MM-DD"
          :shortcuts="dateShortcuts"
          class="!ml-3 !w-260px"
          @change="handleDateChange"
        />
        <el-button size="small" type="primary" :icon="Refresh" class="!ml-2" @click="loadAllData">
          刷新
        </el-button>
      </div>
      <div class="toolbar-right">
        <el-select
          v-if="isSuperAdmin"
          v-model="selectedTenant"
          size="small"
          placeholder="全部租户"
          clearable
          filterable
          class="!w-180px"
          @change="handleTenantChange"
        >
          <el-option label="全部租户" value="" />
          <el-option
            v-for="t in tenantOptions"
            :key="t.tenant_id"
            :label="t.name"
            :value="t.tenant_id"
          />
        </el-select>
        <el-tooltip content="开启后统计卡片展示与上期的变化百分比">
          <el-checkbox-button
            v-model="showComparison"
            :class="{ 'comparison-active': showComparison }"
            class="comparison-btn !ml-3"
            @change="loadAllData"
          >
            <el-icon :size="16"><DataAnalysis /></el-icon>
            <span class="!ml-1">与上周对比</span>
          </el-checkbox-button>
        </el-tooltip>
        <el-tooltip content="检查配额预警">
          <el-button size="small" :type="hasLowQuota ? 'danger' : 'default'" class="!ml-2" @click="checkAlert">
            <el-badge :value="lowQuotaCount" :hidden="lowQuotaCount === 0" :max="99">
              <el-icon :size="16"><Bell /></el-icon>
            </el-badge>
          </el-button>
        </el-tooltip>
      </div>
    </div>

    <!-- ======== 统计概览卡片 ======== -->
    <el-row :gutter="16" class="stats-row">
      <el-col :xs="24" :sm="12" :md="6">
        <div class="stat-card card-gradient-blue" v-loading="loading">
          <div class="stat-icon"><el-icon :size="28"><TrendCharts /></el-icon></div>
          <div class="stat-body">
            <div class="stat-value">{{ animatedStats.total_calls.toLocaleString() }}</div>
            <div class="stat-label">总调用次数</div>
          </div>
          <div v-if="showComparison && comparison" class="stat-change" :class="comparison.change_rate.total_calls >= 0 ? 'up' : 'down'">
            {{ comparison.change_rate.total_calls >= 0 ? '↑' : '↓' }} {{ Math.abs(comparison.change_rate.total_calls) }}%
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <div class="stat-card card-gradient-green" v-loading="loading">
          <div class="stat-icon"><el-icon :size="28"><CircleCheck /></el-icon></div>
          <div class="stat-body">
            <div class="stat-value">{{ animatedStats.success_rate }}%</div>
            <div class="stat-label">成功率</div>
          </div>
          <div v-if="showComparison && comparison" class="stat-change" :class="comparison.change_rate.success_calls >= 0 ? 'up' : 'down'">
            {{ comparison.change_rate.success_calls >= 0 ? '↑' : '↓' }} {{ Math.abs(comparison.change_rate.success_calls) }}%
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <div class="stat-card card-gradient-orange" v-loading="loading">
          <div class="stat-icon"><el-icon :size="28"><Timer /></el-icon></div>
          <div class="stat-body">
            <div class="stat-value">{{ animatedStats.avg_duration_ms }}ms</div>
            <div class="stat-label">平均耗时</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="24" :sm="12" :md="6">
        <div class="stat-card card-gradient-purple stat-card-clickable" v-loading="loading" @click="goRecharge">
          <div class="stat-icon"><el-icon :size="28"><Wallet /></el-icon></div>
          <div class="stat-body">
            <div class="stat-value">{{ animatedStats.total_remaining.toLocaleString() }}</div>
            <div class="stat-label">可用余量 <span class="stat-label-hint">点击充值 →</span></div>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- ======== 图表区域 ======== -->
    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :lg="16">
        <el-card shadow="never" class="chart-card">
          <template #header>
            <div class="card-title">
              <span>📈 调用趋势</span>
              <el-tag v-if="granularity === 'day'" size="small" type="info">日视图</el-tag>
              <el-tag v-else-if="granularity === 'month'" size="small" type="success">月视图</el-tag>
              <el-tag v-else size="small" type="warning">年视图</el-tag>
            </div>
          </template>
          <div ref="trendChartRef" class="chart-box" v-loading="chartLoading" />
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card shadow="never" class="chart-card">
          <template #header>
            <div class="card-title">
              <span>🍩 端点调用分布</span>
            </div>
          </template>
          <div ref="pieChartRef" class="chart-box" v-loading="chartLoading" />
        </el-card>
      </el-col>
    </el-row>

    <!-- ======== 配额余量 ======== -->
    <el-card shadow="never" class="chart-card !mt-4">
      <template #header>
        <div class="card-title">
          <span>📊 配额余量</span>
          <el-tag v-if="lowQuotaCount > 0" size="small" type="danger">
             {{ lowQuotaCount }} 个配额不足
          </el-tag>
        </div>
      </template>
      <div v-if="remainingList.length === 0" class="empty-state">
        <el-empty description="暂无配额数据" />
      </div>
      <el-row v-else :gutter="16">
        <el-col v-for="item in remainingList" :key="`${item.tenant_id}-${item.endpoint_id}`" :xs="24" :sm="12" :md="8" :lg="6" class="!mb-4">
          <div class="quota-card" :class="{ 'quota-low': item.is_low }">
            <div class="quota-header">
              <span class="quota-tenant">{{ item.tenant_name }}</span>
              <el-tag v-if="item.is_low" type="danger" size="small" effect="dark">● 不足</el-tag>
            </div>
            <div class="quota-endpoint">{{ item.endpoint_name }}</div>
            <div class="quota-progress">
              <el-progress
                :percentage="item.total_limit > 0 ? Math.round((item.used_total / item.total_limit) * 100) : 0"
                :color="item.is_low ? '#e74c3c' : item.remaining / item.total_limit > 0.3 ? '#67c23a' : '#e6a23c'"
                :stroke-width="12"
                :show-text="false"
              />
            </div>
            <div class="quota-footer">
              <span class="quota-remaining" :class="{ 'text-danger': item.is_low }">
                剩余 <strong>{{ item.remaining.toLocaleString() }}</strong> 次
              </span>
              <span class="quota-used">已用 {{ item.used_total.toLocaleString() }}</span>
            </div>
          </div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from "vue";
import * as echarts from "echarts/core";
import { LineChart, BarChart, PieChart } from "echarts/charts";
import {
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  GraphicComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([
  LineChart, BarChart, PieChart,
  TitleComponent, TooltipComponent, LegendComponent,
  GridComponent, GraphicComponent,
  CanvasRenderer,
]);
import { Refresh, Bell, TrendCharts, CircleCheck, Timer, Wallet, DataAnalysis } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useRouter } from "vue-router";
import DashboardAPI from "@/api/cloudAi/dashboard";
import TenantAPI from "@/api/module_system/tenant";
import { useUserStoreHook } from "@/store/modules/user.store";

defineOptions({ name: "AIDashboard" });

const router = useRouter();
const userStore = useUserStoreHook();
const isSuperAdmin = computed(() => userStore.basicInfo?.is_superuser === true);

// ========== 图表Refs ==========
const trendChartRef = ref<HTMLDivElement | null>(null);
const pieChartRef = ref<HTMLDivElement | null>(null);
let trendChart: echarts.ECharts | null = null;
let pieChart: echarts.ECharts | null = null;

// ========== 状态 ==========
const loading = ref(false);
const chartLoading = ref(false);
const granularity = ref<"day" | "month" | "year">("day");
const dateRange = ref<[string, string] | null>(null);
const selectedTenant = ref("");
const showComparison = ref(false);
const tenantOptions = ref<any[]>([]);
const lowQuotaCount = ref(0);

const summary = ref<any>({ total_calls: 0, success_calls: 0, failed_calls: 0, blocked_calls: 0, timeout_calls: 0, avg_duration_ms: 0, total_tokens: 0, success_rate: 0 });
const trendData = ref<any[]>([]);
const pieData = ref<any[]>([]);
const remainingList = ref<any[]>([]);
const comparison = ref<any>(null);

const animatedStats = reactive({ total_calls: 0, success_rate: 0, avg_duration_ms: 0, total_remaining: 0 });
const totalRemaining = computed(() => remainingList.value.reduce((sum, item) => sum + (item.remaining || 0), 0));
const hasLowQuota = computed(() => remainingList.value.some((item) => item.is_low));

const dateShortcuts = [
  { text: "近7天", value: () => { const e = new Date(); const s = new Date(); s.setDate(s.getDate() - 7); return [s, e] as any; } },
  { text: "近30天", value: () => { const e = new Date(); const s = new Date(); s.setDate(s.getDate() - 30); return [s, e] as any; } },
  { text: "近3个月", value: () => { const e = new Date(); const s = new Date(); s.setMonth(s.getMonth() - 3); return [s, e] as any; } },
  { text: "近1年", value: () => { const e = new Date(); const s = new Date(); s.setFullYear(s.getFullYear() - 1); return [s, e] as any; } },
];

// ========== 数字动画 ==========
function animateValue(key: keyof typeof animatedStats, target: number, duration = 600) {
  const start = animatedStats[key];
  const startTime = performance.now();
  function step(now: number) {
    const elapsed = now - startTime;
    const progress = Math.min(elapsed / duration, 1);
    const eased = 1 - Math.pow(1 - progress, 3);
    (animatedStats as any)[key] = key === "success_rate" || key === "avg_duration_ms"
      ? parseFloat((start + (target - start) * eased).toFixed(2))
      : Math.round(start + (target - start) * eased);
    if (progress < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}

// ========== 构建查询参数 ==========
function buildParams() {
  const params: any = { tenant_id: selectedTenant.value || undefined };
  if (dateRange.value && dateRange.value.length === 2) {
    params.start_date = dateRange.value[0];
    params.end_date = dateRange.value[1];
  }
  return params;
}

// ========== 数据加载 ==========
async function loadSummary() {
  const res = await DashboardAPI.getSummary(buildParams());
  const data = res.data?.data;
  if (data) {
    summary.value = data;
    animateValue("total_calls", data.total_calls);
    animateValue("success_rate", data.success_rate);
    animateValue("avg_duration_ms", data.avg_duration_ms);
  }
}

async function loadTrend() {
  const params = { ...buildParams(), granularity: granularity.value };
  const res = await DashboardAPI.getTrend(params);
  trendData.value = res.data?.data || [];
  await nextTick();
  renderTrendChart();
}

async function loadPie() {
  const res = await DashboardAPI.getEndpointPie(buildParams());
  pieData.value = res.data?.data || [];
  await nextTick();
  renderPieChart();
}

async function loadRemaining() {
  const res = await DashboardAPI.getRemaining({ tenant_id: selectedTenant.value || undefined });
  remainingList.value = res.data?.data || [];
  lowQuotaCount.value = remainingList.value.filter((item) => item.is_low).length;
  animateValue("total_remaining", totalRemaining.value);
}

async function loadComparison() {
  if (!showComparison.value) { comparison.value = null; return; }
  const baseParams = buildParams();
  const now = new Date();
  const currentEnd = new Date().toISOString().slice(0, 10);
  let currentStart: string;
  let prevEnd: string;
  let prevStart: string;
  if (granularity.value === "year") {
    currentStart = `${now.getFullYear()}-01-01`;
    prevEnd = `${now.getFullYear() - 1}-12-31`;
    prevStart = `${now.getFullYear() - 1}-01-01`;
  } else if (granularity.value === "month") {
    currentStart = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-01`;
    const lastDay = new Date(now.getFullYear(), now.getMonth(), 0);
    prevEnd = lastDay.toISOString().slice(0, 10);
    prevStart = `${lastDay.getFullYear()}-${String(lastDay.getMonth() + 1).padStart(2, "0")}-01`;
  } else {
    const s = new Date(); s.setDate(s.getDate() - 7);
    currentStart = s.toISOString().slice(0, 10);
    const ps = new Date(s); ps.setDate(ps.getDate() - 7);
    prevEnd = new Date(s.getTime() - 86400000).toISOString().slice(0, 10);
    prevStart = ps.toISOString().slice(0, 10);
  }
  const params = {
    ...baseParams, granularity: granularity.value,
    current_start: currentStart, current_end: currentEnd,
    prev_start: prevStart, prev_end: prevEnd,
  };
  const res = await DashboardAPI.getComparison(params);
  comparison.value = res.data?.data || null;
}

async function loadAllData() {
  loading.value = true; chartLoading.value = true;
  try { await Promise.all([loadSummary(), loadTrend(), loadPie(), loadRemaining(), loadComparison()]); }
  catch (e) { console.error(e); }
  finally { loading.value = false; chartLoading.value = false; }
}

function handleGranularityChange() { loadAllData(); }
function handleDateChange() { loadAllData(); }
function handleTenantChange() { loadAllData(); }

async function checkAlert() {
  try {
    const res = await DashboardAPI.checkAndAlert(selectedTenant.value || undefined);
    const data = res.data?.data;
    ElMessage.success(`配额预警检查完成，${data?.alerted_count || 0} 个配额不足`);
    await loadRemaining();
  } catch (e) { ElMessage.error("配额预警检查失败"); }
}

function goRecharge() {
  router.push({ name: "CloudAiRecharge" });
}

// ========== 趋势图 ==========
function renderTrendChart() {
  if (!trendChartRef.value || trendData.value.length === 0) return;
  if (!trendChart) trendChart = echarts.init(trendChartRef.value);
  const dates = trendData.value.map((d) => d.date);
  trendChart.setOption({
    tooltip: { trigger: "axis", backgroundColor: "rgba(5,10,25,0.9)", borderColor: "#2a4a7f", textStyle: { color: "#e0e6ff", fontSize: 12 } },
    legend: { data: ["成功", "失败", "拦截", "总调用"], bottom: 0, textStyle: { color: "#7a8bb5", fontSize: 11 }, icon: "roundRect" },
    grid: { left: "3%", right: "4%", top: "8%", bottom: "14%", containLabel: true },
    xAxis: { type: "category", data: dates, axisLine: { lineStyle: { color: "#1e3150" } }, axisLabel: { color: "#7a8bb5", fontSize: 10, rotate: dates.length > 20 ? 45 : 0 } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: "#1a2840", type: "dashed" } }, axisLabel: { color: "#7a8bb5" } },
    series: [
      { name: "总调用", type: "line", data: trendData.value.map((d) => d.total_count), smooth: true, symbol: "none", lineStyle: { width: 3, color: "#00d4ff" }, areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(0,212,255,0.35)" }, { offset: 1, color: "rgba(0,212,255,0.02)" }]) } },
      { name: "成功", type: "bar", data: trendData.value.map((d) => d.success_count), barWidth: 10, itemStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "#00e676" }, { offset: 1, color: "#009624" }]), borderRadius: [3, 3, 0, 0] }, stack: "detail" },
      { name: "失败", type: "bar", data: trendData.value.map((d) => d.failed_count), barWidth: 10, itemStyle: { color: "#ff1744" }, stack: "detail" },
      { name: "拦截", type: "bar", data: trendData.value.map((d) => d.blocked_count), barWidth: 10, itemStyle: { color: "#ff9100" }, stack: "detail" },
    ],
  }, true);
}

// ========== 饼图 ==========
function renderPieChart() {
  if (!pieChartRef.value) return;
  if (!pieChart) pieChart = echarts.init(pieChartRef.value);
  const seriesData = pieData.value.map((d) => ({ name: d.endpoint_name, value: d.total_count }));
  const colors = ["#00d4ff", "#00e676", "#ff9100", "#d500f9", "#00e5ff", "#ff6e40", "#7c8aff", "#b388ff"];
  pieChart.setOption({
    tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)", backgroundColor: "rgba(5,10,25,0.9)", borderColor: "#2a4a7f", textStyle: { color: "#e0e6ff" } },
    legend: { orient: "horizontal", bottom: 0, textStyle: { color: "#7a8bb5", fontSize: 10 } },
    color: colors,
    series: [{
      type: "pie", radius: ["48%", "78%"], center: ["50%", "42%"], avoidLabelOverlap: false,
      itemStyle: { borderRadius: 6, borderColor: "#0b1428", borderWidth: 3 },
      label: { show: true, formatter: "{b}\n{d}%", color: "#7a8bb5", fontSize: 10 },
      emphasis: { label: { fontSize: 14, fontWeight: "bold" }, scaleSize: 8 },
      data: seriesData,
    }],
  }, true);
}

// ========== 租户选项 ==========
async function loadTenants() {
  if (!isSuperAdmin.value) return;
  try { const res = await TenantAPI.listTenantAvailable(); tenantOptions.value = res.data?.data || []; }
  catch (e) { console.error(e); }
}

function handleResize() { trendChart?.resize(); pieChart?.resize(); }

onMounted(async () => {
  await loadTenants();
  await loadAllData();
  setTimeout(checkAlert, 3000);
  window.addEventListener("resize", handleResize);
});

onUnmounted(() => {
  trendChart?.dispose();
  pieChart?.dispose();
  window.removeEventListener("resize", handleResize);
});
</script>

<style lang="scss" scoped>
.ai-dashboard { padding: 4px 0; }

.dashboard-toolbar {
  display: flex; justify-content: space-between; align-items: center;
  flex-wrap: wrap; gap: 8px; margin-bottom: 16px;
  padding: 12px 16px; background: linear-gradient(135deg, #0d1b33 0%, #111d3a 100%);
  border-radius: 8px; border: 1px solid #1e3150;
  .toolbar-left, .toolbar-right { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
}

.stats-row { margin-bottom: 16px; }

.stat-card {
  display: flex; align-items: center; gap: 14px; padding: 20px 16px;
  border-radius: 10px; color: #fff; position: relative;
  overflow: hidden; min-height: 88px; cursor: default;
  transition: transform .2s, box-shadow .2s;
  &:hover { transform: translateY(-2px); box-shadow: 0 8px 25px rgba(0,0,0,.3); }
  .stat-icon { opacity: .85; }
  .stat-body { flex: 1; }
  .stat-value { font-size: 26px; font-weight: 700; line-height: 1.2; }
  .stat-label { font-size: 12px; opacity: .75; margin-top: 2px; }
  .stat-change { position: absolute; top: 10px; right: 12px; font-size: 11px; padding: 2px 6px; border-radius: 4px;
    &.up { background: rgba(0,230,118,.2); color: #00e676; }
    &.down { background: rgba(255,23,68,.2); color: #ff1744; }
  }
}
.card-gradient-blue { background: linear-gradient(135deg, #0d47a1, #1565c0); }
.card-gradient-green { background: linear-gradient(135deg, #1b5e20, #2e7d32); }
.card-gradient-orange { background: linear-gradient(135deg, #e65100, #ef6c00); }
.card-gradient-purple { background: linear-gradient(135deg, #4a148c, #6a1b9a); }

.stat-card-clickable { cursor: pointer; }
.stat-card-clickable:hover { filter: brightness(1.1); }
.stat-label-hint { font-size: 10px; opacity: 0.6; }

/* 对比按钮 */
.comparison-btn {
  :deep(.el-checkbox-button__inner) {
    border: 1px solid #2a4a7f;
    background: transparent;
    color: #7a8bb5;
    font-size: 12px;
    padding: 5px 12px;
    border-radius: 4px;
    transition: all 0.25s;
    &:hover {
      border-color: #00d4ff;
      color: #00d4ff;
      box-shadow: 0 0 12px rgba(0, 212, 255, 0.25);
    }
  }
  &.comparison-active :deep(.el-checkbox-button__inner) {
    border-color: #00d4ff;
    background: linear-gradient(135deg, rgba(0, 212, 255, 0.15), rgba(0, 212, 255, 0.05));
    color: #00d4ff;
    box-shadow: 0 0 16px rgba(0, 212, 255, 0.3);
  }
}

.chart-row { margin-bottom: 0; }
.chart-card {
  border-radius: 8px; background: #0d1b33; border: 1px solid #1e3150;
  :deep(.el-card__header) { padding: 12px 16px; border-bottom: 1px solid #1e3150; }
  :deep(.el-card__body) { padding: 12px 8px; }
  .card-title { display: flex; align-items: center; gap: 8px; font-weight: 600; color: #c8d6e5; }
}
.chart-box { width: 100%; height: 340px; }

.quota-card {
  background: linear-gradient(135deg, #0d1b33 0%, #131e3d 100%);
  border: 1px solid #1e3150; border-radius: 8px; padding: 14px;
  transition: all .2s;
  &:hover { border-color: #2a4a7f; box-shadow: 0 4px 15px rgba(0,0,0,.3); }
  &.quota-low { border-color: #ff1744; background: linear-gradient(135deg, #1a0a10 0%, #1f1118 100%); }
  .quota-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .quota-tenant { font-weight: 600; color: #c8d6e5; font-size: 13px; }
  .quota-endpoint { font-size: 11px; color: #7a8bb5; margin-bottom: 10px; }
  .quota-progress { margin-bottom: 8px; }
  .quota-footer { display: flex; justify-content: space-between; font-size: 11px; color: #7a8bb5; }
  .quota-remaining strong { font-size: 16px; color: #00e676; }
  .text-danger strong { color: #ff1744; }
}
</style>
