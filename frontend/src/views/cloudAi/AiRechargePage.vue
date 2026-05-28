<template>
  <div class="recharge-page">
    <!-- ======== 统计概览 ======== -->
    <el-row :gutter="16" class="stats-row">
      <el-col :xs="12" :sm="6" :md="6">
        <div v-loading="loading" class="stat-card stat-card-pending">
          <div class="stat-icon">
            <el-icon :size="26"><Clock /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.pending_count }}</div>
            <div class="stat-label">待审核订单</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6" :md="6">
        <div v-loading="loading" class="stat-card stat-card-total">
          <div class="stat-icon">
            <el-icon :size="26"><Coin /></el-icon>
          </div>
          <div class="stat-body">
            <div class="stat-value">{{ stats.monthly_total.toLocaleString() }}</div>
            <div class="stat-label">本月充值总额度</div>
          </div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="12" :md="12">&nbsp;</el-col>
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
            <el-form-item label="状态" class="!mb-0 !ml-3">
              <el-select
                v-model="queryParams.status"
                clearable
                placeholder="全部状态"
                style="width: 130px"
              >
                <el-option label="待审核" value="pending" />
                <el-option label="已通过" value="approved" />
                <el-option label="已拒绝" value="rejected" />
              </el-select>
            </el-form-item>
            <el-form-item class="!mb-0 !ml-3">
              <el-button type="primary" :icon="Search" @click="handleQuery">查询</el-button>
              <el-button :icon="Refresh" @click="handleReset">重置</el-button>
            </el-form-item>
          </el-form>
        </div>
        <div class="toolbar-right">
          <el-button
            v-hasPerm="['cloud_ai:recharge:create']"
            type="primary"
            :icon="Plus"
            @click="handleAdd"
          >
            新增充值
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- ======== 订单表格 ======== -->
    <el-card shadow="never" class="table-card">
      <div class="table-header">
        <span class="table-title">充值订单列表</span>
        <div class="table-header-right">
          <el-tag v-if="stats.pending_count > 0" type="warning" effect="plain" size="small">
            待处理
            <strong>{{ stats.pending_count }}</strong>
            单
          </el-tag>
          <el-tag type="info" effect="plain" size="small" class="!ml-2">
            共
            <strong>{{ total }}</strong>
            条记录
          </el-tag>
        </div>
      </div>

      <el-table
        v-loading="loading"
        :data="tableData"
        stripe
        highlight-current-row
        style="width: 100%"
        :header-cell-style="{ background: '#f8faff', color: '#303133', fontWeight: 600 }"
      >
        <el-table-column type="expand" width="40">
          <template #default="{ row }">
            <div class="expand-detail">
              <el-descriptions :column="1" size="small" border>
                <el-descriptions-item label="订单备注">
                  {{ row.remark || "无" }}
                </el-descriptions-item>
              </el-descriptions>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="租户" min-width="150">
          <template #default="{ row }">
            <div class="cell-tenant">
              <el-icon :size="16"><UserFilled /></el-icon>
              <span>{{ tenantName(row.tenant_id) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="模型端点" min-width="180">
          <template #default="{ row }">
            <div class="cell-endpoint">
              <el-tag size="small" effect="plain" color="#e6f7ff">
                {{ endpointName(row.endpoint_id) }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="购买次数" width="120" align="center">
          <template #default="{ row }">
            <span class="cell-count">+{{ row.purchase_count?.toLocaleString() }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110" align="center">
          <template #default="{ row }">
            <div class="cell-status">
              <span class="status-dot" :class="'dot-' + row.status"></span>
              <el-tag
                :type="statusTagType(row.status)"
                effect="light"
                size="small"
                class="status-tag"
              >
                {{ statusLabel(row.status) }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="create_time" label="创建时间" width="175" align="center" />
        <el-table-column prop="approve_time" label="审核时间" width="175" align="center">
          <template #default="{ row }">
            <span v-if="row.approve_time">{{ row.approve_time }}</span>
            <span v-else class="text-muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="备注" width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.remark" class="cell-remark">{{ row.remark }}</span>
            <span v-else class="text-muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right" align="center">
          <template #default="{ row }">
            <div v-if="row.status === 'pending'" class="cell-actions">
              <el-button
                v-hasPerm="['cloud_ai:recharge:approve']"
                size="small"
                type="success"
                :icon="CircleCheck"
                plain
                @click="handleApprove(row)"
              >
                通过
              </el-button>
              <el-button
                v-hasPerm="['cloud_ai:recharge:approve']"
                size="small"
                type="danger"
                :icon="CloseBold"
                plain
                @click="handleReject(row)"
              >
                拒绝
              </el-button>
            </div>
            <el-tag v-else size="small" effect="plain" type="info" disable-transitions>
              已处理
            </el-tag>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-bar">
        <el-pagination
          v-model:current-page="queryParams.page_no"
          v-model:page-size="queryParams.page_size"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="fetchData"
          @size-change="fetchData(1)"
        />
      </div>
    </el-card>

    <!-- ======== 新增充值对话框 ======== -->
    <el-dialog
      v-model="dialogVisible"
      title=""
      width="640px"
      :close-on-click-modal="false"
      class="recharge-dialog"
    >
      <div class="dialog-header">
        <div class="dialog-header-icon">
          <el-icon :size="28"><WalletFilled /></el-icon>
        </div>
        <div class="dialog-header-text">
          <div class="dialog-title">新增充值订单</div>
          <div class="dialog-subtitle">为指定租户的模型端点购买调用次数</div>
        </div>
      </div>

      <el-divider class="!my-0" />

      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px" class="recharge-form">
        <el-form-item label="选择租户" prop="tenant_id">
          <el-select
            v-model="form.tenant_id"
            filterable
            placeholder="搜索并选择租户"
            style="width: 100%"
            @change="onTenantChange"
          >
            <el-option
              v-for="item in tenantOptions"
              :key="tenantValue(item)"
              :label="tenantOptionLabel(item)"
              :value="tenantValue(item)"
            >
              <div class="option-tenant">
                <el-icon :size="16"><UserFilled /></el-icon>
                <span>{{ tenantOptionLabel(item) }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>

        <el-form-item label="模型端点" prop="endpoint_id">
          <el-select
            v-model="form.endpoint_id"
            filterable
            placeholder="选择模型端点"
            style="width: 100%"
            @change="onEndpointChange"
          >
            <el-option
              v-for="item in endpointOptions"
              :key="item.endpoint_id"
              :label="endpointOptionLabel(item)"
              :value="item.endpoint_id"
            >
              <div class="option-endpoint">
                <el-tag size="small" effect="plain" color="#e6f7ff">
                  {{ item.endpoint_name }}
                </el-tag>
              </div>
            </el-option>
          </el-select>
        </el-form-item>

        <!-- 当前配额信息面板 -->
        <el-form-item v-if="selectedConfig" label="当前配额" class="quota-info-item">
          <div class="quota-info-panel">
            <div class="quota-info-row">
              <div class="quota-info-cell">
                <span class="qi-label">总配额</span>
                <span class="qi-value">
                  {{ (selectedConfig.total_limit || 0).toLocaleString() }}
                </span>
              </div>
              <div class="quota-info-cell">
                <span class="qi-label">已使用</span>
                <span class="qi-value qi-used">
                  {{ (selectedConfig.used_total || 0).toLocaleString() }}
                </span>
              </div>
              <div class="quota-info-cell">
                <span class="qi-label">剩余</span>
                <span
                  class="qi-value"
                  :class="selectedConfig.remaining <= 0 ? 'qi-danger' : 'qi-success'"
                >
                  {{ (selectedConfig.remaining || 0).toLocaleString() }}
                </span>
              </div>
            </div>
            <el-progress
              :percentage="selectedConfig.percent"
              :color="
                selectedConfig.percent > 80
                  ? '#f56c6c'
                  : selectedConfig.percent > 50
                    ? '#e6a23c'
                    : '#67c23a'
              "
              :stroke-width="8"
              :show-text="false"
              class="quota-progress-bar"
            />
          </div>
        </el-form-item>

        <el-divider content-position="center" class="form-divider">购买设置</el-divider>

        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="购买次数" prop="purchase_count" label-width="100px">
              <el-input-number
                v-model="form.purchase_count"
                :min="1"
                :step="1000"
                :precision="0"
                controls-position="right"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <div class="amount-preview">
              <span class="ap-label">充值后总次数</span>
              <span class="ap-value">
                {{
                  (selectedConfig
                    ? (selectedConfig.total_limit || 0) + form.purchase_count
                    : form.purchase_count
                  ).toLocaleString()
                }}
              </span>
            </div>
          </el-col>
        </el-row>

        <el-form-item label="备注说明">
          <el-input
            v-model="form.remark"
            type="textarea"
            :rows="2"
            placeholder="选填，备注充值原因或其他说明"
            maxlength="200"
            show-word-limit
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="dialog-footer">
          <el-button size="large" @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" size="large" :icon="Plus" @click="handleSave">
            提交充值订单
          </el-button>
        </div>
      </template>
    </el-dialog>

    <!-- ======== 审核通过确认对话框 ======== -->
    <el-dialog
      v-model="approveVisible"
      title="审核通过"
      width="480px"
      :close-on-click-modal="false"
      class="audit-dialog"
    >
      <div class="audit-content">
        <div class="audit-icon success">
          <el-icon :size="48"><CircleCheckFilled /></el-icon>
        </div>
        <div class="audit-info">
          <p class="audit-msg">确认审核通过该充值订单？</p>
          <div class="audit-details">
            <el-descriptions :column="2" size="small" border>
              <el-descriptions-item label="租户">
                {{ tenantName(auditTarget?.tenant_id) }}
              </el-descriptions-item>
              <el-descriptions-item label="端点">
                {{ endpointName(auditTarget?.endpoint_id) }}
              </el-descriptions-item>
              <el-descriptions-item label="增加次数">
                <span class="text-success">
                  +{{ auditTarget?.purchase_count?.toLocaleString() }}
                </span>
              </el-descriptions-item>
              <el-descriptions-item label="创建时间">
                {{ auditTarget?.create_time }}
              </el-descriptions-item>
            </el-descriptions>
          </div>
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <el-button size="large" @click="approveVisible = false">取消</el-button>
          <el-button type="success" size="large" :icon="CircleCheck" @click="confirmApprove">
            确认通过
          </el-button>
        </div>
      </template>
    </el-dialog>

    <!-- ======== 审核拒绝确认对话框 ======== -->
    <el-dialog
      v-model="rejectVisible"
      title="审核拒绝"
      width="480px"
      :close-on-click-modal="false"
      class="audit-dialog"
    >
      <div class="audit-content">
        <div class="audit-icon danger">
          <el-icon :size="48"><WarningFilled /></el-icon>
        </div>
        <div class="audit-info">
          <p class="audit-msg">确认拒绝该充值订单？</p>
          <p class="audit-hint">拒绝后，该订单将标记为"已拒绝"，租户的配额不会增加。</p>
          <div class="audit-details">
            <el-descriptions :column="2" size="small" border>
              <el-descriptions-item label="租户">
                {{ tenantName(auditTarget?.tenant_id) }}
              </el-descriptions-item>
              <el-descriptions-item label="端点">
                {{ endpointName(auditTarget?.endpoint_id) }}
              </el-descriptions-item>
              <el-descriptions-item label="购买次数">
                {{ auditTarget?.purchase_count?.toLocaleString() }}
              </el-descriptions-item>
              <el-descriptions-item label="创建时间">
                {{ auditTarget?.create_time }}
              </el-descriptions-item>
            </el-descriptions>
          </div>
          <div class="reject-reason">
            <el-input
              v-model="rejectRemark"
              type="textarea"
              :rows="2"
              placeholder="选填，填写拒绝原因"
              maxlength="200"
              show-word-limit
            />
          </div>
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <el-button size="large" @click="rejectVisible = false">取消</el-button>
          <el-button type="danger" size="large" :icon="CloseBold" @click="confirmReject">
            确认拒绝
          </el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, computed } from "vue";
import { ElMessage } from "element-plus";
import {
  Plus,
  Search,
  Refresh,
  Clock,
  CircleCheck,
  CloseBold,
  WalletFilled,
  UserFilled,
  Coin,
  WarningFilled,
} from "@element-plus/icons-vue";
import RechargeAPI from "@/api/cloudAi/recharge";
import EndpointAPI from "@/api/cloudAi/endpoint";
import TenantAPI from "@/api/module_system/tenant";
import DashboardAPI from "@/api/cloudAi/dashboard";

defineOptions({ name: "AiRechargePage" });

// ========== 状态 ==========
const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);
const endpointOptions = ref<any[]>([]);
const dialogVisible = ref(false);
const approveVisible = ref(false);
const rejectVisible = ref(false);
const formRef = ref();
const auditTarget = ref<any>(null);
const rejectRemark = ref("");

const stats = reactive({
  pending_count: 0,
  monthly_total: 0,
});

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  tenant_id: undefined as string | undefined,
  status: "",
});

const form = reactive({
  tenant_id: undefined as string | undefined,
  endpoint_id: undefined as number | undefined,
  purchase_count: 1000,
  remark: "",
});

const rules = {
  tenant_id: [{ required: true, message: "请选择租户", trigger: "change" }],
  endpoint_id: [{ required: true, message: "请选择模型端点", trigger: "change" }],
  purchase_count: [{ required: true, message: "请输入购买次数", trigger: "blur" }],
};

// ========== 当前选中配置 ==========
const selectedConfig = computed(() => {
  if (!form.tenant_id || !form.endpoint_id) return null;
  const key = `${form.tenant_id}-${form.endpoint_id}`;
  const cfg = configCache.value.get(key);
  if (cfg) {
    const total = cfg.total_limit || 0;
    const used = cfg.used_total || 0;
    const remaining = Math.max(0, total - used);
    const percent = total > 0 ? Math.round((used / total) * 100) : 0;
    return { ...cfg, remaining, percent };
  }
  return null;
});

const configCache = ref<Map<string, any>>(new Map());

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

function endpointOptionLabel(item: any) {
  return item.endpoint_name;
}

function endpointName(endpointId: number) {
  const item = endpointOptions.value.find((e) => e.endpoint_id === Number(endpointId));
  return item?.endpoint_name || `端点#${endpointId}`;
}

function statusTagType(status: string) {
  const map: Record<string, string> = {
    pending: "warning",
    approved: "success",
    rejected: "danger",
  };
  return map[status] || "info";
}

function statusLabel(status: string) {
  const map: Record<string, string> = { pending: "待审核", approved: "已通过", rejected: "已拒绝" };
  return map[status] || status;
}

// ========== 数据加载 ==========
async function loadStats() {
  try {
    // 简单概览：遍历所有数据获取统计
    const pendingRes = await RechargeAPI.list({ page_no: 1, page_size: 1, status: "pending" });
    stats.pending_count = pendingRes.data?.data?.total || 0;

    const today = new Date().toISOString().slice(0, 10);
    // 粗略统计 - 实际可增加后端接口优化
    const allRes = await RechargeAPI.list({ page_no: 1, page_size: 200 });
    const items = allRes.data?.data?.items || [];

    // 本月充值总次数
    const monthStart = today.slice(0, 7);
    const monthlyItems = items.filter(
      (i: any) => i.status === "approved" && i.create_time?.startsWith(monthStart)
    );
    stats.monthly_total = monthlyItems.reduce(
      (s: number, i: any) => s + (i.purchase_count || 0),
      0
    );
  } catch {
    /* ignore */
  }
}

async function fetchOptions() {
  const [tenantRes, endpointRes] = await Promise.all([
    TenantAPI.listTenantAvailable(),
    EndpointAPI.simpleList(),
  ]);
  tenantOptions.value = tenantRes.data?.data || [];
  endpointOptions.value = endpointRes.data?.data || [];
}

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const params = { ...queryParams, tenant_id: queryParams.tenant_id || undefined };
    const res = await RechargeAPI.list(params);
    tableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

// ========== 操作函数 ==========
function handleQuery() {
  fetchData(1);
}
function handleReset() {
  queryParams.tenant_id = undefined;
  queryParams.status = "";
  fetchData(1);
}

function handleAdd() {
  form.tenant_id = undefined;
  form.endpoint_id = undefined;
  form.purchase_count = 1000;
  form.remark = "";
  dialogVisible.value = true;
}

async function onTenantChange(val: string | undefined) {
  form.endpoint_id = undefined;
  if (val && form.endpoint_id) {
    await loadConfigCache(val, form.endpoint_id);
  }
}

async function onEndpointChange(val: number | undefined) {
  if (form.tenant_id && val) {
    await loadConfigCache(form.tenant_id, val);
  }
}

async function loadConfigCache(tenantId: string, endpointId: number) {
  const key = `${tenantId}-${endpointId}`;
  if (configCache.value.has(key)) return;
  try {
    // 尝试从租户配置API获取当前配额
    const res = await DashboardAPI.getRemaining(tenantId);
    const list = res.data?.data || [];
    const match = list.find((i: any) => String(i.endpoint_id) === String(endpointId));
    if (match) {
      configCache.value.set(key, match);
    }
  } catch {
    // 静默失败
  }
}

async function handleSave() {
  const valid = await formRef.value!.validate().catch(() => false);
  if (!valid) return;
  try {
    await RechargeAPI.create({
      tenant_id: form.tenant_id!,
      endpoint_id: form.endpoint_id!,
      purchase_count: form.purchase_count,
      remark: form.remark || undefined,
    });
    ElMessage.success("充值订单创建成功，已发送邮件通知");
    dialogVisible.value = false;
    fetchData();
    loadStats();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

function handleApprove(row: any) {
  auditTarget.value = row;
  rejectRemark.value = "";
  approveVisible.value = true;
}

async function confirmApprove() {
  try {
    await RechargeAPI.approve(auditTarget.value.order_id);
    ElMessage.success("审核通过，总次数已更新");
    approveVisible.value = false;
    auditTarget.value = null;
    fetchData();
    loadStats();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

function handleReject(row: any) {
  auditTarget.value = row;
  rejectRemark.value = "";
  rejectVisible.value = true;
}

async function confirmReject() {
  try {
    await RechargeAPI.reject(auditTarget.value.order_id);
    ElMessage.success("审核已拒绝");
    rejectVisible.value = false;
    auditTarget.value = null;
    fetchData();
    loadStats();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

onMounted(async () => {
  await fetchOptions();
  await Promise.all([fetchData(), loadStats()]);
});
</script>

<style lang="scss" scoped>
.recharge-page {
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
  transition:
    transform 0.25s,
    box-shadow 0.25s;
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

.stat-card-pending {
  background: linear-gradient(135deg, #e65100, #ff8f00);
}

.stat-card-total {
  background: linear-gradient(135deg, #0d47a1, #1976d2);
}

// ======== 工具栏卡片 ========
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

// ======== 表格卡片 ========
.table-card {
  border-radius: 8px;

  :deep(.el-card__body) {
    padding: 0;
  }
}

.table-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px 0;

  .table-title {
    font-size: 15px;
    font-weight: 600;
    color: #303133;
  }

  .table-header-right {
    display: flex;
    align-items: center;
  }
}

// 单元格样式
.cell-tenant {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  color: #303133;
}

.cell-endpoint {
  :deep(.el-tag) {
    font-weight: 500;
    border: none;
  }
}

.cell-count {
  font-weight: 700;
  color: #67c23a;
  font-size: 14px;
}

.cell-status {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
  animation: pulse-dot 2s infinite;

  &.dot-pending {
    background: #e6a23c;
  }
  &.dot-approved {
    background: #67c23a;
  }
  &.dot-rejected {
    background: #f56c6c;
  }
}

@keyframes pulse-dot {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.4;
  }
}

.status-tag {
  font-weight: 500;
  min-width: 54px;
  text-align: center;

  &.el-tag--warning {
    background: #fdf6ec;
    border-color: #faecd8;
    color: #e6a23c;
  }
}

.cell-remark {
  color: #606266;
  font-size: 12px;
}

.cell-actions {
  display: flex;
  gap: 6px;
  justify-content: center;
}

.text-muted {
  color: #c0c4cc;
}

.expand-detail {
  padding: 12px 20px;
  background: #fafbff;
}

.pagination-bar {
  display: flex;
  justify-content: flex-end;
  padding: 16px 20px;
  border-top: 1px solid #ebeef5;
}

// ======== 新增充值对话框 ========
.recharge-dialog {
  :deep(.el-dialog__header) {
    display: none;
  }

  :deep(.el-dialog__body) {
    padding: 0;
  }
}

.dialog-header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 24px 28px 16px;

  .dialog-header-icon {
    width: 52px;
    height: 52px;
    border-radius: 14px;
    background: linear-gradient(135deg, #4080ff, #2b6be8);
    color: #fff;
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 4px 14px rgba(64, 128, 255, 0.35);
  }

  .dialog-header-text {
    flex: 1;
  }

  .dialog-title {
    font-size: 18px;
    font-weight: 700;
    color: #1d2129;
  }

  .dialog-subtitle {
    font-size: 13px;
    color: #86909c;
    margin-top: 2px;
  }
}

.recharge-form {
  padding: 20px 28px 0;

  .form-divider {
    margin: 8px 0 16px;

    :deep(.el-divider__text) {
      font-size: 12px;
      color: #86909c;
      background: #fff;
      padding: 0 12px;
    }
  }
}

// 租户选项
.option-tenant {
  display: flex;
  align-items: center;
  gap: 6px;
}

.option-endpoint {
  padding: 2px 0;
}

// 配额信息面板
.quota-info-item {
  :deep(.el-form-item__content) {
    flex: 1;
  }
}

.quota-info-panel {
  width: 100%;
  background: linear-gradient(135deg, #f0f5ff, #e8f0fe);
  border: 1px solid #d6e4ff;
  border-radius: 10px;
  padding: 14px 16px;
}

.quota-info-row {
  display: flex;
  justify-content: space-around;
  margin-bottom: 10px;
}

.quota-info-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;

  .qi-label {
    font-size: 11px;
    color: #86909c;
  }

  .qi-value {
    font-size: 18px;
    font-weight: 700;
    color: #1d2129;

    &.qi-used {
      color: #e6a23c;
    }

    &.qi-success {
      color: #67c23a;
    }

    &.qi-danger {
      color: #f56c6c;
    }
  }
}

.quota-progress-bar {
  margin: 0 8px;
}

// 金额预览
.amount-preview {
  background: linear-gradient(135deg, #f6ffed, #e8f8e0);
  border: 1px solid #b7eb8f;
  border-radius: 8px;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  height: 56px;
  justify-content: center;
  margin-top: 2px;

  .ap-label {
    font-size: 11px;
    color: #86909c;
  }

  .ap-value {
    font-size: 20px;
    font-weight: 700;
    color: #52c41a;
  }
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 16px 28px 24px;
}

// ======== 审核对话框 ========
.audit-dialog {
  :deep(.el-dialog__header) {
    padding: 20px 24px 0;
    font-weight: 600;
  }

  :deep(.el-dialog__body) {
    padding: 16px 24px 0;
  }

  :deep(.el-dialog__footer) {
    padding: 0 24px 20px;
  }
}

.audit-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;

  .audit-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 72px;
    height: 72px;
    border-radius: 50%;

    &.success {
      background: rgba(103, 194, 58, 0.12);
      color: #67c23a;
    }

    &.danger {
      background: rgba(245, 108, 108, 0.12);
      color: #f56c6c;
    }
  }

  .audit-info {
    width: 100%;
    text-align: center;
  }

  .audit-msg {
    font-size: 15px;
    font-weight: 600;
    color: #1d2129;
    margin: 0 0 12px;
  }

  .audit-hint {
    font-size: 12px;
    color: #86909c;
    margin: -6px 0 12px;
  }

  .audit-details {
    text-align: left;

    :deep(.el-descriptions__title) {
      font-size: 13px;
    }

    :deep(td) {
      padding: 6px 10px !important;
    }
  }

  .reject-reason {
    margin-top: 12px;
  }
}

.text-success {
  color: #67c23a;
  font-weight: 700;
}

// 输入框选中等覆写部分样式
:deep(.el-input-number .el-input__wrapper) {
  padding: 1px 11px;
}
</style>
