<template>
  <div class="call-stat-page">
    <!-- ======== 统计概览 ======== -->
    <el-row :gutter="16" class="stats-row">
      <el-col :xs="12" :sm="6" :md="6">
        <div class="stat-card stat-card-blue">
          <div class="stat-icon">
            <el-icon :size="26"><TrendCharts /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.total_calls.toLocaleString() }}</div>
            <div class="stat-label">总调用次数</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6" :md="6">
        <div class="stat-card stat-card-green">
          <div class="stat-icon">
            <el-icon :size="26"><CircleCheckFilled /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.success_rate }}%</div>
            <div class="stat-label">成功率</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6" :md="6">
        <div class="stat-card stat-card-orange">
          <div class="stat-icon">
            <el-icon :size="26"><WarningFilled /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.blocked_calls.toLocaleString() }}</div>
            <div class="stat-label">拦截次数</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6" :md="6">
        <div class="stat-card stat-card-red">
          <div class="stat-icon">
            <el-icon :size="26"><CloseBold /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.failed_calls.toLocaleString() }}</div>
            <div class="stat-label">失败次数</div>
          </div>
        </div>
      </el-col>
    </el-row>

    <!-- ======== 搜索与操作栏 ======== -->
    <el-card shadow="never" class="toolbar-card">
      <div class="toolbar-inner">
        <div class="toolbar-left">
          <el-form :model="queryParams" inline size="default">
            <el-form-item label="租户" class="!mb-0">
              <el-select
                v-model="queryParams.tenant_id"
                filterable
                clearable
                placeholder="选择租户"
                style="width: 200px"
              >
                <el-option
                  v-for="item in tenantOptions"
                  :key="tenantValue(item)"
                  :label="tenantOptionLabel(item)"
                  :value="tenantValue(item)"
                />
              </el-select>
            </el-form-item>
            <el-form-item class="!mb-0 !ml-3">
              <el-button type="primary" :icon="Search" @click="handleQuery">查询</el-button>
              <el-button :icon="Refresh" @click="handleReset">重置</el-button>
            </el-form-item>
          </el-form>
        </div>
        <div class="toolbar-right">
          <el-tag type="info" effect="plain" size="small">
            数据更新于 <strong>{{ lastSyncTime }}</strong>
          </el-tag>
        </div>
      </div>
    </el-card>

    <!-- ======== 双栏内容 ======== -->
    <el-row :gutter="16" class="content-row">
      <!-- 左栏：日统计详情 -->
      <el-col :xs="24" :lg="14">
        <el-card shadow="never" class="data-card">
          <template #header>
            <div class="card-header">
              <div class="card-title">
                <el-icon :size="18"><Calendar /></el-icon>
                <span>日统计详情</span>
              </div>
              <el-tag size="small" type="info" effect="plain">
                共 <strong>{{ dailyTotal }}</strong> 条记录
              </el-tag>
            </div>
          </template>
          <el-table
            v-loading="dailyLoading"
            :data="dailyData"
            stripe
            highlight-current-row
            style="width: 100%"
            :header-cell-style="{ background: '#f8faff', color: '#303133', fontWeight: 600 }"
            size="small"
          >
            <el-table-column prop="stat_date" label="日期" width="100" align="center" />
            <el-table-column label="租户" min-width="150">
              <template #default="{ row }">
                <div class="cell-tenant">
                  <el-icon :size="14"><UserFilled /></el-icon>
                  <span>{{ tenantName(row.tenant_id) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="function_code" label="功能" min-width="130" show-overflow-tooltip>
              <template #default="{ row }">
                <el-tag size="small" effect="plain" color="#e6f7ff">{{ row.function_code }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="调用情况" min-width="200">
              <template #default="{ row }">
                <div class="call-stats-bar">
                  <div class="call-stat-item">
                    <span class="cs-label">总</span>
                    <span class="cs-value">{{ row.total_count }}</span>
                  </div>
                  <div class="call-stat-item cs-success">
                    <span class="cs-label">成</span>
                    <span class="cs-value">{{ row.success_count }}</span>
                  </div>
                  <div class="call-stat-item cs-failed">
                    <span class="cs-label">败</span>
                    <span class="cs-value">{{ row.failed_count }}</span>
                  </div>
                  <div class="call-stat-item cs-blocked">
                    <span class="cs-label">拦</span>
                    <span class="cs-value">{{ row.blocked_count }}</span>
                  </div>
                  <div class="call-stat-item cs-timeout">
                    <span class="cs-label">超</span>
                    <span class="cs-value">{{ row.timeout_count }}</span>
                  </div>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="成功率" width="90" align="center">
              <template #default="{ row }">
                <span :class="rateClass(row)">{{ calcRate(row) }}%</span>
              </template>
            </el-table-column>
            <el-table-column label="耗时" width="80" align="center">
              <template #default="{ row }">
                <span v-if="row.avg_duration_ms != null" class="cell-duration">{{ row.avg_duration_ms }}ms</span>
                <span v-else class="text-muted">-</span>
              </template>
            </el-table-column>
          </el-table>
          <div class="pagination-bar">
            <el-pagination
              v-model:current-page="queryParams.page_no"
              v-model:page-size="queryParams.page_size"
              :total="dailyTotal"
              :page-sizes="[10, 20, 50, 100]"
              layout="total, sizes, prev, pager, next, jumper"
              background
              small
              @current-change="fetchDaily"
              @size-change="fetchDaily(1)"
            />
          </div>
        </el-card>
      </el-col>

      <!-- 右栏：租户汇总 -->
      <el-col :xs="24" :lg="10">
        <el-card shadow="never" class="data-card">
          <template #header>
            <div class="card-header">
              <div class="card-title">
                <el-icon :size="18"><DataAnalysis /></el-icon>
                <span>租户汇总</span>
              </div>
            </div>
          </template>
          <el-table
            v-loading="summaryLoading"
            :data="filteredSummary"
            stripe
            highlight-current-row
            style="width: 100%"
            :header-cell-style="{ background: '#f8faff', color: '#303133', fontWeight: 600 }"
            size="small"
          >
            <el-table-column label="租户" min-width="140">
              <template #default="{ row }">
                <div class="cell-tenant">
                  <el-icon :size="14"><UserFilled /></el-icon>
                  <span>{{ tenantName(row.tenant_id) }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="total_calls" label="总调用" width="80" align="center" />
            <el-table-column label="成功" width="80" align="center">
              <template #default="{ row }">
                <span class="cell-success">{{ row.success_calls }}</span>
              </template>
            </el-table-column>
            <el-table-column label="失败" width="70" align="center">
              <template #default="{ row }">
                <span class="cell-failed">{{ row.failed_calls }}</span>
              </template>
            </el-table-column>
            <el-table-column label="拦截" width="70" align="center">
              <template #default="{ row }">
                <span class="cell-blocked">{{ row.blocked_calls }}</span>
              </template>
            </el-table-column>
          </el-table>
          <div v-if="summaryData.length === 0" class="empty-hint">
            <el-empty description="暂无汇总数据" :image-size="80" />
          </div>
        </el-card>

        <!-- 成功/失败占比迷你卡片 -->
        <el-card v-if="filteredSummary.length > 0" shadow="never" class="data-card !mt-4">
          <template #header>
            <div class="card-header">
              <div class="card-title">
                <el-icon :size="18"><PieChart /></el-icon>
                <span>成功率分布</span>
              </div>
            </div>
          </template>
          <div class="rate-distribution">
            <div
              v-for="(item, idx) in topTenants" :key="item.tenant_id || idx"
              class="rate-row"
            >
              <div class="rate-tenant">
                <span>{{ tenantName(item.tenant_id) }}</span>
              </div>
              <div class="rate-bar-wrap">
                <el-tooltip :content="`成功 ${item.success_calls} / 总 ${item.total_calls}`">
                  <div class="rate-bar">
                    <div
                      class="rate-bar-fill"
                      :style="{ width: item.rate + '%' }"
                      :class="item.rate >= 90 ? 'fill-green' : item.rate >= 70 ? 'fill-yellow' : 'fill-red'"
                    />
                  </div>
                </el-tooltip>
              </div>
              <div class="rate-value" :class="item.rate >= 90 ? 'text-green' : item.rate >= 70 ? 'text-yellow' : 'text-red'">
                {{ item.rate }}%
              </div>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, computed } from "vue";
import {
  Search,
  Refresh,
  TrendCharts,
  CircleCheckFilled,
  WarningFilled,
  CloseBold,
  Calendar,
  DataAnalysis,
  PieChart,
} from "@element-plus/icons-vue";
import CallLogAPI from "@/api/cloudAi/callLog";
import TenantAPI from "@/api/module_system/tenant";

defineOptions({ name: "CallStatDashboard" });

// ========== 状态 ==========
const dailyLoading = ref(false);
const summaryLoading = ref(false);
const dailyData = ref<any[]>([]);
const dailyTotal = ref(0);
const summaryData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);

const lastSyncTime = ref(new Date().toLocaleString("zh-CN"));

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  tenant_id: undefined as string | undefined,
});

// ========== 计算属性 ==========
const filteredSummary = computed(() => {
  const tid = queryParams.tenant_id;
  if (!tid) return summaryData.value;
  return summaryData.value.filter((item: any) => String(item.tenant_id) === String(tid));
});

const stats = computed(() => {
  const items = filteredSummary.value;
  const totalCalls = items.reduce((s: number, i: any) => s + (i.total_calls || 0), 0);
  const totalSuccess = items.reduce((s: number, i: any) => s + (i.success_calls || 0), 0);
  const blockedCalls = items.reduce((s: number, i: any) => s + (i.blocked_calls || 0), 0);
  const failedCalls = items.reduce((s: number, i: any) => s + (i.failed_calls || 0), 0);
  const successRate = totalCalls > 0 ? Math.round((totalSuccess / totalCalls) * 100) : 0;
  return {
    total_calls: totalCalls,
    success_rate: successRate,
    blocked_calls: blockedCalls,
    failed_calls: failedCalls,
    tenant_count: items.length,
  };
});

const topTenants = computed(() => {
  return filteredSummary.value
    .map((item: any) => {
      const total = item.total_calls || 0;
      const success = item.success_calls || 0;
      const rate = total > 0 ? Math.round((success / total) * 100) : 0;
      return { ...item, rate };
    })
    .sort((a: any, b: any) => b.total_calls - a.total_calls)
    .slice(0, 10);
});

// ========== 工具函数 ==========
function tenantValue(item: any) {
  return String(item.tenant_id ?? "");
}
function tenantOptionLabel(item: any) {
  return item.name || tenantValue(item);
}
function tenantName(tenantId: string) {
  const item = tenantOptions.value.find((t) => tenantValue(t) === String(tenantId));
  return item?.name || tenantId;
}
function calcRate(row: any) {
  const total = row.total_count || 0;
  const success = row.success_count || 0;
  return total > 0 ? Math.round((success / total) * 100) : 0;
}
function rateClass(row: any) {
  const rate = calcRate(row);
  if (rate >= 90) return "text-green";
  if (rate >= 70) return "text-yellow";
  return "text-red";
}

async function fetchTenantOptions() {
  const res = await TenantAPI.listTenantAvailable();
  tenantOptions.value = res.data?.data || [];
}

async function fetchDaily(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  dailyLoading.value = true;
  try {
    const params = { ...queryParams, tenant_id: queryParams.tenant_id || undefined };
    const res = await CallLogAPI.statDaily(params);
    dailyData.value = res.data?.data?.items || [];
    dailyTotal.value = res.data?.data?.total || 0;
  } finally {
    dailyLoading.value = false;
  }
}

async function fetchSummary() {
  summaryLoading.value = true;
  try {
    const res = await CallLogAPI.tenantSummary();
    summaryData.value = res.data?.data || [];
  } finally {
    summaryLoading.value = false;
  }
}

function handleQuery() {
  fetchDaily(1);
  fetchSummary();
}
function handleReset() {
  queryParams.tenant_id = undefined;
  fetchDaily(1);
  fetchSummary();
}

onMounted(async () => {
  await fetchTenantOptions();
  await Promise.all([fetchDaily(), fetchSummary()]);
  lastSyncTime.value = new Date().toLocaleString("zh-CN");
});
</script>

<style lang="scss" scoped>
.call-stat-page {
  padding: 4px 0;
}

// ======== 统计卡片 ========
.stats-row {
  margin-bottom: 16px;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 18px 16px;
  border-radius: 10px;
  color: #fff;
  overflow: hidden;
  min-height: 82px;
  transition: transform 0.25s, box-shadow 0.25s;
  cursor: default;

  &:hover {
    transform: translateY(-3px);
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.18);
  }

  .stat-icon {
    opacity: 0.9;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.15);
  }

  .stat-body {
    flex: 1;
  }

  .stat-value {
    font-size: 26px;
    font-weight: 700;
    line-height: 1.2;
  }

  .stat-label {
    font-size: 12px;
    opacity: 0.78;
    margin-top: 2px;
  }
}

.stat-card-blue {
  background: linear-gradient(135deg, #0d47a1, #1976d2);
}
.stat-card-green {
  background: linear-gradient(135deg, #1b5e20, #388e3c);
}
.stat-card-orange {
  background: linear-gradient(135deg, #e65100, #ff8f00);
}
.stat-card-red {
  background: linear-gradient(135deg, #b71c1c, #e53935);
}
.stat-card-purple {
  background: linear-gradient(135deg, #4a148c, #7b1fa2);
}

// ======== 工具栏 ========
.toolbar-card {
  border-radius: 8px;
  margin-bottom: 16px;
  :deep(.el-card__body) {
    padding: 14px 20px;
  }
}

.toolbar-inner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

// ======== 数据卡片 ========
.content-row {
  margin-bottom: 0;
}

.data-card {
  border-radius: 8px;

  :deep(.el-card__body) {
    padding: 0;
  }

  :deep(.el-card__header) {
    padding: 12px 20px;
    border-bottom: 1px solid #ebeef5;
  }
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}

// ======== 单元格样式 ========
.cell-tenant {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  color: #303133;
}

.call-stats-bar {
  display: flex;
  gap: 6px;
  flex-wrap: nowrap;
}

.call-stat-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 36px;
  padding: 2px 6px;
  border-radius: 4px;
  background: #f5f7fa;

  .cs-label {
    font-size: 9px;
    color: #909399;
    line-height: 1;
  }

  .cs-value {
    font-size: 13px;
    font-weight: 600;
    color: #303133;
    margin-top: 1px;
  }

  &.cs-success .cs-value { color: #67c23a; }
  &.cs-failed .cs-value { color: #f56c6c; }
  &.cs-blocked .cs-value { color: #e6a23c; }
  &.cs-timeout .cs-value { color: #909399; }
}

.cell-duration {
  font-size: 12px;
  color: #606266;
}

.cell-success { color: #67c23a; font-weight: 600; }
.cell-failed { color: #f56c6c; font-weight: 600; }
.cell-blocked { color: #e6a23c; font-weight: 600; }

.text-green { color: #67c23a; font-weight: 600; }
.text-yellow { color: #e6a23c; font-weight: 600; }
.text-red { color: #f56c6c; font-weight: 600; }
.text-muted { color: #c0c4cc; }

.pagination-bar {
  display: flex;
  justify-content: flex-end;
  padding: 12px 20px;
  border-top: 1px solid #ebeef5;
}

.empty-hint {
  padding: 20px 0;
}

// ======== 成功率分布 ========
.rate-distribution {
  padding: 8px 16px 16px;
}

.rate-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;

  &:first-child { margin-top: 0; }
}

.rate-tenant {
  width: 100px;
  font-size: 12px;
  color: #606266;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex-shrink: 0;
}

.rate-bar-wrap {
  flex: 1;
}

.rate-bar {
  height: 8px;
  background: #f0f2f5;
  border-radius: 4px;
  overflow: hidden;
}

.rate-bar-fill {
  height: 100%;
  border-radius: 4px;
  transition: width 0.6s ease;

  &.fill-green { background: linear-gradient(90deg, #67c23a, #95de64); }
  &.fill-yellow { background: linear-gradient(90deg, #e6a23c, #f5d06a); }
  &.fill-red { background: linear-gradient(90deg, #f56c6c, #ff9a9e); }
}

.rate-value {
  width: 40px;
  text-align: right;
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}
</style>
