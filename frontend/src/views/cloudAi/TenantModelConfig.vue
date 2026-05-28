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
        <el-form-item>
          <el-button type="primary" @click="handleQuery">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="mt-3">
      <div class="mb-2">
        <el-button type="primary" v-hasPerm="['cloud_ai:tenant_model:create']" @click="handleAdd">新增</el-button>
      </div>
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column type="index" label="序号" width="60">
          <template #default="scope">
            {{ (queryParams.page_no - 1) * queryParams.page_size + scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column label="租户" min-width="180">
          <template #default="{ row }">{{ tenantName(row.tenant_id) }}</template>
        </el-table-column>
        <el-table-column prop="function_code" label="功能编码" min-width="130" />
        <el-table-column label="模型端点" min-width="200">
          <template #default="{ row }">{{ endpointName(row.endpoint_id) }}</template>
        </el-table-column>
        <el-table-column prop="enabled" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'danger'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="total_limit" label="总次数" width="90" />
        <el-table-column prop="used_total" label="已用" width="90" />
        <el-table-column prop="daily_limit" label="日限制" width="90" />
        <el-table-column prop="monthly_limit" label="月限制" width="90" />
        <el-table-column prop="expire_time" label="到期时间" width="170" />
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" v-hasPerm="['cloud_ai:tenant_model:update']" @click="handleEdit(row)">编辑</el-button>
            <el-button link type="primary" v-hasPerm="['cloud_ai:tenant_model:update']" @click="handleToggle(row)">
              {{ row.enabled ? '停用' : '启用' }}
            </el-button>
            <el-button link type="danger" v-hasPerm="['cloud_ai:tenant_model:update']" @click="handleDelete(row)">删除</el-button>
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

    <el-dialog v-model="dialogVisible" :title="dialogType === 'add' ? '新增配置' : '编辑配置'" width="660px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="130px">
        <el-form-item label="租户" prop="tenant_id">
          <el-select
            v-model="form.tenant_id"
            filterable
            placeholder="输入租户名称选择"
            style="width: 100%"
            :disabled="dialogType === 'edit'"
          >
            <el-option v-for="item in tenantOptions" :key="tenantValue(item)" :label="tenantOptionLabel(item)" :value="tenantValue(item)" />
          </el-select>
        </el-form-item>
        <el-form-item label="模型端点" prop="endpoint_id">
          <el-select v-model="form.endpoint_id" filterable placeholder="输入端点名称选择" style="width: 100%">
            <el-option v-for="item in endpointOptions" :key="item.endpoint_id" :label="endpointOptionLabel(item)" :value="item.endpoint_id" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <el-form-item label="开始时间" v-if="false">
          <el-date-picker v-model="form.start_time" type="datetime" placeholder="选择开始时间" style="width: 100%" clearable />
        </el-form-item>
        <el-form-item label="到期时间" v-if="false">
          <el-date-picker v-model="form.expire_time" type="datetime" placeholder="选择到期时间" style="width: 100%" clearable />
        </el-form-item>
        <el-form-item label="总次数限制">
          <el-input-number v-model="form.total_limit" :min="0" :step="1000" style="width: 220px" disabled />
        </el-form-item>
        <el-form-item label="每日次数限制">
          <el-input-number v-model="form.daily_limit" :min="0" :step="100" style="width: 220px" />
        </el-form-item>
        <el-form-item label="每月次数限制">
          <el-input-number v-model="form.monthly_limit" :min="0" :step="1000" style="width: 220px" />
        </el-form-item>
        <el-form-item label="QPS限制">
          <el-input-number v-model="form.qps_limit" :min="0" style="width: 220px" />
        </el-form-item>
        <el-form-item label="并发限制">
          <el-input-number v-model="form.concurrent_limit" :min="0" style="width: 220px" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import TenantModelConfigAPI from "@/api/cloudAi/tenantModelConfig";
import EndpointAPI from "@/api/cloudAi/endpoint";
import TenantAPI from "@/api/module_system/tenant";

const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);
const endpointOptions = ref<any[]>([]);
const dialogVisible = ref(false);
const dialogType = ref<"add" | "edit">("add");
const formRef = ref();
const currentId = ref<number>(0);

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  tenant_id: undefined as string | undefined,
  function_code: "",
});

const form = reactive({
  tenant_id: undefined as string | undefined,
  function_code: "",
  endpoint_id: undefined as number | undefined,
  enabled: true,
  start_time: null as any,
  expire_time: null as any,
  total_limit: null as any,
  daily_limit: null as any,
  monthly_limit: null as any,
  qps_limit: null as any,
  concurrent_limit: null as any,
  param_override: null,
  remark: "",
});

const rules = {
  tenant_id: [{ required: true, message: "请选择租户", trigger: "change" }],
  endpoint_id: [{ required: true, message: "请选择模型端点", trigger: "change" }],
};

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

function endpointOptionLabel(item: any) {
  return item.endpoint_name;
}

function endpointName(endpointId: number) {
  const item = endpointOptions.value.find((endpoint) => endpoint.endpoint_id === Number(endpointId));
  return item?.endpoint_name || "";
}

async function fetchOptions() {
  const [tenantRes, endpointRes] = await Promise.all([
    TenantAPI.listTenantAvailable(),
    EndpointAPI.list({ page_no: 1, page_size: 200 }),
  ]);
  tenantOptions.value = tenantRes.data?.data || [];
  endpointOptions.value = endpointRes.data?.data?.items || [];
}

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const params = { ...queryParams, tenant_id: queryParams.tenant_id || undefined };
    const res = await TenantModelConfigAPI.list(params);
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
  fetchData(1);
}

function handleAdd() {
  dialogType.value = "add";
  form.tenant_id = tenantOptions.value[0] ? tenantValue(tenantOptions.value[0]) : undefined;
  form.function_code = "";
  form.endpoint_id = endpointOptions.value[0]?.endpoint_id;
  form.enabled = true;
  form.start_time = null;
  form.expire_time = null;
  form.total_limit = 100;
  form.daily_limit = null;
  form.monthly_limit = null;
  form.qps_limit = null;
  form.concurrent_limit = null;
  form.param_override = null;
  form.remark = "";
  currentId.value = 0;
  dialogVisible.value = true;
}

function handleEdit(row: any) {
  dialogType.value = "edit";
  form.tenant_id = row.tenant_id;
  form.function_code = row.function_code;
  form.endpoint_id = row.endpoint_id;
  form.enabled = row.enabled;
  form.start_time = row.start_time || null;
  form.expire_time = row.expire_time || null;
  form.total_limit = row.total_limit;
  form.daily_limit = row.daily_limit;
  form.monthly_limit = row.monthly_limit;
  form.qps_limit = row.qps_limit;
  form.concurrent_limit = row.concurrent_limit;
  form.param_override = row.param_override;
  form.remark = row.remark || "";
  currentId.value = row.config_id;
  dialogVisible.value = true;
}

async function handleSave() {
  const valid = await formRef.value!.validate().catch(() => false);
  if (!valid) return;
  try {
    if (dialogType.value === "add") {
      await TenantModelConfigAPI.create({ ...form });
      ElMessage.success("创建成功");
    } else {
      await TenantModelConfigAPI.update(currentId.value, { ...form });
      ElMessage.success("更新成功");
    }
    dialogVisible.value = false;
    fetchData();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

async function handleToggle(row: any) {
  try {
    const action = row.enabled ? '停用' : '启用';
    await ElMessageBox.confirm(`确认${action}该配置？`, '提示');
    if (row.enabled) {
      await TenantModelConfigAPI.disable(row.config_id);
    } else {
      await TenantModelConfigAPI.enable(row.config_id);
    }
    ElMessage.success("操作成功");
    fetchData();
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.message || "操作失败");
    }
  }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除该配置？删除后数据不可恢复。`, '警告', { confirmButtonText: '删除', confirmButtonClass: 'el-button--danger', type: 'warning' });
    await TenantModelConfigAPI.remove(row.config_id);
    ElMessage.success("删除成功");
    fetchData();
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.message || "操作失败");
    }
  }
}

onMounted(async () => {
  await fetchOptions();
  await fetchData();
});
</script>
