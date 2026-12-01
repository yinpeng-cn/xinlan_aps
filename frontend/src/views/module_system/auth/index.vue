<template>
  <div class="auth-view" :style="{ '--login-background-url': `url(${loginBackgroundUrl})` }">
    <!-- 登录页主体 -->
    <div class="auth-view__wrapper">
      <!-- 左侧产品介绍区域 -->
      <section class="auth-feature">
        <h1 class="auth-feature__title">欢迎登录</h1>
      </section>

      <!-- 登录页主体容器 -->
      <section class="auth-panel">
        <!-- 组件切换 -->
        <transition name="fade-slide" mode="out-in">
          <component
            :is="formComponents[component]"
            v-model="component"
            v-model:preset-username="loginPreset.username"
            v-model:preset-password="loginPreset.password"
            class="auth-panel__form"
          />
        </transition>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useConfigStore } from "@/store";

const configStore = useConfigStore();

// 添加计算属性处理背景图片URL
const loginBackgroundUrl = computed(() => {
  return new URL("@/assets/images/bg.png", import.meta.url).href;
});

type LayoutMap = "login" | "register" | "resetPwd";

const component = ref<LayoutMap>("login");
const formComponents = {
  login: defineAsyncComponent(() => import("./components/Login.vue")),
  register: defineAsyncComponent(() => import("./components/Register.vue")),
  resetPwd: defineAsyncComponent(() => import("./components/ResetPwd.vue")),
};

// 预填登录信息
const loginPreset = reactive<{ username: string; password: string }>({
  username: "",
  password: "",
});

configStore.getConfig();
</script>

<style lang="scss" scoped>
.auth-view {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  padding: clamp(1rem, 3vw, 2rem);
  overflow: hidden;

  &::before {
    position: fixed;
    inset: 0;
    z-index: -2;
    content: "";
    background: var(--login-background-url) center/cover no-repeat;
  }
}

.auth-view__wrapper {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: clamp(1.5rem, 3vw, 3rem);
  align-items: stretch;
  padding: clamp(1.5rem, 2vw, 2.5rem);
}

.auth-feature {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: clamp(1.5rem, 3vw, 3rem);
  color: var(--el-text-color-primary);
  animation: featureFade 0.8s ease-out;
}

@media (max-width: 768px) {
  .auth-view {
    overflow-y: auto;
  }

  .auth-view__wrapper {
    display: block;
    padding: 1.25rem 0.75rem 1.75rem;
  }

  .auth-feature {
    display: none;
  }

  .auth-panel {
    width: 100%;
    margin-inline: 0;
    box-shadow:
      0 12px 32px rgba(22, 93, 255, 0.18),
      0 2px 8px rgba(22, 93, 255, 0.12);
  }
}

.auth-feature__title {
  margin: 1.5rem 7rem 0.5rem;
  font-size: clamp(3rem, 5vw, 3.75rem);
  font-weight: 600;
  line-height: 1.2;
  color: #ffffff;
}

.auth-panel {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  justify-content: flex-start;
  justify-self: end;
  width: min(520px, 100%);
  padding: clamp(2rem, 3vw, 2.75rem);
  margin-inline: auto;
  background: rgba(255, 255, 255, 0.95);
  border: 1px solid rgba(22, 93, 255, 0.1);
  border-radius: 24px;
  box-shadow:
    0 16px 48px rgba(22, 93, 255, 0.12),
    0 4px 16px rgba(22, 93, 255, 0.08),
    0 0 0 1px rgba(255, 255, 255, 0.5) inset;
  backdrop-filter: blur(20px);
  animation: panelLift 0.7s ease;
}

.dark .auth-panel {
  background: rgba(26, 32, 48, 0.9);
  border-color: rgba(86, 140, 255, 0.28);
  box-shadow:
    0 20px 60px rgba(0, 0, 0, 0.58),
    0 4px 16px rgba(0, 0, 0, 0.36),
    0 0 0 1px rgba(110, 150, 255, 0.16) inset;
}

.auth-panel__form {
  width: 100%;
  max-width: 100%;
  margin-inline: auto;

  :deep(.el-form-item) {
    margin-bottom: 1.25rem;
  }

  :deep(.el-input__wrapper) {
    box-shadow: 0 0 0 1px var(--el-border-color) inset;
    transition: all 0.2s ease;

    &:hover {
      box-shadow: 0 0 0 1px var(--el-border-color-hover) inset;
    }

    &.is-focus {
      box-shadow: 0 0 0 1px var(--el-color-primary) inset;
    }
  }

  :deep(.el-card) {
    background: transparent;
    box-shadow: none;
  }
}

@keyframes featureFade {
  from {
    opacity: 0;
    transform: translateY(20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes panelLift {
  from {
    opacity: 0;
    transform: translateY(30px) scale(0.98);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.35s cubic-bezier(0.4, 0, 0.2, 1);
}

.fade-slide-enter-from {
  opacity: 0;
  transform: translateX(-40px) scale(0.95);
}

.fade-slide-leave-to {
  opacity: 0;
  transform: translateX(40px) scale(0.95);
}

.fade-slide-enter-to,
.fade-slide-leave-from {
  opacity: 1;
  transform: translateX(0) scale(1);
}
</style>
