<template>
  <div class="dashboard-page">
    <section class="summary">
      <h1>权限管理框架</h1>
      <p>统一管理用户、角色、菜单权限、数据范围与 OAuth2/SSO 接入。</p>
    </section>

    <section class="quick-grid">
      <router-link class="quick-card" to="/system/user">
        <span class="quick-card__title">用户管理</span>
        <span class="quick-card__desc">维护账号、角色和组织归属</span>
      </router-link>
      <router-link class="quick-card" to="/system/role">
        <span class="quick-card__title">角色授权</span>
        <span class="quick-card__desc">配置菜单权限和数据范围</span>
      </router-link>
      <router-link class="quick-card" to="/system/menu">
        <span class="quick-card__title">菜单权限</span>
        <span class="quick-card__desc">维护路由、按钮和权限标识</span>
      </router-link>
      <router-link class="quick-card" to="/oauth/client">
        <span class="quick-card__title">SSO 应用</span>
        <span class="quick-card__desc">管理 OAuth 客户端和回调地址</span>
      </router-link>
    </section>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "Dashboard" });
</script>

<style scoped lang="scss">
.dashboard-page {
  padding: 24px;
}

.summary {
  margin-bottom: 20px;

  h1 {
    margin: 0 0 8px;
    font-size: 24px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 0;
    color: var(--el-text-color-secondary);
  }
}

.quick-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(220px, 100%), 1fr));
  gap: 16px;
}

.quick-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 112px;
  padding: 18px;
  color: inherit;
  text-decoration: none;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  transition:
    border-color 0.2s,
    box-shadow 0.2s,
    transform 0.2s;

  &:hover {
    border-color: var(--el-color-primary-light-5);
    box-shadow: var(--el-box-shadow-light);
    transform: translateY(-1px);
  }

  &__title {
    font-size: 16px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }

  &__desc {
    font-size: 13px;
    line-height: 1.5;
    color: var(--el-text-color-secondary);
  }
}
</style>
