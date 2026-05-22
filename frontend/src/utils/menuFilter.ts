import type { MenuTable } from "@/api/module_system/menu";

const REMOVED_ROUTE_PREFIXES = [
  "/scheduling",
  "/common",
  "/example",
  "/product-manage",
  "/image-design",
];

const REMOVED_PERMISSION_PREFIXES = [
  "admin:package",
  "module_example:",
  "module_common:docs",
  "module_common:redoc",
];

const REMOVED_COMPONENT_PARTS = [
  "module_example/",
  "module_common/docs",
  "module_common/redoc",
];

export function filterRemovedMenus(menus: MenuTable[] = []): MenuTable[] {
  return menus
    .filter((menu) => {
      const routePath = menu.route_path || "";
      const permission = menu.permission || "";
      const componentPath = menu.component_path || "";

      return (
        !REMOVED_ROUTE_PREFIXES.some((prefix) => routePath.startsWith(prefix)) &&
        !REMOVED_PERMISSION_PREFIXES.some((prefix) => permission.startsWith(prefix)) &&
        !REMOVED_COMPONENT_PARTS.some((part) => componentPath.includes(part))
      );
    })
    .map((menu) => ({
      ...menu,
      children: menu.children ? filterRemovedMenus(menu.children) : menu.children,
    }));
}
