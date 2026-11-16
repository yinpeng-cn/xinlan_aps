<template>
  <div class="oauth-auth-page">
    <div class="oauth-auth-card">
      <div class="oauth-auth-logo">
        <el-icon :size="48" color="#409eff"><Link /></el-icon>
      </div>
      <h2 class="oauth-auth-title">授权确认</h2>
      <p class="oauth-auth-desc">
        第三方应用
        <strong>{{ clientName }}</strong>
        请求获取以下权限：
      </p>

      <div class="oauth-scopes">
        <div class="oauth-scope-item">
          <el-icon color="#67c23a"><Check /></el-icon>
          <span>获取你的身份信息（用户名、租户）</span>
        </div>
        <div v-if="scopeList.includes('profile')" class="oauth-scope-item">
          <el-icon color="#67c23a"><Check /></el-icon>
          <span>获取你的真实姓名</span>
        </div>
        <div v-if="scopeList.includes('email')" class="oauth-scope-item">
          <el-icon color="#67c23a"><Check /></el-icon>
          <span>获取你的邮箱地址</span>
        </div>
      </div>

      <div v-if="loading" class="oauth-auth-loading">
        <el-icon class="is-loading" :size="20"><Loading /></el-icon>
        <span>正在处理...</span>
      </div>

      <div v-if="errorMsg" class="oauth-auth-error">
        <el-icon :size="16" color="#f56c6c"><WarningFilled /></el-icon>
        <span>{{ errorMsg }}</span>
      </div>

      <div class="oauth-auth-actions">
        <el-button size="large" @click="handleReject">拒绝</el-button>
        <el-button type="primary" size="large" :loading="loading" @click="handleApprove">
          同意授权
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Link, Check, Loading, WarningFilled } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import OAuthAPI from "@/api/module_system/oauth";
import { Auth } from "@/utils/auth";
import request from "@/utils/request";

defineOptions({ name: "OAuthAuthorize" });

const route = useRoute();
const router = useRouter();

const clientName = ref("未知应用");
const loading = ref(false);
const errorMsg = ref("");
const scopeList = ref<string[]>([]);

// 从路由参数中获取授权请求参数
const clientId = (route.query.client_id as string) || "";
const redirectUri = (route.query.redirect_uri as string) || "";
const responseType = (route.query.response_type as string) || "code";
const scope = (route.query.scope as string) || "openid,profile";
const stateVal = (route.query.state as string) || "";
const codeChallenge = (route.query.code_challenge as string) || "";
const codeChallengeMethod = (route.query.code_challenge_method as string) || "";

onMounted(async () => {
  // 检查是否已登录
  if (!Auth.isLoggedIn()) {
    router.replace(`/login?redirect=${encodeURIComponent(route.fullPath)}`);
    return;
  }
  // 从后端获取客户端名称和授权范围
  if (clientId) {
    try {
      const res = await OAuthAPI.clientInfo(clientId);
      if (res.data?.data?.name) {
        clientName.value = res.data.data.name;
      }
      const scopes = (res.data?.data?.granted_scopes || scope).split(",").map((s: string) => s.trim()).filter(Boolean);
      scopeList.value = scopes;
    } catch {
      // 静默失败，使用默认值
    }
  }
});

async function handleApprove() {
  if (!clientId || !redirectUri) {
    errorMsg.value = "缺少必要参数（client_id 或 redirect_uri）";
    return;
  }

  loading.value = true;
  errorMsg.value = "";
  try {
    const res = await OAuthAPI.authorize({
      client_id: clientId,
      redirect_uri: redirectUri,
      response_type: responseType,
      scope,
      state: stateVal,
      code_challenge: codeChallenge || undefined,
      code_challenge_method: codeChallengeMethod || undefined,
    });

    if (res.data?.data?.redirect_url) {
      // 重定向回外部系统
      window.location.href = res.data.data.redirect_url;
    } else {
      errorMsg.value = "授权返回数据异常";
    }
  } catch (err: any) {
    errorMsg.value = err?.msg || err?.message || "授权失败";
  } finally {
    loading.value = false;
  }
}

function handleReject() {
  // 拒绝后跳转回指定页面或首页
  ElMessage.info("已拒绝授权");
  if (redirectUri) {
    // 如果外部系统提供了错误回调，可重定向回去携带错误信息
    const sep = redirectUri.includes("?") ? "&" : "?";
    // 只允许跳转到有效的 URL，防止开放重定向
    if (redirectUri.startsWith("https://") || redirectUri.startsWith("http://")) {
      window.location.href = `${redirectUri}${sep}error=access_denied&state=${stateVal}`;
    } else {
      router.push("/");
    }
  }
}
</script>

<style scoped>
.oauth-auth-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background: #f5f7fa;
  padding: 20px;
}
.oauth-auth-card {
  width: 440px;
  max-width: 100%;
  background: #fff;
  border-radius: 12px;
  padding: 40px 36px;
  text-align: center;
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.08);
}
.oauth-auth-logo {
  margin-bottom: 16px;
}
.oauth-auth-title {
  font-size: 22px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 8px;
}
.oauth-auth-desc {
  font-size: 14px;
  color: #606266;
  margin: 0 0 24px;
  line-height: 1.6;
}
.oauth-scopes {
  text-align: left;
  background: #f5f7fa;
  border-radius: 8px;
  padding: 16px 20px;
  margin-bottom: 24px;
}
.oauth-scope-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #606266;
}
.oauth-auth-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-bottom: 16px;
  color: #909399;
  font-size: 14px;
}
.oauth-auth-error {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-bottom: 16px;
  padding: 8px 12px;
  background: #fef0f0;
  border-radius: 6px;
  font-size: 13px;
  color: #f56c6c;
}
.oauth-auth-actions {
  display: flex;
  gap: 12px;
  justify-content: center;
}
.oauth-auth-actions .el-button {
  min-width: 120px;
}
</style>
