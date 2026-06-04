<template>
  <div class="nodered-container" v-loading="loading">
    <iframe
      v-if="iframeSrc"
      :src="iframeSrc"
      frameborder="0"
      width="100%"
      height="100%"
      scrolling="auto"
      @load="handleLoad"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "NodeRedPage",
  inheritAttrs: false,
});

const loading = ref(true);
const iframeSrc = ref("/api/v1/lowcode/nodered-proxy/");

function handleLoad() {
  setTimeout(() => {
    loading.value = false;
  }, 500);
}
</script>

<style lang="scss" scoped>
.nodered-container {
  width: 100%;
  height: calc(100vh - 94.5px);

  iframe {
    border: none;
    width: 100%;
    height: 100%;
  }
}

.hasTagsView {
  .nodered-container {
    height: calc(100vh - 118px);
  }
}
</style>
