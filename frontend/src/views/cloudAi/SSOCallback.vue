<template>
  <div class="sso-callback">
    <el-icon class="is-loading" :size="32" color="#409eff"><Loading /></el-icon>
    <p>认证成功，正在通知源窗口...</p>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from "vue";
import { Loading } from "@element-plus/icons-vue";

defineOptions({ name: "SSOCallback" });

onMounted(() => {
  // 通知打开此窗口的父窗口（SSOPage）：认证成功
  if (window.opener && !window.opener.closed) {
    window.opener.postMessage({ type: "SSO_AUTH_SUCCESS" }, window.location.origin);
  }

  // 延迟关闭当前窗口
  setTimeout(() => {
    window.close();
  }, 1000);
});
</script>

<style scoped>
.sso-callback {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  gap: 16px;
  background: #f5f7fa;
  color: #606266;
  font-size: 15px;
}
</style>
