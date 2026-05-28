<template>
  <div class="app-container">
    <el-card shadow="never">
      <el-form :model="queryParams" inline>
        <el-form-item label="供应商名称">
          <el-input v-model="queryParams.name" placeholder="请输入" clearable @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="供应商类型">
          <el-select v-model="queryParams.provider_type" placeholder="请选择" clearable>
            <el-option label="本地模型" value="local" />
            <el-option label="云端模型" value="cloud" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleQuery">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>
    <el-card shadow="never" class="mt-3">
      <div class="mb-2">
        <el-button type="primary" v-hasPerm="['cloud_ai:provider:create']" @click="handleAdd">新增</el-button>
      </div>
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column type="index" label="序号" width="60">
          <template #default="scope">
            {{ (queryParams.page_no - 1) * queryParams.page_size + scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column prop="provider_code" label="供应商编码" min-width="120" />
        <el-table-column prop="provider_name" label="供应商名称" min-width="150" />
        <el-table-column prop="provider_type" label="类型" width="100">
          <template #default="{ row }">
            <el-tag :type="row.provider_type === 'local' ? undefined : 'primary'">
              {{ row.provider_type === 'local' ? '本地' : '云端' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="auth_type" label="认证方式" width="100" />
        <el-table-column prop="base_url" label="基础地址" min-width="200" show-overflow-tooltip />
        <el-table-column prop="enabled" label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'danger'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="create_time" label="创建时间" width="160" />
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" v-hasPerm="['cloud_ai:provider:update']" @click="handleEdit(row)">编辑</el-button>
            <el-button link type="primary" v-hasPerm="['cloud_ai:provider:update']" @click="handleToggle(row)">
              {{ row.enabled ? '停用' : '启用' }}
            </el-button>
            <el-button link type="danger" v-hasPerm="['cloud_ai:provider:delete']" @click="handleDelete(row)">删除</el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogType === 'add' ? '新增供应商' : '编辑供应商'" width="600px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="供应商名称" prop="provider_name">
          <el-input v-model="form.provider_name" placeholder="例如：火山引擎" />
        </el-form-item>
        <el-form-item label="供应商类型" prop="provider_type">
          <el-select v-model="form.provider_type" style="width:100%">
            <el-option label="本地模型" value="local" />
            <el-option label="云端模型" value="cloud" />
          </el-select>
        </el-form-item>
        <el-form-item label="基础地址" prop="base_url">
          <el-input v-model="form.base_url" placeholder="https://ark.cn-beijing.volces.com/api/v3/responses" />
        </el-form-item>
        <el-form-item label="认证方式" prop="auth_type">
          <el-select v-model="form.auth_type" style="width:100%">
            <el-option label="无认证" value="none" />
            <el-option label="API Key" value="api_key" />
            <el-option label="Bearer Token" value="bearer" />
            <el-option label="Basic" value="basic" />
            <el-option label="自定义" value="custom" />
          </el-select>
        </el-form-item>
        <el-form-item label="认证配置" prop="auth_config">
          <el-input v-model="authConfigText" type="textarea" :rows="3" :placeholder="authConfigPlaceholder" />
          <div class="text-gray-400 text-xs mt-1" v-html="authConfigHint"></div>
        </el-form-item>
        <el-form-item label="启用" prop="enabled">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <el-form-item label="备注" prop="remark">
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
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import ProviderAPI from "@/api/cloudAi/provider";

const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const dialogVisible = ref(false);
const dialogType = ref<"add" | "edit">("add");
const formRef = ref();
const currentId = ref<number>(0);

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  name: "",
  provider_type: "",
});

const form = reactive({
  provider_code: "",
  provider_name: "",
  provider_type: "local",
  base_url: "",
  auth_type: "none",
  auth_config: null as any,
  enabled: true,
  remark: "",
});

const authConfigText = ref("");

const authConfigPlaceholder = computed(() => {
  const hints: Record<string, string> = {
    none: "无需认证配置",
    bearer: '{"token":"你的API密钥"}',
    api_key: '{"apiKey":"sk-xxx","headerName":"X-API-Key"}',
    basic: '{"username":"admin","password":"xxx"}',
    custom: '{"headerName":"X-Custom-Auth","headerValue":"xxx"}',
  };
  return hints[form.auth_type] || "";
});

const authConfigHint = computed(() => {
  const hints: Record<string, string> = {
    none: "无认证方式不需要填写认证配置",
    bearer:
      "🔥 标准 Bearer Token 认证，发送 <code>Authorization: Bearer xxx</code><br>适用于：火山引擎、OpenAI、通义千问等",
    api_key:
      "📌 通过自定义 HTTP Header 传递 API Key<br><code>headerName</code> 默认 <code>X-API-Key</code>，可换成其他 Header 名<br>适用于：某些自建模型服务",
    basic:
      "🔐 HTTP Basic 认证，发送 <code>Authorization: Basic base64(username:password)</code>",
    custom:
      "⚙️ 自定义请求头认证，按需设置 Header 名称和值",
  };
  return hints[form.auth_type] || "";
});

const rules = {
  provider_name: [{ required: true, message: "请输入供应商名称", trigger: "blur" }],
  provider_type: [{ required: true, message: "请选择供应商类型", trigger: "change" }],
};

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const res = await ProviderAPI.list(queryParams);
    tableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

function handleQuery() { fetchData(1); }
function handleReset() {
  queryParams.name = "";
  queryParams.provider_type = "";
  fetchData(1);
}

function handleAdd() {
  dialogType.value = "add";
  form.provider_code = "";
  form.provider_name = "";
  form.provider_type = "local";
  form.base_url = "";
  form.auth_type = "none";
  authConfigText.value = "";
  form.auth_config = null;
  form.enabled = true;
  form.remark = "";
  currentId.value = 0;
  dialogVisible.value = true;
}

function handleEdit(row: any) {
  dialogType.value = "edit";
  form.provider_code = row.provider_code;
  form.provider_name = row.provider_name;
  form.provider_type = row.provider_type;
  form.base_url = row.base_url || "";
  form.auth_type = row.auth_type;
  authConfigText.value = row.auth_config ? JSON.stringify(row.auth_config, null, 2) : "";
  form.auth_config = row.auth_config;
  form.enabled = row.enabled;
  form.remark = row.remark || "";
  currentId.value = row.provider_id;
  dialogVisible.value = true;
}

async function handleSave() {
  const valid = await formRef.value!.validate().catch(() => false);
  if (!valid) return;
  form.auth_config = authConfigText.value ? JSON.parse(authConfigText.value) : null;
  try {
    if (dialogType.value === "add") {
      await ProviderAPI.create({ ...form });
      ElMessage.success("创建成功");
    } else {
      await ProviderAPI.update(currentId.value, { ...form });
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
    if (row.enabled) {
      await ProviderAPI.disable(row.provider_id);
    } else {
      await ProviderAPI.enable(row.provider_id);
    }
    ElMessage.success("操作成功");
    fetchData();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败");
  }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm("确认删除该供应商？");
    await ProviderAPI.delete(row.provider_id);
    ElMessage.success("删除成功");
    fetchData();
  } catch {
    // cancelled
  }
}

onMounted(() => fetchData());
</script>
