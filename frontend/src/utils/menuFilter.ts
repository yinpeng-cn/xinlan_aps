import type { MenuTable } from "@/api/module_system/menu";

const REMOVED_ROUTE_PREFIXES = [
  "/cloud-ai",
  "/cloudAi",
  "/scheduling",
  "/common",
  "/example",
  "/product-manage",
  "/image-design",
];

const REMOVED_PERMISSION_PREFIXES = [
  "cloud_ai",
  "cloud-ai",
  "cloudAi",
  "admin:package",
  "module_example:",
  "module_common:docs",
  "module_common:redoc",
];

const REMOVED_COMPONENT_PARTS = [
  "cloudAi",
  "module_example/",
  "module_common/docs",
  "module_common/redoc",
];

const REMOVED_TITLES = [
  "AI调用治理",
  "AI 调用治理",
  "模型供应商管理",
  "模型端点管理",
  "租户模型配置",
  "调用日志",
  "日度统计报表",
  "API调试台",
  "API 调试台",
  "账户充值",
];

export function filterRemovedMenus(menus: MenuTable[] = []): MenuTable[] {
  return menus
    .filter((menu) => {
      const routePath = menu.route_path || "";
      const permission = menu.permission || "";
      const componentPath = menu.component_path || "";
      const title = menu.title || "";

      return (
        !REMOVED_ROUTE_PREFIXES.some((prefix) => routePath.startsWith(prefix)) &&
        !REMOVED_PERMISSION_PREFIXES.some((prefix) => permission.startsWith(prefix)) &&
        !REMOVED_COMPONENT_PARTS.some((part) => componentPath.includes(part)) &&
        !REMOVED_TITLES.includes(title)
      );
    })
    .map((menu) => ({
      ...menu,
      children: menu.children ? filterRemovedMenus(menu.children) : menu.children,
    }));
}
