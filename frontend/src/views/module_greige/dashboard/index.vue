<template>
  <div class="app-container">
    <!-- 指标卡片 -->
    <el-row :gutter="16" class="metric-row">
      <el-col :xs="24" :sm="12" :lg="6">
        <el-card shadow="hover" class="metric-card">
          <div class="metric-header">
            <div class="metric-icon blue">
              <el-icon :size="24"><Box /></el-icon>
            </div>
            <el-tag v-if="overview.total_lines" type="success" size="small" effect="plain">
              {{ overview.running_lines }}/{{ overview.total_lines }}
            </el-tag>
          </div>
          <div class="metric-label">总产线数</div>
          <div class="metric-value">{{ overview.total_lines ?? "-" }} <span class="metric-unit">条</span></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="12" :lg="6">
        <el-card shadow="hover" class="metric-card">
          <div class="metric-header">
            <div class="metric-icon red">
              <el-icon :size="24"><WarningFilled /></el-icon>
            </div>
            <el-tag v-if="overview.alert_lines" type="danger" size="small" effect="plain">需关注</el-tag>
          </div>
          <div class="metric-label">异常产线</div>
          <div class="metric-value">{{ overview.alert_lines ?? "-" }} <span class="metric-unit">条</span></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="12" :lg="6">
        <el-card shadow="hover" class="metric-card">
          <div class="metric-header">
            <div class="metric-icon green">
              <el-icon :size="24"><Setting /></el-icon>
            </div>
            <el-tag type="success" size="small" effect="plain">运行中</el-tag>
          </div>
          <div class="metric-label">运行产线</div>
          <div class="metric-value">{{ overview.running_lines ?? "-" }} <span class="metric-unit">条</span></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="12" :lg="6">
        <el-card shadow="hover" class="metric-card">
          <div class="metric-header">
            <div class="metric-icon purple">
              <el-icon :size="24"><TrendCharts /></el-icon>
            </div>
            <el-tag type="warning" size="small" effect="plain">能效</el-tag>
          </div>
          <div class="metric-label">综合能效评分</div>
          <div class="metric-value">{{ efficiency.avg_score ?? "-" }}</div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :lg="16">
        <el-card shadow="hover">
          <template #header>
            <div class="card-header">
              <div>
                <span class="card-title">能效趋势分析</span>
                <div class="card-subtitle">各规格能效变化趋势</div>
              </div>
              <el-select v-model="selectedSpec" size="small" style="width: 120px" @change="fetchEnergyTrend">
                <el-option label="18mm" :value="18" />
                <el-option label="20mm" :value="20" />
                <el-option label="22mm" :value="22" />
                <el-option label="25mm" :value="25" />
              </el-select>
            </div>
          </template>
          <div ref="inventoryChartRef" class="chart-container"></div>
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <div>
              <span class="card-title">工艺使用分布</span>
              <div class="card-subtitle">各工艺使用占比</div>
            </div>
          </template>
          <div ref="specPieChartRef" class="chart-container" style="height: 250px"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- Top工艺列表 -->
    <el-card shadow="hover" class="alert-card">
      <template #header>
        <div class="alert-header">
          <div class="alert-title-group">
            <el-icon :size="20" color="#F56C6C" class="alert-icon"><Bell /></el-icon>
            <div>
              <span class="card-title">Top工艺列表</span>
              <div class="card-subtitle">能效评分排名靠前的工艺</div>
            </div>
          </div>
        </div>
      </template>
      <el-table :data="topProcessList" border stripe v-loading="topLoading">
        <el-table-column prop="process_code" label="工艺编号" width="140" />
        <el-table-column prop="process_name" label="工艺名称" min-width="150" />
        <el-table-column prop="spec_height" label="毛高规格(mm)" width="130" />
        <el-table-column label="烫光温度(℃)" width="130">
          <template #default="{ row }">{{ row.ironing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="刷毛温度(℃)" width="130">
          <template #default="{ row }">{{ row.brushing_temp ?? "-" }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === '启用' ? 'success' : row.status === '禁用' ? 'danger' : 'info'" size="small">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="是否标准" width="100">
          <template #default="{ row }">
            <el-tag :type="row.is_standard ? 'primary' : 'info'" size="small" effect="plain">
              {{ row.is_standard ? "标准" : "非标准" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" size="small" @click="viewRadar(row)">雷达图</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 雷达图弹窗 -->
    <el-dialog v-model="radarDialogVisible" title="工艺雷达图" width="600px">
      <div ref="radarChartRef" style="height: 400px"></div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, onUnmounted, nextTick } from "vue";
import { ElMessage } from "element-plus";
import { Box, WarningFilled, Setting, TrendCharts, Bell } from "@element-plus/icons-vue";
import * as echarts from "echarts";
import request from "@/utils/request";

const selectedSpec = ref(18);
const topLoading = ref(false);
const radarDialogVisible = ref(false);

const overview = reactive<Record<string, any>>({});
const efficiency = reactive<Record<string, any>>({});
const topProcessList = ref<any[]>([]);

const inventoryChartRef = ref<HTMLElement | null>(null);
const specPieChartRef = ref<HTMLElement | null>(null);
const radarChartRef = ref<HTMLElement | null>(null);
let inventoryChart: echarts.ECharts | null = null;
let specPieChart: echarts.ECharts | null = null;
let radarChart: echarts.ECharts | null = null;

// --- API 调用 ---

async function fetchOverview() {
  try {
    const res = await request.get("/monitor/overview");
    if (res.data.code === 0) {
      Object.assign(overview, res.data.data || {});
    }
  } catch (error) {
    console.error("获取产线概览失败:", error);
  }
}

async function fetchEfficiency() {
  try {
    const res = await request.get("/dashboard/efficiency", {
      params: { spec_height: selectedSpec.value, date_range: "30d" },
    });
    if (res.data.code === 0) {
      const data = res.data.data || {};
      Object.assign(efficiency, data);
      if (data.top_list) {
        topProcessList.value = data.top_list;
      }
    }
  } catch (error) {
    console.error("获取能效看板失败:", error);
  }
}

async function fetchEnergyTrend() {
  try {
    const res = await request.get("/statistics/energy-trend", {
      params: { spec_height: selectedSpec.value, granularity: "day", period: 30 },
    });
    if (res.data.code === 0) {
      updateInventoryChart(res.data.data || {});
    }
  } catch (error) {
    console.error("获取能效趋势失败:", error);
  }
}

async function fetchProcessUsage() {
  try {
    const now = new Date();
    const end = now.toISOString().slice(0, 10);
    const start = new Date(now.getTime() - 30 * 86400000).toISOString().slice(0, 10);
    const res = await request.get("/statistics/process-usage", {
      params: { start_date: start, end_date: end },
    });
    if (res.data.code === 0) {
      updatePieChart(res.data.data || {});
    }
  } catch (error) {
    console.error("获取工艺使用统计失败:", error);
  }
}

async function fetchTopProcesses() {
  topLoading.value = true;
  try {
    const res = await request.get("/process/list", {
      params: { page_no: 1, page_size: 10, status: "启用" },
    });
    if (res.data.code === 0) {
      topProcessList.value = res.data.data?.items || res.data.data || [];
    }
  } catch (error) {
    console.error("获取工艺列表失败:", error);
  } finally {
    topLoading.value = false;
  }
}

async function viewRadar(row: any) {
  radarDialogVisible.value = true;
  try {
    const res = await request.get(`/dashboard/radar/${row.process_code}`);
    if (res.data.code === 0) {
      await nextTick();
      renderRadarChart(res.data.data || {}, row.process_code);
    }
  } catch (error) {
    console.error("获取雷达图失败:", error);
    ElMessage.error("获取雷达图失败");
  }
}

// --- 图表渲染 ---

function updateInventoryChart(data: any) {
  if (!inventoryChart) return;
  const labels = data.labels || [];
  const values = data.values || [];
  inventoryChart.setOption({
    tooltip: { trigger: "axis" },
    grid: { left: "3%", right: "4%", bottom: "3%", containLabel: true },
    xAxis: { type: "category", data: labels },
    yAxis: { type: "value", name: "能效评分" },
    series: [
      {
        name: "能效评分",
        type: "line",
        smooth: true,
        data: values,
        itemStyle: { color: "#3b82f6" },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: "rgba(59, 130, 246, 0.3)" },
            { offset: 1, color: "rgba(59, 130, 246, 0.05)" },
          ]),
        },
      },
    ],
  });
}

function updatePieChart(data: any) {
  if (!specPieChart) return;
  const items = data.items || data || [];
  const pieData = Array.isArray(items)
    ? items.map((item: any) => ({ value: item.usage_count || item.count || 1, name: item.process_code || item.name }))
    : [];
  specPieChart.setOption({
    tooltip: { trigger: "item" },
    series: [
      {
        type: "pie",
        radius: ["40%", "70%"],
        data: pieData,
        label: { formatter: "{b}: {d}%" },
      },
    ],
  });
}

function renderRadarChart(data: any, processCode: string) {
  if (!radarChartRef.value) return;
  if (radarChart) radarChart.dispose();
  radarChart = echarts.init(radarChartRef.value);
  const indicators = data.indicators || [];
  const currentValues = data.current || [];
  const benchmarkValues = data.benchmark || [];
  radarChart.setOption({
    title: { text: `工艺 ${processCode} 雷达图`, left: "center" },
    tooltip: {},
    legend: { data: ["当前工艺", "行业基准"], bottom: 0 },
    radar: {
      indicator: indicators.map((i: any) => ({ name: i.name || i, max: i.max || 100 })),
    },
    series: [
      {
        type: "radar",
        data: [
          { value: currentValues, name: "当前工艺" },
          { value: benchmarkValues, name: "行业基准" },
        ],
      },
    ],
  });
}

function initCharts() {
  if (inventoryChartRef.value) {
    inventoryChart = echarts.init(inventoryChartRef.value);
  }
  if (specPieChartRef.value) {
    specPieChart = echarts.init(specPieChartRef.value);
  }
}

function handleResize() {
  inventoryChart?.resize();
  specPieChart?.resize();
  radarChart?.resize();
}

onMounted(async () => {
  initCharts();
  window.addEventListener("resize", handleResize);
  await Promise.all([fetchOverview(), fetchEfficiency(), fetchEnergyTrend(), fetchProcessUsage(), fetchTopProcesses()]);
});

onUnmounted(() => {
  window.removeEventListener("resize", handleResize);
  inventoryChart?.dispose();
  specPieChart?.dispose();
  radarChart?.dispose();
});
</script>

<style scoped>
.app-container {
  padding: 20px;
}

.metric-row {
  margin-bottom: 16px;
}

.metric-card {
  transition: transform 0.2s ease;
}

.metric-card:hover {
  transform: translateY(-2px);
}

.metric-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.metric-icon {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.metric-icon.blue {
  background-color: #ecf5ff;
  color: #409eff;
}

.metric-icon.red {
  background-color: #fef0f0;
  color: #f56c6c;
}

.metric-icon.green {
  background-color: #f0f9eb;
  color: #67c23a;
}

.metric-icon.purple {
  background-color: #f4ecff;
  color: #a855f7;
}

.metric-label {
  font-size: 14px;
  color: #909399;
}

.metric-value {
  font-size: 24px;
  font-weight: bold;
  color: #303133;
  margin-top: 4px;
}

.metric-unit {
  font-size: 14px;
  font-weight: normal;
  color: #909399;
}

.chart-row {
  margin-bottom: 16px;
}

.chart-container {
  height: 300px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  font-size: 16px;
  font-weight: bold;
  color: #303133;
}

.card-subtitle {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}

.alert-card {
  margin-bottom: 16px;
}

.alert-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.alert-title-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.alert-icon {
  animation: pulse 2s infinite;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.5;
  }
}
</style>
