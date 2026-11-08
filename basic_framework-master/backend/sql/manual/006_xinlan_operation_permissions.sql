-- Xinlan 工艺字典接口权限，可重复执行。

BEGIN;

INSERT INTO sys_menu (
    uuid, tenant_id, name, title, type, "order", permission,
    hidden, keep_alive, always_show, affix, parent_id,
    status, description, created_time, updated_time
)
VALUES
    ('xinlan-operation-query', '1', 'XinlanOperationQuery', '工艺字典查询', 3, 50,
     'module_xinlan:operation:query', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '查询工艺字典', NOW(), NOW()),
    ('xinlan-operation-create', '1', 'XinlanOperationCreate', '工艺字典新增', 3, 51,
     'module_xinlan:operation:create', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '新增工艺字典', NOW(), NOW()),
    ('xinlan-operation-update', '1', 'XinlanOperationUpdate', '工艺字典修改', 3, 52,
     'module_xinlan:operation:update', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '修改工艺字典', NOW(), NOW()),
    ('xinlan-operation-delete', '1', 'XinlanOperationDelete', '工艺字典停用', 3, 53,
     'module_xinlan:operation:delete', TRUE, FALSE, FALSE, FALSE, NULL,
     '0', '停用工艺字典', NOW(), NOW())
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
  AND menu.permission IN (
      'module_xinlan:operation:query',
      'module_xinlan:operation:create',
      'module_xinlan:operation:update',
      'module_xinlan:operation:delete'
  )
  AND NOT EXISTS (
      SELECT 1
      FROM sys_role_menus AS existing_grant
      WHERE existing_grant.tenant_id = role.tenant_id
        AND existing_grant.role_id = role.id
        AND existing_grant.menu_id = menu.id
  );

COMMIT;
