<!-- 排程仪表盘 -->
<template>
  <div class="app-container">
    <!-- 标题 + 快捷按钮 -->
    <div class="page-header">
      <div>
        <h2 class="page-title">首页</h2>
        <p class="page-subtitle">当前待排: {{ stats.pending }} | 冲突/违规: {{ stats.conflicts }}</p>
      </div>
      <div class="header-actions">
        <el-button type="primary" @click="goTo('/schedule/execute')">
          <el-icon><MagicStick /></el-icon>一键排程
        </el-button>
        <el-button @click="goTo('/schedule/compare')">
          <el-icon><Grid /></el-icon>方案对比
        </el-button>
      </div>
    </div>

    <!-- 统计卡片 -->
    <el-row :gutter="16" class="stats-row">
      <el-col :span="6">
        <el-card class="stat-card" shadow="hover">
          <div class="stat-icon pending"><el-icon><Document /></el-icon></div>
          <div class="stat-info">
            <div class="stat-value">{{ stats.pending }}</div>
            <div class="stat-label">待排订单</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card" shadow="hover">
          <div class="stat-icon utilization"><el-icon><TrendCharts /></el-icon></div>
          <div class="stat-info">
            <div class="stat-value">{{ stats.utilization }}%</div>
            <div class="stat-label">设备利用率</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card" shadow="hover">
          <div class="stat-icon conflict"><el-icon><Warning /></el-icon></div>
          <div class="stat-info">
            <div class="stat-value">{{ stats.conflicts }}</div>
            <div class="stat-label">冲突/违规</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card class="stat-card" shadow="hover">
          <div class="stat-icon material"><el-icon><Box /></el-icon></div>
          <div class="stat-info">
            <div class="stat-value">{{ stats.material_alerts }}</div>
            <div class="stat-label">缺料预警</div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="16" class="chart-row">
      <el-col :span="16">
        <el-card class="chart-card">
          <template #header>
            <span>设备负荷分布</span>
          </template>
          <div ref="equipmentChartRef" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card class="chart-card">
          <template #header>
            <div class="card-header">
              <span>实时预警</span>
              <el-button type="primary" link @click="goTo('/schedule/material')">查看全部</el-button>
            </div>
          </template>
          <div class="alert-list">
            <div
              v-for="alert in alerts"
              :key="alert.id"
              class="alert-item"
              :class="getAlertLevel(alert.type)"
              @click="handleAlertClick(alert)"
              style="cursor: pointer"
            >
              <el-icon><Warning /></el-icon>
              <div class="alert-content">
                <div class="alert-title">{{ alert.title }}</div>
                <div class="alert-desc">{{ alert.desc }}</div>
                <div class="alert-time">{{ alert.time }}</div>
              </div>
            </div>
            <div v-if="alerts.length === 0" class="empty-tip">暂无预警</div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onActivated } from "vue";
import { useRouter } from "vue-router";
import { Document, TrendCharts, Warning, Box, MagicStick, Grid } from "@element-plus/icons-vue";
import * as echarts from "echarts";
import { getDashboardStats, getEquipmentLoad, getDashboardAlerts } from "@/api/module_schedule";

defineOptions({ name: "ScheduleDashboard", inheritAttrs: false });

const router = useRouter();

const stats = ref({ pending: 0, utilization: 0, conflicts: 0, material_alerts: 0 });
const alerts = ref<any[]>([]);
const equipmentChartRef = ref<HTMLElement>();

const goTo = (path: string) => {
  router.push(path);
};

// 预警点击跳转
const handleAlertClick = (alert: any) => {
  const routeMap: Record<string, string> = {
    conflict: "/schedule/gantt",
    material: "/schedule/material",
    urgent: "/schedule/execute",
    fault: "/schedule/gantt",
  };
  const path = routeMap[alert.type] || "/schedule/gantt";
  router.push(path);
};

const fetchData = async () => {
  try {
    const statsRes = await getDashboardStats();
    if (statsRes.data?.data) stats.value = statsRes.data.data;

    const alertsRes = await getDashboardAlerts();
    if (alertsRes.data?.data) alerts.value = alertsRes.data.data;

    const loadRes = await getEquipmentLoad();
    if (loadRes.data?.data && equipmentChartRef.value) {
      initEquipmentChart(loadRes.data.data);
    }
  } catch (error) {
    console.error("获取仪表盘数据失败:", error);
  }
};

const getAlertLevel = (type: string) => {
  const map: Record<string, string> = { conflict: "high", urgent: "high", material: "medium", delay: "medium", fault: "high" };
  return map[type] || "low";
};

const initEquipmentChart = (data: any) => {
  const chart = echarts.init(equipmentChartRef.value!);
  chart.setOption({
    tooltip: { trigger: "axis", formatter: (p: any) => `${p[0].name}: ${p[0].value}%` },
    xAxis: { type: "category", data: data.map((item: any) => item.name) },
    yAxis: { type: "value", max: 100, axisLabel: { formatter: "{value}%" } },
    series: [{
      type: "bar",
      data: data.map((item: any) => item.load),
      itemStyle: {
        color: (params: any) => {
          if (params.value > 90) return "#f56c6c";
          if (params.value > 70) return "#e6a23c";
          return "#67c23a";
        },
      },
    }],
  });
  window.addEventListener("resize", () => chart.resize());
};

onMounted(() => { fetchData(); });
onActivated(() => { fetchData(); });
</script>

<style scoped lang="scss">
.page-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 16px;
  .page-title { font-size: 22px; font-weight: bold; color: #303133; margin: 0; }
  .page-subtitle { font-size: 13px; color: #909399; margin-top: 4px; }
  .header-actions { display: flex; gap: 10px; }
}

.stats-row { margin-bottom: 16px; }

.stat-card {
  :deep(.el-card__body) { display: flex; align-items: center; padding: 20px; }
  .stat-icon {
    width: 60px; height: 60px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center; margin-right: 16px;
    .el-icon { font-size: 28px; }
    &.pending { background: #ecf5ff; color: #409eff; }
    &.utilization { background: #f0f9eb; color: #67c23a; }
    &.conflict { background: #fdf6ec; color: #e6a23c; }
    &.material { background: #fef0f0; color: #f56c6c; }
  }
  .stat-info {
    .stat-value { font-size: 28px; font-weight: bold; color: #303133; }
    .stat-label { font-size: 14px; color: #909399; margin-top: 4px; }
  }
}

.chart-row {
  .chart-card {
    .card-header { display: flex; justify-content: space-between; align-items: center; }
    .chart-container { height: 300px; }
  }
}

.alert-list {
  max-height: 300px; overflow-y: auto;
  .alert-item {
    display: flex; align-items: flex-start; padding: 12px; border-radius: 4px;
    margin-bottom: 8px; border-left: 4px solid transparent;
    transition: opacity 0.2s;
    &:hover { opacity: 0.85; }
    &.high { background: #fef0f0; color: #f56c6c; border-left-color: #f56c6c; }
    &.medium { background: #fdf6ec; color: #e6a23c; border-left-color: #e6a23c; }
    &.low { background: #f4f4f5; color: #909399; border-left-color: #909399; }
    .el-icon { margin-right: 8px; margin-top: 2px; flex-shrink: 0; }
    .alert-content {
      flex: 1;
      .alert-title { font-size: 14px; margin-bottom: 2px; font-weight: 500; }
      .alert-desc { font-size: 12px; opacity: 0.85; margin-bottom: 2px; }
      .alert-time { font-size: 11px; opacity: 0.7; }
    }
  }
  .empty-tip { text-align: center; color: #c0c4cc; padding: 20px; }
}
</style>
