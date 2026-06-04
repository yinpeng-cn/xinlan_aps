<template>
  <div class="sso-page">
    <div class="sso-card">
      <div class="sso-logo">
        <el-icon :size="48" color="#409eff"><Link /></el-icon>
      </div>
      <h2 class="sso-title">系统授权接入</h2>
      <p class="sso-desc">您正在通过第三方系统访问本平台，请先完成身份认证</p>

      <div v-if="loading" class="sso-loading">
        <el-icon class="is-loading" :size="24"><Loading /></el-icon>
        <span>正在验证登录状态...</span>
      </div>

      <div v-else-if="authSuccess" class="sso-success">
        <el-icon :size="40" color="#67c23a"><CircleCheckFilled /></el-icon>
        <p>认证成功，正在跳转...</p>
      </div>

      <div v-else class="sso-actions">
        <el-button
          v-if="!loading"
          type="primary"
          size="large"
          :icon="UserFilled"
          @click="handleLogin"
        >
          点击授权登录
        </el-button>
        <p class="sso-hint">点击后将打开新窗口进行登录，登录完成后请返回此页面</p>

        <div v-if="loginError" class="sso-error">
          <el-icon :size="16" color="#f56c6c"><WarningFilled /></el-icon>
          <span>{{ loginError }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  Link,
  Loading,
  CircleCheckFilled,
  UserFilled,
  WarningFilled,
} from "@element-plus/icons-vue";
import { Auth } from "@/utils/auth";
import request from "@/utils/request";

defineOptions({ name: "SSOPage" });

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const authSuccess = ref(false);
const loginError = ref("");

// 目标页面地址（基础路径）
const targetBase = (route.query.target as string) || "/cloud-ai/recharge";

// 目标页面完整路径（保留 embedded 参数，使嵌入模式在跳转后不丢失）
const targetUrl = computed(() => {
  if (route.query.embedded === "1") {
    const sep = targetBase.includes("?") ? "&" : "?";
    return `${targetBase}${sep}embedded=1`;
  }
  return targetBase;
});

onMounted(() => {
  // 监听 postMessage（来自 SSOCallback 的回调通知）
  window.addEventListener("message", ssoMessageHandler);

  // 检查是否已有 token
  const token = Auth.getAccessToken();
  if (token) {
    loading.value = false;
    authSuccess.value = true;
    setTimeout(() => {
      router.push(targetUrl.value).catch(() => {});
    }, 500);
  } else {
    loading.value = false;
  }
});

onUnmounted(() => {
  window.removeEventListener("message", ssoMessageHandler);
});

/** postMessage 消息处理器（提取为具名函数以支持清理） */
function ssoMessageHandler(event: MessageEvent) {
  // 安全校验：未配置白名单时仅允许同源消息
  const allowedOrigins = (import.meta as any).env?.VITE_SSO_ALLOWED_ORIGINS;
  if (allowedOrigins) {
    const origins = allowedOrigins.split(",").map((s: string) => s.trim());
    if (
      !origins.some((origin: string) => event.origin === origin || event.origin.endsWith(origin))
    ) {
      return;
    }
  } else if (event.origin !== window.location.origin) {
    return;
  }

  if (event.data?.type === "SSO_AUTH_SUCCESS") {
    authSuccess.value = true;
    setTimeout(() => {
      router.push(targetUrl.value).catch(() => {});
    }, 500);
  }

  // 外部系统直接传 SET_TOKEN，无需弹登录窗口
  if (event.data?.type === "SET_TOKEN") {
    Auth.setTokens(event.data.token, event.data.refreshToken || event.data.token, true);
    authSuccess.value = true;
    loading.value = false;
    setTimeout(() => {
      router.push(targetUrl.value).catch(() => {});
    }, 300);
  }

  // 外部系统直接传账号密码，免去弹登录窗口
  if (event.data?.type === "LOGIN") {
    handleSsoLogin(event.data.username, event.data.password);
  }
}

async function handleSsoLogin(username: string, password: string) {
  loginError.value = "";
  loading.value = true;
  try {
    const res = await request<any>({
      url: "/system/auth/sso-login",
      method: "post",
      data: { username, password, login_type: "password" },
    });

    if (res.data?.data?.access_token) {
      Auth.setTokens(
        res.data.data.access_token,
        res.data.data.refresh_token || res.data.data.access_token,
        true
      );
      authSuccess.value = true;
      setTimeout(() => {
        router.push(targetUrl.value).catch(() => {});
      }, 500);
    } else {
      loginError.value = "登录返回数据异常";
      loading.value = false;
    }
  } catch (err: any) {
    loginError.value = err?.msg || err?.message || "登录失败，请检查账号密码";
    loading.value = false;
  }
}

function handleLogin() {
  const loginUrl = `${window.location.origin}/#/login?redirect=/sso-callback%3Ftarget%3D${encodeURIComponent(targetBase)}`;
  window.open(loginUrl, "_blank", "width=800,height=700,menubar=no,toolbar=no,location=yes");
}
</script>

<style scoped>
.sso-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background: #f5f7fa;
  padding: 20px;
}
.sso-card {
  width: 420px;
  max-width: 100%;
  background: #fff;
  border-radius: 12px;
  padding: 48px 36px;
  text-align: center;
  box-shadow: 0 4px 24px rgba(0, 0, 0, 0.08);
}
.sso-logo {
  margin-bottom: 16px;
}
.sso-title {
  font-size: 22px;
  font-weight: 600;
  color: #303133;
  margin: 0 0 8px;
}
.sso-desc {
  font-size: 14px;
  color: #909399;
  margin: 0 0 32px;
}
.sso-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #909399;
  font-size: 14px;
  padding: 20px 0;
}
.sso-success {
  padding: 20px 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: #67c23a;
  font-size: 14px;
}
.sso-actions {
  padding: 8px 0;
}
.sso-hint {
  margin-top: 16px;
  font-size: 12px;
  color: #c0c4cc;
}
.sso-error {
  margin-top: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 13px;
  color: #f56c6c;
  padding: 8px 12px;
  background: #fef0f0;
  border-radius: 6px;
}
</style>
