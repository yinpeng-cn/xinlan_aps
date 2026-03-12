<template>
  <div class="app-container">
    <!-- 页头 -->
    <div class="page-header">
      <div>
        <h2 class="page-title">安全库存预测</h2>
        <span class="page-desc">工艺使用统计与能效趋势分析</span>
      </div>
      <el-button type="primary" @click="refreshAll" :loading="refreshing">
        <el-icon><DataAnalysis /></el-icon> 刷新数据
      </el-button>
    </div>

    <!-- 模型监控 + 工艺使用统计 -->
    <el-row :gutter="16" class="section-row">
      <el-col :xs="24" :lg="8">
        <el-card shadow="hover">
          <template #header>
            <span class="section-label">能效概览</span>
          </template>
          <div class="model-info" v-loading="efficiencyLoading">
            <div class="model-item">
              <div class="model-item-header">
                <span>综合能效评分</span>
                <span class="text-green">{{ efficiencyData.avg_score ?? "-" }}</span>
              </div>
              <el-progress :percentage="Number(efficiencyData.avg_score) || 0" :stroke-width="6" color="#67c23a" :show-text="false" />
            </div>
            <el-divider />
            <div class="model-item">
              <div class="model-item-header">
                <span>Top工艺数量</span>
                <span class="text-blue">{{ efficiencyData.top_count ?? "-" }}</span>
              </div>
            </div>
            <el-divider />
            <div class="model-item">
              <div class="model-item-header">
                <span>数据范围</span>
                <span class="text-purple">{{ dateRange }}</span>
              </div>
            </div>
          </div>
        </el-card>
      </el-col>

      <el-col :xs="24" :lg="16">
        <el-card shadow="hover">
          <template #header>
            <div class="card-header">
              <span class="section-label">工艺使用统计</span>
              <el-date-picker
                v-model="usageDateRange"
                type="daterange"
                range-separator="至"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                value-format="YYYY-MM-DD"
                size="small"
                style="width: 260px"
                @change="fetchProcessUsage"
              />
            </div>
          </template>
          <el-table :data="usageList" border stripe v-loading="usageLoading">
            <el-table-column prop="process_code" label="工艺编号" width="140" />
            <el-table-column prop="process_name" label="工艺名称" min-width="150">
              <template #default="{ row }">{{ row.process_name || "-" }}</template>
            </el-table-column>
            <el-table-column prop="spec_height" label="毛高(mm)" width="100" />
            <el-table-column label="使用次数" width="100">
              <template #default="{ row }">{{ row.usage_count ?? row.count ?? "-" }}</template>
            </el-table-column>
            <el-table-column label="合格率" width="100">
              <template #default="{ row }">
                <span :class="(row.pass_rate || 0) >= 90 ? 'text-green' : 'text-blue'">
                  {{ row.pass_rate != null ? row.pass_rate + "%" : "-" }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="平均能效" width="100">
              <template #default="{ row }">{{ row.avg_efficiency ?? "-" }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <!-- 能效趋势 -->
    <el-card shadow="hover">
      <template #header>
        <div class="card-header">
          <span class="card-title">能效趋势分析</span>
          <div class="trend-controls">
            <el-select v-model="trendSpec" size="small" style="width: 110px" @change="fetchEnergyTrend">
              <el-option label="18mm" :value="18" />
              <el-option label="20mm" :value="20" />
              <el-option label="22mm" :value="22" />
              <el-option label="25mm" :value="25" />
            </el-select>
            <el-radio-group v-model="trendGranularity" size="small" @change="fetchEnergyTrend">
              <el-radio-button value="day">日</el-radio-button>
              <el-radio-button value="week">周</el-radio-button>
              <el-radio-button value="month">月</el-radio-button>
            </el-radio-group>
          </div>
        </div>
      </template>
      <div ref="trendChartRef" class="chart-container" style="height: 350px" v-loading="trendLoading"></div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from "vue";
import { ElMessage } from "element-plus";
import { DataAnalysis } from "@element-plus/icons-vue";
import * as echarts from "echarts";
import request from "@/utils/request";

const refreshing = ref(false);
const efficiencyLoading = ref(false);
const usageLoading = ref(false);
const trendLoading = ref(false);

const trendSpec = ref(18);
const trendGranularity = ref("month");

const efficiencyData = ref<Record<string, any>>({});
const usageList = ref<any[]>([]);

// 默认最近30天
const now = new Date();
const defaultEnd = now.toISOString().slice(0, 10);
const defaultStart = new Date(now.getTime() - 30 * 86400000).toISOString().slice(0, 10);
const usageDateRange = ref<[string, string]>([defaultStart, defaultEnd]);

const dateRange = ref(`${defaultStart} ~ ${defaultEnd}`);

const trendChartRef = ref<HTMLElement | null>(null);
let trendChart: echarts.ECharts | null = null;

// --- API ---

async function fetchEfficiency() {
  efficiencyLoading.value = true;
  try {
    const res = await request.get("/dashboard/efficiency", {
      params: { spec_height: trendSpec.value, date_range: "30d" },
    });
    if (res.data.code === 0) {
      efficiencyData.value = res.data.data || {};
    }
  } catch (error) {
    console.error("获取能效数据失败:", error);
  } finally {
    efficiencyLoading.value = false;
  }
}

async function fetchProcessUsage() {
  usageLoading.value = true;
  try {
    const [startDate, endDate] = usageDateRange.value || [defaultStart, defaultEnd];
    dateRange.value = `${startDate} ~ ${endDate}`;
    const res = await request.get("/statistics/process-usage", {
      params: { start_date: startDate, end_date: endDate, spec_height: trendSpec.value },
    });
    if (res.data.code === 0) {
      const data = res.data.data;
      usageList.value = data?.items || (Array.isArray(data) ? data : []);
    }
  } catch (error) {
    console.error("获取工艺使用统计失败:", error);
  } finally {
    usageLoading.value = false;
  }
}

async function fetchEnergyTrend() {
  trendLoading.value = true;
  try {
    const periodMap: Record<string, number> = { day: 30, week: 12, month: 12 };
    const res = await request.get("/statistics/energy-trend", {
      params: {
        spec_height: trendSpec.value,
        granularity: trendGranularity.value,
        period: periodMap[trendGranularity.value] || 12,
      },
    });
    if (res.data.code === 0) {
      updateTrendChart(res.data.data || {});
    }
  } catch (error) {
    console.error("获取能效趋势失败:", error);
  } finally {
    trendLoading.value = false;
  }
}

// --- 图表 ---

function updateTrendChart(data: any) {
  if (!trendChart) return;
  const labels = data.labels || [];
  const values = data.values || [];
  trendChart.setOption({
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

async function refreshAll() {
  refreshing.value = true;
  try {
    await Promise.all([fetchEfficiency(), fetchProcessUsage(), fetchEnergyTrend()]);
    ElMessage.success("数据已刷新");
  } finally {
    refreshing.value = false;
  }
}

function handleResize() {
  trendChart?.resize();
}

onMounted(async () => {
  if (trendChartRef.value) {
    trendChart = echarts.init(trendChartRef.value);
  }
  window.addEventListener("resize", handleResize);
  await Promise.all([fetchEfficiency(), fetchProcessUsage(), fetchEnergyTrend()]);
});

onUnmounted(() => {
  window.removeEventListener("resize", handleResize);
  trendChart?.dispose();
});
</script>

<style scoped>
.app-container {
  padding: 20px;
}

.page-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.page-title {
  font-size: 20px;
  font-weight: bold;
  color: #303133;
  margin: 0;
}

.page-desc {
  font-size: 14px;
  color: #909399;
}

.section-row {
  margin-bottom: 16px;
}

.section-label {
  font-size: 13px;
  font-weight: 600;
  color: #909399;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.model-info {
  padding: 0;
}

.model-item {
  margin-bottom: 4px;
}

.model-item-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 14px;
  color: #606266;
  margin-bottom: 8px;
}

.text-green {
  color: #67c23a;
  font-weight: 600;
}

.text-blue {
  color: #409eff;
  font-weight: 600;
}

.text-purple {
  color: #a855f7;
  font-weight: 600;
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

.trend-controls {
  display: flex;
  gap: 12px;
  align-items: center;
}

.chart-container {
  height: 300px;
}
</style>
