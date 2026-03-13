<!-- 方案对比（优化滚动） -->
<template>
  <div class="app-container">
    <!-- 顶部：方案卡片列表 -->
    <div class="section-header">
      <div class="section-title-wrap">
        <span class="section-title">排程方案库</span>
        <span class="section-sub">选择 2 个或以上方案进行对比</span>
      </div>
      <div class="section-actions">
        <el-button :icon="Refresh" @click="fetchScenarios">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="goToExecute">创建新方案</el-button>
        <el-button
          type="success"
          :icon="DataAnalysis"
          :disabled="selectedIds.length < 2"
          @click="compare"
        >
          开始对比 {{ selectedIds.length > 0 ? `(${selectedIds.length})` : '' }}
        </el-button>
      </div>
    </div>

    <!-- 当前方案提示 -->
    <el-alert
      v-if="currentScenario"
      :title="`当前使用方案：${currentScenario.name}`"
      type="success"
      :description="currentScenario.description || '无描述'"
      show-icon
      :closable="false"
      style="margin-bottom: 16px"
    />
    <el-alert
      v-else
      title="当前没有激活的方案，请选择一个方案进行采纳"
      type="warning"
      show-icon
      :closable="false"
      style="margin-bottom: 16px"
    />

    <!-- 方案卡片网格 -->
    <div v-loading="loadingScenarios" class="scenario-grid">
      <!-- 创建新方案占位卡 -->
      <div class="scenario-card new-scenario-card" @click="goToExecute">
        <el-icon class="new-icon"><Plus /></el-icon>
        <span>创建新排程方案</span>
      </div>

      <div
        v-for="item in scenarios"
        :key="item.id"
        class="scenario-card"
        :class="{
          'is-current': item.is_current,
          'is-selected': selectedIds.includes(item.id),
          'is-best': comparisonResult.length > 0 && bestId === item.id,
        }"
        @click="toggleSelect(item)"
      >
        <!-- 选中角标 -->
        <div v-if="selectedIds.includes(item.id)" class="select-badge">
          <el-icon><Check /></el-icon>
        </div>
        <!-- 当前方案标记 -->
        <el-tag v-if="item.is_current" type="success" size="small" class="current-tag">当前方案</el-tag>
        <!-- 推荐标记 -->
        <el-tag v-if="comparisonResult.length > 0 && bestId === item.id" type="warning" size="small" class="best-tag">推荐</el-tag>

        <div class="sc-name">{{ item.name }}</div>
        <div class="sc-time">{{ item.created_time }}</div>

        <!-- 关键指标 -->
        <div class="sc-metrics" v-if="getResult(item.id)">
          <div class="sc-metric-row">
            <span class="metric-name">交期达成率</span>
            <div class="metric-bar-wrap">
              <div class="metric-bar" :style="{ width: getResult(item.id).on_time_rate + '%', background: barColor(getResult(item.id).on_time_rate) }"></div>
            </div>
            <span class="metric-val">{{ getResult(item.id).on_time_rate }}%</span>
          </div>
          <div class="sc-metric-row">
            <span class="metric-name">设备利用率</span>
            <div class="metric-bar-wrap">
              <div class="metric-bar" :style="{ width: getResult(item.id).utilization + '%', background: barColor(getResult(item.id).utilization) }"></div>
            </div>
            <span class="metric-val">{{ getResult(item.id).utilization }}%</span>
          </div>
        </div>

        <!-- 未对比时的占位指标 -->
        <div class="sc-metrics" v-else>
          <div class="sc-placeholder">点击选择，加入对比</div>
        </div>

        <div class="sc-footer">
          <el-button size="small" link :icon="Edit" @click.stop="editScenario(item)">编辑</el-button>
          <el-button size="small" link @click.stop="adoptScenario(item)" :disabled="item.is_current">
            {{ item.is_current ? '已采纳' : '采纳' }}
          </el-button>
          <el-button size="small" link type="danger" @click.stop="handleDeleteScenario(item)" :disabled="item.is_current">删除</el-button>
        </div>
      </div>
    </div>

    <!-- 对比结果区 -->
    <el-card v-if="comparisonResult.length > 0" class="comparison-card">
      <template #header>
        <div class="card-header">
          <span>详细对比分析</span>
          <el-button size="small" link @click="comparisonResult.length = 0">关闭对比</el-button>
        </div>
      </template>

      <!-- 方案指标对比表 -->
      <el-table
        :data="comparisonTableData"
        border
        stripe
        style="width:100%"
      >
        <el-table-column prop="metric" label="指标" width="160" fixed />
        <el-table-column
          v-for="sc in comparisonResult"
          :key="sc.scenario_id"
          :label="sc.scenario_name"
          align="center"
        >
          <template #header>
            <div style="display:flex;flex-direction:column;align-items:center;gap:4px">
              <span>{{ sc.scenario_name }}</span>
              <el-tag v-if="sc.is_best" type="warning" size="small">推荐</el-tag>
              <el-tag v-if="sc.is_current" type="success" size="small">当前</el-tag>
            </div>
          </template>
          <template #default="{ row }">
            <span :class="getCellClass(row, sc)">{{ formatCell(row, sc) }}</span>
          </template>
        </el-table-column>
      </el-table>

      <!-- 采纳推荐方案 -->
      <div class="adopt-area" v-if="bestScenario">
        <el-alert
          :title="`推荐采纳「${bestScenario.scenario_name}」方案，综合指标最优`"
          type="success"
          :closable="false"
          show-icon
        />
        <el-button type="success" style="margin-top:12px" @click="adoptScenarioById(bestScenario)">
          采纳推荐方案
        </el-button>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch, onActivated } from "vue";
import { useRouter, useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { Refresh, Plus, DataAnalysis, Check, Edit } from "@element-plus/icons-vue";
import { getScenarios, compareScenarios, updateScenario, deleteScenario, executeAutoSchedule } from "@/api/module_schedule";

defineOptions({
  name: "ScheduleCompare",
  inheritAttrs: false,
});

const router = useRouter();
const route = useRoute();

const scenarios = ref<any[]>([]);
const loadingScenarios = ref(false);
const selectedIds = ref<number[]>([]);
const comparisonResult = ref<any[]>([]);

// 找到推荐方案
const bestId = computed(() => {
  const best = comparisonResult.value.find((r) => r.is_best);
  return best?.scenario_id ?? null;
});
const bestScenario = computed(() => comparisonResult.value.find((r) => r.is_best) ?? null);

// 当前方案
const currentScenario = computed(() => scenarios.value.find((s) => s.is_current) ?? null);

const fetchScenarios = async () => {
  loadingScenarios.value = true;
  try {
    const res = await getScenarios();
    if (res.data?.data) {
      scenarios.value = res.data.data;
    }
  } catch (error) {
    console.error("获取方案失败:", error);
  } finally {
    loadingScenarios.value = false;
  }
};

const toggleSelect = (item: any) => {
  const idx = selectedIds.value.indexOf(item.id);
  if (idx === -1) selectedIds.value.push(item.id);
  else selectedIds.value.splice(idx, 1);
};

const compare = async () => {
  try {
    const res = await compareScenarios(selectedIds.value);
    if (res.data?.data) {
      // 添加当前方案标记和推荐标记
      const currentScenario = scenarios.value.find(s => s.is_current);
      comparisonResult.value = res.data.data.map((item: any) => ({
        ...item,
        scenario_id: item.id,
        scenario_name: item.name,
        is_current: currentScenario?.id === item.id,
      }));
      
      // 计算推荐方案（综合得分最高）
      if (comparisonResult.value.length > 0) {
        const best = comparisonResult.value.reduce((best, current) => {
          const bestScore = (best.on_time_rate || 0) + (best.utilization || 0) - (best.avg_delay_days || 0) * 5;
          const currentScore = (current.on_time_rate || 0) + (current.utilization || 0) - (current.avg_delay_days || 0) * 5;
          return currentScore > bestScore ? current : best;
        });
        best.is_best = true;
      }
    }
  } catch (error) {
    console.error("对比失败:", error);
  }
};

// 获取某个方案的对比结果
const getResult = (id: number) => comparisonResult.value.find((r) => r.scenario_id === id);

// 对比表格数据行
const metricDefs = [
  { key: "completion_time", label: "完成时间", unit: "", better: "min" },
  { key: "on_time_rate", label: "交期达成率", unit: "%", better: "max" },
  { key: "utilization", label: "设备利用率", unit: "%", better: "max" },
  { key: "ontime_rate", label: "准时交付率", unit: "%", better: "max" },
  { key: "total_delay", label: "总延期", unit: "小时", better: "min" },
  { key: "delayed_orders", label: "延期订单数", unit: "个", better: "min" },
  { key: "violations", label: "违规操作数", unit: "次", better: "min" },
];

const comparisonTableData = computed(() =>
  metricDefs.map((m) => ({ ...m, metric: m.label }))
);

const formatCell = (row: any, sc: any) => {
  const val = sc[row.key];
  if (val === undefined || val === null) return '-';
  return val + (row.unit || '');
};

const getCellClass = (row: any, sc: any) => {
  if (!bestId.value || sc.scenario_id !== bestId.value) return '';
  return 'best-cell';
};

const barColor = (val: number) => {
  if (val >= 90) return '#67c23a';
  if (val >= 75) return '#e6a23c';
  return '#f56c6c';
};

const goToExecute = () => {
  // 跳转到创建方案页面
  router.push({ path: "/schedule/scenario" });
};

const editScenario = (item: any) => {
  router.push({ path: "/schedule/scenario", query: { id: item.id } });
};

const adoptScenario = async (item: any) => {
  try {
    await ElMessageBox.confirm(`确认采纳方案「${item.name}」为当前方案？`, "提示", { type: "warning" });
    const res = await updateScenario(item.id, { is_current: true });
    if (res.data?.data?.success) {
      ElMessage.success(`已采纳方案「${item.name}」为当前方案`);
      await fetchScenarios();
    } else {
      ElMessage.error(res.data?.data?.message || "采纳失败");
    }
  } catch { /* cancel */ }
};

const adoptScenarioById = async (sc: any) => {
  const item = scenarios.value.find((s) => s.id === sc.scenario_id);
  if (item) await adoptScenario(item);
};

const handleDeleteScenario = async (item: any) => {
  try {
    await ElMessageBox.confirm(`确认删除方案「${item.name}」？`, "提示", { type: "warning" });
    const res = await deleteScenario(item.id);
    if (res.data?.data?.success) {
      scenarios.value = scenarios.value.filter((s) => s.id !== item.id);
      selectedIds.value = selectedIds.value.filter((id) => id !== item.id);
      ElMessage.success("删除成功");
    } else {
      ElMessage.error(res.data?.data?.message || "删除失败");
    }
  } catch { /* cancel */ }
};

onMounted(() => { fetchScenarios(); });

// 页面激活时刷新（处理 keep-alive 缓存）
onActivated(() => { fetchScenarios(); });

// 监听路由变化，有刷新参数时重新加载
watch(() => route.query._t, (newVal) => {
  if (newVal) {
    fetchScenarios();
    // 清除刷新参数
    router.replace({ path: route.path, query: {} });
  }
});
</script>

<style scoped lang="scss">
/* 修改：让整个页面占满视口高度，内容过多时滚动，避免遮挡 */
.app-container {
  height: 100vh;               /* 占满整个视口高度 */
  overflow-y: auto;            /* 垂直滚动 */
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  box-sizing: border-box;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;             /* 窄屏时换行 */
  gap: 12px;
  .section-title-wrap {
    display: flex;
    align-items: baseline;
    gap: 10px;
    .section-title { font-size: 18px; font-weight: 600; color: #1d2129; }
    .section-sub { font-size: 12px; color: #909399; }
  }
  .section-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;           /* 按钮换行 */
  }
}

.scenario-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 16px;
  min-height: 180px;
}

.scenario-card {
  position: relative;
  background: #fff;
  border: 2px solid #e4e7ed;
  border-radius: 10px;
  padding: 16px;
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  flex-direction: column;
  gap: 10px;

  &:hover { border-color: #409eff; box-shadow: 0 4px 16px rgba(64,158,255,0.12); }
  &.is-selected { border-color: #409eff; background: #f0f6ff; }
  &.is-current { border-color: #67c23a; }
  &.is-best { border-color: #e6a23c; box-shadow: 0 0 0 3px rgba(230,162,60,0.15); }

  &.new-scenario-card {
    border-style: dashed;
    border-color: #c0c4cc;
    justify-content: center;
    align-items: center;
    color: #909399;
    font-size: 14px;
    gap: 8px;
    &:hover { color: #409eff; border-color: #409eff; }
    .new-icon { font-size: 28px; }
  }
}

.select-badge {
  position: absolute;
  top: -1px;
  right: -1px;
  width: 28px;
  height: 28px;
  background: #409eff;
  border-radius: 0 10px 0 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 14px;
}

.current-tag {
  position: absolute;
  top: 10px;
  left: 10px;
}
.best-tag {
  position: absolute;
  top: 10px;
  right: 10px;
}

.sc-name {
  font-size: 16px;
  font-weight: 600;
  color: #1d2129;
  margin-top: 18px;
}
.sc-time {
  font-size: 12px;
  color: #909399;
  margin-top: -6px;
}

.sc-metrics {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sc-metric-row {
  display: flex;
  align-items: center;
  gap: 8px;
  .metric-name {
    font-size: 12px;
    color: #606266;
    width: 72px;
    flex-shrink: 0;
  }
  .metric-bar-wrap {
    flex: 1;
    height: 6px;
    background: #f0f0f0;
    border-radius: 3px;
    overflow: hidden;
    .metric-bar {
      height: 100%;
      border-radius: 3px;
      transition: width 0.4s ease;
    }
  }
  .metric-val {
    font-size: 12px;
    font-weight: 600;
    color: #303133;
    width: 36px;
    text-align: right;
  }
}
.sc-placeholder {
  font-size: 12px;
  color: #c0c4cc;
  text-align: center;
  padding: 12px 0;
}

.sc-footer {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
  border-top: 1px solid #f0f0f0;
  padding-top: 8px;
}

.comparison-card {
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 15px;
    font-weight: 600;
  }
}

.best-cell {
  color: #409eff;
  font-weight: 700;
}

.adopt-area {
  margin-top: 20px;
  text-align: center;
}
</style>