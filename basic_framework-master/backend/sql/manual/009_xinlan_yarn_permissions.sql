-- 纱线管理模块菜单/接口权限。
-- 如果 Swagger 调用纱线接口提示 403，先在系统权限表中补充这些权限。
INSERT INTO "system_menu" (
  "title", "name", "path", "component", "menu_type", "permission",
  "parent_id", "order", "status", "show", "cache", "remark"
)
SELECT '纱线管理', 'XinlanYarn', '/xinlan/yarn', 'module_xinlan/prototype/index', 'C',
       'module_xinlan:yarn:query', 0, 310, '0', TRUE, FALSE, '鑫兰纱线管理模块'
WHERE NOT EXISTS (
  SELECT 1 FROM "system_menu" WHERE "permission" = 'module_xinlan:yarn:query'
);

INSERT INTO "system_menu" (
  "title", "name", "path", "component", "menu_type", "permission",
  "parent_id", "order", "status", "show", "cache", "remark"
)
SELECT '纱线新增', 'XinlanYarnCreate', '', '', 'F',
       'module_xinlan:yarn:create', 0, 311, '0', FALSE, FALSE, '新增或生成采购计划'
WHERE NOT EXISTS (
  SELECT 1 FROM "system_menu" WHERE "permission" = 'module_xinlan:yarn:create'
);

INSERT INTO "system_menu" (
  "title", "name", "path", "component", "menu_type", "permission",
  "parent_id", "order", "status", "show", "cache", "remark"
)
SELECT '纱线修改', 'XinlanYarnUpdate', '', '', 'F',
       'module_xinlan:yarn:update', 0, 312, '0', FALSE, FALSE, '修改采购计划状态'
WHERE NOT EXISTS (
  SELECT 1 FROM "system_menu" WHERE "permission" = 'module_xinlan:yarn:update'
);
