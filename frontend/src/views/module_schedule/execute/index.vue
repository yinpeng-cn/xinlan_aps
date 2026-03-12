<!-- 一键辅助排程 -->
<template>
  <div class="app-container">
    <div class="page-header">
      <h2 class="page-title">一键辅助排程</h2>
    </div>

    <!-- 排程参数配置 -->
    <el-card class="mb-4">
      <template #header><span class="card-title">排程参数配置</span></template>

      <el-row :gutter="24" class="mb-4">
        <el-col :span="8">
          <div class="param-label">排程时间范围</div>
          <div class="date-range">
            <el-date-picker v-model="params.startDate" type="date" placeholder="开始日期" value-format="YYYY-MM-DD" style="width: 46%" />
            <span class="date-sep">-</span>
            <el-date-picker v-model="params.endDate" type="date" placeholder="结束日期" value-format="YYYY-MM-DD" style="width: 46%" />
          </div>
        </el-col>
        <el-col :span="8">
          <div class="param-label">交期权重 (α) {{ params.dateWeight }}%</div>
          <el-slider v-model="params.dateWeight" :min="0" :max="100" :step="5" show-input :show-input-controls="false" />
        </el-col>
        <el-col :span="8">
          <div class="param-label">客户等级权重 (β) {{ params.customerWeight }}%</div>
          <el-slider v-model="params.customerWeight" :min="0" :max="100" :step="5" show-input :show-input-controls="false" />
        </el-col>
      </el-row>

      <el-row :gutter="24" class="mb-4">
        <el-col :span="8">
          <div class="param-label">订单金额权重 (γ) {{ params.amountWeight }}%</div>
          <el-slider v-model="params.amountWeight" :min="0" :max="100" :step="5" show-input :show-input-controls="false" />
        </el-col>
        <el-col :span="8">
          <div class="param-label">付款风险权重 (δ) {{ params.paymentWeight }}%</div>
          <el-slider v-model="params.paymentWeight" :min="0" :max="100" :step="5" show-input :show-input-controls="false" />
        </el-col>
        <el-col :span="8">
          <div class="param-label">物料齐套权重 (ε) {{ params.materialWeight }}%</div>
          <el-slider v-model="params.materialWeight" :min="0" :max="100" :step="5" show-input :show-input-controls="false" />
        </el-col>
      </el-row>

      <!-- 优先级公式展示 -->
      <!-- <div class="formula-box">
        <div class="formula-title">优先级计算公式</div>
        <div class="formula-text">
          优先级得分 = {{ params.dateWeight }}%×交期紧迫度 + {{ params.customerWeight }}%×客户等级 +
          {{ params.amountWeight }}%×订单金额 + {{ params.paymentWeight }}%×付款风险 + {{ params.materialWeight }}%×物料齐套度
        </div>
      </div> -->

      <div class="checkbox-group">
        <el-checkbox v-model="params.enforceFixedMatch">强制执行产品-设备固定匹配</el-checkbox>
        <el-checkbox v-model="params.materialConstraint">启用物料约束校验</el-checkbox>
        <el-checkbox v-model="params.optimizeContinuity">优化染色-织造工序衔接</el-checkbox>
      </div>
    </el-card>

    <!-- 待排订单 -->
    <el-card class="mb-4">
      <template #header>
        <div class="card-header">
          <span class="card-title">待排订单选择</span>
          <el-button type="primary" :loading="executing" @click="executeSchedule">
            <el-icon><MagicStick /></el-icon>执行一键排程
          </el-button>
        </div>
      </template>

      <!-- 搜索区 -->
      <el-form :inline="true" :model="searchForm" class="search-form">
        <el-form-item label="订单号">
          <el-input v-model="searchForm.no" placeholder="请输入订单号" clearable style="width:150px" />
        </el-form-item>
        <el-form-item label="客户">
          <el-input v-model="searchForm.customer" placeholder="请输入客户" clearable style="width:130px" />
        </el-form-item>
        <el-form-item label="产品">
          <el-input v-model="searchForm.product" placeholder="请输入产品" clearable style="width:130px" />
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

      <el-table
        :data="pagedOrders"
        @selection-change="handleSelectionChange"
        v-loading="loading"
        height="360"
      >
        <el-table-column type="selection" width="55" />
        <el-table-column prop="no" label="订单号" min-width="110" />
        <el-table-column label="客户/等级" min-width="140">
          <template #default="{ row }">
            {{ row.customer }}
            <el-tag size="small" type="primary" style="margin-left: 4px">{{ row.level }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="product" label="产品" min-width="120" />
        <el-table-column prop="qty" label="数量" align="right" width="80" />
        <el-table-column prop="deliveryDate" label="交货日期" width="110" />
        <el-table-column label="优先级得分" width="160">
          <template #default="{ row }">
            <div class="priority-bar-wrap" @mouseenter="showPriority(row)" @mouseleave="hidePriority">
              <div class="priority-bar">
                <div class="priority-fill" :style="{ width: Math.min(row.priorityScore, 100) + '%' }"></div>
              </div>
              <span class="priority-num">{{ row.priorityScore }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="物料" align="center" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.materialReady" size="small" type="success">已齐套</el-tag>
            <el-tag v-else size="small" type="danger">未齐套</el-tag>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrap">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.limit"
          :page-sizes="[10, 20, 50]"
          :total="filteredOrders.length"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="onSizeChange"
          @current-change="onPageChange"
        />
      </div>
    </el-card>

    <!-- 执行结果 -->
    <el-card v-if="scheduleResult" class="result-card">
      <template #header><span class="card-title">排程执行结果</span></template>
      <el-row :gutter="16">
        <el-col :span="6">
          <div class="result-item blue">
            <div class="result-num">{{ scheduleResult.scheduled }}</div>
            <div class="result-label">已排订单</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item yellow">
            <div class="result-num">{{ scheduleResult.material_issues }}</div>
            <div class="result-label">物料异常</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item green">
            <div class="result-num">{{ scheduleResult.on_time_rate }}%</div>
            <div class="result-label">交期达成率</div>
          </div>
        </el-col>
        <el-col :span="6">
          <div class="result-item purple">
            <div class="result-num">{{ scheduleResult.utilization }}%</div>
            <div class="result-label">预估利用率</div>
          </div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import { MagicStick } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { getPendingOrders, executeAutoSchedule } from "@/api/module_schedule";

defineOptions({ name: "ScheduleExecute", inheritAttrs: false });

const pendingOrders = ref<any[]>([]);
const selectedOrders = ref<any[]>([]);
const executing = ref(false);
const loading = ref(false);
const scheduleResult = ref<any>(null);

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
  objective: "delivery",
  mode: "forward",
});

// 筛选后的订单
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

const handleSelectionChange = (selection: any[]) => {
  selectedOrders.value = selection;
};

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

const showPriority = (row: any) => { /* 可扩展 Tooltip */ };
const hidePriority = () => {};

// 搜索/重置
const searchOrders = () => {
  pagination.page = 1;
};

const resetOrders = () => {
  searchForm.no = "";
  searchForm.customer = "";
  searchForm.product = "";
  searchForm.level = "";
  searchForm.materialReady = null;
  pagination.page = 1;
};

// 分页事件
const onSizeChange = (size: number) => {
  pagination.limit = size;
  pagination.page = 1;
};

const onPageChange = (page: number) => {
  pagination.page = page;
};

onMounted(() => { fetchData(); });
</script>

<style scoped lang="scss">
.page-header {
  margin-bottom: 16px;
  .page-title { font-size: 22px; font-weight: bold; color: #303133; margin: 0; }
}
.mb-4 { margin-bottom: 16px; }
.card-title { font-size: 15px; font-weight: 600; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.param-label { font-size: 13px; color: #606266; font-weight: 500; margin-bottom: 8px; }
.date-range { display: flex; align-items: center; gap: 4px; .date-sep { color: #909399; } }

.search-form {
  margin-bottom: 16px;
  padding: 12px 16px;
  background: #f8f9fb;
  border-radius: 8px;
}

.pagination-wrap {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.formula-box {
  background: #ecf5ff; border: 1px solid #b3d8ff; border-radius: 6px;
  padding: 12px 16px; margin-bottom: 16px;
  .formula-title { font-size: 13px; font-weight: 600; color: #1d6fa4; margin-bottom: 6px; }
  .formula-text { font-size: 13px; color: #2c5f8a; font-family: monospace; }
}

.checkbox-group {
  display: flex; gap: 24px;
}

.priority-bar-wrap {
  display: flex; align-items: center; gap: 8px; cursor: pointer;
  .priority-bar {
    flex: 1; height: 8px; background: #e4e7ed; border-radius: 4px; overflow: hidden;
    .priority-fill { height: 100%; background: #409eff; border-radius: 4px; }
  }
  .priority-num { font-size: 12px; color: #606266; white-space: nowrap; }
}

.result-card {
  .result-item {
    text-align: center; padding: 20px; border-radius: 8px;
    .result-num { font-size: 28px; font-weight: bold; margin-bottom: 4px; }
    .result-label { font-size: 12px; color: #606266; }
    &.blue { background: #ecf5ff; .result-num { color: #409eff; } }
    &.yellow { background: #fdf6ec; .result-num { color: #e6a23c; } }
    &.green { background: #f0f9eb; .result-num { color: #67c23a; } }
    &.purple { background: #f3e8ff; .result-num { color: #9b59b6; } }
  }
}
</style>
