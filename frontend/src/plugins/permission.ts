import type { NavigationGuardNext, RouteLocationNormalized, RouteRecordRaw } from "vue-router";
import NProgress from "@/utils/nprogress";
import { Auth } from "@/utils/auth";
import router, { Layout } from "@/router";
import { usePermissionStore, useUserStore } from "@/store";

/** 判断是否在 iframe 中 */
function isInIframe(): boolean {
  try {
    return window.self !== window.top;
  } catch {
    return true;
  }
}

export function setupPermission() {
  // 白名单路由
  const whiteList = ["/login"];

  router.beforeEach(async (to, from, next) => {
    NProgress.start();

    try {
      const isLoggedIn = Auth.isLoggedIn();

      if (isLoggedIn) {
        // 如果已登录但访问登录页，重定向到首页
        if (to.path === "/login") {
          next({ path: "/" });
          return;
        }

        // 处理已登录用户的路由访问
        await handleAuthenticatedUser(to, from, next);
      } else {
        // 未登录用户的处理
        if (whiteList.includes(to.path)) {
          next();
        } else if (isInIframe()) {
          // iframe 嵌入场景：不跳转登录页，通知父页面去认证
          window.parent.postMessage({ type: "NEED_AUTH" }, "*");
          next();
        } else {
          next(`/login?redirect=${encodeURIComponent(to.fullPath)}`);
          NProgress.done();
        }
      }
    } catch (error) {
      // 错误处理：重置状态并跳转登录
      console.error("Route guard error:", error);
      await useUserStore().resetAllState();
      next("/login");
      NProgress.done();
    }
  });

  // 后置守卫，确保进度条关闭
  router.afterEach(() => {
    NProgress.done();
  });
}

/**
 * 超级管理员菜单来自后端动态权限树。菜单缓存或跨租户去重异常时，
 * 账号菜单仍可能提供“用户与角色管理”，但动态路由没有 /system/user，
 * 点击后会被通配路由送到 404。管理页本身仍由后端接口鉴权，这里只补页面路由。
 */
function ensureSystemUserFallbackRoute() {
  if (!useUserStore().basicInfo?.is_superuser) return;
  if (router.hasRoute("SystemUserFallback")) return;
  if (router.hasRoute("User")) return;
  router.addRoute({
    path: "/system/user",
    name: "SystemUserFallback",
    component: Layout,
    meta: { title: "用户管理", hidden: true },
    children: [
      {
        path: "",
        name: "SystemUserFallbackPage",
        component: () => import("@/views/module_system/user/index.vue"),
        meta: { title: "用户管理", hidden: true },
      },
    ],
  });
}

/**
 * 处理已登录用户的路由访问
 */
async function handleAuthenticatedUser(
  to: RouteLocationNormalized,
  from: RouteLocationNormalized,
  next: NavigationGuardNext
) {
  const permissionStore = usePermissionStore();

  try {
    // 检查路由是否已生成
    if (!permissionStore.isRouteGenerated) {
      // generateRoutes 内部已调用 userStore.getUserInfo()，无需在此重复调用
      // 重复调用会在 request.ts 的 GET 响应缓存 TTL(3s) 内命中被 delete 污染的缓存对象
      console.log("🔍 [guard] isRouteGenerated=false, calling generateRoutes...");
      const dynamicRoutes = await permissionStore.generateRoutes();
      console.log("🔍 [guard] generateRoutes returned, count:", dynamicRoutes.length);
      console.log("🔍 [guard] isRouteGenerated after:", permissionStore.isRouteGenerated);
      console.log("🔍 [guard] permissionStore.routes count:", permissionStore.routes.length);

      // 添加路由到路由器
      dynamicRoutes.forEach((route: RouteRecordRaw) => {
        router.addRoute(route);
      });

      ensureSystemUserFallbackRoute();

      // 路由生成完成后，重新导航到目标路由
      next({ ...to, replace: true });
      return;
    }

    console.log("🔍 [guard] isRouteGenerated=true, proceeding directly");

    // 兜底覆盖“首次进入首页后再从账号菜单点击”的场景：此时动态路由已经
    // 生成完毕，但后端菜单树缺少用户管理节点时不会再次触发生成流程。
    ensureSystemUserFallbackRoute();

    // 路由已加载，检查路由是否存在
    if (to.matched.length === 0) {
      next("/404");
      return;
    }

    // 动态设置页面标题
    const title = (to.params.title as string) || (to.query.title as string);
    if (title) {
      to.meta.title = title;
    }

    next();
  } catch (error) {
    console.error("❌ Route guard error:", error);
    await useUserStore().resetAllState();
    // 强制跳转到登录页
    next("/login");
    NProgress.done();
  }
  router.afterEach(() => {
    NProgress.done();
  });
}
