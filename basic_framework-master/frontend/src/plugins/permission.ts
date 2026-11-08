import type { NavigationGuardNext, RouteLocationNormalized, RouteRecordRaw } from "vue-router";
import NProgress from "@/utils/nprogress";
import { Auth } from "@/utils/auth";
import router from "@/router";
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

      // 路由生成完成后，重新导航到目标路由
      next({ ...to, replace: true });
      return;
    }

    console.log("🔍 [guard] isRouteGenerated=true, proceeding directly");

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
