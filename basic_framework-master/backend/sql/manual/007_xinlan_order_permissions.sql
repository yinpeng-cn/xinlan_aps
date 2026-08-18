-- Xinlan 订单模块权限。
-- 这些是接口权限，不会创建前端菜单。

BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-order-query', '1', 'XinlanOrderQuery', '订单查询', 3, 30,
     'module_xinlan:order:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', 'Xinlan 订单查询权限', NOW(), NOW()),
    ('xinlan-order-create', '1', 'XinlanOrderCreate', '订单新增', 3, 31,
     'module_xinlan:order:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', 'Xinlan 订单新增权限', NOW(), NOW()),
    ('xinlan-order-update', '1', 'XinlanOrderUpdate', '订单修改', 3, 32,
     'module_xinlan:order:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', 'Xinlan 订单修改权限', NOW(), NOW()),
    ('xinlan-order-delete', '1', 'XinlanOrderDelete', '订单取消', 3, 33,
     'module_xinlan:order:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', 'Xinlan 订单取消权限', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    type = 3,
    permission = EXCLUDED.permission,
    hidden = TRUE,
    parent_id = NULL,
    status = '0',
    updated_time = NOW();

INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND split_part(coalesce(menu.permission, ''), ':', 1) = 'module_xinlan'
  AND menu.permission LIKE 'module_xinlan:order:%'
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
