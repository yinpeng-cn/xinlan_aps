<template>
  <div class="app-container">
    <el-card shadow="never">
      <el-form :model="queryParams" inline>
        <el-form-item label="端点名称">
          <el-input v-model="queryParams.name" placeholder="请输入" clearable @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="模型能力">
          <el-select v-model="queryParams.capability" placeholder="请选择" clearable style="width: 180px">
            <el-option v-for="item in capabilityOptions" :key="item.value" :label="item.label" :value="item.value" />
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
        <el-button type="primary" v-hasPerm="['cloud_ai:endpoint:create']" @click="handleAdd">新增</el-button>
      </div>
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="endpoint_id" label="ID" width="70" />
        <el-table-column prop="endpoint_code" label="端点编码" min-width="150" />
        <el-table-column prop="endpoint_name" label="端点名称" min-width="160" />
        <el-table-column label="所属供应商" min-width="170">
          <template #default="{ row }">{{ providerName(row.provider_id) }}</template>
        </el-table-column>
        <el-table-column prop="model_code" label="模型编码" min-width="150" />
        <el-table-column prop="capability" label="能力" width="130">
          <template #default="{ row }">
            <el-tag>{{ capabilityLabel(row.capability) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="enabled" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'danger'">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="create_time" label="创建时间" width="170" />
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" v-hasPerm="['cloud_ai:endpoint:update']" @click="handleEdit(row)">编辑</el-button>
            <el-button link type="primary" v-hasPerm="['cloud_ai:endpoint:test']" @click="handleTest(row)">测试</el-button>
            <el-button link type="danger" v-hasPerm="['cloud_ai:endpoint:delete']" @click="handleDelete(row)">删除</el-button>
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

    <el-dialog v-model="dialogVisible" :title="dialogType === 'add' ? '新增端点' : '编辑端点'" width="720px">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="120px">
        <el-form-item label="所属供应商" prop="provider_id">
          <el-select
            v-model="form.provider_id"
            filterable
            placeholder="输入供应商名称选择"
            style="width: 100%"
          >
            <el-option
              v-for="item in providerOptions"
              :key="item.provider_id"
              :label="item.provider_name"
              :value="item.provider_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="端点编码" prop="endpoint_code">
          <el-input v-model="form.endpoint_code" placeholder="例如：doubao_vision" />
        </el-form-item>
        <el-form-item label="端点名称" prop="endpoint_name">
          <el-input v-model="form.endpoint_name" placeholder="例如：豆包多模态" />
        </el-form-item>
        <el-form-item label="模型编码" prop="model_code">
          <el-input v-model="form.model_code" placeholder="例如：doubao-seed-2-0-mini-260215" />
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input v-model="form.model_name" placeholder="例如：豆包Seed Mini" />
        </el-form-item>
        <el-form-item label="模型能力" prop="capability">
          <el-select v-model="form.capability" style="width: 100%">
            <el-option v-for="item in capabilityOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="调用地址" prop="invoke_url">
          <el-input v-model="form.invoke_url" placeholder="https://ark.cn-beijing.volces.com/api/v3/chat/completions" />
        </el-form-item>
        <el-form-item label="调用方式">
          <el-select v-model="form.http_method" style="width: 140px">
            <el-option label="POST" value="POST" />
            <el-option label="GET" value="GET" />
          </el-select>
        </el-form-item>
        <el-form-item label="超时(秒)" prop="timeout_seconds">
          <el-input-number v-model="form.timeout_seconds" :min="1" :max="600" />
        </el-form-item>
        <el-form-item label="请求模板(JSON)">
          <el-input v-model="requestTemplateText" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="响应映射(JSON)">
          <el-input v-model="responseMappingText" type="textarea" :rows="3" placeholder='{"result_type":"text","content_path":"output"}' />
        </el-form-item>
        <el-form-item label="默认参数(JSON)">
          <el-input v-model="defaultParamsText" type="textarea" :rows="3" placeholder='{"model":"doubao-seed-2-0-mini-260215"}' />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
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
import EndpointAPI from "@/api/cloudAi/endpoint";
import ProviderAPI from "@/api/cloudAi/provider";

const loading = ref(false);
const total = ref(0);
const tableData = ref<any[]>([]);
const providerOptions = ref<any[]>([]);
const dialogVisible = ref(false);
const dialogType = ref<"add" | "edit">("add");
const formRef = ref();
const currentId = ref<number>(0);

const capabilityOptions = [
  { label: "图片生成", value: "image_generate" },
  { label: "图片识别", value: "image_recognize" },
  { label: "对话", value: "chat" },
  { label: "Embedding", value: "embedding" },
  { label: "Rerank", value: "rerank" },
  { label: "OCR", value: "ocr" },
  { label: "音频", value: "audio" },
  { label: "视频", value: "video" },
  { label: "自定义", value: "custom" },
];

const queryParams = reactive({
  page_no: 1,
  page_size: 20,
  name: "",
  capability: "",
});

const form = reactive({
  provider_id: undefined as number | undefined,
  endpoint_code: "",
  endpoint_name: "",
  model_code: "",
  model_name: "",
  model_version: "",
  capability: "chat",
  invoke_url: "",
  http_method: "POST",
  request_template: null as any,
  response_mapping: null as any,
  default_params: null as any,
  timeout_seconds: 60,
  enabled: true,
  remark: "",
});

const requestTemplateText = ref("");
const responseMappingText = ref("");
const defaultParamsText = ref("");

const rules = {
  provider_id: [{ required: true, message: "请选择供应商", trigger: "change" }],
  endpoint_code: [{ required: true, message: "请输入端点编码", trigger: "blur" }],
  endpoint_name: [{ required: true, message: "请输入端点名称", trigger: "blur" }],
  model_code: [{ required: true, message: "请输入模型编码", trigger: "blur" }],
  capability: [{ required: true, message: "请选择模型能力", trigger: "change" }],
};

async function fetchProviderOptions() {
  const res = await ProviderAPI.list({ page_no: 1, page_size: 200 });
  providerOptions.value = res.data?.data?.items || [];
  if (!form.provider_id && providerOptions.value.length) {
    form.provider_id = providerOptions.value[0].provider_id;
  }
}

async function fetchData(pageNo?: number) {
  if (pageNo) queryParams.page_no = pageNo;
  loading.value = true;
  try {
    const res = await EndpointAPI.list(queryParams);
    tableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

function providerName(providerId: number) {
  const item = providerOptions.value.find((provider) => provider.provider_id === providerId);
  return item?.provider_name || providerId;
}

function capabilityLabel(value: string) {
  return capabilityOptions.find((item) => item.value === value)?.label || value;
}

function handleQuery() { fetchData(1); }

function handleReset() {
  queryParams.name = "";
  queryParams.capability = "";
  fetchData(1);
}

function handleAdd() {
  dialogType.value = "add";
  form.provider_id = providerOptions.value[0]?.provider_id;
  form.endpoint_code = "";
  form.endpoint_name = "";
  form.model_code = "";
  form.model_name = "";
  form.model_version = "";
  form.capability = "chat";
  form.invoke_url = "";
  form.timeout_seconds = 60;
  requestTemplateText.value = "";
  responseMappingText.value = "";
  defaultParamsText.value = "";
  form.request_template = null;
  form.response_mapping = null;
  form.default_params = null;
  form.enabled = true;
  form.remark = "";
  currentId.value = 0;
  dialogVisible.value = true;
}

function handleEdit(row: any) {
  dialogType.value = "edit";
  Object.assign(form, {
    provider_id: row.provider_id,
    endpoint_code: row.endpoint_code,
    endpoint_name: row.endpoint_name,
    model_code: row.model_code,
    model_name: row.model_name || "",
    model_version: row.model_version || "",
    capability: row.capability,
    invoke_url: row.invoke_url || "",
    http_method: row.http_method || "POST",
    timeout_seconds: row.timeout_seconds,
    enabled: row.enabled,
    remark: row.remark || "",
  });
  requestTemplateText.value = row.request_template ? JSON.stringify(row.request_template, null, 2) : "";
  responseMappingText.value = row.response_mapping ? JSON.stringify(row.response_mapping, null, 2) : "";
  defaultParamsText.value = row.default_params ? JSON.stringify(row.default_params, null, 2) : "";
  currentId.value = row.endpoint_id;
  dialogVisible.value = true;
}

async function handleSave() {
  const valid = await formRef.value!.validate().catch(() => false);
  if (!valid) return;
  try {
    form.request_template = requestTemplateText.value ? JSON.parse(requestTemplateText.value) : null;
    form.response_mapping = responseMappingText.value ? JSON.parse(responseMappingText.value) : null;
    form.default_params = defaultParamsText.value ? JSON.parse(defaultParamsText.value) : null;
    if (dialogType.value === "add") {
      await EndpointAPI.create({ ...form });
      ElMessage.success("创建成功");
    } else {
      await EndpointAPI.update(currentId.value, { ...form });
      ElMessage.success("更新成功");
    }
    dialogVisible.value = false;
    fetchData();
  } catch (e: any) {
    ElMessage.error(e?.message || "操作失败，请检查 JSON 格式");
  }
}

async function handleTest(row: any) {
  try {
    const res = await EndpointAPI.test(row.endpoint_id);
    ElMessage.success(res.data?.data?.message || "测试请求已发送");
  } catch (e: any) {
    ElMessage.error(e?.message || "测试失败");
  }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm("确认删除该端点？");
    await EndpointAPI.delete(row.endpoint_id);
    ElMessage.success("删除成功");
    fetchData();
  } catch {
    // cancelled
  }
}

onMounted(async () => {
  await fetchProviderOptions();
  await fetchData();
});
</script>
