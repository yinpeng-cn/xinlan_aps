<template>
  <div class="app-container">
    <el-card shadow="never">
      <el-form :model="queryParams" inline>
        <el-form-item label="应用名称">
          <el-input v-model="queryParams.name" placeholder="请输入" clearable @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="mt-3">
      <div class="mb-2">
        <el-button type="primary" v-hasPerm="['cloud_ai:caller_app:create']" @click="handleAdd">新增</el-button>
      </div>
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="app_id" label="ID" width="70" />
        <el-table-column prop="app_code" label="应用编码" min-width="140" />
        <el-table-column prop="app_name" label="应用名称" min-width="160" />
        <el-table-column label="所属租户" min-width="180">
          <template #default="{ row }">{{ tenantName(row.tenant_id) }}</template>
        </el-table-column>
        <el-table-column prop="token_prefix" label="Token前缀" min-width="140" />
        <el-table-column prop="enabled" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'danger'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="create_time" label="创建时间" width="170" />
        <el-table-column label="操作" width="300" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" v-hasPerm="['cloud_ai:caller_app:update']" @click="handleEdit(row)">编辑</el-button>
            <el-button link type="primary" v-hasPerm="['cloud_ai:caller_app:reset_token']" @click="handleResetToken(row)">重置Token</el-button>
            <el-button link type="primary" v-hasPerm="['cloud_ai:caller_app:update']" @click="handleToggle(row)">
              {{ row.enabled ? '停用' : '启用' }}
            </el-button>
            <el-button link type="danger" v-hasPerm="['cloud_ai:caller_app:update']" @click="handleDelete(row)">删除</el-button>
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

    <el-dialog v-model="dialogVisible" :title="dialogType === 'add' ? '新增应用' : '编辑应用'" width="580px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="120px">
        <el-form-item label="应用编码" prop="app_code">
          <el-input v-model="form.app_code" :disabled="dialogType === 'edit'" />
        </el-form-item>
        <el-form-item label="应用名称" prop="app_name">
          <el-input v-model="form.app_name" />
        </el-form-item>
        <el-form-item label="所属租户" prop="tenant_id">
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
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <el-form-item label="允许的功能">
          <el-input v-model="allowedFunctionsText" placeholder="逗号分隔，如 image_generate,chat" />
        </el-form-item>
        <el-form-item label="IP白名单">
          <el-input v-model="allowedIpsText" placeholder="逗号分隔" />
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

    <el-dialog v-model="tokenDialogVisible" title="Token信息" width="460px">
      <el-alert title="请立即保存此 Token，关闭后将无法再次查看明文" type="warning" :closable="false" show-icon />
      <div class="my-3">
        <el-input v-model="rawToken" readonly type="textarea" :rows="3" />
      </div>
      <template #footer>
        <el-button type="primary" @click="copyToken">复制Token</el-button>
        <el-button @click="tokenDialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useClipboard } from "@vueuse/core";
import CallerAppAPI from "@/api/cloudAi/callerApp";
import TenantAPI from "@/api/module_system/tenant";

const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const tenantOptions = ref<any[]>([]);
const dialogVisible = ref(false);
const dialogType = ref<"add" | "edit">("add");
const formRef = ref();
const currentId = ref<number>(0);
const tokenDialogVisible = ref(false);
const rawToken = ref("");
const { copy, copied } = useClipboard();

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  name: "",
});

const form = reactive({
  tenant_id: undefined as string | undefined,
  app_code: "",
  app_name: "",
  enabled: true,
  allowed_functions: null as any,
  allowed_ips: null as any,
  remark: "",
});

const allowedFunctionsText = ref("");
const allowedIpsText = ref("");

const rules = {
  app_code: [{ required: true, message: "请输入应用编码", trigger: "blur" }],
  app_name: [{ required: true, message: "请输入应用名称", trigger: "blur" }],
  tenant_id: [{ required: true, message: "请选择租户", trigger: "change" }],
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

async function fetchTenantOptions() {
  const res = await TenantAPI.listTenantAvailable();
  tenantOptions.value = res.data?.data || [];
}

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const res = await CallerAppAPI.list(queryParams);
    tableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

function handleQuery() { fetchData(1); }

function handleReset() {
  queryParams.name = "";
  fetchData(1);
}

function handleAdd() {
  dialogType.value = "add";
  form.tenant_id = tenantOptions.value[0] ? tenantValue(tenantOptions.value[0]) : undefined;
  form.app_code = "";
  form.app_name = "";
  form.enabled = true;
  allowedFunctionsText.value = "";
  allowedIpsText.value = "";
  form.remark = "";
  currentId.value = 0;
  dialogVisible.value = true;
}

function handleEdit(row: any) {
  dialogType.value = "edit";
  form.tenant_id = row.tenant_id;
  form.app_code = row.app_code;
  form.app_name = row.app_name;
  form.enabled = row.enabled;
  allowedFunctionsText.value = (row.allowed_functions || []).join(",");
  allowedIpsText.value = (row.allowed_ips || []).join(",");
  form.remark = row.remark || "";
  currentId.value = row.app_id;
  dialogVisible.value = true;
}

async function handleSave() {
  const valid = await formRef.value!.validate().catch(() => false);
  if (!valid) return;
  try {
    const payload = {
      ...form,
      allowed_functions: allowedFunctionsText.value ? allowedFunctionsText.value.split(",").map((s: string) => s.trim()).filter(Boolean) : null,
      allowed_ips: allowedIpsText.value ? allowedIpsText.value.split(",").map((s: string) => s.trim()).filter(Boolean) : null,
    };
    if (dialogType.value === "add") {
      const res = await CallerAppAPI.create(payload);
      rawToken.value = res.data?.data?.raw_token || "";
      tokenDialogVisible.value = true;
      ElMessage.success("创建成功");
    } else {
      await CallerAppAPI.update(currentId.value, payload);
      ElMessage.success("更新成功");
    }
    dialogVisible.value = false;
    fetchData();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

async function handleResetToken(row: any) {
  try {
    await ElMessageBox.confirm("确认重置 Token？旧 Token 将立即失效。");
    const res = await CallerAppAPI.resetToken(row.app_id);
    rawToken.value = res.data?.data?.raw_token || "";
    tokenDialogVisible.value = true;
  } catch {
    // cancelled
  }
}

async function copyToken() {
  await copy(rawToken.value);
  if (copied.value) {
    ElMessage.success("已复制到剪贴板");
  }
}

async function handleToggle(row: any) {
  try {
    const action = row.enabled ? '停用' : '启用';
    await ElMessageBox.confirm(`确认${action}该应用？`, '提示');
    if (row.enabled) {
      await CallerAppAPI.disable(row.app_id);
    } else {
      await CallerAppAPI.enable(row.app_id);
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
    await ElMessageBox.confirm(`确认删除该应用？删除后数据不可恢复。`, '警告', { confirmButtonText: '删除', confirmButtonClass: 'el-button--danger', type: 'warning' });
    await CallerAppAPI.remove(row.app_id);
    ElMessage.success("删除成功");
    fetchData();
  } catch (e: any) {
    if (e !== 'cancel') {
      ElMessage.error(e?.message || "操作失败");
    }
  }
}

onMounted(async () => {
  await fetchTenantOptions();
  await fetchData();
});
</script>
