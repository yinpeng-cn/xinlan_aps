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
        <el-button type="primary" size="large" :icon="UserFilled" @click="handleLogin">
          点击授权登录
        </el-button>
        <p class="sso-hint">点击后将打开新窗口进行登录，登录完成后请返回此页面</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Link, Loading, CircleCheckFilled, UserFilled } from "@element-plus/icons-vue";
import { Auth } from "@/utils/auth";

defineOptions({ name: "SSOPage" });

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const authSuccess = ref(false);

// 目标页面地址
const target = (route.query.target as string) || "/cloud-ai/recharge";

onMounted(() => {
  // 监听 postMessage（来自 SSOCallback 的回调通知）
  window.addEventListener("message", (event: MessageEvent) => {
    if (event.data?.type === "SSO_AUTH_SUCCESS") {
      authSuccess.value = true;
      // Token 已存好，跳转到目标页面
      setTimeout(() => {
        router.push(target).catch(() => {});
      }, 500);
    }
  });

  // 检查是否已有 token
  const token = Auth.getAccessToken();
  if (token) {
    // 已有 token，直接跳转
    loading.value = false;
    authSuccess.value = true;
    setTimeout(() => {
      router.push(target).catch(() => {});
    }, 500);
  } else {
    loading.value = false;
  }
});

function handleLogin() {
  const loginUrl = `${window.location.origin}/#/login?redirect=/sso-callback%3Ftarget%3D${encodeURIComponent(target)}`;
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
</style>
