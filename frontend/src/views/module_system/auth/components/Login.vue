<template>
  <div class="login-container">
    <h3 class="title">欢迎登录玖蕴智能</h3>
    <div class="sub-title">请使用您的账户登录</div>

    <el-form
      ref="loginFormRef"
      :model="loginForm"
      :rules="loginRules"
      size="large"
      class="login-content"
    >
      <!-- 账号输入框 -->
      <el-form-item prop="username">
        <el-input
          v-model.trim="loginForm.username"
          :placeholder="currentMethodConfig.userPlaceholder"
          clearable
        >
          <template #prefix>
            <el-icon><component :is="currentMethodConfig.userIcon" /></el-icon>
          </template>
        </el-input>
      </el-form-item>

      <!-- 密码输入框 -->
      <el-tooltip :visible="isCapsLock" content="大写锁定已开启" placement="right">
        <el-form-item prop="password">
          <el-input
            v-model.trim="loginForm.password"
            :placeholder="currentMethodConfig.pwdPlaceholder"
            type="password"
            show-password
            clearable
            @keyup="checkCapsLock"
            @keyup.enter="handleLoginSubmit"
          >
            <template #prefix>
              <el-icon><component :is="currentMethodConfig.pwdIcon" /></el-icon>
            </template>
            <!-- 短信/邮箱模式下的获取验证码按钮 -->
            <template #append v-if="currentMethod !== 'password'">
              <span class="send-btn" @click="handleSendSms">获取验证码</span>
            </template>
          </el-input>
        </el-form-item>
      </el-tooltip>

      <!-- 验证码 -->
      <el-form-item v-if="captchaState.enable && currentMethod === 'password'" prop="captcha">
        <div class="captcha-box">
          <el-input
            v-model.trim="loginForm.captcha"
            placeholder="请输入右侧验证码"
            clearable
            class="flex-1"
            @keyup.enter="handleLoginSubmit"
          >
            <template #prefix>
              <el-icon><Picture /></el-icon>
            </template>
          </el-input>

          <div class="captcha-img-wrapper">
            <!-- 加载中状态 -->
            <el-icon v-if="codeLoading" class="is-loading" size="20">
              <Loading />
            </el-icon>
            <!-- 图片显示 -->
            <img
              v-else-if="captchaState.img_base"
              :src="captchaState.img_base"
              class="captcha-img"
              @click="getCaptcha"
              alt="点击刷新"
              title="点击刷新验证码"
            />
            <!-- 加载失败或未加载 -->
            <span v-else class="captcha-text" @click="getCaptcha">点击获取</span>
          </div>
        </div>
      </el-form-item>

      <div class="flex-x-between w-full option-row">
        <el-checkbox v-model="loginForm.remember">记住我</el-checkbox>
        <el-link type="primary" :underline="false" @click="toOtherForm('resetPwd')">
          忘记密码?
        </el-link>
      </div>

      <!-- 登录按钮 -->
      <el-form-item>
        <el-button :loading="loading" type="primary" class="login-btn" @click="handleLoginSubmit">
          登 录
        </el-button>
      </el-form-item>
    </el-form>

    <!-- 底部：登录方式切换 -->
    <div class="login-methods-container">
      <div class="divider">
        <span class="line"></span>
        <span class="text">其他登录方式</span>
        <span class="line"></span>
      </div>

      <div class="method-buttons">
        <div
          class="method-item"
          :class="{ active: currentMethod === 'password' }"
          @click="switchMethod('password')"
        >
          <el-icon><Key /></el-icon>
          <span>密码登录</span>
        </div>
        <div
          class="method-item"
          :class="{ active: currentMethod === 'sms' }"
          @click="switchMethod('sms')"
        >
          <el-icon><Cellphone /></el-icon>
          <span>短信登录</span>
        </div>
        <div
          class="method-item"
          :class="{ active: currentMethod === 'email' }"
          @click="switchMethod('email')"
        >
          <el-icon><Message /></el-icon>
          <span>邮箱登录</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted, onActivated } from "vue";
import type { FormInstance } from "element-plus";
import { useRoute, useRouter } from "vue-router";
import { User, Lock, Loading, Key, Cellphone, Message, Picture } from "@element-plus/icons-vue";
import AuthAPI, { type LoginFormData, type CaptchaInfo } from "@/api/module_system/auth";
import { useAppStore, useUserStore, useSettingsStore } from "@/store";
import { ElMessage } from "element-plus";

const route = useRoute();
const router = useRouter();
const userStore = useUserStore();
const settingsStore = useSettingsStore();
const appStore = useAppStore();

const props = defineProps<{ presetUsername?: string; presetPassword?: string }>();
const emit = defineEmits(["update:modelValue"]);

const loginFormRef = ref<FormInstance>();
const loading = ref(false);
const isCapsLock = ref(false);
const codeLoading = ref(false);

// 当前登录方式
const currentMethod = ref<"password" | "sms" | "email">("password");

// 表单数据
const loginForm = reactive<LoginFormData>({
  username: "",
  password: "",
  captcha: "",
  captcha_key: "",
  remember: true,
  login_type: "PC端",
});

// 验证码状态
const captchaState = reactive<CaptchaInfo>({
  enable: true,
  key: "",
  img_base: "",
});

const currentMethodConfig = computed(() => {
  switch (currentMethod.value) {
    case "sms":
      return {
        userPlaceholder: "请输入手机号码",
        userIcon: Cellphone,
        pwdPlaceholder: "请输入短信验证码",
        pwdIcon: Lock,
      };
    case "email":
      return {
        userPlaceholder: "请输入邮箱地址",
        userIcon: Message,
        pwdPlaceholder: "请输入邮箱验证码/密码",
        pwdIcon: Lock,
      };
    default:
      return {
        userPlaceholder: "请输入用户名",
        userIcon: User,
        pwdPlaceholder: "请输入密码",
        pwdIcon: Lock,
      };
  }
});

// 表单规则
const loginRules = computed(() => {
  const rules: any = {
    username: [{ required: true, trigger: "blur", message: "请输入账号" }],
    password: [{ required: true, trigger: "blur", message: "请输入密码" }],
  };
  if (captchaState.enable && currentMethod.value === "password") {
    rules.captcha = [{ required: true, trigger: "blur", message: "请输入验证码" }];
  }
  return rules;
});

onMounted(() => getCaptcha());
onActivated(() => {
  getCaptcha();
  loginForm.captcha = "";
});

watch(
  () => props.presetUsername,
  (val) => {
    if (val) loginForm.username = val;
  },
  { immediate: true }
);
watch(
  () => props.presetPassword,
  (val) => {
    if (val) loginForm.password = val;
  },
  { immediate: true }
);

async function getCaptcha() {
  // 如果不是密码登录，不需要获取图片验证码
  if (currentMethod.value !== "password") return;

  try {
    codeLoading.value = true;
    // 请求后端接口
    const response = await AuthAPI.getCaptcha();
    loginForm.captcha_key = response.data.data.key;
    captchaState.img_base = response.data.data.img_base;
    captchaState.enable = response.data.data.enable;
  } catch (error: any) {
    console.warn("后端验证码接口异常，已自动关闭验证码功能:", error);
    captchaState.enable = false; // 接口挂了就自动隐藏验证码输入框，防止阻碍登录
    loginForm.captcha = "";
    loginForm.captcha_key = "";
  } finally {
    codeLoading.value = false;
  }
}

// 切换登录方式
function switchMethod(method: "password" | "sms" | "email") {
  currentMethod.value = method;
  loginForm.password = "";
  loginForm.captcha = "";
  // 只有切回密码登录，才去加载验证码
  if (method === "password") {
    getCaptcha();
  }
  if (loginFormRef.value) loginFormRef.value.clearValidate();
}

function handleSendSms() {
  if (!loginForm.username) return ElMessage.warning("请输入账号");
  ElMessage.success("验证码已发送 (需对接后端)");
}

// 登录提交
async function handleLoginSubmit() {
  try {
    const valid = await loginFormRef.value?.validate();
    if (!valid) return;

    loading.value = true;

    // 调用 Store 登录，这里会把 captcha 和 captcha_key 一起发给后端
    await userStore.login({
      ...loginForm,
      _method: currentMethod.value,
    });

    const redirect = (route.query.redirect as string) || "/";
    await router.replace(redirect);
    if (settingsStore.showGuide) appStore.showGuide(true);
  } catch (error: any) {
    getCaptcha();
    loginForm.captcha = "";
  } finally {
    loading.value = false;
  }
}

function checkCapsLock(event: KeyboardEvent) {
  if (event instanceof KeyboardEvent) {
    isCapsLock.value = event.getModifierState("CapsLock");
  }
}

function toOtherForm(type: "register" | "resetPwd") {
  emit("update:modelValue", type);
}
</script>

<style lang="scss" scoped>
/* 容器 */
.login-container {
  padding: 10px;
}

.title {
  text-align: center;
  margin: 0 0 10px 0;
  font-size: 24px;
  font-weight: 600;
  color: #303133;
}

.sub-title {
  text-align: center;
  color: #909399;
  font-size: 14px;
  margin-bottom: 30px;
}

.login-btn {
  width: 100%;
  padding: 20px 0;
  font-size: 16px;
  letter-spacing: 2px;
}

/* 验证码样式 */
.captcha-box {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;

  .captcha-img-wrapper {
    width: 100px;
    height: 40px;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 1px solid var(--el-border-color);
    border-radius: 4px;
    cursor: pointer;
    overflow: hidden;
    background: #fff;
    transition: all 0.3s;

    &:hover {
      border-color: var(--el-color-primary);
    }

    .captcha-img {
      width: 100%;
      height: 100%;
      object-fit: cover;
    }

    .captcha-text {
      font-size: 12px;
      color: #909399;
      padding: 0 5px;
      white-space: nowrap;
    }
  }
}

.option-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.send-btn {
  cursor: pointer;
  font-size: 12px;
  color: var(--el-color-primary);
  &:hover {
    opacity: 0.8;
  }
}

/* 底部切换 */
.login-methods-container {
  margin-top: 30px;

  .divider {
    display: flex;
    align-items: center;
    margin-bottom: 20px;

    .line {
      flex: 1;
      height: 1px;
      background: #ebeef5;
    }

    .text {
      padding: 0 15px;
      font-size: 12px;
      color: #909399;
    }
  }

  .method-buttons {
    display: flex;
    justify-content: center;
    gap: 15px;

    .method-item {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 8px 16px;
      border: 1px solid #dcdfe6;
      border-radius: 20px;
      font-size: 13px;
      color: #606266;
      cursor: pointer;
      transition: all 0.3s;
      background: #fff;

      &:hover {
        color: var(--el-color-primary);
        border-color: var(--el-color-primary-light-5);
        background-color: var(--el-color-primary-light-9);
      }

      &.active {
        color: #fff;
        background-color: var(--el-color-primary);
        border-color: var(--el-color-primary);
        box-shadow: 0 2px 6px rgba(64, 158, 255, 0.3);
      }
    }
  }
}
</style>
