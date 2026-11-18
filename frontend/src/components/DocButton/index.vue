<!-- 开发文档 -->
<template>
  <el-tooltip content="开发文档" effect="dark" placement="bottom">
    <div @click="handleDocClick">
      <div class="i-svg:document" />
    </div>
  </el-tooltip>
</template>

<script setup lang="ts">
async function handleDocClick() {
  try {
    const res = await fetch("/sso-doc/content");
    const data = await res.json();
    if (data.code === 200 && data.content) {
      const blob = new Blob([data.content], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "SSO集成开发文档.md";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }
  } catch {
    // 静默失败
  }
}
</script>
