<template>
  <div class="app-container">
    <el-card shadow="never">
      <template #header>AI统一接口测试</template>
      <el-form label-width="120px">
        <el-form-item label="认证方式">
          <el-radio-group v-model="authMode" @change="onAuthModeChange">
            <el-radio value="token">X-AI-Token（外部应用）</el-radio>
            <el-radio value="jwt">JWT（Bearer Token）</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="Token" required>
          <el-input v-model="token" :placeholder="authMode === 'token' ? '输入调用方 Token' : '输入JWT Token（从auth/token接口获取）'" />
        </el-form-item>
        <el-form-item label="租户" v-if="authMode === 'token'">
          <el-select v-model="tenantId" filterable clearable placeholder="输入租户名称选择" style="width: 100%" @change="onTenantChange">
            <el-option v-for="item in tenantOptions" :key="tenantValue(item)" :label="tenantOptionLabel(item)" :value="tenantValue(item)" />
          </el-select>
        </el-form-item>
        <el-form-item label="功能编码" required>
          <el-select v-model="functionCode" filterable allow-create default-first-option placeholder="请先选择租户，或手动输入" style="width: 100%">
            <el-option v-for="item in functionCodeOptions" :key="item" :label="item" :value="item" />
          </el-select>
          <div style="color: #909399; font-size: 12px; margin-top: 4px;">选择租户后自动加载已配置的功能编码，也支持手动输入</div>
        </el-form-item>
        <el-form-item label="输入参数(JSON)">
          <el-input v-model="inputJson" type="textarea" :rows="4" placeholder='{"prompt": "Hello"}' />
        </el-form-item>
        <el-form-item label="选项(JSON)">
          <el-input v-model="optionsJson" type="textarea" :rows="3" placeholder='{"temperature": 0.7}' />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" @click.prevent="handleInvoke" :loading="invoking">提交调用</el-button>
          <el-button @click="clearResult">清除</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="mt-3">
      <template #header>调用结果</template>
      <div v-if="result">
        <el-tag :type="result.code === 0 ? 'success' : 'danger'" class="mb-2">
          {{ result.code === 0 ? '成功' : '失败' }}
        </el-tag>
        <pre class="result-pre">{{ JSON.stringify(result, null, 2) }}</pre>
      </div>
      <el-empty v-else description="暂无结果，请发起调用" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import request from "@/utils/request";
import TenantAPI from "@/api/module_system/tenant";
import TenantModelConfigAPI from "@/api/cloudAi/tenantModelConfig";
import { useUserStoreHook } from "@/store/modules/user.store";

const authMode = ref<"token" | "jwt">("token");
const token = ref("");
const tenantId = ref<string | undefined>();
const tenantOptions = ref<any[]>([]);
const functionCodeOptions = ref<string[]>([]);
const functionCode = ref("chat");
const inputJson = ref('{"prompt": "Hello, who are you?"}');
const optionsJson = ref('{"temperature": 0.7}');
const invoking = ref(false);
const result = ref<any>(null);

const API_PATH = "/cloud-ai/invoke";

function tenantValue(item: any) {
  return String(item.tenant_id ?? "");
}

function tenantOptionLabel(item: any) {
  return item.name || tenantValue(item);
}

async function fetchTenantOptions() {
  const res = await TenantAPI.listTenantAvailable();
  tenantOptions.value = res.data?.data || [];
  tenantId.value = tenantOptions.value[0] ? tenantValue(tenantOptions.value[0]) : undefined;
  if (tenantId.value) {
    await fetchFunctionCodes(tenantId.value);
  }
}

async function fetchFunctionCodes(tenantIdStr: string) {
  try {
    const res = await TenantModelConfigAPI.list({
      page_no: 1,
      page_size: 200,
      tenant_id: tenantIdStr,
    });
    const list = res.data?.data?.items || [];
    const codes = [...new Set(list.map((item: any) => item.function_code).filter(Boolean))] as string[];
    functionCodeOptions.value = codes;
    if (codes.length > 0) {
      functionCode.value = codes[0];
    } else {
      ElMessage.info("该租户暂无已配置的功能编码，请先进入「租户模型配置」菜单配置后再使用");
    }
  } catch {
    functionCodeOptions.value = [];
  }
}

function onTenantChange(val: string | undefined) {
  functionCodeOptions.value = [];
  if (val) {
    fetchFunctionCodes(val);
  }
}

async function handleInvoke() {
  if (!token.value) {
    ElMessage.warning("请输入Token");
    return;
  }
  invoking.value = true;
  result.value = null;
  try {
    let input: any;
    let options: any;
    try { input = JSON.parse(inputJson.value); } catch { input = { prompt: inputJson.value }; }
    try { options = JSON.parse(optionsJson.value); } catch { options = {}; }

    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (authMode.value === "token") {
      headers["X-AI-Token"] = token.value;
      if (tenantId.value) {
        headers["X-Tenant-Id"] = String(tenantId.value);
      }
    } else {
      // JWT模式：手填的Token直接作为Authorization头，租户由后端自动推导
      headers["Authorization"] = `Bearer ${token.value}`;
    }

    const res = await request({
      url: API_PATH,
      method: "post",
      data: {
        function_code: functionCode.value,
        tenant_id: authMode.value === "token" ? tenantId.value : undefined,
        input,
        options,
      },
      headers,
    });
    result.value = (res as any).data?.data ?? (res as any).data ?? res;
  } catch (e: any) {
    result.value = {
      code: "ERROR",
      message: e?.message || "请求失败",
      request_id: "",
    };
    if (e?.response?.data) {
      result.value = e.response.data;
    }
    ElMessage.error(result.value?.message || "调用失败");
  } finally {
    invoking.value = false;
  }
}

function onAuthModeChange(mode: string) {
  token.value = "";
  if (mode === "jwt") {
    // JWT模式：自动从已登录用户获取租户，加载已配置的功能编码
    const userStore = useUserStoreHook();
    const myTenantId = userStore.basicInfo?.tenant_id;
    if (myTenantId) {
      fetchFunctionCodes(myTenantId);
    } else {
      ElMessage.warning("切换JWT模式后，请先登录系统或手动输入功能编码");
    }
  }
}

function clearResult() {
  result.value = null;
}

onMounted(fetchTenantOptions);
</script>

<style scoped>
.result-pre {
  background: #f5f7fa;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  padding: 16px;
  max-height: 500px;
  overflow: auto;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
