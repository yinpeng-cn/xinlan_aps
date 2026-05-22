<template>
  <div class="app-container">
    <el-card shadow="never">
      <el-form :model="queryParams" inline>
        <el-form-item label="租户">
          <el-select v-model="queryParams.tenant_id" filterable clearable placeholder="输入租户名称选择" style="width: 240px">
            <el-option v-for="item in tenantOptions" :key="tenantValue(item)" :label="tenantOptionLabel(item)" :value="tenantValue(item)" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-row :gutter="16" class="mt-3">
      <el-col :span="12">
        <el-card shadow="never">
          <template #header>日统计详情</template>
          <el-table :data="dailyData" v-loading="dailyLoading" stripe max-height="400">
            <el-table-column prop="stat_date" label="日期" width="110" />
            <el-table-column label="租户" min-width="170">
              <template #default="{ row }">{{ tenantName(row.tenant_id) }}</template>
            </el-table-column>
            <el-table-column prop="function_code" label="功能" width="120" />
            <el-table-column prop="total_count" label="总次数" width="80" />
            <el-table-column prop="success_count" label="成功" width="70" />
            <el-table-column prop="failed_count" label="失败" width="70" />
            <el-table-column prop="blocked_count" label="拦截" width="70" />
            <el-table-column prop="timeout_count" label="超时" width="70" />
          </el-table>
          <el-pagination
            v-model:current-page="queryParams.page_no"
            v-model:page-size="queryParams.page_size"
            :total="dailyTotal"
            small
            layout="total, prev, pager, next"
            @current-change="fetchDaily"
            @size-change="fetchDaily(1)"
          />
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="never">
          <template #header>租户汇总</template>
          <el-table :data="summaryData" v-loading="summaryLoading" stripe max-height="400">
            <el-table-column label="租户" min-width="170">
              <template #default="{ row }">{{ tenantName(row.tenant_id) }}</template>
            </el-table-column>
            <el-table-column prop="total_calls" label="总调用" width="90" />
            <el-table-column prop="success_calls" label="成功" width="80" />
            <el-table-column prop="failed_calls" label="失败" width="80" />
            <el-table-column prop="blocked_calls" label="拦截" width="80" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import CallLogAPI from "@/api/cloudAi/callLog";
import TenantAPI from "@/api/module_system/tenant";

const dailyLoading = ref(false);
const summaryLoading = ref(false);
const dailyData = ref<any[]>([]);
const dailyTotal = ref(0);
const summaryData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  tenant_id: undefined as string | undefined,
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

async function fetchTenantOptions() {
  const res = await TenantAPI.listTenantAvailable();
  tenantOptions.value = res.data?.data || [];
}

async function fetchDaily(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  dailyLoading.value = true;
  try {
    const res = await CallLogAPI.statDaily(queryParams);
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
  await fetchDaily();
  await fetchSummary();
});
</script>
