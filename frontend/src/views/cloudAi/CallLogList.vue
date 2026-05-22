<template>
  <div class="app-container">
    <el-card shadow="never">
      <el-form :model="queryParams" inline>
        <el-form-item label="租户">
          <el-select v-model="queryParams.tenant_id" filterable clearable placeholder="输入租户名称选择" style="width: 240px">
            <el-option v-for="item in tenantOptions" :key="tenantValue(item)" :label="tenantOptionLabel(item)" :value="tenantValue(item)" />
          </el-select>
        </el-form-item>
        <el-form-item label="功能编码">
          <el-input v-model="queryParams.function_code" placeholder="请输入" clearable />
        </el-form-item>
        <el-form-item label="调用状态">
          <el-select v-model="queryParams.call_status" placeholder="全部" clearable style="width: 140px">
            <el-option label="成功" value="success" />
            <el-option label="失败" value="failed" />
            <el-option label="拦截" value="blocked" />
            <el-option label="超时" value="timeout" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="mt-3">
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="request_id" label="请求ID" min-width="210" />
        <el-table-column label="租户" min-width="170">
          <template #default="{ row }">{{ tenantName(row.tenant_id) }}</template>
        </el-table-column>
        <el-table-column prop="function_code" label="功能" width="130" />
        <el-table-column prop="call_status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusType(row.call_status)">{{ statusLabel(row.call_status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration_ms" label="耗时(ms)" width="100" />
        <el-table-column prop="error_code" label="错误码" min-width="140" />
        <el-table-column prop="client_ip" label="客户端IP" width="130" />
        <el-table-column prop="request_time" label="调用时间" width="170" />
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="handleDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="queryParams.page_no"
        v-model:page-size="queryParams.page_size"
        :total="total"
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="fetchData"
        @size-change="fetchData(1)"
      />
    </el-card>

    <el-dialog v-model="detailVisible" title="调用日志详情" width="720px">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="请求ID" :span="2">{{ detail.request_id }}</el-descriptions-item>
        <el-descriptions-item label="租户">{{ tenantName(detail.tenant_id) }}</el-descriptions-item>
        <el-descriptions-item label="功能编码">{{ detail.function_code }}</el-descriptions-item>
        <el-descriptions-item label="调用状态">
          <el-tag :type="statusType(detail.call_status)">{{ statusLabel(detail.call_status) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="耗时(ms)">{{ detail.duration_ms }}</el-descriptions-item>
        <el-descriptions-item label="错误码" v-if="detail.error_code">{{ detail.error_code }}</el-descriptions-item>
        <el-descriptions-item label="错误信息" v-if="detail.error_message" :span="2">{{ detail.error_message }}</el-descriptions-item>
        <el-descriptions-item label="客户端IP">{{ detail.client_ip }}</el-descriptions-item>
        <el-descriptions-item label="User-Agent" :span="2">{{ detail.user_agent }}</el-descriptions-item>
        <el-descriptions-item label="调用时间" :span="2">{{ detail.request_time }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import CallLogAPI from "@/api/cloudAi/callLog";
import TenantAPI from "@/api/module_system/tenant";

const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);
const detailVisible = ref(false);
const detail = ref<any>({});

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  tenant_id: undefined as string | undefined,
  function_code: "",
  call_status: "",
});

function tenantValue(item: any) {
  return String(item.tenant_id ?? "");
}

function tenantOptionLabel(item: any) {
  return item.name || tenantValue(item);
}

function tenantName(tenantId: string) {
  const item = tenantOptions.value.find((tenant) => tenantValue(tenant) === String(tenantId));
  return item?.name || "";
}

function statusType(status: string): "success" | "danger" | "warning" | "info" | undefined {
  const map: Record<string, "success" | "danger" | "warning" | "info"> = {
    success: "success",
    failed: "danger",
    blocked: "warning",
    timeout: "info",
  };
  return map[status];
}

function statusLabel(status: string) {
  const map: Record<string, string> = { success: "成功", failed: "失败", blocked: "拦截", timeout: "超时" };
  return map[status] || status;
}

async function fetchTenantOptions() {
  const res = await TenantAPI.listTenantAvailable();
  tenantOptions.value = res.data?.data || [];
}

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const res = await CallLogAPI.list(queryParams);
    tableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

function handleQuery() { fetchData(1); }

function handleReset() {
  queryParams.tenant_id = undefined;
  queryParams.function_code = "";
  queryParams.call_status = "";
  fetchData(1);
}

async function handleDetail(row: any) {
  try {
    const res = await CallLogAPI.get(row.request_id);
    detail.value = res.data?.data || row;
    detailVisible.value = true;
  } catch {
    detail.value = row;
    detailVisible.value = true;
  }
}

onMounted(async () => {
  await fetchTenantOptions();
  await fetchData();
});
</script>
