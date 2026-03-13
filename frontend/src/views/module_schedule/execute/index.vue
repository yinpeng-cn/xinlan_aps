<!-- 一键辅助排程（优化版） -->
<template>
  <div class="schedule-container">
    <!-- 页面头部 -->
    <div class="schedule-header">
      <h2 class="page-title">一键辅助排程</h2>
      <div class="header-actions">
        <el-button type="primary" :loading="executing" @click="executeSchedule">
          <el-icon><MagicStick /></el-icon> 执行排程
        </el-button>
      </div>
    </div>

    <!-- 排程参数配置卡片 -->
    <el-card class="param-card" shadow="hover" v-loading="loadingParams">
      <template #header>
        <div class="card-header">
          <div>
            <span class="card-title">📊 排程参数配置</span>
            <el-tag v-if="currentScenario" type="success" size="small" style="margin-left: 8px">
              当前方案: {{ currentScenario.name }}
            </el-tag>
            <el-tag v-else type="warning" size="small" style="margin-left: 8px">
              未选择方案，使用默认参数
            </el-tag>
          </div>
          <el-button type="primary" plain size="small" @click="$router.push('/schedule/compare')">
            去方案库选择
          </el-button>
        </div>
      </template>

      <el-row :gutter="24">
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">排程时间范围</div>
            <div class="date-range">
              <el-date-picker
                v-model="params.startDate"
                type="date"
                placeholder="开始日期"
                value-format="YYYY-MM-DD"
                size="small"
                style="width:45%"
              />
              <span class="date-sep">至</span>
              <el-date-picker
                v-model="params.endDate"
                type="date"
                placeholder="结束日期"
                value-format="YYYY-MM-DD"
                size="small"
                style="width:45%"
              />
            </div>
          </div>
        </el-col>
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">交期权重 (α) {{ params.dateWeight }}%</div>
            <el-slider v-model="params.dateWeight" :min="0" :max="100" :step="5" show-input size="small" disabled />
          </div>
        </el-col>
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">客户等级权重 (β) {{ params.customerWeight }}%</div>
            <el-slider v-model="params.customerWeight" :min="0" :max="100" :step="5" show-input size="small" disabled />
          </div>
        </el-col>
      </el-row>

      <el-row :gutter="24" class="mt-3">
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">订单金额权重 (γ) {{ params.amountWeight }}%</div>
            <el-slider v-model="params.amountWeight" :min="0" :max="100" :step="5" show-input size="small" disabled />
          </div>
        </el-col>
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">付款风险权重 (δ) {{ params.paymentWeight }}%</div>
            <el-slider v-model="params.paymentWeight" :min="0" :max="100" :step="5" show-input size="small" disabled />
          </div>
        </el-col>
        <el-col :span="8">
          <div class="param-item">
            <div class="param-label">物料齐套权重 (ε) {{ params.materialWeight }}%</div>
            <el-slider v-model="params.materialWeight" :min="0" :max="100" :step="5" show-input size="small" disabled />
          </div>
        </el-col>
      </el-row>

      <div class="checkbox-group mt-3">
        <el-checkbox v-model="params.enforceFixedMatch" size="small" disabled>强制执行产品-设备固定匹配</el-checkbox>
        <el-checkbox v-model="params.materialConstraint" size="small" disabled>启用物料约束校验</el-checkbox>
        <el-checkbox v-model="params.optimizeContinuity" size="small" disabled>优化染色-织造工序衔接</el-checkbox>
      </div>
    </el-card>

    <!-- 待排订单卡片 -->
    <el-card class="order-card" shadow="hover">
      <template #header>
        <div class="card-header">
          <span class="card-title">📦 待排订单选择</span>
          <div class="order-tools">
            <el-button type="primary" plain size="small" @click="searchOrders">刷新</el-button>
            <el-button size="small" @click="resetOrders">重置筛选</el-button>
          </div>
        </div>
      </template>

      <!-- 搜索栏 -->
      <div class="search-bar">
        <el-form :inline="true" :model="searchForm" size="small">
          <el-form-item label="订单号">
            <el-input v-model="searchForm.no" placeholder="请输入" clearable style="width:140px" />
          </el-form-item>
          <el-form-item label="客户">
            <el-input v-model="searchForm.customer" placeholder="请输入" clearable style="width:120px" />
          </el-form-item>
          <el-form-item label="产品">
            <el-input v-model="searchForm.product" placeholder="请输入" clearable style="width:120px" />
          </el-form-item>
          <el-form-item label="客户等级">
            <el-select v-model="searchForm.level" placeholder="全部" clearable style="width:90px">
              <el-option label="A" value="A" />
              <el-option label="B" value="B" />
              <el-option label="C" value="C" />
            </el-select>
          </el-form-item>
          <el-form-item label="物料状态">
            <el-select v-model="searchForm.materialReady" placeholder="全部" clearable style="width:100px">
              <el-option label="已齐套" :value="true" />
              <el-option label="未齐套" :value="false" />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="searchOrders">搜索</el-button>
            <el-button @click="resetOrders">重置</el-button>
          </el-form-item>
        </el-form>
      </div>

      <!-- 表格区域（固定高度，内部滚动） -->
      <div class="table-wrapper">
        <el-table
          :data="pagedOrders"
          @selection-change="handleSelectionChange"
          v-loading="loading"
          height="300"
          border
          size="small"
        >
          <el-table-column type="selection" width="45" />
          <el-table-column prop="no" label="订单号" min-width="110" show-overflow-tooltip />
          <el-table-column label="客户/等级" min-width="130">
            <template #default="{ row }">
              {{ row.customer }}
              <el-tag size="small" type="primary" style="margin-left:4px">{{ row.level }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="product" label="产品" min-width="110" show-overflow-tooltip />
          <el-table-column prop="qty" label="数量" align="right" width="70" />
          <el-table-column prop="deliveryDate" label="交期" width="100" />
          <el-table-column label="优先级得分" width="130">
            <template #default="{ row }">
              <div class="priority-bar" :title="'得分：'+row.priorityScore">
                <div class="priority-fill" :style="{ width: Math.min(row.priorityScore, 100) + '%' }"></div>
                <span class="priority-text">{{ row.priorityScore }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="物料" align="center" width="80">
            <template #default="{ row }">
              <el-tag :type="row.materialReady ? 'success' : 'danger'" size="small">
                {{ row.materialReady ? '已齐套' : '未齐套' }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <!-- 分页 -->
      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.limit"
          :page-sizes="[10, 20, 50]"
          :total="filteredOrders.length"
          layout="total, sizes, prev, pager, next, jumper"
          small
          @size-change="onSizeChange"
          @current-change="onPageChange"
        />
      </div>
    </el-card>

    <!-- 排程执行结果卡片 -->
    <el-card v-if="scheduleResult" class="result-card" shadow="hover">
      <template #header>
        <div class="card-header">
          <span class="card-title">✅ 排程执行结果</span>
          <el-tag type="success" size="small" effect="dark">最新</el-tag>
        </div>
      </template>
      <el-row :gutter="16">
        <el-col :span="6">
          <div class="result-item blue">
            <div class="result-icon"><el-icon><Document /></el-icon></div>
            <div class="result-content">
              <div class="result-num">{{ scheduleResult.scheduled }}</div>
              <div class="result-label">已排订单</div>
            </div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item yellow">
            <div class="result-icon"><el-icon><Warning /></el-icon></div>
            <div class="result-content">
              <div class="result-num">{{ scheduleResult.material_issues }}</div>
              <div class="result-label">物料异常</div>
            </div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item green">
            <div class="result-icon"><el-icon><Clock /></el-icon></div>
            <div class="result-content">
              <div class="result-num">{{ scheduleResult.on_time_rate }}%</div>
              <div class="result-label">交期达成率</div>
            </div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item purple">
            <div class="result-icon"><el-icon><DataLine /></el-icon></div>
            <div class="result-content">
              <div class="result-num">{{ scheduleResult.utilization }}%</div>
              <div class="result-label">预估利用率</div>
            </div>
          </div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onActivated } from "vue";
import { MagicStick, Document, Warning, Clock, DataLine } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { getPendingOrders, executeAutoSchedule, getScenarios } from "@/api/module_schedule";

defineOptions({ name: "ScheduleExecute", inheritAttrs: false });

// 状态定义
const pendingOrders = ref<any[]>([]);
const selectedOrders = ref<any[]>([]);
const executing = ref(false);
const loading = ref(false);
const scheduleResult = ref<any>(null);

// 排程参数（从当前方案加载，只读）
const params = ref({
  startDate: new Date().toISOString().slice(0, 10),
  endDate: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10),
  dateWeight: 30,
  customerWeight: 25,
  amountWeight: 15,
  paymentWeight: 10,
  materialWeight: 20,
  enforceFixedMatch: true,
  materialConstraint: true,
  optimizeContinuity: true,
});
const currentScenario = ref<any>(null);
const loadingParams = ref(false);

// 搜索条件
const searchForm = reactive({
  no: "",
  customer: "",
  product: "",
  level: "",
  materialReady: null as boolean | null,
});

// 分页
const pagination = reactive({
  page: 1,
  limit: 10,
});

// 计算过滤后的订单
const filteredOrders = computed(() => {
  return pendingOrders.value.filter((o) => {
    if (searchForm.no && !o.no?.includes(searchForm.no)) return false;
    if (searchForm.customer && !o.customer?.includes(searchForm.customer)) return false;
    if (searchForm.product && !o.product?.includes(searchForm.product)) return false;
    if (searchForm.level && o.level !== searchForm.level) return false;
    if (searchForm.materialReady !== null && o.materialReady !== searchForm.materialReady) return false;
    return true;
  });
});

// 分页后的订单
const pagedOrders = computed(() => {
  const start = (pagination.page - 1) * pagination.limit;
  const end = start + pagination.limit;
  return filteredOrders.value.slice(start, end);
});

// 加载当前方案参数
const loadCurrentScenario = async () => {
  loadingParams.value = true;
  try {
    const res = await getScenarios();
    if (res.data?.data) {
      const scenarios = res.data.data;
      currentScenario.value = scenarios.find((s: any) => s.is_current);
      if (currentScenario.value?.params) {
        // 从方案参数更新排程参数
        const p = currentScenario.value.params;
        params.value.dateWeight = p.date_weight ?? 30;
        params.value.customerWeight = p.customer_weight ?? 25;
        params.value.amountWeight = p.amount_weight ?? 15;
        params.value.materialWeight = p.material_weight ?? 10;
        params.value.schedule_days = p.schedule_days ?? 60;
      }
    }
  } catch (error) {
    console.error("加载方案参数失败:", error);
  } finally {
    loadingParams.value = false;
  }
};

// 加载待排订单
const fetchData = async () => {
  loading.value = true;
  try {
    const res = await getPendingOrders();
    if (res.data?.data) pendingOrders.value = res.data.data;
  } catch (error) {
    console.error("获取待排订单失败:", error);
  } finally {
    loading.value = false;
  }
};

// 选择变化
const handleSelectionChange = (selection: any[]) => {
  selectedOrders.value = selection;
};

// 执行排程
const executeSchedule = async () => {
  if (selectedOrders.value.length === 0) {
    ElMessage.warning("请选择要排程的订单");
    return;
  }
  executing.value = true;
  try {
    const orderIds = selectedOrders.value.map((o) => o.id);
    const res = await executeAutoSchedule(orderIds, params.value);
    if (res.data?.data) {
      scheduleResult.value = res.data.data;
      ElMessage.success("排程执行成功");
      // 将已排程的订单从待排列表中移除
      const scheduledIds = new Set(orderIds);
      pendingOrders.value = pendingOrders.value.filter((o) => !scheduledIds.has(o.id));
      selectedOrders.value = [];
      pagination.page = 1;
    }
  } catch (error) {
    console.error("排程执行失败:", error);
  } finally {
    executing.value = false;
  }
};

// 搜索
const searchOrders = () => {
  pagination.page = 1;
  // 实际项目中可调用接口搜索，这里利用前端过滤，如需后端搜索可调用API
};

// 重置搜索
const resetOrders = () => {
  searchForm.no = "";
  searchForm.customer = "";
  searchForm.product = "";
  searchForm.level = "";
  searchForm.materialReady = null;
  pagination.page = 1;
};

// 重置参数为默认值
const resetParams = () => {
  params.value = {
    startDate: new Date().toISOString().slice(0, 10),
    endDate: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10),
    dateWeight: 30,
    customerWeight: 25,
    amountWeight: 15,
    paymentWeight: 10,
    materialWeight: 20,
    enforceFixedMatch: true,
    materialConstraint: true,
    optimizeContinuity: true,
  };
};

// 分页事件
const onSizeChange = (size: number) => {
  pagination.limit = size;
  pagination.page = 1;
};
const onPageChange = (page: number) => {
  pagination.page = page;
};

onMounted(() => {
  loadCurrentScenario();
  fetchData();
});

// 页面激活时刷新（处理 keep-alive 缓存）
onActivated(() => {
  loadCurrentScenario();
  fetchData();
});
</script>

<style scoped lang="scss">
.schedule-container {
  height: 100vh;
  display: flex;
  flex-direction: column;
  padding: 16px;
  background-color: #f5f7fa;
  box-sizing: border-box;
  overflow: hidden;
}

.schedule-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  .page-title {
    font-size: 22px;
    font-weight: 600;
    color: #1f2d3d;
    margin: 0;
  }
}

.param-card,
.order-card,
.result-card {
  margin-bottom: 16px;
  border-radius: 8px;
  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    .card-title {
      font-size: 15px;
      font-weight: 600;
    }
  }
}

.param-card {
  .param-item {
    .param-label {
      font-size: 13px;
      color: #606266;
      margin-bottom: 6px;
    }
    .date-range {
      display: flex;
      align-items: center;
      gap: 4px;
      .date-sep {
        color: #909399;
        font-size: 13px;
      }
    }
  }
  .checkbox-group {
    display: flex;
    gap: 24px;
    flex-wrap: wrap;
    padding-top: 8px;
  }
}

.order-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  .el-card__body {
    flex: 1;
    display: flex;
    flex-direction: column;
    padding: 16px;
  }
  .search-bar {
    margin-bottom: 12px;
    background: #f8f9fb;
    padding: 8px 12px;
    border-radius: 6px;
  }
  .table-wrapper {
    flex: 1;
    overflow: hidden;
  }
  .pagination-wrap {
    margin-top: 12px;
    display: flex;
    justify-content: flex-end;
  }
}

.priority-bar {
  display: flex;
  align-items: center;
  width: 100%;
  height: 16px;
  background: #e4e7ed;
  border-radius: 8px;
  overflow: hidden;
  position: relative;
  .priority-fill {
    height: 100%;
    background: #409eff;
    border-radius: 8px;
  }
  .priority-text {
    position: absolute;
    right: 4px;
    font-size: 10px;
    color: #303133;
    line-height: 16px;
  }
}

.result-card {
  margin-top: 0;
  .el-row {
    display: flex;
    flex-wrap: wrap;
  }
  .el-col {
    flex: 1 1 180px;
    min-width: 140px;
  }
  .result-item {
    display: flex;
    align-items: center;
    padding: 12px 16px;
    border-radius: 8px;
    background: #f8f9fb;
    transition: all 0.2s;
    &:hover {
      transform: translateY(-2px);
      box-shadow: 0 6px 12px rgba(0,0,0,0.05);
    }
    .result-icon {
      font-size: 28px;
      margin-right: 12px;
      color: #909399;
    }
    .result-content {
      flex: 1;
    }
    .result-num {
      font-size: 26px;
      font-weight: 700;
      line-height: 1.2;
    }
    .result-label {
      font-size: 12px;
      color: #606266;
    }
    &.blue .result-icon,
    &.blue .result-num {
      color: #2d6db0;
    }
    &.yellow .result-icon,
    &.yellow .result-num {
      color: #b8821f;
    }
    &.green .result-icon,
    &.green .result-num {
      color: #2c7a4d;
    }
    &.purple .result-icon,
    &.purple .result-num {
      color: #7d5395;
    }
  }
}

.mt-3 {
  margin-top: 12px;
}
</style>