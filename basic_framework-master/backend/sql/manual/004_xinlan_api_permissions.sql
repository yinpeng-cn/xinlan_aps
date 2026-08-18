-- Xinlan API permissions for PostgreSQL.
-- These records are button permissions only (type=3), not frontend routes.
-- The script is idempotent and can be run repeatedly.

BEGIN;

-- Remove the earlier hidden directory/menu records. They had no route_name and
-- caused the frontend router to reject the menu tree after login.
DELETE FROM sys_role_menus
WHERE menu_id IN (
    SELECT id
    FROM sys_menu
    WHERE uuid = 'xinlan-api-permission-root'
       OR split_part(coalesce(permission, ''), ':', 1) = 'module_xinlan'
);

DELETE FROM sys_menu
WHERE uuid = 'xinlan-api-permission-root'
   OR (
       split_part(coalesce(permission, ''), ':', 1) = 'module_xinlan'
       AND type IN (1, 2)
   );

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-customer-query', '1', 'XinlanCustomerQuery', '客户查询', 3, 1,
     'module_xinlan:customer:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '客户查询权限', NOW(), NOW()),
    ('xinlan-customer-create', '1', 'XinlanCustomerCreate', '客户新增', 3, 2,
     'module_xinlan:customer:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '客户新增权限', NOW(), NOW()),
    ('xinlan-customer-update', '1', 'XinlanCustomerUpdate', '客户修改', 3, 3,
     'module_xinlan:customer:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '客户修改权限', NOW(), NOW()),
    ('xinlan-customer-delete', '1', 'XinlanCustomerDelete', '客户删除', 3, 4,
     'module_xinlan:customer:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '客户删除权限', NOW(), NOW()),
    ('xinlan-process-route-query', '1', 'XinlanProcessRouteQuery', '工艺路线查询', 3, 10,
     'module_xinlan:process_route:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺路线查询权限', NOW(), NOW()),
    ('xinlan-process-route-create', '1', 'XinlanProcessRouteCreate', '工艺路线新增', 3, 11,
     'module_xinlan:process_route:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺路线新增权限', NOW(), NOW()),
    ('xinlan-process-route-update', '1', 'XinlanProcessRouteUpdate', '工艺路线修改', 3, 12,
     'module_xinlan:process_route:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺路线修改权限', NOW(), NOW()),
    ('xinlan-process-route-delete', '1', 'XinlanProcessRouteDelete', '工艺路线停用', 3, 13,
     'module_xinlan:process_route:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺路线停用权限', NOW(), NOW()),
    ('xinlan-process-operation-query', '1', 'XinlanProcessOperationQuery', '工艺步骤查询', 3, 20,
     'module_xinlan:process_operation:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺步骤查询权限', NOW(), NOW()),
    ('xinlan-process-operation-create', '1', 'XinlanProcessOperationCreate', '工艺步骤新增', 3, 21,
     'module_xinlan:process_operation:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺步骤新增权限', NOW(), NOW()),
    ('xinlan-process-operation-update', '1', 'XinlanProcessOperationUpdate', '工艺步骤修改', 3, 22,
     'module_xinlan:process_operation:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺步骤修改权限', NOW(), NOW()),
    ('xinlan-process-operation-delete', '1', 'XinlanProcessOperationDelete', '工艺步骤停用', 3, 23,
     'module_xinlan:process_operation:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '工艺步骤停用权限', NOW(), NOW())
ON CONFLICT (uuid) DO UPDATE SET
    type = 3,
    permission = EXCLUDED.permission,
    hidden = TRUE,
    parent_id = NULL,
    status = '0',
    updated_time = NOW();

-- Give the current ADMIN roles all Xinlan permissions. Other roles can receive
-- only the actions they need through the role permission management interface.
INSERT INTO sys_role_menus (tenant_id, role_id, menu_id)
SELECT role.tenant_id, role.id, menu.id
FROM sys_role AS role
CROSS JOIN sys_menu AS menu
WHERE role.code = 'ADMIN'
  AND role.status = '0'
  AND split_part(coalesce(menu.permission, ''), ':', 1) = 'module_xinlan'
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
