<template>
  <BaseLayout>
    <!-- 左侧菜单栏 -->
    <div
      v-if="!isEmbedded"
      class="layout__sidebar"
      :class="{ 'layout__sidebar--collapsed': !isSidebarOpen }"
    >
      <div :class="{ 'has-logo': isShowLogo }" class="layout-sidebar">
        <!-- Logo -->
        <AppLogo v-if="isShowLogo" :collapse="!isSidebarOpen" />
        <!-- 主菜单内容 - 路由就绪后才渲染，避免 el-menu 无法动态添加菜单项 -->
        <el-scrollbar>
          <BasicMenu v-if="permissionStore.isRouteGenerated" :data="routes" base-path="" />
        </el-scrollbar>
      </div>
    </div>

    <!-- 主内容区 -->
    <div
      :class="{
        hasTagsView: isShowTagsView && !isEmbedded,
        'layout__main--collapsed': !isSidebarOpen && !isEmbedded,
        'layout__main--embedded': isEmbedded,
      }"
      class="layout__main"
    >
      <template v-if="!isEmbedded">
        <NavBar />
        <TagsView v-if="isShowTagsView" />
      </template>
      <AppMain />
    </div>
  </BaseLayout>
</template>

<script setup lang="ts">
import { useLayout } from "../composables/useLayout";
import { useLayoutMenu } from "../composables/useLayoutMenu";
import { usePermissionStore } from "@/store";
import BaseLayout from "./BaseLayout.vue";
import AppLogo from "../components/AppLogo/index.vue";
import NavBar from "../components/NavBar/index.vue";
import TagsView from "../components/TagsView/index.vue";
import AppMain from "../components/AppMain/index.vue";
import BasicMenu from "../components/Menu/BasicMenu.vue";

// 布局相关参数
const { isShowTagsView, isShowLogo, isSidebarOpen, isEmbedded } = useLayout();

// 菜单相关
const { routes } = useLayoutMenu();
const permissionStore = usePermissionStore();

// DEBUG: 调试菜单路由
console.log("🔍 [LeftLayout] isRouteGenerated:", permissionStore.isRouteGenerated);
console.log("🔍 [LeftLayout] routes count:", permissionStore.routes.length);
console.log("🔍 [LeftLayout] routes paths:", permissionStore.routes.map(r => r.path));
</script>

<style lang="scss" scoped>
.layout {
  &__sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 999;
    width: $sidebar-width;
    background-color: $menu-background;
    transition: width 0.28s;

    &--collapsed {
      width: $sidebar-width-collapsed;
    }

    .layout-sidebar {
      position: relative;
      height: 100%;
      background-color: var(--menu-background);
      transition: width 0.28s;

      &.has-logo {
        .el-scrollbar {
          height: calc(100vh - $navbar-height);
        }
      }

      :deep(.el-menu) {
        border: none;
      }
    }
  }

  &__main {
    position: relative;
    height: 100%;
    margin-left: $sidebar-width;
    overflow-y: auto;
    transition: margin-left 0.28s;

    &--collapsed {
      margin-left: $sidebar-width-collapsed;
    }

    &--embedded {
      margin-left: 0;
    }

    .fixed-header {
      position: sticky;
      top: 0;
      z-index: 9;
      transition: width 0.28s;
    }
  }
}

/* 移动端样式 */
.mobile {
  .layout__sidebar {
    width: $sidebar-width !important;
    transition:
      transform 0.28s,
      width 0s;
  }

  &.hideSidebar {
    .layout__sidebar {
      transform: translateX(-$sidebar-width);
    }
  }

  &.openSidebar {
    .layout__sidebar {
      transform: translateX(0);
    }
  }

  .layout__main {
    margin-left: 0 !important;
  }
}

.hasTagsView {
  :deep(.app-main) {
    height: calc(100vh - $navbar-height - $tags-view-height) !important;
  }
}
</style>
