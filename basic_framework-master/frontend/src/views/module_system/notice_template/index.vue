<!-- 通知模板管理 -->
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
        <el-form-item prop="name" label="模板名称">
          <el-input v-model="queryFormData.name" placeholder="请输入模板名称" clearable />
        </el-form-item>
        <el-form-item prop="type" label="模板类型">
          <el-select
            v-model="queryFormData.type"
            placeholder="请选择模板类型"
            style="width: 167.5px"
            clearable
          >
            <el-option value="email" label="邮箱" />
            <el-option value="sms" label="短信" />
            <el-option value="general" label="通用" />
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
        <el-form-item v-if="isExpand" prop="created_time" label="创建时间">
          <DatePicker v-model="dateRange" @update:model-value="handleDateRangeChange" />
        </el-form-item>
        <el-form-item class="search-buttons">
          <el-button
            v-hasPerm="['module_system:notice_template:query']"
            type="primary"
            icon="search"
            native-type="submit"
          >
            查询
          </el-button>
          <el-button
            v-hasPerm="['module_system:notice_template:query']"
            icon="refresh"
            @click="handleResetQuery"
          >
            重置
          </el-button>
          <template v-if="isExpandable">
            <el-link class="ml-3" type="primary" underline="never" @click="isExpand = !isExpand">
              {{ isExpand ? "收起" : "展开" }}
              <el-icon>
                <template v-if="isExpand">
                  <ArrowUp />
                </template>
                <template v-else>
                  <ArrowDown />
                </template>
              </el-icon>
            </el-link>
          </template>
        </el-form-item>
      </el-form>
    </div>

    <!-- 内容区域 -->
    <el-card class="data-table">
      <template #header>
        <div class="card-header">
          <span>通知模板列表</span>
        </div>
      </template>

      <!-- 功能区域 -->
      <div class="data-table__toolbar">
        <div class="data-table__toolbar--left">
          <el-row :gutter="10">
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:notice_template:create']"
                type="success"
                icon="plus"
                @click="handleOpenDialog('create')"
              >
                新增
              </el-button>
            </el-col>
            <el-col :span="1.5">
              <el-button
                v-hasPerm="['module_system:notice_template:patch']"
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
                v-hasPerm="['module_system:notice_template:patch']"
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
                v-hasPerm="['module_system:notice_template:delete']"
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
          <el-row :gutter="10">
            <el-col :span="1.5">
              <el-tooltip content="刷新">
                <el-button
                  v-hasPerm="['module_system:notice_template:query']"
                  type="primary"
                  icon="refresh"
                  circle
                  @click="handleRefresh"
                />
              </el-tooltip>
            </el-col>
            <el-col :span="1.5">
              <el-dropdown v-hasPerm="['module_system:notice_template:query']" trigger="click">
                <el-button type="default" icon="operation" circle />
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-for="column in tableColumns"
                      :key="column.prop"
                      :command="column"
                    >
                      <el-checkbox v-model="column.show">{{ column.label }}</el-checkbox>
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </el-col>
          </el-row>
        </div>
      </div>

      <!-- 表格区域 -->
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
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'selection')?.show"
          type="selection"
          min-width="55"
          align="center"
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'index')?.show"
          type="index"
          fixed
          label="序号"
          min-width="60"
        >
          <template #default="scope">
            {{ (queryFormData.page_no - 1) * queryFormData.page_size + scope.$index + 1 }}
          </template>
        </el-table-column>
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'name')?.show"
          key="name"
          label="模板名称"
          prop="name"
          min-width="140"
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'type')?.show"
          key="type"
          label="模板类型"
          prop="type"
          min-width="100"
        >
          <template #default="scope">
            <el-tag v-if="scope.row.type === 'email'" type="primary">邮箱</el-tag>
            <el-tag v-else-if="scope.row.type === 'sms'" type="warning">短信</el-tag>
            <el-tag v-else type="success">通用</el-tag>
          </template>
        </el-table-column>
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'title')?.show"
          key="title"
          label="模板标题"
          prop="title"
          min-width="160"
          show-overflow-tooltip
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'content')?.show"
          key="content"
          label="模板内容"
          prop="content"
          min-width="200"
          show-overflow-tooltip
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'description')?.show"
          key="description"
          label="描述"
          prop="description"
          min-width="120"
          show-overflow-tooltip
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'status')?.show"
          key="status"
          label="状态"
          prop="status"
          min-width="80"
        >
          <template #default="scope">
            <el-switch
              v-if="scope.row.status !== undefined"
              v-permission="['module_system:notice_template:patch']"
              :model-value="scope.row.status === '0'"
              inline-prompt
              active-text="启"
              inactive-text="停"
              @click="handleBatchSetAvailable(scope.row.status === '0' ? '1' : '0', [scope.row.id!])"
            />
            <el-tag v-else :type="scope.row.status === '0' ? 'success' : 'danger'">
              {{ scope.row.status === '0' ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'created_time')?.show"
          key="created_time"
          label="创建时间"
          prop="created_time"
          min-width="180"
          sortable
        />
        <el-table-column
          v-if="tableColumns.find((col) => col.prop === 'operation')?.show"
          fixed="right"
          label="操作"
          align="center"
          min-width="200"
        >
          <template #default="scope">
            <el-button
              v-hasPerm="['module_system:notice_template:detail']"
              type="info"
              size="small"
              link
              icon="document"
              @click="handleOpenDialog('detail', scope.row.id)"
            >
              详情
            </el-button>
            <el-button
              v-hasPerm="['module_system:notice_template:update']"
              type="primary"
              size="small"
              link
              icon="edit"
              @click="handleOpenDialog('update', scope.row.id)"
            >
              编辑
            </el-button>
            <el-button
              v-hasPerm="['module_system:notice_template:delete']"
              type="danger"
              size="small"
              link
              icon="delete"
              @click="handleDelete([scope.row.id!])"
            >
              删除
            </el-button>
            <el-button
              v-if="scope.row.type === 'email'"
              v-hasPerm="['module_system:notice_template:query']"
              type="success"
              size="small"
              link
              icon="message"
              @click="handleOpenSendTest(scope.row.id, 'email')"
            >
              测试发送
            </el-button>
            <el-button
              v-if="scope.row.type === 'sms'"
              v-hasPerm="['module_system:notice_template:query']"
              type="success"
              size="small"
              link
              icon="message"
              @click="handleOpenSendTest(scope.row.id, 'sms')"
            >
              测试发送
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页区域 -->
      <template #footer>
        <pagination
          v-model:total="total"
          v-model:page="queryFormData.page_no"
          v-model:limit="queryFormData.page_size"
          @pagination="loadingData"
        />
      </template>
    </el-card>

    <!-- 弹窗区域 -->
    <el-dialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      :width="dialogVisible.type === 'detail' ? '700px' : '700px'"
      @close="handleCloseDialog"
    >
      <!-- 详情 -->
      <template v-if="dialogVisible.type === 'detail'">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="模板名称" :span="1">
            {{ detailFormData.name }}
          </el-descriptions-item>
          <el-descriptions-item label="模板类型" :span="1">
            <el-tag v-if="detailFormData.type === 'email'" type="primary">邮箱</el-tag>
            <el-tag v-else-if="detailFormData.type === 'sms'" type="warning">短信</el-tag>
            <el-tag v-else type="success">通用</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="模板标题" :span="2">
            {{ detailFormData.title }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type !== 'sms'" label="邮件主题" :span="2">
            {{ detailFormData.title }}
          </el-descriptions-item>
          <el-descriptions-item label="模板内容" :span="2">
            <pre style="white-space: pre-wrap; word-break: break-all; max-height: 200px; overflow-y: auto;">{{ detailFormData.content }}</pre>
          </el-descriptions-item>
          <el-descriptions-item label="状态" :span="1">
            <el-tag :type="detailFormData.status === '0' ? 'success' : 'danger'">
              {{ detailFormData.status === '0' ? '启用' : '停用' }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="描述" :span="1">
            {{ detailFormData.description }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'email'" label="SMTP地址" :span="1">
            {{ detailFormData.smtp_host || '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'email'" label="SMTP端口" :span="1">
            {{ detailFormData.smtp_port || '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'email'" label="发件人邮箱" :span="1">
            {{ detailFormData.smtp_sender || '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'email'" label="SSL" :span="1">
            <el-tag :type="detailFormData.smtp_ssl ? 'success' : 'info'">{{ detailFormData.smtp_ssl ? '是' : '否' }}</el-tag>
          </el-descriptions-item>
          <!-- 短信配置 -->
          <el-descriptions-item v-if="detailFormData.type === 'sms'" label="AccessKey ID" :span="1">
            {{ detailFormData.sms_access_key_id || '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'sms'" label="AccessKey Secret" :span="1">
            {{ detailFormData.sms_access_key_secret ? '******' : '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'sms'" label="签名名称" :span="1">
            {{ detailFormData.sms_sign_name || '-' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="detailFormData.type === 'sms'" label="模板CODE" :span="1">
            {{ detailFormData.sms_template_code || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="创建时间" :span="1">
            {{ detailFormData.created_time }}
          </el-descriptions-item>
          <el-descriptions-item label="更新时间" :span="1">
            {{ detailFormData.updated_time }}
          </el-descriptions-item>
        </el-descriptions>
      </template>
      <!-- 新增、编辑表单 -->
      <template v-else>
        <el-form
          ref="dataFormRef"
          :model="formData"
          :rules="rules"
          label-suffix=":"
          label-width="auto"
          label-position="right"
        >
          <el-form-item label="模板名称" prop="name">
            <el-input v-model="formData.name" placeholder="请输入模板名称(key)" :maxlength="64" />
          </el-form-item>
          <el-form-item label="模板类型" prop="type">
            <el-radio-group v-model="formData.type">
              <el-radio value="email">邮箱</el-radio>
              <el-radio value="sms">短信</el-radio>
              <el-radio value="general">通用</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="模板标题" prop="title">
            <el-input v-model="formData.title" placeholder="请输入模板标题/主题" :maxlength="128" />
          </el-form-item>
          <!-- SMTP配置（仅email类型） -->
          <template v-if="formData.type === 'email'">
            <el-divider content-position="left">SMTP 配置</el-divider>
            <el-form-item label="SMTP地址" prop="smtp_host">
              <el-input v-model="formData.smtp_host" placeholder="smtp.qq.com" :maxlength="64" />
            </el-form-item>
            <el-row :gutter="20">
              <el-col :span="12">
                <el-form-item label="SMTP端口" prop="smtp_port">
                  <el-input-number v-model.number="formData.smtp_port" :min="1" :max="65535" style="width:100%" />
                </el-form-item>
              </el-col>
              <el-col :span="12">
                <el-form-item label="SSL" prop="smtp_ssl">
                  <el-switch v-model="formData.smtp_ssl" active-text="是" inactive-text="否" />
                </el-form-item>
              </el-col>
            </el-row>
            <el-form-item label="发件人邮箱" prop="smtp_sender">
              <el-input v-model="formData.smtp_sender" placeholder="xxx@qq.com" :maxlength="64" />
            </el-form-item>
            <el-form-item label="发件人授权码" prop="smtp_passcode">
              <el-input v-model="formData.smtp_passcode" type="password" show-password placeholder="QQ邮箱->设置->帐户->生成授权码" :maxlength="128" />
            </el-form-item>
          </template>
          <!-- 阿里云短信配置（仅sms类型） -->
          <template v-if="formData.type === 'sms'">
            <el-divider content-position="left">阿里云短信配置</el-divider>
            <el-form-item label="AccessKey ID" prop="sms_access_key_id">
              <el-input v-model="formData.sms_access_key_id" placeholder="阿里云AccessKey ID" :maxlength="128" />
            </el-form-item>
            <el-form-item label="AccessKey Secret" prop="sms_access_key_secret">
              <el-input v-model="formData.sms_access_key_secret" type="password" show-password placeholder="阿里云AccessKey Secret" :maxlength="128" />
            </el-form-item>
            <el-form-item label="签名名称" prop="sms_sign_name">
              <el-input v-model="formData.sms_sign_name" placeholder="短信签名名称，需在阿里云控制台配置" :maxlength="64" />
            </el-form-item>
            <el-form-item label="模板CODE" prop="sms_template_code">
              <el-input v-model="formData.sms_template_code" placeholder="阿里云短信模板CODE，如SMS_123456789" :maxlength="64" />
            </el-form-item>
          </template>
          <el-form-item label="模板内容" prop="content">
            <el-input
              v-model="formData.content"
              type="textarea"
              :rows="8"
              placeholder="请输入模板内容，支持{{variable}}变量替换，如：您好{{username}}，您的验证码是{{code}}"
              :maxlength="2000"
              show-word-limit
            />
          </el-form-item>
          <el-form-item label="状态" prop="status">
            <el-radio-group v-model="formData.status">
              <el-radio value="0">启用</el-radio>
              <el-radio value="1">停用</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="描述" prop="description">
            <el-input
              v-model="formData.description"
              type="textarea"
              :rows="3"
              :maxlength="255"
              show-word-limit
              placeholder="请输入描述"
            />
          </el-form-item>
        </el-form>
      </template>

      <template #footer>
        <div class="dialog-footer">
          <el-button @click="handleCloseDialog">取消</el-button>
          <el-button
            v-if="dialogVisible.type !== 'detail'"
            v-hasPerm="['module_system:notice_template:create']"
            type="primary"
            @click="handleSubmit"
          >
            确定
          </el-button>
          <el-button
            v-else
            v-hasPerm="['module_system:notice_template:detail']"
            type="primary"
            @click="handleCloseDialog"
          >
            确定
          </el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 测试发送弹窗 -->
    <el-dialog
      v-model="sendTestDialog.visible"
      :title="sendTestDialog.isSms ? '发送测试短信' : '发送测试邮件'"
      :width="'500px'"
      @close="handleCloseSendTest"
    >
      <el-form ref="sendTestFormRef" :model="sendTestForm" :rules="sendTestRules" label-suffix=":" label-width="auto" label-position="right">
        <el-form-item :label="sendTestDialog.isSms ? '收件人手机号' : '收件人'" prop="toEmailsText">
          <el-input
            v-model="sendTestForm.toEmailsText"
            type="textarea"
            :rows="2"
            :placeholder="sendTestDialog.isSms ? '多个手机号用逗号分隔，如：13800138000,13900139000' : '多个邮箱用逗号分隔，如：user1@qq.com,user2@163.com'"
          />
        </el-form-item>
        <el-form-item label="模板变量" prop="variables">
          <el-input
            v-model="sendTestForm.variablesText"
            type="textarea"
            :rows="3"
            placeholder='JSON格式，如：{"code":"123456", "username":"张三"}（可选）'
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="dialog-footer">
          <el-button @click="handleCloseSendTest">取消</el-button>
          <el-button type="primary" :loading="sendTestLoading" @click="handleSendTest">发送</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "NoticeTemplate",
  inheritAttrs: false,
});

import NoticeTemplateAPI, {
  NoticeTemplateTable,
  NoticeTemplateForm,
  NoticeTemplatePageQuery,
  SendTestEmailForm,
  SendTestSmsForm,
} from "@/api/module_system/noticeTemplate";
import { formatToDateTime } from "@/utils/dateUtil";
import { ElMessage, ElMessageBox } from "element-plus";

const queryFormRef = ref();
const dataFormRef = ref();
const dataTableRef = ref();
const total = ref(0);
const selectIds = ref<number[]>([]);
const loading = ref(false);

const isExpand = ref(false);
const isExpandable = ref(true);

// 分页表单
const pageTableData = ref<NoticeTemplateTable[]>([]);

// 表格列配置
const tableColumns = ref([
  { prop: "selection", label: "选择框", show: true },
  { prop: "index", label: "序号", show: true },
  { prop: "name", label: "模板名称", show: true },
  { prop: "type", label: "模板类型", show: true },
  { prop: "title", label: "模板标题", show: true },
  { prop: "content", label: "模板内容", show: true },
  { prop: "description", label: "描述", show: true },
  { prop: "status", label: "状态", show: true },
  { prop: "created_time", label: "创建时间", show: true },
  { prop: "operation", label: "操作", show: true },
]);

// 详情表单
const detailFormData = ref<NoticeTemplateTable>({} as NoticeTemplateTable);

// 分页查询参数
const queryFormData = reactive<NoticeTemplatePageQuery>({
  page_no: 1,
  page_size: 10,
  name: undefined,
  type: undefined,
  status: undefined,
  created_time: undefined,
});

// 编辑表单
const formData = reactive<NoticeTemplateForm>({
  id: undefined,
  name: "",
  type: "email",
  title: "",
  content: "",
  status: "0",
  description: "",
  smtp_host: "",
  smtp_port: 465,
  smtp_sender: "",
  smtp_passcode: "",
  smtp_ssl: true,
  sms_access_key_id: "",
  sms_access_key_secret: "",
  sms_sign_name: "",
  sms_template_code: "",
});

// 弹窗状态
const dialogVisible = reactive({
  title: "",
  visible: false,
  type: "create" as "create" | "update" | "detail",
});

// 表单验证规则
const rules = reactive({
  name: [{ required: true, message: "请输入模板名称", trigger: "blur" }],
  title: [{ required: true, message: "请输入模板标题", trigger: "blur" }],
  content: [{ required: true, message: "请输入模板内容", trigger: "blur" }],
});

// 日期范围临时变量
const dateRange = ref<[Date, Date] | []>([]);

// 处理日期范围变化
function handleDateRangeChange(range: [Date, Date]) {
  dateRange.value = range;
  if (range && range.length === 2) {
    queryFormData.created_time = [formatToDateTime(range[0]), formatToDateTime(range[1])];
  } else {
    queryFormData.created_time = undefined;
  }
}

// 列表刷新
async function handleRefresh() {
  await loadingData();
}

// 加载表格数据
async function loadingData() {
  loading.value = true;
  try {
    const response = await NoticeTemplateAPI.list(queryFormData);
    pageTableData.value = response.data.data.items;
    total.value = response.data.data.total;
  } catch (error: any) {
    console.error(error);
  } finally {
    loading.value = false;
  }
}

// 查询（重置页码后获取数据）
async function handleQuery() {
  queryFormData.page_no = 1;
  loadingData();
}

// 重置查询
async function handleResetQuery() {
  queryFormRef.value.resetFields();
  queryFormData.page_no = 1;
  dateRange.value = [];
  queryFormData.created_time = undefined;
  loadingData();
}

// 定义初始表单数据常量
const initialFormData: NoticeTemplateForm = {
  id: undefined,
  name: "",
  type: "email",
  title: "",
  content: "",
  status: "0",
  description: "",
  smtp_host: "",
  smtp_port: 465,
  smtp_sender: "",
  smtp_passcode: "",
  smtp_ssl: true,
  sms_access_key_id: "",
  sms_access_key_secret: "",
  sms_sign_name: "",
  sms_template_code: "",
};

// 重置表单
async function resetForm() {
  if (dataFormRef.value) {
    dataFormRef.value.resetFields();
    dataFormRef.value.clearValidate();
  }
  Object.assign(formData, initialFormData);
}

// 行复选框选中项变化
async function handleSelectionChange(selection: any) {
  selectIds.value = selection.map((item: any) => item.id);
}

// 批量启用/停用
async function handleBatchSetAvailable(status: string, ids?: number[]) {
  const targetIds = ids || selectIds.value;
  if (targetIds.length === 0) {
    ElMessage.warning("请先选择数据");
    return;
  }
  const actionText = status === "0" ? "启用" : "停用";
  try {
    await ElMessageBox.confirm(`确认${actionText}选中的通知模板？`, "提示", {
      confirmButtonText: "确定",
      cancelButtonText: "取消",
      type: "warning",
    });
    await NoticeTemplateAPI.batchSetAvailable({ ids: targetIds, status });
    ElMessage.success(`${actionText}成功`);
    await loadingData();
  } catch (error: any) {
    if (error !== "cancel") {
      console.error(error);
    }
  }
}

// 关闭弹窗
async function handleCloseDialog() {
  dialogVisible.visible = false;
  resetForm();
}

// 打开弹窗
async function handleOpenDialog(type: "create" | "update" | "detail", id?: number) {
  dialogVisible.type = type;
  if (id) {
    const response = await NoticeTemplateAPI.detail(id);
    if (type === "detail") {
      dialogVisible.title = "通知模板详情";
      Object.assign(detailFormData.value, response.data.data);
    } else if (type === "update") {
      dialogVisible.title = "修改通知模板";
      Object.assign(formData, response.data.data);
    }
  } else {
    dialogVisible.title = "新增通知模板";
    formData.id = undefined;
  }
  dialogVisible.visible = true;
}

// 新增、编辑提交
async function handleSubmit() {
  dataFormRef.value.validate(async (valid: any) => {
    if (valid) {
      loading.value = true;
      const id = formData.id;
      if (id) {
        try {
          await NoticeTemplateAPI.update(id, formData);
          dialogVisible.visible = false;
          resetForm();
          handleResetQuery();
          ElMessage.success("修改成功");
        } catch (error: any) {
          console.error(error);
        } finally {
          loading.value = false;
        }
      } else {
        try {
          await NoticeTemplateAPI.create(formData);
          dialogVisible.visible = false;
          resetForm();
          handleResetQuery();
          ElMessage.success("创建成功");
        } catch (error: any) {
          console.error(error);
        } finally {
          loading.value = false;
        }
      }
    }
  });
}

// 测试发送弹窗状态
const sendTestDialog = reactive({
  visible: false,
  templateId: 0 as number,
  isSms: false,
});

const sendTestFormRef = ref();
const sendTestLoading = ref(false);

const sendTestForm = reactive({
  toEmailsText: "",
  variablesText: "",
});

const sendTestRules = reactive({
  toEmailsText: [{ required: true, message: "请输入收件人邮箱", trigger: "blur" }],
});

// 打开测试发送弹窗
async function handleOpenSendTest(id: number, type: string) {
  sendTestDialog.templateId = id;
  sendTestDialog.isSms = type === "sms";
  sendTestForm.toEmailsText = "";
  sendTestForm.variablesText = "";
  sendTestDialog.visible = true;
}

// 关闭测试发送弹窗
async function handleCloseSendTest() {
  sendTestDialog.visible = false;
  sendTestForm.toEmailsText = "";
  sendTestForm.variablesText = "";
  sendTestLoading.value = false;
}

// 执行发送测试
async function handleSendTest() {
  sendTestFormRef.value.validate(async (valid: any) => {
    if (!valid) return;
    sendTestLoading.value = true;
    try {
      const items = sendTestForm.toEmailsText
        .split(/[,;，；]/)
        .map((s: string) => s.trim())
        .filter((s: string) => s.length > 0);
      if (items.length === 0) {
        ElMessage.warning("请输入有效的" + (sendTestDialog.isSms ? "手机号" : "收件人邮箱"));
        return;
      }
      let variables: Record<string, string | number> | undefined;
      if (sendTestForm.variablesText.trim()) {
        try {
          variables = JSON.parse(sendTestForm.variablesText.trim());
        } catch {
          ElMessage.warning("模板变量格式错误，请输入有效的JSON");
          return;
        }
      }
      if (sendTestDialog.isSms) {
        const body: SendTestSmsForm = { phone_numbers: items, variables };
        await NoticeTemplateAPI.sendTestSms(sendTestDialog.templateId, body);
        ElMessage.success("测试短信发送成功");
      } else {
        const body: SendTestEmailForm = { to_emails: items, variables };
        await NoticeTemplateAPI.sendTest(sendTestDialog.templateId, body);
        ElMessage.success("测试邮件发送成功");
      }
      handleCloseSendTest();
    } catch (error: any) {
      console.error(error);
    } finally {
      sendTestLoading.value = false;
    }
  });
}

// 删除
async function handleDelete(ids: number[]) {
  if (ids.length === 0) {
    ElMessage.warning("请先选择数据");
    return;
  }
  try {
    await ElMessageBox.confirm("确认删除选中的通知模板？", "提示", {
      confirmButtonText: "确定",
      cancelButtonText: "取消",
      type: "warning",
    });
    await NoticeTemplateAPI.delete(ids);
    ElMessage.success("删除成功");
    await loadingData();
  } catch (error: any) {
    if (error !== "cancel") {
      console.error(error);
    }
  }
}

// 初始化
onMounted(() => {
  loadingData();
});
</script>
