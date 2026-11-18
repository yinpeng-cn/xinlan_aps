-- 纱线管理模块权限。
-- 接口实际使用 sys_menu / sys_role_menus，且写接口必须分别校验 create/update。

BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-yarn-query', '1', 'XinlanYarnQuery', '纱线查询', 3, 310,
     'module_xinlan:yarn:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '纱线库存、采购待到和采购计划查询权限', NOW(), NOW()),
    ('xinlan-yarn-create', '1', 'XinlanYarnCreate', '纱线新增', 3, 311,
     'module_xinlan:yarn:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '纱线采购计划新增权限', NOW(), NOW()),
    ('xinlan-yarn-update', '1', 'XinlanYarnUpdate', '纱线修改', 3, 312,
     'module_xinlan:yarn:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '纱线采购计划修改和到货入库权限', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    type = 3,
    permission = EXCLUDED.permission,
    hidden = TRUE,
    parent_id = NULL,
    status = '0',
    description = EXCLUDED.description,
    updated_time = NOW();

-- 当前 ADMIN 角色默认获得纱线模块的查询和写权限。
-- 其他角色应通过系统角色权限界面按需分配。
INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND menu.permission IN (
      'module_xinlan:yarn:query',
      'module_xinlan:yarn:create',
      'module_xinlan:yarn:update'
  )
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
