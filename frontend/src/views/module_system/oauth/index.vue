<template>
  <div class="app-container">
    <!-- 搜索区域 -->
    <div class="search-container">
      <el-form
        ref="queryFormRef"
        :model="queryFormData"
        :inline="true"
        label-suffix=":"
        @submit.prevent="handleQuery"
      >
        <el-form-item prop="name" label="应用名称">
          <el-input v-model="queryFormData.name" placeholder="请输入应用名称" clearable />
        </el-form-item>
        <el-form-item prop="tenant_id" label="所属租户">
          <el-select
            v-model="queryFormData.tenant_id"
            filterable
            clearable
            placeholder="输入租户名称选择"
            style="width: 240px"
          >
            <el-option
              v-for="item in tenantOptions"
              :key="tenantValue(item)"
              :label="tenantOptionLabel(item)"
              :value="tenantValue(item)"
            />
          </el-select>
        </el-form-item>
        <el-form-item prop="status" label="状态">
          <el-select
            v-model="queryFormData.status"
            placeholder="请选择状态"
            style="width: 167.5px"
            clearable
          >
            <el-option value="0" label="启用" />
            <el-option value="1" label="停用" />
          </el-select>
        </el-form-item>
        <el-form-item class="search-buttons">
          <el-button
            v-hasPerm="['module_system:oauth:query']"
            type="primary"
            icon="search"
            native-type="submit"
          >
            查询
          </el-button>
          <el-button
            v-hasPerm="['module_system:oauth:query']"
            icon="refresh"
            @click="handleResetQuery"
          >
            重置
          </el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- 表格区域 -->
    <el-card class="data-table">
      <template #header>
        <div class="card-header">
          <span>OAuth应用列表</span>
        </div>
      </template>

      <!-- 功能区域 -->
      <div class="data-table__toolbar">
        <div class="data-table__toolbar--left">
          <el-row :gutter="10">
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:oauth:create']"
                type="success"
                icon="plus"
                @click="handleOpenDialog('create')"
              >
                新增
              </el-button>
            </el-col>
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:oauth:patch']"
                type="warning"
                icon="switch-button"
                :disabled="selectIds.length === 0"
                @click="handleBatchSetAvailable('0')"
              >
                批量启用
              </el-button>
            </el-col>
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:oauth:patch']"
                type="info"
                icon="switch-button"
                :disabled="selectIds.length === 0"
                @click="handleBatchSetAvailable('1')"
              >
                批量停用
              </el-button>
            </el-col>
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:oauth:delete']"
                type="danger"
                icon="delete"
                :disabled="selectIds.length === 0"
                @click="handleDelete(selectIds)"
              >
                批量删除
              </el-button>
            </el-col>
          </el-row>
        </div>
        <div class="data-table__toolbar--right">
          <el-tooltip content="刷新">
            <el-button
              v-hasPerm="['module_system:oauth:query']"
              type="primary"
              icon="refresh"
              circle
              @click="handleRefresh"
            />
          </el-tooltip>
        </div>
      </div>

      <el-table
        ref="dataTableRef"
        v-loading="loading"
        :data="pageTableData"
        highlight-current-row
        class="data-table__content"
        height="450"
        max-height="450"
        border
        stripe
        @selection-change="handleSelectionChange"
      >
        <template #empty>
          <el-empty :image-size="80" description="暂无数据" />
        </template>
        <el-table-column type="selection" min-width="55" align="center" />
        <el-table-column type="index" fixed label="序号" min-width="60">
          <template #default="scope">
            {{ (queryFormData.page_no - 1) * queryFormData.page_size + scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column key="name" label="应用名称" prop="name" min-width="140" />
        <el-table-column
          key="client_id"
          label="Client ID"
          prop="client_id"
          min-width="220"
          show-overflow-tooltip
        />
        <el-table-column key="tenant_id" label="所属租户" min-width="120">
          <template #default="scope">
            {{ tenantName(scope.row.tenant_id) || scope.row.tenant_id || "-" }}
          </template>
        </el-table-column>
        <el-table-column
          key="granted_scopes"
          label="授权范围"
          prop="granted_scopes"
          min-width="140"
        />
        <el-table-column key="expires_time" label="到期时间" prop="expires_time" min-width="170">
          <template #default="scope">
            <span v-if="!scope.row.expires_time" style="color: #67c23a">永不过期</span>
            <span
              v-else
              :style="{
                color: new Date(scope.row.expires_time) < new Date() ? '#f56c6c' : '#909399',
              }"
            >
              {{ scope.row.expires_time }}
            </span>
          </template>
        </el-table-column>
        <el-table-column
          key="description"
          label="描述"
          prop="description"
          min-width="120"
          show-overflow-tooltip
        />
        <el-table-column key="status" label="状态" prop="status" min-width="80">
          <template #default="scope">
            <el-switch
              v-if="scope.row.status !== undefined"
              v-permission="['module_system:oauth:patch']"
              :model-value="scope.row.status === '0'"
              inline-prompt
              active-text="启"
              inactive-text="停"
              @click="
                handleBatchSetAvailable(scope.row.status === '0' ? '1' : '0', [scope.row.id!])
              "
            />
            <el-tag v-else :type="scope.row.status === '0' ? 'success' : 'danger'">
              {{ scope.row.status === "0" ? "启用" : "停用" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          key="created_time"
          label="创建时间"
          prop="created_time"
          min-width="180"
          sortable
        />
        <el-table-column fixed="right" label="操作" align="center" min-width="240">
          <template #default="scope">
            <el-button
              v-hasPerm="['module_system:oauth:detail']"
              type="info"
              size="small"
              link
              icon="document"
              @click="handleOpenDialog('detail', scope.row.id)"
            >
              详情
            </el-button>
            <el-button
              v-hasPerm="['module_system:oauth:update']"
              type="primary"
              size="small"
              link
              icon="edit"
              @click="handleOpenDialog('update', scope.row.id)"
            >
              编辑
            </el-button>
            <el-button
              v-hasPerm="['module_system:oauth:update']"
              type="warning"
              size="small"
              link
              icon="key"
              @click="handleResetSecret(scope.row.id)"
            >
              重置密钥
            </el-button>
            <el-button
              v-hasPerm="['module_system:oauth:delete']"
              type="danger"
              size="small"
              link
              icon="delete"
              @click="handleDelete([scope.row.id!])"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <template #footer>
        <pagination
          v-model:total="total"
          v-model:page="queryFormData.page_no"
          v-model:limit="queryFormData.page_size"
          @pagination="loadingData"
        />
      </template>
    </el-card>

    <!-- 弹窗 -->
    <el-dialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      :width="dialogVisible.type === 'detail' ? '700px' : '550px'"
      @close="handleCloseDialog"
    >
      <!-- 详情 -->
      <template v-if="dialogVisible.type === 'detail'">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="应用名称" :span="1">
            {{ detailFormData.name }}
          </el-descriptions-item>
          <el-descriptions-item label="状态" :span="1">
            <el-tag :type="detailFormData.status === '0' ? 'success' : 'danger'">
              {{ detailFormData.status === "0" ? "启用" : "停用" }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="Client ID" :span="2">
            <el-tag type="info" style="font-family: monospace">
              {{ detailFormData.client_id }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="Client Secret" :span="2">
            <el-tag type="danger" style="font-family: monospace">******</el-tag>
            <span style="margin-left: 8px; font-size: 12px; color: #909399">
              密码加密存储，不可查看
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="授权范围" :span="2">
            {{ detailFormData.granted_scopes || "-" }}
          </el-descriptions-item>
          <el-descriptions-item label="回调地址" :span="2">
            <pre
              style="
                white-space: pre-wrap;
                word-break: break-all;
                background: #f5f7fa;
                padding: 8px;
                border-radius: 4px;
                margin: 0;
              "
              >{{ redirectUrisText }}</pre
            >
          </el-descriptions-item>
          <el-descriptions-item label="所属租户" :span="1">
            {{ detailFormData.tenant_id || "-" }}
          </el-descriptions-item>
          <el-descriptions-item label="到期时间" :span="1">
            <span v-if="!detailFormData.expires_time" style="color: #67c23a">永不过期</span>
            <span
              v-else
              :style="{
                color: new Date(detailFormData.expires_time) < new Date() ? '#f56c6c' : undefined,
              }"
            >
              {{ detailFormData.expires_time }}
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="描述" :span="2">
            {{ detailFormData.description || "-" }}
          </el-descriptions-item>
          <el-descriptions-item label="创建时间" :span="1">
            {{ detailFormData.created_time }}
          </el-descriptions-item>
        </el-descriptions>
      </template>

      <!-- 创建/编辑 -->
      <template v-if="dialogVisible.type === 'create' || dialogVisible.type === 'update'">
        <el-form
          ref="formRef"
          :model="formData"
          :rules="formRules"
          label-width="100px"
          label-suffix=":"
        >
          <el-form-item label="应用名称" prop="name">
            <el-input v-model="formData.name" placeholder="请输入应用名称" maxlength="64" />
          </el-form-item>
          <el-form-item label="所属租户" prop="tenant_id">
            <el-select
              v-model="formData.tenant_id"
              filterable
              clearable
              placeholder="不选则使用当前租户"
              style="width: 100%"
            >
              <el-option
                v-for="item in tenantOptions"
                :key="tenantValue(item)"
                :label="tenantOptionLabel(item)"
                :value="tenantValue(item)"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="到期时间" prop="expires_time">
            <el-date-picker
              v-model="formData.expires_time"
              type="datetime"
              placeholder="不选则永不过期"
              value-format="YYYY-MM-DDTHH:mm:ss"
              :disabled-date="disabledDate"
              style="width: 100%"
              clearable
            />
          </el-form-item>
          <el-form-item label="授权范围" prop="granted_scopes">
            <el-input v-model="formData.granted_scopes" placeholder="默认: openid,profile" />
          </el-form-item>
          <el-form-item label="回调地址" prop="redirect_uris">
            <div style="width: 100%">
              <div
                v-for="(uri, idx) in formData.redirect_uris"
                :key="idx"
                style="display: flex; gap: 8px; margin-bottom: 8px"
              >
                <el-input
                  v-model="formData.redirect_uris[idx]"
                  placeholder="https://example.com/callback"
                  style="flex: 1"
                />
                <el-button type="danger" icon="minus" circle @click="removeRedirectUri(idx)" />
              </div>
              <el-button type="primary" size="small" icon="plus" @click="addRedirectUri">
                添加回调地址
              </el-button>
            </div>
          </el-form-item>
          <el-form-item label="描述" prop="description">
            <el-input
              v-model="formData.description"
              type="textarea"
              placeholder="请输入描述"
              maxlength="255"
            />
          </el-form-item>
        </el-form>

        <!-- 创建成功时显示密钥 -->
        <template v-if="dialogVisible.type === 'create' && createdSecret">
          <el-alert
            title="客户端创建成功！请立即保存以下密钥，关闭弹窗后将无法再次查看。"
            type="warning"
            :closable="false"
            show-icon
            style="margin-top: 16px"
          >
            <template #default>
              <div style="margin-top: 8px">
                <div><strong>Client ID:</strong></div>
                <el-tag type="info" style="font-family: monospace; word-break: break-all">
                  {{ createdClientId }}
                </el-tag>
              </div>
              <div style="margin-top: 8px">
                <div><strong>Client Secret:</strong></div>
                <el-tag type="danger" style="font-family: monospace; word-break: break-all">
                  {{ createdSecret }}
                </el-tag>
              </div>
            </template>
          </el-alert>
        </template>
      </template>

      <template #footer>
        <template
          v-if="
            dialogVisible.type === 'detail' || (dialogVisible.type === 'create' && createdSecret)
          "
        >
          <el-button @click="handleCloseDialog">关闭</el-button>
        </template>
        <template v-if="dialogVisible.type === 'update'">
          <el-button @click="handleCloseDialog">取消</el-button>
          <el-button type="primary" :loading="submitLoading" @click="handleSubmit">保存</el-button>
        </template>
        <template v-if="dialogVisible.type === 'create' && !createdSecret">
          <el-button @click="handleCloseDialog">取消</el-button>
          <el-button type="primary" :loading="submitLoading" @click="handleSubmit">创建</el-button>
        </template>
      </template>
    </el-dialog>

    <!-- 重置密钥确认弹窗 -->
    <el-dialog v-model="resetSecretVisible" title="重置Client Secret" width="420px">
      <el-alert
        title="重置后，使用旧密钥的授权将立即失效，请确保已更新外部系统的配置。"
        type="warning"
        :closable="false"
        show-icon
      />
      <template #footer>
        <el-button @click="resetSecretVisible = false">取消</el-button>
        <el-button type="primary" :loading="resetSecretLoading" @click="confirmResetSecret">
          确认重置
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, computed } from "vue";
import { ElMessage, ElMessageBox, type FormInstance } from "element-plus";
import OAuthAPI, { type OAuthClientForm, type OAuthClientTable } from "@/api/module_system/oauth";
import TenantAPI from "@/api/module_system/tenant";

defineOptions({ name: "OAuthClient" });

onMounted(async () => {
  await fetchTenantOptions();
  await loadingData();
});

// ===== 查询 =====
const queryFormData = reactive({
  name: "",
  tenant_id: "",
  status: "",
  page_no: 1,
  page_size: 20,
  order_by: [],
});
const total = ref(0);
const loading = ref(false);
const pageTableData = ref<OAuthClientTable[]>([]);

async function loadingData() {
  loading.value = true;
  try {
    const res = await OAuthAPI.list(queryFormData);
    pageTableData.value = res.data?.data?.items || [];
    total.value = res.data?.data?.total || 0;
  } finally {
    loading.value = false;
  }
}

function handleQuery() {
  queryFormData.page_no = 1;
  loadingData();
}

function handleResetQuery() {
  queryFormData.name = "";
  queryFormData.status = "";
  queryFormData.tenant_id = "";
  handleQuery();
}

function handleRefresh() {
  loadingData();
}

// ===== 多选 =====
const selectIds = ref<number[]>([]);
function handleSelectionChange(selection: OAuthClientTable[]) {
  selectIds.value = selection.map((item) => item.id!);
}

// ===== 批量操作 =====
async function handleBatchSetAvailable(status: string, ids?: number[]) {
  const targetIds = ids || selectIds.value;
  if (targetIds.length === 0) return;
  try {
    await OAuthAPI.batchSetAvailable({ ids: targetIds, status });
    ElMessage.success(status === "0" ? "启用成功" : "停用成功");
    loadingData();
  } catch {
    // handled by request interceptor
  }
}

async function handleDelete(ids: number[]) {
  if (ids.length === 0) return;
  try {
    await ElMessageBox.confirm("确认删除选中的OAuth客户端？", "提示", {
      confirmButtonText: "确认",
      cancelButtonText: "取消",
      type: "warning",
    });
    await OAuthAPI.delete(ids);
    ElMessage.success("删除成功");
    loadingData();
  } catch {
    // cancelled or error
  }
}

// ===== 弹窗 =====
const dialogVisible = reactive({ visible: false, type: "create", title: "" });
const formRef = ref<FormInstance>();
const formData = reactive<OAuthClientForm>({
  name: "",
  redirect_uris: [] as string[],
  granted_scopes: "openid,profile",
  description: "",
  tenant_id: "",
  expires_time: "",
});

// 租户选项
const tenantOptions = ref<any[]>([]);

function tenantValue(item: any) {
  return String(item.tenant_id ?? "");
}

function tenantName(tenantId: string | undefined): string {
  if (!tenantId) return "";
  const found = tenantOptions.value.find((t: any) => String(t.tenant_id) === String(tenantId));
  return found ? found.name || found.tenant_id : "";
}

function tenantOptionLabel(item: any) {
  return item.name || tenantValue(item);
}

function disabledDate(time: Date) {
  return time.getTime() < Date.now() - 3600 * 1000;
}

async function fetchTenantOptions() {
  try {
    const res = await TenantAPI.listTenantAvailable();
    tenantOptions.value = res.data?.data || [];
  } catch {
    // handled
  }
}
const detailFormData = reactive<OAuthClientTable>({});
const submitLoading = ref(false);
const createdSecret = ref("");
const createdClientId = ref("");

const formRules = {
  name: [{ required: true, message: "请输入应用名称", trigger: "blur" }],
};

function handleOpenDialog(type: string, id?: number) {
  createdSecret.value = "";
  createdClientId.value = "";
  if (type === "create") {
    dialogVisible.type = "create";
    dialogVisible.title = "新增OAuth客户端";
    dialogVisible.visible = true;
    formData.name = "";
    formData.redirect_uris = [""];
    formData.granted_scopes = "openid,profile";
    formData.description = "";
    formData.tenant_id = "";
    formData.expires_time = "";
  } else if (type === "detail") {
    dialogVisible.type = "detail";
    dialogVisible.title = "OAuth客户端详情";
    dialogVisible.visible = true;
    loadDetail(id!);
  } else if (type === "update") {
    dialogVisible.type = "update";
    dialogVisible.title = "编辑OAuth客户端";
    dialogVisible.visible = true;
    loadDetail(id!);
  }
}

async function loadDetail(id: number) {
  try {
    const res = await OAuthAPI.detail(id);
    const item = res.data?.data;
    if (item) {
      Object.assign(detailFormData, item);
      if (dialogVisible.type === "update") {
        formData.name = item.name || "";
        formData.description = item.description || "";
        formData.granted_scopes = item.granted_scopes || "openid,profile";
        formData.tenant_id = item.tenant_id || "";
        formData.expires_time = item.expires_time || "";
        try {
          formData.redirect_uris =
            item.redirect_uris_parsed || JSON.parse(item.redirect_uris || "[]");
          if (formData.redirect_uris.length === 0) formData.redirect_uris = [""];
        } catch {
          formData.redirect_uris = [""];
        }
      }
    }
  } catch {
    // handled
  }
}

function handleCloseDialog() {
  dialogVisible.visible = false;
  createdSecret.value = "";
  createdClientId.value = "";
}

async function handleSubmit() {
  const valid = await formRef.value?.validate().catch(() => false);
  if (!valid) return;

  submitLoading.value = true;
  try {
    if (dialogVisible.type === "create") {
      const res = await OAuthAPI.create(formData);
      createdSecret.value = res.data?.data?.client_secret || "";
      createdClientId.value = res.data?.data?.client_id || "";
      ElMessage.success("创建成功");
      loadingData();
    } else if (dialogVisible.type === "update") {
      await OAuthAPI.update(detailFormData.id!, formData);
      ElMessage.success("修改成功");
      loadingData();
      handleCloseDialog();
    }
  } finally {
    submitLoading.value = false;
  }
}

function addRedirectUri() {
  formData.redirect_uris!.push("");
}

function removeRedirectUri(idx: number) {
  formData.redirect_uris!.splice(idx, 1);
}

const redirectUrisText = computed(() => {
  try {
    const uris = JSON.parse(detailFormData.redirect_uris || "[]");
    return (uris as string[]).join("\n") || "无限制";
  } catch {
    return detailFormData.redirect_uris || "无限制";
  }
});

// ===== 重置密钥 =====
const resetSecretVisible = ref(false);
const resetSecretLoading = ref(false);
let resetSecretId = 0;

function handleResetSecret(id: number) {
  resetSecretId = id;
  resetSecretVisible.value = true;
}

async function confirmResetSecret() {
  resetSecretLoading.value = true;
  try {
    const res = await OAuthAPI.resetSecret(resetSecretId);
    resetSecretVisible.value = false;
    ElMessage.success("密钥已重置");
    ElMessageBox.alert(
      `新Client Secret: ${res.data?.data?.client_secret}\n\n请立即保存，关闭后将无法再次查看。`,
      "密钥重置成功",
      { confirmButtonText: "已保存", type: "warning", dangerouslyUseHTMLString: false }
    );
  } finally {
    resetSecretLoading.value = false;
  }
}
</script>
