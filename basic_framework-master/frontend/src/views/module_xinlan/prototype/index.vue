<template>
  <div class="xinlan-prototype-page">
    <div class="prototype-toolbar">
      <div>
        <h1>鑫兰辅助排程系统 V3.3.21</h1>
        <p>静态前端原型已接入当前 Vue 框架，后续可按模块拆成正式页面。</p>
      </div>
      <div class="toolbar-actions">
        <el-button :icon="Refresh" @click="reloadPrototype">刷新</el-button>
        <el-button :icon="TopRight" type="primary" @click="openPrototype">新窗口打开</el-button>
      </div>
    </div>

    <iframe
      ref="prototypeFrame"
      class="prototype-frame"
      src="/xinlan-v3.3.21/index.html"
      title="鑫兰辅助排程系统 V3.3.21"
    />
  </div>
</template>

<script setup lang="ts">
import { Refresh, TopRight } from "@element-plus/icons-vue";

defineOptions({ name: "XinlanPrototype" });

const prototypeFrame = ref<HTMLIFrameElement>();
const prototypeUrl = "/xinlan-v3.3.21/index.html";

function reloadPrototype() {
  if (prototypeFrame.value) {
    prototypeFrame.value.src = prototypeUrl;
  }
}

function openPrototype() {
  window.open(prototypeUrl, "_blank", "noopener,noreferrer");
}
</script>

<style scoped lang="scss">
.xinlan-prototype-page {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 720px;
  background: var(--el-bg-color-page);
}

.prototype-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-light);

  h1 {
    margin: 0 0 4px;
    font-size: 18px;
    font-weight: 600;
    line-height: 1.3;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
}

.toolbar-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.prototype-frame {
  width: 100%;
  flex: 1;
  min-height: 0;
  border: 0;
  background: #fff;
}
</style>
